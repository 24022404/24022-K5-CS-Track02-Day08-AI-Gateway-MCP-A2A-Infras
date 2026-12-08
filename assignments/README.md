# Bài tập — A2A & Agent Runtime

Bài tập cho **Phần 4 — AI Gateway, A2A & Agent Runtime**. Code mẫu để tham khảo:
[`04-platform/4d-a2a`](../04-platform/4d-a2a) (A2A) và [`04-platform/4e-durable-runtime`](../04-platform/4e-durable-runtime) (durable execution).

- 6 bài chính (100 điểm) + 1 bài tổng hợp (20 điểm cộng)
- Mỗi bài có **code khởi đầu với các chỗ `TODO`** và **test tự chấm**
- Không cần API key, không cần server ngoài. Test tự khởi động agent trên cổng trống rồi tự tắt.

## Cài đặt

```bash
# từ thư mục gốc repo, trong venv đã dùng cho 01–04
pip install -r assignments/requirements.txt
```

## Cấu trúc

```
assignments/
├── README.md                    ← bạn đang đọc
├── requirements.txt
├── grade.py                     ← chấm cả bộ: python grade.py
├── pytest.ini, _testkit.py      ← cấu hình + tiện ích cho test (không sửa)
│
├── a2a/                         ← đề bài chi tiết: a2a/README.md
│   ├── a1-agent-card/           A1  Agent Card & task một lượt        shipping_agent.py
│   ├── a2-multi-turn/           A2  Task nhiều lượt & huỷ task         reschedule_agent.py
│   └── a3-router/               A3  Router khám phá & giao việc        router.py
│
├── agent-runtime/               ← đề bài chi tiết: agent-runtime/README.md
│   ├── r1-durable-journal/      R1  Tự viết durable execution         durable.py
│   ├── r2-idempotency-ledger/   R2  Idempotency ledger & đối soát     ledger.py
│   └── r3-langgraph-approval/   R3  LangGraph duyệt qua restart       approval_graph.py
│
└── capstone/                    ← đề bài: capstone/README.md
                                 C   Agent A2A sống qua restart        durable_refund_agent.py
```

## Cách làm

1. Đọc đề trong README của phần (`a2a/README.md`, `agent-runtime/README.md`, `capstone/README.md`)
   và docstring đầu file cần sửa.
2. Điền các chỗ `TODO` (mỗi `TODO` đang `raise NotImplementedError`).
3. Tự chấm **từng bài** trong thư mục của bài đó:

   ```bash
   cd assignments/a2a/a1-agent-card
   pytest -v
   ```

4. Chấm **cả bộ**:

   ```bash
   cd assignments
   python grade.py            # hoặc: python grade.py A1 R2
   ```

   ```
     A1  Agent Card & task một lượt                    8/8  test    15.0 / 15
     A2  Task nhiều lượt & huỷ task                    7/7  test    20.0 / 20
     ...
     Điểm chính: 100.0 / 100        Điểm cộng (bài tổng hợp): 20.0 / 20
   ```

Hai nhóm A (A2A) và R (Runtime) độc lập nhau, làm nhóm nào trước cũng được.
Trong mỗi nhóm nên làm theo thứ tự 1 → 2 → 3. Bài tổng hợp C dùng ý tưởng của A2 và R2.

## Điểm

| Bài | Nội dung | Test | Điểm |
|---|---|---|---|
| A1 | Agent Card, trạng thái COMPLETED / FAILED / REJECTED, artifact JSON | 8 | 15 |
| A2 | INPUT_REQUIRED, trả lời vào cùng task, hỏi lại khi sai, CANCELED | 7 | 20 |
| A3 | Khám phá qua Agent Card, chỉ mục skill → agent, task affinity | 9 | 15 |
| R1 | Journal từng bước, replay sau crash, phát hiện code không tất định | 8 | 15 |
| R2 | Ghi ý định trước side effect, đối soát, key trùng payload khác | 8 | 15 |
| R3 | interrupt() + SqliteSaver, side effect đúng một lần qua restart | 8 | 20 |
| **C** | **Cộng thêm:** DatabaseTaskStore + trạng thái chờ duyệt bền + key tất định | 6 | +20 |

Điểm mỗi bài = điểm tối đa × số test pass / tổng số test.

## Quy tắc

- Chỉ sửa **file có `TODO`** (cột cuối của cây thư mục ở trên). Được thêm hàm, lớp phụ, import thư viện chuẩn.
- **Không sửa** `test_*.py`, `_testkit.py`, `fixture_agents.py`, `pytest.ini`, `grade.py`
- Mỗi README phần có mục **Câu hỏi thảo luận** — chuẩn bị để trả lời trong buổi chữa bài.

## Nộp bài

Đẩy code lên repo GitHub của bạn, gửi link kèm kết quả `python grade.py`.
