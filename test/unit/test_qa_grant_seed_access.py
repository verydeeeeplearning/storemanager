"""QA grant preparation respects the production F06 entitlement boundary.

Grant GET runs through the real FastAPI router/service with its existing row
double. Onboarding requests use current body/domain/mock-adapter contracts.
This is not a PostgreSQL or browser test.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from src.domain.entities.onboarding import (
    BillingState,
    MapState,
    StoreEvent,
    StoreOnboardingState,
    transition_store,
)
from src.domain.services.feature_gate import entitlements_for
from src.infrastructure.api.grants import GrantDossierCreateBody
from src.infrastructure.api.onboarding import MapConfirmBody, MapSearchBody, SubscriptionCreateBody
from src.infrastructure.drivers.onboarding_mock import (
    MockMapSearchAdapter,
    MockPaymentGatewayAdapter,
)

from test.unit.api import test_grants_entitlements as grants


@pytest.fixture
def seed_module(monkeypatch):
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **_kwargs: None, raising=False)
    path = Path(__file__).resolve().parents[2] / "scripts/seed/seed_qa_screens.py"
    spec = importlib.util.spec_from_file_location("qa_grant_seed_candidate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(grants, "STORE", module.STORE_A)
    return module


class PreparationApi:
    def __init__(self, seed, *, vendor="mock", reject_payment=False, locked_readback=False):
        self.seed = seed
        self.vendor = vendor
        self.reject_payment = reject_payment
        self.locked_readback = locked_readback
        self.db = grants.Database(state=None, store_state=StoreOnboardingState.DRAFT)
        self.client = grants.client_for(self.db, store=seed.STORE_A)
        self.map_state = MapState.PENDING
        self.calls = []
        self.entitlement_reads = 0
        self.case_id = "cccccccc-1111-4111-8111-111111111111"

    def store(self):
        return {
            "id": self.seed.STORE_A,
            "name": "성수점",
            "address": "서울 성동구 성수동 1",
            "mapState": self.map_state,
            "onboardingState": self.db.store_state,
            "candidates": [{"placeRef": "mock-place-0"}],
        }

    def __call__(self, method, path, body=None, **_kwargs):
        self.calls.append((method, path, body))
        url = urlsplit(path)
        query = parse_qs(url.query)
        if url.path == "/v1/me/entitlements":
            assert method == "GET" and query == {"storeId": [self.seed.STORE_A]}
            self.entitlement_reads += 1
            rows = entitlements_for(
                tenant_id=self.seed.TENANT_A,
                store_tenant_id=self.seed.TENANT_A,
                store_onboarding_state=self.db.store_state,
                billing_state=self.db.state or "",
                role="ADMIN",
            )
            items = [{"feature": row.feature, "state": row.state} for row in rows]
            if self.locked_readback and self.entitlement_reads > 1:
                items = [{"feature": "F06", "state": "LOCKED_PAYMENT"}]
            return 200, {"storeId": self.seed.STORE_A, "items": items}
        if url.path == "/v1/billing/subscriptions/current":
            assert method == "GET"
            return 200, {
                "paymentVendor": self.vendor,
                "state": self.db.state or "PAYMENT_PENDING",
                "operationState": "IDLE",
            }
        if url.path == "/v1/onboarding/stores":
            return 200, {"items": [self.store()]}
        prefix = f"/v1/onboarding/stores/{self.seed.STORE_A}"
        if url.path == f"{prefix}/map-search":
            request = MapSearchBody.model_validate(body)
            candidates = MockMapSearchAdapter(env={"APP_ENV": "dev"}).search(query=request.query)
            assert candidates
            self.map_state = MapState.SUGGESTED
            return 200, self.store()
        if url.path == f"{prefix}/map-confirm":
            request = MapConfirmBody.model_validate(body)
            assert self.map_state == MapState.SUGGESTED and request.place_ref == "mock-place-0"
            self.map_state = MapState.CONFIRMED
            return 200, self.store()
        if url.path == "/v1/billing/subscriptions":
            request = SubscriptionCreateBody.model_validate(body)
            assert method == "POST" and self.map_state == MapState.CONFIRMED
            assert request.plan_ref == "qa-screen-local-only"
            assert request.payment_method_token.startswith("tok_qa_grants_")
            result = MockPaymentGatewayAdapter(env={"APP_ENV": "dev"}).register(
                tenant_id=self.seed.TENANT_A,
                payment_method_token=request.payment_method_token,
                plan_ref=request.plan_ref,
            )
            assert result.outcome.value == "SUCCEEDED"
            self.db.state = BillingState.DECLINED if self.reject_payment else BillingState.ACTIVE
            return 200, {"state": self.db.state}
        if url.path == f"{prefix}/commit":
            assert method == "POST" and body is None
            assert self.map_state == MapState.CONFIRMED and self.db.state == BillingState.ACTIVE
            self.db.store_state = transition_store(self.db.store_state, StoreEvent.CONFIRM)
            return 200, self.store()
        if url.path == f"/v1/grants/opportunities/{grants.OPPORTUNITY}":
            # Actual current F06 router, membership, entitlement and source read.
            response = self.client.get(path)
            return response.status_code, response.json()
        if url.path == f"/v1/grants/{grants.OPPORTUNITY}/dossiers":
            request = GrantDossierCreateBody.model_validate(body)
            assert str(request.store_id) == self.seed.STORE_A
            assert request.expected_source_version == grants._version(self.db.source)
            assert self.db.state == BillingState.ACTIVE
            assert self.db.store_state == StoreOnboardingState.ACTIVE
            return 201, {"data": {"case_id": self.case_id}}
        raise AssertionError(f"Unexpected QA preparation request: {method} {path}")


def test_initial_qa_draft_and_missing_payment_remain_denied_by_real_grant_api(seed_module):
    api = PreparationApi(seed_module)
    response = api.client.get(
        f"/v1/grants/opportunities/{grants.OPPORTUNITY}", params={"storeId": seed_module.STORE_A}
    )
    assert response.status_code == 403
    assert not any("FROM grants_catalog" in query for query in api.db.queries)
    api.db.store_state = StoreOnboardingState.ACTIVE
    assert (
        api.client.get(
            f"/v1/grants/opportunities/{grants.OPPORTUNITY}",
            params={"storeId": seed_module.STORE_A},
        ).status_code
        == 403
    )


def test_seed_prepares_mock_paid_active_store_before_real_grant_read(seed_module, monkeypatch):
    api = PreparationApi(seed_module)
    monkeypatch.setattr(seed_module, "call", api)
    assert seed_module.seed_dossier(grants.OPPORTUNITY, "unused-local-dsn") == {
        "grantDossierCaseId": api.case_id,
    }
    assert api.db.state == BillingState.ACTIVE and api.db.store_state == StoreOnboardingState.ACTIVE
    assert api.entitlement_reads == 2
    assert any("FROM grants_catalog" in query for query in api.db.queries)


def test_ready_store_seed_replay_does_not_repeat_onboarding_or_mock_payment(
    seed_module, monkeypatch
):
    api = PreparationApi(seed_module)
    api.db.store_state = StoreOnboardingState.ACTIVE
    api.db.state = BillingState.ACTIVE
    monkeypatch.setattr(seed_module, "call", api)
    assert seed_module.seed_dossier(grants.OPPORTUNITY, "unused-local-dsn") == {
        "grantDossierCaseId": api.case_id,
    }
    assert not any(method == "POST" and "/dossiers" not in path for method, path, _ in api.calls)


@pytest.mark.parametrize("vendor", ["toss", "", "unknown"])
def test_seed_refuses_non_mock_provider_before_any_write(seed_module, monkeypatch, vendor):
    api = PreparationApi(seed_module, vendor=vendor)
    monkeypatch.setattr(seed_module, "call", api)
    with pytest.raises(RuntimeError, match="mock"):
        seed_module.seed_dossier(grants.OPPORTUNITY, "unused-local-dsn")
    assert not any(method == "POST" for method, _, _ in api.calls)


@pytest.mark.parametrize("defect", ["reject_payment", "locked_readback"])
def test_seed_does_not_ignore_failed_preparation(seed_module, monkeypatch, defect):
    api = PreparationApi(seed_module, **{defect: True})
    monkeypatch.setattr(seed_module, "call", api)
    with pytest.raises(RuntimeError, match="QA grant"):
        seed_module.seed_dossier(grants.OPPORTUNITY, "unused-local-dsn")
    assert not any("/v1/grants/" in path for _, path, _ in api.calls)


def test_seed_does_not_claim_unknown_store_state_is_ready(seed_module, monkeypatch):
    api = PreparationApi(seed_module)
    api.db.store_state = "REVIEW_REQUIRED"
    monkeypatch.setattr(seed_module, "call", api)
    with pytest.raises(RuntimeError, match="QA grant"):
        seed_module.seed_dossier(grants.OPPORTUNITY, "unused-local-dsn")
    assert not any(method == "POST" for method, _, _ in api.calls)


def test_paid_access_is_prepared_before_any_paid_feature_seed_write(
    seed_module, monkeypatch, tmp_path
):
    """F08 customer cases are paid since P71-F056, so the API seed must run on a paid store."""
    order: list[str] = []
    monkeypatch.setattr(seed_module, "guard_qa_dsn", lambda dsn: None)
    monkeypatch.setattr(seed_module, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(seed_module, "OUT", tmp_path / "seed.json")
    monkeypatch.setattr(
        seed_module, "_prepare_qa_grant_access", lambda: order.append("prepare_paid_access")
    )
    monkeypatch.setattr(seed_module, "seed_via_api", lambda: order.append("seed_via_api") or {})
    monkeypatch.setattr(seed_module, "seed_via_sql", lambda dsn: order.append("seed_via_sql") or {})
    monkeypatch.setattr(sys, "argv", ["seed_qa_screens.py", "postgresql://qa"])

    seed_module.main()

    assert order.index("prepare_paid_access") < order.index("seed_via_api")
