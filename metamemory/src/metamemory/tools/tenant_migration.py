"""租户迁移工具（chg-019，ADR-012 运维面）：export / import / switch 三动词。

L1 触发条件（>50 万租户）到来之前必须就绪的 cell 间搬迁能力：
- export：按 tenant_id 动态发现租户域表（information_schema/PRAGMA 自适应 schema 演进），
  逐行落 JSONL（每行 {"table","row"}；org_members 额外携带 personal_tenant_id=src 的成员行）；
- import：目标 cell 同序回放，INSERT ... ON CONFLICT DO NOTHING（幂等，可断点重跑）；
- switch：目录库 tenant_directory 行 upsert（psycopg=PG 目录 / sqlite3=开发目录）。

纪律：
- 导出/导入须用特权角色连接（PG 档为 bootstrap 管理员 DSN）——RLS FORCE 下
  跨租户搬迁（org_members 的 tenant_id=组织租户）无法用请求级租户上下文表达；
  工具是唯一合法的越墙面，动作全程落审计（操作者自行在审计面登记）。
- 搬迁窗口：源 cell 停写（维护模式）→ 排干在途任务 → export → import → switch →
  目标 cell 放量。工具不做双写，回滚=目录行切回 + 旧 cell 数据仍在。
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path

# 组织治理表不入 tenant_id 墙（见 postgres_rls.sql 注释）但搬迁语义仍按行搬运；
# tenants 注册表（id 列）随租户铸号行一并搬迁。
_EXCLUDE_TABLES = frozenset({"schema_migrations", "tenant_directory", "audit_log", "metering_events"})
_ORG_MEMBER_TABLE = "org_members"


def _tenant_tables_postgres(dsn: str) -> list[str]:
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        rows = conn.execute(
            "SELECT c.table_name FROM information_schema.columns c "
            "JOIN information_schema.tables t ON t.table_name=c.table_name AND t.table_schema='public' "
            "WHERE c.table_schema='public' AND c.column_name='tenant_id'"
        ).fetchall()
    return sorted({r["table_name"] for r in rows} - _EXCLUDE_TABLES)


def _tenant_tables_sqlite(db) -> list[str]:
    names = [r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")]
    out = []
    for name in sorted(set(names) - _EXCLUDE_TABLES):
        cols = {c["name"] for c in db.query(f"PRAGMA table_info({name})")}
        if "tenant_id" in cols:
            out.append(name)
    return out


def _fk_graph_sqlite(db, tables: list[str]) -> dict[str, set[str]]:
    """sqlite FK 图：PRAGMA foreign_key_list 逐表取父表（仅限表内集合）。"""
    graph: dict[str, set[str]] = {}
    for table in tables:
        parents = set()
        for fk in db.query(f"PRAGMA foreign_key_list({table})"):
            parent = fk["table"]
            if parent in tables:
                parents.add(parent)
        graph[table] = parents
    return graph


def _topo_order(tables: list[str], graph: dict[str, set[str]]) -> list[str]:
    """FK 拓扑序（父先子后）；环/未知退化为字典序稳定输出。"""
    ordered: list[str] = []
    state: dict[str, int] = {}  # 0=未访问 1=访问中 2=完成

    def visit(node: str):
        if state.get(node) == 2:
            return
        if state.get(node) == 1:  # 环（应不存在；自引用 FK 不入图）
            return
        state[node] = 1
        for parent in sorted(graph.get(node, ())):
            if parent in state or parent in tables:
                visit(parent)
        state[node] = 2
        ordered.append(node)

    for name in sorted(tables):
        visit(name)
    return ordered


def dict_row_factory():
    from psycopg.rows import dict_row

    return dict_row


_B64_MARK = "__b64__"


def _encode_cell(value):
    """JSONL 单元格编码：BLOB/bytes → base64 标记串（导入对称解码）。"""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return _B64_MARK + base64.b64encode(bytes(value)).decode("ascii")
    return value


def _decode_row(row: dict) -> dict:
    return {
        k: (base64.b64decode(v[len(_B64_MARK) :]) if isinstance(v, str) and v.startswith(_B64_MARK) else v)
        for k, v in row.items()
    }


def export_tenant(db, tenant_id: str, out_path: str | Path) -> dict:
    """导出租户全部域行为 JSONL；返回 {table: 行数} 清单。

    自设租户上下文（RLS FORCE 下 app 角色同样可跑：墙内行自租户可读，
    org 豁免表恒可见）；特权角色连接则上下文只是冗余。
    """
    from metamemory_framework.security.context import make_tenant, set_tenant

    set_tenant(make_tenant(tenant_id, tenant_id, "migration"))
    dialect = getattr(db, "dialect", "sqlite")
    tables = _tenant_tables_postgres(db.dsn) if dialect == "postgres" else _tenant_tables_sqlite(db)
    counts: dict[str, int] = {}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for table in tables:
            if table == _ORG_MEMBER_TABLE:
                # 组织成员行双键语义：tenant_id=组织租户（搬迁组织时随行）或
                # personal_tenant_id=个人租户（搬迁个人时随成员身份走）。
                rows = db.query(
                    f"SELECT * FROM {table} WHERE tenant_id=? OR personal_tenant_id=?", (tenant_id, tenant_id)
                )
            else:
                rows = db.query(f"SELECT * FROM {table} WHERE tenant_id=?", (tenant_id,))
            counts[table] = len(rows)
            for row in rows:
                payload = {k: _encode_cell(v) for k, v in dict(row).items()}
                fh.write(json.dumps({"table": table, "row": payload}, ensure_ascii=False) + "\n")
            if table == _ORG_MEMBER_TABLE and rows:
                # 成员行引用的 orgs 父行随迁（组织本身留在源 cell 时保证目标 FK 可满足）
                org_ids = sorted({r["tenant_id"] for r in rows if r["tenant_id"] != tenant_id})
                for org_id in org_ids:
                    org_rows = db.query("SELECT * FROM orgs WHERE tenant_id=?", (org_id,))
                    counts.setdefault("orgs:referenced", 0)
                    counts["orgs:referenced"] += len(org_rows)
                    for org_row in org_rows:
                        payload = {k: _encode_cell(v) for k, v in dict(org_row).items()}
                        fh.write(json.dumps({"table": "orgs", "row": payload}, ensure_ascii=False) + "\n")
    return counts


def import_tenant(db, in_path: str | Path, tenant_id: str | None = None) -> dict:
    """从 JSONL 回放租户行（幂等：冲突跳过）；返回 {table: 写入行数}。

    tenant_id 提供时自设租户上下文（RLS WITH CHECK：墙内行 tenant_id=src 可写）；
    未提供时从首行 tenant_id 推断（PG 档必须能推断，否则 WITH CHECK 全拒）。
    """
    from metamemory_framework.security.context import make_tenant, set_tenant

    counts: dict[str, int] = {}
    path = Path(in_path)
    if not path.exists():
        raise FileNotFoundError(str(path))
    lines = path.read_text(encoding="utf-8").splitlines()
    # 按表分组批量写入（单事务/表；冲突行跳过不阻断）；BLOB 标记串对称解码
    by_table: dict[str, list[dict]] = {}
    for line in lines:
        if not line.strip():
            continue
        entry = json.loads(line)
        by_table.setdefault(entry["table"], []).append(_decode_row(entry["row"]))
    if tenant_id is None and by_table:
        for rows in by_table.values():
            if rows and rows[0].get("tenant_id"):
                tenant_id = rows[0]["tenant_id"]
                break
    if tenant_id:
        set_tenant(make_tenant(tenant_id, tenant_id, "migration"))
    # FK 拓扑序（父先子后）：sqlite 用 PRAGMA 图；非 sqlite 目标退化为已知主表优先
    if getattr(db, "dialect", "sqlite") == "sqlite":
        graph = _fk_graph_sqlite(db, list(by_table.keys()))
        ordered_tables = _topo_order(list(by_table.keys()), graph)
    else:
        parents_first = ("tenants", "orgs", "memory_episodes", "memory_entries", "entities")
        ordered_tables = sorted(by_table, key=lambda t: (t not in parents_first, t))
    for table in ordered_tables:
        rows = by_table[table]
        written = 0
        with db.transaction():
            for row in rows:
                cols = list(row.keys())
                marks = ",".join("?" for _ in cols)
                sql = f"INSERT INTO {table}({','.join(cols)}) VALUES({marks}) ON CONFLICT DO NOTHING"
                cursor = db.execute(sql, tuple(row.values()))
                # ON CONFLICT DO NOTHING：rowcount=1 实写 / 0 冲突跳过——真实计数供审计核对
                written += int(getattr(cursor, "rowcount", 0) or 0)
        counts[table] = written
    return counts


def switch_directory(directory_dsn: str, tenant_id: str, cell_id: str) -> None:
    """目录行 upsert：搬迁收口的原子切流点（回滚=再切回）。"""
    if directory_dsn.startswith("postgresql://") or directory_dsn.startswith("postgres://"):
        import psycopg

        from metamemory_framework.routing.directory import TenantDirectory

        TenantDirectory.ensure_table(directory_dsn)
        with psycopg.connect(directory_dsn) as conn:
            conn.execute(
                "INSERT INTO tenant_directory(tenant_id,cell_id,updated_at) VALUES(%s,%s,%s) "
                "ON CONFLICT(tenant_id) DO UPDATE SET cell_id=EXCLUDED.cell_id, updated_at=EXCLUDED.updated_at",
                (tenant_id, cell_id, time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())),
            )
            conn.commit()
        return
    import sqlite3

    with sqlite3.connect(directory_dsn) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS tenant_directory("
            "tenant_id TEXT PRIMARY KEY, cell_id TEXT NOT NULL, "
            "home_region TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '')"
        )
        conn.execute(
            "INSERT INTO tenant_directory(tenant_id,cell_id,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(tenant_id) DO UPDATE SET cell_id=excluded.cell_id, updated_at=excluded.updated_at",
            (tenant_id, cell_id, time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())),
        )
        conn.commit()


def register_directory(directory_dsn: str, assignments: list[tuple[str, str]]) -> int:
    """新租户批量注册进目录（cell 模式 fail-closed 要求先注册）。"""
    for tenant_id, cell_id in assignments:
        switch_directory(directory_dsn, tenant_id, cell_id)
    return len(assignments)
