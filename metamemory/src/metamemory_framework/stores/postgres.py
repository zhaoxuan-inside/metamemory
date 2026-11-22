"""PostgreSQL 连接池、原子事务与真实全文/pgvector 索引。"""

from __future__ import annotations

import hashlib
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from metamemory_framework.security.context import get_tenant

from ..resources import asset_path
from .sqlite_impl import LeaseLost, SqliteFullTextStore, _cjk_bigrams, vec_to_blob

ASSETS = asset_path("schemas")


def placeholders(sql):
    """仅适配参数占位符，所有值仍由 psycopg 绑定；不转译业务 SQL。"""
    pieces, quoted, index = [], None, 0
    while index < len(sql):
        char = sql[index]
        if quoted:
            pieces.append(char)
            if char == quoted:
                if index + 1 < len(sql) and sql[index + 1] == quoted:
                    pieces.append(sql[index + 1])
                    index += 1
                else:
                    quoted = None
        elif char in ("'", '"'):
            quoted = char
            pieces.append(char)
        else:
            pieces.append("%s" if char == "?" else char)
        index += 1
    return "".join(pieces)


@dataclass
class Result:
    cursor: psycopg.Cursor
    lastrowid: int | None = None

    @property
    def rowcount(self):
        return self.cursor.rowcount

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


class Session:
    def __init__(self, db, conn):
        self.db, self.conn = db, conn

    def execute(self, sql, params=()):
        auto_id = bool(re.match(r"\s*INSERT\s+INTO\s+(queue_items|visibility_events)\b", sql, flags=re.I))
        if auto_id and "RETURNING" not in sql.upper():
            sql += " RETURNING id"
        cursor = self.conn.execute(placeholders(sql), params if params else None)
        result = Result(cursor)
        if auto_id:
            row = cursor.fetchone()
            result.lastrowid = row["id"] if row else None
        return result


class PostgresDb:
    backend = "postgres"
    dialect = "postgres"

    def __init__(self, dsn: str, data_dir: Path, dimensions=1536, pool_max_size=10):
        self.dsn, self.dimensions = dsn, dimensions
        self.db_path = Path(data_dir) / "postgres"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        # 迁移时加数据库锁，多个 API/Worker 启动不会交错建表。
        with psycopg.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(731009001)")
                script = (ASSETS / "postgres_functions.sql").read_text()
                checksum = hashlib.sha256(script.encode()).hexdigest()
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS schema_migrations(name TEXT PRIMARY KEY,checksum TEXT"
                    " NOT NULL,applied_at TEXT NOT NULL)"
                )
                previous = conn.execute(
                    "SELECT checksum FROM schema_migrations WHERE name=%s", ("schema:postgres_functions.sql",)
                ).fetchone()
                if previous is None:
                    conn.execute(script, prepare=False)
                    conn.execute(
                        "INSERT INTO schema_migrations VALUES(%s,%s,%s)",
                        ("schema:postgres_functions.sql", checksum, str(time.time())),
                    )
                elif previous["checksum"] != checksum:
                    raise RuntimeError("数据库函数迁移内容发生变化，需新增迁移版本")
        self.pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=pool_max_size,
            timeout=10,
            max_waiting=100,
            kwargs={"autocommit": True, "row_factory": dict_row},
            configure=register_vector,
            open=True,
        )
        self.pool.wait(timeout=15)
        self.ensure_schema(ASSETS / "sqlite_framework_tables.sql")
        self.ensure_schema(ASSETS / "sqlite_ops_tables.sql")  # chg-014 运维数据面
        self._apply_partitions()
        # RLS 延后：业务表（core/layer/org/…）由基底/包装载后才存在——bootstrap 装配完调用 apply_rls()
        with self.transaction(lock_key="schema:vector-index"):
            self.execute(
                f"CREATE INDEX IF NOT EXISTS idx_vectors_hnsw_{dimensions} ON vectors USING hnsw "
                f"((embedding::vector({dimensions})) vector_cosine_ops) WHERE vector_dims(embedding)={dimensions}"
            )

    def apply_rls(self) -> None:
        """行级安全基座（chg-011 R4 + v2）：按版本序应用 postgres_rls*.sql。

        脚本幂等（DROP IF EXISTS + CREATE POLICY），每次启动都执行——修复"旧库
        v1 已登记后新增包表漏策略"的升级缺口；checksum 仅做漂移检测（历史登记
        与当前内容不一致=启动即拒），与 functions/partitions 同纪律。
        """
        for name in ("postgres_rls.sql", "postgres_rls_v2.sql"):
            script = (ASSETS / name).read_text()
            checksum = hashlib.sha256(script.encode()).hexdigest()
            with self._local_transaction() as conn:
                previous = conn.execute(
                    "SELECT checksum FROM schema_migrations WHERE name=%s", ("schema:" + name,)
                ).fetchone()
                if previous is not None and previous["checksum"] != checksum:
                    raise RuntimeError("RLS 基座迁移内容发生变化，需新增迁移版本:" + name)
                conn.execute(script, prepare=False)
                if previous is None:
                    conn.execute(
                        "INSERT INTO schema_migrations VALUES(%s,%s,%s)",
                        ("schema:" + name, checksum, str(time.time())),
                    )

    def _apply_partitions(self) -> None:
        """分区父表基座（ADR-012/013）：checksum 守卫应用 postgres_partitions.sql。

        内容变更需新增迁移版本（同 functions 纪律）；应用失败启动即拒，不静默跳过。
        """
        script = (ASSETS / "postgres_partitions.sql").read_text()
        checksum = hashlib.sha256(script.encode()).hexdigest()
        with self._local_transaction() as conn:
            previous = conn.execute(
                "SELECT checksum FROM schema_migrations WHERE name=%s", ("schema:postgres_partitions.sql",)
            ).fetchone()
            if previous is None:
                conn.execute(script, prepare=False)
                conn.execute(
                    "INSERT INTO schema_migrations VALUES(%s,%s,%s)",
                    ("schema:postgres_partitions.sql", checksum, str(time.time())),
                )
            elif previous["checksum"] != checksum:
                raise RuntimeError("分区基座迁移内容发生变化，需新增迁移版本")

    @contextmanager
    def _local_transaction(self):
        """init 期独立连接（池未就绪阶段的 DDL；autocommit 显式提交）。"""
        with psycopg.connect(self.dsn, autocommit=True, row_factory=dict_row) as conn:
            yield conn

    @contextmanager
    def _connection(self):
        active = getattr(self._local, "connection", None)
        if active is not None:
            yield active
        else:
            with self.pool.connection() as conn:
                yield conn

    @contextmanager
    def transaction(self, lock_key=None):
        outer = getattr(self._local, "connection", None) is None
        previous_authority = getattr(self._local, "authorized_fence", None)
        with self._connection() as conn:
            if outer:
                self._local.connection = conn
                self._local.hooks = []
            hooks = []
            self._local.hooks.append(hooks)
            committed = False
            try:
                with conn.transaction():
                    tenant_ctx = get_tenant()
                    if tenant_ctx is not None:  # RLS（chg-011 R4）：事务本地租户设置；未设=策略拒绝（fail-closed）
                        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_ctx.tenant_id,))
                    self._local.tenant_applied = tenant_ctx.tenant_id if tenant_ctx is not None else ""
                    if lock_key:
                        lock = int.from_bytes(hashlib.sha256(lock_key.encode()).digest()[:8], "big", signed=True)
                        conn.execute("SELECT pg_advisory_xact_lock(%s)", (lock,))
                    fence = getattr(self._local, "fence", None)
                    if fence:
                        self.assert_lease(*fence)
                    yield Session(self, conn)
                committed = True
            finally:
                self._local.authorized_fence = previous_authority
                self._local.hooks.pop()
                if outer:
                    self._local.connection = None
                elif committed:
                    self._local.hooks[-1].extend(hooks)
            if outer and committed:
                for callback in hooks:
                    callback()

    def _sync_tenant(self, conn):
        """事务内 set_tenant 晚于事务开始（如 configure 先开事务再 _live）时补同步 app.tenant_id。

        SET LOCAL 作用域=当前事务；contextvar 变化后每查询对账一次（不一致才补一条
        set_config，正常路径零额外往返）。空串=显式清空，保持 fail-closed。
        """
        tenant_ctx = get_tenant()
        want = tenant_ctx.tenant_id if tenant_ctx is not None else ""
        if want != getattr(self._local, "tenant_applied", None):
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (want,))
            self._local.tenant_applied = want

    def execute(self, sql, params=()):
        if getattr(self._local, "fence", None):
            with self.transaction() as session:
                return session.execute(sql, params)
        if getattr(self._local, "connection", None) is not None:
            self._sync_tenant(self._local.connection)
            with self._connection() as conn:
                return Session(self, conn).execute(sql, params)
        with self.transaction() as session:  # RLS（chg-011 R4）：租户上下文须在事务内 SET LOCAL
            return session.execute(sql, params)

    def query(self, sql, params=()):
        if getattr(self._local, "connection", None) is not None:
            self._sync_tenant(self._local.connection)
            with self._connection() as conn:
                return Session(self, conn).execute(sql, params).fetchall()
        with self.transaction() as session:  # RLS（chg-011 R4）：同上——读路径也须带租户上下文
            return session.execute(sql, params).fetchall()

    def after_commit(self, callback):
        if getattr(self._local, "connection", None) is not None:
            self._local.hooks[-1].append(callback)
        else:
            callback()

    @contextmanager
    def fenced(self, task_id, owner, authorize=None):
        previous = getattr(self._local, "fence", None)
        self._local.fence = (task_id, owner, authorize)
        try:
            yield
        finally:
            self._local.fence = previous

    def assert_lease(self, task_id, owner, authorize=None):
        row = self._local.connection.execute(
            "SELECT lease_owner,lease_expires_at FROM tasks WHERE id=%s FOR UPDATE", (task_id,)
        ).fetchone()
        if row is None or row["lease_owner"] != owner or (row["lease_expires_at"] or 0) <= time.time():
            raise LeaseLost(f"任务租约失效: {task_id}")
        authority = (task_id, owner, authorize)
        if (
            authorize is not None
            and not getattr(self._local, "authorizing", False)
            and getattr(self._local, "authorized_fence", None) != authority
        ):
            self._local.authorizing = True
            try:
                authorize()
                self._local.authorized_fence = authority
            finally:
                self._local.authorizing = False

    def for_update(self, sql, skip_locked=False):
        return sql + (" FOR UPDATE SKIP LOCKED" if skip_locked else " FOR UPDATE")

    def ensure_schema(self, path):
        path = ASSETS / path.name.replace("sqlite_", "postgres_")
        script = path.read_text()
        self._migration("schema:" + path.name, script)

    def _migration(self, name, script):
        checksum = hashlib.sha256(script.encode()).hexdigest()
        with self.transaction(lock_key="schema-migration") as session:
            session.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations(name TEXT PRIMARY KEY, checksum TEX"
                "T NOT NULL, applied_at TEXT NOT NULL)"
            )
            previous = session.execute("SELECT checksum FROM schema_migrations WHERE name=?", (name,)).fetchone()
            if previous:
                if previous["checksum"] != checksum:
                    raise RuntimeError(f"已应用迁移内容被修改: {name}")
                return
            session.conn.execute(script, prepare=False)
            session.execute("INSERT INTO schema_migrations VALUES(?,?,?)", (name, checksum, str(time.time())))

    def migrate(self, directory):
        for path in sorted(Path(directory).glob("*.sql")):
            self._migration(path.name, path.read_text())

    def fulltext_store(self):
        return PostgresFullTextStore(self)

    def vector_store(self):
        return PostgresVectorStore(self)

    def close(self):
        self.pool.close()

    def backup(self, target):
        import os
        import subprocess

        from psycopg.conninfo import conninfo_to_dict

        config = conninfo_to_dict(self.dsn)
        names = {
            "host": "PGHOST",
            "port": "PGPORT",
            "user": "PGUSER",
            "password": "PGPASSWORD",
            "dbname": "PGDATABASE",
            "sslmode": "PGSSLMODE",
        }
        env = {**os.environ, **{names[k]: str(v) for k, v in config.items() if k in names}}
        subprocess.run(["pg_dump", "--format=custom", "--file", str(target)], env=env, check=True)
        return target


class PostgresFullTextStore(SqliteFullTextStore):
    def search(self, ns, query, k=10, eligible=None):
        tokens = list(dict.fromkeys(_cjk_bigrams(query)))[:256]
        if not tokens:
            return []
        restriction = f" AND doc_id IN ({eligible[0]})" if eligible else ""
        rows = self.db.query(
            "SELECT doc_id,ts_rank_cd(tokens,q) AS score FROM fts_docs, "
            "to_tsquery('simple',?) AS q WHERE ns=? AND tokens @@ q"
            + restriction
            + " ORDER BY score DESC,doc_id LIMIT ?",
            (" | ".join(tokens), ns, *(eligible[1] if eligible else ()), k),
        )
        return [{"id": row["doc_id"], "score": float(row["score"])} for row in rows]


class PostgresVectorStore:
    def __init__(self, db):
        self.db = db

    def upsert(self, ns, vecs):
        import math

        for doc_id, vector in vecs:
            if len(vector) != self.db.dimensions or not all(math.isfinite(v) for v in vector) or not any(vector):
                raise ValueError("向量维数/数值与已配置索引不符")
            self.db.execute(
                "INSERT INTO vectors(ns,doc_id,vec,embedding) VALUES(?,?,?,?::vector) ON CONFLICT(ns,doc_id) "
                "DO UPDATE SET vec=excluded.vec,embedding=excluded.embedding",
                (ns, doc_id, vec_to_blob(vector), str(vector)),
            )

    def remove(self, ns, doc_id):
        return self.db.execute("DELETE FROM vectors WHERE ns=? AND doc_id=?", (ns, doc_id)).rowcount

    def search(self, ns, query, k=10, eligible=None):
        if len(query) != self.db.dimensions:
            raise ValueError("查询向量维数与索引不符")
        restriction = f" AND doc_id IN ({eligible[0]})" if eligible else ""
        with self.db.transaction() as session:
            session.execute("SET LOCAL hnsw.iterative_scan = 'strict_order'")
            rows = session.execute(
                "SELECT doc_id,1-(embedding <=> ?::vector) AS score FROM vectors WHERE ns=? "
                f"AND vector_dims(embedding)={self.db.dimensions}"
                + restriction
                + f" ORDER BY embedding::vector({self.db.dimensions}) <=> ?::vector LIMIT ?",
                (str(query), ns, *(eligible[1] if eligible else ()), str(query), k),
            ).fetchall()
        return [{"id": row["doc_id"], "score": float(row["score"])} for row in rows]
