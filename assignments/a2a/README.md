# Bài tập A2A — A1, A2, A3

Liên hệ slide **MCP và A2A** và **Agent Card**; code mẫu [`04-platform/4d-a2a`](../../04-platform/4d-a2a)
(`refund_agent.py` là server, `cskh_client.py` là client). Thư viện: `a2a-sdk` 1.x (A2A spec 1.0).

## Ôn nhanh

Agent bên ngoài **không thấy** tool, model hay dữ liệu bên trong agent của bạn. Họ chỉ thấy:

- **Agent Card** tại `/.well-known/agent-card.json`: tên, phiên bản, team sở hữu, endpoint, skill
- **Task**: một mã task, trạng thái của nó, tin nhắn trạng thái và các **artifact** (kết quả)

| Trạng thái | Khi nào dùng | Hàm của `TaskUpdater` |
|---|---|---|
| `WORKING` | đang xử lý | `update_status(TaskState.TASK_STATE_WORKING, …)` |
| `INPUT_REQUIRED` | cần thêm thông tin, client trả lời vào **cùng task** | `requires_input(…)` |
| `COMPLETED` | xong, kết quả nằm trong artifact | `add_artifact(…)` rồi `complete(…)` |
| `FAILED` | đúng việc của agent nhưng thực thi thất bại (không tìm thấy, lỗi hệ thống) | `failed(…)` |
| `REJECTED` | agent **không nhận** việc này (ngoài skill, vi phạm luật nghiệp vụ) | `reject(…)` |
| `CANCELED` | client huỷ task | `cancel(…)` |

`COMPLETED`, `FAILED`, `REJECTED`, `CANCELED` là trạng thái **cuối**: SDK từ chối mọi tin nhắn gửi thêm vào task đó.

---

## A1 — Agent Card & task một lượt (15 điểm)

**File:** `a1-agent-card/shipping_agent.py` · **Tự chấm:** `cd a1-agent-card && pytest -v`

Team Logistics công bố **shipping-agent** để agent CSKH tra cứu vận đơn.

### A1.1 · `make_agent_card(base_url)`

| Trường | Yêu cầu |
|---|---|
| `name` | `"shipping-agent"` |
| `description` | không rỗng |
| `version` | semver, ví dụ `"1.0.0"` |
| `provider` | `AgentProvider(organization=…, url=…)` — team sở hữu agent |
| `default_input_modes` | `["text/plain"]` |
| `default_output_modes` | có cả `"text/plain"` và `"application/json"` |
| `capabilities` | `AgentCapabilities(streaming=False)` |
| `supported_interfaces` | **một** `AgentInterface`: `protocol_binding="JSONRPC"`, `url=base_url`, `protocol_version="1.0"` |
| `skills` | skill `id="shipping.track"`, có `name`, `description`, `tags` chứa `shipping` và `tracking`, ít nhất một `examples` có mã `VD-…` |

### A1.2 · `ShippingExecutor.execute()`

| Tin nhắn | Trạng thái cuối | Kết quả |
|---|---|---|
| không có mã `VD-\d+` (vd "hoàn tiền LX-1024") | `REJECTED` | tin nhắn giải thích |
| có mã nhưng không có trong `SHIPMENTS` | `FAILED` | tin nhắn **nêu mã** không tìm thấy |
| có mã trong `SHIPMENTS` | `COMPLETED` | artifact tên `"shipment"` gồm 2 part: **data part** JSON `{tracking_id, status, location, eta}` và **text part** tóm tắt cho người đọc |

Chạy tay: `python shipping_agent.py` rồi mở `http://127.0.0.1:9101/.well-known/agent-card.json`.

**Câu hỏi thảo luận**
1. "Không tìm thấy vận đơn" là `FAILED` hay `REJECTED`? Còn "yêu cầu hoàn tiền gửi nhầm cho agent vận chuyển"? Agent gọi tới nên xử lý hai trường hợp này khác nhau thế nào?
2. Vì sao artifact cần data part JSON, không chỉ một câu văn?

---

## A2 — Task nhiều lượt & huỷ task (20 điểm)

**File:** `a2-multi-turn/reschedule_agent.py` · **Tự chấm:** `cd a2-multi-turn && pytest -v`

**reschedule-agent** đổi ngày giao hàng. Agent Card đã có sẵn; bạn làm phần hội thoại.

```
client: "đổi lịch giao VD-1001"   → INPUT_REQUIRED  "…Ngày giao mới? (YYYY-MM-DD, sau 2026-12-08)"
client: "20/12/2026"   (cùng task) → INPUT_REQUIRED  "Ngày không hợp lệ … Còn 2 lần thử."
client: "2026-12-20"   (cùng task) → COMPLETED       artifact "reschedule" {tracking_id, old_eta, new_eta}
```

| TODO | Yêu cầu |
|---|---|
| A2.1 `parse_new_date` | đúng định dạng `YYYY-MM-DD` **và** sau `TODAY` → trả `date`; ngược lại `None` |
| A2.3 lượt đầu | không có mã → `REJECTED`; không tìm thấy → `FAILED`; đã giao (`status == "delivered"`) → `REJECTED` (nêu mã); còn lại → lưu session theo `task.id`, `INPUT_REQUIRED` hỏi ngày (có chữ `YYYY-MM-DD`) |
| A2.2 lượt trả lời | ngày sai → tăng số lần sai; còn lượt → `INPUT_REQUIRED` nêu **số lần còn lại**; sai đủ `MAX_ATTEMPTS` lần → `FAILED`. Ngày đúng → cập nhật `SHIPMENTS`, artifact `"reschedule"`, `COMPLETED` |
| A2.4 `cancel` | dọn session, chuyển task sang `CANCELED` |

Nhiều cuộc hội thoại chạy song song không được lẫn nhau — test mở 2 task rồi trả lời xen kẽ.
Task kết thúc (xong, lỗi, huỷ) thì xoá session của nó.

**Câu hỏi thảo luận**
1. Session đang nằm trong RAM của executor. Chuyện gì xảy ra khi agent restart, hoặc chạy 2 replica sau load balancer? (Bài C giải quyết một nửa vấn đề này.)
2. Vì sao "nhập sai ngày" để task ở `INPUT_REQUIRED` thay vì `FAILED` ngay?

---

## A3 — Router khám phá & giao việc (15 điểm)

**File:** `a3-router/router.py` · **Tự chấm:** `cd a3-router && pytest -v`

Agent CSKH không nên hard-code URL của từng agent. Router đọc Agent Card của các agent trong công ty
(danh sách URL lấy từ registry), lập chỉ mục **skill → agent**, rồi giao việc theo skill.
Test tự khởi động các agent trong `fixture_agents.py` (refund-agent, shipping-agent, notify-agent…).

| TODO | Hàm | Yêu cầu |
|---|---|---|
| A3.1 | `discover(base_urls)` | đọc card từng URL, điền `cards` và `skill_owner`. URL lỗi → ghi vào `unreachable`, **đi tiếp**. Hai agent khác tên cùng skill id → `DuplicateSkillError` |
| A3.2 | `find(skill_id)` | card của agent sở hữu skill; không có → `NoAgentFound` |
| A3.3 | `find_by_tag(tag)` | mọi agent có skill mang tag đó, **sắp theo tên**; không có → `[]` |
| A3.4 | `_client_for(name)` | tạo A2A client lần đầu, các lần sau **dùng lại** (`self.clients`) |
| A3.5 | `delegate(skill_id, text)` | tìm agent, gửi tin, **ghi nhớ** task thuộc agent nào (`self.task_owner`). Không có agent → `NoAgentFound`, không tạo client |
| A3.6 | `reply(task, text)` | gửi lượt trả lời vào **cùng task, đúng agent** (task affinity); task lạ → `NoAgentFound` |

Ví dụ dùng:

```python
router = AgentRouter()
await router.discover(["http://127.0.0.1:9201", "http://127.0.0.1:9202"])
task = await router.delegate("refund.request", "hoàn tiền LX-2048 5000000")   # INPUT_REQUIRED
task = await router.reply(task, "approve")                                    # COMPLETED
await router.close()
```

Chạy agent mẫu bằng tay: `python fixture_agents.py refund-agent 9201`.

**Câu hỏi thảo luận**
1. Trong production, danh sách URL của registry nằm ở đâu, ai được đăng ký agent vào đó? Liên hệ với admission gate của MCP gateway (4b).
2. Nếu hai agent cùng cung cấp `shipping.track` (v1 và v2), router nên chọn thế nào thay vì báo lỗi?
3. Vì sao `reply` phải đi theo `task_owner` mà không tìm lại theo skill?
