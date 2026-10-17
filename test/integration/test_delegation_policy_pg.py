from __future__ import annotations

from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
)
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

NOW = datetime(2026, 7, 14, 3, 0, tzinfo=UTC)
OWNER = "delegation-owner"
HQ = "delegation-hq"
STAFF = "delegation-staff"
OTHER_OWNER = "delegation-other-owner"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _body(
    scope_kind: str,
    *,
    store_id: str | None = None,
    feature_id: str | None = None,
    expected_version: int = 0,
    idempotency_key: str,
    allowed: list[str] | None = None,
    denied: list[str] | None = None,
    recipients: int = 100,
) -> dict[str, object]:
    return {
        "scope_kind": scope_kind,
        **({"store_id": store_id} if store_id else {}),
        **({"feature_id": feature_id} if feature_id else {}),
        "expected_version": expected_version,
        "goal": f"goal:{scope_kind.lower()}",
        "thresholds": {"alert_krw": 100_000},
        "digest_schedule": ["08:00+09:00"],
        "escalation_chain": ["owner"],
        "allowed_a0_actions": allowed or [],
        "a1_bundle_limits": {"recipients": recipients},
        "forbidden_actions": denied or [],
        "retention_days": 30,
        "idempotency_key": idempotency_key,
    }


@pytest.fixture
def policy_client(seed_tenants, app_conn_factory, pg_admin):
    for tenant, actor, store, role in (
        (DB_TENANT_A, OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, HQ, None, "hq_admin"),
        (DB_TENANT_A, STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, OTHER_OWNER, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, actor, store, role),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, HQ, "hq_admin"),
        "staff": ProductIdentity(DB_TENANT_A, STAFF, "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, OTHER_OWNER, "owner", DB_STORE_B),
    }
    service = PostgresManagerService(app_conn_factory, now=lambda: NOW)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        manager_service=service,
    )
    return TestClient(app)


def test_policy_api_persists_cas_replay_and_compiled_precedence(policy_client, pg_admin):
    client = policy_client
    requests = (
        _body(
            "TENANT",
            idempotency_key="policy-tenant-1",
            allowed=["draft_reply", "notify_owner"],
            recipients=100,
        ),
        _body(
            "STORE",
            store_id=DB_STORE_A,
            idempotency_key="policy-store-1",
            denied=["notify_owner"],
            recipients=20,
        ),
        _body(
            "FEATURE",
            feature_id="F10",
            idempotency_key="policy-feature-1",
            allowed=["notify_owner", "summarize_campaign"],
            recipients=10,
        ),
        _body(
            "STORE_FEATURE",
            store_id=DB_STORE_A,
            feature_id="F10",
            idempotency_key="policy-store-feature-1",
            denied=["summarize_campaign"],
            recipients=5,
        ),
    )
    for body in requests:
        response = client.post("/v1/manager/policies", headers=_auth("owner"), json=body)
        assert response.status_code == 201, response.text

    replay = client.post("/v1/manager/policies", headers=_auth("owner"), json=requests[-1])
    stale = client.post(
        "/v1/manager/policies",
        headers=_auth("owner"),
        json={**requests[-1], "idempotency_key": "policy-store-feature-stale"},
    )
    listing = client.get(
        f"/v1/manager/policies?storeId={DB_STORE_A}&featureId=F10",
        headers=_auth("hq"),
    )

    assert replay.status_code == 201 and replay.json()["replayed"] is True
    assert stale.status_code == 409
    assert listing.status_code == 200, listing.text
    effective = listing.json()["effective"][0]
    assert effective["policy_refs"] and len(effective["policy_refs"]) == 4
    assert effective["allowed_a0_actions"] == ["draft_reply"]
    assert effective["forbidden_actions"] == ["notify_owner", "summarize_campaign"]
    assert effective["a1_bundle_limits"] == {"recipients": 5}
    assert effective["compiled_diff"]["allowed_a0_actions"] == ["draft_reply"]
    assert effective["compiled_authorization_digest"].startswith("sha256:")
    assert (
        pg_admin.execute("SELECT count(*) AS count FROM delegation_policy_versions").fetchone()[
            "count"
        ]
        == 4
    )


def test_policy_history_and_explicitly_delegated_hq_activation_are_append_only(
    policy_client,
):
    client = policy_client
    active = _body(
        "FEATURE",
        feature_id="F03",
        idempotency_key="policy-activation-v1",
        allowed=["activate_delegation_policy", "draft_schedule"],
    )
    candidate = {
        **_body(
            "FEATURE",
            feature_id="F03",
            expected_version=1,
            idempotency_key="policy-activation-v2",
            allowed=["activate_delegation_policy", "draft_schedule_v2"],
        ),
        "effective_from": "2026-07-15T03:00:00Z",
    }
    assert (
        client.post("/v1/manager/policies", headers=_auth("owner"), json=active).status_code == 201
    )
    assert (
        client.post("/v1/manager/policies", headers=_auth("owner"), json=candidate).status_code
        == 201
    )

    history = client.get("/v1/manager/policies", params={"featureId": "F03"}, headers=_auth("hq"))
    activation = {
        "target_version": 2,
        "expected_version": 2,
        "idempotency_key": "policy-activate-v2-now",
    }
    activated = client.post(
        "/v1/manager/policies/F03/activate",
        headers=_auth("hq"),
        json=activation,
    )
    replay = client.post(
        "/v1/manager/policies/F03/activate",
        headers=_auth("hq"),
        json=activation,
    )

    assert history.status_code == 200
    assert {item["version"] for item in history.json()["versions"]} == {1, 2}
    assert activated.status_code == replay.status_code == 200
    assert activated.json()["version"]["version"] == 3
    assert activated.json()["version"]["supersedes_version"] == 2
    assert activated.json()["version"]["effective_from"] == NOW.isoformat().replace("+00:00", "Z")
    assert activated.json()["effective"][0]["allowed_a0_actions"] == [
        "activate_delegation_policy",
        "draft_schedule_v2",
    ]
    assert replay.json()["replayed"] is True

    denied = _body(
        "FEATURE",
        feature_id="F02",
        idempotency_key="policy-hq-denied-v1",
        allowed=["draft_operation"],
    )
    assert (
        client.post("/v1/manager/policies", headers=_auth("owner"), json=denied).status_code == 201
    )
    assert (
        client.post(
            "/v1/manager/policies/F02/activate",
            headers=_auth("hq"),
            json={
                "target_version": 1,
                "expected_version": 1,
                "idempotency_key": "policy-hq-denied-activate",
            },
        ).status_code
        == 403
    )


@pytest.mark.security
def test_policy_api_and_rls_deny_staff_cross_tenant_and_mutation(policy_client, app_conn_factory):
    client = policy_client
    body = _body("FEATURE", feature_id="F01", idempotency_key="policy-security-1")
    created = client.post("/v1/manager/policies", headers=_auth("owner"), json=body)
    assert created.status_code == 201

    assert client.get("/v1/manager/policies", headers=_auth("staff")).status_code == 403
    assert client.post("/v1/manager/policies", headers=_auth("staff"), json=body).status_code == 403
    assert (
        client.get(f"/v1/manager/policies?storeId={DB_STORE_A}", headers=_auth("other")).status_code
        == 403
    )

    with app_conn_factory() as conn, conn.transaction():
        assert conn.execute("SELECT count(*) FROM delegation_policy_versions").fetchone()[0] == 0
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute("UPDATE delegation_policy_versions SET goal='tampered'")


@pytest.mark.security
def test_policy_store_composite_fk_and_revocation_overlay(seed_tenants, app_conn_factory, pg_admin):
    repo = PostgresDelegationPolicyRepository(app_conn_factory)
    policy_id = str(uuid5(NAMESPACE_URL, f"delegation:{DB_TENANT_A}:bad-store"))
    policy = create_delegation_policy_version(
        policy_id=policy_id,
        tenant_id=DB_TENANT_A,
        scope_kind=DelegationScope.STORE,
        store_id=DB_STORE_B,
        feature_id=None,
        version=1,
        goal="bad store",
        thresholds={},
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=(),
        a1_bundle_limits={},
        forbidden_actions=(),
        retention_days=None,
        effective_from=NOW,
        expires_at=None,
        created_by=OWNER,
        approved_by=OWNER,
        supersedes_version=None,
    )
    with pytest.raises(ForeignKeyViolation):
        repo.create_version(
            policy,
            expected_version=0,
            idempotency_key="policy-bad-store-1",
            request_hash="a" * 64,
            scope=GucTenantScope(DB_TENANT_A),
        )

    pg_admin.execute(
        "INSERT INTO delegation_policy_revocations("
        "id,tenant_id,revocation_epoch,forbidden_actions,reason_ref,created_by) "
        "VALUES (%s,%s,1,%s,'safety:test','operator')",
        (str(uuid4()), DB_TENANT_A, ["external_notify"]),
    )
    compiled = repo.compile(
        tenant_id=DB_TENANT_A,
        store_id=DB_STORE_A,
        feature_id="F01",
        now=NOW,
        scope=GucTenantScope(DB_TENANT_A),
    )
    assert compiled.revocation_epoch == 1
    assert compiled.forbidden_actions == ("external_notify",)
