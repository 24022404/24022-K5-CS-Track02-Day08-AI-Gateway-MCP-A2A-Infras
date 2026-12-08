"""HANDLE KHÔNG PHẢI AUTHENTICATION — key lưu state phải là <user_id>:<handle>.

Handle (thread_id, run_id, session id) là cách TRỎ tới state, không phải cách
CHỨNG MINH quyền. Nếu handle lộ trong URL/log hoặc đoán được (run-0042,
run-0043...), ai có nó cũng đọc được run của người khác — kể cả tenant khác.

Hai API cùng chức năng "đọc run":
  - get_run_bad(handle)               : tra state bằng handle
  - get_run_good(token, handle)       : user_id lấy TỪ TOKEN ĐÃ XÁC MINH,
                                        key = f"{user_id}:{handle}"
Client có tự gửi header X-User-Id cũng vô ích — server không tin nó.

Cách chạy:
    python handle_vs_auth.py
"""

from __future__ import annotations

# Token → user đã xác minh (thực tế: verify JWT như 4c-oauth-audience/refunds_server.py)
TOKENS = {"tok-an": "tenantA:user-an", "tok-binh": "tenantB:user-binh"}

STORE: dict[str, dict] = {}
_counter = 41


def verify(token: str) -> str:
    user = TOKENS.get(token)
    if user is None:
        raise PermissionError("401 token không hợp lệ")
    return user


def create_run(token: str, payload: dict) -> str:
    global _counter
    user_id = verify(token)
    _counter += 1
    handle = f"run-{_counter:04d}"  # tăng dần → rất dễ đoán
    STORE[handle] = payload  # bản lỗi lưu theo handle
    STORE[f"{user_id}:{handle}"] = payload  # bản đúng lưu theo user_id:handle
    return handle


def get_run_bad(handle: str, headers: dict | None = None) -> dict | None:
    return STORE.get(handle)


def get_run_good(token: str, handle: str, headers: dict | None = None) -> dict | None:
    user_id = verify(token)  # KHÔNG dùng headers["X-User-Id"] do client tự đặt
    return STORE.get(f"{user_id}:{handle}")


def main() -> None:
    handle = create_run("tok-an", {"order_id": "LX-2048", "amount": 5_000_000, "note": "khách VIP, SĐT 09xx"})
    print(f"An (tenant A) tạo run, nhận handle: {handle}\n")

    guess = "run-0042"
    spoof = {"X-User-Id": "tenantA:user-an"}
    print(f"Bình (tenant B) đoán handle '{guess}' và giả header X-User-Id:")
    print(f"  get_run_bad  → {get_run_bad(guess, spoof)}   ← RÒ CHÉO TENANT")
    print(f"  get_run_good → {get_run_good('tok-binh', guess, spoof)}   ← không thấy gì (404)")
    print(f"\nAn đọc run của chính mình:")
    print(f"  get_run_good → {get_run_good('tok-an', handle)}")


if __name__ == "__main__":
    main()
