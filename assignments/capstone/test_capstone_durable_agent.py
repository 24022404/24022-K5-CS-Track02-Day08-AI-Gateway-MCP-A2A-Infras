"""Tự chấm bài tổng hợp — chạy: pytest -v  (không sửa file này).

Mỗi `with agent_process(...)` là một "process" agent: module được nạp lại (mọi biến toàn cục
trong RAM mất hết), app mới mở lại CÙNG file DB, chạy trên CÙNG cổng. Chỉ API thanh toán
(thế giới bên ngoài) là sống qua restart.
"""

import asyncio
import importlib
from contextlib import contextmanager

import pytest
from _testkit import artifact_text, connect, free_port, send, serve, state, status_text
from a2a.types import GetTaskRequest

import durable_refund_agent


class Payments:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.refunds: dict[str, dict] = {}

    def refund(self, order_id, amount, idempotency_key):
        self.calls.append({"order_id": order_id, "amount": amount, "key": idempotency_key})
        if idempotency_key not in self.refunds:
            self.refunds[idempotency_key] = {"id": f"re_{len(self.refunds) + 1}"}
        return self.refunds[idempotency_key]


@pytest.fixture
def world(tmp_path):
    return {"db": str(tmp_path / "agent.db"), "payments": Payments(), "port": free_port()}


@contextmanager
def agent_process(world):
    mod = importlib.reload(durable_refund_agent)  # process mới: RAM trắng
    with serve(lambda url: mod.build_app(url, world["db"], world["payments"]), port=world["port"]) as url:
        yield url


def talk(url, text, task=None):
    async def go():
        async with connect(url) as client:
            if task is None:
                return await send(client, text)
            return await send(client, text, task_id=task.id, context_id=task.context_id)
    return asyncio.run(go())


def get_task(url, task_id):
    async def go():
        async with connect(url) as client:
            return await client.get_task(GetTaskRequest(id=task_id))
    return asyncio.run(go())


def test_small_refund(world):
    with agent_process(world) as url:
        task = talk(url, "hoàn tiền LX-1024 250000")
    assert state(task) == "COMPLETED", status_text(task)
    assert world["payments"].calls == [{"order_id": "LX-1024", "amount": 250_000,
                                        "key": f"{task.id}:issue_refund"}]
    assert "LX-1024" in artifact_text(task)


def test_task_survives_restart(world):
    with agent_process(world) as url:
        task = talk(url, "hoàn tiền LX-2048 5000000")
        assert state(task) == "INPUT_REQUIRED"
    with agent_process(world) as url:  # agent chết rồi sống lại
        again = get_task(url, task.id)
    assert state(again) == "INPUT_REQUIRED", "Task phải còn trong task store sau restart (DatabaseTaskStore)"


def test_approve_after_restart(world):
    with agent_process(world) as url:
        task = talk(url, "hoàn tiền LX-2048 5000000")
    with agent_process(world) as url:
        done = talk(url, "approve", task)
    assert done.id == task.id
    assert state(done) == "COMPLETED", status_text(done)
    assert world["payments"].calls == [{"order_id": "LX-2048", "amount": 5_000_000,
                                        "key": f"{task.id}:issue_refund"}], \
        "Sau restart agent vẫn phải nhớ đơn nào, bao nhiêu tiền đang chờ duyệt"
    assert "5,000,000" in artifact_text(done) or "5000000" in artifact_text(done)


def test_reject_after_two_restarts(world):
    with agent_process(world) as url:
        task = talk(url, "hoàn tiền LX-4096 3000000")
    with agent_process(world):
        pass
    with agent_process(world) as url:
        done = talk(url, "reject", task)
    assert state(done) == "REJECTED"
    assert world["payments"].calls == []


def test_second_approve_is_refused_and_does_not_pay_twice(world):
    with agent_process(world) as url:
        task = talk(url, "hoàn tiền LX-2048 5000000")
        talk(url, "approve", task)
    with agent_process(world) as url:
        with pytest.raises(Exception):  # task đã COMPLETED (trạng thái cuối) → SDK từ chối
            talk(url, "approve", task)
    assert len(world["payments"].calls) == 1


def test_parallel_approvals_are_kept_apart(world):
    with agent_process(world) as url:
        t1 = talk(url, "hoàn tiền LX-1 2000000")
        t2 = talk(url, "hoàn tiền LX-2 3000000")
    with agent_process(world) as url:
        talk(url, "approve", t2)
        talk(url, "reject", t1)
    assert world["payments"].calls == [{"order_id": "LX-2", "amount": 3_000_000, "key": f"{t2.id}:issue_refund"}]
