"""Tự chấm bài A1 — chạy: pytest -v  (không sửa file này)."""

import asyncio
import re

import httpx
import pytest
from _testkit import artifact_data, artifact_text, connect, send, serve, state, status_text

import shipping_agent as sa


@pytest.fixture(scope="module")
def base_url():
    with serve(sa.build_app) as url:
        yield url


@pytest.fixture(scope="module")
def card_json(base_url):
    return httpx.get(f"{base_url}/.well-known/agent-card.json").json()


def ask(base_url, text):
    async def go():
        async with connect(base_url) as client:
            return await send(client, text)
    return asyncio.run(go())


# ---- 1. Agent Card --------------------------------------------------------------------
def test_card_identity(card_json):
    assert card_json["name"] == "shipping-agent"
    assert card_json.get("description"), "Card cần description"
    assert re.fullmatch(r"\d+\.\d+\.\d+", card_json.get("version", "")), "version phải theo semver, vd 1.0.0"
    assert card_json.get("provider", {}).get("organization"), "Card cần provider.organization (team sở hữu agent)"


def test_card_interface_points_to_server(card_json, base_url):
    ifaces = card_json.get("supportedInterfaces", [])
    assert len(ifaces) == 1
    assert ifaces[0]["protocolBinding"] == "JSONRPC"
    assert ifaces[0]["url"] == base_url, "URL trong card phải là base_url được truyền vào make_agent_card"
    assert ifaces[0].get("protocolVersion") == "1.0"


def test_card_modes(card_json):
    assert card_json.get("defaultInputModes") == ["text/plain"]
    assert {"text/plain", "application/json"} <= set(card_json.get("defaultOutputModes", []))


def test_card_skill(card_json):
    skills = {s["id"]: s for s in card_json.get("skills", [])}
    assert "shipping.track" in skills, "Thiếu skill shipping.track"
    s = skills["shipping.track"]
    assert s.get("name") and s.get("description")
    assert {"shipping", "tracking"} <= set(s.get("tags", []))
    assert any("VD-" in e for e in s.get("examples", [])), "Cần ít nhất một example có mã vận đơn"


# ---- 2. Task một lượt ---------------------------------------------------------------
def test_track_known_shipment(base_url):
    task = ask(base_url, "tra cứu vận đơn VD-1001 giúp mình")
    assert state(task) == "COMPLETED", status_text(task)
    assert any(a.name == "shipment" for a in task.artifacts), "Artifact phải tên 'shipment'"
    data = artifact_data(task)
    assert data, "Artifact cần một data part (JSON) để agent khác đọc được bằng máy"
    assert data[0] == {"tracking_id": "VD-1001", **sa.SHIPMENTS["VD-1001"]}
    assert "VD-1001" in artifact_text(task), "Artifact cần thêm một text part tóm tắt cho người đọc"


def test_unknown_shipment_fails(base_url):
    task = ask(base_url, "VD-9999 đang ở đâu?")
    assert state(task) == "FAILED"
    assert "VD-9999" in status_text(task), "Thông báo lỗi nên nêu mã vận đơn không tìm thấy"
    assert not task.artifacts


def test_out_of_scope_rejected(base_url):
    task = ask(base_url, "hoàn tiền đơn LX-1024 giúp mình")
    assert state(task) == "REJECTED", "Yêu cầu ngoài skill → REJECTED (khác với FAILED)"
    assert status_text(task), "Nên giải thích vì sao từ chối"


def test_each_request_is_a_new_task(base_url):
    t1 = ask(base_url, "VD-1002")
    t2 = ask(base_url, "VD-1003")
    assert t1.id != t2.id
    assert state(t1) == state(t2) == "COMPLETED"
