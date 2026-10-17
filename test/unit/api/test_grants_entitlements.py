"""F06 current paid admission, with retained dossier reads using the same authority."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.onboarding import BillingState, StoreOnboardingState
from src.domain.errors import PermissionDenied
from src.infrastructure.api.grants import PostgresGrantService, _version, create_grant_router

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
OTHER_STORE = "bbbbbbbb-2222-2222-2222-222222222222"
CASE = "cccccccc-1111-1111-1111-111111111111"
OPPORTUNITY = "dddddddd-1111-1111-1111-111111111111"
CONSENT = "eeeeeeee-1111-1111-1111-111111111111"
NOW = datetime(2026, 9, 9, 12, tzinfo=UTC)
UNPAID = [None, *[state for state in BillingState if state != BillingState.ACTIVE]]
PREPARATION_ROUTES = ("create", "answers", "documents", "supplements")


class Database:
    """Row-bearing DB double; production RBAC, RLS setup and entitlement checks run."""

    def __init__(self, state=BillingState.ACTIVE, store_state=StoreOnboardingState.ACTIVE):
        self.state = state
        self.store_state = store_state
        self.rows = []
        self.queries = []
        self.writes = []
        self.artifacts = []
        self.tenant = None
        self.membership = True
        self.consent_active = True
        self.source = {
            "id": OPPORTUNITY,
            "tenant_id": None,
            "external_id": "official-grant",
            "title": "Grant",
            "source": "bizinfo",
            "source_url": "https://official.example/grant",
            "source_type": "official_api",
            "trust_level": "official",
            "injection_policy": "allow",
            "confidence": 0.95,
            "ttl_days": 30,
            "extracted_at": NOW,
            "biz_type": "food",
            "region": "Seoul",
            "apply_start": None,
            "apply_end": "20260930",
            "deadline": None,
        }
        self.case = {
            "case_id": CASE,
            "tenant_id": TENANT,
            "store_id": STORE,
            "opportunity_id": OPPORTUNITY,
            "opportunity_version": _version(self.source),
            "deadline": NOW + timedelta(days=20),
            "retention_until": NOW + timedelta(days=90),
            "state": "facts_needed",
            "version": 1,
            "created_at": NOW,
            "updated_at": NOW,
            "deep_agent_job_id": None,
            "source_ref": self.source["source_url"],
            "goal_ref": "goal:grant-preparation",
            "consent_ref": f"consent:{CONSENT}",
            "consent_record_id": CONSENT,
            "purpose": "grant_application_preparation",
            "created_by": "actor",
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
            assert self.tenant == TENANT, "entitlement must share request RLS scope"
            if sql.startswith(("INSERT", "UPDATE", "DELETE")):
                self.writes.append(sql)
                raise AssertionError("unexpected write")
            if "FROM tenant_memberships" in sql:
                self.rows = [{"store_id": STORE}] if self.membership else []
            elif "billing_subscriptions" in sql:
                if OTHER_STORE not in params:
                    self.rows = [
                        {"onboarding_state": self.store_state, "billing_state": self.state}
                    ]
            elif "FROM stores" in sql:
                self.rows = (
                    []
                    if OTHER_STORE in params
                    else [
                        {
                            "id": STORE,
                            "biz_type": "food",
                            "region": "Seoul",
                            "annual_revenue_krw": 1000000,
                            "employee_count": 3,
                        }
                    ]
                )
            elif "FROM grants_catalog" in sql:
                self.rows = [self.source]
            elif "FROM grant_dossier_cases" in sql:
                self.rows = [self.case]
            elif "FROM grant_dossier_questions" in sql:
                self.rows = [
                    {
                        "field_name": "employee_count",
                        "reason_ref": "missing-fact:employee-count",
                        "expected_schema_ref": "safe-fact-schema:employee-count",
                        "safe_fact_ref": None,
                    }
                ]
            elif "FROM grant_dossier_artifacts" in sql:
                self.rows = self.artifacts
            elif "FROM deep_agent_jobs" in sql:
                self.rows = (
                    [
                        {
                            "context_projection": {
                                "summary_ref": f"summary:dossier:{CASE}",
                                "facts": [],
                                "selected_refs": [],
                            }
                        }
                    ]
                    if "context_projection" in sql
                    else [{"status": "completed"}]
                )
            elif "FROM current_consent_records" in sql:
                assert params == (TENANT, CONSENT, "grant_application_preparation")
                self.rows = [{"present": 1}] if self.consent_active else []
            elif "FROM consent_records" in sql:
                assert params == (TENANT, CONSENT)
                self.rows = [
                    {
                        "subject_id": "actor",
                        "purpose": "grant_application_preparation",
                        "channel": "product",
                    }
                ]
            elif "pg_advisory_xact_lock" in sql:
                pass
            elif "FROM grant_dossier_" in sql:
                pass
            elif "FROM grant_requirement_confirmations" in sql:
                # 점주의 요건 확인(P71-F030 후보 3). 이 시험은 확인이 없는 매장을 다룬다.
                pass
            else:
                raise AssertionError(f"unexpected query: {sql}")
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


def client_for(db, role="owner", store=STORE):
    identity = ProductIdentity(TENANT, "actor", role, store)
    service = PostgresGrantService(db.connect, clock=lambda: NOW)
    app = FastAPI()
    app.include_router(
        create_grant_router(identity_resolver=lambda _token: identity, service=service)
    )
    return TestClient(app, headers={"Authorization": "Bearer same-token"})


def read(client, route="matches", store=STORE):
    if route == "matches":
        return client.get("/v1/grants/matches", params={"store_id": store})
    return client.get(f"/v1/grants/opportunities/{OPPORTUNITY}", params={"storeId": store})


def prepare(client, route):
    if route == "create":
        return client.post(
            f"/v1/grants/{OPPORTUNITY}/dossiers",
            json={
                "store_id": STORE,
                "expected_source_version": "a" * 64,
                "goal_ref": "goal:grant-preparation",
                "consent_ref": f"consent:{CONSENT}",
                "retention_until": (NOW + timedelta(days=90)).isoformat(),
                "idempotency_key": "same-key",
            },
        )
    paths = {
        "answers": (
            "answers",
            {
                "answers": [
                    {
                        "field": "employee_count",
                        "safe_fact_ref": "safe-fact:count",
                        "source_sha256": "b" * 64,
                    }
                ]
            },
        ),
        "documents": ("documents/document:approved:registration/select", {}),
        "supplements": (
            "supplements",
            {"request_ref": "manual-supplement:request", "recorded_at": NOW.isoformat()},
        ),
    }
    path, body = paths[route]
    return client.post(f"/v1/grants/dossiers/{CASE}/{path}", json={"expected_version": 1, **body})


@pytest.mark.parametrize("state", UNPAID)
@pytest.mark.parametrize("route", ["matches", "opportunity"])
def test_unpaid_live_matching_is_denied_before_profile_or_catalog_reads(state, route):
    db = Database(state)
    assert read(client_for(db), route).status_code == 403
    assert not any("FROM grants_catalog" in query for query in db.queries)
    assert not any("biz_type" in query for query in db.queries)
    assert db.writes == []


@pytest.mark.parametrize("state", UNPAID)
@pytest.mark.parametrize("route", PREPARATION_ROUTES)
def test_unpaid_preparation_is_denied_before_writes_or_cached_create_return(state, route):
    db = Database(state)
    assert prepare(client_for(db), route).status_code == 403
    assert db.writes == []
    assert not any("FROM consent_records" in query for query in db.queries)


@pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager", "auditor"])
@pytest.mark.parametrize("route", ["matches", "opportunity"])
def test_active_paid_matching_keeps_existing_read_roles(role, route):
    response = read(client_for(Database(), role=role), route)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("route", ["matches", "opportunity"])
def test_same_identity_rechecks_payment_each_request_after_cancellation(route):
    db = Database()
    client = client_for(db)
    assert read(client, route).status_code == 200
    db.state = BillingState.CANCELLED
    assert read(client, route).status_code == 403
    db.state = BillingState.ACTIVE
    assert read(client, route).status_code == 200


@pytest.mark.parametrize("route", PREPARATION_ROUTES)
@pytest.mark.parametrize("role", ["auditor", "staff"])
def test_payment_cannot_bypass_existing_write_roles(route, role):
    db = Database()
    assert prepare(client_for(db, role=role), route).status_code == 403
    assert db.queries == []


def test_paid_store_authority_and_active_membership_still_precede_entitlement():
    db = Database()
    client = client_for(db, role="store_manager")
    assert read(client, store=OTHER_STORE).status_code == 403
    assert not any("billing_subscriptions" in query for query in db.queries)
    db.membership = False
    assert read(client).status_code == 403
    assert not any("billing_subscriptions" in query for query in db.queries)


def test_active_payment_cannot_open_a_draft_store():
    db = Database(store_state=StoreOnboardingState.DRAFT)
    client = client_for(db)
    assert read(client).status_code == 403
    assert prepare(client, "create").status_code == 403
    assert db.writes == []


def test_retained_dossier_read_remains_available_but_new_preparation_actions_disappear():
    db = Database()
    client = client_for(db)
    before = client.get(f"/v1/grants/dossiers/{CASE}")
    assert before.status_code == 200, before.text
    assert "answer_safe_facts" in before.json()["available_actions"]
    db.state = BillingState.CANCELLED
    after = client.get(f"/v1/grants/dossiers/{CASE}")
    assert after.status_code == 200, after.text
    assert after.json()["data"] == before.json()["data"]
    assert after.json()["available_actions"] == ["cancel"]
    db.membership = False
    assert client.get(f"/v1/grants/dossiers/{CASE}").status_code == 403


def test_current_consent_closes_actions_while_retained_case_metadata_remains_readable():
    db = Database()
    client = client_for(db)
    before = client.get(f"/v1/grants/dossiers/{CASE}")
    assert before.status_code == 200
    assert "answer_safe_facts" in before.json()["available_actions"]
    db.consent_active = False
    after = client.get(f"/v1/grants/dossiers/{CASE}")
    assert after.status_code == 200
    retained = after.json()["data"]
    original = before.json()["data"]
    assert retained.pop("fact_eligibility_status") is None
    # This retained legacy source has no extracted requirement axes.
    assert original.pop("fact_eligibility_status") == "unknown"
    assert retained == original
    assert after.json()["available_actions"] == ["cancel"]
    assert db.writes == []


def test_product_identity_job_link_denies_before_starting_dossier_research():
    db = Database(BillingState.CANCELLED)
    service = PostgresGrantService(db.connect, clock=lambda: NOW)
    with pytest.raises(PermissionDenied, match="payment_required"):
        service.link_dossier_job(
            ProductIdentity(TENANT, "actor", "owner", STORE),
            case_id=CASE,
            expected_version=1,
            job_id="ffffffff-1111-1111-1111-111111111111",
        )
    assert not any("FROM deep_agent_jobs" in query for query in db.queries)
    assert db.writes == []


@pytest.mark.parametrize(
    ("state", "retained_action"),
    [
        ("draft_ready", "review_for_manual_submission"),
        ("ready_for_user_submission", "record_manual_submission"),
    ],
)
def test_cancelled_payment_retains_generated_artifacts_and_user_record_actions(
    state, retained_action
):
    db = Database(BillingState.CANCELLED)
    job = "ffffffff-1111-1111-1111-111111111111"
    db.case.update(state=state, deep_agent_job_id=job)
    db.artifacts = [
        {
            "artifact_version": 1,
            "content_ref": "artifact:dossier:retained",
            "schema_version": "v1",
            "field_evidence_map": {"employee_count": "safe-fact:count"},
            "citations": ["https://official.example/grant"],
            "conflict_refs": [],
            "policy_snapshot_ref": "policy-snapshot:grant",
            "deep_agent_job_id": job,
            "deep_agent_result_ref": "deep-agent-result:retained",
            "generated_at": NOW,
        }
    ]
    response = client_for(db).get(f"/v1/grants/dossiers/{CASE}")
    assert response.status_code == 200, response.text
    artifact = response.json()["data"]["artifacts"][0]
    assert artifact["content_ref"] == "artifact:dossier:retained"
    assert artifact["field_evidence_map"] == {"employee_count": "safe-fact:count"}
    assert set(response.json()["available_actions"]) == {retained_action, "cancel"}
    assert db.writes == []
