"""AES-256-GCM 接口；使用 cryptography 的加密后端，保持 nonce/ciphertext/tag 格式。"""

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = ["AesGcm", "InvalidTag"]


class AesGcm:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("AES-256 需要 32 字节密钥")
        self._cipher = AESGCM(key)

    def encrypt(self, nonce: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
        if len(nonce) != 12:
            raise ValueError("GCM nonce 必须是 12 字节")
        return self._cipher.encrypt(nonce, plaintext, aad)

    def decrypt(self, nonce: bytes, data: bytes, aad: bytes = b"") -> bytes:
        if len(nonce) != 12 or len(data) < 16:
            raise InvalidTag("nonce 或密文长度非法")
        return self._cipher.decrypt(nonce, data, aad)
