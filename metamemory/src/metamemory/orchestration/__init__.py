"""执行编排层（v1.1 §7，M1 骨架）：事件溯源 durable runtime。

正本 = HistoryEvent 追加流（P2）；状态 = 纯重放产物，崩溃恢复 = 换 engine
实例挂同一 journal 继续 tick。M1 提供进程内 journal（测试/骨架）；PG 实现随
M2 沿 stores 槽位机制落地。timer/signal/saga 事件语义先行，处置策略随 M3 扩展。
"""

from .engine import DurableEngine, WorkflowError
from .journal import InMemoryJournal, Journal
from .pg_journal import PgJournal
from .types import EventKind, HistoryEvent, StepSpec

__all__ = [
    "DurableEngine",
    "WorkflowError",
    "Journal",
    "InMemoryJournal",
    "PgJournal",
    "EventKind",
    "HistoryEvent",
    "StepSpec",
]
