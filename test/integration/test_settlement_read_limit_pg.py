"""읽기 상한 때문에 일부 원장을 전체 금액이나 정산 완료로 표시하지 않는다."""

from datetime import datetime
from uuid import uuid4

import pytest
from src.domain.value_objects.settlement import build_deposit

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_settlement_corrections_pg import _correct
from test.integration.test_settlement_ledger_pg import (
    _NOW,
    BANK,
    CARD,
    _deposit,
    _expected,
    _post,
    _report,
)
from test.integration.test_settlement_ledger_pg import ledger as ledger

pytestmark = pytest.mark.integration


def _bulk_deposits(admin, count):
    rows = []
    for index in range(count):
        entry = build_deposit(
            source_label=BANK,
            source_ref=f"bank-{index}",
            currency="KRW",
            amount_minor=1,
            deposited_at=datetime.fromisoformat("2026-10-03T09:30:00+09:00"),
            now=_NOW,
            settles_label=CARD,
            settles_ref="stmt-1",
        )
        rows.append(
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                entry.kind.value,
                entry.source_label,
                entry.source_label_key,
                entry.source_ref,
                entry.currency,
                entry.amount_minor,
                entry.content_hash,
                entry.deposited_at,
                entry.deposited_on,
                entry.settles_label_key,
                entry.settles_ref,
                "led-owner",
                _NOW,
            )
        )
    with admin.transaction(), admin.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO settlement_ledger_entries "
            "(id,tenant_id,store_id,entry_kind,source_label,source_label_key,source_ref,currency,"
            "amount_minor,content_hash,deposited_at,deposited_on,settles_label_key,settles_ref,"
            "created_by,created_at) VALUES (" + ",".join(["%s"] * 16) + ")",
            rows,
        )


def _assert_incomplete_rejected(response):
    body = response.json()
    assert response.status_code == 422, {
        "status": response.status_code,
        "line_statuses": [line["status"] for line in body.get("lines", [])],
        "totals": body.get("totals"),
        "forbidden_claims": body.get("forbidden_claims"),
    }
    assert response.json() == {
        "detail": {"code": "settlement_rejected", "reason": "read_limit_exceeded"}
    }


def test_2001_deposits_cannot_hide_an_overdeposit_as_complete(ledger):
    client, admin, _ = ledger
    assert (
        _post(
            client,
            _expected(gross_minor=2000, cancel_minor=0, fee_minor=0, expected_net_minor=2000),
        ).status_code
        == 201
    )
    _bulk_deposits(admin, 2001)
    assert (
        admin.execute(
            "SELECT sum(amount_minor) AS amount FROM settlement_ledger_entries "
            "WHERE entry_kind='deposit'"
        ).fetchone()["amount"]
        == 2001
    )
    _assert_incomplete_rejected(_report(client))


@pytest.mark.parametrize("kind", ["dated", "expectation", "linked", "correction"])
def test_every_bounded_read_accepts_exact_limit_and_rejects_overflow(ledger, monkeypatch, kind):
    from src.infrastructure.persistence import settlement_ledger_repository as repository

    monkeypatch.setattr(repository, "MAX_ROWS", 2)
    client, _, _ = ledger
    if kind == "linked":
        assert _post(client, _expected()).status_code == 201
    for index in range(3):
        if kind == "expectation":
            response = _post(client, _expected(f"stmt-{index}", source_label=f"카드사 {index}"))
        else:
            response = _post(
                client,
                _deposit(
                    f"bank-{index}",
                    1,
                    settles="stmt-1" if kind == "linked" else None,
                    deposited_at=("2026-10-06" if kind == "linked" else "2026-10-03")
                    + "T09:30:00+09:00",
                ),
            )
        assert response.status_code == 201, response.text
        if kind == "correction":
            assert _correct(client, response.json()["entry_id"]).status_code == 201
        if index == 1:
            report = _report(client)
            assert report.status_code == 200, report.text
            body = report.json()
            if kind == "expectation":
                assert len(body["lines"]) == 2
            elif kind == "linked":
                assert len(body["lines"][0]["deposits"]) == 2
            elif kind == "correction":
                assert len(body["corrections"]) == 2
            else:
                assert len(body["unlinked_deposits"]) == 2
    _assert_incomplete_rejected(_report(client))
