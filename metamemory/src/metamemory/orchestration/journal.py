"""Journal 协议（槽位）：append-only 正本 + 重放读取。

M1 提供进程内实现（骨架/单测）；PG 实现随 M2 落地（接口不变，槽位替换）。
seq 由 journal 单调分配——事件全局有序，重放确定性依赖此序。
"""

from __future__ import annotations

import threading
from typing import Protocol

from .types import HistoryEvent


class Journal(Protocol):
    """正本存储槽位：追加 + 按 workflow 重放。"""

    def append(self, event: HistoryEvent) -> int: ...

    def events(self, workflow_id: str) -> list[HistoryEvent]: ...

    def workflow_ids(self) -> list[str]: ...


class InMemoryJournal:
    """进程内实现：线程安全、seq 单调、事件不可变拷贝。"""

    def __init__(self) -> None:
        self._events: list[HistoryEvent] = []
        self._seq = 0
        self._lock = threading.Lock()

    def append(self, event: HistoryEvent) -> int:
        with self._lock:
            self._seq += 1
            stored = HistoryEvent(
                self._seq,
                event.ts,
                event.workflow_id,
                event.kind,
                event.step_id,
                dict(event.payload),
            )
            self._events.append(stored)
            return self._seq

    def events(self, workflow_id: str) -> list[HistoryEvent]:
        return [e for e in self._events if e.workflow_id == workflow_id]

    def workflow_ids(self) -> list[str]:
        return sorted({e.workflow_id for e in self._events})
