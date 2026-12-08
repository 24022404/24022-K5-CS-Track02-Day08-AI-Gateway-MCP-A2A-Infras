"""Tự chấm bài R3 — chạy: pytest -v  (không sửa file này)."""

from contextlib import contextmanager

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from approval_graph import THRESHOLD, build_graph, thread_config


class Payments:
    """API thanh toán giả: tôn trọng idempotency key; có thể chết SAU khi đã hoàn tiền."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.refunds: dict[str, dict] = {}  # idempotency_key → giao dịch thật
        self.crash_next = False

    def refund(self, order_id, amount, idempotency_key):
        self.calls.append({"order_id": order_id, "amount": amount, "key": idempotency_key})
        if idempotency_key not in self.refunds:
            self.refunds[idempotency_key] = {"id": f"re_{len(self.refunds) + 1}", "order_id": order_id}
        if self.crash_next:
            self.crash_next = False
            raise RuntimeError("worker chết sau khi API đã hoàn tiền")
        return self.refunds[idempotency_key]


class Notifier:
    def __init__(self) -> None:
        self.sent: list[tuple] = []

    def send(self, order_id, amount):
        self.sent.append((order_id, amount))


@pytest.fixture
def world(tmp_path):
    """Thế giới bên ngoài (API, notifier) sống qua restart; process thì không."""
    return {"db": str(tmp_path / "approvals.db"), "payments": Payments(), "notifier": Notifier()}


@contextmanager
def process(world):
    """Một "process": SqliteSaver + graph mới, đọc checkpoint từ cùng file DB."""
    with SqliteSaver.from_conn_string(world["db"]) as saver:
        yield build_graph(world["payments"], world["notifier"]).compile(checkpointer=saver)


@pytest.fixture
def an():
    return thread_config("user-an", "refund-LX-2048")


def start(world, cfg, amount, order_id="LX-2048"):
    with process(world) as g:
        return g.invoke({"order_id": order_id, "amount": amount}, cfg)


def resume(world, cfg, decision):
    with process(world) as g:
        return g.invoke(Command(resume=decision), cfg)


def test_thread_config():
    assert thread_config("user-an", "refund-LX-2048") == {"configurable": {"thread_id": "user-an:refund-LX-2048"}}


def test_small_refund_needs_no_approval(world, an):
    out = start(world, an, THRESHOLD)
    assert out["status"] == "refunded"
    assert out["refund_id"] == "re_1"
    assert world["notifier"].sent == [], "Khoản nhỏ không cần báo người duyệt"
    assert len(world["payments"].calls) == 1


def test_invalid_amount_has_no_side_effects(world, an):
    out = start(world, an, 0)
    assert out["status"] == "invalid"
    assert world["notifier"].sent == [] and world["payments"].calls == []


def test_large_refund_waits_for_approval(world, an):
    start(world, an, 5_000_000)
    with process(world) as g:
        snap = g.get_state(an)
        assert snap.next == ("approval",), "Graph phải dừng ở node 'approval'"
        assert snap.tasks[0].interrupts[0].value == {"order_id": "LX-2048", "amount": 5_000_000}
    assert world["notifier"].sent == [("LX-2048", 5_000_000)]
    assert world["payments"].calls == [], "Chưa duyệt thì chưa được hoàn tiền"


def test_approve_after_restart(world, an):
    start(world, an, 5_000_000)
    out = resume(world, an, "  Approve ")  # process mới
    assert out["status"] == "refunded"
    assert len(world["notifier"].sent) == 1, "Resume chạy lại node từ đầu — thông báo không được gửi lần hai"
    assert world["payments"].calls == [{"order_id": "LX-2048", "amount": 5_000_000,
                                        "key": "user-an:refund-LX-2048:refund"}]


def test_reject_after_restart(world, an):
    start(world, an, 5_000_000)
    out = resume(world, an, "reject")
    assert out["status"] == "rejected"
    assert world["payments"].calls == []
    assert len(world["notifier"].sent) == 1


def test_users_with_same_handle_are_isolated(world, an):
    binh = thread_config("user-binh", "refund-LX-2048")
    start(world, an, 5_000_000)
    start(world, binh, 7_000_000)
    resume(world, an, "approve")
    with process(world) as g:
        assert g.get_state(binh).next == ("approval",), "Duyệt cho An không được ảnh hưởng run của Bình"
    assert [c["key"] for c in world["payments"].calls] == ["user-an:refund-LX-2048:refund"]


def test_crash_inside_refund_node_does_not_refund_twice(world, an):
    start(world, an, 5_000_000)
    world["payments"].crash_next = True
    with pytest.raises(RuntimeError):
        resume(world, an, "approve")
    with process(world) as g:  # restart, chạy tiếp từ checkpoint cuối
        out = g.invoke(None, an)
    assert out["status"] == "refunded"
    keys = [c["key"] for c in world["payments"].calls]
    assert len(keys) == 2 and keys[0] == keys[1], "Node refund chạy lại phải gửi CÙNG idempotency key"
    assert len(world["payments"].refunds) == 1, "Khách chỉ được hoàn một lần"
