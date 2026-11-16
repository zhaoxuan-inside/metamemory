"""Shared live-credential predicates; task scope/content validation belongs to the product hook."""

from __future__ import annotations

import re
import time


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?", value):
        raise ValueError("SQL identifier is not a trusted column or alias")
    return value


def owner_live_sql(tenant_col, domain_col, owner_col):
    tenant_col, domain_col, owner_col = map(_identifier, (tenant_col, domain_col, owner_col))
    return (
        "NOT EXISTS (SELECT 1 FROM accounts owner_account WHERE "
        f"owner_account.tenant_id={tenant_col} AND owner_account.domain_id={domain_col} "
        f"AND owner_account.owner_actor={owner_col} AND owner_account.status!='active')",
        (),
    )


def credential_live_sql(key_alias="live", allow_task=False):
    alias = _identifier(key_alias)
    now = time.time()
    owned, owner_args = owner_live_sql(f"{alias}.tenant_id", f"{alias}.domain_id", "credential_owner.owner_actor")
    account = (
        "NOT EXISTS (SELECT 1 FROM credential_owners credential_owner "
        f"WHERE credential_owner.credential_id={alias}.key_hash AND NOT ({owned}))"
    )
    browser = (
        "EXISTS (SELECT 1 FROM browser_sessions browser_session JOIN accounts browser_account "
        "ON browser_account.account_id=browser_session.account_id "
        f"WHERE browser_session.credential_id={alias}.key_hash AND browser_session.revoked_at IS NULL "
        "AND browser_session.idle_expires_at>? AND browser_session.absolute_expires_at>? "
        "AND browser_account.status='active' AND browser_session.password_version=browser_account.password_version "
        f"AND browser_account.tenant_id={alias}.tenant_id AND browser_account.domain_id={alias}.domain_id "
        f"AND browser_account.owner_actor={alias}.actor)"
    )
    api = (
        f"NOT EXISTS (SELECT 1 FROM credential_types kind WHERE kind.credential_id={alias}.key_hash "
        "AND kind.kind!='api')"
    )
    branches = [
        api,
        f"(EXISTS (SELECT 1 FROM credential_types kind WHERE kind.credential_id={alias}.key_hash "
        f"AND kind.kind='browser') AND {browser})",
    ]
    args = (now, now)
    if allow_task:
        job = (
            "EXISTS (SELECT 1 FROM task_authorizations job JOIN tasks task ON task.id=job.task_id "
            f"WHERE job.credential_id={alias}.key_hash AND job.status='active' AND job.expires_at>? "
            "AND task.status NOT IN ('succeeded','failed','partial','canceled') "
            f"AND job.tenant_id={alias}.tenant_id AND job.domain_id={alias}.domain_id "
            "AND EXISTS (SELECT 1 FROM api_keys origin WHERE origin.key_hash=job.origin_credential_id) "
            "AND (job.account_id IS NULL OR EXISTS (SELECT 1 FROM accounts job_account "
            "WHERE job_account.account_id=job.account_id AND job_account.status='active' "
            "AND job_account.password_version=job.password_version AND job_account.tenant_id=job.tenant_id "
            "AND job_account.domain_id=job.domain_id AND job_account.owner_actor=job.owner_actor)))"
        )
        branches.append(
            f"(EXISTS (SELECT 1 FROM credential_types kind WHERE kind.credential_id={alias}.key_hash "
            f"AND kind.kind='task') AND {job})"
        )
        args += (now,)
    return f"({account} AND ({' OR '.join(branches)}))", (*owner_args, *args)
