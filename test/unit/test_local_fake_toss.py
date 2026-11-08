"""로컬 시연 전용 토스 결제 승인·조회 모의 서버 (`scripts/dev/local_fake_toss.py`).

반복 청구 worker를 실제 토스 호출 없이 로컬에서 수동 실행하기 위한 도구다. 이 서버가
증명하는 것은 worker의 요청 형태, 멱등, 응답 유실 뒤 조회 대사 배선이며, 토스의 실제
동작이나 계정 상태의 증거가 아니다. 그래서 다음을 코드로 고정한다.

1. 배포 이미지에 실리지 않는다
2. `APP_ENV=prod`이면 만들지 않는다
3. 루프백 주소에만 묶인다
4. `test_sk_` 모양이 아닌 키는 401로 거부한다
"""

from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "dev" / "local_fake_toss.py"
_KEY = "test_sk_local_fake_only"


def _load():
    spec = importlib.util.spec_from_file_location("local_fake_toss", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["local_fake_toss"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fake():
    module = _load()
    server = module.start_fake_toss(env={"APP_ENV": "dev"})
    try:
        yield server
    finally:
        server.shutdown_server()


def _headers(idempotency_key: str = "idem-1", key: str = _KEY) -> dict[str, str]:
    token = base64.b64encode(f"{key}:".encode()).decode()
    return {"Authorization": f"Basic {token}", "Idempotency-Key": idempotency_key}


def _charge_body(order_id: str = "storeos-order-1", amount: int = 110) -> dict:
    return {
        "customerKey": "storeos-customer",
        "amount": amount,
        "taxFreeAmount": 0,
        "taxExemptionAmount": 0,
        "orderId": order_id,
        "orderName": "Synthetic test only",
    }


def test_the_fake_is_not_shipped_in_the_api_image() -> None:
    dockerfile = (_REPO_ROOT / "deploy" / "api" / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        line.split()[1]
        for line in dockerfile.splitlines()
        if line.startswith("COPY ") and "scripts" in line and len(line.split()) > 1
    ]
    assert copied, "Dockerfile에서 scripts COPY를 못 찾았다. 검사가 공허해졌다"
    assert "scripts" not in copied and "scripts/dev" not in copied
    assert "scripts/dev/local_fake_toss.py" not in copied


@pytest.mark.parametrize("app_env", ["prod", "production", "PROD", " Production "])
def test_it_refuses_production(app_env: str) -> None:
    module = _load()
    with pytest.raises(module.FakeTossInProduction):
        module.start_fake_toss(env={"APP_ENV": app_env})


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.0.10", "example.com", ""])
def test_it_binds_only_to_loopback(host: str) -> None:
    module = _load()
    with pytest.raises(module.FakeTossNotLoopback):
        module.start_fake_toss(env={"APP_ENV": "dev"}, host=host)


def test_a_key_that_is_not_a_test_secret_key_is_unauthorized(fake) -> None:
    for key in ("live_sk_local_fake_only", "test_ck_local_fake_only", "plain"):
        response = httpx.post(
            fake.base_url + "/v1/billing/billing-key-1",
            json=_charge_body(),
            headers=_headers(key=key),
        )
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED_KEY"
    assert fake.payments == {}


def test_approve_then_query_returns_the_same_payment(fake) -> None:
    approved = httpx.post(
        fake.base_url + "/v1/billing/billing-key-1", json=_charge_body(), headers=_headers()
    )
    assert approved.status_code == 200
    body = approved.json()
    assert body["orderId"] == "storeos-order-1" and body["totalAmount"] == 110
    assert body["currency"] == "KRW" and body["type"] == "BILLING" and body["status"] == "DONE"
    assert body["customerKey"] == "storeos-customer" and body["paymentKey"]

    queried = httpx.get(fake.base_url + "/v1/payments/orders/storeos-order-1", headers=_headers())
    assert queried.status_code == 200 and queried.json() == body


def test_the_same_idempotency_key_replays_without_a_second_payment(fake) -> None:
    first = httpx.post(
        fake.base_url + "/v1/billing/billing-key-1", json=_charge_body(), headers=_headers()
    )
    again = httpx.post(
        fake.base_url + "/v1/billing/billing-key-1", json=_charge_body(), headers=_headers()
    )
    assert first.json() == again.json()
    assert len(fake.payments) == 1
    assert fake.post_count == 2 and fake.approved_count == 1


def test_an_unknown_order_is_a_404_and_never_a_payment(fake) -> None:
    response = httpx.get(fake.base_url + "/v1/payments/orders/never-sent", headers=_headers())
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND_PAYMENT"


def test_lose_response_records_the_payment_but_the_client_gets_no_answer(fake) -> None:
    fake.post_behavior = "lose-response"
    with pytest.raises(httpx.TransportError):
        httpx.post(
            fake.base_url + "/v1/billing/billing-key-1", json=_charge_body(), headers=_headers()
        )
    assert list(fake.payments) == ["storeos-order-1"]  # 돈은 움직였다.
    queried = httpx.get(fake.base_url + "/v1/payments/orders/storeos-order-1", headers=_headers())
    assert queried.status_code == 200 and queried.json()["status"] == "DONE"


def test_decline_and_server_error_do_not_record_a_payment(fake) -> None:
    fake.post_behavior = "decline"
    declined = httpx.post(
        fake.base_url + "/v1/billing/billing-key-1", json=_charge_body(), headers=_headers()
    )
    assert declined.status_code == 403 and declined.json()["code"] == "REJECT_CARD_COMPANY"
    fake.post_behavior = "server-error"
    broken = httpx.post(
        fake.base_url + "/v1/billing/billing-key-1",
        json=_charge_body(),
        headers=_headers("idem-2"),
    )
    assert broken.status_code == 500
    assert fake.payments == {}


def test_a_stored_payment_can_be_turned_into_a_provider_side_cancellation(fake) -> None:
    httpx.post(fake.base_url + "/v1/billing/billing-key-1", json=_charge_body(), headers=_headers())
    changed = httpx.post(
        fake.base_url + "/__fake__/payments/storeos-order-1/status",
        json={"status": "CANCELED"},
    )
    assert changed.status_code == 200
    queried = httpx.get(fake.base_url + "/v1/payments/orders/storeos-order-1", headers=_headers())
    assert queried.json()["status"] == "CANCELED"


def test_the_behavior_can_be_switched_over_http_for_a_manual_run(fake) -> None:
    switched = httpx.post(fake.base_url + "/__fake__/behavior", json={"post": "decline"})
    assert switched.status_code == 200 and fake.post_behavior == "decline"
    refused = httpx.post(fake.base_url + "/__fake__/behavior", json={"post": "unknown-mode"})
    assert refused.status_code == 400 and fake.post_behavior == "decline"


def test_delete_is_authenticated_and_records_only_the_requested_synthetic_key(fake):
    denied = httpx.delete(fake.base_url + "/v1/billing/synthetic-old", headers=_headers(key="bad"))
    assert denied.status_code == 401
    assert fake.delete_count == 0
    first = httpx.delete(fake.base_url + "/v1/billing/synthetic-old", headers=_headers())
    second = httpx.delete(fake.base_url + "/v1/billing/synthetic-old", headers=_headers())
    assert first.status_code == second.status_code == 200
    assert fake.deleted_keys == {"synthetic-old"}
    assert fake.delete_count == 2
    assert fake.post_count == 0
