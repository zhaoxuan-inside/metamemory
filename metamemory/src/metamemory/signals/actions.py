"""信号框架·动作链 pii 三模式（M1 骨架）：redact / hash / partial，全部 span 保位。

约束（v1.1 §4 差异③）：占位与原文等长——脱敏后所有下游字符偏移不变，
原文锚定 span 在脱敏面与保管库原文之间恒成立；原文仍在 episode 层加密保管，
授权读取走原始 episode（可读≠可出站语义不变）。
"""

from __future__ import annotations

import hashlib

from .types import BEARER_TOKEN, CREDENTIAL_ASSIGN, PII_EMAIL, PII_PHONE_CN

_PII_RES = (
    ("credential", CREDENTIAL_ASSIGN, 2),
    ("bearer", BEARER_TOKEN, 0),
    ("email", PII_EMAIL, 0),
    ("phone_cn", PII_PHONE_CN, 0),
)


def find_pii_spans(text: str) -> list[tuple[int, int, str]]:
    """按优先级扫描（凭证 > bearer > email > 手机号），先到先得保证区间不重叠。

    返回 (start, end, kind)；credential 组取赋值右侧 group(2)。
    """
    spans: list[tuple[int, int, str]] = []
    taken: list[tuple[int, int]] = []
    for kind, res, group in _PII_RES:
        for m in res.finditer(text):
            start, end = m.span(group)
            if any(start < t_end and t_start < end for t_start, t_end in taken):
                continue
            taken.append((start, end))
            spans.append((start, end, kind))
    spans.sort()
    return spans


def mask_spans(text: str, spans: list[tuple[int, int, str]], mode: str = "redact") -> str:
    """等长占位替换，返回与原文等长的脱敏文本（offset 恒成立）。

    redact：整段掩蔽；hash：kind+内容短哈希前缀（稳定可关联，伪匿名）；
    partial：保留首尾字符、中间掩蔽。未知 mode 显式拒绝。
    """
    if mode not in ("redact", "hash", "partial"):
        raise ValueError(f"unknown mask mode: {mode}")
    chars = list(text)
    for start, end, kind in spans:
        length = end - start
        if length <= 0:
            continue
        if mode == "redact":
            repl = "█" * length
        elif mode == "hash":
            digest = hashlib.sha256(f"{kind}:{text[start:end]}".encode()).hexdigest()
            token = f"{kind[0]}{digest[:6]}"
            repl = (token + "█" * length)[:length]
        else:
            body = text[start:end]
            if length <= 2:
                repl = "█" * length
            else:
                repl = body[0] + "█" * (length - 2) + body[-1]
        chars[start:end] = list(repl)
    return "".join(chars)
