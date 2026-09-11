"""HQ01 real HTTP -> app-role PostgreSQL authoring, review and publication."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event, Thread
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.main import create_app

from test.conftest import _APP_DSN, DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
PREFIX = "/v1/operations/standards/drafts"
OWNER = "hq-author"
STORE_A2 = "aaaaaaaa-2222-4444-8888-aaaaaaaaaaaa"


@pytest.fixture
def client(seed_tenants, pg_admin, monkeypatch):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES(%s,%s,'A2')",
        (STORE_A2, DB_TENANT_A),
    )
    identities = {
        "test-hq": ProductIdentity(DB_TENANT_A, OWNER, "hq_admin"),
        "test-staff": ProductIdentity(DB_TENANT_A, "staff-a", "staff", DB_STORE_A),
        "test-manager": ProductIdentity(DB_TENANT_A, "manager-a", "store_manager", DB_STORE_A),
        "test-b": ProductIdentity(DB_TENANT_B, "owner-b", "owner"),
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
    with TestClient(app, headers={"Authorization": "Bearer test-hq"}) as http:
        yield http


def _body(label="Opening check"):
    return {
        "operationKind": "opening",
        "timezone": "Asia/Seoul",
        "calendarRule": "daily 09:00",
        "items": [
            {
                "itemId": "opening-area",
                "label": label,
                "requiredRole": "staff",
                "dueOffsetMinutes": 30,
                "severityOnMiss": "warning",
                "privacyClass": "internal",
                "evidenceRule": {
                    "allowedKinds": ["acknowledgment"],
                    "minimumCount": 1,
                    "acknowledgmentRequired": True,
                },
                "standardText": "Review the opening area before service.",
                "dependsOn": [],
            }
        ],
    }


def _create(client, *, draft_id=None, body=None, base=0, store_id=None):
    return client.post(
        PREFIX,
        json={
            "draftId": draft_id or str(uuid4()),
            "storeId": store_id,
            "expectedBaseVersion": base,
            "body": body or _body(),
        },
    )


def _review(client, draft, *, at="2026-10-01T09:00:00+09:00", targets=None):
    return client.post(
        f"{PREFIX}/{draft['draftId']}/reviews",
        json={
            "expectedRevision": draft["revision"],
            "expectedBodyDigest": draft["bodyDigest"],
            "effectiveFrom": at,
            "notificationStoreIds": targets or [DB_STORE_A],
            "inFlightPolicy": "keep",
        },
    )


def _publish(client, draft, review):
    return client.post(
        f"{PREFIX}/{draft['draftId']}/publish",
        json={
            "reviewId": review["reviewId"],
            "expectedDraftRevision": draft["revision"],
            "expectedReviewDigest": review["reviewDigest"],
            "expectedBaseVersion": draft["baseVersion"],
        },
    )


def test_empty_tenant_authors_first_brand_version_via_real_http(client, pg_admin):
    response = _create(client)
    assert response.status_code == 201, response.text
    draft = response.json()
    assert draft["revision"] == 1 and draft["baseVersion"] == 0
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 0
    reviewed = _review(client, draft)
    assert reviewed.status_code == 201, reviewed.text
    review = reviewed.json()
    assert review["publicationVersion"] == 1
    assert review["applicationScope"] == "all_tenant_stores"
    assert review["items"] == [{"itemId": "opening-area", "maturity": "M0", "canBlock": False}]
    published = _publish(client, draft, review)
    assert published.status_code == 200, published.text
    assert published.json()["templateVersion"] == 1
    assert published.json()["contentSha256"] == review["contentSha256"]
    row = pg_admin.execute("SELECT version,content_sha256 FROM operation_templates").fetchone()
    assert row["version"] == 1 and row["content_sha256"] == review["contentSha256"]
    targets = pg_admin.execute(
        "SELECT store_id::text,reached_at FROM declaration_distribution_targets"
    ).fetchall()
    assert targets == [{"store_id": DB_STORE_A, "reached_at": None}]


def _resolved(app_conn_factory, store_id, at):
    from psycopg.rows import dict_row
    from src.application.use_cases.resolve_work_plan import resolve_work_plan
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.persistence.work_plan_authoring import _CursorRepository

    with app_conn_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="hq_admin").apply(conn)
        return resolve_work_plan(
            repo=_CursorRepository(cur),
            tenant_id=DB_TENANT_A,
            store_id=store_id,
            operation_kind="opening",
            at=at,
        )


def test_incomplete_draft_is_persisted_but_review_is_refused_and_save_uses_cas(client, pg_admin):
    created = _create(client, body={"operationKind": "opening", "items": []})
    assert created.status_code == 201, created.text
    draft = created.json()
    assert set(draft["missingFields"]) == {"timezone", "calendar_rule", "items"}
    assert _review(client, draft).status_code == 422
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 0
    update = {"expectedRevision": 1, "body": _body()}
    saved = client.put(f"{PREFIX}/{draft['draftId']}", json=update)
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 2
    assert client.put(f"{PREFIX}/{draft['draftId']}", json=update).json() == saved.json()
    update["body"] = _body("Another value")
    assert client.put(f"{PREFIX}/{draft['draftId']}", json=update).status_code == 409


def test_exact_create_review_and_publish_replays_keep_identity_and_kst_instant(client, pg_admin):
    key = str(uuid4())
    first = _create(client, draft_id=key)
    assert first.status_code == 201, first.text
    draft = first.json()
    assert _create(client, draft_id=key).json() == draft
    assert _create(client, draft_id=key, body=_body("Changed")).status_code == 409
    first_review = _review(client, draft).json()
    utc_review = _review(client, draft, at="2026-10-01T00:00:00Z").json()
    assert utc_review == first_review
    assert pg_admin.execute("SELECT count(*) AS n FROM hq_work_plan_reviews").fetchone()["n"] == 1
    result = _publish(client, draft, first_review)
    assert result.status_code == 200, result.text
    assert _publish(client, draft, first_review).json() == result.json()
    changed = dict(first_review, reviewDigest="0" * 64)
    assert _publish(client, draft, changed).status_code == 409
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distributions").fetchone()["n"] == 1
    )


def test_future_effective_and_notification_outsider_use_the_real_resolver(client, app_conn_factory):
    draft = _create(client).json()
    review = _review(client, draft).json()
    assert {row["storeId"] for row in review["stores"]} == {DB_STORE_A, STORE_A2}
    assert all(row["layer"] == "brand" and not row["overridden"] for row in review["stores"])
    result = _publish(client, draft, review)
    assert result.status_code == 200, result.text
    at = datetime(2026, 10, 1, tzinfo=UTC)
    assert _resolved(app_conn_factory, STORE_A2, at - timedelta(seconds=1)) is None
    for store_id in (DB_STORE_A, STORE_A2):
        effective = _resolved(app_conn_factory, store_id, at)
        assert effective.layer.value == "brand"
        assert effective.plan.version == 1
        assert effective.plan.content_sha256 == result.json()["contentSha256"]


def test_existing_store_override_remains_effective_and_is_visible_in_review(
    client, app_conn_factory
):
    local = _create(client, store_id=STORE_A2, body=_body("Store override")).json()
    local_review = _review(client, local, targets=[STORE_A2]).json()
    local_publication = _publish(client, local, local_review)
    assert local_publication.status_code == 200, local_publication.text
    brand = _create(client).json()
    review = _review(client, brand).json()
    row = next(row for row in review["stores"] if row["storeId"] == STORE_A2)
    assert row["layer"] == "store" and row["overridden"]
    assert row["contentSha256"] == local_publication.json()["contentSha256"]
    assert _publish(client, brand, review).status_code == 200
    actual = _resolved(app_conn_factory, STORE_A2, datetime(2026, 10, 1, tzinfo=UTC))
    assert actual.overridden and actual.plan.template_id == local_publication.json()["templateId"]


def test_store_resolution_change_after_review_requires_a_new_review(client, pg_admin):
    brand = _create(client).json()
    old_review = _review(client, brand).json()
    local = _create(client, store_id=STORE_A2, body=_body("Store override")).json()
    assert (
        _publish(client, local, _review(client, local, targets=[STORE_A2]).json()).status_code
        == 200
    )
    assert _publish(client, brand, old_review).status_code == 409
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_templates WHERE store_id IS NULL"
        ).fetchone()["n"]
        == 0
    )
    renewed = _review(client, brand).json()
    assert renewed["reviewDigest"] != old_review["reviewDigest"]
    assert _publish(client, brand, renewed).status_code == 200


def test_changed_draft_and_advanced_head_cannot_publish_a_stale_review(client, pg_admin):
    first = _create(client).json()
    second = _create(client, body=_body("Competing author")).json()
    first_review, second_review = _review(client, first).json(), _review(client, second).json()
    assert _publish(client, first, first_review).status_code == 200
    assert _publish(client, second, second_review).status_code == 409
    next_draft = _create(client, base=1, body=_body("Next revision")).json()
    next_review = _review(client, next_draft).json()
    edited = client.put(
        f"{PREFIX}/{next_draft['draftId']}",
        json={
            "expectedRevision": 1,
            "body": _body("Edited after review"),
        },
    )
    assert edited.status_code == 200
    assert _publish(client, next_draft, next_review).status_code == 409
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 1
    # A historical successful command remains replayable after the current head check would change.
    assert _publish(client, first, first_review).status_code == 200


def test_hq_membership_targets_and_tenant_boundaries_are_enforced_at_write_time(client, pg_admin):
    for token in ("test-staff", "test-manager"):
        response = client.post(
            PREFIX,
            headers={"Authorization": f"Bearer {token}"},
            json={
                "draftId": str(uuid4()),
                "expectedBaseVersion": 0,
                "body": _body(),
            },
        )
        assert response.status_code == 403
    draft = _create(client).json()
    foreign = client.get(f"{PREFIX}/{draft['draftId']}", headers={"Authorization": "Bearer test-b"})
    assert foreign.status_code == 404
    assert _review(client, draft, targets=[DB_STORE_B]).status_code == 403
    assert pg_admin.execute("SELECT count(*) AS n FROM hq_work_plan_reviews").fetchone()["n"] == 0
    review = _review(client, draft).json()
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (OWNER,))
    assert _publish(client, draft, review).status_code == 403
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 0


@pytest.mark.parametrize("failure_point", ["header", "target"])
def test_intermediate_distribution_failure_rolls_back_the_entire_publication(
    client, pg_admin, monkeypatch, failure_point
):
    from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService

    draft = _create(client).json()
    review = _review(client, draft, targets=[DB_STORE_A, STORE_A2]).json()
    original = PostgresWorkPlanAuthoringService._record_distribution
    inserted = []

    class FailAfterInsert:
        def __init__(self, cur):
            self.cur = cur

        def __getattr__(self, name):
            return getattr(self.cur, name)

        def execute(self, sql, params):
            result = self.cur.execute(sql, params)
            matching = (
                sql.startswith("INSERT INTO declaration_distributions(")
                if failure_point == "header"
                else sql.startswith("INSERT INTO declaration_distribution_targets(")
            )
            if matching:
                inserted.append(self.cur.rowcount)
                assert (
                    self.cur.execute("SELECT count(*) AS n FROM operation_templates").fetchone()[
                        "n"
                    ]
                    == 1
                )
                raise RuntimeError("injected distribution failure")
            return result

    def faulty(cur, reviewed, distribution_id, actor_id):
        return original(FailAfterInsert(cur), reviewed, distribution_id, actor_id)

    monkeypatch.setattr(
        PostgresWorkPlanAuthoringService, "_record_distribution", staticmethod(faulty)
    )
    with pytest.raises(RuntimeError, match="injected distribution failure"):
        _publish(client, draft, review)
    assert inserted == [1]
    for table in (
        "operation_templates",
        "operation_template_items",
        "declaration_distributions",
        "declaration_distribution_targets",
        "hq_work_plan_publications",
    ):
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0
    assert pg_admin.execute("SELECT count(*) AS n FROM hq_work_plan_reviews").fetchone()["n"] == 1


def test_concurrent_first_version_publish_has_one_winner(client, pg_admin):
    one, two = _create(client).json(), _create(client, body=_body("Other author")).json()
    reviews = [_review(client, one).json(), _review(client, two).json()]
    barrier = Barrier(2)

    def publish(pair):
        barrier.wait(timeout=10)
        return _publish(client, pair[0], pair[1]).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        statuses = list(workers.map(publish, [(one, reviews[0]), (two, reviews[1])]))
    assert sorted(statuses) == [200, 409]
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 1
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM hq_work_plan_publications").fetchone()["n"] == 1
    )


def test_switch_is_rejected_before_any_distribution_write(client, pg_admin):
    draft = _create(client).json()
    response = client.post(
        f"{PREFIX}/{draft['draftId']}/reviews",
        json={
            "expectedRevision": 1,
            "expectedBodyDigest": draft["bodyDigest"],
            "effectiveFrom": "2026-10-01T00:00:00Z",
            "notificationStoreIds": [DB_STORE_A],
            "inFlightPolicy": "switch",
        },
    )
    assert response.status_code == 422
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distributions").fetchone()["n"] == 0
    )


def test_reverse_multiple_evidence_kinds_survive_review_and_storage(client, pg_admin):
    body = _body()
    body["items"][0]["evidenceRule"] = {
        "allowedKinds": ["photo", "check"],
        "minimumCount": 1,
        "acknowledgmentRequired": False,
    }
    draft = _create(client, body=body).json()
    review = _review(client, draft).json()
    published = _publish(client, draft, review)
    assert published.status_code == 200, published.text
    stored = pg_admin.execute(
        "SELECT allowed_evidence_kinds FROM operation_template_items"
    ).fetchone()
    assert stored["allowed_evidence_kinds"] == ["check", "photo"]


@pytest.mark.parametrize("invalid", ["oversize", "nul"])
def test_draft_storage_limits_are_explicit_422_not_database_500(client, pg_admin, invalid):
    body = _body()
    if invalid == "oversize":
        body["items"] = [
            dict(body["items"][0], itemId=f"item-{i}", standardText="한" * 4000) for i in range(100)
        ]
    else:
        body["items"][0]["label"] = "Opening\u0000check"
    response = _create(client, body=body)
    assert response.status_code == 422, response.text
    assert pg_admin.execute("SELECT count(*) AS n FROM hq_work_plan_drafts").fetchone()["n"] == 0


@pytest.mark.parametrize("collision", ["header", "targets"])
def test_distribution_identity_requires_exact_header_and_target_meaning(
    client, pg_admin, monkeypatch, collision
):
    from src.infrastructure.persistence.declaration_distributions import (
        _INSERT_DISTRIBUTION,
        _INSERT_TARGET,
    )
    from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService

    draft = _create(client).json()
    review = _review(client, draft).json()
    original = PostgresWorkPlanAuthoringService._record_distribution

    def conflicting(cur, reviewed, distribution_id, actor_id):
        at = reviewed.plan.effective_from
        cur.execute(
            _INSERT_DISTRIBUTION,
            (
                reviewed.draft.tenant_id,
                distribution_id,
                reviewed.plan.template_id,
                reviewed.plan.version,
                at + timedelta(days=1) if collision == "header" else at,
                "keep",
                actor_id,
                [STORE_A2] if collision == "targets" else list(reviewed.notification_store_ids),
            ),
        )
        if collision == "targets":
            cur.execute(_INSERT_TARGET, (reviewed.draft.tenant_id, distribution_id, STORE_A2))
        return original(cur, reviewed, distribution_id, actor_id)

    monkeypatch.setattr(
        PostgresWorkPlanAuthoringService, "_record_distribution", staticmethod(conflicting)
    )
    response = _publish(client, draft, review)
    assert response.status_code == 409, response.text
    for table in (
        "operation_templates",
        "declaration_distributions",
        "declaration_distribution_targets",
        "hq_work_plan_publications",
    ):
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


@pytest.mark.parametrize("writer_kind", ["port", "authenticated_raw"])
def test_legacy_brand_writer_cannot_commit_between_head_check_and_publication(
    client, pg_admin, admin_conn_factory, app_conn_factory, monkeypatch, writer_kind
):
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService

    first = _create(client).json()
    assert _publish(client, first, _review(client, first).json()).status_code == 200
    previous = _resolved(app_conn_factory, DB_STORE_A, datetime(2026, 10, 1, tzinfo=UTC)).plan
    next_draft = _create(client, base=1, body=_body("Second version")).json()
    next_review = _review(client, next_draft).json()
    head_checked, writer_started, writer_done = Event(), Event(), Event()
    interleaved = []
    thread_errors = []
    head_reads = []
    original_head = PostgresWorkPlanAuthoringService._head

    def observe(cur, draft):
        version = original_head(cur, draft)
        head_reads.append(version)
        # Pause after the FINAL head recheck, with all store parent locks held.
        # Raw brand INSERT has no store FK and must join the scope lock itself.
        if draft.draft_id == next_draft["draftId"] and len(head_reads) == 2:
            head_checked.set()
            assert writer_started.wait(10)
            interleaved.append(writer_done.wait(1))
        return version

    def legacy_write():
        try:
            assert head_checked.wait(10)
            writer_started.set()
            future = replace(
                previous, version=3, effective_from=previous.effective_from + timedelta(days=10)
            )
            if writer_kind == "port":
                PostgresStandardsWriter(admin_conn_factory).plant(future)
            else:
                from src.infrastructure.persistence.standards_writer import (
                    _INSERT_ITEM,
                    _INSERT_PLAN,
                )
                from src.infrastructure.persistence.tenant_scope import GucTenantScope

                with admin_conn_factory() as conn:
                    GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="hq_admin").apply(conn)
                    conn.execute("SET LOCAL ROLE authenticated")
                    conn.execute(_INSERT_PLAN, PostgresStandardsWriter._plan_row(future))
                    for position, item in enumerate(future.items):
                        conn.execute(
                            _INSERT_ITEM, PostgresStandardsWriter._item_row(future, item, position)
                        )
        except Exception as exc:
            thread_errors.append(exc)
        finally:
            writer_done.set()

    monkeypatch.setattr(PostgresWorkPlanAuthoringService, "_head", staticmethod(observe))
    worker = Thread(target=legacy_write)
    worker.start()
    try:
        response = _publish(client, next_draft, next_review)
    finally:
        worker.join(10)
    assert not worker.is_alive() and not thread_errors
    assert response.status_code == 200, response.text
    assert interleaved == [False], "legacy writer bypassed the publication scope lock"
    assert (
        pg_admin.execute("SELECT max(version) AS n FROM operation_templates").fetchone()["n"] == 3
    )


@pytest.mark.parametrize("table", ["drafts", "reviews", "publications"])
def test_authenticated_data_api_cannot_forge_server_authored_ledgers(
    client, admin_conn_factory, table
):
    import psycopg
    from psycopg.types.json import Jsonb
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    draft = _create(client).json()
    review = _review(client, draft).json()
    published = _publish(client, draft, review).json()
    if table == "publications":
        draft = _create(client, base=1, body=_body("Not published")).json()
        review = _review(client, draft).json()
    with admin_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="hq_admin").apply(conn)
        conn.execute("SET LOCAL ROLE authenticated")
        # Positive read control: this is a current HQ user in the right tenant,
        # not a blanket-denied anonymous/foreign identity.
        assert conn.execute("SELECT count(*) FROM hq_work_plan_drafts").fetchone()[0] >= 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            if table == "drafts":
                conn.execute(
                    "INSERT INTO hq_work_plan_drafts(tenant_id,draft_id,template_id,store_id,"
                    "operation_kind,base_version,revision,body,body_digest,created_by,updated_by) "
                    "SELECT tenant_id,%s,template_id,store_id,operation_kind,base_version,revision,"
                    "body,body_digest,'forged-author','forged-author' FROM hq_work_plan_drafts "
                    "WHERE tenant_id=%s AND draft_id=%s",
                    (str(uuid4()), DB_TENANT_A, draft["draftId"]),
                )
            elif table == "reviews":
                conn.execute(
                    "INSERT INTO hq_work_plan_reviews(tenant_id,review_id,draft_id,draft_revision,"
                    "review_digest,review_envelope,draft_body,reviewed_by) "
                    "SELECT tenant_id,%s,draft_id,draft_revision,review_digest,review_envelope,"
                    "draft_body,'forged-reviewer' FROM hq_work_plan_reviews "
                    "WHERE tenant_id=%s AND review_id=%s",
                    (str(uuid4()), DB_TENANT_A, review["reviewId"]),
                )
            else:
                conn.execute(
                    "INSERT INTO hq_work_plan_publications(tenant_id,draft_id,review_id,"
                    "command_digest,"
                    "template_id,template_version,content_sha256,distribution_id,effective_from,"
                    "published_by,receipt) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        DB_TENANT_A,
                        draft["draftId"],
                        review["reviewId"],
                        "f" * 64,
                        published["templateId"],
                        published["templateVersion"],
                        published["contentSha256"],
                        published["distributionId"],
                        published["effectiveFrom"],
                        "forged-publisher",
                        Jsonb({"status": "claimed_without_publication"}),
                    ),
                )


def test_keep_publication_preserves_a_real_open_session_pin_and_snapshot(client, pg_admin):
    body = _body()
    body["operationKind"] = "open"
    legacy_item = {
        key: value
        for key, value in body["items"][0].items()
        if key not in {"standardText", "dependsOn"}
    }
    template = client.post(
        "/v1/operations/templates",
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "effectiveFrom": "2026-09-01T00:00:00Z",
            "timezone": "Asia/Seoul",
            "calendarRule": "daily 09:00",
            "items": [legacy_item],
        },
    )
    assert template.status_code == 201, template.text
    scheduled = client.post(
        "/v1/operations/sessions",
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "businessDate": "2026-09-10",
            "templateVersion": 1,
            "dueAt": "2026-09-10T23:00:00Z",
            "assignments": [{"itemId": "opening-area", "assigneeId": "staff-a"}],
        },
    )
    assert scheduled.status_code == 201, scheduled.text
    session_id = scheduled.json()["data"]["sessionId"]
    opened = client.post(
        f"/v1/operations/sessions/{session_id}/open", params={"storeId": DB_STORE_A}
    )
    assert opened.status_code == 200, opened.text
    before = pg_admin.execute(
        "SELECT template_id,template_version,template_sha256,template_snapshot,lifecycle,version "
        "FROM operation_sessions WHERE session_id=%s",
        (session_id,),
    ).fetchone()
    assert before["lifecycle"] == "open"
    draft = _create(client, body=body).json()
    review = _review(client, draft).json()
    published = _publish(client, draft, review)
    assert published.status_code == 200, published.text
    after = pg_admin.execute(
        "SELECT template_id,template_version,template_sha256,template_snapshot,lifecycle,version "
        "FROM operation_sessions WHERE session_id=%s",
        (session_id,),
    ).fetchone()
    assert after == before
    assert published.json()["cancelledSessionIds"] == []


def test_shared_writer_reader_roundtrip_preserves_all_options_and_declared_order(
    client, app_conn_factory
):
    from src.domain.entities.operation_session import (
        EvidenceKind,
        OperationEvidenceRule,
        OperationItemDefinition,
    )
    from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkGate, WorkPlan
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    def scoped_connect():
        conn = app_conn_factory()
        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="hq_admin").apply(conn)
        return conn

    items = tuple(
        OperationItemDefinition(
            item_id=item_id,
            label=item_id,
            required_role="staff",
            due_offset_minutes=30,
            severity_on_miss="warning",
            evidence_rule=OperationEvidenceRule((EvidenceKind.CHECK,), 1),
            privacy_class="internal",
            depends_on=() if item_id == "z" else ("z",),
        )
        for item_id in ("z", "a")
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
        created_by=OWNER,
        recurrence=Recurrence.WEEKLY,
        trigger_kind=TriggerKind.MANUAL,
        anchor=Anchor.BACKWARD,
        lead_days=(7, 2),
        gates=(WorkGate("z", "first check", "warn"), WorkGate("a", "second check", "block")),
    )
    writer = PostgresStandardsWriter(scoped_connect)
    assert writer.plant(plan) == ("z", "a")
    assert writer.plant(plan) == ("z", "a")
    loaded = PostgresWorkPlanRepository(scoped_connect).find_pinned(
        tenant_id=DB_TENANT_A, declaration_ref=f"template:{plan.template_id}@1"
    )
    assert loaded == plan
    assert loaded.content_sha256 == plan.content_sha256


def test_publication_can_be_recovered_after_client_state_is_lost(client, pg_admin):
    draft = _create(client).json()
    path = f"{PREFIX}/{draft['draftId']}/publication"
    pending = client.get(path)
    assert pending.status_code == 200, pending.text
    assert pending.json() is None
    published = _publish(client, draft, _review(client, draft).json())
    assert published.status_code == 200, published.text
    with TestClient(client.app, headers={"Authorization": "Bearer test-hq"}) as refreshed:
        recovered = refreshed.get(path)
        assert recovered.status_code == 200, recovered.text
        assert recovered.json() == published.json()
    assert client.get(path, headers={"Authorization": "Bearer test-b"}).status_code == 404
    assert client.get(path, headers={"Authorization": "Bearer test-staff"}).status_code == 403
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (OWNER,))
    assert client.get(path).status_code == 403
