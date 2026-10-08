"""Authored order survives the real HQ HTTP publication and F02 pin boundaries."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from test.conftest import DB_STORE_A
from test.integration.test_hq_work_plan_authoring_pg import (
    PREFIX,
    _body,
    _create,
    _publish,
    _review,
)
from test.integration.test_hq_work_plan_authoring_pg import (
    client as client,
)

pytestmark = pytest.mark.integration
FIRST = "ffffffff-ffff-4fff-8fff-ffffffffffff"
SECOND = "11111111-1111-4111-8111-111111111111"


def _ordered_body(kind):
    body = _body("First authored instruction")
    body["operationKind"] = kind
    first = dict(body["items"][0], itemId=FIRST)
    second = dict(first, itemId=SECOND, label="Second authored instruction", dependsOn=[FIRST])
    body["items"] = [first, second]
    return body


@pytest.mark.parametrize("kind", ["open", "close"])
@pytest.mark.parametrize("store_id", [None, DB_STORE_A])
def test_authored_order_reaches_review_storage_current_selection_and_session_pin(
    client,
    pg_admin,
    app_conn_factory,
    kind,
    store_id,
):
    from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

    response = _create(client, body=_ordered_body(kind), store_id=store_id)
    assert response.status_code == 201, response.text
    draft = response.json()
    assert [item["itemId"] for item in draft["body"]["items"]] == [FIRST, SECOND]
    saved_draft = client.get(f"{PREFIX}/{draft['draftId']}")
    assert [item["itemId"] for item in saved_draft.json()["body"]["items"]] == [FIRST, SECOND]
    response = _review(client, draft, at="2026-09-09T09:00:00+09:00")
    assert response.status_code == 201, response.text
    review = response.json()
    assert [item["itemId"] for item in review["items"]] == [FIRST, SECOND]
    response = _publish(client, draft, review)
    assert response.status_code == 200, response.text
    publication = response.json()
    positions = pg_admin.execute(
        "SELECT item_id,declaration_position FROM operation_template_items "
        "ORDER BY declaration_position"
    ).fetchall()
    assert [(row["item_id"], row["declaration_position"]) for row in positions] == [
        (FIRST, 0),
        (SECOND, 1),
    ]
    with app_conn_factory() as conn:
        from psycopg.rows import dict_row
        from src.infrastructure.persistence.tenant_scope import GucTenantScope

        from test.conftest import DB_TENANT_A
        from test.integration.test_hq_work_plan_authoring_pg import OWNER

        GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="hq_admin").apply(conn)
        with conn.cursor(row_factory=dict_row) as cursor:
            plan = PostgresWorkPlanRepository.find_pinned_in_transaction(
                cursor,
                tenant_id=DB_TENANT_A,
                declaration_ref=f"template:{publication['templateId']}@1",
            )
    assert plan is not None
    assert [item.item_id for item in plan.items] == [FIRST, SECOND]
    assert plan.content_sha256 == review["contentSha256"] == publication["contentSha256"]
    effective = client.get(
        "/v1/operations/declarations/effective",
        params={"storeId": DB_STORE_A, "operationKind": kind},
    )
    assert effective.status_code == 200, effective.text
    declaration = effective.json()["data"]["declaration"]
    assert [item["itemId"] for item in declaration["items"]] == [FIRST, SECOND]
    assert declaration["contentSha256"] == plan.content_sha256
    response = client.post(
        "/v1/operations/sessions",
        json={
            "storeId": DB_STORE_A,
            "operationKind": kind,
            "businessDate": "2026-09-10",
            "templateVersion": 1,
            "declarationRef": declaration["declarationRef"],
            "expectedContentSha256": declaration["contentSha256"],
            "dueAt": "2026-09-10T23:00:00Z",
            "assignments": [{"itemId": item, "assigneeId": "staff-a"} for item in [FIRST, SECOND]],
        },
    )
    assert response.status_code == 201, response.text
    created = response.json()["data"]
    assert [item["itemId"] for item in created["declaration"]["items"]] == [FIRST, SECOND]
    assert [item["itemId"] for item in created["items"]] == [SECOND, FIRST]
    assert created["declaration"]["contentSha256"] == declaration["contentSha256"]
    detail = client.get(
        f"/v1/operations/sessions/{created['sessionId']}", params={"storeId": DB_STORE_A}
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["declaration"] == created["declaration"]
    assert _publish(client, draft, review).json() == publication


def _historical_review(client, pg_admin, *, invalid_order=False):
    from psycopg.types.json import Jsonb

    from test.conftest import DB_TENANT_A
    from test.integration.test_hq_work_plan_authoring_pg import OWNER

    legacy = json.loads(
        (Path(__file__).parents[1] / "fixtures/hq_legacy_review_order.json").read_text(
            encoding="utf-8"
        )
    )
    response = _create(client, draft_id=legacy["draft"]["draftId"], body=legacy["body"])
    assert response.status_code == 201, response.text
    draft = response.json()
    assert draft == legacy["draft"]
    body = pg_admin.execute(
        "SELECT body FROM hq_work_plan_drafts WHERE draft_id=%s", (draft["draftId"],)
    ).fetchone()["body"]
    # Restore the immutable envelope captured from actual pre-repair HTTP/PG.
    # This fixture does not regenerate a historical digest with repaired code.
    envelope = dict(legacy["review_envelope"])
    if invalid_order is not False:
        envelope["item_order"] = invalid_order
    pg_admin.execute(
        "INSERT INTO hq_work_plan_reviews(tenant_id,review_id,draft_id,draft_revision,"
        "review_digest,review_envelope,draft_body,reviewed_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            DB_TENANT_A,
            legacy["review"]["reviewId"],
            draft["draftId"],
            draft["revision"],
            legacy["review"]["reviewDigest"],
            Jsonb(envelope),
            Jsonb(body),
            OWNER,
        ),
    )
    return legacy, draft


@pytest.mark.parametrize("invalid_order", [None, [], "future-order"])
def test_unknown_stored_order_is_conflict_without_publishing(client, pg_admin, invalid_order):
    legacy, draft = _historical_review(client, pg_admin, invalid_order=invalid_order)
    response = _publish(client, draft, legacy["review"])
    assert response.status_code == 409, response.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_templates").fetchone()["n"] == 0


def test_stored_legacy_review_still_publishes_the_exact_original_sorted_pin(client, pg_admin):
    legacy, draft = _historical_review(client, pg_admin)
    before = pg_admin.execute(
        "SELECT review_digest,review_envelope FROM hq_work_plan_reviews"
    ).fetchone()
    response = _publish(client, draft, legacy["review"])
    assert response.status_code == 200, response.text
    assert response.json() == legacy["publication"]
    rows = pg_admin.execute(
        "SELECT item_id FROM operation_template_items ORDER BY declaration_position"
    ).fetchall()
    assert [row["item_id"] for row in rows] == [SECOND, FIRST]
    assert (
        pg_admin.execute(
            "SELECT review_digest,review_envelope FROM hq_work_plan_reviews"
        ).fetchone()
        == before
    )
    assert _publish(client, draft, legacy["review"]).json() == legacy["publication"]
    assert client.get(f"{PREFIX}/{draft['draftId']}/publication").json() == legacy["publication"]


def test_re_review_of_old_draft_is_authored_and_does_not_rewrite_the_old_seal(client, pg_admin):
    legacy, draft = _historical_review(client, pg_admin)
    response = _review(client, draft, at=legacy["review"]["effectiveFrom"])
    assert response.status_code == 201, response.text
    reviewed = response.json()
    assert [item["itemId"] for item in reviewed["items"]] == [FIRST, SECOND]
    assert reviewed["reviewId"] != legacy["review"]["reviewId"]
    assert reviewed["contentSha256"] != legacy["review"]["contentSha256"]
    assert (
        pg_admin.execute(
            "SELECT review_envelope FROM hq_work_plan_reviews WHERE review_id=%s",
            (legacy["review"]["reviewId"],),
        ).fetchone()["review_envelope"]
        == legacy["review_envelope"]
    )
    assert _publish(client, draft, reviewed).status_code == 200
    changed = _publish(client, draft, legacy["review"])
    assert changed.status_code == 409


def test_already_published_legacy_receipt_and_declaration_are_not_rewritten(
    client, pg_admin, admin_conn_factory
):
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    from src.domain.entities.work_plan import WorkPlan
    from src.domain.entities.work_plan_draft import _digest
    from src.infrastructure.api.operation_standards import ManualPlanBody
    from src.infrastructure.persistence.declaration_distributions import (
        _INSERT_DISTRIBUTION,
        _INSERT_TARGET,
    )
    from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter

    from test.conftest import DB_TENANT_A
    from test.integration.test_hq_work_plan_authoring_pg import OWNER

    legacy, draft = _historical_review(client, pg_admin)
    receipt, review = legacy["publication"], legacy["review"]
    manual = ManualPlanBody.model_validate(legacy["body"]).domain()
    definitions = {item.item_id: item.definition() for item in manual.items}
    instant = datetime.fromisoformat(receipt["effectiveFrom"])
    plan = WorkPlan(
        template_id=receipt["templateId"],
        tenant_id=DB_TENANT_A,
        store_id=None,
        operation_kind=manual.operation_kind,
        version=receipt["templateVersion"],
        effective_from=instant,
        timezone=manual.timezone,
        calendar_rule=manual.calendar_rule,
        items=tuple(definitions[item["itemId"]] for item in review["items"]),
        created_by=OWNER,
    )
    assert plan.content_sha256 == receipt["contentSha256"]
    command_digest = _digest(
        {
            "draft_id": draft["draftId"],
            "review_id": review["reviewId"],
            "draft_revision": draft["revision"],
            "review_digest": review["reviewDigest"],
            "base_version": draft["baseVersion"],
        }
    )
    with admin_conn_factory() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        PostgresStandardsWriter.plant_in_transaction(cur, plan)
        cur.execute(
            _INSERT_DISTRIBUTION,
            (
                DB_TENANT_A,
                receipt["distributionId"],
                receipt["templateId"],
                receipt["templateVersion"],
                instant,
                "keep",
                OWNER,
                receipt["notificationStoreIds"],
            ),
        )
        for store_id in receipt["notificationStoreIds"]:
            cur.execute(_INSERT_TARGET, (DB_TENANT_A, receipt["distributionId"], store_id))
        cur.execute(
            "INSERT INTO hq_work_plan_publications(tenant_id,draft_id,review_id,command_digest,"
            "template_id,template_version,content_sha256,distribution_id,effective_from,"
            "published_by,receipt) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                DB_TENANT_A,
                draft["draftId"],
                review["reviewId"],
                command_digest,
                receipt["templateId"],
                receipt["templateVersion"],
                receipt["contentSha256"],
                receipt["distributionId"],
                instant,
                OWNER,
                Jsonb(receipt),
            ),
        )
    tables = [
        "operation_templates",
        "operation_template_items",
        "hq_work_plan_reviews",
        "hq_work_plan_publications",
    ]
    before = {table: pg_admin.execute(f"SELECT * FROM {table}").fetchall() for table in tables}
    assert client.get(f"{PREFIX}/{draft['draftId']}/publication").json() == receipt
    response = _publish(client, draft, review)
    assert response.status_code == 200, response.text
    assert response.json() == receipt
    assert {
        table: pg_admin.execute(f"SELECT * FROM {table}").fetchall() for table in tables
    } == before
