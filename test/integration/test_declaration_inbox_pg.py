"""HQ02 real API/app-role PG: notification receipt is not work completion."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.main import create_app

from test.conftest import _ADMIN_DSN, _APP_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_hq_work_plan_authoring_pg import (
    _body,
    _create,
    _publish,
    _resolved,
    _review,
)

pytestmark = pytest.mark.integration
STORE_A2 = "aaaaaaaa-2222-4444-8888-aaaaaaaaaaaa"
HQ = "hq-author"


@pytest.fixture
def client(seed_tenants, pg_admin, monkeypatch):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'A2')", (STORE_A2, DB_TENANT_A)
    )
    identities = {
        "hq": ProductIdentity(DB_TENANT_A, HQ, "hq_admin"),
        "staff-a": ProductIdentity(DB_TENANT_A, "staff-a", "staff", DB_STORE_A),
        "staff-a2": ProductIdentity(DB_TENANT_A, "staff-a2", "staff", STORE_A2),
        "manager-a": ProductIdentity(DB_TENANT_A, "manager-a", "store_manager", DB_STORE_A),
        "auditor-a": ProductIdentity(DB_TENANT_A, "auditor-a", "auditor", DB_STORE_A),
        "hq-b": ProductIdentity(DB_TENANT_B, "hq-b", "hq_admin"),
        "staff-b": ProductIdentity(DB_TENANT_B, "staff-b", "staff", DB_STORE_B),
    }
    for identity in identities.values():
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES(%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), identity.tenant_id, identity.actor_id, identity.store_id, identity.role),
        )
    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    monkeypatch.setenv("DATABASE_URL", _APP_DSN)
    app = create_app(
        product_identity_resolver=lambda token: identities[token],
        plan40_feature_flags=Plan40FeatureFlags({"F02_OPERATION_SESSIONS": True}),
    )
    with TestClient(app, headers={"Authorization": "Bearer hq"}) as http:
        yield http


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _distribution(
    client, targets=(DB_STORE_A, STORE_A2), *, at=None, kind="opening", store_id=None
):
    body = _body()
    body["operationKind"] = kind
    draft_response = _create(client, body=body, store_id=store_id)
    assert draft_response.status_code == 201, draft_response.text
    draft = draft_response.json()
    review_response = _review(
        client,
        draft,
        targets=list(targets),
        at=at or (datetime.now(UTC) + timedelta(days=7)).isoformat(),
    )
    assert review_response.status_code == 201, review_response.text
    result = _publish(client, draft, review_response.json())
    assert result.status_code == 200, result.text
    return result.json()


def test_hq_list_store_inbox_and_explicit_receipt_are_separate_from_execution(client, pg_admin):
    sent = _distribution(client)
    listed = client.get("/v1/operations/distributions")
    assert listed.status_code == 200, listed.text
    summary = listed.json()["items"][0]
    assert summary["recipientStoreCount"] == 2
    assert summary["confirmedStoreCount"] == 0 and summary["unconfirmedStoreCount"] == 2
    assert summary["applicationScope"] == "all_tenant_stores"
    assert summary["effectivity"] == "scheduled"
    assert summary["acknowledgementScope"] == "distribution_receipt"
    inbox = client.get(
        "/v1/operations/distribution-inbox",
        params={"storeId": DB_STORE_A},
        headers=_headers("staff-a"),
    )
    assert inbox.status_code == 200, inbox.text
    assert inbox.json()["items"][0]["receipt"]["receiptState"] == "unconfirmed"
    detail = client.get(
        f"/v1/operations/distributions/{sent['distributionId']}",
        params={"storeId": DB_STORE_A},
        headers=_headers("staff-a"),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["declaration"]["contentSha256"] == sent["contentSha256"]
    path = f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements"
    body = {"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]}
    confirmed = client.post(path, json=body, headers=_headers("staff-a"))
    assert confirmed.status_code == 200, confirmed.text
    receipt = confirmed.json()
    assert receipt["actorId"] == "staff-a" and receipt["actorRole"] == "staff"
    assert receipt["membershipStoreId"] == DB_STORE_A
    assert receipt["scope"] == "distribution_receipt"
    assert client.post(path, json=body, headers=_headers("staff-a")).json() == receipt
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_acknowledgements").fetchone()["n"]
        == 1
    )
    summary = client.get("/v1/operations/distributions").json()["items"][0]
    assert summary["confirmedStoreCount"] == 1 and summary["unconfirmedStoreCount"] == 1
    for table in ("operation_sessions", "standard_confirmations"):
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


@pytest.mark.parametrize("token", ["staff-a", "manager-a", "auditor-a"])
def test_store_roles_cannot_list_hq_or_inspect_another_store(client, token):
    sent = _distribution(client)
    headers = _headers(token)
    assert client.get("/v1/operations/distributions", headers=headers).status_code == 403
    assert (
        client.get(
            "/v1/operations/distribution-inbox", params={"storeId": STORE_A2}, headers=headers
        ).status_code
        == 403
    )
    path = f"/v1/operations/distributions/{sent['distributionId']}"
    assert client.get(path, headers=headers).status_code == 403
    assert client.get(path, params={"storeId": STORE_A2}, headers=headers).status_code == 403
    own = client.get(path, params={"storeId": DB_STORE_A}, headers=headers)
    assert own.status_code == 200, own.text
    assert [t["storeId"] for t in own.json()["targets"]] == [DB_STORE_A]
    assert own.json()["targets"][0]["canAcknowledge"] is (token != "auditor-a")
    assert (
        client.post(
            path + "/acknowledgements",
            json={"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]},
            headers=_headers("auditor-a"),
        ).status_code
        == 403
    )


def test_cross_tenant_unknown_and_unnotified_targets_do_not_leak_content(client, app_conn_factory):
    sent = _distribution(
        client, targets=(DB_STORE_A,), at=(datetime.now(UTC) - timedelta(days=1)).isoformat()
    )
    path = f"/v1/operations/distributions/{sent['distributionId']}"
    assert client.get(path, headers=_headers("hq-b")).status_code == 404
    assert (
        client.get(path, params={"storeId": DB_STORE_B}, headers=_headers("staff-b")).status_code
        == 404
    )
    assert client.get(path, params={"storeId": DB_STORE_B}).status_code == 403
    own_empty = client.get(
        "/v1/operations/distribution-inbox",
        params={"storeId": STORE_A2},
        headers=_headers("staff-a2"),
    )
    assert own_empty.status_code == 200 and own_empty.json()["items"] == []
    assert (
        client.get(path, params={"storeId": STORE_A2}, headers=_headers("staff-a2")).status_code
        == 404
    )
    assert (
        client.post(
            path + "/acknowledgements",
            json={"storeId": STORE_A2, "expectedContentSha256": sent["contentSha256"]},
            headers=_headers("staff-a2"),
        ).status_code
        == 404
    )
    # Notification exclusion still does not exclude brand inheritance.
    resolved = _resolved(app_conn_factory, STORE_A2, datetime.now(UTC))
    assert resolved is not None and resolved.plan.content_sha256 == sent["contentSha256"]


def test_digest_mismatch_and_actor_time_spoofing_never_create_receipts(client, pg_admin):
    sent = _distribution(client)
    path = f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements"
    body = {"storeId": DB_STORE_A, "expectedContentSha256": "0" * 64}
    assert client.post(path, json=body, headers=_headers("staff-a")).status_code == 409
    body["expectedContentSha256"] = sent["contentSha256"]
    for field, value in [
        ("actorId", "someone-else"),
        ("actorRole", "hq_admin"),
        ("confirmedAt", "2020-01-01T00:00:00Z"),
        ("membershipId", str(uuid4())),
    ]:
        assert (
            client.post(path, json={**body, field: value}, headers=_headers("staff-a")).status_code
            == 422
        )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_acknowledgements").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("mutation", ["status='revoked'", f"store_id='{STORE_A2}'"])
def test_revoked_or_moved_member_cannot_replay_or_read_history(client, pg_admin, mutation):
    sent = _distribution(client)
    path = f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements"
    body = {"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]}
    first = client.post(path, json=body, headers=_headers("staff-a"))
    assert first.status_code == 200, first.text
    pg_admin.execute(f"UPDATE tenant_memberships SET {mutation} WHERE user_id='staff-a'")
    assert client.post(path, json=body, headers=_headers("staff-a")).status_code == 403
    assert (
        client.get(path, params={"storeId": DB_STORE_A}, headers=_headers("staff-a")).status_code
        == 403
    )
    history = client.get(path, params={"storeId": DB_STORE_A}).json()["items"]
    assert history == [first.json()]
    assert history[0]["membershipStoreId"] == DB_STORE_A


def test_duplicate_concurrent_clicks_converge_and_multiple_actors_count_one_store(client, pg_admin):
    sent = _distribution(client)
    path = f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements"
    body = {"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]}
    start = Barrier(2)

    def click():
        start.wait(timeout=10)
        return client.post(path, json=body, headers=_headers("staff-a"))

    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = [
            future.result(timeout=15) for future in [pool.submit(click), pool.submit(click)]
        ]
    assert left.status_code == right.status_code == 200
    assert left.json() == right.json()
    manager = client.post(path, json=body, headers=_headers("manager-a"))
    assert manager.status_code == 200 and manager.json()["actorId"] == "manager-a"
    assert manager.json()["receiptId"] != left.json()["receiptId"]
    summary = client.get("/v1/operations/distributions").json()["items"][0]
    assert summary["confirmedStoreCount"] == 1 and summary["unconfirmedStoreCount"] == 1
    detail = client.get(
        f"/v1/operations/distributions/{sent['distributionId']}",
        params={"storeId": DB_STORE_A},
        headers=_headers("staff-a"),
    ).json()
    assert detail["targets"][0]["confirmationCount"] == 2
    assert detail["targets"][0]["myConfirmation"] == left.json()
    assert detail["targets"][0]["firstConfirmation"] == left.json()
    assert detail["targets"][0]["canAcknowledge"] is False
    first_page = client.get(path, params={"storeId": DB_STORE_A, "limit": 1}).json()
    second_page = client.get(
        path, params={"storeId": DB_STORE_A, "limit": 1, "cursor": first_page["nextCursor"]}
    ).json()
    assert first_page["items"] == [manager.json()] and second_page["items"] == [left.json()]
    assert second_page["nextCursor"] is None
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_acknowledgements").fetchone()["n"]
        == 2
    )


def test_legacy_reached_without_actor_is_explicitly_unattributed(client, pg_admin):
    sent = _distribution(client)
    legacy_at = datetime(2020, 1, 1, tzinfo=UTC)
    pg_admin.execute(
        "UPDATE declaration_distribution_targets SET reached_at=%s WHERE store_id=%s",
        (legacy_at, DB_STORE_A),
    )
    path = f"/v1/operations/distributions/{sent['distributionId']}"
    target = client.get(path, params={"storeId": DB_STORE_A}).json()["targets"][0]
    assert target["receiptState"] == "legacy_unattributed"
    assert target["firstConfirmation"] is None and target["confirmationCount"] == 0
    summary = client.get("/v1/operations/distributions").json()["items"][0]
    assert summary["legacyUnattributedCount"] == 1 and summary["confirmedStoreCount"] == 0
    assert summary["unconfirmedStoreCount"] == 2
    confirmed = client.post(
        path + "/acknowledgements",
        json={"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]},
        headers=_headers("staff-a"),
    ).json()
    assert datetime.fromisoformat(confirmed["confirmedAt"]) > legacy_at
    assert (
        pg_admin.execute(
            "SELECT reached_at FROM declaration_distribution_targets WHERE store_id=%s",
            (DB_STORE_A,),
        ).fetchone()["reached_at"]
        == legacy_at
    )
    target = client.get(path, params={"storeId": DB_STORE_A}).json()["targets"][0]
    assert target["receiptState"] == "confirmed" and target["legacyReachedAt"] is None


def test_receipt_and_existing_mark_reached_share_one_transaction(client, pg_admin, monkeypatch):
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )

    sent = _distribution(client)
    original = PostgresDeclarationDistributions.mark_reached

    def fail_after_update(self, **kwargs):
        assert kwargs["cursor"] is not None
        original(self, **kwargs)
        raise RuntimeError("injected failure after legacy projection")

    monkeypatch.setattr(PostgresDeclarationDistributions, "mark_reached", fail_after_update)
    client._transport.raise_server_exceptions = False
    result = client.post(
        f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements",
        json={"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]},
        headers=_headers("staff-a"),
    )
    assert result.status_code == 500
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_acknowledgements").fetchone()["n"]
        == 0
    )
    assert (
        pg_admin.execute(
            "SELECT reached_at FROM declaration_distribution_targets WHERE store_id=%s",
            (DB_STORE_A,),
        ).fetchone()["reached_at"]
        is None
    )


def test_membership_revocation_is_ordered_against_in_flight_confirmation(
    client, pg_admin, monkeypatch
):
    import psycopg
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )

    sent = _distribution(client)
    original = PostgresDeclarationDistributions.mark_reached
    reached, release = Event(), Event()

    def pause(self, **kwargs):
        reached.set()
        assert release.wait(timeout=10)
        return original(self, **kwargs)

    monkeypatch.setattr(PostgresDeclarationDistributions, "mark_reached", pause)
    path = f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements"
    body = {"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, path, json=body, headers=_headers("staff-a"))
        try:
            assert reached.wait(timeout=10)
            with psycopg.connect(_ADMIN_DSN) as conn:
                conn.execute("SET LOCAL lock_timeout='250ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    conn.execute(
                        "UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'"
                    )
                conn.rollback()
        finally:
            release.set()
        assert pending.result(timeout=10).status_code == 200
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'")
    assert client.post(path, json=body, headers=_headers("staff-a")).status_code == 403


def test_scheduled_effectivity_store_override_and_pagination_remain_distinct(client):
    brand = _distribution(
        client, kind="opening", at=(datetime.now(UTC) - timedelta(days=1)).isoformat()
    )
    override = _distribution(client, targets=(DB_STORE_A,), kind="opening", store_id=DB_STORE_A)
    other = _distribution(client, kind="closing")
    page = client.get("/v1/operations/distributions", params={"limit": 2}).json()
    assert len(page["items"]) == 2 and page["nextCursor"] is not None
    next_page = client.get(
        "/v1/operations/distributions", params={"limit": 2, "cursor": page["nextCursor"]}
    ).json()
    combined = page["items"] + next_page["items"]
    assert {row["distributionId"] for row in combined} == {
        r["distributionId"] for r in (brand, override, other)
    }
    assert next_page["nextCursor"] is None
    by_id = {row["distributionId"]: row for row in combined}
    assert by_id[brand["distributionId"]]["effectivity"] == "effective"
    assert by_id[override["distributionId"]]["effectivity"] == "scheduled"
    assert by_id[override["distributionId"]]["applicationScope"] == "store"
    assert by_id[override["distributionId"]]["declarationStoreId"] == DB_STORE_A
    assert (
        client.get("/v1/operations/distributions", params={"cursor": "not-base64!"}).status_code
        == 422
    )


@pytest.mark.parametrize("identifier", [{}, 3, None])
def test_malformed_cursor_id_returns_422_not_server_error(client, identifier):
    import base64
    import json

    cursor = base64.urlsafe_b64encode(
        json.dumps(["2026-10-01T00:00:00+00:00", identifier]).encode()
    ).decode()
    client._transport.raise_server_exceptions = False
    response = client.get("/v1/operations/distributions", params={"cursor": cursor})
    assert response.status_code == 422, response.text


@pytest.mark.security
@pytest.mark.parametrize("db_role", ["app", "authenticated"])
def test_staff_raw_rls_reads_only_notified_own_store_declaration(client, pg_admin, db_role):
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    sent = _distribution(client, targets=(DB_STORE_A,))
    with pg_admin.transaction():
        pg_admin.execute(f"SET LOCAL ROLE {db_role}")
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(pg_admin)
        assert (
            pg_admin.execute("SELECT count(*) AS n FROM declaration_distributions").fetchone()["n"]
            == 1
        )
        assert (
            pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 1
        )
        assert (
            pg_admin.execute("SELECT count(*) AS n FROM operation_template_items").fetchone()["n"]
            == 1
        )
        assert pg_admin.execute(
            "SELECT store_id::text FROM declaration_distribution_targets"
        ).fetchall() == [{"store_id": DB_STORE_A}]
        GucTenantScope(DB_TENANT_A, actor_id="staff-a2", actor_role="staff").apply(pg_admin)
        for table in (
            "operation_templates",
            "operation_template_items",
            "declaration_distributions",
            "declaration_distribution_targets",
        ):
            assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0
        GucTenantScope(DB_TENANT_B, actor_id="staff-b", actor_role="staff").apply(pg_admin)
        assert (
            pg_admin.execute(
                "SELECT count(*) AS n FROM declaration_distributions WHERE distribution_id=%s",
                (sent["distributionId"],),
            ).fetchone()["n"]
            == 0
        )


@pytest.mark.security
def test_authenticated_cannot_forge_server_receipt_or_staff_reached_at(client, pg_admin):
    import psycopg
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    _distribution(client)
    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL ROLE authenticated")
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(pg_admin)
        assert (
            pg_admin.execute(
                "UPDATE declaration_distribution_targets SET reached_at=now() WHERE store_id=%s",
                (DB_STORE_A,),
            ).rowcount
            == 0
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with pg_admin.transaction():
                pg_admin.execute(
                    "INSERT INTO declaration_acknowledgements(tenant_id,receipt_id) VALUES(%s,%s)",
                    (DB_TENANT_A, str(uuid4())),
                )
        GucTenantScope(DB_TENANT_A, actor_id=HQ, actor_role="hq_admin").apply(pg_admin)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with pg_admin.transaction():
                pg_admin.execute(
                    "INSERT INTO declaration_acknowledgements(tenant_id,receipt_id) VALUES(%s,%s)",
                    (DB_TENANT_A, str(uuid4())),
                )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_acknowledgements").fetchone()["n"]
        == 0
    )
    assert (
        pg_admin.execute(
            "SELECT reached_at FROM declaration_distribution_targets WHERE store_id=%s",
            (DB_STORE_A,),
        ).fetchone()["reached_at"]
        is None
    )


@pytest.mark.security
def test_app_receipt_policy_rejects_another_actor_and_receipts_are_immutable(client, pg_admin):
    import psycopg
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    sent = _distribution(client)
    receipt = client.post(
        f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements",
        json={"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]},
        headers=_headers("staff-a"),
    ).json()
    with pg_admin.transaction():
        pg_admin.execute("SET LOCAL ROLE app")
        GucTenantScope(DB_TENANT_A, actor_id="manager-a", actor_role="store_manager").apply(
            pg_admin
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with pg_admin.transaction():
                pg_admin.execute(
                    "INSERT INTO declaration_acknowledgements(tenant_id,receipt_id,distribution_id,"
                    "store_id,actor_id,actor_role,membership_id,membership_store_id,"
                    "content_sha256) "
                    "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        DB_TENANT_A,
                        str(uuid4()),
                        sent["distributionId"],
                        STORE_A2,
                        "staff-a",
                        "staff",
                        receipt["membershipId"],
                        DB_STORE_A,
                        sent["contentSha256"],
                    ),
                )
        for sql in (
            "UPDATE declaration_acknowledgements SET actor_id='forged'",
            "DELETE FROM declaration_acknowledgements",
            "TRUNCATE declaration_acknowledgements",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with pg_admin.transaction():
                    pg_admin.execute(sql)
    # Even accidental future grants cannot bypass the immutable trigger.
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            pg_admin.execute("UPDATE declaration_acknowledgements SET confirmed_at=now()")


def test_staff_receipt_body_preserves_all_pinned_declaration_fields(client, app_conn_factory):
    # HQ01's manual authoring form intentionally exposes a subset. Existing
    # WorkPlan writers also publish rich declarations; their receipt detail must
    # preserve the same options, ordering and evidence requirements.
    from src.domain.entities.operation_session import (
        EvidenceKind,
        OperationEvidenceRule,
        OperationItemDefinition,
    )
    from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkGate, WorkPlan
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    def scoped_connect():
        conn = app_conn_factory()
        GucTenantScope(DB_TENANT_A, actor_id=HQ, actor_role="hq_admin").apply(conn)
        return conn

    items = tuple(
        OperationItemDefinition(
            item_id=key,
            label=key,
            required_role="staff",
            due_offset_minutes=30,
            severity_on_miss="warning",
            evidence_rule=OperationEvidenceRule((EvidenceKind.CHECK,), 1),
            privacy_class="internal",
            depends_on=() if key == "z" else ("z",),
            standard_text="Review this pinned instruction",
            provisional=True,
            default_source="manual-hq",
        )
        for key in ("z", "a")
    )
    plan = WorkPlan(
        template_id=str(uuid4()),
        tenant_id=DB_TENANT_A,
        store_id=None,
        operation_kind="weekly-review",
        version=1,
        effective_from=datetime(2026, 10, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="weekly",
        items=items,
        created_by=HQ,
        recurrence=Recurrence.WEEKLY,
        recurrence_expr="MON",
        trigger_kind=TriggerKind.MANUAL,
        anchor=Anchor.BACKWARD,
        lead_days=(7, 2),
        gates=(WorkGate("z", "first check", "warn"), WorkGate("a", "second check", "block")),
    )
    PostgresStandardsWriter(scoped_connect).plant(plan)
    distribution_id = str(uuid4())
    PostgresDeclarationDistributions(scoped_connect).record(
        tenant_id=DB_TENANT_A,
        distribution_id=distribution_id,
        template_id=plan.template_id,
        template_version=1,
        effective_from=plan.effective_from,
        in_flight_policy="keep",
        distributed_by=HQ,
        target_store_ids=(DB_STORE_A,),
    )
    response = client.get(
        f"/v1/operations/distributions/{distribution_id}",
        params={"storeId": DB_STORE_A},
        headers=_headers("staff-a"),
    )
    assert response.status_code == 200, response.text
    actual = response.json()["declaration"]
    assert actual["contentSha256"] == plan.content_sha256
    assert actual["recurrence"] == "weekly" and actual["recurrenceExpr"] == "MON"
    assert actual["triggerKind"] == "manual" and actual["anchor"] == "backward"
    assert actual["leadDays"] == [7, 2]
    assert actual["gates"] == [
        {"gateId": "z", "condition": "first check", "onViolation": "warn"},
        {"gateId": "a", "condition": "second check", "onViolation": "block"},
    ]
    assert [item["itemId"] for item in actual["items"]] == ["z", "a"]
    assert actual["items"][1]["dependsOn"] == ["z"]
    for item in actual["items"]:
        assert item["provisional"] is True and item["defaultSource"] == "manual-hq"
        assert item["standardText"] == "Review this pinned instruction"
        assert item["evidenceRule"] == {
            "allowedKinds": ["check"],
            "minimumCount": 1,
            "acknowledgmentRequired": False,
        }
