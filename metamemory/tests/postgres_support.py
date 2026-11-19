"""测试专属真实 PostgreSQL 服务；不替换任何数据库方法。"""

import os
import secrets
import subprocess
import time
import unittest
import uuid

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
        database = "mm_" + uuid.uuid4().hex
        with psycopg.connect(self.server_dsn, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))

        def remove():
            with psycopg.connect(self.server_dsn, autocommit=True) as connection:
                connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database)))

        self.addCleanup(remove)
        dsn = make_conninfo(self.server_dsn, dbname=database)
        return MetaMemoryConfig(
            profile="production",
            storage=StorageConfig(
                backend="postgres", postgres_dsn=dsn, data_dir=data_dir, vector_dimensions=3, pool_max_size=6
            ),
        )
