"""近重复检测（chg-012 R2，ADR-013 去重面）：SimHash 64 位 + 4×16band LSH，纯算法零模型。

原文层 append-only 纪律不变：近重复仍落袋（证据层全量保底），只在理解管道做折叠
（duplicate 路由=留原文不提取），并由去重面计量。租户内去重（跨租户泄露存在性，禁止）。
"""

from __future__ import annotations

import hashlib
import re

_TOKEN = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fa5]")
_BANDS = 4
_BAND_BITS = 16
_HAMMING_MAX = 6  # 经验阈：64 位 SimHash 距离 ≤6 视为近重复（改写/转述级）


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower())


def _features(text: str) -> list[bytes]:
    """字符二元组特征（CJK 友好；词级 token 对无分词文本欠采样）。"""
    tokens = "".join(_tokens(text))
    if len(tokens) < 2:
        return [tokens.encode()] if tokens else []
    return [tokens[i : i + 2].encode("utf-8") for i in range(len(tokens) - 1)]


def simhash(text: str) -> int:
    """Charikar SimHash：特征哈希加权累加 → 64 位指纹。"""
    bits = [0] * 64
    for feature in _features(text):
        digest = int.from_bytes(hashlib.md5(feature).digest()[:8], "big", signed=False)
        for i in range(64):
            bits[i] += 1 if (digest >> i) & 1 else -1
    value = 0
    for i, bit in enumerate(bits):
        if bit > 0:
            value |= 1 << i
    return value


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def band_values(value: int, count: int = _BANDS, bits: int = _BAND_BITS) -> list[int]:
    mask = (1 << bits) - 1
    return [(value >> (i * bits)) & mask for i in range(count)]


def register(db, tenant_id: str, episode_id: str, text: str) -> int:
    """登记指纹与 band（受理事务内调用；幂等 ON CONFLICT）。"""
    value = simhash(text)
    for index, band in enumerate(band_values(value)):
        db.execute(
            "INSERT INTO episode_lsh(episode_id,tenant_id,band_index,band_value,simhash) "
            "VALUES(?,?,?,?,?) ON CONFLICT(episode_id,band_index) DO UPDATE SET "
            "band_value=excluded.band_value, simhash=excluded.simhash",
            (episode_id, tenant_id, index, band, str(value)),
        )
    return value


def doc_chain_root(db, episode_id: str) -> str | None:
    """episode 所属文档的版本链根（无文档归属 → None）。"""
    rows = db.query(
        "SELECT d.version_of, d.doc_id FROM document_sections ds "
        "JOIN documents d ON d.doc_id=ds.doc_id WHERE ds.episode_id=?",
        (episode_id,),
    )
    if not rows:
        return None
    origin: str | None = rows[0]["version_of"] or rows[0]["doc_id"]
    return origin


def near_duplicate_of(db, tenant_id: str, episode_id: str, text: str, fetch_content=None,
                      exempt_doc_chain: str | None = None) -> str | None:
    """同租户近重复探测：band 命中候选 → 海明快筛 →（可取原文时）difflib 比率确认。

    短文本的 SimHash 距离噪声大（单字改动可致 9-13），纯指纹阈值不可靠——
    候选稀有（band 命中），比率确认用原文（SequenceMatcher ≥0.85）做权威判定。
    """
    from difflib import SequenceMatcher

    value = simhash(text)
    seen: set[str] = set()
    for index, band in enumerate(band_values(value)):
        rows = db.query(
            "SELECT episode_id, simhash FROM episode_lsh WHERE tenant_id=? AND band_index=? AND band_value=? "
            "AND episode_id!=?",
            (tenant_id, index, band, episode_id),
        )
        for row in rows:
            if row["episode_id"] in seen:
                continue
            if exempt_doc_chain:
                # chg-015 R1 版本链豁免：同文档链的近重复是版本修订（语义），不是重复——
                # 走文档级 supersede（document.ingest），绝不折叠
                candidate_root = doc_chain_root(db, row["episode_id"])
                if candidate_root is not None and candidate_root == exempt_doc_chain:
                    continue
            seen.add(row["episode_id"])
            try:
                prior = int(row["simhash"])
            except (TypeError, ValueError):
                continue
            if hamming(value, prior) <= _HAMMING_MAX:
                matched: str | None = row["episode_id"]
                return matched
            if fetch_content is not None:
                try:
                    prior_text = fetch_content(row["episode_id"])
                except Exception:
                    continue
                if prior_text and SequenceMatcher(None, text, prior_text).ratio() >= 0.85:
                    matched_similar: str | None = row["episode_id"]
                    return matched_similar
    return None
