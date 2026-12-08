"""AT-LEAST-ONCE + IDEMPOTENCY KEY — vì sao retry có thể hoàn tiền hai lần.

Mô phỏng, không cần server ngoài:
  - PaymentAPI   : hoàn tiền. Nếu thấy Idempotency-Key đã gặp → trả lại kết quả cũ
                   (giống Stripe). Key bị dọn sau 24 giờ.
  - Activity     : gọi PaymentAPI rồi mới "báo hoàn tất" cho orchestrator.
  - Orchestrator : (vai của durable runtime) chưa nhận được "hoàn tất" → retry activity.
  - Worker chết ĐÚNG GIỮA hai bước: tiền đã hoàn, nhưng orchestrator không biết.

Bốn kịch bản:
  A. Không có key                                → hoàn 2 lần
  B. Key = workflow_id + tên bước                → hoàn 1 lần
  C. Có key, nhưng retry sau 3 ngày (key đã bị dọn) → hoàn 2 lần
  D. Ledger của nền tảng: ghi ý định TRƯỚC khi gọi API, retry thì đối soát
                                                 → hoàn 1 lần

Cách chạy:
    python idempotency_demo.py
"""

from __future__ import annotations

HOUR = 3600


class PaymentAPI:
    KEY_TTL = 24 * HOUR  # Stripe: key có thể bị dọn sau ít nhất 24 giờ

    def __init__(self) -> None:
        self.refunds: list[dict] = []  # tiền thật đã rời khỏi công ty
        self._keys: dict[str, tuple[dict, float]] = {}

    def refund(self, order_id: str, amount: int, now: float, idempotency_key: str | None = None) -> dict:
        if idempotency_key:
            seen = self._keys.get(idempotency_key)
            if seen and now - seen[1] < self.KEY_TTL:
                return seen[0]  # replay response cũ, KHÔNG hoàn lần nữa
        record = {"id": f"re_{len(self.refunds) + 1}", "order_id": order_id, "amount": amount,
                  "reference": idempotency_key}
        self.refunds.append(record)
        if idempotency_key:
            self._keys[idempotency_key] = (record, now)
        return record

    def find_by_reference(self, reference: str) -> dict | None:
        """Tra cứu giao dịch theo mã tham chiếu của mình — không hết hạn (đối soát)."""
        return next((r for r in self.refunds if r["reference"] == reference), None)


class WorkerCrash(Exception):
    pass


class Ledger:
    """Sổ idempotency của nền tảng: lưu lâu dài, không phụ thuộc TTL của API."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}


def activity_issue_refund(api, order_id, amount, now, key=None, ledger=None, crash_after_call=False) -> dict:
    if ledger is not None:
        row = ledger.rows.get(key)
        if row and row["status"] == "done":
            return row["result"]
        if row and row["status"] == "pending":  # lần trước chết giữa chừng → đối soát trước
            found = api.find_by_reference(key)
            if found:
                ledger.rows[key] = {"status": "done", "result": found}
                return found
        ledger.rows[key] = {"status": "pending"}  # ghi Ý ĐỊNH trước khi có side effect

    result = api.refund(order_id, amount, now=now, idempotency_key=key)
    if crash_after_call:
        raise WorkerCrash("worker chết sau khi API đã hoàn tiền, trước khi báo hoàn tất")
    if ledger is not None:
        ledger.rows[key] = {"status": "done", "result": result}
    return result


def run_scenario(name: str, use_key: bool, retry_after: float, use_ledger: bool = False) -> None:
    api, ledger = PaymentAPI(), (Ledger() if use_ledger else None)
    key = "refund-LX-2048:issue_refund" if use_key else None  # workflow_id + tên bước
    now = 0.0
    try:  # lần thử 1: worker chết giữa chừng
        activity_issue_refund(api, "LX-2048", 5_000_000, now, key, ledger, crash_after_call=True)
    except WorkerCrash:
        pass
    now += retry_after  # orchestrator retry sau một khoảng thời gian
    activity_issue_refund(api, "LX-2048", 5_000_000, now, key, ledger)
    times = len(api.refunds)
    verdict = "ĐÚNG" if times == 1 else "SAI — khách được hoàn tiền hai lần"
    print(f"  {name:<56} hoàn {times} lần   {verdict}")


def main() -> None:
    print("Worker chết sau khi gọi API, orchestrator retry activity:\n")
    run_scenario("A. Không có idempotency key", use_key=False, retry_after=60)
    run_scenario("B. Có key, retry sau 1 phút", use_key=True, retry_after=60)
    run_scenario("C. Có key, retry sau 3 ngày (API đã dọn key)", use_key=True, retry_after=72 * HOUR)
    run_scenario("D. Có key + ledger ghi ý định & đối soát, sau 3 ngày", use_key=True,
                 retry_after=72 * HOUR, use_ledger=True)


if __name__ == "__main__":
    main()
