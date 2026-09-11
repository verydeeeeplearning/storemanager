"""A replacement must belong to the review that was actually published."""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.rows import dict_row
from src.infrastructure.persistence.operation_session_versions import replace_reviewed_sessions
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.work_plan_authoring import PostgresWorkPlanAuthoringService
from src.infrastructure.persistence.work_plan_drafts import _SELECT, _draft

from test.conftest import DB_TENANT_A
from test.integration.test_hq_session_switch_pg import (
    _draft as create_draft,
)
from test.integration.test_hq_session_switch_pg import (
    _keep,
    _publish,
    _published,
    _schedule,
    _switch_review,
)
from test.integration.test_hq_session_switch_pg import (
    client as client,
)
from test.integration.test_hq_work_plan_authoring_pg import OWNER

pytestmark = pytest.mark.integration


def _two_reviews(client):
    first = _published(client, create_draft(client))
    old = _schedule(client, first)
    draft = create_draft(client, 1)
    keep = _keep(client, draft, 2001)
    switch = _switch_review(client, draft, keep)
    assert switch["reviewId"] != keep["reviewId"]
    assert switch["contentSha256"] == keep["contentSha256"]
    return old, draft, keep, switch


def test_matching_switch_review_and_publication_commit_together(client, pg_admin):
    old, draft, _, switch = _two_reviews(client)
    result = _publish(client, draft, switch)
    assert result.status_code == 200, result.text
    row = pg_admin.execute(
        "SELECT link.review_id::text AS link_review,pub.review_id::text AS publication_review "
        "FROM operation_session_replacements link JOIN hq_work_plan_publications pub "
        "ON pub.tenant_id=link.tenant_id AND pub.draft_id=link.draft_id "
        "WHERE link.old_session_id=%s",
        (old["sessionId"],),
    ).fetchone()
    assert row["link_review"] == row["publication_review"] == switch["reviewId"]
    assert _publish(client, draft, switch).json() == result.json()


def test_app_cannot_attach_an_unpublished_switch_review_to_a_keep_publication(
    client,
    pg_admin,
    app_conn_factory,
):
    old, draft, keep, switch = _two_reviews(client)
    published = _publish(client, draft, keep)
    assert published.status_code == 200, published.text
    assert published.json()["inFlightPolicy"] == "keep"
    denied = False
    staged = False
    try:
        with (
            app_conn_factory() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(DB_TENANT_A, actor_id=OWNER, actor_role="hq_admin").apply(conn)
            cur.execute(_SELECT, (DB_TENANT_A, draft["draftId"]))
            persisted = _draft(cur.fetchone())
            reviewed = PostgresWorkPlanAuthoringService._read_review(
                cur, persisted, switch["reviewId"]
            )
            # Actual app-role SQL path: all old/new identities, assignments and
            # a genuine server-authored switch review are otherwise valid.
            created = replace_reviewed_sessions(
                cur, reviewed, actor_id=OWNER, now=datetime.now(UTC)
            )
            assert len(created) == 1
            assert (
                cur.execute("SELECT count(*) AS n FROM operation_session_replacements").fetchone()[
                    "n"
                ]
                == 1
            )
            staged = True
    except psycopg.errors.InsufficientPrivilege as exc:
        assert "replacement differs from its actual publication" in str(exc)
        denied = True
    rows = pg_admin.execute(
        "SELECT link.review_id::text AS link_review,pub.review_id::text AS publication_review,"
        "pub.receipt->>'inFlightPolicy' AS published_policy "
        "FROM operation_session_replacements link JOIN hq_work_plan_publications pub "
        "ON pub.tenant_id=link.tenant_id AND pub.draft_id=link.draft_id",
    ).fetchall()
    assert denied, f"App committed a replacement backed by another publication review: {rows}"
    assert staged, "the guard must run at commit after the replacement SQL was staged"
    assert rows == []
    assert (
        pg_admin.execute(
            "SELECT lifecycle FROM operation_sessions WHERE session_id=%s", (old["sessionId"],)
        ).fetchone()["lifecycle"]
        == old["lifecycle"]
    )
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 1
    assert _publish(client, draft, keep).json() == published.json()
