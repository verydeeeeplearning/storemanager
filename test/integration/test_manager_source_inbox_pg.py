"""PLAN68 K07: the inbox stage turns an owner's margin entry into per-case events and moves.

The case comes from the real product path (tick intake -> confirm). The finance row is written
by the real writer, which leaves the receipt in the same commit. The stage is built from the
Postgres adapters; the full /tick wiring is covered by the vertical test.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from src.application.use_cases.consume_manager_source_events import ConsumeManagerSourceEvents
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import (
    MenuCostEntryBody,
    PostgresFinanceService,
    SalesEntryBody,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_event_repository import (
    PostgresManagerEventRepository,
)
from src.infrastructure.persistence.manager_repository_access import (
    PostgresManagerRepositoryAccess,
)
from src.infrastructure.persistence.manager_source_event_store import (
    PostgresSourceDataCases,
    PostgresSourceEventPublisher,
    PostgresSourceEventTargets,
    PostgresSourceReceiptInbox,
)
from src.infrastructure.persistence.manager_wakeup_store import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import (
    accepted_case,
    case_row,
    monitoring_case,
    rows,
    wait_until_due,
)
from test.integration.test_manager_recheck_tick_e2e_pg import recheck_worker as recheck_worker

pytestmark = pytest.mark.integration


def _business_date(env) -> date:
    [row] = rows(env, "agent_manager_work_evidence", "true")
    return date.fromisoformat(row["payload"]["business_date"])


def _service_principal(env) -> None:
    env["admin"].execute(
        "INSERT INTO proactive_service_principals(tenant_id,principal_id,credential_version,"
        "revocation_epoch,change_reason_ref) VALUES (%s,%s,'source-v1',0,'operator:synthetic')",
        (env["access"].tenant_id, str(uuid4())),
    )


def _stage(env, *, lease_seconds: int = 30, inbox: Any = None) -> ConsumeManagerSourceEvents:
    app = env["app"]
    access = PostgresManagerRepositoryAccess(app)
    return ConsumeManagerSourceEvents(
        inbox=inbox or PostgresSourceReceiptInbox(app),
        targets=PostgresSourceEventTargets(app),
        publisher=PostgresSourceEventPublisher(
            access,
            PostgresManagerEventRepository(
                access, retention_policy_ref="retention:synthetic-events", retention_seconds=3600
            ),
        ),
        cases=PostgresSourceDataCases(
            app, PostgresManagerCaseRepository(app), PostgresWakeupLedger(app)
        ),
        owner="inbox-test:1",
        lease_seconds=lease_seconds,
        limit=20,
        max_attempts=3,
        retry_seconds=30,
    )


def _finance(env) -> tuple[PostgresFinanceService, ProductIdentity]:
    access = env["access"]
    store = env["seeds"]["store_a"]
    return (
        PostgresFinanceService(env["app"], stale_after=timedelta(hours=24)),
        ProductIdentity(access.tenant_id, access.actor_id, "owner", store),
    )


def _save_cost(env, day: date, **changes) -> str:
    service, identity = _finance(env)
    values = dict(
        store_id=identity.store_id,
        menu_id="m-k07",
        name="아메리카노",
        unit_cost_krw=1200,
        sell_price_krw=4500,
        effective_from=day,
    )
    values.update(changes)
    return service.record_menu_cost(identity, MenuCostEntryBody(**values)).id


def _save_sale(env, day: date, key: str = "k07-sale-0001", **changes) -> str:
    service, identity = _finance(env)
    values = dict(
        store_id=identity.store_id,
        business_date=day,
        menu_id="m-k07",
        units_sold=5,
        idempotency_key=key,
    )
    values.update(changes)
    dto, _ = service.record_sales_entry(identity, SalesEntryBody(**values))
    return dto.id


def _receipt(env, row_id: str) -> dict[str, Any]:
    [row] = rows(env, "agent_source_event_receipts", "source_row_id=%s", row_id)
    return row


def _events(env, case_id: str | None = None) -> list[dict[str, Any]]:
    where, params = "event_type='source.fact_changed'", ()
    if case_id is not None:
        [snapshot] = rows(env, "agent_accepted_intent_snapshots", "case_id=%s", case_id)
        where += " AND correlation_ref=%s"
        params = (f"intent_draft:{snapshot['intent_id']}",)
    return rows(env, "agent_manager_events", where, *params)


def _commitments(env, case_id: str) -> list[dict[str, Any]]:
    return rows(env, "agent_wakeup_commitments", "subject_id=%s", case_id)


def test_a_detected_case_starts_data_waiting_monitoring(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _service_principal(env)
    assert case_row(env, case_id)["lifecycle"] == "detected"
    row_id = _save_cost(env, _business_date(env))

    report = _stage(env).run(env["access"].tenant_id)

    receipt = _receipt(env, row_id)
    assert report.outcomes == ((str(receipt["receipt_id"]), "applied"),), report
    assert (receipt["status"], receipt["outcome"]) == ("done", "applied")
    case = case_row(env, case_id)
    assert case["lifecycle"] == "monitoring" and case["next_check_at"] is not None
    assert f"source-receipt:{receipt['receipt_id']}" in case["evidence_refs"]
    [commitment] = _commitments(env, case_id)
    assert commitment["status"] == "active"
    assert commitment["source_ref"] == f"source-event:{receipt['receipt_id']}:{case_id}"
    assert commitment["due_at"] == case["next_check_at"]
    [event] = _events(env, case_id)
    assert event["source"] == "finance.menu_costs"
    assert event["aggregate_ref"] == f"finance.menu_costs:{row_id}"
    assert event["recorded_by_kind"] == "service"
    [case_event] = rows(
        env, "manager_case_events", "case_id=%s AND event_type='case.source_data_awaited'", case_id
    )
    assert case_event["actor_type"] == "manager_agent"


def test_a_monitoring_case_moves_its_next_check_earlier(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch, due_in=timedelta(hours=1))
    _service_principal(env)
    row_id = _save_sale(env, _business_date(env))

    _stage(env).run(env["access"].tenant_id)

    receipt = _receipt(env, row_id)
    case = case_row(env, work["case_id"])
    assert case["lifecycle"] == "monitoring"
    assert case["next_check_at"] < work["due"] - timedelta(minutes=50)
    by_status = {c["status"]: c for c in _commitments(env, work["case_id"])}
    assert set(by_status) == {"superseded", "active"}
    assert by_status["active"]["source_ref"] == (
        f"source-event:{receipt['receipt_id']}:{work['case_id']}"
    )
    assert by_status["active"]["supersedes_id"] == by_status["superseded"]["commitment_id"]
    assert len(_events(env, work["case_id"])) == 1


def test_a_crash_before_completion_converges_on_one_event_and_one_move(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _service_principal(env)
    row_id = _save_cost(env, _business_date(env))

    class CrashOnComplete(PostgresSourceReceiptInbox):
        def complete(self, *args, **kwargs):
            raise RuntimeError("process stopped")

    first = _stage(env, lease_seconds=1, inbox=CrashOnComplete(env["app"]))
    assert first.run(env["access"].tenant_id).errors[0][1] == "RuntimeError"
    assert _receipt(env, row_id)["status"] == "processing"
    time.sleep(1.2)

    _stage(env).run(env["access"].tenant_id)

    receipt = _receipt(env, row_id)
    assert (receipt["status"], receipt["claim_generation"], receipt["attempts"]) == ("done", 2, 2)
    assert len(_events(env, case_id)) == 1
    assert len(_commitments(env, case_id)) == 1
    assert case_row(env, case_id)["lifecycle"] == "monitoring"


def test_two_workers_claim_a_receipt_once(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    accepted_case(env, runner, monkeypatch)
    _save_cost(env, _business_date(env))
    inbox = PostgresSourceReceiptInbox(env["app"])

    def claim(owner):
        return inbox.claim_due(
            env["access"].tenant_id, owner=owner, lease_seconds=30, limit=5, max_attempts=3
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        claimed = list(pool.map(claim, ("a:1", "b:1")))
    assert sorted(len(batch) for batch in claimed) == [0, 1]


def test_out_of_order_and_duplicate_entries_converge(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _service_principal(env)
    day = _business_date(env)
    sale = _save_sale(env, day)
    assert _save_sale(env, day) == sale, "the same key is a retry"
    cost = _save_cost(env, day)

    _stage(env).run(env["access"].tenant_id)
    _stage(env).run(env["access"].tenant_id)

    assert len(rows(env, "agent_source_event_receipts", "true")) == 2
    assert {e["aggregate_ref"] for e in _events(env, case_id)} == {
        f"finance.sales:{sale}",
        f"finance.menu_costs:{cost}",
    }
    # The first receipt switched the case; the second moved the same round earlier or left it.
    [active] = [c for c in _commitments(env, case_id) if c["status"] == "active"]
    assert active["due_at"] == case_row(env, case_id)["next_check_at"]


def test_another_store_or_day_reaches_no_case(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _service_principal(env)
    other_day = _business_date(env) + timedelta(days=1)
    row_id = _save_cost(env, other_day)

    report = _stage(env).run(env["access"].tenant_id)

    assert report.outcomes == ((str(_receipt(env, row_id)["receipt_id"]), "no_target"),)
    assert _events(env) == []
    assert case_row(env, case_id)["lifecycle"] == "detected"


def test_a_case_a_person_took_over_records_the_event_but_keeps_its_state(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    client, case_id = accepted_case(env, runner, monkeypatch)
    auth = {"Authorization": "Bearer owner"}
    version = client.get(f"/v1/manager/cases/{case_id}", headers=auth).json()["case"]["version"]
    for command in ("acknowledge", "takeover"):
        response = client.post(
            f"/v1/manager/cases/{case_id}/{command}",
            headers=auth,
            json={
                "expected_case_version": version,
                "idempotency_key": f"synthetic:k07-{command}",
                "actor_intent": "check it myself",
                "client_observed_at": datetime.now(UTC).isoformat(),
            },
        )
        assert response.status_code == 200, response.text
        version = response.json()["version"]
    _service_principal(env)
    before = case_row(env, case_id)
    _save_cost(env, _business_date(env))

    _stage(env).run(env["access"].tenant_id)

    after = case_row(env, case_id)
    assert after["lifecycle"] == "needs_takeover" and after["version"] == before["version"]
    assert len(_events(env, case_id)) == 1
    assert _commitments(env, case_id) == []


def test_a_running_round_defers_the_receipt_without_spending_an_attempt(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    _service_principal(env)
    wait_until_due(work["due"])
    [due] = PostgresManagerWakeupClaims(env["app"]).claim_due(
        env["access"].tenant_id, owner="k06:1", lease_seconds=30, limit=5, max_attempts=3
    )
    before = case_row(env, work["case_id"])
    row_id = _save_cost(env, _business_date(env))

    report = _stage(env).run(env["access"].tenant_id)

    receipt = _receipt(env, row_id)
    assert report.outcomes[0][1] == "target_round_in_progress"
    assert (receipt["status"], receipt["attempts"]) == ("pending", 0)
    assert receipt["available_at"] > datetime.now(UTC)
    assert case_row(env, work["case_id"])["version"] == before["version"]
    assert len(_events(env, work["case_id"])) == 1, "the event is recorded before waiting"
    assert due.commitment.status.value == "active"


def test_a_tampered_or_missing_source_row_is_quarantined_and_others_continue(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _service_principal(env)
    day = _business_date(env)
    changed = _save_cost(env, day)
    missing = _save_sale(env, day, key="k07-sale-missing")
    fine = _save_sale(env, day, key="k07-sale-fine", units_sold=7)
    env["admin"].execute("UPDATE menu_costs SET unit_cost_krw=999 WHERE id=%s", (changed,))
    env["admin"].execute("DELETE FROM sales WHERE id=%s", (missing,))
    env["admin"].execute(
        "INSERT INTO agent_source_event_receipts(tenant_id,receipt_id,store_id,source,"
        "source_row_id,business_date,actor_ref,payload_hash,status,claim_generation,attempts,"
        "available_at,created_at,updated_at) VALUES (%s,%s,%s,'finance.unknown_table',%s,%s,"
        "'actor',repeat('a',64),'pending',0,0,now(),now(),now())",
        (env["access"].tenant_id, str(uuid4()), env["seeds"]["store_a"], str(uuid4()), day),
    )

    report = _stage(env).run(env["access"].tenant_id)

    assert sorted(outcome for _, outcome in report.outcomes) == [
        "applied",
        "payload_hash_mismatch",
        "source_row_missing",
        "unsupported_source",
    ]
    assert _receipt(env, fine)["status"] == "done"
    for row_id, code in ((changed, "payload_hash_mismatch"), (missing, "source_row_missing")):
        receipt = _receipt(env, row_id)
        assert (receipt["status"], receipt["error_code"]) == ("quarantined", code)
    assert [e["aggregate_ref"] for e in _events(env, case_id)] == [f"finance.sales:{fine}"]


def test_without_a_service_principal_no_receipt_is_claimed(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    row_id = _save_cost(env, _business_date(env))

    report = _stage(env).run(env["access"].tenant_id)

    assert report.outcomes == ((env["access"].tenant_id, "service_principal_missing"),)
    receipt = _receipt(env, row_id)
    assert (receipt["status"], receipt["attempts"]) == ("pending", 0)
    assert _events(env) == [] and case_row(env, case_id)["lifecycle"] == "detected"


@pytest.mark.security
def test_the_target_lookup_answers_only_the_tenant_worker(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    accepted_case(env, runner, monkeypatch)
    tenant, store, day = env["access"].tenant_id, env["seeds"]["store_a"], _business_date(env)
    sql = "SELECT * FROM app.manager_source_event_targets(%s,%s,%s)"
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        assert len(conn.execute(sql, (tenant, store, day)).fetchall()) == 1
        assert conn.execute(sql, (tenant, store, day + timedelta(days=1))).fetchall() == []
    other = env["seeds"]["tenant_b"]
    with env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql, (other, store, day))
    with env["app"]() as conn, conn.transaction():
        # A human session (an actor GUC is set) is not the inbox worker.
        GucTenantScope(tenant, env["access"].actor_id, "owner").apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql, (tenant, store, day))


@pytest.mark.security
def test_the_guard_allows_only_the_narrow_data_waiting_switch(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    tenant = env["access"].tenant_id
    soon = datetime.now(UTC) + timedelta(minutes=5)

    def update(set_sql: str, params: tuple[Any, ...]) -> None:
        with env["app"]() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"UPDATE manager_cases SET {set_sql},version=version+1 "
                    "WHERE tenant_id=%s AND case_id=%s",
                    (*params, tenant, case_id),
                )

    # No commitment at the new next check: rejected at commit by the deferred trigger.
    with pytest.raises(psycopg.errors.CheckViolation):
        update("lifecycle='monitoring',next_check_at=%s", (soon,))
    # Any other column change is not the data-waiting switch.
    with pytest.raises(psycopg.errors.CheckViolation):
        update("lifecycle='monitoring',next_check_at=%s,title='다른 제목'", (soon,))
    with pytest.raises(psycopg.errors.CheckViolation):
        update("lifecycle='monitoring',next_check_at=NULL", ())
    # A case a person owns does not switch by itself.
    with pytest.raises(psycopg.errors.CheckViolation):
        update("lifecycle='monitoring',next_check_at=%s,owner_kind='owner'", (soon,))
    assert case_row(env, case_id)["lifecycle"] == "detected"


def _replica(env, sql: str, *params: Any) -> None:
    """Set up a case state no product path produces yet (test only, triggers off)."""
    env["admin"].execute("SET session_replication_role=replica")
    try:
        env["admin"].execute(sql, params)
    finally:
        env["admin"].execute("SET session_replication_role=DEFAULT")


@pytest.mark.security
def test_the_guard_refuses_the_switch_for_a_case_a_person_already_owns(
    env, recheck_worker, monkeypatch
):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _replica(
        env,
        "UPDATE manager_cases SET owner_kind='owner',owner_ref=%s WHERE case_id=%s",
        env["access"].actor_id,
        case_id,
    )
    with env["app"]() as conn:
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            GucTenantScope(env["access"].tenant_id).apply(conn)
            conn.execute(
                "UPDATE manager_cases SET lifecycle='monitoring',next_check_at=%s,"
                "version=version+1 WHERE case_id=%s",
                (datetime.now(UTC) + timedelta(minutes=5), case_id),
            )
    assert case_row(env, case_id)["lifecycle"] == "detected"


def test_a_planned_agent_case_also_starts_data_waiting_monitoring(env, recheck_worker, monkeypatch):
    runner, _, _ = recheck_worker()
    _, case_id = accepted_case(env, runner, monkeypatch)
    _replica(env, "UPDATE manager_cases SET lifecycle='planned' WHERE case_id=%s", case_id)
    _service_principal(env)
    row_id = _save_cost(env, _business_date(env))

    _stage(env).run(env["access"].tenant_id)

    receipt = _receipt(env, row_id)
    case = case_row(env, case_id)
    assert case["lifecycle"] == "monitoring"
    [commitment] = _commitments(env, case_id)
    assert commitment["source_ref"] == f"source-event:{receipt['receipt_id']}:{case_id}"
    assert commitment["due_at"] == case["next_check_at"]


@pytest.mark.security
def test_the_writer_refuses_an_unsupported_source_and_stores_nothing(
    seed_tenants, pg_admin, app_conn_factory
):
    """🔒 쓰기 쪽 `insert_source_receipt` 가 미지원 출처를 거절하고 영수증 행을 남기지 않는다.

    DB 는 `<영역>.<표>` 모양만 검사하므로(알 수 없는 출처를 읽기 실패 대신 격리하려는 설계)
    미지원 출처를 막는 곳은 쓰기 함수의 `is_supported_receipt_source` 검사 하나다.
    읽기 쪽 격리(`unsupported_source`)는 쓰기 경로를 거치지 않고 들어온 행에 대한 두 번째
    방어이며 다른 시험이 잰다.
    """
    from src.domain.errors import InvalidValue
    from src.infrastructure.persistence.source_event_receipts import insert_source_receipt

    tenant, store = seed_tenants["tenant_a"], seed_tenants["store_a"]

    def write(source: str) -> str:
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            with conn.cursor() as cur:
                return insert_source_receipt(
                    cur,
                    tenant_id=tenant,
                    store_id=store,
                    source=source,
                    source_row_id=str(uuid4()),
                    business_date=date(2026, 10, 5),
                    actor_ref="actor-1",
                    payload={"menu_id": "m-1", "units_sold": 3},
                )

    def stored() -> list[str]:
        return [
            row["source"]
            for row in pg_admin.execute(
                "SELECT source FROM agent_source_event_receipts WHERE tenant_id=%s", (tenant,)
            ).fetchall()
        ]

    # 대조: 지원 출처는 같은 호출 구성으로 저장된다. 이 줄이 없으면 호출이 잘못 구성돼서
    # 실패한 것과 출처 검사가 거절한 것을 구별하지 못한다.
    write("finance.sales")
    assert stored() == ["finance.sales"]

    for source in ("pos.sales", "finance.unknown_table"):
        with pytest.raises(InvalidValue, match="does not publish manager receipts"):
            write(source)

    assert stored() == ["finance.sales"]
