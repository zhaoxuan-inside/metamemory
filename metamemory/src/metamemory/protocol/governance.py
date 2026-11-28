"""写侧治理（manage 四子动词，API-008~011，C-F 口径）+ 血缘回溯 recompute 步骤。

- correct：纠错=新原子 supersedes 旧原子（S1 来源、置信 1.0）+ 血缘 BFS 下游 stale → recompute 管道；
- visibility：升档需确认（confirm_token 二次提交）/降档即生效；L4/L5 生成发布投影（生成/发布分离）；
- authz：授权三元组 grant/revoke（撤回幂等，停止未来检索）；
- forget：遗忘双轨 gray（降权可恢复）/ hard（物理删除+血缘级联，唯一真删除）。
一切动作落审计链（US-7 全量不采样）。abstain 语义不适用本面（人裁就是本面）。
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from datetime import UTC, datetime

from metamemory_framework.container.signature import unified_method
from metamemory_framework.container.types import Evolution

from ..domain.models import MemoryEntry, PublishedItem
from ..domain.repository import transactional
from .access import principal

_LINEAGE_EDGES = ("derived", "semantic", "causal")  # 血缘传播边（错误沿派生/语义/因果下游扩散）

_LEVEL_ORDER = {"L1": 0, "L2": 1, "L3": 2, "L3D": 2, "L4": 3, "L5": 4}


def _now_iso() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def _audit(context, tenant, action: str, object_ref: str, detail: dict) -> None:
    audit = context.deps.get("audit")
    if audit is not None:
        audit.append(
            tenant.actor if tenant is not None else "system",
            action,
            object_ref,
            tenant_id=getattr(tenant, "tenant_id", None),
            detail=detail,
        )


# ---------------------------------------------------------------- correct


@unified_method("manage.correct", 1, "orchestration")
@transactional
def manage_correct(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """API-008：纠错——supersedes 关闭旧原子 + 血缘下游 stale 重算（任务式返回 task_id）。"""
    store = context.deps["store"]
    old = store.entries.get(input.get("memory_id", ""))
    if old is None or not _owner_human(context, tenant, old):
        evolution.fail("NOT_FOUND", "待纠错记忆不存在")
        return False
    correction = (input.get("correction") or "").strip()
    if not correction:
        evolution.fail("VALID_FAILED", "correction 不能为空")
        return False
    corrected = MemoryEntry(
        entry_id=store.next_id("mem"),
        tenant_id=old.tenant_id,
        domain_id=old.domain_id,
        subject=old.subject,
        predicate=old.predicate,
        object_value=correction,
        entry_type=old.entry_type,
        valid_from=input.get("effective_at") or _now_iso(),
        anchor_episode=old.anchor_episode,
        anchor_span=tuple(input.get("evidence_span") or old.anchor_span),
        source_level="S1",
        confidence=1.0,
        visibility=old.visibility,  # 用户明示纠错：最高来源级别
    )
    store.supersede(old, corrected)
    stale_ids = mark_lineage_stale(store, [old.entry_id])
    task_id = _submit_recompute(context, tenant, seed_entry_ids=[old.entry_id])
    _audit(
        context,
        tenant,
        "manage.correct",
        old.entry_id,
        {"corrected_to": corrected.entry_id, "stale_downstream": stale_ids},
    )
    metrics.counter("manage.correct")
    output.update(
        {"memory_id": corrected.entry_id, "superseded": old.entry_id, "stale_downstream": stale_ids, "task_id": task_id}
    )
    return True


def mark_lineage_stale(store, seeds: list[str]) -> list[str]:
    """血缘回溯：沿派生/语义/因果边 BFS 下游，标记 stale（错误不扩散，等重算）。

    边方向约定：derived 边 src=派生原子、dst=来源原子（血缘=type='derived'）；
    因此对任一节点，"下游"= 以它为 dst 的派生边之 src（反向兼容 src→dst 写法）。
    """
    stale: list[str] = []
    frontier = list(seeds)
    seen = set(seeds)
    while frontier:
        current = frontier.pop()
        for edge in store.edges:
            if edge.edge_type not in _LINEAGE_EDGES:
                continue
            if edge.dst_id == current:
                downstream_id = edge.src_id  # 派生边：下游是派生方
            elif edge.src_id == current:
                downstream_id = edge.dst_id  # 语义/因果边：正向下游
            else:
                continue
            if downstream_id in seen:
                continue
            seen.add(downstream_id)
            downstream = store.entries.get(downstream_id)
            if downstream is not None:
                downstream.stale = True
                persist = getattr(store, "set_entry_stale", None)
                if persist is not None:
                    persist(downstream)
                stale.append(downstream_id)
                frontier.append(downstream_id)
    return stale


def _submit_recompute(context, tenant, seed_entry_ids: list[str]) -> str | None:
    """recompute 流程任务式重算（lite 同步驱动；受理即任务，与 add 同语义）。"""
    engine = context.deps.get("engine")
    flows = context.deps.get("flows") or {}
    pipeline = flows.get("recompute")
    if engine is None or pipeline is None:
        return None
    task_id = engine.submit(
        pipeline,
        params={
            "seed_entry_ids": seed_entry_ids,
            "_identity": principal(context, tenant),
        },
        tenant_id=tenant.tenant_id,
    )
    submitted: str | None = task_id
    return submitted


# ---------------------------------------------------------------- visibility


class ConfirmationSigner:
    """升档确认令牌：HMAC(secret, memory_id|target)——二次提交才生效（升档需确认）。"""

    def __init__(self, db) -> None:
        self.db = db
        db.execute(
            "INSERT INTO kv_counters(name, value) VALUES('manage.confirm_secret',?) ON CONFLICT(name) DO NOTHING",
            (os.urandom(32).hex(),),
        )
        rows = db.query("SELECT value FROM kv_counters WHERE name='manage.confirm_secret'")
        self._secret = bytes.fromhex(rows[0]["value"])

    def sign(self, memory_id: str, target_level: str) -> str:
        return hmac.new(self._secret, f"{memory_id}|{target_level}".encode(), hashlib.sha256).hexdigest()[:32]

    def verify(self, memory_id: str, target_level: str, token: str) -> bool:
        return bool(token) and hmac.compare_digest(self.sign(memory_id, target_level), token)


@unified_method("manage.visibility", 1, "orchestration")
@transactional
def manage_visibility(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """API-009：视野变更——升档需确认/降档即生效；L4/L5 发布=变更（生成/发布分离）。"""
    store = context.deps["store"]
    entry = store.entries.get(input.get("memory_id", ""))
    if entry is None or not _owner_human(context, tenant, entry):
        evolution.fail("NOT_FOUND", "记忆不存在")
        return False
    target = input.get("target_level", "")
    if target not in _LEVEL_ORDER:
        evolution.fail("VALID_FAILED", f"非法视野档位: {target}")
        return False
    if target in ("L4", "L5"):
        floor = float((context.config.get("memory") or {}).get("low_confidence_floor", 0.3))
        if entry.conflict_pending:  # EARS：真矛盾挂起期不参与 L4/简报/撮合
            evolution.fail("GOV_4230", "真矛盾挂起中的条目不参与 L4/L5 发布（待人裁/纠错解除）")
            metrics.counter("publish.gov_locked")
            return False
        if entry.confidence < floor:  # EARS：低置信不参与 L4/简报/撮合信号
            evolution.fail("GOV_4230", f"低置信隔离（confidence<{floor}）：不参与 L4/L5 发布")
            metrics.counter("publish.gov_locked")
            return False
    if target in ("L4", "L5"):
        evolution.fail("VALID_FAILED", "Enable a separate profile through layer_profile_set")
        return False
    current = entry.visibility
    signer = context.deps.get("confirm_signer")
    if _LEVEL_ORDER[target] > _LEVEL_ORDER.get(current, 0):  # 升档：需确认
        if signer is None or not signer.verify(entry.entry_id, target, input.get("confirm_token", "")):
            token = signer.sign(entry.entry_id, target) if signer is not None else ""
            output.update(
                {"confirm_required": True, "confirm_token": token, "from_level": current, "target_level": target}
            )
            return True  # 待确认不是失败（受理语义）
    from_level = entry.visibility
    entry.visibility = target
    store.set_entry_visibility(entry)
    event_id = store.add_visibility_event(
        entry.entry_id, entry.domain_id, from_level, target, input.get("confirm_token")
    )
    published_ref = None
    generation_pending = False
    if target in ("L4", "L5"):
        for previous in store.published.values():
            if previous.entry_id == entry.entry_id and previous.review_status != "withdrawn":
                previous.review_status = "withdrawn"
                store.save_published(previous)
    if target in ("L4", "L5"):  # 发布投影：生成/发布分离（L4 draft → 网关生成摘要 → published）
        window_hours = int((context.config.get("governance") or {}).get("publish_withdraw_window_hours", 72))
        item = PublishedItem(
            item_id=store.next_id("pub"),
            entry_id=entry.entry_id,
            level=target,
            allowed_purposes=list(input.get("allowed_purposes") or []),
            review_status="published" if target == "L5" else "draft",
            published_at=time.time() if target == "L5" else None,
            withdraw_deadline=time.time() + window_hours * 3600,
        )
        store.save_published(item)
        published_ref = item.item_id
        if target == "L4":
            context.deps["engine"].submit(
                context.deps["flows"]["publish"],
                params={
                    "item_id": published_ref,
                    "_identity": principal(context, tenant),
                },
                tenant_id=tenant.tenant_id,
                config_snapshot=context.config,
            )
            generation_pending = True  # 网关缺席/失败 = 显式 pending（draft 态即诚实态）
    elif _LEVEL_ORDER.get(from_level, 0) >= 3 and target not in ("L4", "L5"):
        for item in store.published.values():  # 降档即撤回：发布投影退出公开面（72h 窗内无痕）
            if item.entry_id == entry.entry_id and item.review_status in ("draft", "published"):
                item.review_status = "withdrawn"
                store.save_published(item)
    _audit(
        context,
        tenant,
        "manage.visibility",
        entry.entry_id,
        {"from": from_level, "to": target, "event_id": event_id, "published": published_ref},
    )
    metrics.counter("manage.visibility")
    output.update(
        {
            "memory_id": entry.entry_id,
            "from_level": from_level,
            "target_level": target,
            "visibility_event": event_id,
            "published_item": published_ref,
            "generation_pending": generation_pending,
        }
    )
    return True


# ---------------------------------------------------------------- authz


@unified_method("manage.authz", 1, "orchestration")
@transactional
def manage_authz(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """API-010：授权三元组管理（grant/revoke；撤回幂等，停止未来检索）。"""
    authz = context.deps["authz"]
    action = input.get("action", "")
    if action == "grant":
        evolution.fail("VALID_FAILED", "Use sensitive permissions for your Agent or enable a profile")
        return False
    if action == "legacy_grant_disabled":
        for field in ("grantee", "object_ref", "level", "purpose"):
            if not input.get(field):
                evolution.fail("VALID_FAILED", f"grant 缺必填字段: {field}")
                return False
        ref = input["object_ref"]
        entry = context.deps["store"].entries.get(ref)
        if ref != "*" and (entry is None or not _owner_human(context, tenant, entry)):
            evolution.fail("NOT_FOUND", "授权对象不存在")
            return False
        record = authz.grant(
            grantee=input["grantee"],
            object_ref=input["object_ref"],
            level=input["level"],
            purpose=input["purpose"],
            allowed_purposes=input.get("allowed_purposes"),
            ttl_seconds=input.get("ttl_seconds"),
            tenant_id=tenant.tenant_id,
            domain_id=tenant.domain_id,
        )
        _audit(
            context,
            tenant,
            "manage.authz.grant",
            input["object_ref"],
            {"auth_id": record.auth_id, "grantee": record.grantee, "level": record.level, "purpose": record.purpose},
        )
        output.update({"authorization_id": record.auth_id, "status": record.status})
    elif action == "revoke":
        record = context.deps["store"].authz.get(input.get("authorization_id", ""))
        if record is None or record.tenant_id != tenant.tenant_id or record.domain_id != tenant.domain_id:
            evolution.fail("NOT_FOUND", "授权不存在")
            return False
        if not authz.revoke(input.get("authorization_id", "")):
            evolution.fail("NOT_FOUND", "授权不存在或已撤回（幂等）")
            return False
        _audit(context, tenant, "manage.authz.revoke", input.get("authorization_id", ""), {})
        output.update({"authorization_id": input.get("authorization_id"), "status": "revoked"})
    else:
        evolution.fail("VALID_FAILED", "action 仅支持 grant|revoke")
        return False
    metrics.counter(f"manage.authz.{action}")
    return True


# ---------------------------------------------------------------- forget


@unified_method("manage.forget", 1, "orchestration")
@transactional
def manage_forget(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """API-011：遗忘双轨——gray 降权可恢复 / hard 物理删除+血缘级联（唯一真删除）。"""
    store = context.deps["store"]
    memory_id = input.get("memory_id", "")
    mode = input.get("mode", "")
    owned = store.entries.get(memory_id)
    if owned is None or not _owner_human(context, tenant, owned):
        evolution.fail("NOT_FOUND", "记忆不存在")
        return False
    if mode == "gray":
        store.gray_forget(memory_id)
        _audit(context, tenant, "manage.forget.gray", memory_id, {})
        output.update({"memory_id": memory_id, "mode": "gray", "restorable": True})
    elif mode == "restore":
        if not store.restore_gray(memory_id):
            evolution.fail("VALID_FAILED", "条目不在灰色遗忘态")
            return False
        _audit(context, tenant, "manage.forget.restore", memory_id, {})
        output.update({"memory_id": memory_id, "mode": "restore", "restored": True})
    elif mode == "hard":
        removed = store.hard_forget(memory_id)
        cascade = _cascade_index_removal(context, memory_id)
        _audit(context, tenant, "manage.forget.hard", memory_id, {**removed, **cascade})
        output.update({"memory_id": memory_id, "mode": "hard", "removed": removed, "cascade": cascade})
    else:
        evolution.fail("VALID_FAILED", "mode 仅支持 gray|restore|hard")
        return False
    metrics.counter(f"manage.forget.{mode}")
    return True


def _cascade_index_removal(context, memory_id: str) -> dict:
    """索引级联：全文/向量/图槽位同步移除（硬遗忘=一切索引不留残迹）。"""
    removed: dict[str, int] = {}
    for key, method in (("fts", "remove"), ("vector_store", "remove"), ("graph_store", "remove_node")):
        store_slot = context.deps.get(key)
        if store_slot is None:
            continue
        try:
            if method == "remove":
                removed[key] = store_slot.remove("entries", memory_id)
            else:
                removed[key] = store_slot.remove_node(memory_id)
        except AttributeError:
            continue
    return removed


# ---------------------------------------------------------------- L4 发布生成


@unified_method("publish.generate_l4", 1, "orchestration")
def generate_l4(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """L4 抽象投影生成（生成/发布分离）：网关摘要 → published（进入公开裁决面）。

    网关未配置/失败 = 显式 False（draft 态保留，绝不以原文出域——偏好出域只走 L4 抽象通道）。
    """
    store = context.deps["store"]
    item = store.published.get(input.get("item_id", ""))
    if item is None:
        evolution.fail("NOT_FOUND", "发布投影不存在")
        return False
    entry = store.entries.get(item.entry_id)
    if (
        entry is None
        or entry.tenant_id != tenant.tenant_id
        or entry.domain_id != tenant.domain_id
        or entry.visibility != "L4"
        or item.review_status != "draft"
    ):
        evolution.fail("NOT_FOUND", "源条目或待发布投影不存在")
        return False
    floor = float((context.config.get("memory") or {}).get("low_confidence_floor", 0.3))
    if entry.conflict_pending:
        # EARS：真矛盾挂起期不参与 L4/简报/撮合（GOV-4230 治理锁定）
        evolution.fail("GOV_4230", "真矛盾挂起中的条目不参与 L4 发布（待人裁/纠错解除）")
        metrics.counter("publish.gov_locked")
        return False
    if entry.confidence < floor:
        # EARS：低置信可检索带显著标注，但不参与 L4/简报/撮合信号
        evolution.fail("GOV_4230", f"低置信隔离（confidence<{floor}）：不参与 L4 发布")
        metrics.counter("publish.gov_locked")
        return False
    provider = context.deps.get("inference")
    if provider is None or not getattr(provider, "model", ""):
        metrics.counter("publish.generation_pending")
        output.update({"item_id": item.item_id, "status": item.review_status, "generation_pending": True})
        return False  # 显式失败：调用方（visibility 流程）保留 draft
    prompt = (
        "你是隐私抽象器。把下面的个人记忆改写成不含可识别细节的抽象陈述（用于有限公开），"
        "保留意图与粒度，输出一行摘要文本，不要输出其他内容。\n"
        f"记忆：{entry.object_value}"
    )
    response = provider.complete({"task": "publish", "prompt": prompt})
    summary = (response.get("text") or "").strip()
    if not summary:
        metrics.counter("publish.generation_pending")
        return False
    ledger = context.deps.get("metering")
    if ledger is not None and response.get("tokens"):
        ledger.record(tenant.tenant_id, "llm.tokens", response["tokens"], source="publish.generate_l4")
    with store.db.transaction():
        current = store.entries.get(entry.entry_id)
        projection = store.published.get(item.item_id)
        if (
            current is None
            or current.visibility != "L4"
            or current.object_value != entry.object_value
            or projection is None
            or projection.review_status != "draft"
        ):
            evolution.fail("GOV_4230", "生成期间源条目或发布授权已改变")
            return False
        item.summary = summary
        item.review_status = "published"
        item.published_at = time.time()
        store.save_published(item)
        _audit(context, tenant, "publish.generate_l4", item.item_id, {"level": item.level})
    metrics.counter("publish.generated")
    output.update({"item_id": item.item_id, "status": "published", "summary": summary})
    return True


# ---------------------------------------------------------------- recompute 管道步骤


@unified_method("recompute.collect_stale", 1, "data")
def recompute_collect_stale(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """血缘回溯第一步：stale 标记在 correct 时已落库，此处汇总待重算清单（崩溃可续）。"""
    store = context.deps["store"]
    stale_ids = [
        entry.entry_id for entry in store.entries.values() if entry.stale and _owner_human(context, tenant, entry)
    ]
    output["stale_ids"] = stale_ids
    metrics.gauge("recompute.pending", len(stale_ids))
    return True


@unified_method("recompute.recompute_one", 1, "data")
def recompute_recompute_one(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """逐条重算（work-queue 语义：每次取一条 stale，重算后清除；循环 until 无剩余）。"""
    store = context.deps["store"]
    entry = next((e for e in store.entries.values() if e.stale and e.tenant_id == tenant.tenant_id), None)
    if entry is None:
        output["done"] = True
        return True
    from metamemory_framework.container.policy import Undecidable

    from ..ingest.consolidate import derive_pattern
    from ..ingest.extract import verify_entailment

    sources = []
    for edge in store.edges:
        if edge.src_id == entry.entry_id and edge.edge_type == "derived":
            source = store.entries.get(edge.dst_id)
            seen = set()
            while source is not None and source.valid_to and source.entry_id not in seen:
                seen.add(source.entry_id)
                source = next((e for e in store.entries.values() if e.supersedes == source.entry_id), None)
            if source is not None and not source.stale and not source.gray_forgotten and not source.conflict_pending:
                sources.append(source)
    if entry.entry_type == "pattern":
        if not sources:
            raise Undecidable("RECOMPUTE_NO_VALID_SOURCES")
        text, confidence = derive_pattern(sources, context, tenant, metrics)
    else:
        episode = store.episodes.get(entry.anchor_episode)
        if episode is None:
            raise Undecidable("RECOMPUTE_NO_EVIDENCE")
        verdict: dict = {}
        verify_entailment(
            {
                "atom_text": entry.object_value,
                "span_text": episode.content[entry.anchor_span[0] : entry.anchor_span[1]],
            },
            verdict,
            context,
            tenant,
            metrics,
            Evolution(),
        )
        if verdict["verdict"] != "entail":
            raise Undecidable("RECOMPUTE_NOT_ENTAILED")
        text, confidence = entry.object_value, min(entry.confidence, verdict["confidence"])
    entry.object_value, entry.confidence, entry.stale = text, confidence, False
    store.add_entry(entry)  # 内容、置信与 stale 同时写穿；失败时不清标记
    fts = context.deps.get("fts")
    if fts is not None:
        fts.index("entries", entry.entry_id, entry.object_value)
    output["recomputed"] = (output.get("recomputed") or 0) + 1
    output["done"] = not any(e.stale and e.tenant_id == tenant.tenant_id for e in store.entries.values())
    metrics.counter("recompute.rebuilt")
    return True


@unified_method("recompute.clear_stale", 1, "data")
def recompute_clear_stale(input: dict, output: dict, context, tenant, metrics, evolution) -> bool:
    """只校验残留标记；没有完成重算的条目不得伪装已更新。"""
    remaining = [
        e.entry_id for e in context.deps["store"].entries.values() if e.stale and e.tenant_id == tenant.tenant_id
    ]
    output.update({"remaining": remaining, "cleared": 0})
    if remaining:
        evolution.fail("RECOMPUTE_INCOMPLETE", "仍有未验证的派生记忆，保持 stale")
        return False
    return True


def _owner_human(context, tenant, entry):
    from .access import is_owner, principal

    return principal(context, tenant)["principal_kind"] == "human" and is_owner(context, tenant, entry)
