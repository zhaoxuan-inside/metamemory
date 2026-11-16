"""Human-only private current-profile references; neither snapshots nor grants of access."""

from __future__ import annotations

import hashlib
import json
import re
import time

from .opportunities import OpportunityError, OpportunityService


class FollowupService:
    ACTIVE_LIMIT = 200
    TOTAL_LIMIT = 2000

    def __init__(self, composition):
        self.c, self.db = composition, composition["db"]
        self.opportunities = composition.get("opportunities") or OpportunityService(composition)

    def _human(self, identity, locked=False):
        current = self.opportunities._live(identity, locked=locked)
        self.opportunities._human(current)
        return current

    @staticmethod
    def _profile_id(value):
        if not isinstance(value, str) or not re.fullmatch(r"mem_[a-f0-9]{32}", value):
            raise OpportunityError("INVALID_REFERENCE", "线索引用格式不正确")
        return value

    @staticmethod
    def _owner(identity):
        return identity["tenant_id"], identity["domain_id"], identity["owner_actor"]

    def _row(self, identity, profile_id, locked=False):
        sql = "SELECT * FROM opportunity_followups WHERE tenant_id=? AND domain_id=? AND owner_actor=? AND profile_id=?"
        rows = self.db.query(self.db.for_update(sql) if locked else sql, (*self._owner(identity), profile_id))
        return dict(rows[0]) if rows else None

    def _item(self, identity, profile_id):
        try:
            return self.opportunities.detail(identity, profile_id)
        except OpportunityError as exc:
            if exc.status == 404:
                return None
            raise

    def _view(self, identity, profile_id, row):
        # Only current opportunity detail may provide content/address; state never grants access.
        item = self._item(identity, profile_id)
        return {
            "profile_id": profile_id,
            "state": row["state"] if row else "cleared",
            "revision": row["revision"] if row else 0,
            "available": item is not None,
            "item": item,
        }

    def get(self, identity, profile_id):
        current = self._human(identity)
        profile_id = self._profile_id(profile_id)
        row = self._row(current, profile_id)
        return self._view(current, profile_id, row)

    def list(self, identity, state="saved", after="", limit=10):
        current = self._human(identity)
        if state not in ("saved", "dismissed") or type(limit) is not int or not 1 <= limit <= 20:
            raise OpportunityError("INVALID_REQUEST", "请选择保存或不相关列表，每页1至20条")
        if after != "":
            self._profile_id(after)
        rows = self.db.query(
            "SELECT * FROM opportunity_followups WHERE tenant_id=? AND domain_id=? AND owner_actor=? "
            "AND state=? AND profile_id>? ORDER BY profile_id LIMIT ?",
            (*self._owner(current), state, after, limit + 1),
        )
        selected = rows[:limit]
        # Re-evaluate the whole response immediately before projection. Earlier per-item
        # reads must not survive a later item's slow query or a concurrent withdrawal.
        current = self._human(current)
        visible = self.opportunities._current(current, [row["profile_id"] for row in selected])
        items = []
        for row in selected:
            live = visible.get(row["profile_id"])
            item = self.opportunities._item(live) if live is not None else None
            items.append(
                {
                    "profile_id": row["profile_id"],
                    "state": row["state"],
                    "revision": row["revision"],
                    "available": item is not None,
                    "item": item,
                }
            )
        return {"items": items, "next_cursor": selected[-1]["profile_id"] if len(rows) > limit else None}

    def update(self, identity, body):
        current = self._human(identity)
        if not isinstance(body, dict) or set(body) != {"profile_id", "state", "expected_revision"}:
            raise OpportunityError("INVALID_REQUEST", "请提供线索、状态和当前版本")
        profile_id = self._profile_id(body.get("profile_id"))
        state, expected = body.get("state"), body.get("expected_revision")
        if state not in ("saved", "dismissed", "cleared") or type(expected) is not int or expected < 0:
            raise OpportunityError("INVALID_REQUEST", "跟进状态或版本不正确")
        owner_lock = hashlib.sha256(json.dumps(self._owner(current)).encode()).hexdigest()
        with self.db.transaction(lock_key="followup-owner:" + owner_lock):
            current = self._human(current, locked=True)
            row = self._row(current, profile_id, locked=True)
            if (row["revision"] if row else 0) != expected:
                raise OpportunityError("REVISION_CONFLICT", "跟进状态已变化，请刷新后重试", 409)
            if state != "cleared":
                # This is a request-time check, not a promise of lasting visibility.
                self.opportunities.detail(current, profile_id)
            counts = self.db.query(
                "SELECT COUNT(*) AS total,COALESCE(SUM(CASE WHEN state IN ('saved','dismissed') "
                "THEN 1 ELSE 0 END),0) AS active FROM opportunity_followups "
                "WHERE tenant_id=? AND domain_id=? AND owner_actor=?",
                self._owner(current),
            )[0]
            if row is None and counts["total"] >= self.TOTAL_LIMIT:
                raise OpportunityError(
                    "FOLLOWUP_TOTAL_LIMIT", "引用总量已达上限；清除不会腾出新线索位置，可继续更新已有引用", 429
                )
            if (
                state != "cleared"
                and (row is None or row["state"] == "cleared")
                and counts["active"] >= self.ACTIVE_LIMIT
            ):
                raise OpportunityError("FOLLOWUP_ACTIVE_LIMIT", "活跃跟进已达上限；请先清除已有线索再保存", 429)
            self.db.execute(
                "INSERT INTO opportunity_followups(tenant_id,domain_id,owner_actor,profile_id,state,"
                "revision,updated_at) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(tenant_id,domain_id,owner_actor,profile_id) "
                "DO UPDATE SET state=excluded.state,revision=excluded.revision,updated_at=excluded.updated_at",
                (*self._owner(current), profile_id, state, expected + 1, time.time()),
            )
            audit = self.c.get("audit")
            if audit is not None:
                audit.append(
                    current["actor"],
                    "opportunity.followup." + state,
                    profile_id,
                    tenant_id=current["tenant_id"],
                    domain_id=current["domain_id"],
                    detail={"revision": expected + 1},
                )
            self._human(current)
        # Source changes may commit immediately after the request-time check. Never reuse an old Item.
        return self._view(current, profile_id, {"state": state, "revision": expected + 1})
