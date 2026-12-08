"""MINI MCP GATEWAY — gom nhiều MCP server sau một cửa, lọc tool theo team.

Nối tiếp 3b (Tool Registry): registry giúp agent TÌM tool; gateway quyết định
agent được THẤY và GỌI tool nào, và ghi audit mọi lời gọi.

  team-cskh   ──┐                    ┌── orders   (get_order)
                ├──  MiniMcpGateway ─┼── refunds  (issue_refund)   ← có side effect
  team-baocao ──┘   lọc + audit      └── reports  (revenue_report)

Điểm cần thấy khi chạy:
  - list_tools của team-baocao KHÔNG có issue_refund — với team đó tool này không tồn tại.
  - call_tool tool không được cấp → bị chặn ở gateway, server refunds không hề nhận request.

Bản production: một MCP gateway thật — cùng ý tưởng, nhưng chạy qua HTTP.

Cách chạy:
    python mini_mcp_gateway.py
"""

from __future__ import annotations

import asyncio
import sys
from contextlib import AsyncExitStack
from datetime import datetime
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).parent

# Policy của gateway: team nào được dùng server nào (least privilege)
POLICY: dict[str, set[str]] = {
    "team-cskh": {"orders", "refunds"},
    "team-baocao": {"orders", "reports"},
}


class MiniMcpGateway:
    def __init__(self, servers: list[str]) -> None:
        self.servers = servers
        self.sessions: dict[str, ClientSession] = {}
        self.tool_owner: dict[str, str] = {}  # tên tool → server sở hữu
        self.tool_desc: dict[str, str] = {}
        self.audit: list[str] = []
        self._stack = AsyncExitStack()

    async def __aenter__(self) -> MiniMcpGateway:
        for name in self.servers:
            params = StdioServerParameters(command=sys.executable, args=[str(HERE / "demo_servers.py"), name])
            read, write = await self._stack.enter_async_context(stdio_client(params))
            session = await self._stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self.sessions[name] = session
            for t in (await session.list_tools()).tools:
                self.tool_owner[t.name] = name
                self.tool_desc[t.name] = t.description or ""
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()

    def list_tools(self, team: str) -> list[str]:
        allowed = POLICY.get(team, set())
        return [tool for tool, server in self.tool_owner.items() if server in allowed]

    async def call_tool(self, team: str, tool: str, args: dict) -> str:
        server = self.tool_owner.get(tool)
        allowed = server in POLICY.get(team, set())
        self.audit.append(f"{datetime.now():%H:%M:%S}  {team:<12} {tool:<15} {'ALLOW' if allowed else 'DENY'}")
        if not allowed:
            # Trả lời như thể tool không tồn tại: không lộ cho team này biết có tool đó
            raise PermissionError(f"Unknown tool: {tool}")
        result = await self.sessions[server].call_tool(tool, args)
        return result.content[0].text


async def main() -> None:
    async with MiniMcpGateway(["orders", "refunds", "reports"]) as gw:
        print("=== list_tools qua gateway ===")
        for team in POLICY:
            print(f"  {team:<12} thấy: {', '.join(gw.list_tools(team))}")

        print("\n=== call_tool qua gateway ===")
        calls = [
            ("team-cskh", "get_order", {"order_id": "LX-1024"}),
            ("team-cskh", "issue_refund", {"order_id": "LX-1024", "amount": 250000}),
            ("team-baocao", "revenue_report", {"month": "2026-11"}),
            ("team-baocao", "issue_refund", {"order_id": "LX-1024", "amount": 9000000}),
        ]
        for team, tool, args in calls:
            try:
                print(f"  ✓ {team:<12} {tool:<15} → {await gw.call_tool(team, tool, args)}")
            except PermissionError as e:
                print(f"  ✗ {team:<12} {tool:<15} → bị chặn ở gateway ({e})")

        print("\n=== Audit log của gateway ===")
        for line in gw.audit:
            print("  " + line)


if __name__ == "__main__":
    asyncio.run(main())
