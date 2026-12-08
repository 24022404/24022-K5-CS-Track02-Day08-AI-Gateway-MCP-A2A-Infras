# Bài tổng hợp (cộng 20 điểm) — Agent hoàn tiền A2A sống qua restart

**File:** `durable_refund_agent.py` · **Tự chấm:** `pytest -v` (trong thư mục này)

Nên làm sau A2 và R2.

## Bối cảnh

Agent hoàn tiền của demo [`04-platform/4d-a2a/refund_agent.py`](../../04-platform/4d-a2a/refund_agent.py)
chạy tốt — cho tới khi process bị restart (deploy, autoscale, OOM) trong lúc một khoản lớn đang chờ duyệt:

1. `InMemoryTaskStore` mất sạch → người duyệt gửi `approve` vào task cũ: **TaskNotFoundError**
2. `PENDING` (dict trong RAM) mất → kể cả còn task, agent cũng quên đơn nào, bao nhiêu tiền
3. `issue_refund` không có idempotency key → nếu bước hoàn tiền bị chạy lại, khách được hoàn hai lần

Code nghiệp vụ trong `durable_refund_agent.py` đã có sẵn. Việc của bạn là làm nó **bền**:

| TODO | Yêu cầu |
|---|---|
| C1 `open_task_store(db_path)` | `DatabaseTaskStore` trên SQLite: `create_async_engine(f"sqlite+aiosqlite:///{db_path}")`, trả `(store, engine)` |
| C2 `PendingApprovals` | bảng `pending_approvals(task_id, order_id, amount)` trong cùng file DB; `add`, `get`, `remove` |
| C3 `_issue_refund` | `payments.refund(order_id, amount, idempotency_key=f"{task_id}:issue_refund")` |

## Test kiểm tra gì

Mỗi `with agent_process(world)` trong test là **một process agent**: module được nạp lại (mọi biến toàn cục mất),
app mới mở lại **cùng file DB** trên **cùng cổng**. Chỉ API thanh toán (thế giới bên ngoài) sống qua restart.

| Test | Kịch bản |
|---|---|
| `test_small_refund` | khoản nhỏ hoàn ngay, đúng idempotency key |
| `test_task_survives_restart` | restart xong, `get_task` vẫn thấy task đang `INPUT_REQUIRED` |
| `test_approve_after_restart` | gửi yêu cầu → restart → `approve` → `COMPLETED`, hoàn đúng đơn, đúng tiền, một lần |
| `test_reject_after_two_restarts` | restart hai lần rồi `reject` → `REJECTED`, không hoàn |
| `test_second_approve_is_refused_and_does_not_pay_twice` | `approve` lần hai sau restart bị SDK từ chối, không hoàn thêm |
| `test_parallel_approvals_are_kept_apart` | hai khoản chờ duyệt song song, duyệt một, từ chối một |

Chạy tay: `python durable_refund_agent.py` (cổng 9301, DB `refund_agent.db`), tắt bằng Ctrl+C rồi chạy lại —
file DB vẫn còn (đã có trong `.gitignore`).

## Câu hỏi thảo luận

1. Sau bài này agent đã sống qua restart. Nó đã chạy được **2 replica** sau load balancer chưa? Còn thiếu gì?
2. Trạng thái chờ duyệt đang nằm ở hai nơi (task store của A2A và bảng `pending_approvals`). Có cách nào chỉ dùng một nơi? Đánh đổi là gì?
3. Nếu bên trong agent là một graph LangGraph (R3), bạn nối `task_id` của A2A với `thread_id` của LangGraph thế nào?
