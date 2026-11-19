"""OTel OTLP/HTTP JSON 导出器（选型 §六 lite 档等价物）。

span 源 = unified_method AOP（进出入即 span，trace_id=tenant 上下文）；导出为
OTLP/HTTP JSON 编码（OTel 规范合法载荷），批量经 worker 周期 flush。
endpoint 未配置 = 导出关闭（显式配置选择，Metrics 门面照常工作——非降级）。
infra 技术动作（豁免五段签名）。
"""

from __future__ import annotations

import hashlib
import json
import threading
import urllib.error
import urllib.request
from collections import deque

SPAN_BUFFER: deque[dict] = deque(maxlen=2000)


def record_span(
    name: str, started_at: float, ended_at: float, ok: bool, trace_id: str = "", reason_code: str | None = None
) -> None:
    """AOP 钩子：进出入即记录（缓冲由 exporter flush 消费）。"""
    SPAN_BUFFER.append(
        {
            "name": name,
            "started_at": started_at,
            "ended_at": ended_at,
            "ok": ok,
            "trace_id": trace_id,
            "reason_code": reason_code,
        }
    )


class OtlpSpanExporter:
    """OTLP/HTTP JSON 批量导出（至少一次语义由缓冲+重试承载；失败保留下次重试）。"""

    def __init__(self, endpoint: str, service_name: str = "metamemory", timeout_seconds: int = 5) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.service_name = service_name
        self.timeout_seconds = timeout_seconds
        self.exported = 0
        self.last_error: str | None = None
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def flush(self, limit: int = 500) -> int:
        """把缓冲 span 组装为 OTLP JSON 并 POST /v1/traces；失败保留缓冲。"""
        if not self.endpoint or not SPAN_BUFFER:
            return 0
        batch = [SPAN_BUFFER.popleft() for _ in range(min(limit, len(SPAN_BUFFER)))]
        spans = [
            {
                "traceId": _pad_trace(span["trace_id"]),
                "spanId": _span_id(span),
                "parentSpanId": "",
                "name": span["name"],
                "kind": "SPAN_KIND_INTERNAL",
                "startTimeUnixNano": str(int(span["started_at"] * 1e9)),
                "endTimeUnixNano": str(int(span["ended_at"] * 1e9)),
                "attributes": [
                    {"key": "ok", "value": {"boolValue": span["ok"]}},
                    *(
                        [{"key": "reason_code", "value": {"stringValue": span["reason_code"]}}]
                        if span["reason_code"]
                        else []
                    ),
                ],
                "status": {"code": "STATUS_CODE_OK" if span["ok"] else "STATUS_CODE_ERROR"},
            }
            for span in batch
        ]
        payload = {
            "resourceSpans": [
                {
                    "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": self.service_name}}]},
                    "scopeSpans": [{"scope": {"name": "metamemory.framework"}, "spans": spans}],
                }
            ]
        }
        request = urllib.request.Request(
            f"{self.endpoint}/v1/traces",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=self.timeout_seconds) as resp:
                resp.read()
            self.exported += len(spans)
            return len(spans)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            for span in reversed(batch):  # 失败保留：下轮重试（至少一次）
                SPAN_BUFFER.appendleft(span)
            return 0


def _pad_trace(trace_id: str) -> str:
    """保留有效 trace ID；其他上下文 ID 通过确定性哈希映射为合法 ID。"""
    if len(trace_id) == 32 and all(ch in "0123456789abcdef" for ch in trace_id) and int(trace_id, 16):
        return trace_id
    return hashlib.sha256(trace_id.encode()).hexdigest()[:32]


def parse_traceparent(header: str) -> str | None:
    """W3C traceparent（00-{traceid32hex}-{spanid16hex}-{flags}）→ 32 位 trace id；非法返回 None。"""
    parts = (header or "").strip().split("-")
    if len(parts) != 4 or parts[0] != "00":
        return None
    trace_id = parts[1].lower()
    if len(trace_id) != 32 or not all(ch in "0123456789abcdef" for ch in trace_id) or int(trace_id, 16) == 0:
        return None
    return trace_id


def start_flusher(exporter: OtlpSpanExporter, interval_seconds: int = 5) -> threading.Thread:
    """API 进程的周期 flush 线程（chg-014：此前仅 worker 周期 flush，API span 静默丢弃）。

    与 worker 周期 flush 并发安全（缓冲 popleft 原子，至少一次语义不变）。
    """
    stop = threading.Event()

    def _loop():
        while not stop.wait(max(1, interval_seconds)):
            try:
                exporter.flush()
            except Exception as exc:  # 线程永生：导出失败仅记录，flush 自身已保缓冲
                exporter.last_error = f"flusher: {type(exc).__name__}: {exc}"

    thread = threading.Thread(target=_loop, name="otel-flusher", daemon=True)
    thread.start()
    thread.stop = stop  # type: ignore[attr-defined]  # 测试/关停钩子
    return thread


_SPAN_SEQ = 0
_SPAN_LOCK = threading.Lock()


def _span_id(span: dict) -> str:
    """8 字节 hex span id（由时间+序号派生，进程内唯一）。"""
    global _SPAN_SEQ
    with _SPAN_LOCK:
        _SPAN_SEQ += 1
        return f"{int(span['ended_at'] * 1e6):012x}{_SPAN_SEQ & 0xFFFF:04x}"[:16]
