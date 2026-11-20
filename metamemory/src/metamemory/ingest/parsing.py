"""文档解析适配器（chg-015 R2，ADR-004 纪律）：格式→结构化文本树。

先行：Markdown（#/##/### 标题树）/ HTML（h1-h6+去标签）/ 纯文本（单节）——离线可测。
部署适配器位：PDF/DOCX 解析库未接时显式 PARSER_UNAVAILABLE（不伪装成功）。
输出契约：{title, sections: [{path, title, text}]}——path 为标题层级路径（如 "1/2"）。
"""

from __future__ import annotations

import html as _html
import re

_MD_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_HTML_TITLE = re.compile(r"<title>(.*?)</title>", re.I | re.S)
_HTML_HEADING = re.compile(r"<h([1-4])[^>]*>(.*?)</h\1>", re.I | re.S)
_HTML_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.I | re.S)


def parse_markdown(text: str) -> dict:
    sections: list[dict] = []
    counters = [0, 0, 0, 0]
    current_path = "0"
    current_title = "序"
    buffer: list[str] = []
    title = ""

    def flush():
        body = "\n".join(buffer).strip()
        if body:
            sections.append({"path": current_path, "title": current_title, "text": body})

    for line in text.splitlines():
        match = _MD_HEADING.match(line)
        if match:
            flush()
            buffer.clear()
            level, heading = len(match.group(1)), match.group(2).strip()
            if level == 1 and not title:
                title = heading  # 文档主标题
                counters = [0, 0, 0, 0]
                current_path = "0"
                current_title = "序"
                continue
            counters[level - 1] += 1
            for deeper in range(level, 4):
                counters[deeper] = 0
            current_path = "/".join(str(c) for c in counters[:level])
            current_title = heading
        else:
            buffer.append(line)
    flush()
    if not sections:
        sections.append({"path": "0", "title": "全文", "text": text.strip()})
    return {"title": title or (sections[0]["title"] if sections else "未命名文档"), "sections": sections}


def parse_html(text: str) -> dict:
    title_match = _HTML_TITLE.search(text)
    cleaned = _SCRIPT.sub("", text)
    parts = _HTML_HEADING.split(cleaned)
    # split 产物：[前导, level, heading_text, body, level, heading_text, body, ...]
    sections: list[dict] = []
    if parts[0].strip():
        plain = _html.unescape(_HTML_TAG.sub("", parts[0])).strip()
        if plain:
            sections.append({"path": "0", "title": "序", "text": plain})
    counters = [0, 0, 0, 0]
    for i in range(1, len(parts) - 2, 3):
        level = int(parts[i])
        heading = _html.unescape(_HTML_TAG.sub("", parts[i + 1])).strip()
        body = _html.unescape(_HTML_TAG.sub("", parts[i + 2])).strip()
        counters[level - 1] += 1
        for deeper in range(level, 4):
            counters[deeper] = 0
        section_path = "/".join(str(c) for c in counters[:level])
        if body:
            sections.append({"path": section_path, "title": heading, "text": body})
    if not sections:
        plain = _html.unescape(_HTML_TAG.sub("", cleaned)).strip()
        sections.append({"path": "0", "title": "全文", "text": plain})
    title = _html.unescape(title_match.group(1)).strip() if title_match else (sections[0]["title"] if sections else "未命名文档")
    return {"title": title, "sections": sections}


def parse_text(text: str) -> dict:
    return {"title": "未命名文档", "sections": [{"path": "0", "title": "全文", "text": (text or "").strip()}]}


def parse(filename: str, text: str) -> dict:
    """按扩展名分发；未接适配器的格式显式失败（ADR-006：不静默降级为纯文本乱切）。"""
    name = (filename or "").lower()
    if name.endswith((".md", ".markdown")):
        return parse_markdown(text)
    if name.endswith((".html", ".htm")):
        return parse_html(text)
    if name.endswith((".txt", ".text")) or not name:
        return parse_text(text)
    if name.endswith((".pdf", ".docx", ".xlsx", ".pptx")):
        raise NotImplementedError("PARSER_UNAVAILABLE: 该格式解析适配器待部署接入（ADR-004 槽位纪律）")
    return parse_text(text)
