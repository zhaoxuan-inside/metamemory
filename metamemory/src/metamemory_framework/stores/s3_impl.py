"""S3 兼容对象存储（chg-018，ADR-013）：MinIO/SeaweedFS/AWS S3 的 ObjectStore 适配器。

封装边界：minio-py 仅出现在本文件——业务代码经 ObjectStore 接口访问（ADR-004 防腐层）。
分片布局继承 ShardedFsObjectStore 的两级 hash 前缀；分块逻辑由调用方（persist.py）处理。
"""

from __future__ import annotations

from pathlib import Path

from .sharded_object import ShardedFsObjectStore


class S3ObjectStore(ShardedFsObjectStore):
    """S3 兼容 ObjectStore：put/get 经 MinIO/SeaweedFS S3 API；本地 FS 仅作缓存降级位。

    minio-py 只在本文件 import（防腐层纪律）。连接懒建立；服务不可达=put/get 抛出（fail-closed）。
    """

    def __init__(self, root: Path | str, endpoint: str, access_key: str, secret_key: str,
                 bucket: str = "metamemory", chunk_size: int = 262_144, secure: bool = False) -> None:
        super().__init__(root, chunk_size)
        self.endpoint = endpoint
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket = bucket
        self.secure = secure
        self._client = None

    def _get_client(self):
        if self._client is None:
            from minio import Minio

            self._client = Minio(self.endpoint, access_key=self.access_key,
                                 secret_key=self.secret_key, secure=self.secure)
            if not self._client.bucket_exists(self.bucket):
                self._client.make_bucket(self.bucket)
        return self._client

    def put(self, bucket: str, key: str, data: bytes) -> None:
        import io

        shard_key = self._shard(key)
        client = self._get_client()
        object_key = f"{bucket}/{shard_key}"
        client.put_object(self.bucket, object_key, io.BytesIO(data), len(data))

    def get(self, bucket: str, key: str) -> bytes:
        shard_key = self._shard(key)
        client = self._get_client()
        object_key = f"{bucket}/{shard_key}"
        try:
            response = client.get_object(self.bucket, object_key)
            try:
                payload: bytes = response.read()
                return payload
            finally:
                response.close()
                response.release_conn()
        except Exception as exc:
            if hasattr(exc, "code") and getattr(exc, "code", "") == "NoSuchKey":
                raise KeyError(f"S3 对象不存在: {object_key}") from None
            raise

    def exists(self, bucket: str, key: str) -> bool:
        shard_key = self._shard(key)
        try:
            self._get_client().stat_object(self.bucket, f"{bucket}/{shard_key}")
            return True
        except Exception:
            return False
