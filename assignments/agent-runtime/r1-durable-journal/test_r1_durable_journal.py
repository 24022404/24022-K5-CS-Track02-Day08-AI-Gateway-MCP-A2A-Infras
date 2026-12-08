"""Tự chấm bài R1 — chạy: pytest -v  (không sửa file này)."""

import time
from collections import Counter

import pytest

from durable import DurableRun, NonDeterminismError, order_workflow


class Services:
    """Dịch vụ bên ngoài giả lập: đếm số lần bị gọi, có thể "chết" ở một bước."""

    def __init__(self, crash_on: str | None = None) -> None:
        self.calls = Counter()
        self.crash_on = crash_on

    def _do(self, what, order_id):
        self.calls[what] += 1
        if what == self.crash_on:
            raise RuntimeError(f"crash in {what}")
        return {"what": what, "order_id": order_id, "n": self.calls[what]}

    def reserve_stock(self, order_id):
        return self._do("reserve_stock", order_id)

    def charge_card(self, order_id):
        return self._do("charge_card", order_id)

    def create_shipment(self, order_id):
        return self._do("create_shipment", order_id)


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "runs.db")


def test_first_run_executes_and_journals_every_step(db):
    svc = Services()
    out = order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    assert out["payment"] == {"what": "charge_card", "order_id": "LX-1", "n": 1}
    assert svc.calls == {"reserve_stock": 1, "charge_card": 1, "create_shipment": 1}
    assert DurableRun(db, "run-1").history() == [(0, "now"), (1, "reserve_stock"), (2, "charge_card"),
                                                 (3, "create_shipment")]


def test_resume_after_crash_does_not_repeat_finished_steps(db):
    svc = Services(crash_on="create_shipment")
    with pytest.raises(RuntimeError):
        order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    svc.crash_on = None
    out = order_workflow(DurableRun(db, "run-1"), "LX-1", svc)  # "process mới", cùng file DB
    assert svc.calls["reserve_stock"] == 1, "Bước đã xong không được chạy lại"
    assert svc.calls["charge_card"] == 1, "Trừ tiền hai lần = khách mất tiền!"
    assert svc.calls["create_shipment"] == 2, "Bước bị lỗi phải được chạy lại"
    assert out["shipment"]["n"] == 2


def test_failed_step_is_not_journaled(db):
    svc = Services(crash_on="charge_card")
    with pytest.raises(RuntimeError):
        order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    assert DurableRun(db, "run-1").history() == [(0, "now"), (1, "reserve_stock")]


def test_completed_run_is_pure_replay(db):
    svc = Services()
    first = order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    second = order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    assert second == first
    assert sum(svc.calls.values()) == 3, "Chạy lại một run đã xong không được gọi dịch vụ nào"


def test_runs_are_isolated(db):
    svc = Services()
    order_workflow(DurableRun(db, "run-A"), "LX-1", svc)
    order_workflow(DurableRun(db, "run-B"), "LX-2", svc)
    assert svc.calls["charge_card"] == 2, "run_id khác nhau phải có journal riêng"


def test_now_is_replayed_not_recomputed(db):
    svc = Services(crash_on="create_shipment")
    with pytest.raises(RuntimeError):
        order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    t1 = DurableRun(db, "run-1").step("now", time.time)  # đọc lại bước #0 từ journal
    time.sleep(0.05)
    svc.crash_on = None
    out = order_workflow(DurableRun(db, "run-1"), "LX-1", svc)
    assert out["placed_at"] == t1, "run.now() phải trả lại đúng thời điểm đã ghi, không lấy giờ mới"


def test_nondeterministic_code_is_detected(db):
    run = DurableRun(db, "run-1")
    run.step("charge_card", lambda: "paid")
    run.step("create_shipment", lambda: "shipped")
    replay = DurableRun(db, "run-1")
    with pytest.raises(NonDeterminismError):
        replay.step("create_shipment", lambda: "shipped")  # thứ tự khác journal


def test_result_is_identical_on_first_run_and_on_replay(db):
    first = DurableRun(db, "run-1").step("pair", lambda: (1, 2))
    again = DurableRun(db, "run-1").step("pair", lambda: (9, 9))
    assert first == again == [1, 2], "Lần đầu và lúc replay phải trả về cùng một giá trị (qua JSON)"
