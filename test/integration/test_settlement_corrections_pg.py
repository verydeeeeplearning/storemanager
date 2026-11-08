"""정산 정정은 원본을 보존하고 현재 유효한 행만 대사에 반영한다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A
from test.integration.test_settlement_ledger_pg import (
    _deposit,
    _expected,
    _headers,
    _post,
    _report,
)
from test.integration.test_settlement_ledger_pg import (
    ledger as ledger,
)

pytestmark = pytest.mark.integration


def _correct(client, target, replacement=None, *, reason="원본 증빙과 금액 대조", token="owner"):
    return client.post(
        "/v1/finance/settlement-corrections",
        headers=_headers(token),
        json={
            "store_id": DB_STORE_A,
            "entry_id": target,
            "reason": reason,
            "replacement": replacement,
        },
    )


def test_statement_correction_keeps_deposits_and_original_evidence(ledger):
    client, admin, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    deposit = _post(client, _deposit("deposit-1", 900_000)).json()["entry_id"]
    replacement = _expected(fee_minor=50_000, expected_net_minor=900_000)
    corrected = _correct(client, original, replacement)
    assert corrected.status_code == 201, corrected.text
    current = corrected.json()["entry_id"]
    body = _report(client).json()
    assert len(body["lines"]) == 1
    line = body["lines"][0]
    assert line["expectation_id"] == current != original
    assert line["expected_net_minor"] == line["deposited_minor"] == 900_000
    assert line["status"] == "matched"
    assert [row["id"] for row in line["deposits"]] == [deposit]
    history = body["corrections"]
    assert len(history) == 1
    assert history[0]["replaces_entry_id"] == original
    assert history[0]["reason"] == "원본 증빙과 금액 대조"
    assert history[0]["previous_amount_minor"] == 925_000
    assert history[0]["amount_minor"] == 900_000
    assert history[0]["created_by"] == "led-owner"
    assert not history[0]["is_void"]
    assert (
        admin.execute(
            "SELECT amount_minor FROM settlement_ledger_entries WHERE id=%s", (original,)
        ).fetchone()["amount_minor"]
        == 925_000
    )
    replay = _correct(client, original, replacement)
    assert replay.status_code == 200, replay.text
    assert replay.json()["entry_id"] == current
    assert _correct(client, original, replacement, reason="다른 정정").status_code == 409


def test_deposit_correction_then_void_does_not_double_count(ledger):
    client, admin, _ = ledger
    _post(client, _expected())
    original = _post(client, _deposit("deposit-1", 900_000)).json()["entry_id"]
    corrected = _correct(client, original, _deposit("deposit-1", 925_000))
    assert corrected.status_code == 201, corrected.text
    current = corrected.json()["entry_id"]
    assert _report(client).json()["lines"][0]["deposited_minor"] == 925_000
    voided = _correct(client, current, reason="다른 매장의 입금")
    assert voided.status_code == 201, voided.text
    report = _report(client).json()
    assert report["lines"][0]["deposited_minor"] == 0
    assert len(report["corrections"]) == 2
    assert sum(row["is_void"] for row in report["corrections"]) == 1
    assert admin.execute("SELECT count(*) AS n FROM settlement_ledger_entries").fetchone()["n"] == 4
    assert _correct(client, current, reason="다른 매장의 입금").status_code == 200
    assert _correct(client, voided.json()["entry_id"]).status_code == 409
    assert _post(client, _deposit("deposit-1", 900_000)).status_code == 200
    assert _report(client).json()["lines"][0]["deposited_minor"] == 0


def test_unlinked_deposit_can_be_corrected_to_an_existing_statement(ledger):
    client, _, _ = ledger
    _post(client, _expected())
    original = _post(client, _deposit("deposit-1", 925_000, settles=None)).json()["entry_id"]
    corrected = _correct(client, original, _deposit("deposit-1", 925_000))
    assert corrected.status_code == 201, corrected.text
    report = _report(client).json()
    assert report["lines"][0]["status"] == "matched"
    assert report["unlinked_deposits"] == []


def test_voided_statement_releases_its_period_and_preserves_unlinked_deposit(ledger):
    client, _, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    _post(client, _deposit("deposit-1", 925_000))
    voided = _correct(client, original)
    assert voided.status_code == 201, voided.text
    report = _report(client).json()
    assert report["lines"] == []
    assert report["unlinked_deposits"][0]["reason"] == "settlement_not_found"
    assert _post(client, _expected("new-statement")).status_code == 201


@pytest.mark.parametrize("token", ["auditor", "staff", "other"])
def test_correction_rechecks_write_authority(ledger, token):
    client, admin, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    response = _correct(client, original, token=token)
    assert response.status_code == 403, response.text
    assert admin.execute("SELECT count(*) AS n FROM settlement_ledger_entries").fetchone()["n"] == 1


@pytest.mark.parametrize(
    "change", [{"source_ref": "other"}, {"currency": "USD"}, {"store_id": DB_STORE_B}]
)
def test_correction_cannot_change_the_source_identity_or_store(ledger, change):
    client, _, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    response = _correct(client, original, _expected(**change))
    assert response.status_code == 422, response.text


def test_invalid_replacement_leaves_the_original_effective(ledger):
    client, admin, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    response = _correct(client, original, _expected(expected_net_minor=10))
    assert response.status_code == 422, response.text
    assert _report(client).json()["lines"][0]["expectation_id"] == original
    assert admin.execute("SELECT count(*) AS n FROM settlement_ledger_entries").fetchone()["n"] == 1
    assert _correct(client, original, reason="  ").status_code == 422


def test_concurrent_identical_corrections_have_one_successor(ledger):
    client, admin, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: _correct(client, original), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json()["entry_id"] == responses[1].json()["entry_id"]
    assert admin.execute("SELECT count(*) AS n FROM settlement_ledger_entries").fetchone()["n"] == 2


def test_reconciliation_uses_one_snapshot_during_a_concurrent_correction(ledger, monkeypatch):
    from src.domain.interfaces.ports import SettlementActor
    from src.infrastructure.persistence import settlement_ledger_repository as repository

    client, _, service = ledger
    _post(client, _expected())
    original = _post(client, _deposit("deposit-1", 400_000)).json()["entry_id"]
    convert = repository._expectation
    corrected = []

    def during_read(row):
        if not corrected:
            receipt = service.record_deposit(
                SettlementActor(DB_TENANT_A, "led-owner", "owner", DB_STORE_A),
                **{
                    key: value
                    for key, value in _deposit("deposit-1", 925_000).items()
                    if key not in {"entry_kind", "deposited_at"}
                },
                deposited_at=datetime.fromisoformat("2026-10-03T09:30:00+09:00"),
                replaces_entry_id=original,
                reason="은행 증빙 정정",
            )
            corrected.append(receipt.entry_id)
        return convert(row)

    monkeypatch.setattr(repository, "_expectation", during_read)
    report = _report(client).json()
    assert report["lines"][0]["deposited_minor"] == 400_000
    assert [row["id"] for row in report["lines"][0]["deposits"]] == [original]
    assert report["corrections"] == []
    assert _report(client).json()["lines"][0]["deposited_minor"] == 925_000


def test_database_rejects_a_void_that_changes_the_original_amount(ledger):
    client, admin, _ = ledger
    original = _post(client, _deposit("deposit-1", 100, settles=None)).json()["entry_id"]
    row = dict(
        admin.execute("SELECT * FROM settlement_ledger_entries WHERE id=%s", (original,)).fetchone()
    )
    row.update(
        id=str(uuid4()),
        replaces_entry_id=original,
        correction_reason="철회",
        is_void=True,
        amount_minor=200,
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        admin.execute(
            sql.SQL("INSERT INTO settlement_ledger_entries ({}) VALUES ({})").format(
                sql.SQL(",").join(map(sql.Identifier, row)),
                sql.SQL(",").join(sql.Placeholder() for _ in row),
            ),
            tuple(row.values()),
        )


def test_application_role_cannot_delete_the_evidence(ledger, app_conn_factory):
    client, _, _ = ledger
    original = _post(client, _expected()).json()["entry_id"]
    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.current_tenant_id', %s, true)", (DB_TENANT_A,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM settlement_ledger_entries WHERE id=%s", (original,))


def test_statement_correction_preserves_an_existing_currency_warning(ledger):
    client, _, _ = ledger
    assert _post(client, _deposit("foreign-first", 100, currency="USD")).status_code == 201
    original = _post(client, _expected()).json()["entry_id"]
    response = _correct(client, original, _expected(fee_minor=50_000, expected_net_minor=900_000))
    assert response.status_code == 201, response.text
    line = _report(client).json()["lines"][0]
    assert line["status"] == "currency_mismatch"
    assert line["deposited_minor"] == 0
    assert line["expected_net_minor"] == 900_000
    assert line["deposits"][0]["counted"] is False
