"""chg-017 Redis 槽位适配器：真 Redis 服务（临时实例）上的 Cache/PubSub/Streams 验收。"""

import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import unittest


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class RedisEphemeral:
    """临时 redis-server（无持久化），teardown 关停。"""

    def __enter__(self):
        self.port = _free_port()
        self.proc = subprocess.Popen(
            ["redis-server", "--port", str(self.port), "--save", "", "--appendonly", "no"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        import redis as redis_lib

        deadline = time.monotonic() + 5
        client = redis_lib.Redis(host="127.0.0.1", port=self.port, decode_responses=True)
        while time.monotonic() < deadline:
            try:
                if client.ping():
                    break
            except redis_lib.RedisError:
                time.sleep(0.05)
        self.client = client
        return self

    def __exit__(self, *exc):
        self.proc.terminate()
        self.proc.wait(timeout=5)
        return False


class RedisSlotAdapters(unittest.TestCase):
    def setUp(self):
        self.redis = RedisEphemeral()
        self.redis.__enter__()
        self.addCleanup(lambda: self.redis.__exit__(None, None, None))
        self.url = f"redis://127.0.0.1:{self.redis.port}/0"

    def test_cache_set_get_ttl_delete(self):
        import time

        from metamemory_framework.stores.redis_impl import RedisCacheStore

        cache = RedisCacheStore(self.url)
        cache.set("k1", {"a": 1}, ttl_seconds=2)
        self.assertEqual(cache.get("k1"), {"a": 1})
        cache.delete("k1")
        self.assertIsNone(cache.get("k1"))
        cache.set("k2", "v", ttl_seconds=1)
        time.sleep(1.1)
        self.assertIsNone(cache.get("k2"), "TTL 过期应自动消失")

    def test_pubsub_broadcast(self):
        from metamemory_framework.stores.redis_impl import RedisPubSub

        bus = RedisPubSub(self.url)
        received = []
        bus.subscribe("task.progress", received.append)
        time.sleep(0.3)  # 订阅注册落 Redis
        bus.publish("task.progress", {"task_id": "tsk_x", "status": "running"})
        time.sleep(0.3)
        self.assertTrue(any(m.get("task_id") == "tsk_x" for m in received), f"未收到广播: {received}")

    def test_streams_ack_and_dead_letter(self):
        from metamemory_framework.stores.redis_impl import RedisStreamsQueue

        queue = RedisStreamsQueue(self.url, stream="mm:test-events", group="g1", consumer="c1")
        queue.publish({"event": 1})
        ok_count = queue.consume(callback=lambda payload: True)
        self.assertEqual(len(ok_count), 1)
        # 死信：回调恒 False，超限后转死信流（每次 consume 触发一次投递计数）
        queue.publish({"event": 2})
        for _ in range(RedisStreamsQueue.MAX_DELIVERIES + 1):
            queue.consume(callback=lambda payload: False)
        dead = self.redis.client.xrevrange("mm:test-events" + RedisStreamsQueue.DEAD_SUFFIX, count=5)
        self.assertTrue(dead, "超限事件应转死信流")



if __name__ == "__main__":
    unittest.main()
