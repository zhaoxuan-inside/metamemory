"""分片对象存储（ADR-013）：两级 hash 前缀布局，防单目录文件爆炸（十亿级文件数）。

键 = 内容寻址（sha256），布局 `{hash[:2]}/{hash[2:4]}/{hash}`；容器路径守卫继承 FsObjectStore。
S3/MinIO 兼容适配器=同一接口的部署位（ADR-004 允许缺失降级；本类即 lite/单机真源）。
"""

from __future__ import annotations

from pathlib import Path

from .sqlite_impl import FsObjectStore


class ShardedFsObjectStore(FsObjectStore):
    """内容寻址分片 FS 对象槽。put 幂等（同 hash 覆写无害）；get 缺块显式报错（不静默降级）。"""

    def __init__(self, root: Path | str, chunk_size: int = 262_144) -> None:
        super().__init__(root)
        self.chunk_size = chunk_size  # ADR-013：自适应分块为后续优化，当前定长

    def put(self, bucket: str, key: str, data: bytes) -> None:
        super().put(bucket, self._shard(key), data)

    def get(self, bucket: str, key: str) -> bytes:
        return super().get(bucket, self._shard(key))

    @staticmethod
    def _shard(key: str) -> str:
        key = key.replace("\\", "/")
        if "/" in key:  # 已带租户段（episodes/{tenant}/{hash}）→ 只分片尾段
            head, _, leaf = key.rpartition("/")
            return f"{head}/{leaf[:2]}/{leaf[2:4]}/{leaf}" if leaf else key
        return f"{key[:2]}/{key[2:4]}/{key}"

    def split(self, blob: bytes) -> list[tuple[str, bytes]]:
        """密文分块并返回 [(chunk_hash, chunk)]；hash=sha256(chunk) 内容寻址。"""
        import hashlib

        chunks = [blob[i : i + self.chunk_size] for i in range(0, len(blob), self.chunk_size)]
        return [(hashlib.sha256(c).hexdigest(), c) for c in chunks]
