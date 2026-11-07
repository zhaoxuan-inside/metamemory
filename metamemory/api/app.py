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
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

try:
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import PlainTextResponse, Response, StreamingResponse
except ImportError:  # pragma: no cover - 骨架环境允许无 fastapi
    FastAPI = None
    HTTPException = None

from metamemory_framework.container.types import Context, Evolution  # noqa: E402
from metamemory_framework.observe.metrics import MetricsImpl  # noqa: E402
from metamemory_framework.security.context import make_tenant, set_tenant  # noqa: E402

# AUTH-4030 语义：key scope 不足以覆盖目标动作/档位（agent 不能治理，reader 不能写）
_ROLE_DENIED = {"agent": ("manage_correct", "manage_visibility", "manage_authz", "manage_forget"),
                "reader": ("add", "manage_correct", "manage_visibility", "manage_authz",
                           "manage_forget", "intent_declare", "intent_confirm")}


class RateLimiter:
    """速率闸（RATE-4291）：按 key 的滑动窗口计数（lite 进程内；full 档 APISIX 插件承载）。"""

    def __init__(self, max_requests: int = 600, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = {}
        import threading

        self._lock = threading.Lock()

    def allow(self, identity: str) -> tuple[bool, int]:
        import time

        now = time.time()
        with self._lock:
            window = [t for t in self._hits.get(identity, []) if now - t < self.window_seconds]
            if len(window) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - window[0])))
                self._hits[identity] = window
                return False, retry_after
            window.append(now)
            self._hits[identity] = window
            return True, 0


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def build_context(composition: dict, tenant) -> Context:
    return Context(
        deps={"store": composition["store"], "authz": composition["authz"],
              "engine": composition["engine"], "inference": composition["inference"],
              "call_cache": composition["call_cache"], "flows": composition["flows"],
              "audit": composition.get("audit"), "metering": composition.get("metering"),
              "confirm_signer": composition.get("confirm_signer"),
              "fts": composition.get("fts"), "vector_store": composition.get("vector_store"),
              "graph_store": composition.get("graph_store")},
        config=composition.get("config", {}))


def call_protocol(composition: dict, verb: str, payload: dict, headers: dict) -> tuple[dict, dict]:
    """协议分派（REST 与 MCP 共用）：key 即查询者 → 六段实参组装 → 同步执行。"""
    import importlib

    tenant_ids = _tenant_from_headers(composition, headers)
    tenant = make_tenant(*tenant_ids)
    set_tenant(tenant)
    context = build_context(composition, tenant)
    metrics, evolution, output = MetricsImpl(), Evolution(), {}
    if verb in ("add", "search"):
        method = composition["protocol"][verb]
    else:
        module_name = "governance" if verb.startswith("manage_") else "intents"
        module = importlib.import_module(f"metamemory.protocol.{module_name}")
        method = getattr(module, verb)
    ok = method(payload, output, context, tenant, metrics, evolution)
    meta = {"ok": ok, "reason_code": evolution.reason_code,
            "reason": evolution.reason, "retryable": evolution.retryable}
    if not ok:
        output = {"error": evolution.reason_code, "reason": evolution.reason,
                  "cause": evolution.cause}
    return output, meta


def _tenant_from_headers(composition: dict, headers: dict) -> tuple[str, str, str]:
    identity = _identity(composition, headers)
    return identity["tenant_id"], identity["domain_id"], identity["actor"]


def _identity(composition: dict, headers: dict) -> dict:
    key = headers.get("authorization", "").removeprefix("Bearer ").strip() \
        or headers.get("x-api-key", "").strip()
    try:
        return composition["keys"].require_identity(key or None)
    except PermissionError as exc:
        raise AuthError(str(exc)) from exc


def _is_admin(composition: dict, headers: dict) -> bool:
    return _identity(composition, headers)["role"] == "admin"


def _require_role(verb: str, composition: dict, headers: dict) -> None:
    identity = _identity(composition, headers)
    if verb in _ROLE_DENIED.get(identity["role"], ()):  # AUTH-4030：scope 不足以覆盖该动作
        raise _Forbidden(f"AUTH-4030: key 角色 {identity['role']} 无权执行 {verb}（申请授权，不可绕行）")


class _Forbidden(Exception):
    """AUTH-4030。"""


class AuthError(Exception):
    """认证失败（AUTH-4010）。"""


def _validate_event(body: dict) -> None:
    """API-001/002 请求校验（合同「校验规则」列）：必填字段 + content 非空 → VALID-4001。"""
    missing = [f for f in ("source_uri", "content", "actor", "occurred_at") if not body.get(f)]
    if missing:
        raise HTTPException(status_code=400, detail={"error": "VALID-4001",
                                                     "reason": f"缺必填字段: {missing}"})
    if not str(body["content"]).strip():
        raise HTTPException(status_code=400, detail={"error": "VALID-4001", "reason": "content 为空"})


def create_app(composition: dict):
    """构建 FastAPI 应用；核心逻辑全部下沉为六段方法，handler 只做适配。"""
    if FastAPI is None:
        return None
    app = FastAPI(title="MetaMemory", version="0.1.0")

    @app.exception_handler(AuthError)
    async def _auth_error(request: Request, exc: AuthError):  # noqa: ANN202
        return _json({"error": "AUTH-4010", "reason": str(exc)}, status=401)

    @app.exception_handler(_Forbidden)
    async def _forbidden_error(request: Request, exc: _Forbidden):  # noqa: ANN202
        return _json({"error": "AUTH-4030", "reason": str(exc)}, status=403)

    limiter = RateLimiter()

    @app.middleware("http")
    async def _rate_limit(request: Request, call_next):  # noqa: ANN202
        client = request.client.host if request.client else "anonymous"
        key = (request.headers.get("authorization", "")
               or request.headers.get("x-api-key", "") or client)
        allowed, retry_after = limiter.allow(key[:64])
        if not allowed:  # RATE-4291：速率超限，按 Retry-After 退避
            response = _json({"error": "RATE-4291", "reason": "速率超限"}, status=429)
            response.headers["Retry-After"] = str(retry_after)
            return response
        return await call_next(request)

    def _headers(request: Request) -> dict:
        return {"authorization": request.headers.get("authorization", ""),
                "x-api-key": request.headers.get("x-api-key", "")}

    def _json(data, status: int = 200) -> Response:
        from fastapi.responses import JSONResponse

        return JSONResponse(content=data, status_code=status)

    def _run(verb: str, payload: dict, request: Request, ok_status: int = 200):
        out, meta = call_protocol(composition, verb, payload, _headers(request))
        if not meta["ok"]:
            raise HTTPException(status_code=_status(meta["reason_code"]), detail=meta)
        return _json(out, status=ok_status)

    # ---- API-001 add（任务式受理：202 + task_id + SSE；worker 异步执行）----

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
                    accepted.append({"index": index, "task_id": out.get("task_id"),
                                     "replayed": out.get("idempotency", {}).get("replayed")})
                else:
                    errors.append({"index": index, "error": meta["reason_code"],
                                   "reason": meta["reason"]})
            except AuthError as exc:
                raise HTTPException(status_code=401, detail=str(exc))
            except HTTPException as exc:  # 校验失败：逐条报错（VALID-4001），不炸整批
                detail = exc.detail if isinstance(exc.detail, dict) else {"reason": exc.detail}
                errors.append({"index": index, "error": detail.get("error", "VALID-4001"),
                               "reason": detail.get("reason", "")})
        return _json({"accepted": accepted, "errors": errors,
                      "total": len(events), "accepted_count": len(accepted)})

    # ---- API-003 search（fused / grep NDJSON；verify 精确验证）----

    @app.post("/v1/search")
    def search(body: dict, request: Request):
        out, meta = call_protocol(composition, "search", body, _headers(request))
        if not meta["ok"]:
            raise HTTPException(status_code=_status(meta["reason_code"]), detail=meta)
        if body.get("mode") == "grep":  # 原文捞回通道（NDJSON，行结构=稳定契约）
            lines = [json.dumps({k: item.get(k) for k in
                                 ("episode_id", "segment_id", "span", "text", "score",
                                  "source_uri")}, ensure_ascii=False)
                     for item in out.get("items", [])]
            return Response("\n".join(lines) + ("\n" if lines else ""),
                            media_type="application/x-ndjson")
        return _json(out)

    # ---- API-005 context（可选动词）----

    @app.post("/v1/context")
    def context_verb(body: dict, request: Request):
        out, meta = call_protocol(composition, "search",
                                  {"query": body.get("query", ""),
                                   "token_budget": int(body.get("token_budget", 2048)),
                                   "top_k": body.get("top_k", 10)},
                                  _headers(request))
        if not meta["ok"]:
            raise HTTPException(status_code=_status(meta["reason_code"]), detail=meta)
        # API-005 合同：组装后的上下文文本 + 取舍标记 + 预算消耗（附加溯源引用）
        lines = [f"- {item.get('content', '')}（{item.get('confidence_label')}，"
                 f"溯源 {item.get('episode_ref')}#{item.get('span', {}).get('start')}-"
                 f"{item.get('span', {}).get('end')}）" for item in out.get("items", [])]
        context_text = "\n".join(lines) if lines else "（无命中：不知道就说不知道）"
        for item in out.get("items", []):
            item["packed"] = True  # 组装取舍标记
        return _json({"context": context_text, "items": out.get("items", []),
                      "budget_used": sum(item.get("tokens", 0) for item in out.get("items", []))})

    # ---- API-006/007 单条读取与双时态历史 ----

    @app.get("/v1/memories/{memory_id}")
    def get_memory(memory_id: str, request: Request):
        tenant_ids = _tenant_from_headers(composition, _headers(request))
        entry = composition["store"].entries.get(memory_id)
        if entry is None or not _arbiter_single(composition, entry, tenant_ids):
            # 不存在或裁决拒绝统一 404（不泄露存在性）；拒绝详情在审计链
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        return _json({"memory_id": entry.entry_id, "content": entry.object_value,
                      "subject": entry.subject, "predicate": entry.predicate,
                      "confidence": entry.confidence, "source_level": entry.source_level,
                      "visibility": entry.visibility, "strength": entry.strength,
                      "gray_forgotten": entry.gray_forgotten,
                      "anchor": {"episode": entry.anchor_episode, "span": list(entry.anchor_span)},
                      "valid": {"from": entry.valid_from, "to": entry.valid_to},
                      "learned_at": entry.learned_at})

    @app.get("/v1/memories/{memory_id}/history")
    def memory_history(memory_id: str, request: Request):
        tenant_ids = _tenant_from_headers(composition, _headers(request))
        store = composition["store"]
        entry = store.entries.get(memory_id)
        if entry is None or entry.tenant_id != tenant_ids[0] \
                or not _arbiter_single(composition, entry, tenant_ids):
            raise HTTPException(status_code=404, detail="NOT_FOUND")
        # supersedes 指针指向更旧：先向前找最新版本，再沿链回放（最新在前）
        newest = memory_id
        guard = 0
        while guard < 1000:
            newer = next((e.entry_id for e in store.entries.values()
                          if e.supersedes == newest), None)
            if newer is None:
                break
            newest = newer
            guard += 1
        chain, current = [], newest
        while current:
            entry = store.entries.get(current)
            if entry is None:
                break
            chain.append({"memory_id": entry.entry_id, "content": entry.object_value,
                          "valid_from": entry.valid_from, "valid_to": entry.valid_to,
                          "learned_at": entry.learned_at, "source_level": entry.source_level})
            current = entry.supersedes
        return _json({"memory_id": memory_id, "chain": chain})  # supersedes 链（双时态历史）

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
        return _json({"intent_id": intent_id, "state": intent.state,
                      "content": entry.object_value if entry else "",
                      "visibility": intent.visibility, "ttl_expires_at": intent.ttl_expires_at,
                      "origin": intent.origin,
                      "expected_response": intent.expected_response})

    @app.post("/v1/intents/{intent_id}/confirm")
    def confirm_intent(intent_id: str, body: dict, request: Request):
        _require_role("intent_confirm", composition, _headers(request))
        return _run("intent_confirm", {"intent_id": intent_id,
                                       "decision": body.get("decision", "confirm")}, request)

    # ---- API-012 SSE 进度订阅 ----

    @app.get("/v1/tasks/{task_id}/events")
    def task_events(task_id: str, request: Request):
        import threading as _threading

        bus = composition["notify"]["bus"]

        def stream():
            seen = set()
            for event in reversed(bus.recent(task_id=task_id)):  # 最近窗口补发
                seen.add((event.get("node_id"), event.get("status"), event.get("at")))
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            queue: list[dict] = []
            done = _threading.Event()

            def callback(event: dict):
                if event.get("task_id") == task_id:
                    queue.append(event)
                    if event.get("status") in ("succeeded", "failed", "partial"):
                        done.set()

            bus.subscribe(callback)
            import time as _time

            deadline = _time.time() + 300  # SSE 单连接上限 5min（重连续订）
            while not done.is_set() and _time.time() < deadline:
                if queue:
                    event = queue.pop(0)
                    key = (event.get("node_id"), event.get("status"), event.get("at"))
                    if key in seen:
                        continue
                    seen.add(key)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                else:
                    _time.sleep(0.1)
            yield f"event: done\ndata: {json.dumps({'task_id': task_id})}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    # ---- 任务面：运行流程（consolidate/recompute 手动触发）与查询 ----

    @app.post("/v1/tasks")
    def run_pipeline(body: dict, request: Request):
        pipeline_name = body.get("pipeline", "")
        pipeline = composition["flows"].get(pipeline_name)
        if pipeline is None:
            raise HTTPException(status_code=404, detail="UNKNOWN_PIPELINE")
        engine = composition["engine"]
        tenant = make_tenant(*_tenant_from_headers(composition, _headers(request)))
        task_id = engine.submit(pipeline, params=body.get("params") or {},
                                tenant_id=tenant.tenant_id)
        result: dict = {}
        engine.run_flow({"task_id": task_id}, result, build_context(composition, tenant),
                        tenant, MetricsImpl(), Evolution())
        return _json({"task_id": task_id, "status": result.get("task_status"),
                      "outputs": result.get("outputs")})

    @app.get("/v1/tasks/{task_id}")
    def task_detail(task_id: str, request: Request):
        tenant_ids = _tenant_from_headers(composition, _headers(request))
        record = composition["journal"].load_task(task_id)
        if record is None or (record.get("tenant_id") != tenant_ids[0]
                              and not _is_admin(composition, _headers(request))):
            raise HTTPException(status_code=404, detail="NOT_FOUND")  # 租户隔离（不泄露存在性）
        return _json(record)

    # ---- 审计/计量/观测 ----

    @app.get("/v1/audit/verify")
    def audit_verify(request: Request):
        return _json(composition["audit"].verify())

    @app.get("/v1/audit")
    def audit_tail(request: Request, limit: int = 50, action: str | None = None):
        identity = _identity(composition, _headers(request))
        scope = None if identity["role"] == "admin" else identity["tenant_id"]
        return _json({"records": composition["audit"].tail(limit=limit, tenant_id=scope,
                                                           action_prefix=action)})

    @app.get("/v1/metering/summary")
    def metering_summary(request: Request, tenant: str | None = None):
        identity = _identity(composition, _headers(request))
        if identity["role"] != "admin":
            tenant = identity["tenant_id"]  # 非管理员只读本租户账
        return _json({"summary": composition["metering"].summary(tenant)})

    @app.get("/v1/metrics")
    def metrics_endpoint():
        composition.setdefault("console_metrics", MetricsImpl())
        return PlainTextResponse(composition["console_metrics"].prometheus(),
                                 media_type="text/plain; version=0.0.4")

    # ---- OAuth2 + PKCE（Agent 授权流，RFC 7636 子集）----

    from .oauth import OAuthError, exchange_token, issue_authorization_code

    @app.get("/v1/oauth/authorize")
    def oauth_authorize(request: Request, response_type: str = "", client_id: str = "",
                        code_challenge: str = "", code_challenge_method: str = "S256",
                        redirect_uri: str = ""):
        identity = _identity(composition, _headers(request))
        if identity["role"] != "admin":  # 资源所有者同意 = 管理员
            raise HTTPException(status_code=403, detail="AUTH-4030: 仅管理员可同意授权")
        if response_type != "code":
            raise HTTPException(status_code=400, detail="UNSUPPORTED_RESPONSE_TYPE")
        try:
            out = issue_authorization_code(composition, client_id, code_challenge,
                                           redirect_uri, identity, code_challenge_method)
        except OAuthError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        composition.get("audit") and composition["audit"].append(
            identity["actor"], "oauth.authorize", client_id,
            tenant_id=identity["tenant_id"], detail={"scope": "agent"})
        return _json(out)

    @app.post("/v1/oauth/token")
    async def oauth_token(request: Request):
        raw = await request.body()
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        try:
            out = exchange_token(composition, body.get("grant_type", ""),
                                 body.get("code", ""), body.get("code_verifier", ""),
                                 body.get("client_id", ""), body.get("redirect_uri", ""))
        except OAuthError as exc:
            raise HTTPException(status_code=400, detail={"error": "INVALID_GRANT",
                                                         "reason": str(exc)})
        return _json(out)

    # ---- key 管理（admin；key 即查询者的发行面）----

    @app.post("/v1/keys")
    def create_key(body: dict, request: Request):
        if not _is_admin(composition, _headers(request)):
            raise HTTPException(status_code=403, detail="AUTH-4030: 仅管理员可发行 key")
        key = composition["keys"].create(
            body.get("tenant_id", "t_default"), body.get("domain_id", "d_default"),
            body.get("actor", "agent"), note=body.get("note", ""),
            role=body.get("role", "agent"), visibility_ceiling=body.get("visibility_ceiling", "L2"))
        return _json({"key": key, "note": "明文仅本次返回"})

    # ---- MCP-001 工具面 ----

    from .mcp import handle_mcp

    @app.post("/mcp")
    async def mcp_endpoint(request: Request):
        raw = await request.body()
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="INVALID_JSON")
        return _json(handle_mcp(composition, body, _headers(request)))

    return app


def _guard(composition: dict, headers: dict) -> None:
    _tenant_from_headers(composition, headers)  # 认证失败抛 AuthError


def _arbiter_single(composition: dict, entry, tenant_ids: tuple) -> bool:
    """单条读取的唯一裁决通道（EARS：任何读取路径必经 VisionArbiter，无特殊通道）。"""
    from metamemory.protocol.arbiter import arbiter_decide

    tenant = make_tenant(*tenant_ids)
    set_tenant(tenant)
    context = build_context(composition, tenant)
    published_purposes: list[str] = []
    published = False
    for item in composition["store"].published.values():
        if item.entry_id == entry.entry_id and item.review_status == "published":
            published = True
            published_purposes.extend(item.allowed_purposes)
    candidate = {"memory_id": entry.entry_id, "tenant_id": entry.tenant_id,
                 "domain_id": entry.domain_id, "visibility": entry.visibility,
                 "injected_suspect": entry.injected_suspect,
                 "content": entry.object_value, "published": published,
                 "published_purposes": published_purposes}
    out: dict = {}
    arbiter_decide({"candidates": [candidate],
                    "querier": {"tenant_id": tenant.tenant_id, "domain_id": tenant.domain_id,
                                "actor": tenant.actor},
                    "authz": composition["authz"]},
                   out, context, tenant, MetricsImpl(), Evolution())
    return bool(out.get("allowed"))


def _status(reason_code: str) -> int:
    return {"QUOTA_EXCEEDED": 429, "VALID_FAILED": 400, "IDEM_CONFLICT": 409,
            "NOT_FOUND": 404, "TASK_NOT_FOUND": 404, "TASK_LEASED": 409,
            "PROVIDER_MISSING": 503}.get(reason_code, 500)
