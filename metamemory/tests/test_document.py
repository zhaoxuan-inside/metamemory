"""chg-015 组织文档层：解析/受理/版本链 supersede/LSH 豁免/检索。

全链路走真实 HTTP+worker（无替身）；版本修订的相似内容必须不被折叠（bug 回归）。
"""

import base64
import io
import json
import time
import unittest
import zipfile

from common import HttpIntegrationCase


class DocumentTier(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.headers = {"Authorization": "Bearer " + self.api_key}
        self.composition["worker"].start()
        self.addCleanup(self.composition["worker"].stop)

    def action(self, verb, body, headers=None):
        status, data = self.request("/v1/protocol", {"action": verb, "body": body}, headers=headers or self.headers)
        if status != 200 and isinstance(data, dict) and isinstance(data.get("detail"), dict):
            data = data["detail"]
        return status, data

    def success(self, verb, body, headers=None):
        status, data = self.action(verb, body, headers)
        self.assertEqual(status, 200, f"{verb}: {data}")
        return data

    def wait_tasks(self, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rows = self.composition["db"].query(
                "SELECT COUNT(*) AS c FROM tasks WHERE status IN ('pending','running','waiting')"
            )
            if rows[0]["c"] == 0:
                return True
            time.sleep(0.05)
        return False

    def test_ingest_markdown_creates_sections_and_entries(self):
        content = (
            "# 差旅费用制度\n\n公司差旅费用报销遵循以下规范。\n\n"
            "## 第一章 交通\n\n高铁二等座实报实销，飞机经济舱需审批。\n\n"
            "## 第二章 住宿\n\n住宿标准每晚四百元，超支自理。\n\n"
            "## 第三章 审批\n\n超过一万元的差旅需总经理审批。"
        )
        data = self.success("document_ingest", {
            "filename": "travel-policy.md", "content": content,
            "classification": "internal", "source_uri": "doc://travel/v1",
        })
        self.assertEqual(data["version"], 1)
        self.assertGreaterEqual(len(data["sections"]), 3, "标题树应切出章节")
        self.assertTrue(self.wait_tasks())
        get = self.success("document_get", {"doc_id": data["doc_id"]})
        self.assertEqual(get["document"]["title"], "差旅费用制度")
        self.assertGreaterEqual(get["entry_count"], 1, "章节应产出记忆条目")
        entries = self.composition["db"].query(
            "SELECT COUNT(*) AS c FROM memory_entries WHERE anchor_episode IN "
            "(SELECT episode_id FROM document_sections WHERE doc_id=?)",
            (data["doc_id"],),
        )
        self.assertEqual(entries[0]["c"], get["entry_count"])

    def test_version_chain_supersedes_and_lsh_exempt(self):
        """版本修订：内容 90% 相同——必须走文档级 supersede，绝不被 LSH 误折叠（bug 回归）。"""
        v1 = self.success("document_ingest", {
            "filename": "policy.md",
            "content": "# 报销制度\n\n住宿标准每晚四百元，交通实报实销，需部门经理审批。",
            "classification": "internal", "source_uri": "doc://policy/v1",
        })
        self.assertTrue(self.wait_tasks())
        v1_entries = self.composition["db"].query(
            "SELECT COUNT(*) AS c FROM memory_entries WHERE anchor_episode IN "
            "(SELECT episode_id FROM document_sections WHERE doc_id=?) AND valid_to IS NULL",
            (v1["doc_id"],),
        )[0]["c"]
        self.assertGreaterEqual(v1_entries, 1)
        v2 = self.success("document_ingest", {
            "filename": "policy.md",
            "content": "# 报销制度\n\n住宿标准每晚四百五十元，交通实报实销，需部门经理审批。",
            "classification": "internal", "source_uri": "doc://policy/v2",
            "version_of": v1["doc_id"],
        })
        self.assertEqual(v2["version"], 2)
        self.assertTrue(self.wait_tasks())
        # 旧版条目全部关闭（文档级 supersede）
        closed = self.composition["db"].query(
            "SELECT COUNT(*) AS c FROM memory_entries WHERE anchor_episode IN "
            "(SELECT episode_id FROM document_sections WHERE doc_id=?) AND valid_to IS NOT NULL",
            (v1["doc_id"],),
        )
        self.assertEqual(closed[0]["c"], v1_entries, "旧版条目应被文档级关闭")
        # 新版条目正常产出——LSH 未误折叠（版本修订是语义不是重复）
        v2_entries = self.composition["db"].query(
            "SELECT COUNT(*) AS c FROM memory_entries WHERE anchor_episode IN "
            "(SELECT episode_id FROM document_sections WHERE doc_id=?) AND valid_to IS NULL",
            (v2["doc_id"],),
        )
        self.assertGreaterEqual(v2_entries[0]["c"], 1, "新版本条目不应被近重复折叠")
        listing = self.success("document_list", {"version_of": v1["doc_id"]})
        self.assertEqual(len(listing["documents"]), 2)

    def test_confidential_maps_to_sensitive_layer(self):
        data = self.success("document_ingest", {
            "filename": "secret.md", "content": "# 薪酬保密制度\n\n薪酬信息严禁外传。",
            "classification": "confidential", "source_uri": "doc://secret/v1",
        })
        section_episode = self.composition["db"].query(
            "SELECT episode_id FROM document_sections WHERE doc_id=?", (data["doc_id"],)
        )[0]["episode_id"]
        layer = self.composition["db"].query(
            "SELECT memory_layer FROM episode_access WHERE episode_id=?", (section_episode,)
        )[0]["memory_layer"]
        self.assertEqual(layer, "sensitive", "confidential 文档落敏感层")

    def test_document_search_by_title(self):
        self.success("document_ingest", {
            "filename": "travel.md", "content": "# 差旅制度检索版\n\n内容。",
            "classification": "internal", "source_uri": "doc://travel-search/v1",
        })
        data = self.success("document_search", {"query": "差旅制度检索版"})
        self.assertTrue(any(d["title"] == "差旅制度检索版" for d in data["documents"]))

    def test_pdf_parser_honest_failure(self):
        from metamemory.memory.ingest.parsing import ParserUnavailable, parse

        # chg-015 ①：PDF 适配器已实现（最小文本抽取）；扫描件/空件显式失败
        with self.assertRaises(ParserUnavailable):
            parse("scan.pdf", b"%PDF-1.4 empty")
        status, data = self.action("document_ingest", {
            "filename": "scan.pdf", "content_base64": base64.b64encode(b"%PDF-1.4 empty").decode(),
            "source_uri": "doc://scan2/v1",
        })
        self.assertEqual(status, 400, "无可抽取文本显式失败（不伪装成功）")
        self.assertIn("PARSER_UNAVAILABLE", str(data.get("reason", "")))

    def test_section_budget_caps_pipeline(self):
        sections = "\n".join(f"## 第{i}章\n\n第{i}章内容。" for i in range(1, 41))
        data = self.success("document_ingest", {
            "filename": "big.md", "content": "# 大部头\n\n" + sections,
            "classification": "internal", "source_uri": "doc://big/v1",
        })
        self.assertLessEqual(len(data["sections"]), 32, "章级预算封顶")
        count = self.composition["db"].query(
            "SELECT COUNT(*) AS c FROM document_sections WHERE doc_id=?", (data["doc_id"],)
        )[0]["c"]
        self.assertEqual(count, 32)




class DocumentAdvanced(DocumentTier):
    """chg-015 ①③④：DOCX/PDF 解析、抽取式摘要、版本 diff 报告、表格/图片原子化。"""

    def _docx_bytes(self):
        buf = io.BytesIO()
        xml = (
            '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>DOCX 合同文档</w:t></w:r></w:p>'
            "<w:p><w:r><w:t>合同正文：服务期限一年。</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("word/document.xml", xml)
        return buf.getvalue()

    def test_docx_ingest_via_base64(self):
        data = self.success("document_ingest", {
            "filename": "contract.docx", "content_base64": base64.b64encode(self._docx_bytes()).decode(),
            "classification": "internal", "source_uri": "doc://contract/v1",
        })
        self.assertEqual(data["title"], "DOCX 合同文档")
        self.assertTrue(self.wait_tasks())
        get = self.success("document_get", {"doc_id": data["doc_id"]})
        self.assertIn("合同正文", get["document"]["digest"])

    def test_pdf_minimal_extraction_and_honest_failure(self):
        pdf = (
            b"%PDF-1.4\n1 0 obj<</Length 60>>stream\n"
            b"BT /F1 10 Tf 72 720 Td (PDF text) Tj ET\nendstream\nendobj"
        )
        data = self.success("document_ingest", {
            "filename": "simple.pdf", "content_base64": base64.b64encode(pdf).decode(),
            "classification": "internal", "source_uri": "doc://pdf/v1",
        })
        self.assertIn("PARSER_LIMITED", data["title"])
        status, data = self.action("document_ingest", {
            "filename": "scan.pdf", "content_base64": base64.b64encode(b"%PDF-1.4 empty").decode(),
            "source_uri": "doc://scan/v1",
        })
        self.assertEqual(status, 400)
        self.assertIn("PARSER_UNAVAILABLE", str(data.get("reason", "")))

    def test_digest_and_diff_report(self):
        v1 = self.success("document_ingest", {
            "filename": "policy.md",
            "content": (
                "# 报销制度\n\n差旅报销遵循公司规范。\n\n## 交通\n\n高铁二等座实报实销。\n\n## 住宿\n\n住宿四百元。"
            ),
            "classification": "internal", "source_uri": "doc://diff/v1",
        })
        self.assertTrue(self.wait_tasks())
        v2 = self.success("document_ingest", {
            "filename": "policy.md",
            "content": (
                "# 报销制度\n\n差旅报销遵循公司规范。\n\n## 交通\n\n高铁一等座实报实销。\n\n"
                "## 住宿\n\n住宿四百元。\n\n## 餐补\n\n餐补每天一百元。"
            ),
            "classification": "internal", "source_uri": "doc://diff/v2",
            "version_of": v1["doc_id"],
        })
        self.assertTrue(self.wait_tasks())
        get = self.success("document_get", {"doc_id": v1["doc_id"]})
        self.assertIn("报销制度", get["document"]["digest"])  # 抽取式摘要（零模型）
        report = self.success("document_diff", {"doc_id_a": v1["doc_id"], "doc_id_b": v2["doc_id"]})["report"]
        self.assertIn("交通", [m["title"] for m in report["modified"]], "改动节应出现在 modified")
        self.assertIn("餐补", [a["title"] for a in report["added"]], "新增节应出现在 added")

    def test_markdown_table_and_image_blocks(self):
        data = self.success("document_ingest", {
            "filename": "rich.md",
            "content": "# 富文档\n\n| 物品 | 单价 |\n|---|---|\n| 键盘 | 300 |\n\n![ logo ](img/logo.png)\n\n正文。",
            "classification": "internal", "source_uri": "doc://rich/v1",
        })
        meta = self.composition["db"].query(
            "SELECT blocks FROM document_meta WHERE doc_id=?", (data["doc_id"],)
        )[0]["blocks"]
        blocks = json.loads(meta)
        types = [b["type"] for b in blocks]
        self.assertIn("table", types)
        self.assertIn("image", types)
        table = next(b for b in blocks if b["type"] == "table")
        self.assertEqual(table["rows"][0], ["物品", "单价"])


if __name__ == "__main__":
    unittest.main()
