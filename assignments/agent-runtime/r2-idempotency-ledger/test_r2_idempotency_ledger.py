"""Tự chấm bài R2 — chạy: pytest -v  (không sửa file này)."""

import pytest

from ledger import HOUR, IdempotencyConflict, Ledger, PaymentAPI, issue_refund_once, make_key


class WorkerCrash(Exception):
    pass


class CrashAfterCallAPI(PaymentAPI):
    """Tiền đã hoàn xong thì worker chết — kết quả không kịp về tới ledger."""

    crash_next = True

    def refund(self, *args, **kwargs):
        record = super().refund(*args, **kwargs)
        if self.crash_next:
            self.crash_next = False
            raise WorkerCrash("chết sau khi API đã hoàn tiền")
        return record


class DownBeforeCallAPI(PaymentAPI):
    """Mạng lỗi trước khi request tới API — chưa có tiền nào rời đi."""

    fail_next = True

    def refund(self, *args, **kwargs):
        if self.fail_next:
            self.fail_next = False
            raise ConnectionError("không kết nối được API")
        return super().refund(*args, **kwargs)


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "ledger.db")


KEY = "wf-refund-LX-2048:issue_refund"


def test_key_is_deterministic():
    assert make_key("wf-1", "issue_refund") == make_key("wf-1", "issue_refund"), "Key không được ngẫu nhiên"
    assert make_key("wf-1", "issue_refund") != make_key("wf-1", "notify")
    assert make_key("wf-1", "issue_refund") != make_key("wf-2", "issue_refund")


def test_happy_path_and_duplicate_call(db):
    api, ledger = PaymentAPI(), Ledger(db)
    r1 = issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=0)
    r2 = issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=10)
    assert len(api.refunds) == 1
    assert r1 == r2
    assert api.refunds[0]["reference"] == KEY, "Phải truyền key cho API làm idempotency key"
    assert ledger.get(KEY)["status"] == "done"


def test_intent_is_recorded_before_the_side_effect(db):
    ledger = Ledger(db)

    class SpyAPI(PaymentAPI):
        def refund(self, *args, **kwargs):
            row = ledger.get(KEY)
            assert row is not None and row["status"] == "pending", "Phải ghi pending TRƯỚC khi gọi API"
            assert row["payload"] == {"order_id": "LX-2048", "amount": 5_000_000}
            return super().refund(*args, **kwargs)

    issue_refund_once(ledger, SpyAPI(), KEY, "LX-2048", 5_000_000, now=0)


def test_crash_after_call_then_retry_three_days_later(db):
    api, ledger = CrashAfterCallAPI(), Ledger(db)
    with pytest.raises(WorkerCrash):
        issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=0)
    assert ledger.get(KEY)["status"] == "pending"
    result = issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=72 * HOUR)  # key ở API đã hết hạn
    assert len(api.refunds) == 1, "Retry sau 3 ngày phải ĐỐI SOÁT, không hoàn tiền lần hai"
    assert result["id"] == api.refunds[0]["id"]
    assert ledger.get(KEY)["status"] == "done"


def test_failure_before_call_is_retried(db):
    api, ledger = DownBeforeCallAPI(), Ledger(db)
    with pytest.raises(ConnectionError):
        issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=0)
    result = issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=72 * HOUR)
    assert len(api.refunds) == 1, "Lần trước chưa hoàn → đối soát không thấy → phải hoàn bây giờ"
    assert result["amount"] == 5_000_000


def test_same_key_different_payload_is_a_conflict(db):
    api, ledger = PaymentAPI(), Ledger(db)
    issue_refund_once(ledger, api, KEY, "LX-2048", 5_000_000, now=0)
    with pytest.raises(IdempotencyConflict):
        issue_refund_once(ledger, api, KEY, "LX-2048", 9_000_000, now=1)
    assert len(api.refunds) == 1


def test_ledger_survives_restart(db):
    api = PaymentAPI()
    issue_refund_once(Ledger(db), api, KEY, "LX-2048", 5_000_000, now=0)
    again = issue_refund_once(Ledger(db), api, KEY, "LX-2048", 5_000_000, now=72 * HOUR)  # "process mới"
    assert len(api.refunds) == 1
    assert again["id"] == "re_1"


def test_different_keys_are_independent(db):
    api, ledger = PaymentAPI(), Ledger(db)
    issue_refund_once(ledger, api, make_key("wf-1", "issue_refund"), "LX-1", 100_000, now=0)
    issue_refund_once(ledger, api, make_key("wf-2", "issue_refund"), "LX-2", 200_000, now=0)
    assert [r["order_id"] for r in api.refunds] == ["LX-1", "LX-2"]
