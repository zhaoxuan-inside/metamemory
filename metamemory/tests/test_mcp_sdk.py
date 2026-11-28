"""官方 MCP 客户端实际连接 HTTP/stdio 服务；记忆处理使用真实 NLP 管道。"""

import asyncio
import json
import os
import sys
from pathlib import Path

import httpx
from common import CODE_ROOT, HttpIntegrationCase
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


class TestMcpSdk(HttpIntegrationCase):
    def setUp(self):
        super().setUp()
        self.composition["worker"].start()

    async def roundtrip(self, session):
        await session.initialize()
        tools = await session.list_tools()
        self.assertIn("memory.status", [tool.name for tool in tools.tools])
        event = self.document_event()
        accepted = await session.call_tool("memory.add", event)
        self.assertFalse(accepted.isError, accepted)
        task_id = accepted.structuredContent["task_id"]
        self.assertEqual(accepted.structuredContent["processing_mode"], "nlp")
        for _ in range(600):  # 60s 预算：PG 在远端/CI 慢载时流式步骤耗时波动大（LAN 实测 >10s）
            status = await session.call_tool("memory.status", {"task_id": task_id})
            self.assertFalse(status.isError, status)
            self.assertNotIn("params", status.structuredContent)
            self.assertNotIn("normalized", status.structuredContent)
            self.assertNotIn(event["content"], str(status.structuredContent))
            if status.structuredContent["status"] in ("succeeded", "failed", "partial"):
                break
            await asyncio.sleep(0.1)
        self.assertEqual(status.structuredContent["status"], "succeeded")
        result = await session.call_tool("memory.search", {"query": "MetaMemory"})
        self.assertFalse(result.isError, result)
        self.assertTrue(result.structuredContent["items"])
        self.assertEqual(result.structuredContent["items"][0]["processing"]["method"], "nlp")
        invalid = await session.call_tool("memory.add", {"content": event["content"]})
        self.assertTrue(invalid.isError)

    def test_streamable_http_actual_client(self):
        async def exercise():
            async with httpx.AsyncClient(headers={"Authorization": "Bearer " + self.api_key}, trust_env=False) as http:
                async with streamable_http_client(self.base + "/mcp", http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await self.roundtrip(session)

        asyncio.run(exercise())

    def test_stdio_actual_client_and_http_bridge(self):
        config = Path(self._tmp.name) / "client.json"
        key_file = Path(self._tmp.name) / "client-key"
        key_file.write_text(self.api_key)
        config.write_text(
            json.dumps(
                {"url": self.base, "api_key_file": str(key_file), "data_dir": str(Path(self._tmp.name) / "client-data")}
            )
        )
        env = {**os.environ, "MM_CLIENT_CONFIG": str(config), "PYTHONPATH": str(CODE_ROOT / "src")}

        async def exercise():
            async with stdio_client(
                StdioServerParameters(command=sys.executable, args=["-m", "metamemory_client.bridge"], env=env)
            ) as (read, write):
                async with ClientSession(read, write) as session:
                    await self.roundtrip(session)

        asyncio.run(exercise())

    def test_mcp_validates_origin_and_authentication(self):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        self.assertEqual(self.request("/mcp", request, headers={})[0], 401)
        self.assertEqual(
            self.request(
                "/mcp",
                request,
                headers={"Authorization": "Bearer " + self.api_key, "Origin": "https://untrusted.invalid"},
            )[0],
            403,
        )

    def test_reader_discovers_only_read_tools(self):
        key = self.composition["keys"].create("t1", "d1", "reader", role="reader")

        async def exercise():
            async with httpx.AsyncClient(headers={"Authorization": "Bearer " + key}, trust_env=False) as http:
                async with streamable_http_client(self.base + "/mcp", http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.list_tools()
                        self.assertEqual(
                            {t.name for t in result.tools}, {"memory.search", "memory.context", "memory.status"}
                        )

        asyncio.run(exercise())

    def test_client_mirror_matches_action_table_specs(self):
        """stdio 桥镜像与服务端动作表工具投影逐字段一致（ADR-007 单源的奇偶锁定）。"""
        from metamemory.memory.protocol.actions import MCP_TOOLS
        from metamemory_client.mcp_contract import _BUILTIN_SPECS

        self.assertEqual(list(MCP_TOOLS), _BUILTIN_SPECS)
