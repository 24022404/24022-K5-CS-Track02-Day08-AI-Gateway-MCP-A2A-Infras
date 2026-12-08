"""Tự chấm bài A3 — chạy: pytest -v  (không sửa file này)."""

import asyncio
from contextlib import ExitStack

import pytest
from _testkit import artifact_text, free_port, serve, state

import fixture_agents
from router import AgentRouter, DuplicateSkillError, NoAgentFound


@pytest.fixture(scope="module")
def urls():
    with ExitStack() as stack:
        yield {name: stack.enter_context(serve(fixture_agents.factory(name)))
               for name in ["refund-agent", "shipping-agent", "notify-agent", "shipping-agent-v2"]}


@pytest.fixture
def registry(urls):
    """Danh sách URL hợp lệ + một URL chết (không có server)."""
    dead = f"http://127.0.0.1:{free_port()}"
    return [urls["refund-agent"], urls["shipping-agent"], urls["notify-agent"], dead], dead


def run(registry_urls, scenario):
    async def go():
        router = AgentRouter(http_timeout=2)
        try:
            await router.discover(registry_urls)
            return await scenario(router)
        finally:
            await router.close()
    return asyncio.run(go())


def test_discover_reads_cards_and_skips_dead_agent(registry):
    urls, dead = registry

    async def scenario(r):
        assert set(r.cards) == {"refund-agent", "shipping-agent", "notify-agent"}
        assert r.unreachable == [dead], "URL không phản hồi phải được ghi vào unreachable, không làm hỏng discover"
        assert r.skill_owner == {"refund.request": "refund-agent", "shipping.track": "shipping-agent",
                                 "notify.customer": "notify-agent"}
    run(urls, scenario)


def test_find_by_skill_id(registry):
    async def scenario(r):
        assert r.find("shipping.track").name == "shipping-agent"
        with pytest.raises(NoAgentFound):
            r.find("payment.capture")
    run(registry[0], scenario)


def test_find_by_tag(registry):
    async def scenario(r):
        assert [c.name for c in r.find_by_tag("shipping")] == ["notify-agent", "shipping-agent"]
        assert [c.name for c in r.find_by_tag("approval")] == ["refund-agent"]
        assert r.find_by_tag("bitcoin") == []
    run(registry[0], scenario)


def test_delegate_single_turn(registry):
    async def scenario(r):
        task = await r.delegate("shipping.track", "VD-1001")
        assert state(task) == "COMPLETED"
        assert artifact_text(task).startswith("shipping-agent:"), "Task phải được giao cho shipping-agent"
    run(registry[0], scenario)


def test_reply_goes_back_to_the_same_agent(registry):
    async def scenario(r):
        task = await r.delegate("refund.request", "hoàn tiền LX-2048 5000000")
        assert state(task) == "INPUT_REQUIRED"
        task2 = await r.reply(task, "approve")
        assert task2.id == task.id
        assert state(task2) == "COMPLETED"
        assert artifact_text(task2).startswith("refund-agent:")
    run(registry[0], scenario)


def test_reply_to_unknown_task(registry):
    async def scenario(r):
        task = await r.delegate("shipping.track", "VD-1001")
        task.id = "khong-ton-tai"
        with pytest.raises(NoAgentFound):
            await r.reply(task, "approve")
    run(registry[0], scenario)


def test_unknown_skill_does_not_call_network(registry):
    async def scenario(r):
        with pytest.raises(NoAgentFound):
            await r.delegate("payment.capture", "thu tiền")
        assert r.clients == {}, "Không có agent phù hợp thì không được tạo client"
    run(registry[0], scenario)


def test_client_is_reused_per_agent(registry):
    async def scenario(r):
        for i in range(3):
            await r.delegate("shipping.track", f"VD-100{i}")
        await r.delegate("notify.customer", "báo khách")
        assert set(r.clients) == {"shipping-agent", "notify-agent"}, "Mỗi agent chỉ một client, dùng lại"
    run(registry[0], scenario)


def test_duplicate_skill_is_rejected(urls):
    async def go():
        r = AgentRouter(http_timeout=2)
        try:
            with pytest.raises(DuplicateSkillError):
                await r.discover([urls["shipping-agent"], urls["shipping-agent-v2"]])
        finally:
            await r.close()
    asyncio.run(go())
