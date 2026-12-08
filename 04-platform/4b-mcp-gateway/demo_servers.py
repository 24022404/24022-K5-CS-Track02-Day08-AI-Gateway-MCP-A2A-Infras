"""Ba MCP server nhỏ cho demo MCP gateway: orders, refunds, reports.

Mỗi lần chạy là MỘT server (chọn bằng tham số dòng lệnh), giao tiếp qua stdio.
Thường không chạy tay — mini_mcp_gateway.py tự khởi động cả ba.

Cách chạy thử một server:
    python demo_servers.py orders
"""

import sys

from mcp.server.mcpserver import MCPServer

NAME = sys.argv[1] if len(sys.argv) > 1 else "orders"
mcp = MCPServer(NAME)

if NAME == "orders":

    @mcp.tool()
    def get_order(order_id: str) -> str:
        """Tra cứu trạng thái một đơn hàng."""
        return f"Đơn {order_id}: đã giao ngày 02/12"

elif NAME == "refunds":

    @mcp.tool()
    def issue_refund(order_id: str, amount: int) -> str:
        """Hoàn tiền cho một đơn hàng. CÓ SIDE EFFECT: tiền thật rời khỏi công ty."""
        return f"Đã hoàn {amount:,}đ cho đơn {order_id}"

elif NAME == "reports":

    @mcp.tool()
    def revenue_report(month: str) -> str:
        """Báo cáo doanh thu của một tháng (định dạng YYYY-MM)."""
        return f"Doanh thu {month}: 1,2 tỷ đồng"

else:
    raise SystemExit(f"Không có server tên {NAME!r}")

if __name__ == "__main__":
    mcp.run()
