"""AGENT CSKH gọi AGENT HOÀN TIỀN qua A2A — A2A client (a2a-sdk 1.x).

Script tự khởi động refund_agent.py, rồi:
  1. Khám phá: đọc Agent Card tại /.well-known/agent-card.json
  2. Giao task nhỏ (250.000đ)        → SUBMITTED → WORKING → COMPLETED
  3. Giao task lớn (5.000.000đ)      → ... → INPUT_REQUIRED (chờ người duyệt)
  4. Người duyệt "approve" vào CÙNG task (cùng task_id) → COMPLETED

Giống list_tools() của MCP, nhưng ở mức agent: client không biết bên kia dùng
tool gì, model gì — chỉ biết skill trong Agent Card và trạng thái của task.

Cách chạy:
    python cskh_client.py
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import get_artifact_text, get_message_text, new_text_message
from a2a.types import Role, SendMessageRequest, TaskState

HERE = Path(__file__).parent
AGENT_URL = "http://127.0.0.1:9999"


async def send(client, text: str, task_id: str | None = None, context_id: str | None = None):
    """Gửi một tin nhắn; trả về task cuối cùng mà agent bên kia báo lại."""
    msg = new_text_message(text, role=Role.ROLE_USER, task_id=task_id, context_id=context_id)
    task = None
    async for chunk in client.send_message(SendMessageRequest(message=msg)):
        if chunk.HasField("task"):
            task = chunk.task
    state = TaskState.Name(task.status.state)
    note = get_message_text(task.status.message) if task.status.HasField("message") else ""
    print(f"   task {task.id[:8]}…  {state:<26} {note}")
    for art in task.artifacts:
        print(f"   artifact: {get_artifact_text(art)}")
    return task


async def main() -> None:
    async with httpx.AsyncClient() as http:
        print("1. Agent Card (GET /.well-known/agent-card.json)")
        raw = (await http.get(f"{AGENT_URL}/.well-known/agent-card.json")).json()
        print(json.dumps({k: raw[k] for k in ("name", "version", "supportedInterfaces", "skills")},
                         ensure_ascii=False, indent=2))
        card = await A2ACardResolver(httpx_client=http, base_url=AGENT_URL).get_agent_card()

    client = await create_client(agent=card, client_config=ClientConfig(streaming=False))
    try:
        print("\n2. Hoàn tiền nhỏ")
        await send(client, "hoàn tiền LX-1024 250000")

        print("\n3. Hoàn tiền lớn")
        task = await send(client, "hoàn tiền LX-2048 5000000")

        if task.status.state == TaskState.TASK_STATE_INPUT_REQUIRED:
            print("\n4. Người duyệt đồng ý — gửi vào CÙNG task")
            await send(client, "approve", task_id=task.id, context_id=task.context_id)
    finally:
        await client.close()


def wait_until_up(url: str, timeout: float = 15) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(0.3)
    raise RuntimeError("refund_agent.py không khởi động được")


if __name__ == "__main__":
    server = subprocess.Popen([sys.executable, str(HERE / "refund_agent.py")], cwd=HERE)
    try:
        wait_until_up(f"{AGENT_URL}/.well-known/agent-card.json")
        asyncio.run(main())
    finally:
        server.terminate()
        server.wait()
