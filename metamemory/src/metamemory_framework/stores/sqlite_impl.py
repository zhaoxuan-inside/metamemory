"""SQLite Store 槽位实现（ADR-004 lite 档必需槽位的真实现；T-024/T-025 lite 侧）。

SqliteDb = 进程内唯一连接（单容器语义）+ 全语句互斥（FUSE/网络盘上跨连接文件锁
不可靠，单连接从根本上消除竞争；个人规模瓶颈在 LLM 不在 SQL）。
本模块只承载框架表（schemas/sqlite_framework_tables.sql）；核心表由 domain.persist 装载。
infra 技术动作（豁免五段，_00.conventions.signature_exemptions）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import threading
import time
from array import array
from pathlib import Path

from ..resources import asset_path

FRAMEWORK_SCHEMA = asset_path("schemas/sqlite_framework_tables.sql")

_NOW = lambda: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())  # noqa: E731


class SqliteDb:
    """SQLite 连接管理：单共享连接（check_same_thread=False）+ 全语句互斥 + 幂等建表。"""

    dialect = "sqlite"

    def __init__(self, db_path: Path | str, schemas: list[Path] | None = None) -> None:
        path_str = str(db_path)
        if path_str != ":memory:":  # 测试可传 :memory:（无文件，实例隔离）
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            self.db_path = Path(":memory:")
        self._lock = threading.RLock()
        self._local = threading.local()
        self._tx_depth = 0
        self._commit_hooks: list[list] = []
        self._conn = sqlite3.connect(path_str, timeout=30.0, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        for schema in schemas or [FRAMEWORK_SCHEMA]:
            self._conn.executescript(Path(schema).read_text(encoding="utf-8"))
        if not schemas:
            # 运维数据面（chg-014）：随框架表装载（cell 指标/状态聚合）
            self._conn.executescript(
                Path(asset_path("schemas/sqlite_ops_tables.sql")).read_text(encoding="utf-8")
            )
        self._conn.commit()
        self.migrate(asset_path("migrations/framework"))

    def migrate(self, directory: Path) -> None:
        """顺序迁移并记录校验和；执行失败整体回滚，已应用脚本禁止原地修改。"""
        self.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, checksum TEXT NOT "
            "NULL, applied_at TEXT NOT NULL)"
        )
        for path in sorted(directory.glob("*.sql")):
            script = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(script.encode()).hexdigest()
            with self.transaction() as conn:
                previous = conn.execute("SELECT checksum FROM schema_migrations WHERE name=?", (path.name,)).fetchone()
                if previous:
                    if previous["checksum"] != checksum:
                        raise RuntimeError(f"已应用迁移内容被修改: {path.name}")
                    continue
                statement = ""
                for line in script.splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        conn.execute(statement)
                        statement = ""
                if statement.strip():
                    raise ValueError(f"迁移末尾存在不完整 SQL: {path.name}")
                conn.execute("INSERT INTO schema_migrations VALUES(?,?,?)", (path.name, checksum, _NOW()))

    def ensure_schema(self, schema_path: Path) -> None:
        """增量装载另一份 DDL（核心表与框架表分离迁移，ADR-002）。"""
        with self._lock:
            self._conn.executescript(Path(schema_path).read_text(encoding="utf-8"))
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def conn(self) -> sqlite3.Connection:
        return self._conn

    def execute(self, sql: str, params: tuple | list = ()) -> sqlite3.Cursor:
        fence = getattr(self._local, "fence", None)
        if fence is not None:
            with self.transaction():
                self.assert_lease(*fence)
                return self._conn.execute(sql, params)
        with self._lock:
            cur = self._conn.execute(sql, params)
            if not self._tx_depth:
                self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def for_update(self, sql, skip_locked=False):
        return sql

    def fulltext_store(self):
        return SqliteFullTextStore(self)

    def vector_store(self):
        return SqliteVectorStore(self)

    def transaction(self, lock_key=None):
        return _WriteTx(self)

    def assert_lease(self, task_id: str, owner: str, authorize=None) -> None:
        row = self._conn.execute("SELECT lease_owner, lease_expires_at FROM tasks WHERE id=?", (task_id,)).fetchone()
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

    def fenced(self, task_id: str, owner: str, authorize=None):
        from contextlib import contextmanager

        @contextmanager
        def guard():
            previous = getattr(self._local, "fence", None)
            self._local.fence = (task_id, owner, authorize)
            try:
                yield
            finally:
                self._local.fence = previous

        return guard()

    def after_commit(self, callback) -> None:
        """提交后发布进程内事件；回滚时丢弃，持久通知应在事务内写 outbox。"""
        with self._lock:
            if self._tx_depth:
                self._commit_hooks[-1].append(callback)
            else:
                callback()


class _WriteTx:
    """写事务上下文：显式 BEGIN IMMEDIATE … COMMIT/ROLLBACK（节点级原子提交用）。"""

    def __init__(self, db) -> None:
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        self.db._lock.acquire()
        self.depth = self.db._tx_depth
        self.previous_authority = getattr(self.db._local, "authorized_fence", None)
        try:
            self.db._conn.execute("BEGIN IMMEDIATE" if not self.depth else f"SAVEPOINT tx_{self.depth}")
            self.db._tx_depth += 1
            self.db._commit_hooks.append([])
            fence = getattr(self.db._local, "fence", None)
            if fence is not None:
                self.db.assert_lease(*fence)
        except BaseException:
            if self.db._tx_depth > self.depth:
                self.db._tx_depth -= 1
                self.db._commit_hooks.pop()
            if not self.depth:
                self.db._conn.rollback()
            else:
                self.db._conn.execute(f"ROLLBACK TO SAVEPOINT tx_{self.depth}")
                self.db._conn.execute(f"RELEASE SAVEPOINT tx_{self.depth}")
            self.db._local.authorized_fence = self.previous_authority
            self.db._lock.release()
            raise
        conn: sqlite3.Connection = self.db._conn
        return conn

    def __exit__(self, exc_type, _exc, _tb) -> None:
        hooks = self.db._commit_hooks.pop()
        self.db._tx_depth -= 1
        try:
            if self.depth:
                if exc_type is not None:
                    self.db._conn.execute(f"ROLLBACK TO SAVEPOINT tx_{self.depth}")
                self.db._conn.execute(f"RELEASE SAVEPOINT tx_{self.depth}")
                if exc_type is None:
                    self.db._commit_hooks[-1].extend(hooks)
            elif exc_type is None:
                self.db._conn.commit()
            else:
                self.db._conn.rollback()
        except BaseException:
            if self.db._tx_depth > self.depth:
                self.db._tx_depth -= 1
                self.db._commit_hooks.pop()
            if not self.depth:
                self.db._conn.rollback()
            raise
        finally:
            self.db._local.authorized_fence = self.previous_authority
            self.db._lock.release()
        if not self.depth and exc_type is None:
            for callback in hooks:
                callback()


class LeaseLost(RuntimeError):
    """过期 worker 不再有权写入业务数据或检查点。"""


def vec_to_blob(vec: list[float]) -> bytes:
    return array("f", vec).tobytes()


def blob_to_vec(blob: bytes | None) -> list[float] | None:
    if not blob:
        return None
    floats = array("f")
    floats.frombytes(blob)
    return floats.tolist()


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _cosine(a: list[float], b: list[float]) -> float:
    a_norm = sum(x * x for x in a) ** 0.5 or 1.0
    b_norm = sum(x * x for x in b) ** 0.5 or 1.0
    return sum(x * y for x, y in zip(a, b, strict=True)) / (a_norm * b_norm)


class SqliteTaskQueue:
    """任务队列槽位（SQLite CAS 实现）：入队 + 租约认领 + 过期重派（T-024 lite 侧）。

    认领 = 单条 UPDATE 原子完成（等价 PG SKIP LOCKED 的 SQLite CAS 语义）；
    租约过期（lease_expires_at < now）的 claimed 项可被重新认领——worker 死亡自动重派。
    """

    def __init__(self, db) -> None:
        self.db = db

    def enqueue(self, queue: str, item: dict) -> int:
        cur = self.db.execute(
            "INSERT INTO queue_items(queue, payload, created_at) VALUES(?,?,?)", (queue, _dump(item), _NOW())
        )
        return int(cur.lastrowid or 0)

    def poll(self, queue: str, limit: int = 1, owner: str = "worker", lease_seconds: int = 90) -> list[dict]:
        """CAS 认领：pending（或租约过期的 claimed）按序认领并续租。"""
        now = time.time()
        claimed: list[dict] = []
        with self.db.transaction() as conn:
            rows = conn.execute(
                (
                    "SELECT id, payload, attempts FROM queue_items WHERE queue=? AND ( status='pending' OR "
                    "(status='claimed' AND (lease_expires_at IS NULL OR lease_expires_at<?))) AND "
                    "(next_retry_at IS NULL OR next_retry_at<=?) ORDER BY id LIMIT ?"
                ),
                (queue, now, _NOW(), limit),
            ).fetchall()
            for row in rows:
                conn.execute(
                    (
                        "UPDATE queue_items SET status='claimed', lease_owner=?, lease_expires_at=?, "
                        "attempts=attempts+1 WHERE id=?"
                    ),
                    (owner, now + lease_seconds, row["id"]),
                )
                claimed.append(
                    {
                        **json.loads(row["payload"]),
                        "_id": row["id"],
                        "_attempts": row["attempts"] + 1,
                        "_lease_expires": now + lease_seconds,
                        "_owner": owner,
                    }
                )
        return claimed

    def ack(self, item_id: int) -> None:
        self.db.execute("UPDATE queue_items SET status='done' WHERE id=?", (item_id,))

    def nack(self, item_id: int, retry_backoff_seconds: int = 5, dead_after: int = 5) -> None:
        """认领失败：累计失败次数，退避重派；超过 dead_after 次进死态（显式失败，不静默丢弃）。"""
        self.db.execute("UPDATE queue_items SET attempts=attempts+1 WHERE id=?", (item_id,))
        row = self.db.query("SELECT attempts FROM queue_items WHERE id=?", (item_id,))
        if row and int(row[0]["attempts"]) >= dead_after:
            self.db.execute("UPDATE queue_items SET status='dead', lease_owner=NULL WHERE id=?", (item_id,))
            return
        retry_at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + retry_backoff_seconds))
        self.db.execute(
            (
                "UPDATE queue_items SET status='pending', lease_owner=NULL, lease_expires_at=NULL, "
                "next_retry_at=? WHERE id=?"
            ),
            (retry_at, item_id),
        )

    def depth(self, queue: str) -> int:
        row = self.db.query(
            "SELECT COUNT(*) AS n FROM queue_items WHERE queue=? AND status IN ('pending','claimed')", (queue,)
        )
        return int(row[0]["n"])


class SqliteCallCache:
    """外部调用缓存（T-025）：llm_calls 表持久化——崩溃重启后同键命中，不重复付费。"""

    def __init__(self, db) -> None:
        self.db = db
        self.hits = 0
        self.misses = 0

    def scoped(self, tenant_id: str, inference: dict):
        # 同文输入也不能跨租户/供应商/模型复用结果或计量。
        identity = {k: inference.get(k) for k in ("base_url", "model", "embedding_model", "rerank_model")}
        namespace = tenant_id + ":" + self.input_hash(identity)
        return ScopedCallCache(self, namespace)

    @staticmethod
    def input_hash(payload) -> str:
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode()).hexdigest()[:16]

    def lookup(self, node_id: str, input_hash: str, prompt_version: str) -> dict | None:
        rows = self.db.query(
            "SELECT response FROM llm_calls WHERE node_id=? AND input_hash=? AND prompt_version=?",
            (node_id, input_hash, prompt_version),
        )
        if not rows or rows[0]["response"] is None:
            self.misses += 1
            return None
        self.hits += 1
        loaded: dict | None = _load(rows[0]["response"], {})
        return loaded

    def store(
        self,
        node_id: str,
        input_hash: str,
        prompt_version: str,
        response: dict,
        step: str = "",
        provider: str = "",
        model: str = "",
        cost_tokens: int = 0,
        task_id: str | None = None,
    ) -> None:
        self.db.execute(
            (
                "INSERT INTO llm_calls(task_id, node_id, step, input_hash, prompt_version, provid"
                "er, model, response, cost_tokens, created_at) VALUES(?,?,?,?,?,?,?,?,?,?) ON CON"
                "FLICT(node_id,input_hash,prompt_version) DO NOTHING"
            ),
            (task_id, node_id, step, input_hash, prompt_version, provider, model, _dump(response), cost_tokens, _NOW()),
        )


class ScopedCallCache:
    """为真实持久缓存绑定调用身份，所有查找仍由 SQLite 完成。"""

    input_hash = staticmethod(SqliteCallCache.input_hash)

    def __init__(self, cache: SqliteCallCache, namespace: str):
        self.cache, self.namespace = cache, namespace

    def lookup(self, node_id, input_hash, prompt_version):
        return self.cache.lookup(f"{self.namespace}:{node_id}", input_hash, prompt_version)

    def store(self, node_id, input_hash, prompt_version, response, **kwargs):
        return self.cache.store(f"{self.namespace}:{node_id}", input_hash, prompt_version, response, **kwargs)


def _load(text: str | None, default):
    if not text:
        return default
    return json.loads(text)


class SqliteFullTextStore:
    """全文槽位（SQLite FTS5 实现；full 档 = PG FTS+zhparser）。"""

    def __init__(self, db) -> None:
        self.db = db

    def index(self, ns: str, doc_id: str, text: str) -> None:
        # FTS5 unicode61 不切 CJK：索引与查询统一走 bigram 空格串（同构变换保证命中）
        with self.db.transaction():
            self.db.execute("DELETE FROM fts_docs WHERE ns=? AND doc_id=?", (ns, doc_id))
            self.db.execute(
                "INSERT INTO fts_docs(ns, doc_id, text) VALUES(?,?,?)",
                (ns, doc_id, " ".join(_cjk_bigrams(text))),
            )

    def remove(self, ns: str, doc_id: str) -> int:
        """硬遗忘级联：索引同步移除（唯一真删除不留残迹）。"""
        cur = self.db.execute("DELETE FROM fts_docs WHERE ns=? AND doc_id=?", (ns, doc_id))
        removed: int = cur.rowcount
        return removed

    def search(self, ns: str, query: str, k: int = 10, eligible: tuple | None = None) -> list[dict]:
        tokens = _cjk_bigrams(query)
        if not tokens:
            return []
        restriction = f" AND doc_id IN ({eligible[0]})" if eligible else ""
        rows = self.db.query(
            "SELECT doc_id, bm25(fts_docs) AS rank FROM fts_docs WHERE fts_docs MATCH ? AND ns=?"
            + restriction
            + " ORDER BY rank LIMIT ?",
            (" OR ".join('"' + token + '"' for token in tokens), ns, *(eligible[1] if eligible else ()), k),
        )
        return [{"id": row["doc_id"], "score": round(1.0 / (1.0 + max(0.0, row["rank"])), 6)} for row in rows]


class SqliteGraphStore:
    """图谱槽位（邻接表 + BFS walk；full 档 = 递归 CTE/图库）。"""

    def __init__(self, db) -> None:
        self.db = db

    def upsert_edge(self, src: str, dst: str, edge_type: str, props: dict) -> None:
        self.db.execute(
            (
                "INSERT INTO graph_edges(src, dst, edge_type, props) VALUES(?,?,?,?) ON CONFLICT("
                "src,dst,edge_type) DO UPDATE SET props=excluded.props"
            ),
            (src, dst, edge_type, _dump(props)),
        )

    def remove_node(self, node_id: str) -> int:
        cur = self.db.execute("DELETE FROM graph_edges WHERE src=? OR dst=?", (node_id, node_id))
        removed: int = cur.rowcount
        return removed

    def walk(self, src: str, edge_types: list[str], depth: int = 2) -> list[dict]:
        seen: set[str] = {src}
        frontier = [src]
        walked: list[dict] = []
        placeholders = ",".join("?" for _ in edge_types) or "''"
        for _ in range(max(1, depth)):
            if not frontier:
                break
            marks = ",".join("?" for _ in frontier)
            rows = self.db.query(
                f"SELECT src, dst, edge_type, props FROM graph_edges"
                f" WHERE src IN ({marks}) AND edge_type IN ({placeholders})",
                (*frontier, *edge_types),
            )
            frontier = []
            for row in rows:
                if row["dst"] in seen:
                    continue
                seen.add(row["dst"])
                walked.append(
                    {"src": row["src"], "dst": row["dst"], "edge_type": row["edge_type"], **_load(row["props"], {})}
                )
                frontier.append(row["dst"])
        return walked


class SqliteVectorStore:
    """向量槽位（向量落库 + 内存余弦；full 档 = pgvector）。库重启向量不丢。"""

    def __init__(self, db) -> None:
        self.db = db

    def upsert(self, ns: str, vecs: list[tuple[str, list[float]]]) -> None:
        for doc_id, vec in vecs:
            self.db.execute(
                (
                    "INSERT INTO vectors(ns, doc_id, vec) VALUES(?,?,?) ON CONFLICT(ns,doc_id) DO UPD"
                    "ATE SET vec=excluded.vec"
                ),
                (ns, doc_id, vec_to_blob(vec)),
            )

    def remove(self, ns: str, doc_id: str) -> int:
        cur = self.db.execute("DELETE FROM vectors WHERE ns=? AND doc_id=?", (ns, doc_id))
        removed: int = cur.rowcount
        return removed

    def search(self, ns: str, query: list[float], k: int = 10, eligible: tuple | None = None) -> list[dict]:
        import heapq

        restriction = f" AND doc_id IN ({eligible[0]})" if eligible else ""

        def rows():
            after = ""
            while True:
                page = self.db.query(
                    "SELECT doc_id, vec FROM vectors WHERE ns=? AND doc_id>?"
                    + restriction
                    + " ORDER BY doc_id LIMIT 256",
                    (ns, after, *(eligible[1] if eligible else ())),
                )
                if not page:
                    return
                yield from page
                after = page[-1]["doc_id"]

        scored = heapq.nlargest(
            k,
            (
                (_cosine(query, vec), row["doc_id"])
                for row in rows()
                if (vec := blob_to_vec(row["vec"])) is not None and len(vec) == len(query)
            ),
        )
        return [{"id": doc_id, "score": round(score, 6)} for score, doc_id in scored]


class SqliteLockStore:
    """锁槽位（SQLite CAS：INSERT/DELETE 原子 + TTL 过期）。"""

    def __init__(self, db) -> None:
        self.db = db

    def acquire(self, key: str, ttl_seconds: int) -> bool:
        now = time.time()
        with self.db.transaction() as conn:
            row = conn.execute("SELECT expires_at FROM locks WHERE key=?", (key,)).fetchone()
            if row is not None and row["expires_at"] > now:
                return False
            conn.execute(
                (
                    "INSERT INTO locks(key, owner, expires_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDA"
                    "TE SET owner=excluded.owner,expires_at=excluded.expires_at"
                ),
                (key, f"{time.time_ns()}", now + ttl_seconds),
            )
        return True

    def release(self, key: str) -> None:
        self.db.execute("DELETE FROM locks WHERE key=?", (key,))


class FsObjectStore:
    """对象槽位（本地 FS；full 档 = MinIO/S3）。必需槽位——本地目录即真源。"""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, bucket: str, key: str, data: bytes) -> None:
        path = self._path(bucket, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, bucket: str, key: str) -> bytes:
        return self._path(bucket, key).read_bytes()

    def _path(self, bucket: str, key: str) -> Path:
        root = self.root.resolve()
        if Path(bucket).is_absolute() or Path(key).is_absolute():
            raise ValueError("对象路径必须是相对路径")
        path = (root / bucket / key).resolve()
        if not path.is_relative_to(root):
            raise ValueError("对象路径不能越过数据目录")
        return path


def sign_webhook(payload: bytes, secret: str) -> str:
    """Webhook 签名（HMAC-SHA256）：接收方可验来源。"""
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def _cjk_bigrams(text: str) -> list[str]:
    """查询词元：ASCII 词整词 + CJK 连串转 bigram（FTS5 unicode61 的中文等价命中）。"""
    tokens: list[str] = []
    for word in text.lower().split():
        cjk_run = "".join(ch for ch in word if "\u4e00" <= ch <= "\u9fa5")
        ascii_run = "".join(ch for ch in word if ch.isascii() and ch.isalnum())
        if len(cjk_run) == 1:
            tokens.append(cjk_run)
        else:
            tokens.extend(a + b for a, b in zip(cjk_run, cjk_run[1:], strict=False))
        if ascii_run:
            tokens.append(ascii_run)
    return tokens
