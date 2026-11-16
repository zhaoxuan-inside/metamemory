"""stdio MCP 桥：标准 SDK 协议，业务请求只通过真实 HTTP 服务。"""

import asyncio
import logging
import sys

from mcp.server.stdio import stdio_server

from .config import load_client_config
from .http import MemoryClient
from .mcp_contract import build_server


async def serve(config=None):
    client = MemoryClient(config or load_client_config())
    server = build_server(client.dispatch, lambda headers: client.identity())
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main():
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    asyncio.run(serve())


if __name__ == "__main__":
    main()
