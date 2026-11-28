"""通过官方 SDK 把 MCP 工具挂载到正式 HTTP 服务（工具规格由动作表面下发）。"""

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings

from metamemory.memory.protocol.actions import MCP_TOOLS
from metamemory_client.mcp_contract import build_server


def _dispatch(composition, name, args, headers):
    from .app import _identity, call_protocol, task_record

    if name == "memory.status":
        record = task_record(composition, headers, args["task_id"])
        return {
            "task_id": record["task_id"],
            "status": record["status"],
            "pipeline": record["pipeline"],
            "steps": {k: {"status": s["status"], "error": s["error"]} for k, s in record["steps"].items()},
        }
    if name == "memory.add":
        verb, payload = (
            "add",
            {
                "event": {
                    **args,
                    "actor": _identity(composition, headers)["owner_actor"] or _identity(composition, headers)["actor"],
                }
            },
        )
    elif name in ("memory.search", "memory.context"):
        verb, payload = "search", {**args, **({"purpose": "agent-context"} if name == "memory.context" else {})}
    elif name == "memory.manage":
        verb, payload = "manage_" + args["action"], args["payload"]
    elif name == "intent.declare":
        verb, payload = "intent_declare", {**args, "origin": "agent_candidate"}
    else:
        raise KeyError(name)
    out, meta = call_protocol(composition, verb, payload, headers)
    return out if meta["ok"] else {"error": meta}


class McpEndpoint:
    def __init__(self, composition):
        from .app import _identity

        self.server = build_server(
            lambda name, args, headers: _dispatch(composition, name, args, headers),
            lambda headers: _identity(composition, headers),
            specs=list(MCP_TOOLS),
        )
        cfg = composition["config"]["mcp"]
        self.manager = StreamableHTTPSessionManager(
            app=self.server,
            json_response=True,
            stateless=True,
            security_settings=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=cfg["allowed_hosts"],
                allowed_origins=cfg["allowed_origins"],
            ),
        )

    async def __call__(self, scope, receive, send):
        await self.manager.handle_request(scope, receive, send)
