"""P71-F024: 정산 대사 응답의 금지 주장 계약과 입력 API의 오류 계약.

저장소는 메모리 대역이다. PostgreSQL 동작은 `test_settlement_ledger_pg.py`가 확인한다.
여기서 고정하는 것은 다음 네 가지다.

1. 입금 확인 전에는 `cash_reconciled`, `settlement_complete` 같은 주장이 응답 값으로 나오지 않고,
   금지 목록에만 있다. `cash_reconciled`는 모든 입금이 일치해도 계속 금지다.
2. 마진 응답(`finance.py`)의 금지 목록과 이 응답의 금지 주장 낱말이 서로 같은 철자를 쓴다.
3. 새 경로는 `/v1/finance/` 아래에 있어 F05 플래그가 자동으로 잠근다.
4. 오류는 안정된 코드로 번역된다(권한 403, 충돌 409, 입력 거절 422).
"""

from __future__ import annotations

import ast
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.settlement_ledger import SettlementLedgerService
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.settlement_ledger import LedgerSlice, RecordedEntry
from src.domain.services.settlement_reconciliation import (
    CLAIM_CASH_RECONCILED,
    CLAIM_OPERATING_PROFIT,
    CLAIM_SETTLEMENT_COMPLETE,
)
from src.domain.value_objects.settlement import (
    DepositEntry,
    ExpectedSettlementEntry,
    SettlementEntryConflict,
    StoredDeposit,
    StoredExpectation,
)
from src.infrastructure.api.feature_flags import required_plan40_flag
from src.infrastructure.api.main import create_app

_NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_ROOT = Path(__file__).resolve().parents[3]
_FORBIDDEN = {CLAIM_CASH_RECONCILED, CLAIM_OPERATING_PROFIT, CLAIM_SETTLEMENT_COMPLETE}


def test_correction_requires_an_explicit_replacement_or_void():
    from pydantic import ValidationError
    from src.infrastructure.api.settlement_ledger import SettlementCorrectionBody

    with pytest.raises(ValidationError):
        SettlementCorrectionBody.model_validate(
            {
                "store_id": _STORE,
                "entry_id": _STORE,
                "reason": "입력 누락",
            }
        )


class MemoryStore:
    """저장소 대역. 같은 참조는 한 줄이고, 내용이 다르면 충돌한다."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str], tuple[str, Any]] = {}
        self.deny = False
        self.cutoffs: dict[str, int] = {}

    def read_business_day_cutoff(self, actor, *, store_id):
        self._guard()
        return self.cutoffs.get(store_id, 0)

    def resolve_expected_cutoff(self, actor, *, store_id, source_label_key, source_ref):
        self._guard()
        existing = self.rows.get(("expected_settlement", source_label_key, source_ref))
        return existing[1].cutoff_hour if existing else self.cutoffs.get(store_id, 0)

    def set_business_day_cutoff(self, actor, *, store_id, cutoff_hour, expected_cutoff_hour):
        self._guard()
        if self.read_business_day_cutoff(actor, store_id=store_id) != expected_cutoff_hour:
            raise SettlementEntryConflict()
        self.cutoffs[store_id] = cutoff_hour
        return cutoff_hour

    def _guard(self) -> None:
        if self.deny:
            raise PermissionDenied("not allowed")

    def _put(self, entry, entry_id, recorded_at, store_id) -> RecordedEntry:
        self._guard()
        key = (entry.kind.value, entry.source_label_key, entry.source_ref)
        if key in self.rows:
            stored_id, stored = self.rows[key]
            if stored.content_hash != entry.content_hash:
                raise SettlementEntryConflict()
            return RecordedEntry(
                stored_id,
                entry.kind,
                store_id,
                entry.source_label,
                entry.source_ref,
                recorded_at,
                deduplicated=True,
            )
        self.rows[key] = (entry_id, entry)
        return RecordedEntry(
            entry_id, entry.kind, store_id, entry.source_label, entry.source_ref, recorded_at
        )

    def record_expected(
        self, actor, *, store_id, entry: ExpectedSettlementEntry, entry_id, recorded_at
    ):
        return self._put(entry, entry_id, recorded_at, store_id)

    def record_deposit(self, actor, *, store_id, entry: DepositEntry, entry_id, recorded_at):
        return self._put(entry, entry_id, recorded_at, store_id)

    def read_range(self, actor, *, store_id, date_from: date, date_to: date) -> LedgerSlice:
        self._guard()
        expectations, deposits = [], []
        for stored_id, entry in self.rows.values():
            if isinstance(entry, ExpectedSettlementEntry):
                expectations.append(
                    StoredExpectation(
                        id=stored_id,
                        source_label=entry.source_label,
                        source_label_key=entry.source_label_key,
                        source_ref=entry.source_ref,
                        currency=entry.currency,
                        gross_minor=entry.gross_minor,
                        cancel_minor=entry.cancel_minor,
                        fee_minor=entry.fee_minor,
                        expected_net_minor=entry.expected_net_minor,
                        period_start_at=entry.period_start_at,
                        period_end_at=entry.period_end_at,
                        first_business_date=entry.first_business_date,
                        last_business_date=entry.last_business_date,
                        period_aligned=entry.period_aligned,
                        cutoff_hour=entry.cutoff_hour,
                        expected_deposit_on=entry.expected_deposit_on,
                    )
                )
            else:
                deposits.append(
                    StoredDeposit(
                        id=stored_id,
                        source_label=entry.source_label,
                        source_label_key=entry.source_label_key,
                        source_ref=entry.source_ref,
                        currency=entry.currency,
                        amount_minor=entry.amount_minor,
                        deposited_at=entry.deposited_at,
                        deposited_on=entry.deposited_on,
                        settles_label_key=entry.settles_label_key,
                        settles_ref=entry.settles_ref,
                    )
                )
        return LedgerSlice(tuple(expectations), tuple(deposits))


@pytest.fixture
def memory() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def client(memory: MemoryStore) -> TestClient:
    identity = ProductIdentity("t1", "owner-1", "owner", _STORE)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            settlement_ledger_service=SettlementLedgerService(memory, clock=lambda: _NOW),
        )
    )


def _headers():
    return {"Authorization": "Bearer t"}


def _statement(ref="stmt-1", **overrides):
    body = {
        "entry_kind": "expected_settlement",
        "store_id": _STORE,
        "source_label": "합성 카드사",
        "source_ref": ref,
        "currency": "KRW",
        "gross_minor": 1_000_000,
        "cancel_minor": 50_000,
        "fee_minor": 25_000,
        "expected_net_minor": 925_000,
        "period_start_at": "2026-10-01T00:00:00+09:00",
        "period_end_at": "2026-10-02T00:00:00+09:00",
    }
    return body | overrides


def _deposit(ref, amount, settles="stmt-1", **overrides):
    body = {
        "entry_kind": "deposit",
        "store_id": _STORE,
        "source_label": "합성 은행",
        "source_ref": ref,
        "currency": "KRW",
        "amount_minor": amount,
        "deposited_at": "2026-10-03T09:30:00+09:00",
        "settles_label": "합성 카드사",
        "settles_ref": settles,
    }
    return body | overrides


def _post(client, body):
    return client.post("/v1/finance/settlement-entries", headers=_headers(), json=body)


def _report(client):
    return client.get(
        "/v1/finance/settlement-reconciliation",
        headers=_headers(),
        params={"store_id": _STORE, "date_from": "2026-10-01", "date_to": "2026-10-05"},
    )


def _string_values(value, found: set[str] | None = None) -> set[str]:
    found = set() if found is None else found
    if isinstance(value, dict):
        for item in value.values():
            _string_values(item, found)
    elif isinstance(value, list):
        for item in value:
            _string_values(item, found)
    elif isinstance(value, str):
        found.add(value)
    return found


STEPS = [
    ("nothing recorded", []),
    ("statement only", [_statement()]),
    ("partial deposit", [_statement(), _deposit("b1", 400_000)]),
    ("matched", [_statement(), _deposit("b1", 925_000)]),
    ("overdeposit", [_statement(), _deposit("b1", 925_001)]),
    ("foreign deposit first", [_deposit("bx", 5, "stmt-9", currency="USD"), _statement("stmt-9")]),
]


@pytest.mark.parametrize("name,bodies", STEPS, ids=[name for name, _ in STEPS])
def test_a_forbidden_claim_is_never_a_value_in_the_response(client, name, bodies) -> None:
    for body in bodies:
        assert _post(client, body).status_code in (200, 201)
    payload = _report(client).json()
    forbidden_list = payload.pop("forbidden_claims")
    assert CLAIM_CASH_RECONCILED in forbidden_list
    assert CLAIM_OPERATING_PROFIT in forbidden_list
    assert _string_values(payload).isdisjoint(_FORBIDDEN), (name, _string_values(payload))


@pytest.mark.parametrize(
    "name,bodies,released",
    [
        ("nothing recorded", [], False),
        ("statement only", [_statement()], False),
        ("partial deposit", [_statement(), _deposit("b1", 400_000)], False),
        ("overdeposit", [_statement(), _deposit("b1", 925_001)], False),
        ("matched", [_statement(), _deposit("b1", 925_000)], True),
    ],
)
def test_settlement_complete_is_released_only_by_a_full_match(name, bodies, released) -> None:
    memory = MemoryStore()
    identity = ProductIdentity("t1", "owner-1", "owner", _STORE)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            settlement_ledger_service=SettlementLedgerService(memory, clock=lambda: _NOW),
        )
    )
    for body in bodies:
        assert _post(client, body).status_code == 201
    forbidden = _report(client).json()["forbidden_claims"]
    assert (CLAIM_SETTLEMENT_COMPLETE not in forbidden) is released, name
    assert CLAIM_CASH_RECONCILED in forbidden


def test_the_margin_envelope_forbids_the_same_claim_words(client) -> None:
    """마진 응답은 정산 완료를 말하지 않는다. 두 응답이 같은 철자를 쓰는지 소스에서 대조한다."""
    tree = ast.parse((_ROOT / "src/infrastructure/api/finance.py").read_text(encoding="utf-8"))
    margin_claims: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "forbidden_claims":
            if isinstance(node.value, ast.Tuple):
                margin_claims |= {
                    item.value
                    for item in node.value.elts
                    if isinstance(item, ast.Constant) and isinstance(item.value, str)
                }
    assert margin_claims == _FORBIDDEN, margin_claims


def test_the_response_schema_names_the_forbidden_claims(client) -> None:
    schema = client.get("/openapi.json").json()["components"]["schemas"][
        "SettlementReconciliationDTO"
    ]
    items = schema["properties"]["forbidden_claims"]["items"]
    assert set(items["enum"]) == _FORBIDDEN
    assert schema["properties"]["evidence_basis"]["const"] == "owner_entered_statements"


@pytest.mark.parametrize(
    "method,path",
    [("POST", "/v1/finance/settlement-entries"), ("GET", "/v1/finance/settlement-reconciliation")],
)
def test_the_routes_are_locked_by_the_f05_guard(method, path) -> None:
    assert required_plan40_flag(method, path) == "F05_MARGIN_GUARD"


def test_a_repeated_row_is_200_a_changed_row_is_409(client) -> None:
    assert _post(client, _statement()).status_code == 201
    again = _post(client, _statement())
    assert again.status_code == 200 and again.json()["deduplicated"] is True
    changed = _post(client, _statement(fee_minor=24_000, expected_net_minor=926_000))
    assert changed.status_code == 409
    assert changed.json()["detail"] == "settlement_entry_conflict"


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"expected_net_minor": 1}, "net_does_not_add_up"),
        ({"currency": "ZZZ"}, "unsupported_currency"),
        ({"gross_minor": 10**14, "expected_net_minor": 10**14 - 75_000}, "amount_too_large"),
        (
            {
                "period_start_at": "2026-10-10T00:00:00+09:00",
                "period_end_at": "2026-10-11T00:00:00+09:00",
            },
            "period_in_future",
        ),
    ],
)
def test_input_errors_have_stable_reason_codes(client, overrides, reason) -> None:
    response = _post(client, _statement(**overrides))
    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "settlement_rejected", "reason": reason}


def test_a_period_without_a_timezone_is_rejected_by_the_schema(client) -> None:
    response = _post(
        client,
        _statement(period_start_at="2026-10-01T00:00:00", period_end_at="2026-10-02T00:00:00"),
    )
    assert response.status_code == 422


def test_amounts_must_be_integers_not_text_or_fractions(client) -> None:
    assert _post(client, _statement(gross_minor="1000000")).status_code == 422
    assert _post(client, _statement(gross_minor=1.5)).status_code == 422


def test_unknown_fields_and_unknown_entry_kinds_are_rejected(client) -> None:
    assert _post(client, _statement(note="x")).status_code == 422
    assert _post(client, _statement(entry_kind="payout")).status_code == 422


def test_a_denied_actor_gets_403_on_both_routes(client, memory) -> None:
    memory.deny = True
    assert _post(client, _statement()).status_code == 403
    assert _report(client).status_code == 403


def test_without_a_configured_service_both_routes_close_with_503(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.infrastructure.composition.settlement_ledger.config.state_db_dsn", lambda: None
    )
    identity = ProductIdentity("t1", "owner-1", "owner", _STORE)
    closed = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            settlement_ledger_service=None,
        )
    )
    # 기본 조립은 DB 설정이 없으면 None 이다.
    assert (
        closed.post(
            "/v1/finance/settlement-entries", headers=_headers(), json=_statement()
        ).status_code
        == 503
    )
    assert (
        closed.get(
            "/v1/finance/settlement-reconciliation",
            headers=_headers(),
            params={"store_id": _STORE, "date_from": "2026-10-01", "date_to": "2026-10-02"},
        ).status_code
        == 503
    )
