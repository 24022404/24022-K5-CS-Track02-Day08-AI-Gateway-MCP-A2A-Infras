"""AUTHORIZATION SERVER THU NHỎ — chỉ để demo, phát JWT có audience và scope.

Trong production, token do authorization server thật cấp (Keycloak, Auth0,
Google IAM...), ký bằng khoá bất đối xứng (RS256/ES256) và MCP server kiểm tra
bằng JWKS công khai. Ở đây dùng HS256 với một khoá bí mật chung cho gọn.

Điểm quan trọng (MCP spec 2026-07-28, RFC 8707): client xin token kèm tham số
`resource` = URI của MCP server muốn gọi → token mang `aud` = đúng server đó.

Cách dùng trong code:
    from token_issuer import issue_token
    token = issue_token(sub="user-an", aud="http://localhost:8001/mcp", scopes=["refunds:write"])

Cách chạy thử:
    python token_issuer.py
"""

from __future__ import annotations

import os
import time

import jwt

ISSUER = "http://localhost:9000"  # URL của authorization server (giả)
SIGNING_KEY = os.environ.get("DEMO_SIGNING_KEY", "demo-secret-chi-dung-trong-lop-hoc-0123456789")


def issue_token(sub: str, aud: str, scopes: list[str], ttl: int = 300) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "sub": sub,  # user mà agent đang hành động thay mặt
        "aud": aud,  # RFC 8707: token chỉ dùng được cho đúng resource này
        "scope": " ".join(scopes),
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(claims, SIGNING_KEY, algorithm="HS256")


if __name__ == "__main__":
    t = issue_token("user-an", "http://localhost:8001/mcp", ["refunds:write"])
    print(t)
    print(jwt.decode(t, options={"verify_signature": False}))
