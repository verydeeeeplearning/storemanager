"""BIL-01: exercise real finance/assistant paths with only a database double."""

from contextlib import nullcontext
from datetime import UTC, date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.assistant import QueryScope
from src.domain.entities.onboarding import BillingState, StoreOnboardingState
from src.domain.errors import PermissionDenied
from src.infrastructure.api.finance import PostgresFinanceService, create_finance_router
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.assistant.postgres_reader import PostgresStoreQueryReader

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
FOREIGN_STORE = "bbbbbbbb-2222-2222-2222-222222222222"
DAY = date(2026, 9, 9)
NOW = datetime(2026, 9, 9, 12, tzinfo=UTC)
UNPAID = [None, *[state for state in BillingState if state != BillingState.ACTIVE]]
WRITES = {
    "menu-costs": {
        "menu_id": "coffee",
        "name": "Coffee",
        "unit_cost_krw": 1000,
        "sell_price_krw": 5000,
    },
    "menu-variable-costs": {
        "menu_id": "coffee",
        "packaging_krw": 300,
        "supplies_krw": 100,
        "other_krw": 0,
    },
    "store-fixed-costs": {"monthly_fixed_cost_krw": 100000, "operating_days_per_month": 25},
    "sales-entries": {
        "menu_id": "coffee",
        "units_sold": 10,
        "business_date": DAY.isoformat(),
        "idempotency_key": "paid:sales",
    },
    "margin-observations": {
        "business_date": DAY.isoformat(),
        "idempotency_key": "paid:observation",
    },
}


class Database:
    """Small row-bearing DB double; authorization and calculation remain production code."""

    def __init__(self, state=BillingState.ACTIVE, store_state=StoreOnboardingState.ACTIVE):
        self.state = state
        self.store_state = store_state
        self.rows = []
        self.queries = []
        self.writes = []
        self.snapshot = None
        self.cached_sales = None
        self.cancel_after_input_read = False
        self.peers = {}
        self.tenant = None
        self.cost = {
            "id": "cost-1",
            "menu_id": "coffee",
            "name": "Coffee",
            "unit_cost_krw": 1000,
            "sell_price_krw": 5000,
            "priced": True,
            "store_id": STORE,
            "basis_kind": "menu_cost",
            "source": "user_input",
            "source_ref": "manual:owner",
            "effective_from": DAY,
            "created_at": NOW,
        }
        self.sale = {
            "id": "sale-1",
            "menu_id": "coffee",
            "units_sold": 10,
            "qty": 10,
            "amount": None,
            "source": "user_input",
            "source_row_id": None,
            "business_date": DAY,
            "sold_at": NOW,
            "ingested_at": NOW,
        }

    def connect(self):
        return nullcontext(self)

    def transaction(self):
        return nullcontext()

    def cursor(self, **_kwargs):
        return nullcontext(self)

    def execute(self, sql, params=()):
        self.queries.append(sql)
        self.rows = []
        if "set_config('app.tenant_id'" in sql:
            self.tenant = params[0]
        elif "set_config(" in sql:
            pass
        else:
            assert self.tenant == TENANT, "queries must share the request RLS scope"
            if sql.startswith("INSERT"):
                self.writes.append(sql)
                if "INSERT INTO margin_snapshots(" in sql:
                    columns = sql.split("(", 1)[1].split(")", 1)[0].split(",")
                    self.snapshot = dict(zip(columns, params, strict=True))
                    self.rows = [self.snapshot]
            elif "FROM tenant_memberships" in sql:
                self.rows = [{"store_id": STORE}]
            elif "SELECT id::text AS id FROM stores" in sql:
                self.rows = [
                    {"id": peer}
                    for peer, state in self.peers.items()
                    if "onboarding_state=%s" not in sql or state == params[-1]
                ]
            elif "onboarding_state" in sql:
                assert "FOR UPDATE" not in sql and "FOR SHARE" not in sql
                if FOREIGN_STORE not in params:
                    self.rows = [
                        {
                            "tenant_id": TENANT,
                            "onboarding_state": self.peers.get(params[1], self.store_state),
                            "billing_state": self.state,
                        }
                    ]
            elif "SELECT 1 FROM stores" in sql:
                self.rows = [] if FOREIGN_STORE in params else [{"?column?": 1}]
            elif "FROM stores" in sql:
                self.rows = []
            elif "FROM margin_snapshots" in sql:
                self.rows = [] if self.snapshot is None else [self.snapshot]
            elif "FROM margin_exceptions" in sql:
                self.rows = []
            elif "FROM menu_costs" in sql:
                self.rows = [self.cost]
            elif "FROM sales" in sql:
                if "idempotency_key" in sql:
                    self.rows = [] if self.cached_sales is None else [self.cached_sales]
                else:
                    self.rows = [self.sale]
                    if self.cancel_after_input_read:
                        self.state = BillingState.CANCELLED
            elif "FROM menu_variable_costs" in sql or "FROM store_fixed_costs" in sql:
                self.rows = []
            else:
                raise AssertionError(f"unhandled database query: {sql}")
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def client_for(db, role="owner", store=STORE):
    identity = ProductIdentity(TENANT, "actor", role, store)
    service = PostgresFinanceService(db.connect, clock=lambda: NOW)
    app = FastAPI()
    app.include_router(
        create_finance_router(identity_resolver=lambda _token: identity, service=service)
    )
    return TestClient(app, headers={"Authorization": "Bearer same-token"})


def get(client, route="margins", store=STORE):
    return client.get(f"/v1/finance/{route}", params={"store_id": store, "date": DAY.isoformat()})


def post(client, route):
    return client.post(f"/v1/finance/{route}", json={"store_id": STORE, **WRITES[route]})


@pytest.mark.parametrize("state", UNPAID)
@pytest.mark.parametrize("route", ["margins", "margin-trend"])
def test_unpaid_computed_reads_are_denied_before_reading_inputs(state, route):
    db = Database(state)
    response = get(client_for(db), route)
    assert response.status_code == 403
    assert not any("FROM menu_costs" in sql or "FROM sales" in sql for sql in db.queries)
    assert db.writes == []


@pytest.mark.parametrize("state", UNPAID)
@pytest.mark.parametrize("route", WRITES)
def test_unpaid_writes_are_denied_before_any_insert_or_cached_return(state, route):
    db = Database(state)
    db.cached_sales = {
        "id": "previous-sale",
        "store_id": STORE,
        "menu_id": "coffee",
        "units_sold": 10,
        "business_date": DAY,
    }
    response = post(client_for(db), route)
    assert response.status_code == 403
    assert db.writes == []


@pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager", "auditor"])
def test_paid_reads_preserve_existing_finance_roles(role):
    db = Database()
    response = get(client_for(db, role))
    assert response.status_code == 200
    assert response.json()["data"]["total_direct_cost_margin_krw"] == 40000


@pytest.mark.parametrize("route", WRITES)
def test_paid_writer_succeeds_through_real_service(route):
    db = Database()
    response = post(client_for(db, "store_manager"), route)
    assert response.status_code in {200, 201}, response.text
    assert db.writes


@pytest.mark.parametrize("role", ["auditor", "staff"])
def test_payment_does_not_grant_write_roles(role):
    db = Database()
    assert post(client_for(db, role), "menu-costs").status_code == 403
    assert db.writes == []


def test_active_payment_does_not_open_a_draft_store():
    db = Database(store_state=StoreOnboardingState.DRAFT)
    assert get(client_for(db)).status_code == 403
    assert post(client_for(db), "menu-costs").status_code == 403
    assert db.writes == []


@pytest.mark.parametrize(
    "peer_state",
    [
        StoreOnboardingState.DRAFT,
        StoreOnboardingState.FAILED_RETRYABLE,
        StoreOnboardingState.REVIEW_REQUIRED,
    ],
)
def test_an_incidental_draft_peer_does_not_close_an_active_paid_store(peer_state):
    db = Database()
    db.peers = {"aaaaaaaa-2222-2222-2222-222222222222": peer_state}
    response = get(client_for(db))
    assert response.status_code == 200
    assert response.json()["data"]["total_direct_cost_margin_krw"] == 40000
    assert response.json()["data"]["peer_baseline"] is None


def test_comparison_counts_only_eligible_peers_without_zero_filling():
    db = Database()
    db.peers = {
        "aaaaaaaa-2222-2222-2222-222222222222": StoreOnboardingState.DRAFT,
        "aaaaaaaa-3333-3333-3333-333333333333": StoreOnboardingState.ACTIVE,
    }
    response = get(client_for(db))
    assert response.status_code == 200
    baseline = response.json()["data"]["peer_baseline"]
    assert baseline["store_count"] == 1
    assert baseline["direct_cost_margin_rate"] == 0.8


def test_an_explicit_draft_assistant_target_is_still_denied():
    db = Database(store_state=StoreOnboardingState.DRAFT)
    reader = PostgresStoreQueryReader(db.connect, ProductIdentity(TENANT, "actor", "owner"))
    with pytest.raises(PermissionDenied):
        reader.margin_rates(QueryScope(TENANT, (STORE,)), (STORE,), DAY)


def test_foreign_store_is_denied_before_subscription_is_disclosed():
    db = Database()
    assert get(client_for(db, store=None), store=FOREIGN_STORE).status_code == 403
    assert not any("billing_subscriptions" in sql for sql in db.queries)


def test_cancellation_blocks_cached_observation_replay_with_the_same_token():
    db = Database()
    client = client_for(db)
    assert post(client, "margin-observations").status_code == 200
    assert post(client, "margin-observations").json()["deduplicated"] is True
    previous_writes = list(db.writes)
    db.state = BillingState.CANCELLED
    assert post(client, "margin-observations").status_code == 403
    assert db.writes == previous_writes


def test_observation_rechecks_current_entitlement_before_append():
    db = Database()
    db.cancel_after_input_read = True
    assert post(client_for(db), "margin-observations").status_code == 403
    assert db.writes == []


@pytest.mark.parametrize("state", UNPAID)
def test_assistant_cannot_bypass_paid_computed_reads(state):
    db = Database(state)
    reader = PostgresStoreQueryReader(db.connect, ProductIdentity(TENANT, "actor", "owner"))
    with pytest.raises(PermissionDenied):
        reader.margin_rates(QueryScope(TENANT, (STORE,)), (STORE,), DAY)
    assert not any("FROM menu_costs" in sql for sql in db.queries)
    assert db.writes == []


def test_paid_assistant_uses_the_same_finance_calculation():
    db = Database()
    reader = PostgresStoreQueryReader(db.connect, ProductIdentity(TENANT, "actor", "owner"))
    result = reader.margin_rates(QueryScope(TENANT, (STORE,)), (STORE,), DAY)
    assert result.rows[0].margin_rate == 0.8
    assert db.writes == []


def test_internal_computed_read_still_rejects_a_foreign_store():
    db = Database()
    reader = PostgresStoreQueryReader(db.connect, ProductIdentity(TENANT, "actor", "owner"))
    with pytest.raises(PermissionDenied):
        reader.margin_rates(QueryScope(TENANT, (FOREIGN_STORE,)), (FOREIGN_STORE,), DAY)
    assert not any("FROM menu_costs" in sql for sql in db.queries)


def test_campaign_opportunity_cannot_bypass_the_computed_finance_gate():
    db = Database(BillingState.CANCELLED)
    growth = PostgresGrowthService(db.connect, clock=lambda: NOW)
    with pytest.raises(PermissionDenied):
        growth.campaign_opportunity(
            ProductIdentity(TENANT, "actor", "owner"), store_id=STORE, business_date=DAY
        )
    assert db.writes == []
