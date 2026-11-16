"""正式 HTTP 传输：不跟随重定向转发凭证，保留服务端错误与异步状态。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from urllib.parse import quote


class ClientError(RuntimeError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(f"HTTP {status}: {message}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, _newurl):
        raise ClientError(code, "服务重定向被拒绝，未向其他地址转发凭证")


class MemoryClient:
    def __init__(self, config):
        self.config = config.validate()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, path, body=None):
        raw = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        req = urllib.request.Request(
            self.config.url.rstrip("/") + path,
            method=method,
            data=raw,
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.config.key()},
        )
        try:
            with self.opener.open(req, timeout=self.config.timeout_seconds) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise ClientError(exc.code, detail) from None

    def identity(self):
        return self.request("GET", "/v1/identity")

    def add(self, event):
        return self.request("POST", "/v1/memories", event)

    def status(self, task_id):
        return self.request("GET", "/v1/tasks/" + quote(task_id, safe=""))

    def wait(self, task_id, timeout=120):
        deadline = time.monotonic() + timeout
        while True:
            record = self.status(task_id)
            if record["status"] in ("succeeded", "failed", "partial", "canceled"):
                return record
            if time.monotonic() >= deadline:
                raise TimeoutError(f"任务仍在处理: {task_id}")
            time.sleep(0.2)

    def dispatch(self, name, args, headers=None):
        if name == "memory.add":
            return self.add({**args, "actor": args.get("actor") or self.identity()["actor"]})
        if name == "memory.search":
            return self.request("POST", "/v1/search", args)
        if name == "memory.context":
            return self.request("POST", "/v1/context", args)
        if name == "memory.status":
            record = self.status(args["task_id"])
            return {k: record[k] for k in ("task_id", "status", "pipeline", "steps")}
        if name == "memory.manage":
            return self.request("POST", "/v1/manage/" + args["action"], args["payload"])
        if name == "intent.declare":
            return self.request("POST", "/v1/intents", {**args, "origin": "agent_candidate"})
        raise ValueError("未知工具")
