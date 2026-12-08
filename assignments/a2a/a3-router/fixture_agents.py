"""Các agent "của team khác" dùng để test bài A3 — KHÔNG cần sửa file này.

  refund-agent        skill refund.request    (tags refund, approval)   khoản > 1 triệu cần "approve"
  shipping-agent      skill shipping.track    (tags shipping, tracking)
  notify-agent        skill notify.customer   (tags notification, shipping)
  shipping-agent-v2   skill shipping.track    — TRÙNG skill id với shipping-agent (dùng cho test lỗi)

Chạy riêng một agent để thử router bằng tay:
    python fixture_agents.py refund-agent 9201
"""

from __future__ import annotations

import re
import sys

import uvicorn
from a2a.helpers import get_message_text, new_task_from_user_message, new_text_message, new_text_part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from starlette.applications import Starlette


class _Executor(AgentExecutor):
    def __init__(self, name: str) -> None:
        self.name = name
        self.pending: set[str] = set()

    async def execute(self, context, event_queue) -> None:
        text = get_message_text(context.message)
        task = context.current_task
        if task is None:
            task = new_task_from_user_message(context.message)
            await event_queue.enqueue_event(task)
        up = TaskUpdater(event_queue=event_queue, task_id=task.id, context_id=task.context_id)

        def msg(t):
            return new_text_message(t, context_id=task.context_id, task_id=task.id)

        async def done(result: str):
            await up.add_artifact(parts=[new_text_part(text=f"{self.name}: {result}")])
            await up.complete(message=msg("xong"))

        if task.id in self.pending:  # lượt trả lời
            self.pending.discard(task.id)
            if text.strip().lower() == "approve":
                await done("đã hoàn tiền sau khi được duyệt")
            else:
                await up.reject(message=msg("người duyệt từ chối"))
            return
        if self.name == "refund-agent":
            numbers = re.findall(r"\d+", text.replace(".", ""))
            amount = int(numbers[-1]) if numbers else 0  # số cuối cùng là số tiền
            if amount > 1_000_000:
                self.pending.add(task.id)
                await up.requires_input(message=msg("cần người duyệt: gửi 'approve' hoặc 'reject'"))
                return
        await done(f"đã xử lý '{text}'")

    async def cancel(self, context, event_queue) -> None:
        raise NotImplementedError


AGENTS = {
    "refund-agent": [("refund.request", ["refund", "approval"])],
    "shipping-agent": [("shipping.track", ["shipping", "tracking"])],
    "notify-agent": [("notify.customer", ["notification", "shipping"])],
    "shipping-agent-v2": [("shipping.track", ["shipping", "tracking"])],
}


def build_app(name: str, base_url: str) -> Starlette:
    card = AgentCard(
        name=name, description=f"Agent thử nghiệm {name}", version="1.0.0",
        default_input_modes=["text/plain"], default_output_modes=["text/plain"],
        capabilities=AgentCapabilities(streaming=False),
        supported_interfaces=[AgentInterface(protocol_binding="JSONRPC", url=base_url, protocol_version="1.0")],
        skills=[AgentSkill(id=sid, name=sid, description=sid, tags=tags) for sid, tags in AGENTS[name]],
    )
    handler = DefaultRequestHandler(agent_executor=_Executor(name), task_store=InMemoryTaskStore(), agent_card=card)
    return Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")])


def factory(name: str):
    return lambda base_url: build_app(name, base_url)


if __name__ == "__main__":
    name, port = sys.argv[1], int(sys.argv[2])
    uvicorn.run(build_app(name, f"http://127.0.0.1:{port}"), host="127.0.0.1", port=port, log_level="warning")
