"""Store 接口族 9 槽位（A10 / ADR-004）：一切外部组件的唯一接口面。

部署档位 = 槽位预设；允许缺失降级（DataStore/FullText/Graph/Object 为必需槽位）。
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DataStore(Protocol):
    """必需槽位：PG（full）/ SQLite（lite）。"""

    def execute(self, sql: str, params: dict | None = None) -> list[dict]: ...

    def transaction(self) -> Any: ...


@runtime_checkable
class VectorStore(Protocol):
    def upsert(self, ns: str, vecs: list[tuple[str, list[float]]]) -> None: ...

    def search(self, ns: str, query: list[float], k: int) -> list[dict]: ...

    def remove(self, ns: str, doc_id: str) -> int: ...


@runtime_checkable
class FullTextStore(Protocol):
    """必需槽位：PG FTS+zhparser / SQLite FTS5。"""

    def index(self, ns: str, doc_id: str, text: str) -> None: ...

    def search(self, ns: str, query: str, k: int) -> list[dict]: ...

    def remove(self, ns: str, doc_id: str) -> int: ...


@runtime_checkable
class GraphStore(Protocol):
    """必需槽位：邻接表 + 递归 CTE。"""

    def upsert_edge(self, src: str, dst: str, edge_type: str, props: dict) -> None: ...

    def walk(self, src: str, edge_types: list[str], depth: int) -> list[dict]: ...

    def remove_node(self, node_id: str) -> int: ...


@runtime_checkable
class TaskQueue(Protocol):
    def enqueue(self, queue: str, item: dict) -> str: ...

    def poll(self, queue: str, limit: int = 1) -> list[dict]: ...


@runtime_checkable
class CacheStore(Protocol):
    def get(self, key: str) -> Any: ...

    def set(self, key: str, value: Any, ttl_seconds: int | None = None) -> None: ...

    def invalidate_tag(self, tag: str) -> None: ...


@runtime_checkable
class LockStore(Protocol):
    def acquire(self, key: str, ttl_seconds: int) -> bool: ...

    def release(self, key: str) -> None: ...


@runtime_checkable
class ObjectStore(Protocol):
    """必需槽位：MinIO / 本地 FS。"""

    def put(self, bucket: str, key: str, data: bytes) -> None: ...

    def get(self, bucket: str, key: str) -> bytes: ...


@runtime_checkable
class PubSubStore(Protocol):
    def publish(self, channel: str, event: dict) -> None: ...

    def subscribe(self, channel: str, callback) -> None: ...


def json_text(dialect: str, column: str, key: str) -> str:
    """方言感知 JSON 文本取值（读策略 SQL 用；SQLite=json_extract / PG=jsonb 取键）。

    PG 侧 JSON 列声明为 TEXT（存 JSON 文本），先转 ::jsonb 再 ->> 取键——
    jsonb 列上该转型为 no-op，TEXT/JSONB 两种声明统一适用。
    """
    if dialect == "postgres":
        return f"(({column})::jsonb->>'{key}')"
    return f"json_extract({column}, '$.{key}')"


def json_each_values(dialect: str, column: str) -> tuple[str, str]:
    """方言感知 JSON 数组逐元素（EXISTS 值匹配用）：返回 (FROM 片段, 值引用)。

    SQLite=json_each(col)（text 直收）；PG=jsonb_array_elements_text——
    json_each(text) 在 PG 不存在（TEXT 列无隐式 json 转型），必须显式转 ::jsonb。
    """
    if dialect == "postgres":
        return f"jsonb_array_elements_text(({column})::jsonb) AS je(value)", "je.value"
    return f"json_each({column})", "value"
