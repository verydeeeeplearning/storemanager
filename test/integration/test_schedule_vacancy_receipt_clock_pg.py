"""Own command receipt order must reflect the serialized source write, not transaction start."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from test.integration.test_schedule_api_pg import _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import _ready_vacancy
from test.integration.test_schedule_vacancy_source_wait_pg import (
    _effects_snapshot,
    _observed_service,
    _own_artifact_metadata,
    _post,
    _require_receipt,
    _withdraw_body,
)

pytestmark = pytest.mark.integration


def test_a_delayed_older_transaction_records_its_current_withdrawal_after_the_new_response(
    schedule_client, app_conn_factory
):
    client, admin = schedule_client
    vacancy, _original = _ready_vacancy(schedule_client)
    effects = _effects_snapshot(admin, vacancy)
    service, _connected, _worker, _namespace = _observed_service(app_conn_factory, "early-tx")
    real_lock = service._lock_vacancy_cycle
    entered, release, observed = Event(), Event(), {}
    key = f"receipt-clock:old-start:{uuid4()}"

    def delayed_prefix(cur, actor, request):
        observed["transaction_start"] = cur.execute("SELECT now() AS at").fetchone()["at"]
        entered.set()
        assert release.wait(8)
        return real_lock(cur, actor, request)

    service._lock_vacancy_cycle = delayed_prefix
    with ThreadPoolExecutor(max_workers=1) as pool:
        old = pool.submit(_post, service, vacancy, "withdrawals", _withdraw_body(key))
        try:
            assert entered.wait(5)
            replacement_key = f"receipt-clock:new:{uuid4()}"
            replacement = client.post(
                f"/v1/vacancies/{vacancy}/responses/me",
                headers=_auth("staff-b"),
                json={"response": "available", "idempotency_key": replacement_key},
            )
            response = _require_receipt(replacement, "candidate_response")
            replacement_metadata = _own_artifact_metadata(admin, vacancy, replacement_key)
            assert observed["transaction_start"] < replacement_metadata["created_at"]
        finally:
            release.set()
        withdrawal = _require_receipt(old.result(timeout=10), "withdrawal")
    assert withdrawal["payload"]["withdrawn_response_id"] == response["id"]
    current = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert current.status_code == 200
    assert current.json()["data"]["response_state"] == "withdrawn"
    assert (
        current.json()["data"]["latest_response_ref"]
        == f"state:schedule_vacancy_artifacts:{withdrawal['id']}"
    )
    metadata = _own_artifact_metadata(admin, vacancy, key)
    assert metadata["created_at"] > replacement_metadata["created_at"]
    assert _effects_snapshot(admin, vacancy) == effects
