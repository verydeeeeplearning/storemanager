"""HQ01/HQ02 publication provenance and immutable reviewed content regressions."""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_declaration_inbox_pg import (
    HQ,
    STORE_A2,
    _distribution,
)
from test.integration.test_declaration_inbox_pg import (
    client as client,
)
from test.integration.test_hq_work_plan_authoring_pg import _create, _publish, _review

pytestmark = pytest.mark.integration


@pytest.fixture
def service_writer_role(pg_admin):
    # Exercise a real non-superuser BYPASSRLS role, not a missing hosted role
    # name or the superuser alias used by older bootstrap fixtures.
    from psycopg import sql

    role = "hq02_service_" + uuid4().hex
    pg_admin.execute(
        sql.SQL("CREATE ROLE {} NOLOGIN NOSUPERUSER BYPASSRLS").format(sql.Identifier(role))
    )
    try:
        pg_admin.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public,app TO {}").format(sql.Identifier(role))
        )
        pg_admin.execute(
            sql.SQL(
                "GRANT SELECT,INSERT,UPDATE,DELETE ON operation_templates,"
                "operation_template_items,work_plan_gates,declaration_distributions,"
                "declaration_distribution_targets,stores TO {}"
            ).format(sql.Identifier(role))
        )
        yield role
    finally:
        pg_admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
        pg_admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_draft_author_reviewer_and_publisher_remain_distinct_and_replay_safe(client, pg_admin):
    identities = {
        "a": ProductIdentity(DB_TENANT_A, HQ, "hq_admin"),
        "b": ProductIdentity(DB_TENANT_A, "hq-reviewer", "hq_admin"),
        "c": ProductIdentity(DB_TENANT_A, "hq-publisher", "hq_admin"),
    }
    for key in ("b", "c"):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES(%s,%s,%s,NULL,'hq_admin','active')",
            (str(uuid4()), DB_TENANT_A, identities[key].actor_id),
        )
    app = create_app(
        product_identity_resolver=lambda token: identities[token],
        plan40_feature_flags=Plan40FeatureFlags({"F02_OPERATION_SESSIONS": True}),
    )
    with TestClient(
        app, headers={"Authorization": "Bearer a"}, raise_server_exceptions=False
    ) as http:
        created = _create(http)
        assert created.status_code == 201, created.text
        draft = created.json()
        http.headers["Authorization"] = "Bearer b"
        reviewed = _review(http, draft)
        assert reviewed.status_code == 201, reviewed.text
        review = reviewed.json()
        http.headers["Authorization"] = "Bearer c"
        published = _publish(http, draft, review)
        assert published.status_code == 200, published.text
        receipt = published.json()
        assert receipt["contentSha256"] == review["contentSha256"]
        assert _publish(http, draft, review).json() == receipt
        pg_admin.execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id='hq-publisher'"
        )
        assert _publish(http, draft, review).status_code == 403
        http.headers["Authorization"] = "Bearer a"
        replay = _publish(http, draft, review)
        assert replay.status_code == 200 and replay.json() == receipt
    assert (
        pg_admin.execute("SELECT created_by FROM hq_work_plan_drafts").fetchone()["created_by"]
        == HQ
    )
    assert (
        pg_admin.execute("SELECT reviewed_by FROM hq_work_plan_reviews").fetchone()["reviewed_by"]
        == "hq-reviewer"
    )
    assert (
        pg_admin.execute("SELECT created_by FROM operation_templates").fetchone()["created_by"]
        == "hq-publisher"
    )
    assert (
        pg_admin.execute("SELECT distributed_by FROM declaration_distributions").fetchone()[
            "distributed_by"
        ]
        == "hq-publisher"
    )
    assert (
        pg_admin.execute("SELECT published_by FROM hq_work_plan_publications").fetchone()[
            "published_by"
        ]
        == "hq-publisher"
    )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM hq_work_plan_publications").fetchone()["n"] == 1
    )


@pytest.mark.security
@pytest.mark.parametrize("table", ["work_plan_gates", "operation_template_items"])
def test_published_declaration_rejects_late_content_append(client, pg_admin, table):
    sent = _distribution(client)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            pg_admin.execute("SET LOCAL ROLE authenticated")
            GucTenantScope(DB_TENANT_A, actor_id=HQ, actor_role="hq_admin").apply(pg_admin)
            if table == "work_plan_gates":
                pg_admin.execute(
                    "INSERT INTO work_plan_gates(tenant_id,template_id,template_version,gate_id,"
                    "condition,on_violation) VALUES(%s,%s,%s,'late','changed after "
                    "publication','warn')",
                    (DB_TENANT_A, sent["templateId"], sent["templateVersion"]),
                )
            else:
                pg_admin.execute(
                    "INSERT INTO operation_template_items(tenant_id,store_id,template_id,"
                    "template_version,item_id,label,required_role,due_offset_minutes,"
                    "severity_on_miss,"
                    "allowed_evidence_kinds,minimum_evidence_count,acknowledgment_required,"
                    "privacy_class) "
                    "SELECT tenant_id,store_id,template_id,template_version,'late-item','Late "
                    "item',"
                    "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
                    "minimum_evidence_count,acknowledgment_required,privacy_class "
                    "FROM operation_template_items WHERE tenant_id=%s AND template_id=%s LIMIT 1",
                    (DB_TENANT_A, sent["templateId"]),
                )
    response = client.get(f"/v1/operations/distributions/{sent['distributionId']}")
    assert response.status_code == 200, response.text
    assert response.json()["declaration"]["contentSha256"] == sent["contentSha256"]


@pytest.mark.security
@pytest.mark.parametrize("database_role", ["authenticated", "service_role"])
def test_published_distribution_rejects_unreviewed_extra_recipient(
    client, pg_admin, database_role, service_writer_role
):
    sent = _distribution(client, targets=(DB_STORE_A,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            role = service_writer_role if database_role == "service_role" else database_role
            pg_admin.execute(
                psycopg.sql.SQL("SET LOCAL ROLE {}").format(psycopg.sql.Identifier(role))
            )
            GucTenantScope(DB_TENANT_A, actor_id=HQ, actor_role="hq_admin").apply(pg_admin)
            pg_admin.execute(
                "INSERT INTO declaration_distribution_targets(tenant_id,distribution_id,store_id) "
                "VALUES(%s,%s,%s)",
                (DB_TENANT_A, sent["distributionId"], STORE_A2),
            )
    actual = client.get(f"/v1/operations/distributions/{sent['distributionId']}").json()
    assert [row["storeId"] for row in actual["targets"]] == [DB_STORE_A]


def _unpublished_plan(app_conn_factory):
    from dataclasses import replace

    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    from test.integration.test_declaration_distribution import _brand_plan

    def connect():
        conn = app_conn_factory()
        GucTenantScope(DB_TENANT_A, actor_id=HQ, actor_role="hq_admin").apply(conn)
        return conn

    plan = replace(_brand_plan(DB_TENANT_A), created_by=HQ)
    PostgresStandardsWriter(connect).plant(plan)
    return plan, connect


def _record_plan(connect, plan, distribution_id, targets):
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )

    return PostgresDeclarationDistributions(connect).record(
        tenant_id=DB_TENANT_A,
        distribution_id=distribution_id,
        template_id=plan.template_id,
        template_version=plan.version,
        effective_from=plan.effective_from,
        in_flight_policy="keep",
        distributed_by=HQ,
        target_store_ids=targets,
    )


def test_existing_record_port_validates_the_locked_body_before_distribution(
    client, pg_admin, app_conn_factory
):
    from src.domain.errors import InvalidValue

    plan, connect = _unpublished_plan(app_conn_factory)
    # A separate legacy writer transaction modified a not-yet-distributed child
    # after plant() completed. The next record() must revalidate under its lock.
    with connect() as conn:
        conn.execute(
            "INSERT INTO work_plan_gates(tenant_id,template_id,template_version,gate_id,"
            "condition,on_violation) VALUES(%s,%s,%s,'late','not in stored digest','warn')",
            (DB_TENANT_A, plan.template_id, plan.version),
        )
    with pytest.raises(InvalidValue):
        _record_plan(connect, plan, str(uuid4()), (DB_STORE_A,))
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distributions").fetchone()["n"] == 0
    )


@pytest.mark.security
def test_service_role_cannot_rewrite_a_published_recipient_snapshot(
    client, pg_admin, service_writer_role
):
    sent = _distribution(client, targets=(DB_STORE_A,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            pg_admin.execute(
                psycopg.sql.SQL("SET LOCAL ROLE {}").format(
                    psycopg.sql.Identifier(service_writer_role)
                )
            )
            pg_admin.execute(
                "UPDATE declaration_distributions SET notification_store_ids=%s::uuid[] WHERE "
                "distribution_id=%s",
                ([DB_STORE_A, STORE_A2], sent["distributionId"]),
            )


def test_record_port_empty_set_exact_replay_and_changed_set_conflict(
    client, pg_admin, app_conn_factory
):
    from src.domain.errors import InvalidValue

    plan, connect = _unpublished_plan(app_conn_factory)
    identifier = str(uuid4())
    _record_plan(connect, plan, identifier, ())
    first = pg_admin.execute(
        "SELECT notification_store_ids,notification_snapshot_source,notification_snapshot_at "
        "FROM declaration_distributions"
    ).fetchone()
    assert first["notification_store_ids"] == []
    assert first["notification_snapshot_source"] == "recorded_at_creation"
    _record_plan(connect, plan, identifier, ())
    assert (
        pg_admin.execute(
            "SELECT notification_store_ids,notification_snapshot_source,"
            "notification_snapshot_at FROM declaration_distributions"
        ).fetchone()
        == first
    )
    with pytest.raises(InvalidValue):
        _record_plan(connect, plan, identifier, (DB_STORE_A,))
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distribution_targets").fetchone()[
            "n"
        ]
        == 0
    )


def test_partial_target_set_rolls_back_the_header_and_targets_at_commit(
    client, pg_admin, app_conn_factory
):
    from src.infrastructure.persistence.declaration_distributions import (
        _INSERT_DISTRIBUTION,
        _INSERT_TARGET,
    )

    plan, connect = _unpublished_plan(app_conn_factory)
    identifier = str(uuid4())
    with pytest.raises(psycopg.errors.CheckViolation):
        with connect() as conn:
            conn.execute(
                _INSERT_DISTRIBUTION,
                (
                    DB_TENANT_A,
                    identifier,
                    plan.template_id,
                    plan.version,
                    plan.effective_from,
                    "keep",
                    HQ,
                    [DB_STORE_A, STORE_A2],
                ),
            )
            conn.execute(_INSERT_TARGET, (DB_TENANT_A, identifier, DB_STORE_A))
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distributions").fetchone()["n"] == 0
    )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_distribution_targets").fetchone()[
            "n"
        ]
        == 0
    )


@pytest.mark.parametrize("isolation", ["REPEATABLE READ", "SERIALIZABLE"])
def test_non_read_committed_transactions_can_read_but_cannot_append_declaration_contents(
    client, app_conn_factory, isolation
):
    plan, _ = _unpublished_plan(app_conn_factory)
    with app_conn_factory() as conn:
        conn.execute(f"SET TRANSACTION ISOLATION LEVEL {isolation}")
        GucTenantScope(DB_TENANT_A, actor_id=HQ, actor_role="hq_admin").apply(conn)
        assert (
            conn.execute(
                "SELECT template_id FROM operation_templates WHERE template_id=%s",
                (plan.template_id,),
            ).fetchone()
            is not None
        )
        with pytest.raises(psycopg.errors.ActiveSqlTransaction, match="READ COMMITTED"):
            conn.execute(
                "INSERT INTO work_plan_gates(tenant_id,template_id,template_version,gate_id,"
                "condition,on_violation) VALUES(%s,%s,%s,'new','do not use a stale snapshot',"
                "'warn')",
                (DB_TENANT_A, plan.template_id, plan.version),
            )
        conn.rollback()


def test_distribution_pin_serializes_a_competing_late_child_append(
    client, app_conn_factory, pg_admin
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from src.infrastructure.persistence.declaration_distributions import (
        _INSERT_DISTRIBUTION,
        _INSERT_TARGET,
    )

    plan, connect = _unpublished_plan(app_conn_factory)
    identifier = str(uuid4())
    pinned, release = Event(), Event()

    def publish():
        with connect() as conn:
            conn.execute(
                _INSERT_DISTRIBUTION,
                (
                    DB_TENANT_A,
                    identifier,
                    plan.template_id,
                    plan.version,
                    plan.effective_from,
                    "keep",
                    HQ,
                    [DB_STORE_A],
                ),
            )
            pinned.set()
            assert release.wait(timeout=10)
            conn.execute(_INSERT_TARGET, (DB_TENANT_A, identifier, DB_STORE_A))

    insert = (
        "INSERT INTO work_plan_gates(tenant_id,template_id,template_version,gate_id,"
        "condition,on_violation) VALUES(%s,%s,%s,'late','competing append','warn')"
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(publish)
        try:
            assert pinned.wait(timeout=10)
            with connect() as conn:
                conn.execute("SET LOCAL lock_timeout='250ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    conn.execute(insert, (DB_TENANT_A, plan.template_id, plan.version))
                conn.rollback()
        finally:
            release.set()
        pending.result(timeout=10)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with connect() as conn:
            conn.execute(insert, (DB_TENANT_A, plan.template_id, plan.version))
    assert pg_admin.execute("SELECT count(*) AS n FROM work_plan_gates").fetchone()["n"] == 0
    assert client.get(f"/v1/operations/distributions/{identifier}").status_code == 200


def test_declaration_lock_does_not_share_the_cost_allocation_key(
    client, app_conn_factory, admin_conn_factory
):
    plan, connect = _unpublished_plan(app_conn_factory)
    with admin_conn_factory() as billing:
        billing.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,6603))",
            (f"{DB_TENANT_A}:{plan.template_id}:{plan.version}",),
        )
        with connect() as conn:
            conn.execute("SET LOCAL lock_timeout='250ms'")
            conn.execute(
                "SELECT app.lock_declaration_content(%s,%s,%s)",
                (DB_TENANT_A, plan.template_id, plan.version),
            )


def test_legacy_cross_store_notification_keeps_parent_store_body_out_of_staff_scope(
    client, app_conn_factory, pg_admin
):
    from dataclasses import replace

    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    brand, connect = _unpublished_plan(app_conn_factory)
    store_plan = replace(
        brand, template_id=str(uuid4()), store_id=DB_STORE_A, operation_kind="store-opening"
    )
    PostgresStandardsWriter(connect).plant(store_plan)
    store_distribution = str(uuid4())
    # Existing general notification port permits same-tenant FYI recipients.
    # It does not grant the recipient access to another store's declaration.
    _record_plan(connect, store_plan, store_distribution, (STORE_A2,))
    headers = {"Authorization": "Bearer staff-a2"}
    path = f"/v1/operations/distributions/{store_distribution}"
    hidden = client.get(path, params={"storeId": STORE_A2}, headers=headers)
    assert hidden.status_code == 404, hidden.text
    assert (
        client.get(
            path + "/acknowledgements", params={"storeId": STORE_A2}, headers=headers
        ).status_code
        == 404
    )
    inbox = client.get(
        "/v1/operations/distribution-inbox", params={"storeId": STORE_A2}, headers=headers
    )
    assert inbox.status_code == 200 and inbox.json()["items"] == []
    assert (
        client.post(
            path + "/acknowledgements",
            json={"storeId": STORE_A2, "expectedContentSha256": store_plan.content_sha256},
            headers=headers,
        ).status_code
        == 404
    )
    with app_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id="staff-a2", actor_role="staff").apply(conn)
        assert (
            conn.execute(
                "SELECT template_id FROM operation_templates WHERE template_id=%s",
                (store_plan.template_id,),
            ).fetchall()
            == []
        )
        assert (
            conn.execute(
                "SELECT item_id FROM operation_template_items WHERE template_id=%s",
                (store_plan.template_id,),
            ).fetchall()
            == []
        )
    # HQ still sees the recorded event; authorized brand inheritance is intact.
    hq = client.get(path, params={"storeId": STORE_A2})
    assert (
        hq.status_code == 200
        and hq.json()["declaration"]["contentSha256"] == store_plan.content_sha256
    )
    brand_distribution = str(uuid4())
    _record_plan(connect, brand, brand_distribution, (STORE_A2,))
    inbox = client.get(
        "/v1/operations/distribution-inbox", params={"storeId": STORE_A2}, headers=headers
    )
    assert [row["distribution"]["distributionId"] for row in inbox.json()["items"]] == [
        brand_distribution
    ]
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM declaration_acknowledgements").fetchone()["n"]
        == 0
    )


@pytest.mark.security
@pytest.mark.parametrize("operation", ["update", "delete"])
def test_service_writer_cannot_change_or_remove_distributed_gates(
    client, pg_admin, app_conn_factory, service_writer_role, operation
):
    from dataclasses import replace

    from src.domain.entities.work_plan import WorkGate
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    previous, connect = _unpublished_plan(app_conn_factory)
    plan = replace(
        previous,
        template_id=str(uuid4()),
        operation_kind="immutable-gate",
        gates=(WorkGate("kept-gate", "reviewed condition", "warn"),),
    )
    PostgresStandardsWriter(connect).plant(plan)
    distribution = str(uuid4())
    _record_plan(connect, plan, distribution, (DB_STORE_A,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            pg_admin.execute(
                psycopg.sql.SQL("SET LOCAL ROLE {}").format(
                    psycopg.sql.Identifier(service_writer_role)
                )
            )
            if operation == "update":
                pg_admin.execute(
                    "UPDATE work_plan_gates SET condition='tampered' WHERE template_id=%s",
                    (plan.template_id,),
                )
            else:
                pg_admin.execute(
                    "DELETE FROM work_plan_gates WHERE template_id=%s", (plan.template_id,)
                )
    result = client.get(f"/v1/operations/distributions/{distribution}")
    assert (
        result.status_code == 200
        and result.json()["declaration"]["contentSha256"] == plan.content_sha256
    )


def test_local_only_reset_clears_hq_rows_and_reenables_every_new_guard(
    client, pg_admin, app_conn_factory, monkeypatch
):
    from dataclasses import replace

    from scripts.e2e import reset_live_e2e
    from src.domain.entities.work_plan import WorkGate
    from src.infrastructure.persistence.declaration_distributions import (
        PostgresDeclarationDistributions,
    )
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    from test.conftest import DB_STORE_B, DB_TENANT_B

    sent = _distribution(client)
    received = client.post(
        f"/v1/operations/distributions/{sent['distributionId']}/acknowledgements",
        json={"storeId": DB_STORE_A, "expectedContentSha256": sent["contentSha256"]},
        headers={"Authorization": "Bearer staff-a"},
    )
    assert received.status_code == 200, received.text
    original, connect = _unpublished_plan(app_conn_factory)
    gated = replace(
        original,
        template_id=str(uuid4()),
        operation_kind="reset-gated",
        gates=(WorkGate("g", "keep until test reset", "warn"),),
    )
    PostgresStandardsWriter(connect).plant(gated)
    _record_plan(connect, gated, str(uuid4()), (DB_STORE_A,))

    # The foreign tenant has real operation rows, not just an untouched tenant
    # row. A mistakenly unscoped reset would fail this positive isolation control.
    def foreign_connect():
        conn = app_conn_factory()
        GucTenantScope(DB_TENANT_B, actor_id="hq-b", actor_role="hq_admin").apply(conn)
        return conn

    foreign = replace(gated, tenant_id=DB_TENANT_B, template_id=str(uuid4()), created_by="hq-b")
    PostgresStandardsWriter(foreign_connect).plant(foreign)
    foreign_distribution = str(uuid4())
    PostgresDeclarationDistributions(foreign_connect).record(
        tenant_id=DB_TENANT_B,
        distribution_id=foreign_distribution,
        template_id=foreign.template_id,
        template_version=foreign.version,
        effective_from=foreign.effective_from,
        in_flight_policy="keep",
        distributed_by="hq-b",
        target_store_ids=(DB_STORE_B,),
    )
    monkeypatch.setattr(reset_live_e2e, "DEV_TENANT_ID", DB_TENANT_A)
    # Match reset()'s actual autocommit connection: a transaction wrapper hides
    # the deferred recipient-set guard firing after each individual DELETE.
    assert pg_admin.autocommit
    with pg_admin.cursor() as cur:
        assert reset_live_e2e._reset_operations(cur) > 0
    for table in (
        "hq_work_plan_publications",
        "hq_work_plan_reviews",
        "hq_work_plan_drafts",
        "declaration_acknowledgements",
        "declaration_distributions",
        "declaration_distribution_targets",
        "work_plan_gates",
        "operation_templates",
    ):
        assert (
            pg_admin.execute(
                f"SELECT count(*) AS n FROM {table} WHERE tenant_id=%s", (DB_TENANT_A,)
            ).fetchone()["n"]
            == 0
        )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM tenants WHERE id=%s", (DB_TENANT_B,)
        ).fetchone()["n"]
        == 1
    )
    untouched = client.get(
        f"/v1/operations/distributions/{foreign_distribution}",
        headers={"Authorization": "Bearer hq-b"},
    )
    assert untouched.status_code == 200, untouched.text
    assert untouched.json()["declaration"]["contentSha256"] == foreign.content_sha256
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM work_plan_gates WHERE tenant_id=%s", (DB_TENANT_B,)
        ).fetchone()["n"]
        == 1
    )
    guards = (
        "declaration_acknowledgements_immutable",
        "distribution_header_immutable",
        "work_plan_gates_immutable",
        "distribution_target_changes_atomic",
    )
    rows = pg_admin.execute(
        "SELECT tgname,tgenabled FROM pg_trigger WHERE tgname=ANY(%s)", (list(guards),)
    ).fetchall()
    assert {row["tgname"] for row in rows} == set(guards)
    assert all(row["tgenabled"] == "O" for row in rows)
    # Prove protection is active after reset, beyond its catalog flag: deleting
    # the other tenant's sole target alone must still fail at autocommit.
    with pytest.raises(psycopg.errors.CheckViolation, match="full recipient set"):
        pg_admin.execute(
            "DELETE FROM declaration_distribution_targets WHERE tenant_id=%s "
            "AND distribution_id=%s",
            (DB_TENANT_B, foreign_distribution),
        )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM declaration_distribution_targets WHERE tenant_id=%s "
            "AND distribution_id=%s",
            (DB_TENANT_B, foreign_distribution),
        ).fetchone()["n"]
        == 1
    )
