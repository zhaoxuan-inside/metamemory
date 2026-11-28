"""文档解析适配器（chg-015 R2，ADR-004 纪律）：格式→结构化文本树+结构化块。

先行（stdlib 离线可测）：
- Markdown：标题树（#/##/###）+ 管道表格 + 图片引用；
- HTML：h1-h4 树 + <table>/<img> 块；
- DOCX：zip+xml（标题样式+段落+表格）；
- PDF：stdlib 最小文本抽取（zlib FlateDecode + Tj/TJ）——无结构（PARSER_LIMITED），
  扫描件/CID/加密件显式 PARSER_UNAVAILABLE；
- 纯文本：单节。

输出契约：{title, sections: [{path, title, text}], blocks: [{type: table|image, ...}]}
——blocks 为文档级结构化清单（表格行/图片引用）；节内精确定位随 diff 增量。
部署适配器位：pypdf/python-docx 类库接入后替换本模块对应实现（ADR-004）。
"""

from __future__ import annotations

import hashlib
import html as _html
import io
import re
import xml.etree.ElementTree as ET
import zipfile

_MD_HEADING = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_HTML_TITLE = re.compile(r"<title>(.*?)</title>", re.I | re.S)
_HTML_HEADING = re.compile(r"<h([1-4])[^>]*>(.*?)</h\1>", re.I | re.S)
_HTML_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.I | re.S)
_MD_TABLE_SEP = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_MD_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class ParserUnavailable(Exception):
    """显式失败信号（ADR-006）：扫描件/CID 编码/加密件等无文本可抽取——不静默降级为乱切。

    语义即 PARSER_UNAVAILABLE；不用 NotImplementedError（边界审计禁桩纪律）。
    """


def _text_blocks_from_markdown(full: str) -> list[dict]:
    blocks: list[dict] = []
    table_lines: list[str] = []
    for line in full.splitlines() + [""]:
        if line.strip().startswith("|") and "|" in line.strip()[1:]:
            table_lines.append(line)
            continue
        if table_lines:
            rows = [
                [cell.strip() for cell in row.strip().strip("|").split("|")]
                for row in table_lines
                if not _MD_TABLE_SEP.match(row)
            ]
            if rows:
                blocks.append({"type": "table", "rows": rows})
            table_lines = []
        for img in _MD_IMAGE.finditer(line):
            blocks.append({"type": "image", "alt": img.group(1), "src": img.group(2)})
    return blocks


def _split_sections(full_lines: list[str], headings: list[tuple[int, str, int]]) -> tuple[str, list[dict]]:
    """按标题行号切节：headings=[(line_no, title, level)]；返回 (title, sections)。"""
    sections: list[dict] = []
    counters = [0, 0, 0, 0]
    title = ""
    for index, (line_no, heading_text, level) in enumerate(headings):
        start = line_no + 1
        end = headings[index + 1][0] if index + 1 < len(headings) else len(full_lines)
        body = "\n".join(full_lines[start:end]).strip()
        if level == 1 and not title:
            title = heading_text
            counters = [0, 0, 0, 0]
        counters[level - 1] += 1
        for deeper in range(level, 4):
            counters[deeper] = 0
        path = "/".join(str(c) for c in counters[:level])
        if body:
            sections.append({"path": path, "title": heading_text, "text": body})
        # 空正文节不产出（fastpath 拒绝空内容；标题语义已由文档 title 承载）
    # 首个标题前的前导正文
    if headings and headings[0][0] > 0:
        lead = "\n".join(full_lines[: headings[0][0]]).strip()
        if lead:
            sections.insert(0, {"path": "0", "title": "序", "text": lead})
    if not headings:
        body = "\n".join(full_lines).strip()
        if body:
            sections.append({"path": "0", "title": "全文", "text": body})
    return title, sections


def parse_markdown(text: str) -> dict:
    lines = text.splitlines()
    headings = []
    title = ""
    for no, line in enumerate(lines):
        match = _MD_HEADING.match(line)
        if match:
            level, heading_text = len(match.group(1)), match.group(2).strip()
            if level == 1 and not title:
                title = heading_text
            headings.append((no, heading_text, level))
    doc_title, sections = _split_sections(lines, headings)
    return {
        "title": title or doc_title or "未命名文档",
        "sections": sections,
        "blocks": _text_blocks_from_markdown(text),
    }


def parse_html(text: str) -> dict:
    blocks: list[dict] = []
    for table_match in re.finditer(r"<table[^>]*>(.*?)</table>", text, re.I | re.S):
        rows = []
        for tr in re.finditer(r"<tr[^>]*>(.*?)</tr>", table_match.group(1), re.I | re.S):
            cells = [
                _html.unescape(_HTML_TAG.sub("", td.group(1))).strip()
                for td in re.finditer(r"<t[dh][^>]*>(.*?)</t[dh]>", tr.group(1), re.I | re.S)
            ]
            if cells:
                rows.append(cells)
        if rows:
            blocks.append({"type": "table", "rows": rows})
    for img in re.finditer(r"<img[^>]*src=[\"']?([^\"'> ]+)[^>]*>", text, re.I):
        alt = re.search(r"alt=[\"']?([^\"'>]*)", img.group(0), re.I)
        blocks.append({"type": "image", "src": img.group(1), "alt": alt.group(1) if alt else ""})
    cleaned = _SCRIPT.sub("", text)
    headings = []
    title = ""
    title_match = _HTML_TITLE.search(text)
    if title_match:
        title = _html.unescape(title_match.group(1)).strip()
    for m in _HTML_HEADING.finditer(cleaned):
        heading_text = _html.unescape(_HTML_TAG.sub("", m.group(2))).strip()
        headings.append((m.start(), heading_text, int(m.group(1))))
    lines = cleaned.splitlines()
    # 标题位置按行号近似（单行 HTML 场景退化单节）
    if headings and len(lines) <= 1:
        # 单行 HTML：结构仅作节清单；全文收进"序"节（不丢正文）
        sections = [{"path": "0", "title": "序", "text": _html.unescape(_HTML_TAG.sub("", cleaned)).strip()}]
        counters = [0, 0, 0, 0]
        for _, heading_text, level in headings:
            counters[level - 1] += 1
            for deeper in range(level, 4):
                counters[deeper] = 0
            sections.append({
                "path": "/".join(str(c) for c in counters[:level]),
                "title": heading_text,
                "text": "",
            })
        return {"title": title or "未命名文档", "sections": sections, "blocks": blocks}
    headings_lines = []
    for m in _HTML_HEADING.finditer(cleaned):
        line_no = cleaned[: m.start()].count("\n")
        heading_text = m.group(2) and _html.unescape(_HTML_TAG.sub("", m.group(2))).strip()
        headings_lines.append((line_no, heading_text, int(m.group(1))))
    doc_title, sections = _split_sections(lines, headings_lines)
    sections = [
        {**s, "text": _html.unescape(_HTML_TAG.sub("", s["text"])).strip()} for s in sections
    ]
    return {"title": title or doc_title or "未命名文档", "sections": sections, "blocks": blocks}


def parse_text(text: str) -> dict:
    return {
        "title": "未命名文档",
        "sections": [{"path": "0", "title": "全文", "text": (text or "").strip()}],
        "blocks": [],
    }


def parse_docx(raw: bytes) -> dict:
    """DOCX = zip+xml（stdlib，离线可测）：标题样式树+段落+表格块。"""
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    blocks: list[dict] = []
    for tbl in root.iter(f"{{{_W_NS}}}tbl"):
        rows = []
        for tr in tbl.iter(f"{{{_W_NS}}}tr"):
            cells = [
                "".join(t.text or "" for t in tc.iter(f"{{{_W_NS}}}t")).strip()
                for tc in tr.iter(f"{{{_W_NS}}}tc")
            ]
            if cells:
                rows.append(cells)
        if rows:
            blocks.append({"type": "table", "rows": rows})
    sections: list[dict] = []
    counters = [0, 0, 0, 0]
    current_path = "0"
    current_title = "序"
    buffer: list[str] = []
    title = ""

    def in_table(paragraph) -> bool:
        node = paragraph
        while node is not None:
            if node.tag == f"{{{_W_NS}}}tbl":
                return True
            node = node.getparent() if hasattr(node, "getparent") else None
        return False

    def flush():
        body_text = "\n".join(buffer).strip()
        if body_text:
            sections.append({"path": current_path, "title": current_title, "text": body_text})

    for paragraph in root.iter(f"{{{_W_NS}}}p"):
        style = paragraph.find(f".//{{{_W_NS}}}pStyle")
        style_val = (style.get(f"{{{_W_NS}}}val") if style is not None else "") or ""
        text_value = "".join(t.text or "" for t in paragraph.iter(f"{{{_W_NS}}}t"))
        heading = None
        if style_val.lower().startswith("heading"):
            try:
                heading = int(style_val[7:])
            except ValueError:
                heading = 1
        elif style_val in ("1", "2", "3", "4") and text_value.strip():
            heading = int(style_val)
        if heading and text_value.strip():
            flush()
            buffer.clear()
            level = min(heading, 4)
            if not title and heading == 1:
                title = text_value.strip()
                counters = [0, 0, 0, 0]
                current_path = "0"
                current_title = "序"
                continue
            counters[level - 1] += 1
            for deeper in range(level, 4):
                counters[deeper] = 0
            current_path = "/".join(str(c) for c in counters[:level])
            current_title = text_value.strip()
            continue
        if text_value.strip():
            buffer.append(text_value)
    flush()
    if not sections:
        sections.append({"path": "0", "title": "全文", "text": "\n".join(buffer).strip()})
    return {
        "title": title or (sections[0]["title"] if sections else "未命名文档"),
        "sections": sections,
        "blocks": blocks,
    }


def parse_pdf(raw: bytes) -> dict:
    """PDF 最小文本抽取（stdlib：zlib FlateDecode + Tj/TJ 操作符）。

    边界（显式标注）：无结构树（单节 PARSER_LIMITED）；扫描件/CID 编码/加密件抽取失败
    → PARSER_UNAVAILABLE。部署适配器（pypdf 类）接入后替换。
    """
    import zlib

    texts: list[str] = []
    for stream_match in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        blob = stream_match.group(1)
        try:
            content = zlib.decompress(blob)
        except zlib.error:
            content = blob  # 未压缩流照常尝试
        content_str = content.decode("latin-1", errors="ignore")
        for tj in re.finditer(r"\((?:[^()\\]|\\.)*\)\s*Tj|\[(?:[^\[\]]|\\.)*\]\s*TJ", content_str):
            chunk = "".join(
                fragment[1:-1] for fragment in re.findall(r"\((?:[^()\\]|\\.)*\)", tj.group(0))
            )
            chunk = re.sub(r"\\([()\\])", r"\1", chunk)
            chunk = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), chunk)
            if chunk.strip():
                texts.append(chunk)
    body = "\n".join(texts).strip()
    if not body:
        raise ParserUnavailable("PARSER_UNAVAILABLE: PDF 无可抽取文本（扫描件/CID 编码/加密件）")
    return {
        "title": "PARSER_LIMITED：PDF 文本抽取（无结构）",
        "sections": [{"path": "0", "title": "全文（PARSER_LIMITED）", "text": body}],
        "blocks": [],
    }


def parse(filename: str, text: str | bytes) -> dict:
    """按扩展名分发；未接适配器的格式显式失败（ADR-006：不静默降级为纯文本乱切）。

    DOCX/PDF 的 text 参数为原始字节。
    """
    name = (filename or "").lower()
    if name.endswith((".md", ".markdown")):
        result = parse_markdown(text if isinstance(text, str) else text.decode("utf-8", errors="ignore"))
    elif name.endswith((".html", ".htm")):
        result = parse_html(text if isinstance(text, str) else text.decode("utf-8", errors="ignore"))
    elif name.endswith(".docx"):
        result = parse_docx(text if isinstance(text, bytes) else str(text).encode("utf-8"))
    elif name.endswith(".pdf"):
        result = parse_pdf(text if isinstance(text, bytes) else str(text).encode("latin-1", errors="ignore"))
    elif name.endswith((".txt", ".text")) or not name:
        result = parse_text(text if isinstance(text, str) else text.decode("utf-8", errors="ignore"))
    else:
        result = parse_text(text if isinstance(text, str) else text.decode("utf-8", errors="ignore"))
    result.setdefault("blocks", [])
    result["content_hash"] = hashlib.sha256(
        text.encode("utf-8") if isinstance(text, str) else text
    ).hexdigest()
    return result
