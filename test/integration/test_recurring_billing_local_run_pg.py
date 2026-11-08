"""반복 청구 worker의 로컬 수동 실행 절차를 그대로 실행한다 (L3, PAY-01).

절차 문서: `docs/operations/RECURRING_BILLING_LOCAL_RUN.md`.

토스 대신 `scripts/dev/local_fake_toss.py`의 모의 서버(루프백, 실제 TCP)를 쓰고,
worker는 운영과 같은 CLI(`run_recurring_billing.main`)로 실행한다. 확인하는 것은
다음 셋이다.

1. 같은 청구가 두 번 일어나지 않는다. 응답이 유실된 뒤에도, 재실행을 반복해도 승인은 1건이다.
2. 실패 뒤 재실행은 안전하다. 결과를 모르는 건은 조회만 하고, 결제사가 거절한 건은 다시
   보내지 않으며, 조회로 확인되지 않는 건도 새로 보내지 않는다.
3. 종료 코드가 상태를 알린다. 0은 남은 미확정 건이 없음, 1은 미확정 건이 남음.

정책 등록, 매장 이벤트, 스냅샷, 수금 승인 명령은 HTTP를 호출하지 않으며
`test_billing_worker_pg.py::test_operator_cli_creates_policy_event_snapshot_and_authorization_without_http`가
CLI로 고정한다. 여기서는 같은 효과를 `_authorize`로 만든다.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from scripts.workers import run_recurring_billing

from test.conftest import _ADMIN_DSN
from test.integration.test_billing_worker_pg import _authorize, _row

pytestmark = pytest.mark.integration

_FAKE_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "dev" / "local_fake_toss.py"
_IDLE = {
    "reconciled": 0,
    "dispatched": 0,
    "unresolved": 0,
    "errors": 0,
    "key_revocations": {"checked": 0, "revoked": 0, "unresolved": 0},
}


def _fake_module():
    spec = importlib.util.spec_from_file_location("local_fake_toss", _FAKE_SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["local_fake_toss"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fake_toss():
    server = _fake_module().start_fake_toss(env={"APP_ENV": "dev"})
    try:
        yield server
    finally:
        server.shutdown_server()


def _env(fake_toss) -> dict[str, str]:
    return {
        "STOREOS_SERVICE_DSN": _ADMIN_DSN,
        "PAYMENT_GATEWAY_API_KEY": "test_sk_local_fake_only",
        "BILLING_PROVIDER_MODE": "test",
        "BILLING_PROVIDER_BASE_URL": fake_toss.base_url,
        "BILLING_COLLECTION_ENABLED": "1",
    }


def _run_once(fake_toss, capsys) -> tuple[int, dict]:
    code = run_recurring_billing.main(["run-once"], environ=_env(fake_toss))
    printed = capsys.readouterr().out.strip().splitlines()[-1]
    return code, json.loads(printed)


def _counts(fake_toss) -> tuple[int, int, int]:
    return fake_toss.post_count, fake_toss.approved_count, fake_toss.get_count


def _due_now(pg_admin) -> None:
    pg_admin.execute("UPDATE billing_charges SET retry_not_before=now()-interval '1 second'")


def test_lost_response_then_repeated_runs_collect_exactly_once(
    seed_tenants, pg_admin, admin_conn_factory, fake_toss, capsys
):
    _authorize(pg_admin, admin_conn_factory)

    # 1. 결제사는 결제를 기록했지만 응답이 유실된다. 로컬 상태는 모름(UNKNOWN)이다.
    fake_toss.post_behavior = "lose-response"
    code, result = _run_once(fake_toss, capsys)
    assert code == 1 and result["dispatched"] == 1 and result["unresolved"] == 1
    assert _row(pg_admin)["status"] == "UNKNOWN"
    assert _counts(fake_toss) == (1, 1, 0)

    # 2. 대기 시간 안의 재실행은 아무것도 보내지 않는다.
    fake_toss.post_behavior = "server-error"  # 잘못 다시 보내면 500으로 드러난다.
    code, result = _run_once(fake_toss, capsys)
    assert code == 0 and result == _IDLE
    assert _counts(fake_toss) == (1, 1, 0)

    # 3. 대기 시간이 지나면 조회만 해서 확정한다. 다시 보내지 않는다.
    _due_now(pg_admin)
    code, result = _run_once(fake_toss, capsys)
    assert code == 0 and result["reconciled"] == 1 and result["unresolved"] == 0
    row = _row(pg_admin)
    assert row["status"] == "SUCCEEDED" and row["provider_ref"].startswith("fake_")
    assert _counts(fake_toss) == (1, 1, 1)

    # 4. 끝난 청구는 몇 번을 다시 실행해도 아무 요청도 만들지 않는다.
    for _ in range(2):
        code, result = _run_once(fake_toss, capsys)
        assert code == 0 and result == _IDLE
    assert _counts(fake_toss) == (1, 1, 1)
    assert len(fake_toss.payments) == 1


def test_a_provider_decline_is_final_and_a_rerun_sends_nothing(
    seed_tenants, pg_admin, admin_conn_factory, fake_toss, capsys
):
    _authorize(pg_admin, admin_conn_factory)
    fake_toss.post_behavior = "decline"

    code, result = _run_once(fake_toss, capsys)
    assert code == 0 and result["dispatched"] == 1 and result["unresolved"] == 0
    row = _row(pg_admin)
    assert row["status"] == "DECLINED" and row["provider_reason"] == "REJECT_CARD_COMPANY"

    fake_toss.post_behavior = "approve"  # 잘못 다시 보내면 결제가 생긴다.
    for _ in range(2):
        code, result = _run_once(fake_toss, capsys)
        assert code == 0 and result == _IDLE
    assert _counts(fake_toss) == (1, 0, 0)
    assert fake_toss.payments == {}


def test_a_server_error_stays_unresolved_and_is_never_resent_even_if_the_query_finds_nothing(
    seed_tenants, pg_admin, admin_conn_factory, fake_toss, capsys
):
    _authorize(pg_admin, admin_conn_factory)
    fake_toss.post_behavior = "server-error"

    code, _ = _run_once(fake_toss, capsys)
    assert code == 1 and _row(pg_admin)["status"] == "UNKNOWN"

    fake_toss.post_behavior = "approve"  # 조회로 못 찾아도 다시 보내면 안 된다.
    for _ in range(2):
        _due_now(pg_admin)
        code, result = _run_once(fake_toss, capsys)
        assert code == 1 and result["reconciled"] == 1 and result["unresolved"] == 1
    row = _row(pg_admin)
    assert row["status"] == "UNKNOWN" and row["provider_reason"] == "query_unresolved"
    assert _counts(fake_toss) == (1, 0, 2)
    assert fake_toss.payments == {}


def test_a_provider_side_cancellation_is_flagged_for_review_in_the_local_run(
    seed_tenants, pg_admin, admin_conn_factory, fake_toss, capsys
):
    _authorize(pg_admin, admin_conn_factory)
    fake_toss.post_behavior = "lose-response"
    _run_once(fake_toss, capsys)
    order_id = next(iter(fake_toss.payments))
    fake_toss.payments[order_id]["status"] = "CANCELED"  # 결제사 쪽에서 환불됐다.

    _due_now(pg_admin)
    code, result = _run_once(fake_toss, capsys)
    row = _row(pg_admin)
    assert code == 1 and result["unresolved"] == 1
    assert row["status"] == "UNKNOWN" and row["adjustment_required"] is True
    assert row["adjustment_reason"] == "provider_payment_canceled"
    assert fake_toss.post_count == 1
