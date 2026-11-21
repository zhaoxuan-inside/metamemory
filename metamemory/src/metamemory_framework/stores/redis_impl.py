"""Redis 槽位实现（chg-017，ADR-004 封装纪律）：Cache/PubSub/MQ 三槽位的真实后端。

封装边界：redis-py 只允许出现在本文件——业务代码经槽位接口（interfaces.py）访问，
外部服务协议不越过防腐层。连接为懒建立（构造不触网；配置缺失=槽位不装配，memory 兜底）。

- RedisCacheStore：CacheStore 槽位（TTL 缓存；身份/授权/短 TTL 结果缓存的承载面）；
- RedisPubSub：PubSubStore 槽位（ProgressBus 跨进程传输 + SSE 多进程扇出）；
- RedisStreamsQueue：MQ 槽位（Redis Streams 消费组：至少一次 + ACK + 死信上限）——
  事件总线出站面（outbox→stream relay）与外部消费者的对接点。
"""

from __future__ import annotations

import json

import redis as redis_lib

from .interfaces import CacheStore, PubSubStore, TaskQueue


class _Connection:
    """懒连接持有：首次使用才建连；进程内单例由调用方持有。"""

    def __init__(self, url: str, socket_timeout: float = 3.0) -> None:
        self.url = url
        self.socket_timeout = socket_timeout
        self._client: redis_lib.Redis | None = None

    def client(self) -> redis_lib.Redis:
        if self._client is None:
            self._client = redis_lib.Redis.from_url(
                self.url, decode_responses=True, socket_timeout=self.socket_timeout,
                socket_connect_timeout=self.socket_timeout,
            )
        return self._client

    def ping(self) -> bool:
        try:
            return bool(self.client().ping())
        except redis_lib.RedisError:
            return False


class RedisCacheStore(CacheStore):
    """CacheStore 槽位：set/get/delete + TTL（秒）；值必须可 JSON 序列化。"""

    def __init__(self, url: str, prefix: str = "mm:cache:") -> None:
        self._conn = _Connection(url)
        self._prefix = prefix

    def _key(self, key: str) -> str:
        return f"{self._prefix}{key}"

    def set(self, key: str, value, ttl_seconds: int | None = 300) -> None:
        self._conn.client().set(self._key(key), json.dumps(value, ensure_ascii=False), ex=max(1, ttl_seconds or 300))

    def get(self, key: str):
        raw = self._conn.client().get(self._key(key))
        return json.loads(raw) if raw is not None else None

    def delete(self, key: str) -> None:
        self._conn.client().delete(self._key(key))

    def ping(self) -> bool:
        return self._conn.ping()


class RedisPubSub(PubSubStore):
    """PubSubStore 槽位：频道广播（ProgressBus 跨进程传输；订阅回调进程内派发）。"""

    def __init__(self, url: str, prefix: str = "mm:bus:") -> None:
        self._conn = _Connection(url)
        self._prefix = prefix
        self._subscriptions: dict[str, list] = {}
        self._pubsub: redis_lib.client.PubSub | None = None

    def _channel(self, topic: str) -> str:
        return f"{self._prefix}{topic}"

    def publish(self, topic: str, payload: dict) -> None:
        self._conn.client().publish(self._channel(topic), json.dumps(payload, ensure_ascii=False))

    def subscribe(self, topic: str, callback) -> None:
        """登记回调并懒启动监听线程（redis-py PubSub 阻塞 listen）。"""
        import threading

        if self._pubsub is None:
            self._pubsub = self._conn.client().pubsub(ignore_subscribe_messages=True)
            self._pubsub.subscribe(self._channel(topic))
            thread = threading.Thread(target=self._listen, name="redis-pubsub", daemon=True)
            thread.start()
        else:
            self._pubsub.subscribe(self._channel(topic))
        self._subscriptions.setdefault(topic, []).append(callback)

    def _listen(self) -> None:
        assert self._pubsub is not None
        for message in self._pubsub.listen():
            if message.get("type") != "message":
                continue
            channel = (message.get("channel") or "").removeprefix(self._prefix)
            try:
                payload = json.loads(message.get("data") or "{}")
            except ValueError:
                continue
            for callback in self._subscriptions.get(channel, []):
                try:
                    callback(payload)
                except Exception:  # 回调异常不中断监听（观测面计数）
                    continue


class RedisStreamsQueue(TaskQueue):
    """MQ 槽位（Redis Streams）：消费组至少一次 + ACK + 超限转死信流。

    与 DB 任务日志的分工：tasks 表=事务内任务账本（本 cell 管道）；
    本槽位=事件总线出站面（outbox relay → stream）与外部消费者对接。
    """

    DEAD_SUFFIX = ":dead"
    MAX_DELIVERIES = 5

    def __init__(self, url: str, stream: str = "mm:events", group: str = "mm-workers",
                 consumer: str = "c1", block_ms: int = 2000) -> None:
        self._conn = _Connection(url)
        self._stream = stream
        self._group = group
        self._consumer = consumer
        self._block_ms = block_ms
        self._group_ready = False
        self._failures: dict[str, int] = {}  # 进程内毒消息计数（跨进程面用 XAUTOCLAIM 递增计数器）

    def _ensure_group(self) -> None:
        if self._group_ready:
            return
        try:
            self._conn.client().xgroup_create(self._stream, self._group, id="0", mkstream=True)
        except redis_lib.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        self._group_ready = True

    def publish(self, event: dict, event_id: str | None = None) -> str:
        """XADD：事件 JSON 单字段载荷（stream 载荷恒为信封，不携带未序列化对象）。"""
        mapping: dict[str, object] = {"payload": json.dumps(event, ensure_ascii=False)}
        entry_id = (
            self._conn.client().xadd(self._stream, mapping, id=event_id)  # type: ignore[arg-type]
            if event_id
            else self._conn.client().xadd(self._stream, mapping)  # type: ignore[arg-type]
        )
        return str(entry_id)

    def consume(self, count: int = 10, callback=None) -> list[dict]:
        """消费组读取→回调（True=ACK；False=毒消息计数，超限转死信流）。

        chg-018 R1：改用 XAUTOCLAIM（原子重取+递增 delivery 计数器）替代 "0" 读——
        "0" 读不递增 delivery count → 毒消息永远到不了死信阈值。
        流程：XAUTOCLAIM 取挂起（含其他消费者遗留）→ 读新事件 → 逐条回调 → ACK/计数。
        """
        self._ensure_group()
        client = self._conn.client()
        handled: list[dict] = []
        # XAUTOCLAIM：原子取回挂起条目（含他人遗留），delivery count 自动递增
        try:
            claimed = client.xautoclaim(
                self._stream, self._group, self._consumer, min_idle_time=0,
                start_id="0-0", count=count,
            )
        except redis_lib.ResponseError:
            claimed: tuple = (b"0-0", [], [])
        # claimed = (next_cursor, [(entry_id, fields)], [removed_ids])
        pending_entries = claimed[1] if isinstance(claimed, (tuple, list)) and len(claimed) >= 2 else []

        # 新事件
        new_results = client.xreadgroup(
            self._group, self._consumer, {self._stream: ">"}, count=count, block=self._block_ms
        ) or []
        new_entries: list = []
        for result_pair in new_results:
            if isinstance(result_pair, (tuple, list)) and len(result_pair) == 2:
                new_entries.extend(result_pair[1] if isinstance(result_pair[1], (list, tuple)) else [])

        all_entries = [(str(eid), f) for eid, f in pending_entries if isinstance(f, dict)]
        all_entries += [
            (str(eid), f) for eid, f in new_entries if isinstance(f, dict)
        ]

        for entry_id, fields in all_entries:
            try:
                payload = json.loads(str(fields.get("payload") or "{}"))
            except ValueError:
                payload = {}
            acked = False
            if callback is not None:
                try:
                    acked = bool(callback(payload))
                except Exception:
                    acked = False
            if callback is None or acked:
                client.xack(self._stream, self._group, entry_id)
                self._failures.pop(entry_id, None)
                handled.append(payload)
            else:
                failures = self._failures.get(entry_id, 0) + 1
                self._failures[entry_id] = failures
                if failures >= self.MAX_DELIVERIES:
                    client.xadd(
                        f"{self._stream}{self.DEAD_SUFFIX}",
                        {"payload": str(fields.get("payload", "{}"))},
                    )
                    client.xack(self._stream, self._group, entry_id)
                    self._failures.pop(entry_id, None)
        return handled

    def _pending_count(self, entry_id: str) -> int:
        pending = self._conn.client().xpending_range(self._stream, self._group, min=entry_id, max=entry_id, count=1)
        if not pending or not isinstance(pending[0], dict):
            return 0
        return int(pending[0].get("times_delivered") or 0)

    def ping(self) -> bool:
        return self._conn.ping()
