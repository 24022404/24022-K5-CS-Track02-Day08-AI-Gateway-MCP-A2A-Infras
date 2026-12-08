"""MCP server "refunds" là một OAuth resource server — nâng cấp từ 03-production/auth_server.py.

So với StaticTokenVerifier ở 3a:
  - Token là JWT do authorization server cấp (token_issuer.py), không phải chuỗi tra trong dict.
  - Server CHỈ nhận token có audience = chính nó (RFC 8707). Token cấp cho server
    khác (ví dụ orders) bị từ chối, dù chữ ký hợp lệ — đó là chống pass-through.
  - Server công bố Protected Resource Metadata (RFC 9728) tại
    /.well-known/oauth-protected-resource/mcp để client biết phải xin token ở đâu.
  - Tool có side effect yêu cầu scope refunds:write; thiếu scope → 403 insufficient_scope.
  - Tool biết đang hành động thay mặt user nào (claim sub) để ghi audit.

Cách chạy:
    python refunds_server.py             # http://localhost:8001/mcp
    (hoặc chạy audience_demo.py — script tự khởi động server này)
"""

from __future__ import annotations

import jwt
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer

from token_issuer import ISSUER, SIGNING_KEY

RESOURCE_URL = "http://localhost:8001/mcp"  # định danh của server này = audience mong đợi


class JwtAudienceVerifier(TokenVerifier):
    """Kiểm tra chữ ký, hạn dùng, issuer và AUDIENCE của JWT."""

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            claims = jwt.decode(
                token,
                SIGNING_KEY,
                algorithms=["HS256"],  # production: RS256 + JWKS của authorization server
                audience=RESOURCE_URL,  # sai audience → InvalidAudienceError
                issuer=ISSUER,
            )
        except jwt.InvalidTokenError as e:
            print(f"[refunds] từ chối token: {type(e).__name__}")
            return None
        return AccessToken(
            token=token,
            client_id=claims.get("azp", "demo-client"),
            scopes=claims.get("scope", "").split(),
            expires_at=claims["exp"],
            resource=claims["aud"],  # SDK so khớp lại với resource_server_url
            subject=claims["sub"],
        )


mcp = MCPServer(
    "refunds",
    auth=AuthSettings(
        issuer_url=ISSUER,  # công bố trong Protected Resource Metadata
        resource_server_url=RESOURCE_URL,
        required_scopes=["refunds:write"],
        validate_token_resource=True,  # lớp thứ hai: SDK kiểm tra AccessToken.resource
    ),
    token_verifier=JwtAudienceVerifier(),
    log_level="WARNING",  # bớt log để dễ đọc output demo
)


@mcp.tool()
def issue_refund(order_id: str, amount: int) -> str:
    """Hoàn tiền cho một đơn hàng. CÓ SIDE EFFECT."""
    token = get_access_token()
    on_behalf_of = token.subject if token else "?"
    print(f"[refunds] audit: hoàn {amount:,}đ cho {order_id}, thay mặt {on_behalf_of}")
    return f"Đã hoàn {amount:,}đ cho đơn {order_id} (thay mặt {on_behalf_of})"


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8001)
