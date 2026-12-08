"""BẪY interrupt() CỦA LANGGRAPH — khi resume, node chạy lại TỪ ĐẦU.

Graph hoàn tiền có bước chờ người duyệt:
  - interrupt() dừng graph, checkpoint lưu vào SQLite (file refund_runs.db)
  - "Restart": mở graph + SqliteSaver MỚI từ cùng file DB (giống process mới)
  - Resume bằng Command(resume="approve") với cùng thread_id

BẢN LỖI : node approval gửi thông báo cho người duyệt RỒI mới interrupt()
          → resume chạy lại node từ đầu → thông báo gửi LẦN HAI
BẢN SỬA : tách gửi thông báo ra node riêng chạy trước approval
          → node đó đã xong, có trong checkpoint → không chạy lại

Nếu side effect là "hoàn tiền" thay vì "gửi thông báo", khách được hoàn hai lần.

Cách chạy:
    python langgraph_interrupt.py
"""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

DB = Path(__file__).parent / "refund_runs.db"
SIDE_EFFECTS: list[str] = []


class RefundState(TypedDict, total=False):
    order_id: str
    amount: int
    approved: bool


def notify_reviewer(state: RefundState) -> None:
    SIDE_EFFECTS.append("notify")
    print(f"    [side effect] gửi thông báo duyệt đơn {state['order_id']} cho người duyệt")


# ---- BẢN LỖI: side effect nằm TRƯỚC interrupt() trong cùng một node ----------
def approval_buggy(state: RefundState) -> dict:
    notify_reviewer(state)
    decision = interrupt({"order_id": state["order_id"], "amount": state["amount"]})
    return {"approved": decision == "approve"}


# ---- BẢN SỬA: side effect ở node riêng, approval chỉ còn interrupt() --------
def notify_node(state: RefundState) -> dict:
    notify_reviewer(state)
    return {}


def approval_only(state: RefundState) -> dict:
    decision = interrupt({"order_id": state["order_id"], "amount": state["amount"]})
    return {"approved": decision == "approve"}


def refund(state: RefundState) -> dict:
    if state.get("approved"):
        print(f"    [side effect] hoàn {state['amount']:,}đ cho đơn {state['order_id']}")
    return {}


def build(fixed: bool) -> StateGraph:
    g = StateGraph(RefundState)
    if fixed:
        g.add_node("notify", notify_node)
        g.add_node("approval", approval_only)
        g.add_edge(START, "notify")
        g.add_edge("notify", "approval")
    else:
        g.add_node("approval", approval_buggy)
        g.add_edge(START, "approval")
    g.add_node("refund", refund)
    g.add_edge("approval", "refund")
    g.add_edge("refund", END)
    return g


def run(fixed: bool) -> None:
    DB.unlink(missing_ok=True)
    SIDE_EFFECTS.clear()
    user_id, handle = "user-an", "refund-LX-2048"
    cfg = {"configurable": {"thread_id": f"{user_id}:{handle}"}}  # key = <user_id>:<handle> (xem 4f)

    print("  Lần chạy 1 — tới interrupt() thì dừng:")
    with SqliteSaver.from_conn_string(str(DB)) as saver:
        graph = build(fixed).compile(checkpointer=saver)
        graph.invoke({"order_id": "LX-2048", "amount": 5_000_000}, cfg)
        print(f"    graph đang chờ tại: {graph.get_state(cfg).next}")

    print("  ... process chết, khởi động lại, đọc checkpoint từ SQLite ...")
    print("  Lần chạy 2 — người duyệt gửi 'approve':")
    with SqliteSaver.from_conn_string(str(DB)) as saver:
        graph = build(fixed).compile(checkpointer=saver)
        graph.invoke(Command(resume="approve"), cfg)

    n = SIDE_EFFECTS.count("notify")
    print(f"  → thông báo đã gửi {n} lần {'(ĐÚNG)' if n == 1 else '(SAI — bị lặp)'}\n")
    DB.unlink(missing_ok=True)


if __name__ == "__main__":
    print("BẢN LỖI — side effect đặt trước interrupt():")
    run(fixed=False)
    print("BẢN SỬA — side effect tách thành node riêng:")
    run(fixed=True)
