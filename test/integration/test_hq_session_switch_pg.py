"""Reviewed keep/switch must compare live state and commit every effect together."""

from __future__ import annotations

from datetime import UTC, datetime
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

import pytest

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_hq_work_plan_authoring_pg import (
    PREFIX,
    STORE_A2,
    _body,
    _create,
    _publish,
    _review,
    client,
)

pytestmark = pytest.mark.integration
__all__ = ["client"]


def _evidence(client, session):
    path = f"/v1/operations/sessions/{session['sessionId']}"
    opened = client.post(path + "/open", params={"storeId": DB_STORE_A})
    assert opened.status_code == 200, opened.text
    response = client.post(
        path + "/items/opening-area/evidence",
        params={"storeId": DB_STORE_A},
        headers={"Authorization": "Bearer test-staff"},
        json={
            "expectedVersion": opened.json()["data"]["version"],
            "evidenceRef": f"ack:{uuid4()}",
            "kind": "acknowledgment",
            "observedAt": datetime.now(UTC).isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "done",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _draft(client, base=0, store=None, label="Initial instruction"):
    body = _body(label)
    body["operationKind"] = "open"
    response = _create(client, base=base, store_id=store, body=body)
    assert response.status_code == 201, response.text
    return response.json()


def _keep(client, draft, year=2000):
    response = _review(client, draft, at=f"{year}-01-01T00:00:00Z", targets=[DB_STORE_A])
    assert response.status_code == 201, response.text
    return response.json()


def _published(client, draft, year=2000):
    result = _publish(client, draft, _keep(client, draft, year))
    assert result.status_code == 200, result.text
    return result.json()


def _schedule(client, publication, store=DB_STORE_A, day="2026-09-10"):
    response = client.post(
        "/v1/operations/sessions",
        json={
            "storeId": store,
            "operationKind": "open",
            "businessDate": day,
            "templateVersion": publication["templateVersion"],
            "declarationRef": (
                f"template:{publication['templateId']}@{publication['templateVersion']}"
            ),
            "expectedContentSha256": publication["contentSha256"],
            "dueAt": "2026-09-10T23:00:00Z",
            "assignments": [{"itemId": "opening-area", "assigneeId": "staff-a"}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _switch_command(draft, reviewed):
    return {
        "expectedRevision": draft["revision"],
        "expectedBodyDigest": draft["bodyDigest"],
        "effectiveFrom": reviewed["effectiveFrom"],
        "notificationStoreIds": [DB_STORE_A],
        "inFlightPolicy": "switch",
        "expectedImpactDigest": reviewed["sessionImpactDigest"],
        "switchReason": "Replace the reviewed instructions for today's work",
        "replacements": [
            {
                "sessionId": row["sessionId"],
                "dueAt": row["dueAt"],
                "assignments": [{"itemId": "opening-area", "assigneeId": "staff-a"}],
            }
            for row in reviewed["sessionImpacts"]
            if row["replacementEligible"]
        ],
    }


def _switch_review(client, draft, reviewed):
    response = client.post(
        f"{PREFIX}/{draft['draftId']}/reviews", json=_switch_command(draft, reviewed)
    )
    assert response.status_code == 201, response.text
    return response.json()


def _state(pg_admin):
    return {
        name: pg_admin.execute(
            f"SELECT to_jsonb(t) AS row FROM {name} t ORDER BY to_jsonb(t)::text"
        ).fetchall()
        for name in (
            "operation_templates",
            "operation_sessions",
            "operation_session_items",
            "operation_item_evidence",
            "declaration_distributions",
            "hq_work_plan_publications",
        )
    }


def test_keep_review_seals_live_session_versions_and_keeps_records(client, pg_admin):
    first = _published(client, _draft(client))
    session = _schedule(client, first)
    draft = _draft(client, 1, label="Revised instruction")
    review = _keep(client, draft, 2001)
    assert len(review["sessionImpactDigest"]) == 64
    assert review["sessionImpacts"][0]["sessionId"] == session["sessionId"]
    assert review["sessionImpacts"][0]["sessionVersion"] == session["version"]
    before = _state(pg_admin)
    response = _publish(client, draft, review)
    assert response.status_code == 200, response.text
    after = _state(pg_admin)
    for table in ("operation_sessions", "operation_session_items", "operation_item_evidence"):
        assert after[table] == before[table]


def test_switch_two_stores_is_atomic_and_replay_recovers_exact_relationships(client, pg_admin):
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES(%s,%s,'staff-a',%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, STORE_A2),
    )
    first = _published(client, _draft(client))
    previous = [_schedule(client, first, store) for store in (DB_STORE_A, STORE_A2)]
    draft = _draft(client, 1, label="New instruction")
    review = _switch_review(client, draft, _keep(client, draft, 2001))
    result = _publish(client, draft, review)
    assert result.status_code == 200, result.text
    receipt = result.json()
    assert set(receipt["cancelledSessionIds"]) == {row["sessionId"] for row in previous}
    assert len(receipt["replacementSessions"]) == 2
    rows = pg_admin.execute(
        "SELECT lifecycle,count(*) AS n FROM operation_sessions GROUP BY lifecycle"
    ).fetchall()
    assert {row["lifecycle"]: row["n"] for row in rows} == {"cancelled": 2, "scheduled": 2}
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_replacements").fetchone()["n"]
        == 2
    )
    before = _state(pg_admin)
    assert _publish(client, draft, review).json() == receipt
    assert client.get(f"{PREFIX}/{draft['draftId']}/publication").json() == receipt
    assert _state(pg_admin) == before
    changed = dict(review, reviewDigest="a" * 64)
    assert _publish(client, draft, changed).status_code == 409


@pytest.mark.parametrize("policy", ["keep", "switch"])
@pytest.mark.parametrize("change", ["open", "new_session", "revoke"])
def test_reviewed_session_or_authority_change_prevents_every_publication_write(
    client, pg_admin, policy, change
):
    first = _published(client, _draft(client))
    session = _schedule(client, first)
    draft = _draft(client, 1)
    review = _keep(client, draft, 2001)
    if policy == "switch":
        review = _switch_review(client, draft, review)
    if change == "open":
        assert (
            client.post(
                f"/v1/operations/sessions/{session['sessionId']}/open",
                params={"storeId": DB_STORE_A},
            ).status_code
            == 200
        )
    elif change == "new_session":
        _schedule(client, first, day="2026-09-11")
    else:
        pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='hq-author'")
    before = _state(pg_admin)
    response = _publish(client, draft, review)
    assert response.status_code == (403 if change == "revoke" else 409), response.text
    assert _state(pg_admin) == before


@pytest.mark.parametrize(
    "invalid", ["missing_assignment", "wrong_role", "missing_session", "stale_impact", "future"]
)
def test_switch_rejects_unreviewed_or_incomplete_replacement_before_cancellation(
    client, pg_admin, invalid
):
    first = _published(client, _draft(client))
    _schedule(client, first)
    draft = _draft(client, 1)
    reviewed = _keep(client, draft, 2099 if invalid == "future" else 2001)
    command = _switch_command(draft, reviewed)
    if invalid == "missing_assignment":
        command["replacements"][0]["assignments"] = []
    elif invalid == "wrong_role":
        command["replacements"][0]["assignments"][0]["assigneeId"] = "hq-author"
    elif invalid == "missing_session":
        command["replacements"] = []
    elif invalid == "stale_impact":
        command["expectedImpactDigest"] = "f" * 64
    before = _state(pg_admin)
    response = client.post(f"{PREFIX}/{draft['draftId']}/reviews", json=command)
    assert response.status_code == (409 if invalid == "stale_impact" else 422), response.text
    assert _state(pg_admin) == before


def test_brand_v1_to_store_v1_switch_keeps_old_pin_and_new_evidence_empty(client, pg_admin):
    first = _published(client, _draft(client))
    session = _schedule(client, first)
    draft = _draft(client, store=DB_STORE_A, label="Store exception")
    review = _switch_review(client, draft, _keep(client, draft, 2001))
    response = _publish(client, draft, review)
    assert response.status_code == 200, response.text
    rows = pg_admin.execute(
        "SELECT template_id::text,template_version,lifecycle FROM operation_sessions "
        "ORDER BY lifecycle"
    ).fetchall()
    assert rows == [
        {"template_id": first["templateId"], "template_version": 1, "lifecycle": "cancelled"},
        {"template_id": draft["templateId"], "template_version": 1, "lifecycle": "scheduled"},
    ]
    assert response.json()["cancelledSessionIds"] == [session["sessionId"]]
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_item_evidence").fetchone()["n"] == 0
    )


def test_second_replacement_insert_failure_rolls_back_first_and_publication(
    client, pg_admin, monkeypatch
):
    from src.infrastructure.persistence import operation_session_versions as versions

    first = _published(client, _draft(client))
    _schedule(client, first)
    _schedule(client, first, day="2026-09-11")
    draft = _draft(client, 1)
    review = _switch_review(client, draft, _keep(client, draft, 2001))
    original = versions.insert_scheduled_session
    calls = []

    def fail_second(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append(result.session_id)
        if len(calls) == 2:
            raise RuntimeError("second replacement write failed")
        return result

    monkeypatch.setattr(versions, "insert_scheduled_session", fail_second)
    before = _state(pg_admin)
    with pytest.raises(RuntimeError, match="second replacement"):
        _publish(client, draft, review)
    assert len(calls) == 2
    assert _state(pg_admin) == before
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_replacements").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("assignee", ["staff-a", "staff-new"])
def test_switch_preserves_real_evidence_and_only_exposes_readable_staff_links(
    client, pg_admin, admin_conn_factory, assignee
):
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES(%s,%s,'staff-new',%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    first = _published(client, _draft(client))
    old = _evidence(client, _schedule(client, first))
    evidence = _state(pg_admin)["operation_item_evidence"]
    draft = _draft(client, 1)
    command = _switch_command(draft, _keep(client, draft, 2001))
    command["replacements"][0]["assignments"][0]["assigneeId"] = assignee
    reviewed = client.post(f"{PREFIX}/{draft['draftId']}/reviews", json=command)
    assert reviewed.status_code == 201, reviewed.text
    result = _publish(client, draft, reviewed.json())
    assert result.status_code == 200, result.text
    new_id = result.json()["replacementSessions"][0]["newSessionId"]
    assert _state(pg_admin)["operation_item_evidence"] == evidence
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (new_id,)
        ).fetchone()["n"]
        == 0
    )
    new = client.get(f"/v1/operations/sessions/{new_id}", params={"storeId": DB_STORE_A}).json()[
        "data"
    ]
    assert new["lifecycle"] == "scheduled" and new["items"][0]["status"] == "missing"
    response = client.get(
        f"/v1/operations/sessions/{old['sessionId']}",
        params={"storeId": DB_STORE_A},
        headers={"Authorization": "Bearer test-staff"},
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["data"]["transitions"]) == (1 if assignee == "staff-a" else 0)
    with admin_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(conn)
        conn.execute("SET LOCAL ROLE authenticated")
        assert conn.execute("SELECT count(*) FROM operation_session_replacements").fetchone()[
            0
        ] == (1 if assignee == "staff-a" else 0)


def test_assignee_revocation_after_review_rejects_switch_without_partial_writes(client, pg_admin):
    first = _published(client, _draft(client))
    _schedule(client, first)
    draft = _draft(client, 1)
    review = _switch_review(client, draft, _keep(client, draft, 2001))
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'")
    before = _state(pg_admin)
    response = _publish(client, draft, review)
    assert response.status_code == 422, response.text
    assert _state(pg_admin) == before


@pytest.mark.parametrize("role", ["app", "authenticated"])
def test_raw_database_cannot_forge_replacement_identity(client, pg_admin, admin_conn_factory, role):
    import psycopg
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    first = _published(client, _draft(client))
    old = _schedule(client, first)
    draft = _draft(client, 1)
    response = _publish(client, draft, _switch_review(client, draft, _keep(client, draft, 2001)))
    assert response.status_code == 200, response.text
    with admin_conn_factory() as conn:
        GucTenantScope(DB_TENANT_A, actor_id="hq-author", actor_role="hq_admin").apply(conn)
        conn.execute("SET LOCAL ROLE " + role)
        assert (
            conn.execute("SELECT count(*) FROM operation_session_replacements").fetchone()[0] == 1
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO operation_session_replacements "
                "SELECT tenant_id,store_id,old_session_id,old_session_id,draft_id,review_id,"
                "old_session_version,old_declaration_ref,old_content_sha256,new_declaration_ref,"
                "new_content_sha256,reason,created_by,created_at "
                "FROM operation_session_replacements"
            )
    assert (
        pg_admin.execute(
            "SELECT template_sha256 FROM operation_sessions WHERE session_id=%s",
            (old["sessionId"],),
        ).fetchone()["template_sha256"]
        == first["contentSha256"]
    )


@pytest.mark.parametrize("first_commit", ["switch", "operation"])
def test_operation_and_switch_serialize_in_both_commit_orders(
    client, pg_admin, monkeypatch, first_commit
):
    from src.infrastructure.api.operation_sessions import PostgresOperationSessionService
    from src.infrastructure.persistence import work_plan_authoring as authoring

    first = _published(client, _draft(client))
    old = _schedule(client, first)
    draft = _draft(client, 1)
    reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
    locked, other_started, release = Event(), Event(), Event()
    statuses, errors = {}, []
    owner = authoring if first_commit == "switch" else PostgresOperationSessionService
    name = "replace_reviewed_sessions" if first_commit == "switch" else "_update_session"
    original = getattr(owner, name)

    def pause(*args, **kwargs):
        locked.set()
        assert release.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, pause if first_commit == "switch" else staticmethod(pause))

    def perform(kind):
        try:
            if kind != first_commit:
                other_started.set()
            response = (
                _publish(client, draft, reviewed)
                if kind == "switch"
                else client.post(
                    f"/v1/operations/sessions/{old['sessionId']}/open",
                    params={"storeId": DB_STORE_A},
                )
            )
            statuses[kind] = response.status_code
        except Exception as exc:
            errors.append(exc)

    first_thread = Thread(target=perform, args=(first_commit,))
    other = "operation" if first_commit == "switch" else "switch"
    second_thread = Thread(target=perform, args=(other,))
    first_thread.start()
    try:
        assert locked.wait(10)
        second_thread.start()
        assert other_started.wait(10)
        deadline = monotonic() + 8
        blocked = False
        while monotonic() < deadline:
            blocked = pg_admin.execute(
                "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE datname=current_database() "
                "AND cardinality(pg_blocking_pids(pid))>0) AS blocked"
            ).fetchone()["blocked"]
            if blocked:
                break
            release.wait(0.02)
        assert blocked, "the opposite transaction never reached the held PostgreSQL lock"
    finally:
        release.set()
        first_thread.join(15)
        if second_thread.ident is not None:
            second_thread.join(15)
    assert not errors and not first_thread.is_alive() and not second_thread.is_alive()
    assert statuses == {first_commit: 200, other: 409}
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_session_replacements").fetchone()[
        "n"
    ] == (1 if first_commit == "switch" else 0)
