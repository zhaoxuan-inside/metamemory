"""测试专属真实 PostgreSQL 服务；不替换任何数据库方法。"""

import os
import secrets
import subprocess
import time
import unittest
import uuid
from collections.abc import Callable

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from metamemory.config import MetaMemoryConfig, StorageConfig


class PostgresBackend:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if os.environ.get("MM_TEST_POSTGRES_DSN"):
            cls.server_dsn = os.environ["MM_TEST_POSTGRES_DSN"]
            return
        try:
            subprocess.run(["docker", "version"], check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            if os.environ.get("MM_REQUIRE_POSTGRES_TESTS") == "1":
                raise RuntimeError("生产验收强制要求 Docker 或 MM_TEST_POSTGRES_DSN") from None
            raise unittest.SkipTest("真实 PostgreSQL 测试需要 Docker 或 MM_TEST_POSTGRES_DSN") from None
        cls.container = "metamemory-pg-test-" + uuid.uuid4().hex[:12]
        password = secrets.token_urlsafe(24)
        image = os.environ.get("MM_TEST_POSTGRES_IMAGE", "pgvector/pgvector:0.8.7-pg17-trixie")
        # 镜像预拉取（共享 runner IP 的 registry 限流/瞬时网络失败 → 指数退避重试；
        # 本地已缓存时秒回）。拉取彻底失败由下方 docker run 的显式错误处理兜底。
        for attempt in range(3):
            pull = subprocess.run(["docker", "pull", image], capture_output=True, text=True)
            if pull.returncode == 0:
                break
            time.sleep(15 * (attempt + 1))
        try:
            subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "-d",
                    "--name",
                    cls.container,
                    "-e",
                    "POSTGRES_PASSWORD",
                    "-p",
                    "127.0.0.1::5432",
                    image,
                ],
                env={**os.environ, "POSTGRES_PASSWORD": password},
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            # 镜像缺失/registry 不可达 → 显式跳过（CI 有网环境验收；不伪装成功也不 error 噪声）
            if os.environ.get("MM_REQUIRE_POSTGRES_TESTS") == "1":
                raise RuntimeError(f"生产验收强制要求 PostgreSQL 容器可用: {exc}") from None
            raise unittest.SkipTest(f"PostgreSQL 容器启动失败（registry 不可达或镜像缺失）: {exc}") from None
        cls.addClassCleanup(lambda: subprocess.run(["docker", "rm", "-f", cls.container], capture_output=True))
        address = subprocess.check_output(["docker", "port", cls.container, "5432/tcp"], text=True).strip()
        port = address.rsplit(":", 1)[1]
        cls.server_dsn = make_conninfo(
            host="127.0.0.1", port=port, user="postgres", password=password, dbname="postgres"
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                with psycopg.connect(cls.server_dsn, connect_timeout=2):
                    return
            except psycopg.Error:
                time.sleep(0.1)
        raise RuntimeError("真实 PostgreSQL 服务未就绪")

    def make_config(self, data_dir):
        cfg, remove = make_pg_config(self.server_dsn, data_dir)
        self.addCleanup(remove)
        return cfg


def make_pg_config(server_dsn: str, data_dir: str) -> tuple["MetaMemoryConfig", "Callable[[], None]"]:
    """在真实 PG 服务器上创建一次性测试库 + 应用角色，返回（生产档配置，清理函数）。

    chg-011 R4 双角色：postgres 建库/清理；应用面走 NOSUPERUSER 的 mm_app
    （超级用户无条件绕过 RLS——FORCE 后仍需非 owner 角色才有隔离语义）。
    供 PostgresBackend 与 common 夹具（MM_TEST_POSTGRES_DSN 全量 PG 化）共用。
    """
    database = "mm_" + uuid.uuid4().hex
    with psycopg.connect(server_dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        connection.execute(
            "DO $$ BEGIN "
            "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='mm_app') THEN "
            "CREATE ROLE mm_app LOGIN PASSWORD 'mm_app_pw'; "
            "ELSE ALTER ROLE mm_app WITH LOGIN PASSWORD 'mm_app_pw'; END IF; "
            "END $$"
        )

    def remove():
        with psycopg.connect(server_dsn, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))

    with psycopg.connect(server_dsn, autocommit=True) as connection:
        connection.execute(
            sql.SQL("GRANT CONNECT, CREATE ON DATABASE {} TO mm_app").format(sql.Identifier(database))
        )
    # chg-011 R4：schema 权限必须在新库内授予（连 postgres 库执行=授错了库）
    with psycopg.connect(make_conninfo(server_dsn, dbname=database), autocommit=True) as connection:
        connection.execute("CREATE EXTENSION IF NOT EXISTS vector")  # 扩展创建需特权：由 postgres 预建
        connection.execute("GRANT USAGE, CREATE ON SCHEMA public TO mm_app")
    dsn = make_conninfo(server_dsn, dbname=database, user="mm_app", password="mm_app_pw")
    config = MetaMemoryConfig(
        profile="production",
        storage=StorageConfig(
            backend="postgres", postgres_dsn=dsn, data_dir=data_dir, vector_dimensions=3, pool_max_size=6
        ),
    )
    return config, remove
