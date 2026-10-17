"""P71-F024: 정산 예정·입금 원장이 실제 PostgreSQL·HTTP 경계에서 지켜지는가.

입력은 전부 합성 값이다. 실제 카드사·배달 앱·은행 파일은 쓰지 않는다. 확인하는 것은 다음과 같다.

1. 입금이 두 번으로 나뉜 정산 한 건의 차이가 입금 행 id와 함께 조회된다(부분 입금).
2. 같은 입금 행을 다시 받아도, 동시에 받아도 한 줄만 생기고 합계가 늘지 않는다.
3. 통화가 다른 입금은 합계에 들어가지 않고, 정산 행이 있으면 입력 단계에서 거절된다.
4. 같은 원천의 정산 기간이 겹치면 거절하고, 영업일 경계에 맞지 않는 정산서는 경고한다.
5. 권한, 테넌트 격리, 행 추가 전용, 행 모양 제약이 DB에서 지켜진다.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports.settlement_ledger import SettlementActor
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.settlement_ledger import build_settlement_ledger_service

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)  # 서울 2026-10-10 12:00
CARD = "합성 카드사"
BANK = "합성 은행"


@pytest.fixture
def ledger(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES "
        "(%s,%s,'A','STORE_ACTIVE'),(%s,%s,'B','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    people = (
        ("owner", DB_TENANT_A, "led-owner", DB_STORE_A, "owner"),
        ("manager", DB_TENANT_A, "led-manager", DB_STORE_A, "store_manager"),
        ("auditor", DB_TENANT_A, "led-auditor", DB_STORE_A, "auditor"),
        ("staff", DB_TENANT_A, "led-staff", DB_STORE_A, "staff"),
        ("other", DB_TENANT_B, "led-other", DB_STORE_B, "owner"),
    )
    identities = {}
    for token, tenant_id, actor_id, store_id, role in people:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
        identities[token] = ProductIdentity(tenant_id, actor_id, role, store_id)
    service = build_settlement_ledger_service(app_conn_factory, clock=lambda: _NOW)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            settlement_ledger_service=service,
        )
    )
    return client, pg_admin, service


def _headers(token: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _expected(ref: str = "stmt-1", **overrides):
    body = {
        "entry_kind": "expected_settlement",
        "store_id": DB_STORE_A,
        "source_label": CARD,
        "source_ref": ref,
        "currency": "KRW",
        "gross_minor": 1_000_000,
        "cancel_minor": 50_000,
        "fee_minor": 25_000,
        "expected_net_minor": 925_000,
        "period_start_at": "2026-10-01T00:00:00+09:00",
        "period_end_at": "2026-10-02T00:00:00+09:00",
        "expected_deposit_on": "2026-10-03",
    }
    return body | overrides


def _deposit(ref: str, amount: int, settles: str | None = "stmt-1", **overrides):
    body = {
        "entry_kind": "deposit",
        "store_id": DB_STORE_A,
        "source_label": BANK,
        "source_ref": ref,
        "currency": "KRW",
        "amount_minor": amount,
        "deposited_at": "2026-10-03T09:30:00+09:00",
    }
    if settles is not None:
        body |= {"settles_label": CARD, "settles_ref": settles}
    return body | overrides


def _post(client, body, token: str = "owner"):
    return client.post("/v1/finance/settlement-entries", headers=_headers(token), json=body)


def _report(client, token: str = "owner", date_from="2026-10-01", date_to="2026-10-05", **query):
    return client.get(
        "/v1/finance/settlement-reconciliation",
        headers=_headers(token),
        params={"store_id": DB_STORE_A, "date_from": date_from, "date_to": date_to} | query,
    )


def _count(admin, kind: str | None = None) -> int:
    if kind is None:
        return admin.execute("SELECT count(*) AS n FROM settlement_ledger_entries").fetchone()["n"]
    return admin.execute(
        "SELECT count(*) AS n FROM settlement_ledger_entries WHERE entry_kind=%s", (kind,)
    ).fetchone()["n"]


def _line(report_json, ref: str = "stmt-1"):
    return next(line for line in report_json["lines"] if line["source_ref"] == ref)


# -- 1. 부분 입금 ------------------------------------------------------------------------------


def test_a_settlement_paid_in_two_deposits_shows_the_difference_with_both_row_ids(ledger):
    client, admin, _ = ledger
    statement = _post(client, _expected())
    assert statement.status_code == 201, statement.text
    first = _post(client, _deposit("bank-1", 400_000))
    second = _post(client, _deposit("bank-2", 300_000, deposited_at="2026-10-04T10:00:00+09:00"))
    assert (first.status_code, second.status_code) == (201, 201)

    response = _report(client)
    assert response.status_code == 200, response.text
    body = response.json()
    line = _line(body)
    assert line["status"] == "partially_deposited"
    assert line["expected_net_minor"] == 925_000
    assert line["deposited_minor"] == 700_000
    assert line["difference_minor"] == 225_000
    assert line["expectation_id"] == statement.json()["entry_id"]
    assert [d["id"] for d in line["deposits"]] == [
        first.json()["entry_id"],
        second.json()["entry_id"],
    ]
    assert line["confirmed_claims"] == []
    assert _count(admin) == 3

    # 남은 금액이 들어오면 일치로 바뀐다.
    assert _post(client, _deposit("bank-3", 225_000)).status_code == 201
    done = _line(_report(client).json())
    assert done["status"] == "matched"
    assert done["difference_minor"] == 0
    assert done["confirmed_claims"] == ["deposit_confirmed"]


def test_before_the_deposit_is_confirmed_no_forbidden_claim_is_released(ledger):
    client, _, _ = ledger
    _post(client, _expected())
    for step in (None, _deposit("bank-1", 400_000)):
        if step is not None:
            _post(client, step)
        body = _report(client).json()
        assert body["forbidden_claims"] == [
            "cash_reconciled",
            "operating_profit",
            "settlement_complete",
        ]
        assert body["evidence_basis"] == "owner_entered_statements"
        assert body["effect"] == "read_only"
    _post(client, _deposit("bank-2", 525_000))
    final = _report(client).json()
    assert final["forbidden_claims"] == ["cash_reconciled", "operating_profit"]


# -- 2. 중복 입금 행 재수신 ----------------------------------------------------------------------


def test_receiving_the_same_deposit_row_again_does_not_add_it_twice(ledger):
    client, admin, _ = ledger
    _post(client, _expected())
    first = _post(client, _deposit("bank-1", 400_000))
    again = _post(client, _deposit("bank-1", 400_000))
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["deduplicated"] is True
    assert again.json()["entry_id"] == first.json()["entry_id"]
    assert _count(admin, "deposit") == 1
    assert _line(_report(client).json())["deposited_minor"] == 400_000


def test_the_same_source_name_written_differently_is_the_same_deposit_row(ledger):
    client, admin, _ = ledger
    first = _post(client, _deposit("Bank-1", 400_000, source_label="Test Bank"))
    again = _post(client, _deposit("Bank-1", 400_000, source_label="  test bank "))
    assert again.status_code == 200
    assert again.json()["entry_id"] == first.json()["entry_id"]
    assert _count(admin, "deposit") == 1


def test_the_same_deposit_row_received_concurrently_is_stored_once(ledger):
    _, admin, service = ledger
    actor = SettlementActor(DB_TENANT_A, "led-owner", "owner", DB_STORE_A)

    def submit() -> bool:
        receipt = service.record_deposit(
            actor,
            store_id=DB_STORE_A,
            source_label=BANK,
            source_ref="bank-race",
            currency="KRW",
            amount_minor=123_000,
            deposited_at=datetime(2026, 10, 3, 0, 30, tzinfo=UTC),
        )
        return receipt.deduplicated

    with ThreadPoolExecutor(max_workers=6) as pool:
        flags = list(pool.map(lambda _: submit(), range(6)))
    assert flags.count(False) == 1 and flags.count(True) == 5
    assert _count(admin, "deposit") == 1


def test_the_same_reference_with_a_different_amount_is_a_conflict_not_an_overwrite(ledger):
    client, admin, _ = ledger
    _post(client, _deposit("bank-1", 400_000))
    conflict = _post(client, _deposit("bank-1", 400_001))
    assert conflict.status_code == 409
    assert conflict.json()["detail"] == "settlement_entry_conflict"
    stored = admin.execute(
        "SELECT amount_minor FROM settlement_ledger_entries WHERE entry_kind='deposit'"
    ).fetchall()
    assert [row["amount_minor"] for row in stored] == [400_000]

    _post(client, _expected())
    changed = _post(client, _expected(fee_minor=24_000, expected_net_minor=926_000))
    assert changed.status_code == 409


# -- 3. 통화 불일치 ------------------------------------------------------------------------------


def test_a_deposit_in_another_currency_for_an_existing_statement_is_rejected(ledger):
    client, admin, _ = ledger
    _post(client, _expected())
    response = _post(client, _deposit("bank-usd", 925_000, currency="USD"))
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "settlement_rejected",
        "reason": "currency_mismatch",
    }
    assert _count(admin, "deposit") == 0


def test_a_foreign_deposit_that_arrived_first_is_listed_but_never_counted(ledger):
    client, _, _ = ledger
    assert _post(client, _deposit("bank-usd", 925_000, "stmt-2", currency="USD")).status_code == 201
    _post(client, _expected("stmt-2"))
    body = _report(client).json()
    line = _line(body, "stmt-2")
    assert line["status"] == "currency_mismatch"
    assert line["deposited_minor"] == 0
    assert [(d["currency"], d["counted"]) for d in line["deposits"]] == [("USD", False)]
    assert line["confirmed_claims"] == []
    assert "settlement_complete" in body["forbidden_claims"]


def test_unsupported_or_malformed_amounts_are_rejected_before_storage(ledger):
    client, admin, _ = ledger
    bad_currency = _post(client, _expected(currency="ZZZ"))
    assert bad_currency.status_code == 422
    assert bad_currency.json()["detail"]["reason"] == "unsupported_currency"
    assert _post(client, _expected(gross_minor=1.5)).status_code == 422
    assert _post(client, _deposit("bank-1", 0)).status_code == 422
    assert _post(client, _expected(expected_net_minor=1)).json()["detail"]["reason"] == (
        "net_does_not_add_up"
    )
    assert _count(admin) == 0


# -- 4. 기간·영업일 ------------------------------------------------------------------------------


def test_overlapping_periods_from_the_same_source_are_rejected(ledger):
    client, admin, _ = ledger
    assert _post(client, _expected("stmt-1")).status_code == 201
    overlap = _post(
        client,
        _expected(
            "stmt-2",
            period_start_at="2026-10-01T12:00:00+09:00",
            period_end_at="2026-10-02T12:00:00+09:00",
        ),
    )
    assert overlap.status_code == 422
    assert overlap.json()["detail"]["reason"] == "period_overlap"
    adjacent = _post(
        client,
        _expected(
            "stmt-3",
            period_start_at="2026-10-02T00:00:00+09:00",
            period_end_at="2026-10-03T00:00:00+09:00",
        ),
    )
    assert adjacent.status_code == 201
    other_source = _post(client, _expected("stmt-9", source_label="합성 배달앱"))
    assert other_source.status_code == 201
    assert _count(admin, "expected_settlement") == 3


def test_a_calendar_day_statement_is_flagged_under_a_night_business_day(ledger):
    client, _, _ = ledger
    _post(client, _expected("calendar", business_day_cutoff_hour=5))
    aligned = _expected(
        "aligned",
        business_day_cutoff_hour=5,
        period_start_at="2026-10-03T05:00:00+09:00",
        period_end_at="2026-10-04T05:00:00+09:00",
        expected_deposit_on="2026-10-05",
    )
    assert _post(client, aligned).status_code == 201
    body = _report(client, date_from="2026-09-30", date_to="2026-10-04").json()
    calendar = _line(body, "calendar")
    assert (calendar["first_business_date"], calendar["last_business_date"]) == (
        "2026-09-30",
        "2026-10-01",
    )
    assert "period_misaligned" in calendar["warnings"]
    assert calendar["business_day_cutoff_hour"] == 5
    clean = _line(body, "aligned")
    assert (clean["first_business_date"], clean["last_business_date"]) == (
        "2026-10-03",
        "2026-10-03",
    )
    assert "period_misaligned" not in clean["warnings"]


def test_the_range_filter_uses_the_stored_business_days(ledger):
    client, _, _ = ledger
    _post(client, _expected("calendar", business_day_cutoff_hour=5))
    inside = _report(client, date_from="2026-09-30", date_to="2026-09-30").json()
    assert [line["source_ref"] for line in inside["lines"]] == ["calendar"]
    outside = _report(client, date_from="2026-10-02", date_to="2026-10-05").json()
    assert outside["lines"] == []


def test_a_deposit_just_after_midnight_belongs_to_that_calendar_day(ledger):
    client, _, _ = ledger
    # 서울 10-04 00:30 은 UTC 10-03 15:30 이다. 은행 날짜는 서울 달력일 10-04 이다.
    assert (
        _post(
            client,
            _deposit("bank-night", 1_000, None, deposited_at="2026-10-03T15:30:00+00:00"),
        ).status_code
        == 201
    )
    on_fourth = _report(client, date_from="2026-10-04", date_to="2026-10-04").json()
    assert [d["deposited_on"] for d in on_fourth["unlinked_deposits"]] == ["2026-10-04"]
    on_third = _report(client, date_from="2026-10-03", date_to="2026-10-03").json()
    assert on_third["unlinked_deposits"] == []


def test_a_deposit_for_an_older_statement_is_linked_even_if_the_statement_is_out_of_range(
    ledger,
):
    client, _, _ = ledger
    _post(client, _expected())
    _post(client, _deposit("bank-late", 925_000, deposited_at="2026-10-09T10:00:00+09:00"))
    body = _report(client, date_from="2026-10-08", date_to="2026-10-10").json()
    line = _line(body)
    assert line["status"] == "matched"
    assert body["unlinked_deposits"] == []


def test_unlinked_deposits_are_listed_and_hold_back_settlement_complete(ledger):
    client, _, _ = ledger
    _post(client, _expected())
    _post(client, _deposit("bank-1", 925_000))
    _post(client, _deposit("bank-stray", 7_000, None))
    _post(client, _deposit("bank-ghost", 8_000, "stmt-404"))
    body = _report(client).json()
    reasons = {d["source_ref"]: d["reason"] for d in body["unlinked_deposits"]}
    assert reasons == {
        "bank-stray": "no_settlement_reference",
        "bank-ghost": "settlement_not_found",
    }
    assert "settlement_complete" in body["forbidden_claims"]


def test_a_period_in_the_future_and_a_too_long_range_are_rejected(ledger):
    client, _, _ = ledger
    future = _post(
        client,
        _expected(
            "future",
            period_start_at="2026-10-10T00:00:00+09:00",
            period_end_at="2026-10-11T00:00:00+09:00",
        ),
    )
    assert future.json()["detail"]["reason"] == "period_in_future"
    too_long = _report(client, date_from="2026-07-01", date_to="2026-09-03")
    assert too_long.status_code == 422
    reversed_range = _report(client, date_from="2026-10-05", date_to="2026-10-01")
    assert reversed_range.status_code == 422


# -- 5. 권한·격리·DB 제약 ---------------------------------------------------------------------


def test_roles_and_tenants_are_enforced(ledger):
    client, admin, _ = ledger
    _post(client, _expected())
    assert _post(client, _deposit("bank-1", 1), token="staff").status_code == 403
    assert _post(client, _deposit("bank-1", 1), token="auditor").status_code == 403
    assert _post(client, _deposit("bank-1", 1), token="other").status_code == 403
    assert _report(client, token="staff").status_code == 403
    assert _report(client, token="other").status_code == 403
    audit = _report(client, token="auditor")
    assert audit.status_code == 200 and len(audit.json()["lines"]) == 1
    assert _post(client, _deposit("bank-1", 1), token="manager").status_code == 201
    assert _count(admin, "deposit") == 1


def test_another_tenant_never_reads_these_rows(ledger, app_conn_factory):
    client, admin, _ = ledger
    _post(client, _expected())
    other_store_report = client.get(
        "/v1/finance/settlement-reconciliation",
        headers=_headers("other"),
        params={"store_id": DB_STORE_B, "date_from": "2026-10-01", "date_to": "2026-10-05"},
    )
    assert other_store_report.status_code == 200
    assert other_store_report.json()["lines"] == []
    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.current_tenant_id', %s, true)", (DB_TENANT_B,))
        assert conn.execute("SELECT count(*) FROM settlement_ledger_entries").fetchone()[0] == 0
    assert _count(admin) == 1


def test_rows_cannot_be_updated(ledger):
    client, admin, _ = ledger
    _post(client, _expected())
    with pytest.raises(psycopg.errors.RestrictViolation):
        admin.execute("UPDATE settlement_ledger_entries SET amount_minor = amount_minor + 1")


def test_the_database_rejects_rows_with_the_wrong_shape(ledger):
    _, admin, _ = ledger
    base = (
        "INSERT INTO settlement_ledger_entries(id,tenant_id,store_id,entry_kind,source_label,"
        "source_label_key,source_ref,currency,amount_minor,content_hash,{cols},created_by) "
        "VALUES (%s,%s,%s,%s,'x','x','r','KRW',{amount},%s,{vals},'synthetic')"
    )
    digest = "a" * 64
    # 예정액이 총액 - 취소 - 수수료와 다르다.
    with pytest.raises(psycopg.errors.CheckViolation) as wrong_net:
        admin.execute(
            base.format(
                cols="gross_minor,cancel_minor,fee_minor,period_start_at,period_end_at,"
                "first_business_date,last_business_date,period_aligned,cutoff_hour",
                amount=999,
                vals="1000,0,0,'2026-10-01+09','2026-10-02+09','2026-10-01','2026-10-01',true,0",
            ),
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, "expected_settlement", digest),
        )
    assert wrong_net.value.diag.constraint_name == "settlement_expected_shape"
    # 입금일이 서울 달력일과 다르다.
    with pytest.raises(psycopg.errors.CheckViolation) as wrong_day:
        admin.execute(
            base.format(
                cols="deposited_at,deposited_on",
                amount=10,
                vals="'2026-10-03T15:30:00+00','2026-10-03'",
            ),
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, "deposit", digest),
        )
    assert wrong_day.value.diag.constraint_name == "settlement_deposit_shape"
    # 입금 행에 정산 행의 열이 섞여 있다.
    with pytest.raises(psycopg.errors.CheckViolation) as mixed:
        admin.execute(
            base.format(
                cols="deposited_at,deposited_on,gross_minor",
                amount=10,
                vals="'2026-10-03T00:30:00+00','2026-10-03',5",
            ),
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, "deposit", digest),
        )
    assert mixed.value.diag.constraint_name == "settlement_deposit_shape"
    # 정산 참조는 원천 이름과 함께 있어야 한다.
    with pytest.raises(psycopg.errors.CheckViolation) as half_link:
        admin.execute(
            base.format(
                cols="deposited_at,deposited_on,settles_ref",
                amount=10,
                vals="'2026-10-03T00:30:00+00','2026-10-03','stmt-1'",
            ),
            (str(uuid4()), DB_TENANT_A, DB_STORE_A, "deposit", digest),
        )
    assert half_link.value.diag.constraint_name == "settlement_deposit_shape"
    assert _count(admin) == 0


def test_a_duplicate_reference_is_stopped_by_the_database_too(ledger):
    client, admin, _ = ledger
    _post(client, _deposit("bank-1", 400_000))
    row = admin.execute(
        "SELECT * FROM settlement_ledger_entries WHERE entry_kind='deposit'"
    ).fetchone()
    with pytest.raises(psycopg.errors.UniqueViolation):
        admin.execute(
            "INSERT INTO settlement_ledger_entries(id,tenant_id,store_id,entry_kind,source_label,"
            "source_label_key,source_ref,currency,amount_minor,content_hash,deposited_at,"
            "deposited_on,created_by) VALUES (%s,%s,%s,'deposit',%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                row["tenant_id"],
                row["store_id"],
                row["source_label"],
                row["source_label_key"],
                row["source_ref"],
                row["currency"],
                row["amount_minor"],
                row["content_hash"],
                row["deposited_at"],
                row["deposited_on"],
                "synthetic",
            ),
        )
