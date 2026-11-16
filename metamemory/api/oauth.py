"""OAuth2 授权码 + PKCE（RFC 6749/7636 子集）：Agent 授权流的 lite 档应用层实现。

流转：资源所有者（admin key）同意 → GET /v1/oauth/authorize 发一次性授权码（绑
code_challenge/redirect_uri/租户，10 分钟）→ Agent POST /v1/oauth/token 凭
code + code_verifier 兑换（S256 验证）→ 签发 agent 角色 API Key（visibility_ceiling=L2）。
码只存 sha256、单次使用；验证失败/过期/重放显式 400（INVALID_GRANT）。
full 档由 APISIX 网关承载同构流（选型 #14）；本模块为协议本体（api 豁免五段签名）。
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time

_CODE_TTL_SECONDS = 600


class OAuthError(Exception):
    """token 端点的 INVALID_GRANT（RFC 6749 §5.2）。"""


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def issue_authorization_code(
    composition: dict,
    client_id: str,
    code_challenge: str,
    redirect_uri: str,
    identity: dict,
    challenge_method: str = "S256",
) -> dict:
    """资源所有者同意：签发一次性授权码（挑战绑定 + 租户绑定）。"""
    if (
        identity.get("principal_kind", "human") != "human"
        or identity.get("owner_actor", identity["actor"]) != identity["actor"]
    ):
        raise OAuthError("Only the human owner may delegate an agent")
    if challenge_method != "S256":
        raise OAuthError("UNSUPPORTED_CHALLENGE_METHOD: 仅支持 S256（RFC 7636）")
    if not client_id or not code_challenge or not redirect_uri:
        raise OAuthError("INVALID_REQUEST: client_id/code_challenge/redirect_uri 必填")
    if not (43 <= len(code_challenge) <= 128):  # RFC 7636：43-128 字符
        raise OAuthError("INVALID_REQUEST: code_challenge 长度须为 43-128")
    code = secrets.token_urlsafe(32)
    composition["db"].execute(
        (
            "INSERT INTO oauth_codes(code_hash, client_id, code_challenge, challenge_method, "
            "redirect_uri, tenant_id, domain_id, actor, scope, expires_at, used) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,0)"
        ),
        (
            _hash(code),
            client_id,
            code_challenge,
            challenge_method,
            redirect_uri,
            identity["tenant_id"],
            identity["domain_id"],
            identity["actor"],
            "agent",
            time.time() + _CODE_TTL_SECONDS,
        ),
    )
    return {
        "code": code,
        "expires_in": _CODE_TTL_SECONDS,
        "state_hint": "lite 档直接返回 code；full 档经 redirect_uri 回传",
    }


def exchange_token(
    composition: dict, grant_type: str, code: str, code_verifier: str, client_id: str, redirect_uri: str = ""
) -> dict:
    """码兑换：PKCE S256 验证 + 单次使用 + 时效 + client/redirect 绑定 → 签发 agent key。"""
    with composition["db"].transaction(lock_key="oauth:" + _hash(code)):
        return _exchange_token(composition, grant_type, code, code_verifier, client_id, redirect_uri)


def _exchange_token(composition, grant_type, code, code_verifier, client_id, redirect_uri):
    if grant_type != "authorization_code":
        raise OAuthError("UNSUPPORTED_GRANT_TYPE: 仅支持 authorization_code")
    if not code or not code_verifier or not client_id:
        raise OAuthError("INVALID_REQUEST: code/code_verifier/client_id 必填")
    if not (43 <= len(code_verifier) <= 128):
        raise OAuthError("INVALID_GRANT: code_verifier 长度非法")
    rows = composition["db"].query("SELECT * FROM oauth_codes WHERE code_hash=?", (_hash(code),))
    if not rows:
        raise OAuthError("INVALID_GRANT: 授权码不存在或已消费")
    record = rows[0]
    if record["used"]:
        raise OAuthError("INVALID_GRANT: 授权码已使用（单次语义）")
    if record["expires_at"] < time.time():
        raise OAuthError("INVALID_GRANT: 授权码已过期")
    if record["client_id"] != client_id:
        raise OAuthError("INVALID_GRANT: client_id 与授权码不符")
    if not redirect_uri or record["redirect_uri"] != redirect_uri:
        raise OAuthError("INVALID_GRANT: redirect_uri 与授权码不符")
    digest = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).rstrip(b"=")
    if not secrets.compare_digest(digest.decode(), record["code_challenge"]):
        raise OAuthError("INVALID_GRANT: PKCE 验证失败（code_verifier 与 challenge 不符）")
    composition["db"].execute("UPDATE oauth_codes SET used=1 WHERE code_hash=?", (_hash(code),))
    access_token = composition["keys"].create(
        record["tenant_id"],
        record["domain_id"],
        record["actor"],
        note=f"oauth:{client_id}",
        role="agent",
        visibility_ceiling="L2",
        owner_actor=record["actor"],
        principal_kind="agent",
    )
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": 0,
        "scope": record["scope"],
        "note": "lite 档 token 即 API Key（明文仅本次返回）",
    }
