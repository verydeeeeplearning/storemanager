"""Upgrade actual pre-0119 data and reject superseded consent references."""

import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.grants import PostgresGrantService
from src.infrastructure.api.growth import PostgresGrowthService
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operation_sessions import PostgresOperationSessionService
from src.infrastructure.governance.consent import PostgresConsentStore
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateDispatchAuthorizationDenied,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_dossier_case_pg import (
    _OPPORTUNITY,
    _OWNER,
    _auth,
    _create_payload,
)
from test.integration.test_dossier_case_pg import (
    dossier_client as dossier_client,
)

pytestmark = pytest.mark.integration
_MIGRATIONS = Path("src/infrastructure/persistence/migrations")
_ACTOR = "consent-upgrade-subject"
#: 🔒 conftest 와 같은 로컬 기본값을 쓴다. 기본값 없이 읽으면 DB 가 없는 기계에서
#: 이 파일만 setup error 로 죽어 전체 스위트의 재현이 환경변수에 묶인다
#: (`test/harness/test_db_test_dsn_always_has_a_default.py`).
_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)


def _pg_available() -> bool:
    try:
        with psycopg.connect(_ADMIN_DSN, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


@pytest.fixture
def upgrade_database():
    if not _pg_available():
        pytest.skip("storeos-db 미가용 (STOREOS_TEST_ADMIN_DSN), 동의 업그레이드 시험 skip")
    params = conninfo_to_dict(_ADMIN_DSN)
    assert params["host"] in {"127.0.0.1", "localhost"}
    dbname = "test_consent_upgrade_" + uuid4().hex
    control = make_conninfo(**{**params, "dbname": "postgres"})
    with psycopg.connect(control, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    admin_dsn = make_conninfo(**{**params, "dbname": dbname})
    app_dsn = make_conninfo(**{**params, "dbname": dbname, "user": "app", "password": "app"})
    try:
        with psycopg.connect(admin_dsn, autocommit=True, row_factory=dict_row) as conn:
            for path in sorted(_MIGRATIONS.glob("*.sql")):
                if path.name < "0119":
                    conn.execute(path.read_text(encoding="utf-8"))
        yield admin_dsn, app_dsn
    finally:
        with psycopg.connect(control, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(dbname)))


def _term(conn, purpose, channel, version, digest, age):
    conn.execute(
        "INSERT INTO consent_term_revisions(id,tenant_id,purpose,channel,version,"
        "content_digest,source_ref,approval_ref,approval_state,approved_by,approved_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,'terms://synthetic','approval://synthetic',"
        "'approved','operator',clock_timestamp() - %s * interval '1 day')",
        (uuid4(), DB_TENANT_A, purpose, channel, version, digest, age),
    )


@pytest.mark.parametrize("legacy_record", [None, "granted", "revoked"])
def test_pre119_event_is_visible_and_revocable_without_inventing_its_digest(
    upgrade_database, legacy_record
):
    admin_dsn, app_dsn = upgrade_database
    event_id = uuid4()
    with psycopg.connect(admin_dsn, autocommit=True, row_factory=dict_row) as conn:
        conn.execute("INSERT INTO tenants(id,name) VALUES (%s,'upgrade')", (DB_TENANT_A,))
        conn.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
            "VALUES (%s,%s,%s,'staff','active')",
            (uuid4(), DB_TENANT_A, _ACTOR),
        )
        _term(conn, "service_terms", "web", "v1", "a" * 64, 2)
        conn.execute(
            "INSERT INTO consent_event_history(event_id,tenant_id,subject_id,purpose,channel,"
            "terms_version,event_type,actor_id,idempotency_key) "
            "VALUES (%s,%s,%s,'service_terms','web','v1','granted',%s,'old-grant')",
            (event_id, DB_TENANT_A, _ACTOR, _ACTOR),
        )
        if legacy_record:
            conn.execute(
                "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,"
                "version,status) "
                "VALUES (%s,%s,%s,'service_terms','web','v1',%s)",
                (uuid4(), DB_TENANT_A, _ACTOR, legacy_record),
            )
        original = dict(conn.execute("SELECT * FROM consent_event_history").fetchone())
        for path in sorted(_MIGRATIONS.glob("*.sql")):
            if path.name >= "0119":
                conn.execute(path.read_text(encoding="utf-8"))
        migrated = conn.execute("SELECT * FROM consent_event_history").fetchone()
        assert all(migrated[key] == value for key, value in original.items())
        assert migrated["content_digest"] is None and migrated["event_sequence"] is None
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: ProductIdentity(DB_TENANT_A, _ACTOR, "staff"),
            control_plane_service=PostgresControlPlaneService(lambda: psycopg.connect(app_dsn)),
        )
    )
    headers = {"Authorization": "Bearer synthetic"}
    current = client.get("/v1/control/consents", headers=headers).json()["items"]
    assert len(current) == 1 and current[0]["event_id"] == str(event_id)
    assert current[0]["content_digest"] is None
    assert current[0]["status"] == (legacy_record or "granted")
    revoked = client.post(
        f"/v1/control/consents/{current[0]['id']}/revoke",
        headers=headers,
        json={"idempotencyKey": "upgrade-revoke", "expectedEventId": str(event_id)},
    )
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["item"]["content_digest"] is None
    regranted = client.post(
        "/v1/control/consents",
        headers=headers,
        json={
            "subjectId": _ACTOR,
            "purpose": "service_terms",
            "channel": "web",
            "version": "v1",
            "status": "granted",
            "contentDigest": "a" * 64,
            "idempotencyKey": "upgrade-regrant",
            "expectedEventId": revoked.json()["item"]["event_id"],
        },
    )
    assert regranted.status_code == 201, regranted.text


@pytest.mark.parametrize("consumer", ["dossier", "operations", "marketing", "dispatch"])
def test_consumers_reject_v1_reference_after_v2_grant_is_revoked(
    seed_tenants, pg_admin, app_conn_factory, consumer
):
    purposes = {
        "dossier": ("grant_application_preparation", "product"),
        "operations": ("operation_evidence", "product"),
        "marketing": ("marketing", "kakao_friendtalk"),
        "dispatch": ("marketing", "kakao_friendtalk"),
    }
    purpose, channel = purposes[consumer]
    identity = ProductIdentity(DB_TENANT_A, _ACTOR, "staff", DB_STORE_A)
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'staff','active')",
        (uuid4(), DB_TENANT_A, _ACTOR),
    )
    _term(pg_admin, purpose, channel, "v1", "a" * 64, 2)
    store = PostgresConsentStore(app_conn_factory)

    def grant(version, digest, expected):
        event = store.append_event(
            identity,
            subject_id=_ACTOR,
            purpose=purpose,
            channel=channel,
            terms_version=version,
            event_type="granted",
            idempotency_key=version,
            content_digest=digest,
            expected_event_id=expected,
        )
        return store.product_item(identity, event)

    first = grant("v1", "a" * 64, None)
    _term(pg_admin, purpose, channel, "v2", "b" * 64, 1)
    second = grant("v2", "b" * 64, first["event_id"])
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, _ACTOR, "staff").apply(conn)
        assert conn.execute(
            "SELECT 1 FROM current_consent_records WHERE id=%s FOR SHARE", (second["id"],)
        ).fetchone()
    store.revoke_record(
        identity, second["id"], idempotency_key="revoke-v2", expected_event_id=second["event_id"]
    )
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, _ACTOR, "staff").apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            with pytest.raises(
                (PermissionDenied, InvalidValue, AggregateDispatchAuthorizationDenied)
            ):
                if consumer == "dossier":
                    PostgresGrantService._require_active_consent(
                        cur,
                        {
                            "tenant_id": DB_TENANT_A,
                            "consent_record_id": first["id"],
                            "purpose": purpose,
                        },
                    )
                elif consumer == "operations":
                    PostgresOperationSessionService._validate_consent(
                        cur,
                        identity=identity,
                        assignee_id=_ACTOR,
                        privacy_class="personal",
                        consent_ref=f"consent:{first['id']}",
                    )
                elif consumer == "marketing":
                    PostgresGrowthService._verify_marketing_consent(
                        cur, identity, _ACTOR, first["id"]
                    )
                else:
                    PostgresAggregateDispatchAuthorizer._validate_consent(
                        cur,
                        SimpleNamespace(tenant_id=DB_TENANT_A, target_ref=_ACTOR),
                        SimpleNamespace(consent_purpose=purpose, consent_channel=channel),
                    )


def test_new_dossier_cannot_use_legacy_grant_after_new_version_is_revoked(dossier_client):
    client, admin, factory = dossier_client
    purpose, channel = "grant_application_preparation", "product"
    _term(admin, purpose, channel, "v2", "b" * 64, 1)
    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    store = PostgresConsentStore(factory)
    event = store.append_event(
        identity,
        subject_id=_OWNER,
        purpose=purpose,
        channel=channel,
        terms_version="v2",
        event_type="granted",
        idempotency_key="dossier-v2",
        content_digest="b" * 64,
        expected_event_id=None,
    )
    item = store.product_item(identity, event)
    store.revoke_record(
        identity,
        item["id"],
        idempotency_key="dossier-revoke-v2",
        expected_event_id=item["event_id"],
    )
    opportunity = client.get(
        f"/v1/grants/opportunities/{_OPPORTUNITY}", headers=_auth(), params={"storeId": DB_STORE_A}
    ).json()["data"]
    response = client.post(
        f"/v1/grants/{_OPPORTUNITY}/dossiers",
        headers=_auth(),
        json=_create_payload(opportunity["source_version"]),
    )
    assert response.status_code == 403, response.text
