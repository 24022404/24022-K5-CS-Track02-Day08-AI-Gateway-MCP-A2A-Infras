"""Tiện ích dùng chung cho các file test — sinh viên KHÔNG cần sửa file này.

  serve(app_factory)     chạy một ASGI app (A2A agent) trên cổng trống, trả về base URL
  connect(base_url)      đọc Agent Card rồi tạo A2A client (async context manager)
  send(...) / cancel(…)  gửi tin nhắn / huỷ task, trả về Task cuối cùng
  state(task), status_text(task), artifact_data(task), artifact_text(task)
"""

from __future__ import annotations

import socket
import threading
import time
from contextlib import asynccontextmanager, contextmanager

import httpx
import uvicorn
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_data_parts, get_message_text, get_text_parts, new_text_message
from a2a.types import CancelTaskRequest, Role, SendMessageRequest, TaskState


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def serve(app_factory, port: int | None = None):
    """app_factory(base_url) -> ASGI app. Server chạy trong thread, tự tắt khi ra khỏi `with`."""
    port = port or free_port()
    base_url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config(app_factory(base_url), host="127.0.0.1", port=port,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started:
        if time.time() > deadline or not thread.is_alive():
            raise RuntimeError("Agent không khởi động được — xem lỗi phía trên")
        time.sleep(0.05)
    try:
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=10)


async def fetch_card(base_url: str):
    async with httpx.AsyncClient() as http:
        return await A2ACardResolver(httpx_client=http, base_url=base_url).get_agent_card()


@asynccontextmanager
async def connect(base_url: str):
    card = await fetch_card(base_url)
    client = await create_client(agent=card, client_config=ClientConfig(streaming=False))
    try:
        yield client
    finally:
        await client.close()


async def send(client, text: str, task_id: str | None = None, context_id: str | None = None):
    msg = new_text_message(text, role=Role.ROLE_USER, task_id=task_id, context_id=context_id)
    task = None
    async for chunk in client.send_message(SendMessageRequest(message=msg)):
        if chunk.HasField("task"):
            task = chunk.task
    assert task is not None, "Agent phải trả về một Task (không chỉ một Message)"
    return task


async def cancel(client, task_id: str):
    return await client.cancel_task(CancelTaskRequest(id=task_id))


def state(task) -> str:
    """'COMPLETED', 'INPUT_REQUIRED', ... (bỏ tiền tố TASK_STATE_)."""
    return TaskState.Name(task.status.state).removeprefix("TASK_STATE_")


def status_text(task) -> str:
    return get_message_text(task.status.message) if task.status.HasField("message") else ""


def artifact_data(task) -> list:
    """Mọi data part (JSON) trong các artifact của task."""
    return [d for art in task.artifacts for d in get_data_parts(art.parts)]


def artifact_text(task) -> str:
    return "\n".join(t for art in task.artifacts for t in get_text_parts(art.parts))
