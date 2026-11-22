"""Finite source-bound authority for accepted browser NLP tasks."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import asdict


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def safe_config(config):
    from copy import deepcopy

    result = deepcopy(config)
    for section, key in [("inference", "api_key"), ("storage", "postgres_dsn"), ("notify", "webhook_secret")]:
        result.get(section, {}).pop(key, None)
    return result


def source_digest(source):
    return hashlib.sha256(source.content.encode()).hexdigest()


class JobAuthorization:
    """Not a login identity or general memory reader. Only the fixed accepted source is usable."""

    def __init__(self, composition):
        self.c = composition
        self.db = composition["db"]

    def submit(self, pipeline, params, identity, source, config_snapshot, idempotency_key):
        engine = self.c["engine"]
        old = engine.journal.find_idempotent_task(identity["tenant_id"], idempotency_key)
        if old:
            return old
        task_id = "tsk_" + uuid.uuid4().hex
        from metamemory_framework.security.keys import _hash

        secret = self.c["keys"].create(
            identity["tenant_id"],
            identity["domain_id"],
            identity["actor"],
            role="admin",
            visibility_ceiling=identity["visibility_ceiling"],
            owner_actor=identity["owner_actor"],
            principal_kind="human",
            credential_kind="task",
            entropy_bytes=32,
        )
        credential = _hash(secret)
        who = {**identity, "credential_id": credential, "credential_kind": "task"}
        # The receipt is inserted after submit; use trusted identity fields before its live check can succeed.
        who = who or {**identity, "credential_id": credential, "credential_kind": "task"}
        params = {**params, "_identity": who}
        actual = engine.submit(
            pipeline,
            params=params,
            task_id=task_id,
            tenant_id=identity["tenant_id"],
            idempotency_key=idempotency_key,
            config_snapshot=config_snapshot,
        )
        if actual != task_id:
            self.db.execute("DELETE FROM api_keys WHERE key_hash=?", (credential,))
            return actual
        source_policy = self.db.query("SELECT revision FROM episode_access WHERE episode_id=?", (source.episode_id,))[0]
        values = (
            "job_" + uuid.uuid4().hex,
            task_id,
            credential,
            identity["credential_id"],
            "browser",
            identity["tenant_id"],
            identity["domain_id"],
            identity["owner_actor"],
            identity["principal_kind"],
            source.episode_id,
            source_policy["revision"],
            source_digest(source),
            digest(params),
            digest(safe_config(config_snapshot)),
            pipeline.name,
            pipeline.version,
            digest(asdict(pipeline)),
            json.dumps(["source.nlp"]),
            identity["password_version"],
            identity["account_id"],
            time.time() + self.c["config"].get("auth", {}).get("task_seconds", 43200),
            "active",
        )
        columns = (
            "receipt_id,task_id,credential_id,origin_credential_id,origin_kind,tenant_id,domain_id,owner_actor,"
            "principal_kind,source_id,source_revision,source_digest,params_digest,config_digest,pipeline_name,"
            "pipeline_version,pipeline_digest,actions,password_version,account_id,expires_at,status"
        )
        self.db.execute(
            "INSERT INTO task_authorizations(" + columns + ") VALUES(" + ",".join("?" for _ in values) + ")", values
        )
        return actual

    def validate(self, record, pipeline=None, input_map=None, locked=False):
        """Called before nodes AND inside every fenced write transaction; never opens a nested transaction."""

        def rows(sql, args):
            return self.db.query(self.db.for_update(sql) if locked else sql, args)

        task_id = record["task_id"]
        task = rows("SELECT status,params,config_snapshot,pipeline,pipeline_version FROM tasks WHERE id=?", (task_id,))
        receipt = rows("SELECT * FROM task_authorizations WHERE task_id=?", (task_id,))
        if not task or not receipt or task[0]["status"] not in ("pending", "running", "waiting"):
            raise PermissionError("TASK_AUTHORITY_INVALID")
        r = dict(receipt[0])
        from metamemory_framework.security.context import make_tenant, set_tenant

        set_tenant(make_tenant(r["tenant_id"], r["domain_id"], r["owner_actor"]))  # RLS：回执租户自设上下文（worker/测试线程无关）
        who = record.get("params", {}).get("_identity", {})
        if (
            r["origin_kind"] != "browser"
            or r["principal_kind"] != "human"
            or json.loads(r["actions"]) != ["source.nlp"]
            or r["status"] != "active"
            or r["expires_at"] <= time.time()
            or who.get("credential_kind") != "task"
            or who.get("credential_id") != r["credential_id"]
        ):
            raise PermissionError("TASK_AUTHORITY_INVALID")
        origin = rows("SELECT key_hash FROM api_keys WHERE key_hash=?", (r["origin_credential_id"],))
        account = rows(
            "SELECT status,password_version,tenant_id,domain_id,owner_actor FROM accounts WHERE account_id=?",
            (r["account_id"],),
        )
        if (
            not origin
            or not account
            or account[0]["status"] != "active"
            or account[0]["password_version"] != r["password_version"]
        ):
            raise PermissionError("TASK_AUTHORITY_INVALID")
        if any(account[0][k] != r[k] or who.get(k) != r[k] for k in ("tenant_id", "domain_id", "owner_actor")):
            raise PermissionError("TASK_AUTHORITY_INVALID")
        key = rows(
            "SELECT k.key_hash FROM api_keys k JOIN credential_types ct ON ct.credential_id=k.key_hash "
            "WHERE k.key_hash=? AND ct.kind='task'",
            (r["credential_id"],),
        )
        if not key:
            raise PermissionError("TASK_AUTHORITY_INVALID")
        source_rows = rows("SELECT episode_id FROM memory_episodes WHERE episode_id=?", (r["source_id"],))
        policy = rows("SELECT revision,owner_actor FROM episode_access WHERE episode_id=?", (r["source_id"],))
        if (
            not source_rows
            or not policy
            or policy[0]["revision"] != r["source_revision"]
            or policy[0]["owner_actor"] != r["owner_actor"]
        ):
            raise PermissionError("TASK_SOURCE_CHANGED")
        source = self.c["store"].episodes[r["source_id"]]
        if source_digest(source) != r["source_digest"]:
            raise PermissionError("TASK_SOURCE_CHANGED")
        pipeline = pipeline or self.c["flows"].get(r["pipeline_name"])
        persisted_params = json.loads(task[0]["params"])
        persisted_config = json.loads(task[0]["config_snapshot"])
        if (
            pipeline is None
            or pipeline.name != "nlp"
            or pipeline.name != r["pipeline_name"]
            or pipeline.version != r["pipeline_version"]
            or digest(asdict(pipeline)) != r["pipeline_digest"]
            or task[0]["pipeline"] != r["pipeline_name"]
            or task[0]["pipeline_version"] != r["pipeline_version"]
        ):
            raise PermissionError("TASK_PIPELINE_CHANGED")
        if (
            digest(persisted_params) != r["params_digest"]
            or digest(record.get("params", {})) != r["params_digest"]
            or digest(safe_config(persisted_config)) != r["config_digest"]
            or digest(safe_config(record.get("config_snapshot", {}))) != r["config_digest"]
        ):
            raise PermissionError("TASK_INPUT_CHANGED")
        if input_map is not None:
            self._source_input(input_map, source)
        return source

    def _source_input(self, data, source):
        if data.get("episode_id") != source.episode_id:
            raise PermissionError("TASK_SOURCE_MISMATCH")
        for field in ("event", "normalized"):
            value = data.get(field)
            if value is not None and (
                not isinstance(value, dict)
                or any(value.get(k) != getattr(source, k) for k in ("source_uri", "content", "actor", "occurred_at"))
                or value.get("topics", []) != source.topics
            ):
                raise PermissionError("TASK_SOURCE_MISMATCH")
        for field in ("segments", "gated"):
            for segment in data.get(field, []):
                span = segment.get("span", [])
                if (
                    len(span) != 2
                    or any(type(v) is not int for v in span)
                    or not 0 <= span[0] < span[1] <= len(source.content)
                    or source.content[span[0] : span[1]] != segment.get("text")
                ):
                    raise PermissionError("TASK_SOURCE_MISMATCH")
                sid = "seg_" + hashlib.sha256(f"{source.episode_id}:{tuple(span)}".encode()).hexdigest()
                if segment.get("segment_id") != sid:
                    raise PermissionError("TASK_SOURCE_MISMATCH")
        for eid in data.get("entry_ids", []):
            entry = self.c["store"].entries.get(eid)
            if (
                entry is None
                or entry.anchor_episode != source.episode_id
                or entry.owner_actor != source.owner_actor
                or entry.tenant_id != source.tenant_id
                or entry.domain_id != source.domain_id
                or source.content[slice(*entry.anchor_span)] != entry.object_value
            ):
                raise PermissionError("TASK_SOURCE_MISMATCH")
