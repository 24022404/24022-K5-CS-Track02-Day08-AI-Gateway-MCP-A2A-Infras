"""AGENT HOÀN TIỀN của team Tài chính — một A2A server (a2a-sdk 1.x, A2A spec 1.0).

Agent khác (agent CSKH) không thấy tool, model hay code bên trong agent này.
Họ chỉ thấy:
  - Agent Card tại /.well-known/agent-card.json  → tên, skill, endpoint
  - Một task ID và các trạng thái của task

Luật nghiệp vụ minh hoạ:
  - Hoàn tiền ≤ 1.000.000đ  → làm ngay → TASK_STATE_COMPLETED
  - Lớn hơn                 → cần người duyệt → TASK_STATE_INPUT_REQUIRED
      gửi tiếp "approve" vào cùng task → COMPLETED,  "reject" → REJECTED

Agent này cố tình KHÔNG gọi LLM để demo chạy được không cần API key.
Trong thực tế, bên trong execute() là một agent thật (ADK, LangGraph...) và
issue_refund là một MCP tool (xem 4b, 4c).

Cách chạy:
    python refund_agent.py            # http://127.0.0.1:9999
    (hoặc chạy cskh_client.py — script tự khởi động agent này)
"""

from __future__ import annotations

import re

import uvicorn
from a2a.helpers import get_message_text, new_task_from_user_message, new_text_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, TaskState
from starlette.applications import Starlette

URL = "http://127.0.0.1:9999"
APPROVAL_THRESHOLD = 1_000_000

AGENT_CARD = AgentCard(
    name="refund-agent",
    description="Xử lý yêu cầu hoàn tiền của team Tài chính",
    version="1.2.0",
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
    capabilities=AgentCapabilities(streaming=False),
    supported_interfaces=[AgentInterface(protocol_binding="JSONRPC", url=URL, protocol_version="1.0")],
    skills=[
        AgentSkill(
            id="refund.request",
            name="Tạo yêu cầu hoàn tiền",
            description="Hoàn tiền cho một đơn hàng; khoản lớn cần người duyệt",
            tags=["refund", "approval"],
            examples=["hoàn tiền LX-1024 250000"],
        )
    ],
)

PENDING: dict[str, tuple[str, int]] = {}  # task_id → (mã đơn, số tiền) đang chờ duyệt


def issue_refund(order_id: str, amount: int) -> str:
    # Chỗ này trong thực tế là MCP tool refunds.issue_refund (có idempotency key — xem 4e)
    return f"Đã hoàn {amount:,}đ cho đơn {order_id}"


class RefundExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        text = get_message_text(context.message).strip()
        task = context.current_task
        if task is None:  # tin nhắn đầu tiên → tạo task mới (SUBMITTED)
            task = new_task_from_user_message(context.message)
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue=event_queue, task_id=task.id, context_id=task.context_id)

        def reply(msg: str):
            return new_text_message(msg, context_id=task.context_id, task_id=task.id)

        # Tin nhắn tiếp theo cho một task đang chờ duyệt
        if task.id in PENDING:
            order_id, amount = PENDING.pop(task.id)
            if text.lower() == "approve":
                result = issue_refund(order_id, amount)
                await updater.add_artifact(parts=[new_text_part(text=result, media_type="text/plain")])
                await updater.complete(message=reply("Đã được duyệt và hoàn tiền."))
            else:
                await updater.reject(message=reply("Người duyệt từ chối yêu cầu hoàn tiền."))
            return

        await updater.update_status(TaskState.TASK_STATE_WORKING, message=reply("Đang kiểm tra yêu cầu..."))
        m = re.search(r"(LX-\d+)\D+(\d[\d.,]*)", text)
        if not m:
            await updater.failed(message=reply("Không đọc được mã đơn và số tiền."))
            return
        order_id, amount = m.group(1), int(re.sub(r"[.,]", "", m.group(2)))

        if amount <= APPROVAL_THRESHOLD:
            result = issue_refund(order_id, amount)
            await updater.add_artifact(parts=[new_text_part(text=result, media_type="text/plain")])
            await updater.complete(message=reply("Hoàn tiền xong."))
        else:
            PENDING[task.id] = (order_id, amount)
            await updater.requires_input(
                message=reply(f"Khoản {amount:,}đ vượt ngưỡng. Cần người duyệt: gửi 'approve' hoặc 'reject'.")
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("Demo không hỗ trợ huỷ task")


def build_app() -> Starlette:
    handler = DefaultRequestHandler(
        agent_executor=RefundExecutor(),
        task_store=InMemoryTaskStore(),  # production: DatabaseTaskStore để task sống qua restart
        agent_card=AGENT_CARD,
    )
    routes = [*create_agent_card_routes(AGENT_CARD), *create_jsonrpc_routes(handler, "/")]
    return Starlette(routes=routes)


if __name__ == "__main__":
    uvicorn.run(build_app(), host="127.0.0.1", port=9999, log_level="warning")
