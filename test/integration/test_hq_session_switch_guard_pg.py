"""Scope, publisher metadata and excluded-session controls for HQ replacement."""

from uuid import uuid4

import pytest

from test.conftest import DB_TENANT_A
from test.integration.test_hq_session_switch_pg import (
    STORE_A2,
    _draft,
    _keep,
    _publish,
    _published,
    _review,
    _schedule,
    _state,
    _switch_review,
    client,
)

pytestmark = pytest.mark.integration
__all__ = ["client"]


def test_local_reset_removes_replacement_links_first_and_restores_the_guard(client, pg_admin):
    from scripts.e2e.reset_live_e2e import _reset_operations

    first = _published(client, _draft(client))
    _schedule(client, first)
    draft = _draft(client, 1)
    result = _publish(client, draft, _switch_review(client, draft, _keep(client, draft, 2001)))
    assert result.status_code == 200, result.text
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_replacements").fetchone()["n"]
        == 1
    )
    with pg_admin.cursor() as cur:
        assert _reset_operations(cur) > 0
    for table in (
        "operation_session_replacements",
        "hq_work_plan_publications",
        "operation_sessions",
    ):
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0
    guard = pg_admin.execute(
        "SELECT tgenabled FROM pg_trigger WHERE tgname='session_replacement_immutable'"
    ).fetchone()
    assert guard["tgenabled"] == "O"


def test_normal_scheduling_replays_the_single_replacement_without_an_extra_run(client, pg_admin):
    from test.conftest import DB_STORE_A

    first = _published(client, _draft(client))
    _schedule(client, first)
    draft = _draft(client, 1)
    receipt = _publish(client, draft, _switch_review(client, draft, _keep(client, draft, 2001)))
    assert receipt.status_code == 200, receipt.text
    replay = _schedule(client, receipt.json(), DB_STORE_A)
    assert replay["sessionId"] == receipt.json()["replacementSessions"][0]["newSessionId"]
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 2


def test_multiple_replacement_lineages_require_selecting_an_existing_run(client, pg_admin):
    from test.conftest import DB_STORE_A

    first = _published(client, _draft(client))
    _schedule(client, first)
    second = _published(client, _draft(client, 1), 2001)
    _schedule(client, second)
    draft = _draft(client, 2)
    result = _publish(client, draft, _switch_review(client, draft, _keep(client, draft, 2002)))
    assert result.status_code == 200, result.text
    receipt = result.json()
    assert len(receipt["replacementSessions"]) == 2
    response = client.post(
        "/v1/operations/sessions",
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "businessDate": "2026-09-10",
            "templateVersion": 3,
            "declarationRef": f"template:{receipt['templateId']}@3",
            "expectedContentSha256": receipt["contentSha256"],
            "dueAt": "2026-09-10T23:00:00Z",
            "assignments": [{"itemId": "opening-area", "assigneeId": "staff-a"}],
        },
    )
    assert response.status_code == 409, response.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 4


def test_bound_identity_cannot_replay_or_read_a_tenant_wide_publication(
    client, pg_admin, app_conn_factory
):
    from src.application.use_cases.product_actions import ProductIdentity
    from src.domain.errors import PermissionDenied
    from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService

    draft = _draft(client)
    review = _keep(client, draft)
    assert _publish(client, draft, review).status_code == 200
    service = PostgresWorkPlanAuthoringService(app_conn_factory)
    actor = ProductIdentity(DB_TENANT_A, "hq-author", "hq_admin", STORE_A2)
    before = _state(pg_admin)
    with pytest.raises(PermissionDenied):
        service.publication(actor, draft_id=draft["draftId"])
    with pytest.raises(PermissionDenied):
        service.publish(
            actor,
            draft_id=draft["draftId"],
            review_id=review["reviewId"],
            expected_draft_revision=draft["revision"],
            expected_review_digest=review["reviewDigest"],
            expected_base_version=0,
        )
    assert _state(pg_admin) == before


def test_switch_snapshot_uses_the_actual_publisher_metadata(client, pg_admin, app_conn_factory):
    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService

    first = _published(client, _draft(client))
    _schedule(client, first)
    draft = _draft(client, 1)
    review = _switch_review(client, draft, _keep(client, draft, 2001))
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES(%s,%s,'other-publisher','hq_admin','active')",
        (str(uuid4()), DB_TENANT_A),
    )
    result = PostgresWorkPlanAuthoringService(app_conn_factory).publish(
        ProductIdentity(DB_TENANT_A, "other-publisher", "hq_admin"),
        draft_id=draft["draftId"],
        review_id=review["reviewId"],
        expected_draft_revision=draft["revision"],
        expected_review_digest=review["reviewDigest"],
        expected_base_version=1,
    )
    row = pg_admin.execute(
        "SELECT template_snapshot->>'created_by' AS creator "
        "FROM operation_sessions WHERE session_id=%s",
        (result["replacementSessions"][0]["newSessionId"],),
    ).fetchone()
    assert row["creator"] == "other-publisher"


def test_store_override_and_terminal_sessions_are_excluded_from_switch(client, pg_admin):
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES(%s,%s,'staff-a',%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, STORE_A2),
    )
    first = _published(client, _draft(client))
    selected = _schedule(client, first)
    overridden = _schedule(client, first, STORE_A2)
    terminal = _schedule(client, first, day="2026-09-11")
    pg_admin.execute(
        "UPDATE operation_sessions SET lifecycle='cancelled',version=version+1,updated_at=now() "
        "WHERE session_id=%s",
        (terminal["sessionId"],),
    )
    local = _draft(client, store=STORE_A2)
    local_review = _review(client, local, at="2001-01-01T00:00:00Z", targets=[STORE_A2])
    assert local_review.status_code == 201, local_review.text
    assert _publish(client, local, local_review.json()).status_code == 200
    draft = _draft(client, 1)
    observed = _keep(client, draft, 2002)
    assert {row["sessionId"]: row["replacementEligible"] for row in observed["sessionImpacts"]} == {
        selected["sessionId"]: True,
        overridden["sessionId"]: False,
    }
    review = _switch_review(client, draft, observed)
    result = _publish(client, draft, review)
    assert result.status_code == 200, result.text
    assert result.json()["cancelledSessionIds"] == [selected["sessionId"]]
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM operation_sessions WHERE session_id=%s",
            (overridden["sessionId"],),
        ).fetchone()["lifecycle"]
        == "scheduled"
    )
