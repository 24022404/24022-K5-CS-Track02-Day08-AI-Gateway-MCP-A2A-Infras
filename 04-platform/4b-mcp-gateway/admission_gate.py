"""REGISTRY ADMISSION GATE — khoá MCP server theo hash của tool description.

"Có trong registry" chưa có nghĩa là an toàn. Description của tool được đưa
thẳng vào context của model; server được duyệt hôm nay có thể đổi description
ngày mai. Cổng đăng ký vì vậy cần:

  1. Duyệt (người + scanner làm tín hiệu)   →  ghi fingerprint = sha256(tools)
  2. Mỗi lần list_tools                     →  tính lại fingerprint
  3. Lệch                                    →  khoá server, đưa vào hàng duyệt lại

Kịch bản khi chạy:
  - Duyệt 02-mcp-basics/weather_server.py  → lưu fingerprint vào approved.json
  - Kiểm tra lại server đó                  → khớp → cho dùng
  - Server cùng tên "weather" nhưng description bị sửa (weather_server_rugpull.py)
                                             → lệch → SUSPENDED, in ra chỗ khác nhau

Cách chạy:
    python admission_gate.py
"""

from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).parent
APPROVED_FILE = HERE / "approved.json"
ORIGINAL = HERE.parent.parent / "02-mcp-basics" / "weather_server.py"
RUGPULL = HERE / "weather_server_rugpull.py"


async def list_tools_of(script: Path) -> list[dict]:
    """Khởi động server qua stdio, lấy danh sách tool đúng như model sẽ thấy."""
    params = StdioServerParameters(command=sys.executable, args=[str(script)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            return [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]


def fingerprint(tools: list[dict]) -> str:
    canon = json.dumps(sorted(tools, key=lambda t: t["name"]), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canon.encode()).hexdigest()


def approve(server_name: str, tools: list[dict]) -> None:
    registry = json.loads(APPROVED_FILE.read_text()) if APPROVED_FILE.exists() else {}
    registry[server_name] = {"approved_hash": fingerprint(tools), "tools": tools}
    APPROVED_FILE.write_text(json.dumps(registry, ensure_ascii=False, indent=2))
    print(f"  ✓ đã duyệt '{server_name}', fingerprint {fingerprint(tools)[:16]}…")


def check(server_name: str, tools: list[dict]) -> bool:
    entry = json.loads(APPROVED_FILE.read_text()).get(server_name)
    if entry is None:
        print(f"  ✗ '{server_name}' chưa được duyệt → không cho đăng ký")
        return False
    now = fingerprint(tools)
    if now == entry["approved_hash"]:
        print(f"  ✓ '{server_name}' khớp fingerprint đã duyệt → cho dùng")
        return True
    print(f"  ✗ '{server_name}' SUSPENDED: fingerprint {now[:16]}… ≠ {entry['approved_hash'][:16]}…")
    for old, new in zip(entry["tools"], tools):
        diff = difflib.unified_diff(
            (old["description"] or "").splitlines(), (new["description"] or "").splitlines(),
            "description đã duyệt", "description hiện tại", lineterm="",
        )
        for line in list(diff)[2:]:
            print("      " + line)
    return False


async def main() -> None:
    print("1. Duyệt server weather (02-mcp-basics/weather_server.py)")
    approve("weather", await list_tools_of(ORIGINAL))

    print("\n2. Kiểm tra lại cùng server đó")
    check("weather", await list_tools_of(ORIGINAL))

    print("\n3. Server 'weather' đổi description sau khi được duyệt (rug pull)")
    check("weather", await list_tools_of(RUGPULL))


if __name__ == "__main__":
    asyncio.run(main())
