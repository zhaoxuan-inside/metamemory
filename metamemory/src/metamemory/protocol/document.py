"""组织文档层（chg-015，ADR-015 候选）：文档=组织记忆的一等容器。

纪律：
- 文档受理 = 解析（结构树）→ 逐节 episode（锚定坐标升级为 doc/version/section/span）→ 逐节任务；
- 版本链：同 version_of 链的新版本走**文档级 supersede**（旧版条目关闭），LSH 折叠豁免
  （版本修订的相似是语义，不是重复）；
- 章级预算：单文档 ≤32 节进管道（成本上界），余量并节；
- 权限沿组织域（classification: internal=L3 / confidential=sensitive / public=L5）。
"""

from __future__ import annotations

import time

from metamemory_framework.container.signature import unified_method

from ..domain.repository import transactional
from ..ingest.parsing import parse

_MAX_SECTIONS = 32
_CLASS_TO_LAYER = {"internal": "factual", "confidential": "sensitive", "public": "factual"}
_CLASS_TO_VISIBILITY = {"internal": "L3", "confidential": "L1", "public": "L5"}


def _audit(context, tenant, action, ref, detail):
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(tenant.actor, action, ref, tenant_id=tenant.tenant_id, detail=detail)


def _doc(context, tenant, doc_id):
    rows = context.deps["store"].db.query(
        "SELECT * FROM documents WHERE doc_id=? AND tenant_id=?", (doc_id, tenant.tenant_id)
    )
    return dict(rows[0]) if rows else None


def _root_id(context, tenant, doc: dict) -> str:
    return doc["version_of"] or doc["doc_id"]


@unified_method("document.ingest", 1, "orchestration")
@transactional
def document_ingest(input, output, context, tenant, metrics, evolution) -> bool:
    """文档受理：解析→逐节 episode+任务→版本链处置（旧版条目文档级关闭）。"""
    content = input.get("content")
    source_uri = input.get("source_uri")
    if not isinstance(content, str) or not content.strip():
        evolution.fail("VALID_FAILED", "content 不能为空")
        return False
    if not isinstance(source_uri, str) or not source_uri.strip():
        evolution.fail("VALID_FAILED", "source_uri 不能为空")
        return False
    classification = input.get("classification", "internal")
    if classification not in _CLASS_TO_LAYER:
        evolution.fail("VALID_FAILED", "classification 仅支持 internal|confidential|public")
        return False
    store = context.deps["store"]
    db = store.db
    engine = context.deps["engine"]
    parsed = parse(input.get("filename") or "", content)
    sections = parsed["sections"]
    if len(sections) > _MAX_SECTIONS:  # 章级预算：余量并节计入预算内（总量≤32）
        remainder = sections[_MAX_SECTIONS - 1 :]
        sections = sections[: _MAX_SECTIONS - 1] + [{
            "path": "rest",
            "title": "余量章节（预算折叠）",
            "text": "\n\n".join(f"## {r['title']}\n{r['text']}" for r in remainder),
        }]
    now = time.time()
    import secrets

    doc_id = "doc_" + secrets.token_hex(16)
    version_of = None
    version = 1
    if input.get("version_of"):
        root = _doc(context, tenant, input["version_of"])
        if root is None:
            evolution.fail("VALID_FAILED", "NOT_FOUND: 版本链根文档不存在")
            return False
        version_of = _root_id(context, tenant, root)
        version = db.query(
            "SELECT COALESCE(MAX(version),0)+1 AS v FROM documents WHERE tenant_id=? "
            "AND (doc_id=? OR version_of=?)",
            (tenant.tenant_id, version_of, version_of),
        )[0]["v"]

    layer = _CLASS_TO_LAYER[classification]
    visibility = _CLASS_TO_VISIBILITY[classification]
    from .access import principal

    who = principal(context, tenant)
    occurred_at = input.get("occurred_at") or time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    from copy import deepcopy

    snapshot = deepcopy(context.config)
    if "inference" in snapshot:
        snapshot["inference"].pop("api_key", None)
    section_rows = []
    task_ids = []
    with db.transaction(lock_key="doc:" + tenant.tenant_id):
        content_hash = hashlib_sha256(content)
        db.execute(
            "INSERT INTO documents(doc_id,tenant_id,domain_id,owner_actor,title,doc_type,version,"
            "version_of,classification,source_uri,content_hash,effective_at,expires_at,revision,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,COALESCE(?,NULL),COALESCE(?,NULL),1,?)",
            (
                doc_id, tenant.tenant_id, tenant.domain_id, who["owner_actor"] or tenant.actor,
                (parsed["title"] or input.get("title") or "未命名文档")[:200],
                str(input.get("doc_type") or "general")[:32], version, version_of, classification,
                source_uri, content_hash, input.get("effective_at"), input.get("expires_at"), now,
            ),
        )
        fts = context.deps.get("fts")
        if fts is not None:  # 文档级检索面：标题+节标题入 FTS（内容面仍走条目管道）
            fts.index(
                "documents", doc_id,
                parsed["title"] + "\n" + "\n".join(s["title"] for s in sections),
            )
        for seq, section in enumerate(sections):
            episode_id = store.next_id("ep")
            section_source = f"{source_uri}#sec-{section['path']}"
            event = {
                "source_uri": section_source,
                "content": section["text"],
                "actor": tenant.actor,
                "occurred_at": occurred_at,
                "memory_layer": layer,
                "topics": ["document", f"doc:{doc_id}", f"sec:{section['path']}"],
                "visibility": visibility,
            }
            fastpath: dict = {}
            if not fastpath_store_quiet({"event": event}, fastpath, context, tenant, metrics, evolution):
                evolution.push_cause("document.fastpath", evolution)
                return False
            db.execute(
                "INSERT INTO document_sections(section_id,doc_id,section_path,title,episode_id,seq) "
                "VALUES(?,?,?,?,?,?)",
                ("dsec_" + secrets.token_hex(12), doc_id, section["path"], section["title"][:200],
                 fastpath["episode_id"], seq),
            )
            section_rows.append({"path": section["path"], "episode_id": fastpath["episode_id"]})
            from ..config import processing_mode

            selected_mode = "nlp" if layer == "sensitive" else processing_mode(context.config)
            pipeline = context.deps["flows"][selected_mode]
            params = {
                "_identity": _principal_snapshot(context, tenant),
                "episode_id": fastpath["episode_id"],
                "normalized": {"source_uri": section_source, "content": section["text"],
                               "actor": tenant.actor, "occurred_at": occurred_at,
                               "topics": event["topics"]},
                "event": event,
            }
            key = f"{tenant.tenant_id}:{tenant.domain_id}:{section_source}"
            task_ids.append(engine.submit(
                pipeline, params=params, tenant_id=tenant.tenant_id,
                idempotency_key=key, config_snapshot=snapshot,
            ))
        if version_of:
            # 文档级 supersede：旧版条目全部关闭（新版本重提取；LSH 折叠豁免本链）
            db.execute(
                "UPDATE memory_entries SET valid_to=?, stale=1 WHERE anchor_episode IN "
                "(SELECT episode_id FROM document_sections WHERE doc_id IN "
                "(SELECT doc_id FROM documents WHERE tenant_id=? AND (doc_id=? OR version_of=?) AND doc_id!=?)) "
                "AND valid_to IS NULL",
                (occurred_at, tenant.tenant_id, version_of, version_of, doc_id),
            )
    _audit(context, tenant, "document.ingest", doc_id,
           {"title": parsed["title"], "sections": len(sections), "version": version,
            "version_of": version_of, "tasks": len(task_ids)})
    metrics.counter("document.ingested")
    output.update({
        "doc_id": doc_id, "title": parsed["title"], "version": version, "version_of": version_of,
        "sections": section_rows, "task_ids": task_ids, "classification": classification,
    })
    return True


def fastpath_store_quiet(input, output, context, tenant, metrics, evolution) -> bool:
    """节级落袋：复用快通道（幂等/加密/指纹/签名全继承），失败消息透传。"""
    from ..ingest.fastpath import fastpath_store
    from .facade import _accept_add  # noqa: F401  仅确保注册

    return fastpath_store(input, output, context, tenant, metrics, evolution)


def _principal_snapshot(context, tenant):
    from .access import principal

    return principal(context, tenant)


def hashlib_sha256(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@unified_method("document.get", 1, "data")
def document_get(input, output, context, tenant, metrics, evolution) -> bool:
    doc_id = input.get("doc_id")
    if not isinstance(doc_id, str):
        evolution.fail("VALID_FAILED", "doc_id 非法")
        return False
    doc = _doc(context, tenant, doc_id)
    if doc is None:
        evolution.fail("NOT_FOUND", "文档不存在")
        return False
    store = context.deps["store"]
    sections = [
        {k: r[k] for k in ("section_path", "title", "episode_id", "seq")}
        for r in store.db.query(
            "SELECT section_path,title,episode_id,seq FROM document_sections WHERE doc_id=? ORDER BY seq",
            (doc_id,),
        )
    ]
    entry_count = store.db.query(
        "SELECT COUNT(*) AS c FROM memory_entries WHERE anchor_episode IN "
        "(SELECT episode_id FROM document_sections WHERE doc_id=?)",
        (doc_id,),
    )[0]["c"]
    output.update({"document": doc, "sections": sections, "entry_count": entry_count})
    return True


@unified_method("document.list", 1, "data")
def document_list(input, output, context, tenant, metrics, evolution) -> bool:
    version_of = input.get("version_of")
    sql = "SELECT doc_id,title,doc_type,version,version_of,classification,created_at FROM documents WHERE tenant_id=?"
    args: list = [tenant.tenant_id]
    if version_of:
        sql += " AND (doc_id=? OR version_of=?)"
        args.extend([version_of, version_of])
    sql += " ORDER BY created_at DESC LIMIT 100"
    output.update({"documents": [dict(r) for r in context.deps["store"].db.query(sql, tuple(args))]})
    return True


@unified_method("document.search", 1, "data")
def document_search(input, output, context, tenant, metrics, evolution) -> bool:
    """文档级检索：标题 FTS 命中 → 展开节与条目计数（内容访问仍走 search/裁决器）。"""
    query = input.get("query")
    if not isinstance(query, str) or not query.strip():
        evolution.fail("VALID_FAILED", "query 不能为空")
        return False
    store = context.deps["store"]
    fts = context.deps.get("fts")
    if fts is None:
        output.update({"documents": []})
        return True
    hits = fts.search("documents", query, k=20)
    doc_ids = [h["id"] for h in hits]
    results = []
    for doc_id in doc_ids:
        row = store.db.query(
            "SELECT doc_id,title,doc_type,version,classification,created_at FROM documents "
            "WHERE doc_id=? AND tenant_id=?",
            (doc_id, tenant.tenant_id),
        )
        if row:
            item = dict(row[0])
            item["entries"] = store.db.query(
                "SELECT COUNT(*) AS c FROM memory_entries WHERE anchor_episode IN "
                "(SELECT episode_id FROM document_sections WHERE doc_id=?)",
                (doc_id,),
            )[0]["c"]
            results.append(item)
    output.update({"documents": results, "query": query})
    return True
