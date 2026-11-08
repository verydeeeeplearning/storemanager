"""Actual product consent API must preserve events and enforce approved terms."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_ACTOR = "consent-subject"
_DIGEST = "a" * 64


@pytest.fixture
def consent_client(seed_tenants, pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (uuid4(), DB_TENANT_A, _ACTOR, DB_STORE_A),
    )
    pg_admin.execute(
        "INSERT INTO consent_term_revisions(id,tenant_id,purpose,channel,version,"
        "content_digest,source_ref,approval_ref,approval_state,approved_by,approved_at) "
        "VALUES (%s,%s,'service_terms','web','test-v1',%s,"
        "'https://terms.test/service-v1','test-only-approval','approved','test-operator',"
        "now()-interval '1 day')",
        (uuid4(), DB_TENANT_A, _DIGEST),
    )
    identity = ProductIdentity(DB_TENANT_A, _ACTOR, "staff", DB_STORE_A)
    # Share one ASGI portal while the concurrent handlers still use separate DB transactions.
    with TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: identity,
            control_plane_service=PostgresControlPlaneService(app_conn_factory),
        )
    ) as client:
        yield client


def _grant(**changes):
    return {
        "subjectId": _ACTOR,
        "purpose": "service_terms",
        "channel": "web",
        "version": "test-v1",
        "status": "granted",
        "contentDigest": _DIGEST,
        "idempotencyKey": "grant-1",
        "expectedEventId": None,
        **changes,
    }


def test_product_writes_an_immutable_event(consent_client, pg_admin):
    created = consent_client.post(
        "/v1/control/consents",
        headers={"authorization": "Bearer subject"},
        json=_grant(),
    )
    assert created.status_code == 201, created.text
    events = pg_admin.execute("SELECT * FROM consent_event_history").fetchall()
    assert len(events) == 1
    assert events[0]["event_type"] == "granted"


def _post(client, body):
    return client.post(
        "/v1/control/consents", headers={"authorization": "Bearer subject"}, json=body
    )


def _revoke(client, item, *, key="revoke-1"):
    return client.post(
        f"/v1/control/consents/{item['id']}/revoke",
        headers={"authorization": "Bearer subject"},
        json={"idempotencyKey": key, "expectedEventId": item["event_id"]},
    )


def test_product_grant_revoke_regrant_preserves_each_event_and_current_projection(
    consent_client, pg_admin
):
    granted = _post(consent_client, _grant()).json()["item"]
    revoked_response = _revoke(consent_client, granted)
    assert revoked_response.status_code == 200, revoked_response.text
    revoked = revoked_response.json()["item"]
    response = _post(
        consent_client, _grant(idempotencyKey="regrant", expectedEventId=revoked["event_id"])
    )
    assert response.status_code == 201, response.text
    regranted = response.json()["item"]
    assert granted["id"] == revoked["id"] == regranted["id"]
    history = consent_client.get(
        "/v1/control/consents/history", headers={"authorization": "Bearer subject"}
    ).json()["items"]
    assert [row["eventType"] for row in history] == ["granted", "revoked", "granted"]
    assert [row["eventSequence"] for row in history] == sorted(
        row["eventSequence"] for row in history
    )
    assert all(row["contentDigest"] == _DIGEST and row["actorId"] == _ACTOR for row in history)
    assert len({row["eventId"] for row in history}) == 3
    assert len({row["occurredAt"] for row in history}) == 3
    current = consent_client.get(
        "/v1/control/consents", headers={"authorization": "Bearer subject"}
    ).json()["items"]
    assert current == [regranted]
    assert pg_admin.execute("SELECT status,event_id FROM consent_current_projection").fetchone()[
        "event_id"
    ] == UUID(regranted["event_id"])


def test_replays_do_not_resurrect_revoked_consent_and_changed_commands_conflict(
    consent_client, pg_admin
):
    first = _post(consent_client, _grant())
    item = first.json()["item"]
    assert _post(consent_client, _grant()).json() == first.json()
    revoked = _revoke(consent_client, item)
    assert _revoke(consent_client, item).json() == revoked.json()
    assert _post(consent_client, _grant()).json() == first.json()
    assert _post(consent_client, _grant(status="objected")).status_code == 409
    assert _post(consent_client, _grant(idempotencyKey="stale-grant")).status_code == 409
    assert pg_admin.execute("SELECT count(*) AS n FROM consent_event_history").fetchone()["n"] == 2
    assert pg_admin.execute("SELECT status FROM consent_records").fetchone()["status"] == "revoked"


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_product_commands_are_serialized_by_subject_and_key(
    consent_client, pg_admin, same_key
):
    barrier = Barrier(2)

    def send(index):
        barrier.wait(timeout=5)
        return _post(consent_client, _grant(idempotencyKey="same" if same_key else f"race-{index}"))

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(send, range(2)))
    assert sorted(response.status_code for response in responses) == (
        [201, 201] if same_key else [201, 409]
    )
    assert pg_admin.execute("SELECT count(*) AS n FROM consent_event_history").fetchone()["n"] == 1
    if same_key:
        assert responses[0].json() == responses[1].json()


def test_approved_exact_terms_are_required_and_old_terms_fail_after_revision(
    consent_client, pg_admin
):
    for changes in ({"contentDigest": "b" * 64}, {"version": "missing"}, {"version": "draft-v1"}):
        response = _post(consent_client, _grant(**changes))
        assert response.status_code == 422, response.text
    pg_admin.execute(
        "INSERT INTO consent_term_revisions(id,tenant_id,purpose,channel,version,content_digest,"
        "source_ref,approval_ref,approval_state,approved_by,approved_at) "
        "VALUES (%s,%s,'service_terms','web','test-v2',%s,'https://terms.test/service-v2',"
        "'test-only-approval','approved','test-operator',now())",
        (uuid4(), DB_TENANT_A, "b" * 64),
    )
    assert _post(consent_client, _grant()).status_code == 422
    assert pg_admin.execute("SELECT count(*) AS n FROM consent_event_history").fetchone()["n"] == 0
    terms = consent_client.get(
        "/v1/control/consents/terms", headers={"authorization": "Bearer subject"}
    ).json()["items"]
    assert terms[0]["version"] == "test-v2"
    assert (
        _post(consent_client, _grant(version="test-v2", contentDigest="b" * 64)).status_code == 201
    )


def test_self_scope_and_revoked_membership_block_writes(consent_client, pg_admin):
    assert _post(consent_client, _grant(subjectId="someone-else")).status_code == 403
    assert (
        consent_client.get(
            "/v1/control/consents?subjectId=someone-else",
            headers={"authorization": "Bearer subject"},
        ).status_code
        == 403
    )
    granted = _post(consent_client, _grant()).json()["item"]
    pg_admin.execute("UPDATE tenant_memberships SET status='inactive' WHERE user_id=%s", (_ACTOR,))
    assert _revoke(consent_client, granted).status_code == 403
    assert _post(consent_client, _grant()).status_code == 403


def test_app_cannot_overwrite_managed_projection_or_immutable_events(
    consent_client, app_conn_factory
):
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    item = _post(consent_client, _grant()).json()["item"]
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, _ACTOR, "staff").apply(conn)
        with pytest.raises(
            psycopg.errors.InsufficientPrivilege, match="managed consent projection"
        ):
            conn.execute("UPDATE consent_records SET status='revoked' WHERE id=%s", (item["id"],))
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, _ACTOR, "staff").apply(conn)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "UPDATE consent_event_history SET event_type='revoked' WHERE event_id=%s",
                (item["event_id"],),
            )


def test_legacy_record_revocation_does_not_invent_past_events_or_approved_digest(
    consent_client, pg_admin
):
    record_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO consent_records(id,tenant_id,subject_id,purpose,channel,status,version) "
        "VALUES (%s,%s,%s,'old-purpose','web','granted','unrecorded-terms')",
        (record_id, DB_TENANT_A, _ACTOR),
    )
    assert pg_admin.execute("SELECT count(*) AS n FROM consent_event_history").fetchone()["n"] == 0
    revoked = _revoke(consent_client, {"id": record_id, "event_id": None})
    assert revoked.status_code == 200, revoked.text
    event = pg_admin.execute("SELECT * FROM consent_event_history").fetchone()
    assert event["event_type"] == "revoked"
    assert event["content_digest"] is None
    assert event["source_ref"] is None
    assert event["legacy_record_id"] is not None
