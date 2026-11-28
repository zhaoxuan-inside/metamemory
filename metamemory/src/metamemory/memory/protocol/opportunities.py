"""Explicit, revocable opportunity consent over already published profile text only.

The v1 word domain is ASCII letters/digits (length >=2) and Chinese adjacent pairs.
It is text containment, not Unicode transliteration, semantic matching or verified intent.
Query terms stay in request memory and SQL parameters; no search protocol, model or cache is used.
"""

from __future__ import annotations

import re
import time
from urllib.parse import quote

from metamemory_framework.container.types import Context
from metamemory_framework.security.context import make_tenant

from ..domain.search import READABLE_CONTENT
from .access import scope_for

_BASIS = "文字重合仅作线索，供需方向由发布者选择，合作待双方确认"
_LEVELS = ("L1", "L2", "L3", "L3D", "L4", "L5")
_SOURCE_VALID = (
    "NOT EXISTS (SELECT 1 FROM profile_sources ref "
    "LEFT JOIN memory_access source_policy ON source_policy.entry_id=ref.source_id "
    "LEFT JOIN memory_entries source ON source.entry_id=ref.source_id "
    "WHERE ref.profile_id=e.entry_id AND (source_policy.entry_id IS NULL OR source.entry_id IS NULL "
    "OR source_policy.revision!=ref.source_revision OR source.stale=1 OR source.gray_forgotten=1 "
    "OR source.conflict_pending=1 OR source.valid_to IS NOT NULL))"
)
_COLUMNS = (
    "e.entry_id AS profile_id,e.tenant_id,e.domain_id,m.owner_actor," + READABLE_CONTENT + " AS content,"
    "o.kind,o.enabled,o.revision,o.profile_revision,o.expires_at,m.revision AS current_profile_revision"
)
_JOINS = (
    " FROM memory_entries e JOIN memory_access m ON m.entry_id=e.entry_id "
    "JOIN opportunity_listings o ON o.profile_id=e.entry_id "
)


class OpportunityError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _terms(query):
    result = []
    for token in re.findall(r"[A-Za-z0-9]{2,}|[\u3400-\u9fff]{2,}", query):
        candidates = [token.lower()] if token.isascii() else [token[i : i + 2] for i in range(len(token) - 1)]
        for term in candidates:
            if term not in result:
                result.append(term)
            if len(result) == 12:
                return result
    return result


def _address(row):
    return "mm://" + "/".join(quote(row[k], safe="-_.!~*'()") for k in ("tenant_id", "domain_id", "owner_actor"))


class OpportunityService:
    def __init__(self, composition):
        self.c, self.db, self.store = composition, composition["db"], composition["store"]

    def _live(self, identity, locked=False):
        if not isinstance(identity, dict) or identity.get("credential_kind") == "task":
            raise OpportunityError("AUTH_REQUIRED", "当前凭证不能使用机会发现", 403)
        credential = identity.get("credential_id")
        if not isinstance(credential, str) or not credential:
            raise OpportunityError("AUTH_REQUIRED", "登录已失效，请重新登录", 401)
        purpose = "browser" if identity.get("credential_kind") == "browser" else "api"
        if locked:
            if identity.get("account_id"):
                self.db.query(
                    self.db.for_update("SELECT account_id FROM accounts WHERE account_id=?"), (identity["account_id"],)
                )
            self.db.query(self.db.for_update("SELECT key_hash FROM api_keys WHERE key_hash=?"), (credential,))
            if purpose == "browser":
                self.db.query(
                    self.db.for_update("SELECT credential_id FROM browser_sessions WHERE credential_id=?"),
                    (credential,),
                )
        current = self.c["keys"].identity_by_id(credential, purpose=purpose)
        if current is None or any(
            current.get(k) != identity.get(k)
            for k in ("tenant_id", "domain_id", "actor", "owner_actor", "principal_kind")
        ):
            raise OpportunityError("AUTH_REQUIRED", "登录或凭证已失效", 401)
        if current["principal_kind"] not in ("human", "agent"):
            raise OpportunityError("AUTH_REQUIRED", "当前凭证不能使用机会发现", 403)
        from metamemory_framework.security.context import set_tenant
        set_tenant(make_tenant(current["tenant_id"], current["domain_id"], current["actor"]))
        return current

    @staticmethod
    def _human(identity):
        if (
            identity["principal_kind"] != "human"
            or identity["role"] != "admin"
            or identity.get("owner_actor") != identity["actor"]
        ):
            raise OpportunityError("OWNER_REQUIRED", "仅本人可以设置机会展示", 403)

    @staticmethod
    def _id(profile_id):
        if not isinstance(profile_id, str) or not 1 <= len(profile_id) <= 128:
            raise OpportunityError("NOT_FOUND", "当前画像不可用", 404)
        return profile_id

    def _context(self, identity):
        tenant = make_tenant(identity["tenant_id"], identity["domain_id"], identity["actor"])
        from metamemory_framework.security.context import set_tenant
        set_tenant(tenant)  # chg-011 R4：RLS 需要 contextvar 租户上下文
        deps = {"store": self.store, "read_policies": self.c.get("read_policies")}
        return Context(session=dict(identity), deps=deps, config=self.c["config"]), tenant

    def _owned(self, identity, profile_id, locked=False):
        query = (
            "SELECT e.entry_id,e.tenant_id,e.domain_id,e.visibility,m.owner_actor,m.memory_layer,"
            "m.revision AS current_profile_revision,m.profile_state," + READABLE_CONTENT + " AS content "
            "FROM memory_entries e JOIN memory_access m ON m.entry_id=e.entry_id "
            "WHERE e.entry_id=? AND e.tenant_id=? AND e.domain_id=? AND m.owner_actor=? AND m.memory_layer='profile'"
        )
        # Lock each base row rather than a joined SELECT with a scalar projection.
        if locked:
            self.db.query(self.db.for_update("SELECT entry_id FROM memory_entries WHERE entry_id=?"), (profile_id,))
            self.db.query(self.db.for_update("SELECT entry_id FROM memory_access WHERE entry_id=?"), (profile_id,))
            self.db.query(
                self.db.for_update("SELECT profile_id FROM opportunity_listings WHERE profile_id=?"), (profile_id,)
            )
        rows = self.db.query(query, (profile_id, identity["tenant_id"], identity["domain_id"], identity["owner_actor"]))
        ceiling = identity["visibility_ceiling"]
        if not rows or ceiling not in _LEVELS or rows[0]["visibility"] not in _LEVELS[: _LEVELS.index(ceiling) + 1]:
            raise OpportunityError("NOT_FOUND", "当前画像不可用", 404)
        return dict(rows[0])

    def _where(self, identity, exclude_self=True):
        context, tenant = self._context(identity)
        predicate, args = scope_for(context, tenant, "network", "search").predicate()
        where = (
            f"({predicate}) AND m.memory_layer='profile' AND m.profile_state='published' "
            "AND e.valid_to IS NULL AND e.conflict_pending=0 AND "
            + _SOURCE_VALID
            + " AND o.tenant_id=e.tenant_id AND o.domain_id=e.domain_id AND o.owner_actor=m.owner_actor "
            "AND o.enabled=1 AND o.profile_revision=m.revision AND o.expires_at>?"
        )
        args = (*args, time.time())
        if exclude_self:
            where += " AND NOT (e.tenant_id=? AND e.domain_id=? AND m.owner_actor=?)"
            args = (*args, identity["tenant_id"], identity["domain_id"], identity.get("owner_actor") or "")
        return where, args

    def _current(self, identity, profile_ids, exclude_self=True):
        if not profile_ids:
            return {}
        where, args = self._where(identity, exclude_self)
        marks = ",".join("?" for _ in profile_ids)
        rows = self.db.query(
            f"SELECT {_COLUMNS}{_JOINS} WHERE {where} AND e.entry_id IN ({marks})", (*args, *profile_ids)
        )
        return {r["profile_id"]: dict(r) for r in rows}

    def _settings(self, identity, profile):
        rows = self.db.query("SELECT * FROM opportunity_listings WHERE profile_id=?", (profile["entry_id"],))
        listing = dict(rows[0]) if rows else {}
        return {
            "profile_id": profile["entry_id"],
            "revision": listing.get("revision", 0),
            "enabled": bool(listing.get("enabled", False)),
            "effective": bool(self._current(identity, [profile["entry_id"]], exclude_self=False)),
            "kind": listing.get("kind"),
            "expires_at": listing.get("expires_at"),
            "profile_revision": listing.get("profile_revision"),
            "current_profile_revision": profile["current_profile_revision"],
            "profile_published": profile["profile_state"] == "published",
            "preview": {"content": profile["content"], "contact_address": _address(profile)},
        }

    def settings(self, identity, profile_id):
        current = self._live(identity)
        self._human(current)
        profile_id = self._id(profile_id)
        return self._settings(current, self._owned(current, profile_id))

    def configure(self, identity, body):
        if not isinstance(body, dict) or set(body) - {
            "profile_id",
            "enabled",
            "expected_revision",
            "profile_revision",
            "kind",
            "days",
            "confirm",
        }:
            raise OpportunityError("INVALID_REQUEST", "机会设置参数不正确")
        profile_id = self._id(body.get("profile_id"))
        enabled, expected = body.get("enabled"), body.get("expected_revision")
        if type(enabled) is not bool or type(expected) is not int or expected < 0:
            raise OpportunityError("INVALID_REQUEST", "请刷新当前设置后明确开启或关闭")
        with self.db.transaction(lock_key="memory-policy:" + profile_id):
            current = self._live(identity, locked=True)
            self._human(current)
            profile = self._owned(current, profile_id, locked=True)
            rows = self.db.query("SELECT * FROM opportunity_listings WHERE profile_id=?", (profile_id,))
            old = dict(rows[0]) if rows else {}
            if old.get("revision", 0) != expected:
                raise OpportunityError("REVISION_CONFLICT", "机会设置已变化，请刷新后重试", 409)
            if enabled:
                kind, days, revision = body.get("kind"), body.get("days", 7), body.get("profile_revision")
                if (
                    kind not in ("offer", "need")
                    or type(days) is not int
                    or days not in (1, 7, 30)
                    or type(revision) is not int
                    or body.get("confirm") is not True
                ):
                    raise OpportunityError("CONFIRM_REQUIRED", "请预览画像与联系地址并明确确认方向和期限")
                if revision != profile["current_profile_revision"]:
                    raise OpportunityError("REVISION_CONFLICT", "画像已变化，请重新预览后开启", 409)
                # Reuse the full readable profile policy, but do not require a prior opportunity row.
                context, tenant = self._context(current)
                predicate, args = scope_for(context, tenant, "network", "search").predicate()
                valid = self.db.query(
                    "SELECT 1 FROM memory_entries e JOIN memory_access m ON m.entry_id=e.entry_id "
                    f"WHERE e.entry_id=? AND {predicate} AND m.profile_state='published' "
                    "AND e.valid_to IS NULL AND e.conflict_pending=0 AND " + _SOURCE_VALID,
                    (profile_id, *args),
                )
                if not valid:
                    raise OpportunityError("PROFILE_UNAVAILABLE", "请先发布当前有效画像，再选择机会展示", 409)
                expires = time.time() + days * 86400
            else:
                kind, revision, expires = old.get("kind"), old.get("profile_revision"), old.get("expires_at")
            self.db.execute(
                "INSERT INTO "
                "opportunity_listings(profile_id,tenant_id,domain_id,owner_actor,kind,enabled,revision,profile_revision,expires_at,updated_at)"
                " "
                "VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(profile_id) DO UPDATE SET "
                "kind=excluded.kind,enabled=excluded.enabled,revision=excluded.revision,"
                "profile_revision=excluded.profile_revision,expires_at=excluded.expires_at,updated_at=excluded.updated_at",
                (
                    profile_id,
                    current["tenant_id"],
                    current["domain_id"],
                    current["owner_actor"],
                    kind,
                    int(enabled),
                    expected + 1,
                    revision,
                    expires,
                    time.time(),
                ),
            )
            self._live(current)
            audit = self.c.get("audit")
            if audit is not None:
                audit.append(
                    current["owner_actor"],
                    "opportunity.enable" if enabled else "opportunity.disable",
                    profile_id,
                    tenant_id=current["tenant_id"],
                    domain_id=current["domain_id"],
                    detail={"revision": expected + 1, "profile_revision": revision, "kind": kind},
                )
            return self._settings(current, profile)

    @staticmethod
    def _item(row, terms=()):
        return {
            "profile_id": row["profile_id"],
            "content": row["content"],
            "kind": row["kind"],
            "contact_address": _address(row),
            "expires_at": row["expires_at"],
            "revision": row["revision"],
            "profile_revision": row["profile_revision"],
            "confidence_label": "unverified",
            "basis": _BASIS,
            "matching_terms": list(terms),
        }

    def discover(self, identity, body):
        current = self._live(identity)
        if not isinstance(body, dict) or set(body) - {"query", "kind", "limit"}:
            raise OpportunityError("INVALID_REQUEST", "发现参数不正确")
        query, kind, limit = body.get("query"), body.get("kind"), body.get("limit", 10)
        if (
            not isinstance(query, str)
            or not 2 <= len(query) <= 256
            or len(query.strip()) < 2
            or kind not in ("offer", "need")
            or type(limit) is not int
            or not 1 <= limit <= 20
        ):
            raise OpportunityError("INVALID_REQUEST", "请输入2至256字的线索、供需方向和1至20项上限")
        terms = _terms(query)
        if not terms:
            return {"items": [], "partial": False, "rule_version": "profile-terms-v1", "unanswered": "NO_VISIBLE_MATCH"}
        where, args = self._where(current)
        if current["principal_kind"] == "human":
            # Personal dismissal is never consulted for Agent queries: no preference delegation.
            where += (
                " AND NOT EXISTS (SELECT 1 FROM opportunity_followups f WHERE f.tenant_id=? "
                "AND f.domain_id=? AND f.owner_actor=? AND f.profile_id=e.entry_id AND f.state='dismissed')"
            )
            args = (*args, current["tenant_id"], current["domain_id"], current["owner_actor"])
        score = " + ".join(f"CASE WHEN instr(lower({READABLE_CONTENT}), ?)>0 THEN 1 ELSE 0 END" for _ in terms)
        opposite = "need" if kind == "offer" else "offer"
        rows = self.db.query(
            f"SELECT {_COLUMNS},({score}) AS score{_JOINS} WHERE {where} AND o.kind=? "
            f"AND ({score})>0 ORDER BY score DESC,e.entry_id ASC LIMIT ?",
            (*terms, *args, opposite, *terms, limit + 1),
        )
        # Re-read policies, audience and consent revisions immediately before any address projection.
        current = self._live(current)
        live = self._current(current, [r["profile_id"] for r in rows])
        items = []
        for snapshot in rows:
            row = live.get(snapshot["profile_id"])
            if (
                row is None
                or row["revision"] != snapshot["revision"]
                or row["profile_revision"] != snapshot["profile_revision"]
                or row["content"] != snapshot["content"]
                or row["kind"] != opposite
            ):
                continue
            overlap = [term for term in terms if term in row["content"].lower()]
            if overlap:
                items.append(self._item(row, overlap))
        items = self._semantic_rerank(body, items, limit)
        return {
            "items": items[:limit],
            "partial": len(items) > limit,
            "rule_version": "profile-terms-v1",
            "unanswered": None if items else "NO_VISIBLE_MATCH",
        }

    def _semantic_rerank(self, body: dict, items: list, limit: int) -> list:
        """向量重排（chg-011 R4）：字面预筛→余弦重排；未配置=原序（诚实降级，ADR-006）。

        查询向量即时计算不落库（发现查询本就不留痕）；候选向量来自发布时已写入的画像嵌入。
        """
        cfg = (self.c.get("config") or {}).get("network") or {}
        if not cfg.get("semantic_discovery"):
            return items
        embedder = self.c.get("inference")
        metrics = self.c.get("console_metrics")
        if embedder is None or not getattr(embedder, "embedding_model", ""):
            metrics and metrics.counter("network.semantic_unconfigured")
            return items
        try:
            query_vec = embedder.embed([str(body.get("query", ""))])[0]
        except Exception:
            metrics and metrics.counter("network.semantic_query_failed")
            return items  # 显式降级：字面序照常返回
        scored = []
        for item in items:
            profile_id = item.get("profile_id")
            entry = self.store.entries.get(profile_id or "")
            vec = getattr(entry, "embedding", None) if entry is not None else None
            if vec:
                dot = sum(a * b for a, b in zip(query_vec, vec, strict=False))
                norm = (
                    sum(a * a for a in query_vec) ** 0.5 * sum(b * b for b in vec) ** 0.5
                ) or 1.0
                item = {**item, "vector_score": round(dot / norm, 6)}
                scored.append((dot / norm, item))
            else:
                scored.append((0.0, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for _, item in scored:
            if "vector_score" in item:
                item["basis"] = "vector_rerank+text_containment"
        metrics and metrics.counter("network.semantic_reranked")
        return [item for _, item in scored]

    def detail(self, identity, profile_id):
        current = self._live(identity)
        profile_id = self._id(profile_id)
        rows = self._current(current, [profile_id])
        if profile_id not in rows:
            raise OpportunityError("NOT_FOUND", "当前线索不可用", 404)
        snapshot = rows[profile_id]
        current = self._live(current)
        row = self._current(current, [profile_id]).get(profile_id)
        if (
            row is None
            or row["revision"] != snapshot["revision"]
            or row["profile_revision"] != snapshot["profile_revision"]
        ):
            raise OpportunityError("NOT_FOUND", "当前线索不可用", 404)
        return self._item(row)
