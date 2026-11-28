"""REST 受理面（豁免五段签名，_00.conventions.signature_exemptions）。

路由全量（_06/01）：add(202+task_id) / search（fused|grep NDJSON + verify 精确验证）/
context / manage.{correct,visibility,authz,forget} / intents（declare+confirm-card）/
memories/{id} + history / tasks/{id}/events(SSE) / audit / metering / metrics / mcp。
认证：Authorization: Bearer <api-key>（key 即查询者；零配置引导期放行默认租户）。
FastAPI 为可选依赖；未安装时 create_app 返回 None（lite CLI 模式）。
"""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _package_version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# 版本唯一正本 = pyproject.toml（PRODUCTION.md 版本纪律）：运行期从包元数据读取；
# 源码运行（未安装 wheel）取 0.0.0 开发占位（FastAPI/OpenAPI 要求非空版本）。
try:
    PACKAGE_VERSION = _package_version("metamemory")
except PackageNotFoundError:
    PACKAGE_VERSION = "0.0.0"

try:
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import PlainTextResponse, Response, StreamingResponse
except ImportError:  # pragma: no cover - 骨架环境允许无 fastapi
    FastAPI = None
    HTTPException = None

from metamemory.memory.protocol.actions import build_table
from metamemory.memory.protocol.context import PolicyCallCache, bind_inference_scope, build_context  # noqa: F401 下沉复导出
from metamemory_framework.container.types import Evolution
from metamemory_framework.observe.metrics import MetricsImpl
from metamemory_framework.security.context import make_tenant, set_tenant

# 动作表（ADR-007）：动词→ActionSpec（roles/human_only/守卫），REST 与 MCP 单一事实源。
_ACTION_TABLE = build_table()


class RateLimiter:
    """所有 API 进程共用的固定窗口限流；身份只保存散列。"""

    def __init__(self, db, max_requests=600, window_seconds=60):
        self.db, self.max_requests, self.window_seconds = (
            db,
            max_requests,
            window_seconds,
        )

    def allow(self, identity):
        import hashlib
        import time

        now, key = time.time(), hashlib.sha256(identity.encode()).hexdigest()
        with self.db.transaction(lock_key="rate:" + key) as conn:
            conn.execute(
                "DELETE FROM api_rate_limits WHERE window_start<?",
                (now - self.window_seconds,),
            )
            row = conn.execute("SELECT window_start,hits FROM api_rate_limits WHERE identity=?", (key,)).fetchone()
            if row is not None and row["hits"] >= self.max_requests:
                return False, max(1, int(self.window_seconds - (now - row["window_start"])))
            conn.execute(
                "INSERT INTO api_rate_limits VALUES(?,?,1) ON CONFLICT(identity) "
                "DO UPDATE SET hits=api_rate_limits.hits+1",
                (key, now),
            )
            return True, 0


def _now() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def call_protocol(composition: dict, verb: str, payload: dict, headers: dict) -> tuple[dict, dict]:
    """协议分派（REST 与 MCP 共用，ADR-007 查表）：key 即查询者 → 守卫按 ActionSpec 数据执行 → 六段步骤。"""
    action = _ACTION_TABLE.get(verb)
    if action is None:
        raise KeyError(verb)
    _require_role(verb, composition, headers)
    if action.human_only and not _is_admin(composition, headers):
        raise _Forbidden(action.guard_message)
    tenant_ids = _tenant_from_headers(composition, headers)
    _enforce_cell(composition, tenant_ids[0])
    tenant = _with_traceparent(make_tenant(*tenant_ids), headers)
    set_tenant(tenant)
    context = build_context(composition, tenant)
    context.session.update(_org_context(composition, _identity(composition, headers), headers))
    if context.session.get("credential_kind") == "browser":
        from copy import deepcopy

        context.config = deepcopy(context.config)
        context.config["processing"]["mode"] = "nlp"
    bind_inference_scope(composition, context, tenant)
    payload = {
        k: v for k, v in payload.items() if k not in ("_identity", "principal_kind", "owner_actor", "credential_id")
    }
    if verb == "add":
        payload["event"] = {**payload.get("event", {}), "actor": context.session["owner_actor"] or tenant.actor}
        if context.session.get("org_role"):  # chg-011：组织域写入默认 L3（域内），显式声明优先
            payload["event"].setdefault("visibility", "L3")

    if verb == "intent_declare" and context.session["role"] == "agent":
        payload = {**payload, "origin": "agent_candidate"}
    if action.owner_guard:
        from metamemory.memory.protocol.access import is_owner

        ref = payload.get("memory_id") or payload.get("intent_id") or payload.get("object_ref")
        entry = composition["store"].entries.get(ref or "")
        if not _is_admin(composition, headers) or entry is None or not is_owner(context, tenant, entry):
            raise _Forbidden("Only the human owner may govern this memory")
    if action.ceiling_guard:
        ceiling = context.session["visibility_ceiling"]
        levels = ("L1", "L2", "L3", "L3D", "L4", "L5")
        entry = composition["store"].entries.get(payload.get("memory_id", ""))
        target = payload.get("target_level")
        if (
            ceiling not in levels
            or (
                entry is not None
                and entry.tenant_id == tenant.tenant_id
                and levels.index(entry.visibility) > levels.index(ceiling)
            )
            or (target in levels and levels.index(target) > levels.index(ceiling))
        ):
            raise _Forbidden("key 的可见性上限不允许该治理操作")
    metrics, evolution, output = composition["console_metrics"], Evolution(), {}
    method = composition["registry"].lookup(action.handler)
    if method is None:
        raise KeyError(f"步骤未注册: {action.handler}")
    ok = method(payload, output, context, tenant, metrics, evolution)
    meta = {
        "ok": ok,
        "reason_code": evolution.reason_code,
        "reason": (
            evolution.reason
            or ("Request validation failed" if evolution.reason_code == "VALID_FAILED" else "Operation unavailable")
        )
        if not ok
        else None,
        "retryable": evolution.retryable,
    }
    if not ok:
        output = {
            "error": evolution.reason_code,
            "reason": meta["reason"],
        }
    return output, meta


def _org_context(composition: dict, identity: dict, headers: dict) -> dict:
    """组织上下文切换（chg-011 R1）：x-mm-org 头 → 校验有效成员身份后切换租户（fail-closed）。

    身份凭证仍是个人凭证（session/key 活性已由 _identity 验证）；组织域内成员资格
    是独立判权面（org_members.state=accepted）。agent 凭证暂不入组织上下文（R1 边界）。
    """
    org_tenant = (headers.get("x-mm-org") or "").strip()
    if not org_tenant:
        return identity
    if identity.get("principal_kind") != "human":
        raise _Forbidden("ORG-4031: 组织上下文暂只接受人类凭证（agent 委托另立）")
    db = composition["db"]
    rows = db.query("SELECT tenant_id, org_domain, org_actor, name FROM orgs WHERE tenant_id=?", (org_tenant,))
    if not rows:
        raise _Forbidden("ORG-4040: 组织不存在")
    org = dict(rows[0])
    member = db.query(
        "SELECT role, revision FROM org_members WHERE tenant_id=? AND personal_actor=? AND state='accepted'",
        (org_tenant, identity["actor"]),
    )
    if not member:
        raise _Forbidden("ORG-4030: 非本组织有效成员")
    return {
        **identity,
        "tenant_id": org_tenant,
        "domain_id": org["org_domain"],
        "org_tenant": org_tenant,  # 组织任务标记：worker 以此重导出切换并实时复检成员资格
        "org_role": member[0]["role"],
        "org_actor": org["org_actor"],
        "org_name": org["name"],
    }


def _tenant_from_headers(composition: dict, headers: dict) -> tuple[str, str, str]:
    identity = _org_context(composition, _identity(composition, headers), headers)
    return identity["tenant_id"], identity["domain_id"], identity["actor"]


def _identity(composition: dict, headers: dict) -> dict:
    from http.cookies import SimpleCookie

    cookie = SimpleCookie()
    try:
        cookie.load(headers.get("cookie", ""))
    except Exception:
        raise AuthError("无效会话") from None
    session = cookie.get("mm_session")
    if session is not None:
        if headers.get("authorization") or headers.get("x-api-key"):
            raise AuthError("不能混用网页登录和 API Key")
        identity = composition["accounts"].resolve_session(session.value, touch=False)
        if identity is None:
            raise AuthError("请重新登录")
        return identity
    key = headers.get("authorization", "").removeprefix("Bearer ").strip() or headers.get("x-api-key", "").strip()
    try:
        return composition["keys"].require_identity(key or None)
    except PermissionError as exc:
        raise AuthError(str(exc)) from exc


def _is_admin(composition: dict, headers: dict) -> bool:
    identity = _identity(composition, headers)
    return (
        identity["role"] == "admin"
        and identity["principal_kind"] == "human"
        and identity["owner_actor"] == identity["actor"]
    )


def _enforce_cell(composition, tenant_id: str) -> None:
    """Cell 路由强制（ADR-012）：身份租户∉本 cell → 421 MISDIRECTED；single 模式恒等零开销。"""
    directory = composition.get("directory")
    if directory is None or directory.mode != "cell":
        return
    target = directory.cell_of(tenant_id)
    if target == directory.cell_id:
        return
    raise _Misdirected(
        f"DIR-4210: 租户 {tenant_id} 归属 cell {target or '<unknown>'}，本 cell={directory.cell_id}", target
    )


def _with_traceparent(tenant, headers: dict):
    """W3C traceparent → tenant trace_id 接续（best-effort：非法头忽略，租户自带 trace 优先）。"""
    from metamemory_framework.observe.otel import parse_traceparent

    incoming = parse_traceparent(headers.get("traceparent", ""))
    if incoming and not (len(tenant.trace_id) == 32 and all(c in "0123456789abcdef" for c in tenant.trace_id)):
        from dataclasses import replace

        return replace(tenant, trace_id=incoming)
    return tenant


def _access_context(composition, headers):
    identity = _org_context(composition, _identity(composition, headers), headers)
    _enforce_cell(composition, identity["tenant_id"])
    tenant = _with_traceparent(make_tenant(identity["tenant_id"], identity["domain_id"], identity["actor"]), headers)
    context = build_context(composition, tenant)
    context.session.update(identity)
    return context, tenant


def _require_role(verb: str, composition: dict, headers: dict) -> None:
    identity = _identity(composition, headers)
    action = _ACTION_TABLE.get(verb)
    if action is None or identity["role"] not in action.roles:  # AUTH-4030：scope 不足以覆盖该动作
        raise _Forbidden(f"AUTH-4030: key 角色 {identity['role']} 无权执行 {verb}（申请授权，不可绕行）")


class _Forbidden(PermissionError):
    """AUTH-4030。"""


class _Misdirected(PermissionError):
    """DIR-4210：租户不属于本 cell（ADR-012 路由强制）。携带目标 cell 供网关重定向。"""

    def __init__(self, message: str, target_cell: str | None = None):
        super().__init__(message)
        self.target_cell = target_cell


class AuthError(PermissionError):
    """认证失败（AUTH-4010）。"""


def _validate_event(body: dict) -> None:
    """API-001/002 请求校验（合同「校验规则」列）：必填字段 + content 非空 → VALID-4001。"""
    missing = [f for f in ("source_uri", "content", "actor", "occurred_at") if not body.get(f)]
    if missing:
        raise HTTPException(
            status_code=400,
            detail={"error": "VALID-4001", "reason": f"缺必填字段: {missing}"},
        )
    if not str(body["content"]).strip():
        raise HTTPException(status_code=400, detail={"error": "VALID-4001", "reason": "content 为空"})


def create_app(composition: dict):
    """构建 FastAPI 应用；核心逻辑全部下沉为六段方法，handler 只做适配。"""
    if FastAPI is None:
        return None
    from contextlib import asynccontextmanager

    from .mcp import McpEndpoint

    mcp_endpoint = McpEndpoint(composition)

    @asynccontextmanager
    async def lifespan(app):
        async with mcp_endpoint.manager.run():
            yield

    app = FastAPI(title="MetaMemory", version=PACKAGE_VERSION, lifespan=lifespan)
    from .limits import RequestSizeLimit

    app.add_middleware(RequestSizeLimit)

    @app.get("/v1/identity")
    def identity(request: Request):
        who = _identity(composition, _headers(request))
        private = {"password_version", "account_id", "credential_kind", "web_session_id"}
        if who.get("credential_kind") == "browser":
            private.add("credential_id")
        return {k: v for k, v in who.items() if k not in private}

    @app.get("/health/live")
    def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    def ready():
        import time

        try:
            composition["db"].query("SELECT 1")
            beats = composition["db"].query(
                "SELECT MAX(CAST(value AS DOUBLE PRECISION)) AS latest FROM kv_counters WHERE nam"
                "e LIKE 'worker.heartbeat.%'"
            )
            worker_ready = bool(beats[0]["latest"] and time.time() - float(beats[0]["latest"]) < 90)
            cfg = composition["config"]["inference"]
            from metamemory.config import processing_mode

            mode = processing_mode(composition["config"])
            configured = mode == "nlp" or bool(cfg.get("base_url") and cfg.get("model"))
        except Exception:
            return _json({"status": "unavailable"}, status=503)
        return _json(
            {
                "status": "ready" if worker_ready and configured else "unavailable",
                "worker": worker_ready,
                "processing_mode": mode,
                "inference_configured": bool(cfg.get("base_url") and cfg.get("model")),
            },
            status=200 if worker_ready and configured else 503,
        )

    @app.get("/v1/console/state")
    def console_state(request: Request):
        headers = _headers(request)
        if not _is_admin(composition, headers):
            raise _Forbidden("Only the human owner may use the console")
        context, tenant = _access_context(composition, headers)
        from metamemory.memory.protocol.access import scope_for

        sql, args = scope_for(context, tenant, purpose="search").eligible_entries()
        count = composition["db"].query("SELECT COUNT(*) AS n FROM (" + sql + ") visible", args)[0]["n"]
        tasks = []
        for row in composition["db"].query(
            "SELECT id FROM tasks WHERE tenant_id=? ORDER BY created_at DESC LIMIT 50", (tenant.tenant_id,)
        ):
            try:
                task = task_record(composition, headers, row["id"])
            except PermissionError:
                continue
            tasks.append(
                {
                    "task_id": task["task_id"],
                    "status": task["status"],
                    "nodes": {k: v["status"] for k, v in task["steps"].items()},
                }
            )
        return {
            "profile": composition["profile"],
            "config": {},
            "store": {"entries": count},
            "tasks": tasks,
            "steps": [],
            "metrics": {},
            "review_queue": [],
            "eval": None,
            "inference_configured": bool(composition["config"]["inference"].get("model")),
        }

    import sqlite3

    @app.exception_handler(sqlite3.Error)
    async def storage_failure(request: Request, exc):
        composition["console_metrics"].counter("storage.errors")
        return _json({"error": "STORAGE_UNAVAILABLE", "retryable": True}, status=503)

    if composition["config"]["storage"].get("backend") == "postgres":
        import psycopg
        from psycopg_pool import PoolTimeout

        app.add_exception_handler(psycopg.Error, storage_failure)
        app.add_exception_handler(PoolTimeout, storage_failure)

    @app.exception_handler(AuthError)
    async def _auth_error(request: Request, exc: AuthError):
        return _json({"error": "AUTH-4010", "reason": str(exc)}, status=401)

    @app.exception_handler(_Forbidden)
    async def _forbidden_error(request: Request, exc: _Forbidden):
        return _json({"error": "AUTH-4030", "reason": str(exc)}, status=403)

    @app.exception_handler(_Misdirected)
    async def _misdirected_error(request: Request, exc: _Misdirected):
        from fastapi.responses import JSONResponse

        headers = {"x-mm-target-cell": exc.target_cell} if exc.target_cell else {}
        if composition.get("config", {}).get("cell", {}).get("gateway_hint"):
            headers["x-mm-gateway"] = composition["config"]["cell"]["gateway_hint"]
        return JSONResponse(
            content={"error": "DIR-4210", "reason": str(exc)}, status_code=421, headers=headers
        )

    limiter = RateLimiter(composition["db"])

    @app.middleware("http")
    async def _rate_limit(request: Request, call_next):
        if not request.url.path.startswith("/v1/auth/") and request.url.path not in (
            "/health/live",
            "/health/ready",
            "/v1/oauth/token",
            "/",
            "/console",
        ):
            try:
                who = _identity(composition, dict(request.headers))
                if who.get("credential_kind") == "browser":
                    _local_request(request)
                    composition["accounts"].resolve_session(request.cookies.get("mm_session", ""), touch=True)
                    if request.method not in ("GET", "HEAD", "OPTIONS") or request.url.path == "/v1/oauth/authorize":
                        _origin(request)
                        if not composition["accounts"].check_csrf(who, request.headers.get("x-csrf-token", "")):
                            return _json({"error": "CSRF_INVALID", "reason": "请刷新页面后重试"}, status=403)
            except (AuthError, _Forbidden) as exc:
                return _json(
                    {"error": "AUTH-4030" if isinstance(exc, _Forbidden) else "AUTH-4010", "reason": str(exc)},
                    status=403 if isinstance(exc, _Forbidden) else 401,
                )
        client = request.client.host if request.client else "anonymous"
        key = request.headers.get("authorization", "") or request.headers.get("x-api-key", "") or client
        from starlette.concurrency import run_in_threadpool

        allowed, retry_after = await run_in_threadpool(limiter.allow, key)
        if not allowed:  # RATE-4291：速率超限，按 Retry-After 退避
            response = _json({"error": "RATE-4291", "reason": "速率超限"}, status=429)
            response.headers["Retry-After"] = str(retry_after)
            return response
        response = await call_next(request)
        if request.url.path.startswith("/v1/keys") or request.url.path.startswith("/v1/auth/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def _headers(request: Request) -> dict:
        return {
            "authorization": request.headers.get("authorization", ""),
            "x-api-key": request.headers.get("x-api-key", ""),
            "cookie": request.headers.get("cookie", ""),
            "x-mm-org": request.headers.get("x-mm-org", ""),
        }

    def _json(data, status: int = 200) -> Response:
        from fastapi.responses import JSONResponse

        return JSONResponse(content=data, status_code=status)

    from metamemory_framework.security.accounts import AccountError

    @app.exception_handler(AccountError)
    async def account_error(request: Request, exc):
        response = _json({"error": exc.code, "reason": exc.message}, status=exc.status)
        response.headers["Cache-Control"] = "no-store"
        if exc.retry_after is not None:
            response.headers["Retry-After"] = str(exc.retry_after)
        return response

    def _local_request(request):
        import ipaddress

        if composition["config"].get("auth", {}).get("mode", "local") != "local":
            raise _Forbidden("本地账号入口未开启")
        try:
            allowed = request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
        except ValueError:
            allowed = False
        if not allowed:
            raise _Forbidden("账号入口仅限本机使用")

    def _origin(request):
        from urllib.parse import urlsplit

        value = request.headers.get("origin", "")
        origin = urlsplit(value)
        if (
            not value
            or origin.scheme not in ("http", "https")
            or origin.netloc != request.headers.get("host", "")
            or origin.path not in ("", "/")
            or origin.query
            or origin.fragment
            or origin.username
            or origin.password
        ):
            raise _Forbidden("页面来源校验失败")

    def _auth_request(request, mutate=False):
        _local_request(request)
        if request.headers.get("authorization") or request.headers.get("x-api-key"):
            raise AuthError("账号入口不接受 API Key")
        if mutate:
            _origin(request)

    def _session_response(result, set_cookie=False):
        identity = result["identity"]
        public = {
            k: identity[k]
            for k in ("tenant_id", "domain_id", "actor", "role", "principal_kind", "owner_actor", "visibility_ceiling")
        }
        response = _json(
            {
                "user": result["user"],
                "identity": public,
                "csrf_token": result["csrf_token"],
                "idle_expires_at": result["idle_expires_at"],
                "absolute_expires_at": result["absolute_expires_at"],
            }
        )
        response.headers["Cache-Control"] = "no-store"
        if set_cookie:
            response.set_cookie(
                "mm_session",
                result["cookie_value"],
                httponly=True,
                samesite="Strict",
                max_age=composition["config"].get("auth", {}).get("session_absolute_seconds", 43200),
                path="/",
            )
            response.delete_cookie("mm_challenge", path="/", httponly=True, samesite="Strict")
        return response

    @app.get("/v1/auth/challenge")
    def auth_challenge(request: Request):
        _auth_request(request)
        result = composition["accounts"].issue_challenge(request.client.host)
        response = _json({"csrf_token": result["csrf_token"], "expires_at": result["expires_at"]})
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(
            "mm_challenge",
            result["cookie_value"],
            httponly=True,
            samesite="Strict",
            max_age=composition["config"].get("auth", {}).get("challenge_seconds", 300),
            path="/",
        )
        return response

    @app.post("/v1/auth/register")
    def auth_register(body: dict, request: Request):
        _auth_request(request, True)
        result = composition["accounts"].register(
            body.get("username"),
            body.get("password"),
            request.cookies.get("mm_challenge", ""),
            request.headers.get("x-csrf-token", ""),
            request.client.host,
            old_cookie=request.cookies.get("mm_session", ""),
        )
        return _session_response(result, True)

    @app.post("/v1/auth/login")
    def auth_login(body: dict, request: Request):
        _auth_request(request, True)
        result = composition["accounts"].login(
            body.get("username"),
            body.get("password"),
            request.cookies.get("mm_challenge", ""),
            request.headers.get("x-csrf-token", ""),
            request.client.host,
            old_cookie=request.cookies.get("mm_session", ""),
        )
        return _session_response(result, True)

    @app.get("/v1/auth/session")
    def auth_session(request: Request):
        _auth_request(request)
        result = composition["accounts"].session_payload(request.cookies.get("mm_session", ""))
        if result is None:
            response = _json({"error": "AUTH-4010", "reason": "请登录"}, status=401)
            response.headers["Cache-Control"] = "no-store"
            response.delete_cookie("mm_session", path="/", httponly=True, samesite="Strict")
            return response
        return _session_response(result)

    def _logout(request, all_sessions):
        _auth_request(request, True)
        result = composition["accounts"].logout(
            request.cookies.get("mm_session", ""), request.headers.get("x-csrf-token", ""), all_sessions=all_sessions
        )
        response = _json(result)
        response.headers["Cache-Control"] = "no-store"
        response.delete_cookie("mm_session", path="/", httponly=True, samesite="Strict")
        return response

    @app.post("/v1/auth/logout")
    def auth_logout(request: Request):
        return _logout(request, False)

    @app.post("/v1/auth/logout-all")
    def auth_logout_all(request: Request):
        return _logout(request, True)

    @app.post("/v1/auth/password")
    def auth_password(body: dict, request: Request):
        _auth_request(request, True)
        if type(body.get("revoke_agents")) is not bool:
            raise HTTPException(status_code=400, detail="revoke_agents 必须明确选择")
        result = composition["accounts"].change_password(
            request.cookies.get("mm_session", ""),
            request.headers.get("x-csrf-token", ""),
            body.get("current_password"),
            body.get("new_password"),
            body["revoke_agents"],
        )
        response = _json(result)
        response.headers["Cache-Control"] = "no-store"
        response.delete_cookie("mm_session", path="/", httponly=True, samesite="Strict")
        return response

    def _run(verb: str, payload: dict, request: Request, ok_status: int = 200):
        out, meta = call_protocol(composition, verb, payload, _headers(request))
        if not meta["ok"]:
            raise HTTPException(status_code=_status(meta["reason_code"]), detail=meta)
        return _json(out, status=ok_status)

    from fastapi.exception_handlers import request_validation_exception_handler
    from fastapi.exceptions import RequestValidationError

    from metamemory.memory.protocol.opportunities import OpportunityError

    @app.exception_handler(RequestValidationError)
    async def opportunity_validation_error(request: Request, exc):
        if request.url.path.startswith("/v1/opportunities/"):
            response = _json({"error": "INVALID_REQUEST", "reason": "请求格式不正确，请检查后重试"}, status=400)
            response.headers["Cache-Control"] = "no-store"
            return response
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(OpportunityError)
    async def opportunity_error(request: Request, exc):
        response = _json({"error": exc.code, "reason": exc.message}, status=exc.status)
        response.headers["Cache-Control"] = "no-store"
        return response

    def _opportunity_result(data):
        response = _json(data)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/v1/opportunities/settings")
    def opportunity_settings(request: Request, profile_id: str = ""):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["opportunities"].settings(who, profile_id))

    @app.post("/v1/opportunities/settings")
    def configure_opportunity(body: dict, request: Request):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["opportunities"].configure(who, body))

    @app.post("/v1/opportunities/discover")
    def discover_opportunities(body: dict, request: Request):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["opportunities"].discover(who, body))

    @app.get("/v1/opportunities/followups")
    def list_followups(request: Request, state: str = "saved", after: str = "", limit: int = 10):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["followups"].list(who, state=state, after=after, limit=limit))

    @app.post("/v1/opportunities/followups")
    def update_followup(body: dict, request: Request):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["followups"].update(who, body))

    @app.get("/v1/opportunities/followups/{profile_id}")
    def get_followup(profile_id: str, request: Request):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["followups"].get(who, profile_id))

    @app.get("/v1/opportunities/{profile_id}")
    def opportunity_detail(profile_id: str, request: Request):
        who = _identity(composition, _headers(request))
        return _opportunity_result(composition["opportunities"].detail(who, profile_id))

    # ---- API-001 add（任务式受理：202 + task_id + SSE；worker 异步执行）----

    @app.post("/v1/protocol")
    def layer_protocol(body: dict, request: Request):
        action, payload = body.get("action"), body.get("body", {})
        spec = _ACTION_TABLE.get(action)
        if spec is None or not spec.protocol_entry or not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="INVALID_LAYER_ACTION")
        return _run(action, payload, request)

    @app.post("/v1/memories", status_code=202)
    def add_memory(body: dict, request: Request):
        _require_role("add", composition, _headers(request))
        _validate_event(body)  # 受理面合同校验（VALID-4001）
        return _run("add", {"event": body}, request, ok_status=202)

    # ---- API-002 importBatch（多源导入，分批轻导入：逐事件受理，独立幂等键）----

    @app.post("/v1/memories:importBatch")
    def import_batch(body: dict, request: Request):
        _require_role("add", composition, _headers(request))
        events = body.get("events") or []
        accepted, errors = [], []
        for index, event in enumerate(events[:1000]):  # 单批上限（容量配额）
            try:
                _validate_event(event)  # 逐事件合同校验
                out, meta = call_protocol(composition, "add", {"event": event}, _headers(request))
                if meta["ok"]:
                    accepted.append(
                        {
                            "index": index,
                            "task_id": out.get("task_id"),
                            "replayed": out.get("idempotency", {}).get("replayed"),
                        }
                    )
                else:
                    errors.append(
                        {
                            "index": index,
                            "error": meta["reason_code"],
                            "reason": meta["reason"],
                        }
                    )
            except AuthError as exc:
                raise HTTPException(status_code=401, detail=str(exc)) from exc
            except HTTPException as exc:  # 校验失败：逐条报错（VALID-4001），不炸整批
                detail = exc.detail if isinstance(exc.detail, dict) else {"reason": exc.detail}
                errors.append(
                    {
                        "index": index,
                        "error": detail.get("error", "VALID-4001"),
                        "reason": detail.get("reason", ""),
                    }
                )
        return _json(
            {
                "accepted": accepted,
                "errors": errors,
                "total": len(events),
                "accepted_count": len(accepted),
            }
        )

    # ---- API-003 search（fused / grep NDJSON；verify 精确验证）----

    @app.post("/v1/search")
    def search(body: dict, request: Request):
        out, meta = call_protocol(composition, "search", body, _headers(request))
        if not meta["ok"]:
            raise HTTPException(status_code=_status(meta["reason_code"]), detail=meta)
        if body.get("mode") == "grep":  # 原文捞回通道（NDJSON，行结构=稳定契约）
            lines = [
                json.dumps(
                    {
                        k: item.get(k)
                        for k in (
                            "episode_id",
                            "segment_id",
                            "span",
                            "text",
                            "score",
                            "source_uri",
                        )
                    },
                    ensure_ascii=False,
                )
                for item in out.get("items", [])
            ]
            return Response(
                "\n".join(lines) + ("\n" if lines else ""),
                media_type="application/x-ndjson",
            )
        return _json(out)

    # ---- API-005 context（可选动词）----

    @app.post("/v1/context")
    def context_verb(body: dict, request: Request):
        if body.get("purpose", "agent-context") != "agent-context":
            raise HTTPException(status_code=400, detail="Context requires agent-context permission")
        out, meta = call_protocol(
            composition,
            "search",
            {
                "query": body.get("query", ""),
                "token_budget": body.get("token_budget", composition["config"]["recall"]["token_budget"]),
                "scope": body.get("scope", "self"),
                "purpose": "agent-context",
                "top_k": body.get("top_k", 10),
            },
            _headers(request),
        )
        if not meta["ok"]:
            raise HTTPException(status_code=_status(meta["reason_code"]), detail=meta)
        # API-005 合同：组装后的上下文文本 + 取舍标记 + 预算消耗（附加溯源引用）
        lines = [
            f"- {item.get('content', '')}（{item.get('confidence_label')}，"
            f"溯源 {item.get('episode_ref')}#{item.get('span', {}).get('start')}-"
            f"{item.get('span', {}).get('end')}）"
            for item in out.get("items", [])
        ]
        context_text = "\n".join(lines) if lines else "（无命中：不知道就说不知道）"
        for item in out.get("items", []):
            item["packed"] = True  # 组装取舍标记
        return _json(
            {
                "context": context_text,
                "items": out.get("items", []),
                "budget_used": sum(item.get("tokens", 0) for item in out.get("items", [])),
            }
        )

    @app.get("/v1/social/intents")
    def list_social_intents(request: Request, limit: int = 50, after: str = ""):
        return _run("social_intents", {"limit": limit, "after": after}, request)

    @app.get("/v1/relationships")
    def list_relationships(request: Request, limit: int = 50, after: str = ""):
        return _run("social_list", {"limit": limit, "after": after}, request)

    @app.post("/v1/relationships")
    def invite_relationship(body: dict, request: Request):
        return _run("social_invite", body, request)

    @app.post("/v1/relationships/{relationship_id}/respond")
    def respond_relationship(relationship_id: str, body: dict, request: Request):
        return _run("social_respond", {**body, "relationship_id": relationship_id}, request)

    @app.post("/v1/relationships/{relationship_id}/shares")
    def share_relationship(relationship_id: str, body: dict, request: Request):
        return _run("social_share", {**body, "relationship_id": relationship_id}, request)

    @app.post("/v1/relationships/{relationship_id}/shares/{memory_id}/withdraw")
    def withdraw_relationship_share(relationship_id: str, memory_id: str, request: Request):
        return _run(
            "social_withdraw",
            {"relationship_id": relationship_id, "memory_id": memory_id},
            request,
        )

    # ---- API-006/007 单条读取与双时态历史 ----

    @app.get("/v1/memories/{memory_id}")
    def get_memory(memory_id: str, request: Request):
        from metamemory.memory.protocol.access import external_view, is_owner, may_read

        context, tenant = _access_context(composition, _headers(request))
        entry = composition["store"].entries.get(memory_id)
        if entry is None or not may_read(context, tenant, memory_id, purpose="search"):
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        result = {
            "memory_id": entry.entry_id,
            "content": entry.object_value,
            "memory_layer": entry.memory_layer,
            "visibility": entry.visibility,
            "source_level": entry.source_level,
            "confidence": entry.confidence,
        }
        if not is_owner(context, tenant, entry):
            result = external_view(result)
        return _json(result)

    @app.get("/v1/memories/{memory_id}/history")
    def memory_history(memory_id: str, request: Request):
        from metamemory.memory.protocol.access import is_owner, may_read

        context, tenant = _access_context(composition, _headers(request))
        store = composition["store"]
        first = store.entries.get(memory_id)
        if (
            first is None
            or not is_owner(context, tenant, first)
            or not may_read(context, tenant, memory_id, purpose="search")
        ):
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        newest, seen = memory_id, set()
        while newest not in seen and len(seen) < 1000:
            seen.add(newest)
            newer = next(
                (
                    e.entry_id
                    for e in store.entries.values()
                    if e.supersedes == newest
                    and is_owner(context, tenant, e)
                    and may_read(context, tenant, e.entry_id, purpose="search")
                ),
                None,
            )
            if newer is None:
                break
            newest = newer
        chain, current, seen = [], newest, set()
        while current and current not in seen and len(seen) < 1000:
            seen.add(current)
            entry = store.entries.get(current)
            if (
                entry is None
                or not is_owner(context, tenant, entry)
                or not may_read(context, tenant, current, purpose="search")
            ):
                break
            chain.append(
                {
                    "memory_id": current,
                    "content": entry.object_value,
                    "memory_layer": entry.memory_layer,
                    "valid_from": entry.valid_from,
                    "valid_to": entry.valid_to,
                    "learned_at": entry.learned_at,
                }
            )
            current = entry.supersedes
        return _json({"memory_id": memory_id, "chain": chain})

    # ---- API-008~011 manage 四子动词 ----

    @app.post("/v1/manage/{action}")
    def manage(action: str, body: dict, request: Request):
        if action not in ("correct", "visibility", "authz", "forget"):
            raise HTTPException(status_code=404, detail="UNKNOWN_MANAGE_ACTION")
        _require_role(f"manage_{action}", composition, _headers(request))
        return _run(f"manage_{action}", body, request)

    # ---- API-013/014 意图（声明直生效 / Agent 候选 + 确认卡片）----

    @app.post("/v1/intents")
    def declare_intent(body: dict, request: Request):
        _require_role("intent_declare", composition, _headers(request))
        return _run("intent_declare", body, request)

    @app.get("/v1/intents/{intent_id}/confirm-card")
    def confirm_card(intent_id: str, request: Request):
        _guard(composition, _headers(request))
        intent = composition["store"].get_intent(intent_id)
        if intent is None:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        entry = composition["store"].entries.get(intent.entry_id)
        identity = _identity(composition, _headers(request))
        context, tenant = _access_context(composition, _headers(request))
        from metamemory.memory.protocol.access import is_owner, may_read

        if (
            entry is None
            or entry.tenant_id != identity["tenant_id"]
            or entry.domain_id != identity["domain_id"]
            or identity["principal_kind"] != "human"
            or not is_owner(context, tenant, entry)
            or not may_read(context, tenant, entry.entry_id, purpose="search")
        ):
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return _json(
            {
                "intent_id": intent_id,
                "state": intent.state,
                "content": entry.object_value if entry else "",
                "visibility": intent.visibility,
                "ttl_expires_at": intent.ttl_expires_at,
                "origin": intent.origin,
                "expected_response": intent.expected_response,
            }
        )

    @app.post("/v1/intents/{intent_id}/confirm")
    def confirm_intent(intent_id: str, body: dict, request: Request):
        _require_role("intent_confirm", composition, _headers(request))
        return _run(
            "intent_confirm",
            {"intent_id": intent_id, "decision": body.get("decision", "confirm")},
            request,
        )

    # ---- API-012 SSE 进度订阅 ----

    @app.get("/v1/tasks/{task_id}/events")
    def task_events(task_id: str, request: Request):
        headers = _headers(request)
        try:
            task_record(composition, headers, task_id)
        except PermissionError:
            raise HTTPException(status_code=404, detail="NOT_FOUND") from None

        def stream():
            import time

            deadline = time.monotonic() + 300
            previous = None
            while time.monotonic() < deadline:
                try:
                    record = task_record(composition, headers, task_id)
                except PermissionError:
                    return
                payload = {"task_id": task_id, "status": record["status"]}
                if payload != previous:
                    yield "data: " + json.dumps(payload) + "\n\n"
                    previous = payload
                if record["status"] in ("succeeded", "failed", "partial", "canceled"):
                    yield "event: done\ndata: " + json.dumps({"task_id": task_id}) + "\n\n"
                    return
                yield ": heartbeat\n\n"
                time.sleep(0.5)

        return StreamingResponse(stream(), media_type="text/event-stream")

    # ---- 任务面：运行流程（consolidate/recompute 手动触发）与查询 ----

    @app.post("/v1/tasks")
    def run_pipeline(body: dict, request: Request):
        if not _is_admin(composition, _headers(request)):
            raise _Forbidden("仅管理员可提交维护任务")
        if _identity(composition, _headers(request)).get("credential_kind") == "browser":
            raise _Forbidden("网页登录只支持本次记忆的本地整理")
        pipeline_name = body.get("pipeline", "")
        if pipeline_name not in ("consolidate", "recompute"):
            raise HTTPException(status_code=400, detail="INVALID_PIPELINE")
        pipeline = composition["flows"].get(pipeline_name)
        if pipeline is None:
            raise HTTPException(status_code=404, detail="UNKNOWN_PIPELINE")
        engine = composition["engine"]
        tenant = make_tenant(*_tenant_from_headers(composition, _headers(request)))
        params = {"_identity": _identity(composition, _headers(request))}
        task_id = engine.submit(
            pipeline,
            params=params,
            tenant_id=tenant.tenant_id,
            config_snapshot=composition["config"],
        )
        return _json({"task_id": task_id, "status": "pending"}, status=202)

    @app.get("/v1/tasks/{task_id}")
    def task_detail(task_id: str, request: Request):
        try:
            return _json(task_record(composition, _headers(request), task_id))
        except PermissionError:
            raise HTTPException(status_code=404, detail="NOT_FOUND") from None

    @app.post("/v1/tasks/{task_id}/cancel")
    def cancel_task(task_id: str, request: Request):
        headers = _headers(request)
        try:
            task_record(composition, headers, task_id)
        except PermissionError:
            raise HTTPException(status_code=404, detail="NOT_FOUND") from None
        who = _identity(composition, headers)
        if who["principal_kind"] not in ("human", "agent") or who["role"] == "reader":
            raise _Forbidden("无权取消任务")
        with composition["db"].transaction():
            row = composition["db"].query(
                composition["db"].for_update("SELECT status FROM tasks WHERE id=?"), (task_id,)
            )
            status = row[0]["status"]
            if status in ("pending", "running", "waiting"):
                composition["db"].execute(
                    "UPDATE tasks SET status='canceled',lease_owner=NULL,lease_expires_at=NULL WHERE id=?", (task_id,)
                )
                composition["db"].execute("UPDATE task_authorizations SET status='revoked' WHERE task_id=?", (task_id,))
                status = "canceled"
        return {"task_id": task_id, "status": status}

    # ---- 审计/计量/观测 ----

    @app.get("/v1/audit/verify")
    def audit_verify(request: Request):
        if not composition["keys"].is_operator(_identity(composition, _headers(request))["credential_id"]):
            raise _Forbidden("需要平台运维凭证")
        return _json(composition["audit"].verify())

    @app.get("/v1/audit")
    def audit_log(request: Request, limit: int = 100, action: str = ""):
        identity = _identity(composition, _headers(request))
        if not _is_admin(composition, _headers(request)):
            raise _Forbidden("Only the human owner may inspect audit events")
        rows = composition["audit"].tail(
            limit=max(1, min(limit, 1000)),
            tenant_id=identity["tenant_id"],
            domain_id=identity["domain_id"],
            action_prefix=action,
        )
        return _json(
            {
                "records": [
                    {k: r.get(k) for k in ("logged_at", "action", "record_hash")}
                    for r in rows
                    if r.get("who") == identity["owner_actor"]
                ]
            }
        )

    @app.get("/v1/verify/{episode_id}")
    def verify_episode(episode_id: str, request: Request):
        """逐条签名验证（chg-013 R1）：key 即查询者；签名缺失=未签名（显式状态）。"""
        identity = _identity(composition, _headers(request))
        store = composition["store"]
        signing = getattr(store, "signing", None)
        rows = store.db.query(
            "SELECT episode_id, tenant_id, content_hash, actor, occurred_at FROM memory_episodes WHERE episode_id=?",
            (episode_id,),
        )
        if not rows:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        row = dict(rows[0])
        if row["tenant_id"] != identity["tenant_id"]:
            raise _Forbidden("验证对象不在当前身份范围")
        if signing is None:
            return _json({"episode_id": episode_id, "signed": False, "reason": "signing_unavailable_in_deployment"})
        return _json(
            signing.verify(episode_id, row["tenant_id"], row["content_hash"], row["actor"], row["occurred_at"])
        )

    @app.get("/v1/metering/summary")
    def metering_summary(request: Request, tenant: str | None = None):
        identity = _identity(composition, _headers(request))
        if not _is_admin(composition, _headers(request)):
            raise _Forbidden("仅管理员可查看计量")
        tenant = identity["tenant_id"]
        return _json({"summary": composition["metering"].summary(tenant)})

    @app.get("/v1/metrics")
    def metrics_endpoint(request: Request):
        if not composition["keys"].is_operator(_identity(composition, _headers(request))["credential_id"]):
            raise _Forbidden("需要平台运维凭证")
        composition.setdefault("console_metrics", MetricsImpl())
        return PlainTextResponse(
            composition["console_metrics"].prometheus(),
            media_type="text/plain; version=0.0.4",
        )

    # ---- 运维数据面（chg-014，ADR-012：cell 指标/状态聚合 + 只读运维视图；operator 门槛）----

    def _require_operator(request: Request) -> None:
        if not composition["keys"].is_operator(_identity(composition, _headers(request))["credential_id"]):
            raise _Forbidden("需要平台运维凭证")

    @app.post("/v1/ops/ingest")
    def ops_ingest(request: Request, body: dict):
        """cell 指标/状态推送（内部面）：cell_id + metrics[]（≤500）+ 可选 status 快照。"""
        _require_operator(request)
        cell_id = str(body.get("cell_id", "")).strip()
        if not 1 <= len(cell_id) <= 64:
            raise HTTPException(status_code=400, detail={"error": "VALID-4001", "reason": "cell_id 非法"})
        rows = body.get("metrics") or []
        if not isinstance(rows, list) or len(rows) > 500:
            raise HTTPException(status_code=400, detail={"error": "VALID-4001", "reason": "metrics 须为 ≤500 行数组"})
        now = time.time()
        with composition["db"].transaction():
            for row in rows:
                name, value = str(row.get("name", "")), row.get("value")
                if not name or not isinstance(value, (int, float)) or isinstance(value, bool):
                    raise HTTPException(
                        status_code=400,
                        detail={"error": "VALID-4001", "reason": f"指标行非法: {row!r}"},
                    )
                composition["db"].execute(
                    "INSERT INTO cell_metrics(cell_id,reported_at,name,value) VALUES(?,?,?,?) "
                    "ON CONFLICT(cell_id,reported_at,name) DO UPDATE SET value=excluded.value",
                    (cell_id, now, name[:128], float(value)),
                )
            status = body.get("status") or {}
            if status:
                composition["db"].execute(
                    "INSERT INTO cell_status(cell_id,role,reported_at,tenants,episodes,entries,"
                    "storage_bytes,workers_alive,detail) VALUES(?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(cell_id,role) DO UPDATE SET reported_at=excluded.reported_at,"
                    "tenants=excluded.tenants,episodes=excluded.episodes,entries=excluded.entries,"
                    "storage_bytes=excluded.storage_bytes,workers_alive=excluded.workers_alive,"
                    "detail=excluded.detail",
                    (
                        cell_id,
                        str(status.get("role", ""))[:32],
                        now,
                        int(status.get("tenants", 0)),
                        int(status.get("episodes", 0)),
                        int(status.get("entries", 0)),
                        int(status.get("storage_bytes", 0)),
                        int(status.get("workers_alive", 0)),
                        json.dumps({k: status[k] for k in status if k not in
                                    ("role", "tenants", "episodes", "entries", "storage_bytes", "workers_alive")},
                                   ensure_ascii=False)[:8000],
                    ),
                )
        return _json({"ok": True, "cell_id": cell_id, "metrics": len(rows)})

    @app.get("/v1/ops/overview")
    def ops_overview(request: Request):
        """运维总览：本 cell 身份 + 真实队列深度（DB 计数，非内存）+ 存储 + 进程指标快照。"""
        _require_operator(request)
        db = composition["db"]
        counts = {
            row["status"]: row["c"]
            for row in db.query("SELECT status, COUNT(*) AS c FROM tasks GROUP BY status")
        }
        pipeline_counts = {
            f"{r['pipeline']}@{r['status']}": r["c"]
            for r in db.query("SELECT pipeline, status, COUNT(*) AS c FROM tasks GROUP BY pipeline,status")
        }
        store_counts = {}
        for table, key in (
            ("memory_episodes", "episodes"),
            ("memory_entries", "entries"),
            ("entities", "entities"),
            ("association_edges", "edges"),
            ("pipeline_review_queue", "review_pending"),
        ):
            try:
                store_counts[key] = db.query(f"SELECT COUNT(*) AS c FROM {table}")[0]["c"]
            except Exception:  # 表缺失（旧库）显式标 0，不静默
                store_counts[key] = 0
        snapshot = composition["console_metrics"].snapshot()
        return _json(
            {
                "cell": composition["config"].get("cell", {}),
                "tasks_by_status": counts,
                "tasks_by_pipeline": pipeline_counts,
                "store": store_counts,
                "process_metrics": snapshot,
            }
        )

    @app.get("/v1/ops/queues")
    def ops_queues(request: Request):
        """队列面：真实任务深度（按状态/优先级）+ 复核队列 + worker 心跳 + 调度断点。"""
        _require_operator(request)
        db = composition["db"]
        by_priority = [
            {"priority": r["priority"], "status": r["status"], "count": r["c"]}
            for r in db.query(
                "SELECT priority, status, COUNT(*) AS c FROM tasks "
                "WHERE status IN ('pending','running','waiting') GROUP BY priority,status"
            )
        ]
        review = [
            {k: row.get(k) for k in ("tenant_id", "task_id", "node_id", "reason_code", "retry_state", "created_at")}
            for row in (
                dict(r)
                for r in db.query(
                    "SELECT tenant_id,task_id,node_id,reason_code,retry_state,created_at FROM "
                    "pipeline_review_queue WHERE retry_state='pending' ORDER BY id DESC LIMIT 100"
                )
            )
        ]
        heartbeats = {
            r["name"]: r["v"]
            for r in db.query(
                "SELECT name, MAX(value) AS v FROM kv_counters WHERE name LIKE 'worker.heartbeat.%' "
                "OR name LIKE 'schedule.%' GROUP BY name"
            )
        }
        dead = db.query("SELECT COUNT(*) AS c FROM task_steps WHERE status='failed'")[0]["c"]
        return _json(
            {
                "by_priority": by_priority,
                "review_queue": review,
                "dead_letter_steps": dead,
                "heartbeats": heartbeats,
                "now": time.time(),
            }
        )

    @app.get("/v1/ops/cells")
    def ops_cells(request: Request):
        """Cell 网格：各 cell 最新状态快照（cell_status）+ 最近指标。"""
        _require_operator(request)
        rows = composition["db"].query("SELECT * FROM cell_status ORDER BY cell_id,role")
        cells = []
        for raw in rows:
            row = dict(raw)
            item = {k: row.get(k) for k in ("cell_id", "role", "reported_at", "tenants", "episodes",
                                            "entries", "storage_bytes", "workers_alive")}
            try:
                item["detail"] = json.loads(row.get("detail") or "{}")
            except (TypeError, ValueError):
                item["detail"] = {}
            cells.append(item)
        return _json({"cells": cells})

    @app.get("/v1/ops/metering")
    def ops_metering(request: Request, limit: int = 20):
        """计量面：全网维度汇总 + 头部租户（按 llm.tokens）。"""
        _require_operator(request)
        db = composition["db"]
        by_dimension = {
            f"{r['dimension']}": {"total": r["q"], "events": r["c"]}
            for r in db.query(
                "SELECT dimension, SUM(quantity) AS q, COUNT(*) AS c FROM metering_events "
                "GROUP BY dimension"
            )
        }
        top = [
            {"tenant_id": r["tenant_id"], "dimension": r["dimension"], "quantity": r["q"]}
            for r in db.query(
                "SELECT tenant_id, dimension, SUM(quantity) AS q FROM metering_events "
                "WHERE dimension='llm.tokens' GROUP BY tenant_id, dimension ORDER BY q DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            )
        ]
        return _json({"by_dimension": by_dimension, "top_llm_tenants": top})

    @app.get("/v1/ops/audit")
    def ops_audit(request: Request):
        """审计面：链头 + 最近记录哈希（链体验证走既有 /v1/audit/verify）。"""
        _require_operator(request)
        db = composition["db"]
        head = db.query("SELECT logged_at, record_hash FROM audit_log ORDER BY id DESC LIMIT 1")
        total = db.query("SELECT COUNT(*) AS c FROM audit_log")[0]["c"]
        return _json(
            {
                "chain_head": {k: head[0][k] for k in ("logged_at", "record_hash")} if head else None,
                "records": total,
            }
        )

    # ---- OAuth2 + PKCE（Agent 授权流，RFC 7636 子集）----

    from .oauth import OAuthError, exchange_token, issue_authorization_code

    @app.get("/v1/oauth/authorize")
    def oauth_authorize(
        request: Request,
        response_type: str = "",
        client_id: str = "",
        code_challenge: str = "",
        code_challenge_method: str = "S256",
        redirect_uri: str = "",
    ):
        identity = _identity(composition, _headers(request))
        if not _is_admin(composition, _headers(request)):  # 资源所有者同意 = 管理员
            raise HTTPException(status_code=403, detail="AUTH-4030: 仅管理员可同意授权")
        if response_type != "code":
            raise HTTPException(status_code=400, detail="UNSUPPORTED_RESPONSE_TYPE")
        try:
            out = issue_authorization_code(
                composition,
                client_id,
                code_challenge,
                redirect_uri,
                identity,
                code_challenge_method,
            )
        except OAuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        composition.get("audit") and composition["audit"].append(
            identity["actor"],
            "oauth.authorize",
            client_id,
            tenant_id=identity["tenant_id"],
            detail={"scope": "agent"},
        )
        return _json(out)

    @app.post("/v1/oauth/token")
    async def oauth_token(request: Request):
        raw = await request.body()
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="INVALID_JSON") from None
        try:
            out = exchange_token(
                composition,
                body.get("grant_type", ""),
                body.get("code", ""),
                body.get("code_verifier", ""),
                body.get("client_id", ""),
                body.get("redirect_uri", ""),
            )
        except OAuthError as exc:
            raise HTTPException(status_code=400, detail={"error": "INVALID_GRANT", "reason": str(exc)}) from exc
        return _json(out)

    # ---- key 管理（admin；key 即查询者的发行面）----

    @app.get("/v1/keys")
    def list_keys(request: Request):
        identity = _identity(composition, _headers(request))
        if not _is_admin(composition, _headers(request)):
            raise _Forbidden("仅管理员可管理凭证")
        return {
            "keys": composition["keys"].list_keys(identity["tenant_id"], identity["domain_id"], identity["owner_actor"])
        }

    @app.delete("/v1/keys/{key_id}")
    def revoke_key(key_id: str, request: Request):
        identity = _identity(composition, _headers(request))
        if not _is_admin(composition, _headers(request)):
            raise _Forbidden("仅管理员可撤销凭证")
        if identity.get("credential_kind") == "browser":
            eligible = composition["keys"].list_keys(
                identity["tenant_id"], identity["domain_id"], identity["owner_actor"]
            )
            if not any(k["key_id"] == key_id and k["role"] == "agent" for k in eligible):
                raise HTTPException(status_code=404, detail="NOT_FOUND")
        removed = composition["keys"].revoke(
            key_id, identity["tenant_id"], identity["domain_id"], identity["owner_actor"]
        )
        if not removed:
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        composition["audit"].append(
            identity["actor"],
            "key.revoked",
            key_id,
            tenant_id=identity["tenant_id"],
            domain_id=identity["domain_id"],
        )
        return {"revoked": True}

    @app.post("/v1/keys")
    def create_key(body: dict, request: Request):
        if not _is_admin(composition, _headers(request)):
            raise HTTPException(status_code=403, detail="AUTH-4030: 仅管理员可发行 key")
        identity = _identity(composition, _headers(request))
        if identity.get("credential_kind") == "browser":
            import uuid

            if body.get("role", "agent") != "agent":
                raise _Forbidden("网页只能创建本人 Agent 凭证")
            body = {**body, "role": "agent", "actor": "agent_" + uuid.uuid4().hex}
        levels = ("L1", "L2", "L3", "L3D", "L4", "L5")
        requested = body.get("visibility_ceiling", "L2")
        if requested not in levels or levels.index(requested) > levels.index(identity["visibility_ceiling"]):
            raise _Forbidden("Cannot issue a credential above the current visibility ceiling")
        try:
            key = composition["keys"].create(
                identity["tenant_id"],
                identity["domain_id"],
                body.get("actor", "agent") if body.get("role", "agent") == "agent" else identity["owner_actor"],
                note=body.get("note", ""),
                role=body.get("role", "agent"),
                visibility_ceiling=body.get("visibility_ceiling", "L2"),
                owner_actor=identity["owner_actor"],
                principal_kind="agent" if body.get("role", "agent") == "agent" else "human",
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        return _json(
            {"key": key, "key_id": __import__("hashlib").sha256(key.encode()).hexdigest(), "note": "明文仅本次返回"}
        )

    # 官方 SDK 负责版本协商、初始化、通知、传输及取消，所有 HTTP 请求仍经共享认证中间件。
    from starlette.routing import Route

    app.router.routes.append(Route("/mcp", endpoint=mcp_endpoint, methods=["POST", "GET", "DELETE"]))

    return app


def task_record(composition: dict, headers: dict, task_id: str) -> dict:
    identity = _identity(composition, headers)
    record = composition["journal"].load_task(task_id)
    origin = record.get("params", {}).get("_identity", {}) if record else {}
    owner = identity.get("owner_actor")
    permitted = (
        record is not None
        and owner
        and record["tenant_id"] == identity["tenant_id"]
        and origin.get("domain_id") == identity["domain_id"]
        and origin.get("owner_actor", origin.get("actor") if origin.get("role") != "agent" else None) == owner
    )
    if identity["principal_kind"] == "agent":
        permitted = permitted and origin.get("credential_id") == identity["credential_id"]
    if not permitted:
        raise PermissionError("NOT_FOUND: task is outside this principal's scope")
    return {
        "task_id": task_id,
        "status": record["status"],
        "pipeline": record.get("pipeline", "")
        if isinstance(record.get("pipeline"), str)
        else record.get("pipeline", {}).get("name", ""),
        "steps": {
            k: {"status": v["status"], "error": "Task failed" if v.get("error") else None}
            for k, v in record.get("steps", {}).items()
        },
    }


def _guard(composition: dict, headers: dict) -> None:
    _tenant_from_headers(composition, headers)  # 认证失败抛 AuthError


def _arbiter_single(composition, entry, identity, ceiling="L5"):
    if not isinstance(identity, dict):
        return False
    from metamemory.memory.protocol.access import may_read

    tenant = make_tenant(identity["tenant_id"], identity["domain_id"], identity["actor"])
    context = build_context(composition, tenant)
    context.session.update(identity)
    return may_read(context, tenant, entry.entry_id, purpose="search")


def _status(reason_code: str) -> int:
    return {
        "QUOTA_EXCEEDED": 429,
        "VALID_FAILED": 400,
        "IDEM_CONFLICT": 409,
        "NOT_FOUND": 404,
        "TASK_NOT_FOUND": 404,
        "TASK_LEASED": 409,
        "PROVIDER_MISSING": 503,
        "AUTH-4030": 403,
    }.get(reason_code, 500)
