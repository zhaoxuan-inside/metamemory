"""identity 能力包（ADR-007）：自助账号/会话/Agent 签发/任务收据。"""

from __future__ import annotations

from metamemory.kernel import Kernel, PackInstance
from metamemory_framework.pack import PackSpec
from metamemory_framework.resources import asset_path

PACK = PackSpec(
    name="identity",
    version=1,
    provides=("identity.credentials", "identity.browser_sessions"),
    schemas=("sqlite_auth_tables.sql",),
)


def install(kernel: Kernel, instance: PackInstance) -> None:
    """装载账号 schema 并构造账号/任务收据服务（框架层原语的产品组装）。"""
    from metamemory.memory.protocol.jobs import JobAuthorization
    from metamemory_framework.security.accounts import AccountAuth

    for name in PACK.schemas:
        kernel.db.ensure_schema(asset_path("schemas") / name)
    kernel.accounts = AccountAuth(kernel.db, kernel.keys, kernel.config.get("auth", {}))
    kernel.jobs = JobAuthorization(kernel)
    instance.services["identity.credentials"] = kernel.keys
