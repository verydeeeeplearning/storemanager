"""A reviewed replacement retires only its old exception case, atomically."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

import pytest
from src.domain.entities.manager_case import (
    CompletionContract,
    CompletionEvidence,
    ManagerCaseKind,
    transition_manager_case,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_hq_session_switch_pg import (
    STORE_A2,
    _draft,
    _keep,
    _publish,
    _published,
    _schedule,
    _state,
    _switch_review,
    client,
)
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration
__all__ = ["client"]

_PATHS = {
    "detected": (),
    "assessing": ("assessing",),
    "planned": ("assessing", "planned"),
    "awaiting_approval": ("assessing", "planned", "awaiting_approval"),
    "executing": ("assessing", "planned", "executing"),
    "monitoring": ("assessing", "planned", "monitoring"),
    "needs_takeover": ("assessing", "needs_takeover"),
    "failed": ("assessing", "failed"),
    "resolved": ("assessing", "planned", "executing", "resolved"),
    "cancelled": ("cancelled",),
}


def _exception(client, session):
    path = f"/v1/operations/sessions/{session['sessionId']}"
    opened = client.post(path + "/open", params={"storeId": DB_STORE_A})
    assert opened.status_code == 200, opened.text
    response = client.post(
        path + "/items/opening-area/evidence",
        params={"storeId": DB_STORE_A},
        headers={"Authorization": "Bearer test-staff"},
        json={
            "expectedVersion": opened.json()["data"]["version"],
            "evidenceRef": f"ack:uncertain:{uuid4()}",
            "kind": "acknowledgment",
            "observedAt": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
            "contentSha256": "e" * 64,
            "targetStatus": "uncertain",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["lifecycle"] == "exception"
    return response.json()["data"]


def _case(pg_admin, session_id):
    rows = pg_admin.execute(
        "SELECT * FROM manager_cases WHERE tenant_id=%s AND store_id=%s "
        "AND source_type='operation_session' AND source_ref=%s",
        (DB_TENANT_A, DB_STORE_A, f"operation-session:{session_id}"),
    ).fetchall()
    assert len(rows) == 1
    return rows[0]


def _snapshot(pg_admin):
    return _state(pg_admin) | {
        name: pg_admin.execute(
            f"SELECT to_jsonb(t) AS row FROM {name} t ORDER BY to_jsonb(t)::text"
        ).fetchall()
        for name in (
            "operation_session_replacements",
            "manager_cases",
            "manager_case_events",
            "manager_case_links",
        )
    }


def _advance(app_conn_factory, case_id, lifecycle):
    repo = PostgresManagerCaseRepository(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A, actor_id="hq-author", actor_role="hq_admin")
    case = repo.load(str(case_id), scope, store_id=DB_STORE_A)
    for name in _PATHS[lifecycle]:
        event_id = str(uuid4())
        change = transition_manager_case(
            case=case,
            expected_tenant_id=DB_TENANT_A,
            expected_store_id=DB_STORE_A,
            target=CaseLifecycle(name),
            event_id=event_id,
            idempotency_key=f"test:case-transition:{event_id}",
            actor_type="product_user",
            actor_ref="hq-author",
            occurred_at=max(datetime.now(UTC), case.updated_at),
            approval_ref="approval:test:case-review" if name == "awaiting_approval" else None,
            completion_contract=CompletionContract(human_attestation_required=True)
            if name == "resolved"
            else None,
            completion_evidence=CompletionEvidence(human_attestation_ref="attestation:test")
            if name == "resolved"
            else None,
        )
        case = repo.compare_and_set(change, case.version, scope, store_id=DB_STORE_A)


@pytest.mark.parametrize("lifecycle", _PATHS)
def test_switch_retires_existing_exception_case_without_claiming_completion(
    client, pg_admin, app_conn_factory, lifecycle
):
    old = _exception(client, _schedule(client, _published(client, _draft(client))))
    assert _case(pg_admin, old["sessionId"])["lifecycle"] == "detected"
    _advance(app_conn_factory, _case(pg_admin, old["sessionId"])["case_id"], lifecycle)
    before_case = _case(pg_admin, old["sessionId"])
    before = _snapshot(pg_admin)
    draft = _draft(client, 1)
    reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
    response = _publish(client, draft, reviewed)
    assert response.status_code == 200, response.text
    receipt = response.json()
    new_id = receipt["replacementSessions"][0]["newSessionId"]
    old_row = pg_admin.execute(
        "SELECT lifecycle,version FROM operation_sessions WHERE session_id=%s",
        (old["sessionId"],),
    ).fetchone()
    assert old_row == {"lifecycle": "cancelled", "version": old["version"] + 1}
    after_case = _case(pg_admin, old["sessionId"])
    terminal = lifecycle in {"resolved", "cancelled"}
    if terminal:
        assert after_case == before_case
    else:
        assert after_case["lifecycle"] == "cancelled"
        assert after_case["resolved_at"] is None
        assert after_case["next_user_action"] is None
        steps = 2 if lifecycle in {"executing", "monitoring", "failed"} else 1
        assert after_case["version"] == before_case["version"] + steps
        assert after_case["evidence_refs"] == before_case["evidence_refs"]
        assert f"hq-work-plan-review:{reviewed['reviewId']}" in after_case["canonical_refs"]
    after = _snapshot(pg_admin)
    assert after["operation_item_evidence"] == before["operation_item_evidence"]
    assert all(event in after["manager_case_events"] for event in before["manager_case_events"])
    appended = [
        event["row"]
        for event in after["manager_case_events"]
        if event not in before["manager_case_events"]
    ]
    assert len(appended) == (0 if terminal else steps)
    assert all(event["actor_ref"] == "hq-author" for event in appended)
    assert all(event["actor_type"] == "product_user" for event in appended)
    new = client.get(f"/v1/operations/sessions/{new_id}", params={"storeId": DB_STORE_A}).json()[
        "data"
    ]
    assert new["lifecycle"] == "scheduled"
    assert new["items"][0]["status"] == "missing"
    assert new["items"][0]["evidence"] == []
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM manager_cases WHERE source_ref=%s",
            (f"operation-session:{new_id}",),
        ).fetchone()["n"]
        == 0
    )
    assert _publish(client, draft, reviewed).json() == receipt
    assert _snapshot(pg_admin) == after


@pytest.mark.security
def test_switch_case_scope_preserves_other_store_tenant_and_source(
    client, pg_admin, app_conn_factory
):
    old = _exception(client, _schedule(client, _published(client, _draft(client))))
    repo = PostgresManagerCaseRepository(app_conn_factory)
    source_ref = f"operation-session:{old['sessionId']}"
    protected = []
    for tenant, store, source_type, reference in (
        (DB_TENANT_A, STORE_A2, "operation_session", source_ref),
        (DB_TENANT_B, DB_STORE_B, "operation_session", source_ref),
        (DB_TENANT_A, DB_STORE_A, "operation_session", "operation-session:unrelated"),
        (DB_TENANT_A, DB_STORE_A, "grant_event", source_ref),
    ):
        change = make_case_change(
            tenant, store, source_ref=reference, source_fingerprint=uuid4().hex * 2
        )
        change = replace(
            change,
            case=replace(
                change.case,
                kind=ManagerCaseKind.EXCEPTION,
                feature_id="F02",
                primary_capability_id="exe01",
                source_type=source_type,
            ),
        )
        repo.create(change, GucTenantScope(tenant), store_id=store)
        protected.append(change.case.case_id)
    before = _snapshot(pg_admin)
    draft = _draft(client, 1)
    reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
    assert _publish(client, draft, reviewed).status_code == 200
    assert _case(pg_admin, old["sessionId"])["lifecycle"] == "cancelled"
    after = _snapshot(pg_admin)
    for table in ("manager_cases", "manager_case_events", "manager_case_links"):
        assert [row for row in after[table] if row["row"]["case_id"] in protected] == [
            row for row in before[table] if row["row"]["case_id"] in protected
        ]


@pytest.mark.parametrize("failure", ["case_event", "after_all_effects"])
def test_switch_case_events_and_all_publication_effects_rollback_together(
    client, pg_admin, monkeypatch, failure
):
    from src.infrastructure.persistence import work_plan_authoring as authoring

    first = _published(client, _draft(client))
    olds = [
        _exception(client, _schedule(client, first, day=day))
        for day in ("2026-09-10", "2026-09-11")
    ]
    draft = _draft(client, 1)
    reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
    reached = []
    if failure == "case_event":
        original_event = PostgresManagerCaseRepository._insert_event

        def fail_event(cur, event):
            original_event(cur, event)
            reached.append(event.event_id)
            raise RuntimeError("case event rollback probe")

        monkeypatch.setattr(
            PostgresManagerCaseRepository, "_insert_event", staticmethod(fail_event)
        )
    else:
        original_switch = authoring.replace_reviewed_sessions

        def fail_after_all(cur, *args, **kwargs):
            result = original_switch(cur, *args, **kwargs)
            assert len(result) == 2
            cur.execute("SELECT lifecycle FROM manager_cases")
            assert {row["lifecycle"] for row in cur.fetchall()} == {"cancelled"}
            reached.extend(row["newSessionId"] for row in result)
            raise RuntimeError("case event rollback probe")

        monkeypatch.setattr(authoring, "replace_reviewed_sessions", fail_after_all)
    before = _snapshot(pg_admin)
    with pytest.raises(RuntimeError, match="case event rollback probe"):
        _publish(client, draft, reviewed)
    assert len(reached) == (1 if failure == "case_event" else 2)
    assert _snapshot(pg_admin) == before
    assert all(_case(pg_admin, old["sessionId"])["lifecycle"] == "detected" for old in olds)


def test_publication_replay_preserves_new_session_and_its_new_exception_case(client, pg_admin):
    _exception(client, _schedule(client, _published(client, _draft(client))))
    draft = _draft(client, 1)
    reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
    response = _publish(client, draft, reviewed)
    assert response.status_code == 200, response.text
    receipt = response.json()
    new_id = receipt["replacementSessions"][0]["newSessionId"]
    new = _exception(client, {"sessionId": new_id})
    before_case = _case(pg_admin, new_id)
    before = _snapshot(pg_admin)
    assert new["lifecycle"] == "exception" and before_case["lifecycle"] == "detected"
    assert _publish(client, draft, reviewed).json() == receipt
    assert _snapshot(pg_admin) == before


@pytest.mark.parametrize("terminal", ["switch", "close"])
def test_delayed_exception_projection_cannot_revive_a_terminal_session(
    client, pg_admin, monkeypatch, terminal
):
    from src.infrastructure.api import operation_sessions as api

    old = _schedule(client, _published(client, _draft(client)))
    ready, release = Event(), Event()
    errors = []
    original = api._operation_session_case_projection

    def pause(entity):
        projection = original(entity)
        if entity.session_id == old["sessionId"] and not ready.is_set():
            ready.set()
            assert release.wait(20), "projection barrier was not released"
        return projection

    monkeypatch.setattr(api, "_operation_session_case_projection", pause)

    def submit():
        try:
            _exception(client, old)
        except Exception as exc:
            errors.append(exc)

    worker = Thread(target=submit)
    worker.start()
    try:
        assert ready.wait(10), "evidence did not reach its post-commit projection"
        committed = pg_admin.execute(
            "SELECT lifecycle,version FROM operation_sessions WHERE session_id=%s",
            (old["sessionId"],),
        ).fetchone()
        assert committed["lifecycle"] == "exception"
        assert pg_admin.execute("SELECT count(*) AS n FROM manager_cases").fetchone()["n"] == 0
        if terminal == "switch":
            draft = _draft(client, 1)
            reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
            response = _publish(client, draft, reviewed)
            assert response.status_code == 200, response.text
        else:
            path = f"/v1/operations/sessions/{old['sessionId']}"
            waived = client.post(
                path + "/items/opening-area/waive",
                params={"storeId": DB_STORE_A},
                headers={"Authorization": "Bearer test-manager"},
                json={"expectedVersion": committed["version"], "reasonRef": "audit:waive-test"},
            )
            assert waived.status_code == 200, waived.text
            closed = client.post(path + "/close", params={"storeId": DB_STORE_A})
            assert closed.status_code == 200, closed.text
        assert pg_admin.execute(
            "SELECT lifecycle FROM operation_sessions WHERE session_id=%s", (old["sessionId"],)
        ).fetchone()["lifecycle"] == ("cancelled" if terminal == "switch" else "closed")
        before_release = _snapshot(pg_admin)
        assert before_release["manager_cases"] == []
    finally:
        release.set()
        worker.join(15)
    assert not worker.is_alive() and not errors
    assert _snapshot(pg_admin) == before_release


def test_only_latest_exception_version_can_create_the_case(client, pg_admin, monkeypatch):
    from src.infrastructure.api import operation_sessions as api

    old = _schedule(client, _published(client, _draft(client)))
    ready = {3: Event(), 4: Event()}
    release = {3: Event(), 4: Event()}
    errors = []
    original = api._operation_session_case_projection

    def pause(entity):
        projection = original(entity)
        if entity.session_id == old["sessionId"]:
            ready[entity.version].set()
            assert release[entity.version].wait(20)
        return projection

    monkeypatch.setattr(api, "_operation_session_case_projection", pause)

    def submit_first():
        try:
            _exception(client, old)
        except Exception as exc:
            errors.append(exc)

    def submit_second():
        try:
            response = client.post(
                f"/v1/operations/sessions/{old['sessionId']}/items/opening-area/evidence",
                params={"storeId": DB_STORE_A},
                headers={"Authorization": "Bearer test-staff"},
                json={
                    "expectedVersion": 3,
                    "evidenceRef": f"ack:second:{uuid4()}",
                    "kind": "acknowledgment",
                    "observedAt": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
                    "contentSha256": "f" * 64,
                    "targetStatus": "uncertain",
                },
            )
            assert response.status_code == 200, response.text
        except Exception as exc:
            errors.append(exc)

    first, second = Thread(target=submit_first), Thread(target=submit_second)
    first.start()
    try:
        assert ready[3].wait(10)
        second.start()
        assert ready[4].wait(10)
        release[3].set()
        first.join(10)
        assert not first.is_alive() and not errors
        assert pg_admin.execute("SELECT count(*) AS n FROM manager_cases").fetchone()["n"] == 0
    finally:
        release[3].set()
        release[4].set()
        first.join(15)
        if second.ident is not None:
            second.join(15)
    assert not first.is_alive() and not second.is_alive() and not errors
    case = _case(pg_admin, old["sessionId"])
    assert case["lifecycle"] == "detected"
    assert case["freshness"]["source_watermark"] == "operation-session-v4:exception"
    assert pg_admin.execute("SELECT count(*) AS n FROM manager_case_events").fetchone()["n"] == 1


def test_projection_failure_rolls_back_case_event_links_without_losing_committed_evidence(
    client, pg_admin, app_conn_factory, monkeypatch
):
    from src.infrastructure.api import operation_sessions as api

    old = _schedule(client, _published(client, _draft(client)))
    captured = []
    original_projection = api._operation_session_case_projection
    original_event = PostgresManagerCaseRepository._insert_event

    def capture(entity):
        captured.append(entity)
        return original_projection(entity)

    def fail_event(cur, event):
        original_event(cur, event)
        raise RuntimeError("projection event rollback probe")

    monkeypatch.setattr(api, "_operation_session_case_projection", capture)
    monkeypatch.setattr(PostgresManagerCaseRepository, "_insert_event", staticmethod(fail_event))
    with pytest.raises(RuntimeError, match="projection event rollback probe"):
        _exception(client, old)
    state = _snapshot(pg_admin)
    assert len(state["operation_item_evidence"]) == 1
    for name in ("manager_cases", "manager_case_events", "manager_case_links"):
        assert state[name] == []
    monkeypatch.setattr(
        PostgresManagerCaseRepository, "_insert_event", staticmethod(original_event)
    )
    service = api.PostgresOperationSessionService(app_conn_factory)
    scope = GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff")
    service._project_current_exception(captured[0], scope, actor_id="staff-a")
    after = _snapshot(pg_admin)
    assert len(after["manager_cases"]) == 1
    assert after["operation_item_evidence"] == state["operation_item_evidence"]
    service._project_current_exception(captured[0], scope, actor_id="staff-a")
    assert _snapshot(pg_admin) == after


def test_projection_holds_source_locks_until_case_commit_before_switch(
    client, pg_admin, monkeypatch
):
    from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector

    old = _schedule(client, _published(client, _draft(client)))
    ready, release = Event(), Event()
    errors, receipts = [], []
    original = PostgresFeatureCaseProjector.project_in_transaction

    def pause(self, cur, projection, *args, **kwargs):
        ready.set()
        assert release.wait(20)
        return original(self, cur, projection, *args, **kwargs)

    monkeypatch.setattr(PostgresFeatureCaseProjector, "project_in_transaction", pause)

    def submit():
        try:
            _exception(client, old)
        except Exception as exc:
            errors.append(exc)

    def switch():
        try:
            draft = _draft(client, 1)
            reviewed = _switch_review(client, draft, _keep(client, draft, 2001))
            response = _publish(client, draft, reviewed)
            assert response.status_code == 200, response.text
            receipts.append(response.json())
        except Exception as exc:
            errors.append(exc)

    projection, publication = Thread(target=submit), Thread(target=switch)
    projection.start()
    try:
        assert ready.wait(10)
        publication.start()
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
        assert blocked, "publication did not wait on the projection's source-state lock"
    finally:
        release.set()
        projection.join(15)
        if publication.ident is not None:
            publication.join(15)
    assert not projection.is_alive() and not publication.is_alive() and not errors
    assert len(receipts) == 1
    assert _case(pg_admin, old["sessionId"])["lifecycle"] == "cancelled"
