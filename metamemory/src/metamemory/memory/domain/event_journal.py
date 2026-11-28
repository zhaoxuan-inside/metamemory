"""事件正本（v1.1 §3 P2）：内存面行镜像事件日志 + 投影重建。

捕获：双方言触发器（SQLite PRAGMA+json_object / PG plpgsql+to_jsonb）在内存面表上
以**行镜像**落 memory_events——同事务追加，崩溃安全；协议层的裸 SQL 写路径一并覆盖。
回放：按 seq 重放行镜像（DELETE 按 pk 删；其余 upsert 全行）——无需领域逻辑，
逐行精确还原。投影表（fts_docs/vectors/graph_edges/episode_lsh/episode_signatures）
明确排除：它们由各自重建器重建（P2"索引为投影"），不属于正本。
原文边界：行镜像与主库同安全域（episode content 落库即密文，事件日志不降级）。
"""

from __future__ import annotations

import json

# 内存面正本表（Tier A）：核心记忆面 + 治理态 + 包数据面核心；主键由安装期内省派生。
MEMORY_EVENT_TABLES = (
    # Tier A：核心记忆面 + 治理态
    "memory_episodes",
    "segments",
    "memory_entries",
    "memory_access",
    "episode_access",
    "association_edges",
    "entry_annotations",
    "memory_terms",
    "visibility_events",
    "published_items",
    "sensitive_permissions",
    "authorization_records",
    "profile_sources",
    "vision_rules",
    "conflict_queue",
    "intent_details",
    # Tier B：能力包数据面（document/social/network/theme/entities/委派）
    "documents",
    "document_sections",
    "document_meta",
    "social_relationships",
    "social_authorizations",
    "subject_edges",
    "theme_volumes",
    "entities",
    "entity_aliases",
    "entity_links",
    "episode_delegation",
    "delegation_mandates",
)


def _table_columns(db, table: str, dialect: str) -> list[str]:
    if dialect == "postgres":
        rows = db.query(
            "SELECT a.attname AS name FROM pg_attribute a "
            "JOIN pg_class c ON a.attrelid=c.oid JOIN pg_namespace n ON c.relnamespace=n.oid "
            "WHERE c.relname=%s AND n.nspname='public' AND a.attnum>0 AND NOT a.attisdropped "
            "ORDER BY a.attnum",
            (table,),
        )
        return [r["name"] for r in rows]
    rows = db.query(f"PRAGMA table_info({table})")
    return [r["name"] for r in rows]


def _table_pk(db, table: str, dialect: str) -> list[str]:
    if dialect == "postgres":
        rows = db.query(
            "SELECT a.attname AS name FROM pg_index i "
            "JOIN pg_class c ON i.indrelid=c.oid JOIN pg_namespace n ON c.relnamespace=n.oid "
            "JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=ANY(i.indkey) "
            "WHERE c.relname=%s AND n.nspname='public' AND i.indisprimary "
            "ORDER BY array_position(i.indkey, a.attnum)",
            (table,),
        )
        return [r["name"] for r in rows]
    rows = db.query(f"PRAGMA table_info({table})")
    ordered = sorted((r for r in rows if r["pk"]), key=lambda r: r["pk"])
    return [r["name"] for r in ordered]


def _pk_expr(cols: list[str], image: str) -> str:
    if len(cols) == 1:
        return f'{image}."{cols[0]}"'
    return " || '|' || ".join(f'{image}."{c}"' for c in cols)


_BLOB_MARK = "__mm_blob__"
_REAL_MARK = "__mm_real__"


def _sql_value(image: str, col: str) -> str:
    """SQLite json_object 的值守卫：blob → 标记+hex（json 不能装 blob）；
    real → 标记+%.17g 文本（json1 的 REAL 输出仅 ~15 位有效数字，往返丢精度，
    learned_at/weight 等毫秒时间戳必损）。回放侧按标记还原。"""
    return (
        f"CASE WHEN typeof({image}.\"{col}\")='blob' THEN '{_BLOB_MARK}'||hex({image}.\"{col}\") "
        f"WHEN typeof({image}.\"{col}\")='real' THEN '{_REAL_MARK}'||printf('%!.17g', {image}.\"{col}\") "
        f'ELSE {image}."{col}" END'
    )


def install_event_capture(db) -> None:
    """安装 memory_events + 内存面触发器（幂等；列/主键内省派生，模式演化后重装即刷新）。"""
    dialect = getattr(db, "dialect", "sqlite")
    if dialect == "postgres":
        db.execute(
            "CREATE TABLE IF NOT EXISTS memory_events ("
            "seq BIGSERIAL PRIMARY KEY, ts DOUBLE PRECISION NOT NULL, table_name TEXT NOT NULL, "
            "op TEXT NOT NULL, row_pk TEXT NOT NULL, row_data JSONB NOT NULL)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS memory_events_table_seq ON memory_events (table_name, seq)"
        )
        db.execute(
            "CREATE OR REPLACE FUNCTION memory_event_capture() RETURNS trigger LANGUAGE plpgsql AS $fn$"
            "DECLARE row_img jsonb; pk text := ''; i int := 0;"
            "BEGIN "
            "IF TG_OP = 'DELETE' THEN row_img := to_jsonb(OLD); ELSE row_img := to_jsonb(NEW); END IF;"
            "WHILE i < TG_NARGS LOOP "  # TG_ARGV 为 0 基数组
            "pk := pk || (CASE WHEN pk IS NULL OR pk = '' THEN '' ELSE '|' END) "
            "|| COALESCE(row_img ->> TG_ARGV[i], ''); "
            "i := i + 1; "
            "END LOOP;"
            "INSERT INTO memory_events (ts, table_name, op, row_pk, row_data) "
            "VALUES (EXTRACT(EPOCH FROM clock_timestamp()), TG_TABLE_NAME, TG_OP, COALESCE(pk, ''), row_img);"
            "RETURN NULL;"
            "END;"
            "$fn$"
        )
        for table in MEMORY_EVENT_TABLES:
            pk_cols = _table_pk(db, table, dialect)
            if not pk_cols:
                continue
            args = ", ".join(f"'{c}'" for c in pk_cols)
            db.execute(f'DROP TRIGGER IF EXISTS ev_{table}_aiud ON "{table}"')
            db.execute(
                f'CREATE TRIGGER ev_{table}_aiud AFTER INSERT OR UPDATE OR DELETE ON "{table}" '
                f"FOR EACH ROW EXECUTE FUNCTION memory_event_capture({args})"
            )
        return
    # SQLite：表内建 memory_events；逐表触发器由内省列生成 json_object 行镜像
    db.execute(
        "CREATE TABLE IF NOT EXISTS memory_events ("
        "seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, table_name TEXT NOT NULL, "
        "op TEXT NOT NULL, row_pk TEXT NOT NULL, row_data TEXT NOT NULL)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS memory_events_table_seq ON memory_events (table_name, seq)"
    )
    for table in MEMORY_EVENT_TABLES:
        cols = _table_columns(db, table, dialect)
        if not cols:
            continue
        pk_cols = _table_pk(db, table, dialect)
        if not pk_cols:
            continue
        for op, image in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            json_pairs = ", ".join(f"'{c}', {_sql_value(image, c)}" for c in cols)
            trigger = f"ev_{table}_{op.lower()}"
            db.execute(f"DROP TRIGGER IF EXISTS {trigger}")
            db.execute(
                f"CREATE TRIGGER {trigger} AFTER {op} ON \"{table}\" BEGIN "
                f"INSERT INTO memory_events (ts, table_name, op, row_pk, row_data) VALUES ("
                f"CAST(strftime('%s','now') AS REAL), '{table}', '{op}', {_pk_expr(pk_cols, image)}, "
                f"json_object({json_pairs})); END"
            )


def drop_event_capture(db) -> None:
    """拆除捕获（回放抑制）：重建器先拆后装，避免回放行触发二次事件。"""
    dialect = getattr(db, "dialect", "sqlite")
    for table in MEMORY_EVENT_TABLES:
        if dialect == "postgres":
            db.execute(f'DROP TRIGGER IF EXISTS ev_{table}_aiud ON "{table}"')
        else:
            for op in ("insert", "update", "delete"):
                db.execute(f"DROP TRIGGER IF EXISTS ev_{table}_{op}")


def read_events(db, after_seq: int = 0) -> list[dict]:
    """读取正本事件（seq 全序）；row_data 统一为 dict。"""
    events = []
    for row in db.query(
        "SELECT seq, ts, table_name, op, row_pk, row_data FROM memory_events WHERE seq > ? ORDER BY seq",
        (after_seq,),
    ):
        payload = row["row_data"]
        events.append(
            {
                "seq": row["seq"],
                "ts": row["ts"],
                "table_name": row["table_name"],
                "op": row["op"],
                "row_pk": row["row_pk"],
                "row_data": payload if isinstance(payload, dict) else json.loads(payload),
            }
        )
    return events


def wipe_plane(db) -> None:
    """抹掉内存面（仅重建操作用）：必须在捕获拆除窗口内执行——抹库不是状态变更，不入正本。

    逆序删（子表先于父表）+ 失败表延迟重试：FK 图不要求级联全覆盖。
    """
    pending = list(reversed(MEMORY_EVENT_TABLES))
    for _ in range(3):
        deferred = []
        for table in pending:
            try:
                db.execute(f'DELETE FROM "{table}"')
            except Exception as exc:  # FK 序未满足：下一轮再删
                if "FOREIGN KEY" not in str(exc):
                    raise
                deferred.append(table)
        if not deferred:
            return
        pending = deferred
    raise RuntimeError(f"内存面抹除未完成（FK 环?）: {pending}")


def replay_events(db, events: list[dict], reinstall: bool = True, wipe: bool = False) -> int:
    """把行镜像事件重放到目标库（正本 → 投影重建）。

    语义（与应用侧写法严格等价，禁用 REPLACE——其隐式删除会触发 FK 级联，
    摧毁已回放的子行）：INSERT=ON CONFLICT upsert；UPDATE=按 pk 更新；
    DELETE=按 pk 删除。回放期间捕获拆除（不产生二次事件）；wipe=True 先抹
    内存面（原地重建）；reinstall=True 时收尾重装捕获。返回重放事件数。
    """
    dialect = getattr(db, "dialect", "sqlite")
    drop_event_capture(db)
    if wipe:
        wipe_plane(db)
    applied = 0
    for event in events:
        table = event["table_name"]
        row = event["row_data"]
        op = event["op"]
        pk_cols = _table_pk(db, table, dialect)
        if op == "DELETE":
            where = " AND ".join(f'"{c}"=%s' for c in pk_cols)
            db.execute(f'DELETE FROM "{table}" WHERE {where}', [row[c] for c in pk_cols])
            applied += 1
            continue
        cols = [c for c in row if c in _table_columns(db, table, dialect)]
        decoded = {}
        for c in cols:
            v = row[c]
            if isinstance(v, str) and v.startswith(_BLOB_MARK):
                v = bytes.fromhex(v[len(_BLOB_MARK):])
            elif isinstance(v, str) and v.startswith(_REAL_MARK):
                v = float(v[len(_REAL_MARK):])
            decoded[c] = v
        non_pk = [c for c in cols if c not in pk_cols]
        if dialect == "postgres":
            if op == "UPDATE":
                sets = ", ".join(f'"{c}"=src."{c}"' for c in non_pk)
                where = " AND ".join(f'dst."{c}"=src."{c}"' for c in pk_cols)
                db.execute(
                    f'UPDATE "{table}" AS dst SET {sets} '
                    f'FROM (SELECT * FROM jsonb_populate_record(NULL::"{table}", %s::jsonb)) AS src '
                    f"WHERE {where}",
                    (json.dumps(row),),
                )
            else:
                if non_pk:
                    conflict = (
                        f" ON CONFLICT ({', '.join(pk_cols)}) DO UPDATE SET "
                        + ", ".join(f'"{c}"=EXCLUDED."{c}"' for c in non_pk)
                    )
                else:
                    conflict = f" ON CONFLICT ({', '.join(pk_cols)}) DO NOTHING"  # 全列主键表
                db.execute(
                    f'INSERT INTO "{table}" SELECT * FROM jsonb_populate_record(NULL::"{table}", %s::jsonb) '
                    + conflict,
                    (json.dumps(row),),
                )
        else:
            if op == "UPDATE":
                sets = ", ".join(f'"{c}"=?' for c in non_pk)
                where = " AND ".join(f'"{c}"=?' for c in pk_cols)
                db.execute(
                    f'UPDATE "{table}" SET {sets} WHERE {where}',
                    [decoded[c] for c in non_pk] + [decoded[c] for c in pk_cols],
                )
            else:
                marks = ", ".join("?" for _ in cols)
                if non_pk:
                    conflict = (
                        f" ON CONFLICT ({', '.join(pk_cols)}) DO UPDATE SET "
                        + ", ".join(f'"{c}"=excluded."{c}"' for c in non_pk)
                    )
                else:
                    conflict = f" ON CONFLICT ({', '.join(pk_cols)}) DO NOTHING"  # 全列主键表
                db.execute(
                    f'INSERT INTO "{table}" ({", ".join(f"\"{c}\"" for c in cols)}) VALUES ({marks}){conflict}',
                    [decoded[c] for c in cols],
                )
        applied += 1
    if reinstall:
        install_event_capture(db)
    return applied


def snapshot_plane(db) -> dict[str, list[dict]]:
    """内存面快照（重建一致性的比对基准）。"""
    snap: dict[str, list[dict]] = {}
    for table in MEMORY_EVENT_TABLES:
        cols = _table_columns(db, table, getattr(db, "dialect", "sqlite"))
        if not cols:
            snap[table] = []
            continue
        rows = db.query(f'SELECT * FROM "{table}"')
        snap[table] = sorted(
            (json.loads(json.dumps({k: v for k, v in dict(r).items()}, default=str)) for r in rows),
            key=lambda r: json.dumps(r, sort_keys=True, default=str),
        )
    return snap


def compare_plane(before: dict[str, list[dict]], after: dict[str, list[dict]]) -> list[str]:
    """逐表逐行比对；返回差异描述（空=一致）。"""
    problems: list[str] = []
    for table in sorted(set(before) | set(after)):
        a, b = before.get(table, []), after.get(table, [])
        if a == b:
            continue
        a_keys = {json.dumps(r, sort_keys=True, default=str) for r in a}
        b_keys = {json.dumps(r, sort_keys=True, default=str) for r in b}
        problems.append(
            f"{table}: 仅重建前 {len(a_keys - b_keys)} 行, 仅重建后 {len(b_keys - a_keys)} 行"
        )
    return problems
