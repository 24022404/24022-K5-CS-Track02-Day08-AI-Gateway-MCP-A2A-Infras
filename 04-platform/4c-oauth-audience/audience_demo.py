"""AUDIENCE BINDING — chạy 5 tình huống với MCP server refunds.

Script tự khởi động refunds_server.py, rồi:
  1. Đọc Protected Resource Metadata (RFC 9728)   → biết authorization server nào
  2. Gọi không có token                          → 401 + WWW-Authenticate
  3. Token hợp lệ nhưng cấp cho server ORDERS     → 401 (sai audience — chống pass-through)
  4. Token đúng audience nhưng thiếu scope        → 403 insufficient_scope
  5. Token đúng audience + đúng scope             → list_tools, call_tool thành công

Cách chạy:
    python audience_demo.py
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from token_issuer import issue_token

HERE = Path(__file__).parent
REFUNDS_URL = "http://localhost:8001/mcp"
ORDERS_URL = "http://localhost:8002/mcp"  # một MCP server khác trong công ty

INIT = {  # request MCP đầu tiên của mọi phiên
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "demo", "version": "1"}},
}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def raw_call(token: str | None) -> httpx.Response:
    headers = dict(HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.post(REFUNDS_URL, json=INIT, headers=headers)


def show(r: httpx.Response) -> None:
    print(f"   → HTTP {r.status_code}")
    if "www-authenticate" in r.headers:
        print(f"     WWW-Authenticate: {r.headers['www-authenticate']}")


async def good_call(token: str) -> None:
    http_client = create_mcp_http_client(headers={"Authorization": f"Bearer {token}"})
    async with http_client:
        async with streamable_http_client(REFUNDS_URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print("   → tools:", [t.name for t in tools.tools])
                result = await session.call_tool("issue_refund", {"order_id": "LX-1024", "amount": 250000})
                print("   →", result.content[0].text)


def wait_until_up(url: str, timeout: float = 15) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(0.3)
    raise RuntimeError("refunds_server.py không khởi động được")


def main() -> None:
    server = subprocess.Popen([sys.executable, str(HERE / "refunds_server.py")], cwd=HERE)
    try:
        prm_url = "http://localhost:8001/.well-known/oauth-protected-resource/mcp"
        wait_until_up(prm_url)

        print("1. Protected Resource Metadata (RFC 9728)")
        print("  ", httpx.get(prm_url).json())

        print("\n2. Gọi khi chưa có token")
        show(raw_call(None))

        print("\n3. Token cấp cho server ORDERS, đem sang REFUNDS (pass-through)")
        show(raw_call(issue_token("user-an", aud=ORDERS_URL, scopes=["refunds:write"])))

        print("\n4. Đúng audience, nhưng chỉ có scope orders:read")
        show(raw_call(issue_token("user-an", aud=REFUNDS_URL, scopes=["orders:read"])))

        print("\n5. Đúng audience + scope refunds:write")
        asyncio.run(good_call(issue_token("user-an", aud=REFUNDS_URL, scopes=["refunds:write"])))
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    main()
