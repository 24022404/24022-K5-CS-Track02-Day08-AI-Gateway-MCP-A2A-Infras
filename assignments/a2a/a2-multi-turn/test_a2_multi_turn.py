"""Tự chấm bài A2 — chạy: pytest -v  (không sửa file này)."""

import asyncio
import copy
import re

import pytest
from _testkit import artifact_data, cancel, connect, send, serve, state, status_text

import reschedule_agent as ra


@pytest.fixture(scope="module")
def base_url():
    with serve(ra.build_app) as url:
        yield url


@pytest.fixture(autouse=True)
def fresh_shipments():
    backup = copy.deepcopy(ra.SHIPMENTS)
    yield
    ra.SHIPMENTS.clear()
    ra.SHIPMENTS.update(backup)


def run(base_url, scenario):
    async def go():
        async with connect(base_url) as client:
            return await scenario(client)
    return asyncio.run(go())


async def reply(client, task, text):
    return await send(client, text, task_id=task.id, context_id=task.context_id)


def test_asks_for_date_then_completes(base_url):
    async def scenario(c):
        t1 = await send(c, "đổi lịch giao VD-1001")
        assert state(t1) == "INPUT_REQUIRED", status_text(t1)
        assert "YYYY-MM-DD" in status_text(t1), "Câu hỏi nên nói rõ định dạng ngày cần nhập"
        t2 = await reply(c, t1, "2026-12-20")
        assert t2.id == t1.id, "Trả lời phải nằm trong CÙNG task"
        assert state(t2) == "COMPLETED", status_text(t2)
        assert artifact_data(t2) == [{"tracking_id": "VD-1001", "old_eta": "2026-12-10", "new_eta": "2026-12-20"}]
    run(base_url, scenario)
    assert ra.SHIPMENTS["VD-1001"]["eta"] == "2026-12-20", "Cần cập nhật SHIPMENTS sau khi đổi lịch"


def test_invalid_date_asks_again(base_url):
    async def scenario(c):
        t = await send(c, "đổi lịch VD-1003")
        t = await reply(c, t, "20/12/2026")  # sai định dạng
        assert state(t) == "INPUT_REQUIRED", "Ngày sai → hỏi lại, KHÔNG kết thúc task"
        t = await reply(c, t, "2026-12-01")  # ngày trong quá khứ
        assert state(t) == "INPUT_REQUIRED"
        assert re.search(r"\b1\b", status_text(t)), "Nên báo số lần thử còn lại (còn 1 lần)"
        t = await reply(c, t, "2026-12-15")
        assert state(t) == "COMPLETED"
        assert artifact_data(t)[0]["new_eta"] == "2026-12-15"
    run(base_url, scenario)


def test_too_many_invalid_attempts_fails(base_url):
    async def scenario(c):
        t = await send(c, "đổi lịch VD-1001")
        for bad in ["mai", "2026-13-01", "2026-12-08"][: ra.MAX_ATTEMPTS]:
            t = await reply(c, t, bad)
        assert state(t) == "FAILED"
        with pytest.raises(Exception):  # task đã ở trạng thái cuối, không nhận thêm tin nhắn
            await reply(c, t, "2026-12-20")
    run(base_url, scenario)
    assert ra.SHIPMENTS["VD-1001"]["eta"] == "2026-12-10"


def test_delivered_shipment_rejected(base_url):
    t = run(base_url, lambda c: send(c, "đổi lịch giao VD-1002"))
    assert state(t) == "REJECTED"
    assert "VD-1002" in status_text(t)


def test_unknown_shipment_fails(base_url):
    t = run(base_url, lambda c: send(c, "đổi lịch giao VD-7777"))
    assert state(t) == "FAILED"


def test_cancel_waiting_task(base_url):
    async def scenario(c):
        t = await send(c, "đổi lịch VD-1003")
        assert state(t) == "INPUT_REQUIRED"
        t = await cancel(c, t.id)
        assert state(t) == "CANCELED"
        with pytest.raises(Exception):
            await reply(c, t, "2026-12-20")
    run(base_url, scenario)
    assert ra.SHIPMENTS["VD-1003"]["eta"] == "2026-12-12", "Task đã huỷ không được đổi lịch"


def test_parallel_conversations_do_not_mix(base_url):
    async def scenario(c):
        a = await send(c, "đổi lịch VD-1001")
        b = await send(c, "đổi lịch VD-1003")
        b = await reply(c, b, "2026-12-30")
        a = await reply(c, a, "2026-12-25")
        assert artifact_data(a)[0]["tracking_id"] == "VD-1001"
        assert artifact_data(a)[0]["new_eta"] == "2026-12-25"
        assert artifact_data(b)[0]["tracking_id"] == "VD-1003"
        assert artifact_data(b)[0]["new_eta"] == "2026-12-30"
    run(base_url, scenario)
