"""NOISY NEIGHBOUR — rate limit ở gateway không chia slot của backend.

Mô phỏng (thời gian được thu nhỏ):
  - Backend llama.cpp có 4 slot song song (giống `llama-server --parallel 4`).
  - Tenant A gửi request ngắn, thưa thớt.
  - Tenant B chạy vòng lặp: 4 luồng, mỗi request sinh câu trả lời dài (1 giây).
    B chỉ ~240 request/phút — VẪN TRONG HẠN MỨC rpm 300 của key B ở gateway.

Ba lần đo latency của tenant A:
  1. A chạy một mình                         → baseline
  2. B chạy vòng lặp, gateway chỉ có rpm      → A phải xếp hàng chờ slot
  3. Gateway giới hạn B tối đa 2 request đồng thời → A có slot, latency về gần baseline

Drill trong lab: assert p95 của A không tăng quá NGƯỠNG ghi rõ (ở đây 3× baseline).

Cách chạy:
    python noisy_neighbour.py        # khoảng 10 giây
"""

from __future__ import annotations

import asyncio
import statistics
import time

SLOTS = 4  # llama-server --parallel 4
A_DURATION, B_DURATION = 0.05, 1.0  # giây
B_WORKERS = 4
B_RPM_LIMIT = 300  # hạn mức rpm của key B ở gateway
THRESHOLD = 3.0  # p95 của A không được vượt 3× baseline


class Backend:
    def __init__(self) -> None:
        self.slots = asyncio.Semaphore(SLOTS)

    async def generate(self, seconds: float) -> None:
        async with self.slots:  # không có slot trống → xếp hàng
            await asyncio.sleep(seconds)


class Gateway:
    def __init__(self, backend: Backend, max_concurrency: dict[str, int] | None = None) -> None:
        self.backend = backend
        self.limits = {t: asyncio.Semaphore(n) for t, n in (max_concurrency or {}).items()}
        self.count: dict[str, int] = {}

    async def request(self, tenant: str, seconds: float) -> float:
        t0 = time.perf_counter()
        sem = self.limits.get(tenant)
        if sem:
            async with sem:
                await self.backend.generate(seconds)
        else:
            await self.backend.generate(seconds)
        self.count[tenant] = self.count.get(tenant, 0) + 1  # request đã hoàn tất
        return time.perf_counter() - t0


async def measure(with_b: bool, b_cap: int | None = None) -> tuple[float, float, float]:
    gw = Gateway(Backend(), {"B": b_cap} if b_cap else None)
    stop = asyncio.Event()

    async def tenant_b_loop() -> None:
        while not stop.is_set():
            await gw.request("B", B_DURATION)

    b_tasks = [asyncio.create_task(tenant_b_loop()) for _ in range(B_WORKERS)] if with_b else []
    await asyncio.sleep(0.2)  # để B chiếm slot trước
    started = time.perf_counter()
    latencies = []
    for _ in range(20):
        latencies.append(await gw.request("A", A_DURATION))
        await asyncio.sleep(0.1)
    elapsed = time.perf_counter() - started
    b_done = gw.count.get("B", 0)
    stop.set()
    await asyncio.gather(*b_tasks)
    b_rpm = b_done / elapsed * 60 if with_b else 0
    p95 = statistics.quantiles(latencies, n=20)[-1]
    return statistics.median(latencies), p95, b_rpm


async def main() -> None:
    print(f"Backend {SLOTS} slot · B: {B_WORKERS} luồng, mỗi request {B_DURATION}s · hạn mức key B: {B_RPM_LIMIT} rpm\n")
    print(f"  {'Kịch bản':<44}{'A p50':>8}{'A p95':>8}{'B rpm':>8}   Drill")
    _, base, _ = await measure(with_b=False)
    for name, with_b, cap in [
        ("1. A chạy một mình", False, None),
        ("2. B chạy vòng lặp, gateway chỉ giới hạn rpm", True, None),
        ("3. Gateway giới hạn B ≤ 2 request đồng thời", True, 2),
    ]:
        p50, p95, b_rpm = await measure(with_b, cap)
        verdict = "PASS" if p95 <= THRESHOLD * base else f"FAIL (> {THRESHOLD:.0f}× baseline)"
        rpm = f"{b_rpm:.0f}" if with_b else "—"
        print(f"  {name:<44}{p50 * 1000:>6.0f}ms{p95 * 1000:>6.0f}ms{rpm:>8}   {verdict}")
    print(f"\nKịch bản 2: B vẫn dưới {B_RPM_LIMIT} rpm — gateway không chặn gì, nhưng A đã chậm.")


if __name__ == "__main__":
    asyncio.run(main())
