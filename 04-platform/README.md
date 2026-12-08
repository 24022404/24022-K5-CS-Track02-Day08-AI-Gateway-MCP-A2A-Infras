# 04 — Nền tảng agent: AI Gateway, A2A & Agent Runtime

`03-production` đưa **một** MCP server lên production. Phần này trả lời câu hỏi tiếp theo:
khi cả công ty cùng xây agent — nhiều model, nhiều agent gọi nhau, nhiều team dùng chung —
nền tảng cần thêm gì?

```
                ┌──────────────────────────── NỀN TẢNG ─────────────────────────────┐
  App / Agent ──┤ 4a AI Gateway ──► model (Gemini, Qwen…)                            │
                │ 4b MCP Gateway ──► MCP servers        4c token đúng audience        │
                │ 4d A2A ──► agent của team khác         4e durable run + idempotency │
                │ 4f cô lập tenant: key, namespace, tool scope, quota, queue, trace  │
                └────────────────────────────────────────────────────────────────────┘
```

Nguyên tắc xuyên suốt: **auth, routing, budget, durable execution và approval là việc của nền tảng** — không để từng agent tự làm.

## Cài đặt

```bash
# từ thư mục gốc repo, trong venv đã dùng cho 01–03
pip install -r 04-platform/requirements.txt
```

Tất cả demo **không cần API key, không cần server ngoài**.

## Các demo

| Thư mục · file | Slide | Chạy |
|---|---|---|
| **4a-ai-gateway** | | |
| `mini_gateway.py` | AI Gateway | `python mini_gateway.py` |
| **4b-mcp-gateway** | | |
| `mini_mcp_gateway.py` (+ `demo_servers.py`) | MCP Gateway | `python mini_mcp_gateway.py` |
| `admission_gate.py` (+ `weather_server_rugpull.py`) | Admission gate | `python admission_gate.py` |
| **4c-oauth-audience** | | |
| `audience_demo.py` (+ `refunds_server.py`, `token_issuer.py`) | OAuth resource server | `python audience_demo.py` |
| **4d-a2a** | | |
| `cskh_client.py` (+ `refund_agent.py`) | MCP và A2A · Agent Card | `python cskh_client.py` |
| **4e-durable-runtime** | | |
| `idempotency_demo.py` | Durable execution | `python idempotency_demo.py` |
| `langgraph_interrupt.py` | Bẫy LangGraph interrupt | `python langgraph_interrupt.py` |
| **4f-multi-tenant** | | |
| `handle_vs_auth.py` | Cô lập sáu lớp | `python handle_vs_auth.py` |
| `noisy_neighbour.py` | Noisy neighbour | `python noisy_neighbour.py` |

> **Bài tập** cho 4d (A2A) và 4e (durable runtime): xem [`../assignments/README.md`](../assignments/README.md).

Chạy mỗi lệnh **trong thư mục của demo đó** (ví dụ `cd 04-platform/4c-oauth-audience && python audience_demo.py`).
Các script có server (4c, 4d) tự khởi động server rồi tự tắt.

---

## 4a · AI Gateway

`mini_gateway.py` mô phỏng 5 việc gateway làm với mỗi request — xác thực virtual key, kiểm tra rpm/budget,
router (đếm lỗi → cooldown → fallback), gọi model, ghi sổ chi phí theo team. Kết quả rút gọn:

```
=== 2. Backend chính chết → đếm lỗi, cách ly, fallback ===
t=  4s  team-cskh    → chat-main
      · gemini-2.5-flash lỗi (3/3)
      · cách ly gemini-2.5-flash trong 5s
      · fallback chat-main → chat-backup
      ✓ trả lời cho 'hoàn tiền được không?'  [qwen3-1.7b (llama.cpp)]
...
t= 14s  team-baocao  → chat-backup
      ✗ 429: team-baocao vượt 2 request/phút
```

## 4b · MCP Gateway & admission gate

- `mini_mcp_gateway.py`: gom 3 MCP server (orders, refunds, reports) sau một cửa. Team Báo cáo gọi `list_tools`
  không thấy `issue_refund`; gọi thẳng thì bị chặn ở gateway, có audit log.
- `admission_gate.py`: duyệt `02-mcp-basics/weather_server.py` → lưu fingerprint; server cùng tên đổi description
  (`weather_server_rugpull.py`) → **SUSPENDED** và in ra đoạn description bị chèn thêm.

## 4c · OAuth resource server & audience binding

Nâng cấp từ `03-production/auth_server.py`: token là JWT, server **chỉ nhận token có `aud` = chính nó** (RFC 8707),
công bố Protected Resource Metadata (RFC 9728), yêu cầu scope `refunds:write`.

```
1. Protected Resource Metadata (RFC 9728)
   {'resource': 'http://localhost:8001/mcp', 'authorization_servers': ['http://localhost:9000'], ...}
2. Gọi khi chưa có token                              → HTTP 401 + WWW-Authenticate
3. Token cấp cho server ORDERS, đem sang REFUNDS      → HTTP 401 (InvalidAudienceError)
4. Đúng audience, nhưng chỉ có scope orders:read      → HTTP 403 insufficient_scope
5. Đúng audience + scope refunds:write                → Đã hoàn 250,000đ cho đơn LX-1024 (thay mặt user-an)
```

`token_issuer.py` dùng HS256 cho gọn; production dùng authorization server thật (RS256 + JWKS).

## 4d · A2A

`refund_agent.py` là A2A server (a2a-sdk 1.x, spec 1.0) của team Tài chính; `cskh_client.py` là agent CSKH gọi nó:

```
2. Hoàn tiền nhỏ
   task ab4526dc…  TASK_STATE_COMPLETED       Hoàn tiền xong.
3. Hoàn tiền lớn
   task a353363a…  TASK_STATE_INPUT_REQUIRED  Khoản 5,000,000đ vượt ngưỡng. Cần người duyệt...
4. Người duyệt đồng ý — gửi vào CÙNG task
   task a353363a…  TASK_STATE_COMPLETED       Đã được duyệt và hoàn tiền.
```

## 4e · Durable runtime

- `idempotency_demo.py`: worker chết **sau** khi gọi API, **trước** khi báo hoàn tất → retry. Không key: hoàn 2 lần.
  Có key: 1 lần. Key bị API dọn sau 24h mà retry sau 3 ngày: lại 2 lần. Ledger ghi ý định + đối soát: 1 lần.
- `langgraph_interrupt.py`: chứng minh node chứa `interrupt()` chạy lại từ đầu khi resume (thông báo gửi 2 lần),
  và bản sửa tách side effect sang node riêng (1 lần). Checkpoint lưu SQLite, "restart" bằng saver mới.

## 4f · Multi-tenant

- `handle_vs_auth.py`: tenant B đoán handle `run-0042` → bản lỗi lộ dữ liệu của tenant A; bản đúng tra theo
  `<user_id>:<handle>` với user_id lấy từ token → không thấy gì.
- `noisy_neighbour.py`: backend 4 slot; B chạy vòng lặp **vẫn dưới hạn mức rpm** mà p95 của A tăng từ ~50ms lên ~950ms
  (drill FAIL); giới hạn B ≤ 2 request đồng thời ở gateway → A về ~50ms (PASS).

---

## Lưu ý

- Code minh hoạ để dạy, không phải code production. `mini_gateway.py` và `mini_mcp_gateway.py` là mô phỏng
  đơn giản hoá, không phải gateway thật.
- Tài liệu: [MCP spec 2026-07-28 — Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) ·
  [A2A Python SDK](https://github.com/a2aproject/a2a-python)
