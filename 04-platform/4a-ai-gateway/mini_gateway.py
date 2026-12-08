"""MINI AI GATEWAY — mô phỏng 5 việc một AI gateway làm với mỗi request.

Không cần API key, không cần gateway thật: model là hàm giả, đồng hồ là đồng hồ giả
(mỗi request cách nhau 1 giây). Mục tiêu là NHÌN THẤY điều gateway làm:

  1. Xác thực virtual key   → biết request thuộc team nào, được gọi model nào
  2. Kiểm tra rpm, budget    → chặn TRƯỚC khi tốn tiền
  3. Router chọn deployment  → đếm lỗi, cách ly (cooldown), fallback sang model dự phòng
  4. Gọi model
  5. Ghi sổ                  → chi phí, deployment đã dùng, theo từng team

Tên tham số giống cấu hình router trên slide: allowed_fails, cooldown_time, fallbacks.
Đây là bản ĐƠN GIẢN HOÁ để dạy: gateway thật đếm lỗi theo cửa sổ thời gian,
có retry, nhiều chiến lược routing.

Cách chạy:
    python mini_gateway.py
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def tick(self, seconds: float = 1.0) -> None:
        self.now += seconds


@dataclass
class VirtualKey:
    key: str
    team: str
    models: set[str]  # model group được phép gọi
    rpm_limit: int  # số request tối đa mỗi phút
    max_budget: float  # USD
    spend: float = 0.0
    recent_calls: list[float] = field(default_factory=list)


@dataclass
class Deployment:
    name: str  # backend thật: gemini-2.5-flash, qwen3-1.7b ...
    model_group: str  # tên app gọi: chat-main, chat-backup
    cost_per_call: float
    alive: bool = True  # False = backend đang chết
    fails: int = 0
    cooldown_until: float = 0.0


class GatewayError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class MiniGateway:
    def __init__(self, keys, deployments, fallbacks, clock, allowed_fails=3, cooldown_time=5.0):
        self.keys = {k.key: k for k in keys}
        self.deployments = deployments
        self.fallbacks = fallbacks
        self.clock = clock
        self.allowed_fails = allowed_fails
        self.cooldown_time = cooldown_time
        self.ledger: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    # ---- điểm vào duy nhất: giống POST /v1/chat/completions -------------
    def chat(self, api_key: str, model: str, prompt: str) -> str:
        vk = self._authenticate(api_key)  # 1
        self._check_limits(vk, model)  # 2
        dep, answer = self._route_and_call(model, prompt)  # 3 + 4
        self._record(vk, dep)  # 5
        return f"{answer}  [{dep.name}]"

    # 1. Xác thực -----------------------------------------------------------
    def _authenticate(self, api_key: str) -> VirtualKey:
        vk = self.keys.get(api_key)
        if vk is None:
            raise GatewayError(401, "virtual key không hợp lệ")
        return vk

    # 2. Giới hạn theo key ---------------------------------------------------
    def _check_limits(self, vk: VirtualKey, model: str) -> None:
        if model not in vk.models:
            raise GatewayError(403, f"{vk.team} không được gọi model '{model}'")
        vk.recent_calls = [t for t in vk.recent_calls if t > self.clock.now - 60]
        if len(vk.recent_calls) >= vk.rpm_limit:
            raise GatewayError(429, f"{vk.team} vượt {vk.rpm_limit} request/phút")
        if vk.spend >= vk.max_budget:
            raise GatewayError(429, f"{vk.team} đã dùng hết budget ${vk.max_budget}")
        vk.recent_calls.append(self.clock.now)

    # 3 + 4. Router: thử model group chính, rồi tới fallback -----------------
    def _route_and_call(self, model: str, prompt: str) -> tuple[Deployment, str]:
        for group in [model, *self.fallbacks.get(model, [])]:
            for dep in (d for d in self.deployments if d.model_group == group):
                if dep.cooldown_until > self.clock.now:
                    log(f"bỏ qua {dep.name} (đang cooldown tới t={dep.cooldown_until:.0f}s)")
                    continue
                if dep.alive:
                    dep.fails = 0
                    if group != model:
                        log(f"fallback {model} → {group}")
                    return dep, f"trả lời cho '{prompt}'"
                dep.fails += 1
                log(f"{dep.name} lỗi ({dep.fails}/{self.allowed_fails})")
                if dep.fails >= self.allowed_fails:
                    dep.cooldown_until = self.clock.now + self.cooldown_time
                    dep.fails = 0
                    log(f"cách ly {dep.name} trong {self.cooldown_time:.0f}s")
        raise GatewayError(503, "không còn deployment nào khả dụng")

    # 5. Ghi sổ ---------------------------------------------------------------
    def _record(self, vk: VirtualKey, dep: Deployment) -> None:
        vk.spend += dep.cost_per_call
        self.ledger[vk.team][dep.name] += 1


def log(msg: str) -> None:
    print(f"      · {msg}")


def call(gw: MiniGateway, clock: FakeClock, key: str, model: str, prompt: str) -> None:
    clock.tick()
    team = gw.keys[key].team if key in gw.keys else "?"
    print(f"t={clock.now:>3.0f}s  {team:<12} → {model}")
    try:
        print(f"      ✓ {gw.chat(key, model, prompt)}")
    except GatewayError as e:
        print(f"      ✗ {e.status}: {e}")


def main() -> None:
    clock = FakeClock()
    gemini = Deployment("gemini-2.5-flash", "chat-main", cost_per_call=0.004)
    qwen = Deployment("qwen3-1.7b (llama.cpp)", "chat-backup", cost_per_call=0.0005)
    gw = MiniGateway(
        keys=[
            VirtualKey("sk-cskh", "team-cskh", {"chat-main", "chat-backup"}, rpm_limit=30, max_budget=1.0),
            VirtualKey("sk-baocao", "team-baocao", {"chat-backup"}, rpm_limit=2, max_budget=1.0),
            VirtualKey("sk-intern", "team-intern", {"chat-backup"}, rpm_limit=30, max_budget=0.0005),
        ],
        deployments=[gemini, qwen],
        fallbacks={"chat-main": ["chat-backup"]},
        clock=clock,
        allowed_fails=3,
        cooldown_time=5,
    )

    print("=== 1. Bình thường ===")
    call(gw, clock, "sk-cskh", "chat-main", "đơn LX-1024 ở đâu?")

    print("\n=== 2. Backend chính chết → đếm lỗi, cách ly, fallback ===")
    gemini.alive = False
    for _ in range(5):
        call(gw, clock, "sk-cskh", "chat-main", "hoàn tiền được không?")

    print("\n=== 3. Backend sống lại; hết cooldown, router thử lại backend chính ===")
    gemini.alive = True
    clock.tick(2)  # 2 giây không có request
    for _ in range(2):
        call(gw, clock, "sk-cskh", "chat-main", "cảm ơn")

    print("\n=== 4. Giới hạn theo key: model, rpm, budget ===")
    call(gw, clock, "sk-baocao", "chat-main", "báo cáo tháng 11")  # không được gọi chat-main
    for _ in range(3):
        call(gw, clock, "sk-baocao", "chat-backup", "báo cáo tháng 11")  # rpm_limit = 2
    for _ in range(2):
        call(gw, clock, "sk-intern", "chat-backup", "thử prompt")  # budget rất nhỏ
    call(gw, clock, "sk-hacker", "chat-main", "xin chào")  # key không tồn tại

    print("\n=== 5. Sổ chi phí theo team ===")
    for vk in gw.keys.values():
        used = ", ".join(f"{d}: {n}" for d, n in gw.ledger[vk.team].items()) or "—"
        print(f"  {vk.team:<12} spend=${vk.spend:.4f}   {used}")


if __name__ == "__main__":
    main()
