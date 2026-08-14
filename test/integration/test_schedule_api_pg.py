"""PLAN_40 F03 local schedule/vacancy proposal slice on PostgreSQL/RLS."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.schedules import PostgresScheduleService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_WEEK = date(2026, 7, 13)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
# Approval execution deadlines are enforced by the DB clock (`clock_timestamp()` in
# approval_reader._decide) — a safety control that deliberately does not trust an
# app-supplied time, so it cannot be frozen with the injected _NOW.  A runtime approval
# deadline therefore has to sit in the future of *both* clocks: the frozen _NOW that
# stamps the preparation and the real clock that decides the approval.
_RUNTIME_DEADLINE = datetime.now(UTC) + timedelta(days=1)
_OWNER = "schedule-owner"
_MANAGER = "schedule-manager"
_STAFF = "schedule-staff"
_FORGED = "schedule-forged"
_STAFF_A = "staff-a"
_STAFF_B = "staff-b"
_STAFF_AFTER_SNAPSHOT = "staff-after-snapshot"
_RUNTIME_REQUESTER = "33333333-3333-4333-8333-333333333333"
_RUNTIME_REVIEWER = "44444444-4444-4444-8444-444444444444"


@pytest.fixture
def schedule_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for actor, role in (
        (_OWNER, "owner"),
        (_MANAGER, "store_manager"),
        (_STAFF, "staff"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    for staff_id in (_STAFF_A, _STAFF_B):
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
            "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
            (str(uuid4()), DB_TENANT_A, staff_id, staff_id),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_A, staff_id, DB_STORE_A),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "staff-b": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_A),
        "staff-after-snapshot": ProductIdentity(
            DB_TENANT_A, _STAFF_AFTER_SNAPSHOT, "staff", DB_STORE_A
        ),
        "staff-b-cross-store": ProductIdentity(DB_TENANT_A, _STAFF_B, "staff", DB_STORE_B),
        "staff-b-cross-tenant": ProductIdentity(DB_TENANT_B, _STAFF_B, "staff", DB_STORE_B),
        "forged": ProductIdentity(DB_TENANT_A, _FORGED, "store_manager", DB_STORE_A),
    }
    service = PostgresScheduleService(app_conn_factory, clock=lambda: _NOW)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            schedule_service=service,
        )
    )
    return client, pg_admin


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_cycle(client: TestClient) -> str:
    response = client.post(
        "/v1/schedules/cycles",
        headers=_auth("manager"),
        json={
            "store_id": DB_STORE_A,
            "week_start": _WEEK.isoformat(),
            "timezone": "Asia/Seoul",
            "idempotency_key": "cycle:2026-07-13",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _draft_payload(expected_version: int, *, key: str, start_hour: int = 0):
    return {
        "expected_version": expected_version,
        "assignments": [
            {
                "assignment_id": "assignment-a",
                "staff_id": _STAFF_A,
                "start_at": datetime(2026, 7, 13, start_hour, tzinfo=UTC).isoformat(),
                "end_at": datetime(2026, 7, 13, start_hour + 8, tzinfo=UTC).isoformat(),
                "break_minutes": 60,
                "availability_basis": "missing",
            }
        ],
        "uncovered_slots": [],
        "soft_tradeoffs": ["manual demand source"],
        "ruleset_version": "labor-rules:test-v1",
        "idempotency_key": key,
    }


def test_schedule_cycle_and_draft_are_immutable_proposals_with_exact_diff(schedule_client):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)

    first = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(0, key="draft:1"),
    )

    assert first.status_code == 201
    draft = first.json()
    assert draft["version"] == 1
    assert draft["effect_capability"] == "PROPOSAL_ONLY"
    assert draft["approval_contract"] == "A1"
    assert draft["execution_status"] == "approval_required"
    assert draft["approval_ready"] is False
    assert draft["blocking_inputs"] == ["staff_availability"]
    assert draft["external_effect_count"] == 0

    second_payload = _draft_payload(1, key="draft:2", start_hour=1)
    second = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=second_payload,
    )
    assert second.status_code == 201
    assert second.json()["diff"]["changed"][0]["assignment_id"] == "assignment-a"

    stale = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(1, key="draft:stale", start_hour=2),
    )
    assert stale.status_code == 409

    listing = client.get(
        "/v1/schedules",
        headers=_auth("owner"),
        params={
            "store_id": DB_STORE_A,
            "date_from": _WEEK.isoformat(),
            "date_to": "2026-07-19",
        },
    )
    assert listing.status_code == 200
    envelope = listing.json()
    assert envelope["primary_capability_id"] == "peo01"
    assert envelope["effect_capability"] == "PROPOSAL_ONLY"
    assert envelope["data"]["current_drafts"][0]["version"] == 2
    assert envelope["data"]["static_prototype"] is False
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0


def test_employee_availability_invalidates_old_draft_and_prepares_exact_fail_closed_saga(
    schedule_client,
):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    availability = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 0,
            "available_windows": [
                {
                    "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                    "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
                }
            ],
            "idempotency_key": "availability:staff-a:1",
        },
    )
    assert availability.status_code == 200
    assert availability.json()["staff_id"] == _STAFF_A
    assert availability.json()["source"] == "employee_self"

    first = client.post(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        headers=_auth("manager"),
        json=_draft_payload(0, key="draft:availability:1"),
    )
    assert first.status_code == 201
    draft = first.json()
    assert draft["approval_ready"] is True
    assert draft["assignments"][0]["availability_basis"] == "employee_submission"
    assert draft["input_stale"] is False

    prepared = client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("manager"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": datetime(2026, 7, 15, 14, tzinfo=UTC).isoformat(),
            "idempotency_key": "schedule-approval:1",
        },
    )
    assert prepared.status_code == 201
    plan = prepared.json()
    assert plan["runtime_linkage_status"] == "unavailable"
    assert plan["usable"] is True
    assert plan["recipient_ids"] == [_STAFF_A]
    assert plan["aggregate_steps"][0]["tool_name"] == "schedule_shift_version_commit"
    assert plan["aggregate_steps"][1]["tool_name"] == "schedule_staff_notify"
    assert {step["risk_tier"] for step in plan["aggregate_steps"]} == {"R3"}
    deadline = datetime.fromisoformat(plan["execute_before"].replace("Z", "+00:00"))
    assert all(
        datetime.fromisoformat(step["execute_before"]).astimezone(UTC) == deadline.astimezone(UTC)
        for step in plan["aggregate_steps"]
    )
    assert admin.execute("SELECT count(*) AS count FROM approval_requests").fetchone()["count"] == 0
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    changed = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 1,
            "unavailable_windows": [
                {
                    "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                    "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
                }
            ],
            "idempotency_key": "availability:staff-a:2",
        },
    )
    assert changed.status_code == 200
    detail = client.get(f"/v1/schedules/drafts/{draft['id']}", headers=_auth("manager"))
    assert detail.status_code == 200
    assert detail.json()["data"]["input_stale"] is True
    replayed_old = client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("manager"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": datetime(2026, 7, 15, 14, tzinfo=UTC).isoformat(),
            "idempotency_key": "schedule-approval:1",
        },
    )
    assert replayed_old.status_code == 201
    assert replayed_old.json()["usable"] is False
    assert replayed_old.json()["approval_executable"] is False
    assert replayed_old.json()["approval_request_id"] is None
    assert replayed_old.json()["outbox_id"] is None
    stale = client.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("manager"),
        json={
            "channel": "app",
            "execute_before": datetime(2026, 7, 15, 15, tzinfo=UTC).isoformat(),
            "idempotency_key": "schedule-approval:stale",
        },
    )
    assert stale.status_code == 409


# PLAN_44 Phase 3: `test_schedule_approval_runs_shared_graph_and_exact_local_saga`는
# capability 그래프 전체를 조립해 tick→승인→saga 실경로를 검증했다. 그래프가 제거돼
# 여기서는 검증할 수 없으므로 PLAN_45 도너 인수 요구(A10)로 이관했다.


def test_vacancy_detection_uses_only_confirmed_absence_and_never_contacts(schedule_client):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    availability = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-b"),
        json={
            "expected_version": 0,
            "available_windows": [
                {
                    "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                    "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
                }
            ],
            "idempotency_key": "vacancy-availability:staff-b:1",
        },
    )
    assert availability.status_code == 200
    absent_shift = str(uuid4())
    neutral_shift = str(uuid4())
    absent_attendance = str(uuid4())
    neutral_attendance = str(uuid4())
    correction_id = str(uuid4())
    requested_event_id = str(uuid4())
    approved_event_id = str(uuid4())
    for shift_id, staff_id, day in (
        (absent_shift, _STAFF_A, 13),
        (neutral_shift, _STAFF_B, 14),
    ):
        admin.execute(
            "INSERT INTO shifts(id,tenant_id,store_id,staff_id,start_at,end_at,"
            "break_minutes,status) VALUES (%s,%s,%s,%s,%s,%s,60,'committed')",
            (
                shift_id,
                DB_TENANT_A,
                DB_STORE_A,
                staff_id,
                datetime(2026, 7, day, 0, tzinfo=UTC),
                datetime(2026, 7, day, 8, tzinfo=UTC),
            ),
        )
    admin.execute(
        "INSERT INTO attendance_records(id,tenant_id,store_id,work_date,staff_id,status) "
        "VALUES (%s,%s,%s,%s,%s,'record_missing'),"
        "(%s,%s,%s,%s,%s,'record_missing')",
        (
            absent_attendance,
            DB_TENANT_A,
            DB_STORE_A,
            date(2026, 7, 13),
            _STAFF_A,
            neutral_attendance,
            DB_TENANT_A,
            DB_STORE_A,
            date(2026, 7, 14),
            _STAFF_B,
        ),
    )
    admin.execute(
        "INSERT INTO attendance_corrections("
        "id,tenant_id,store_id,staff_id,original_attendance_id,proposed_change,reason,"
        "preview_hash,idempotency_key,requested_by,requested_role) "
        "VALUES (%s,%s,%s,%s,%s,%s,'employee confirmed absence',%s,%s,%s,'staff')",
        (
            correction_id,
            DB_TENANT_A,
            DB_STORE_A,
            _STAFF_A,
            absent_attendance,
            Jsonb({"status": "confirmed_absence"}),
            "a" * 64,
            "absence-correction:1",
            _STAFF_A,
        ),
    )
    admin.execute(
        "INSERT INTO attendance_correction_events("
        "id,tenant_id,store_id,correction_id,sequence,event_type,resulting_state,"
        "actor_id,actor_role,reason) VALUES "
        "(%s,%s,%s,%s,1,'requested','pending',%s,'staff','request')",
        (
            requested_event_id,
            DB_TENANT_A,
            DB_STORE_A,
            correction_id,
            _STAFF_A,
        ),
    )
    admin.execute(
        "INSERT INTO attendance_correction_events("
        "id,tenant_id,store_id,correction_id,sequence,event_type,resulting_state,"
        "actor_id,actor_role,reason,decision_ref,supersedes_event_id) VALUES "
        "(%s,%s,%s,%s,2,'approved','approved',%s,'store_manager','review',%s,%s)",
        (
            approved_event_id,
            DB_TENANT_A,
            DB_STORE_A,
            correction_id,
            _MANAGER,
            f"a2:{'b' * 64}",
            requested_event_id,
        ),
    )

    response = client.post(
        "/v1/vacancies/detect",
        headers=_auth("manager"),
        json={
            "store_id": DB_STORE_A,
            "date_from": _WEEK.isoformat(),
            "date_to": "2026-07-19",
            "timezone": "Asia/Seoul",
        },
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["items"]) == 1
    assert data["items"][0]["attendance_record_id"] == absent_attendance
    assert data["items"][0]["absence_evidence_ref"].endswith(approved_event_id)
    assert data["items"][0]["candidate_order"] == [_STAFF_B]
    assert data["items"][0]["contact_state"] == "not_prepared"
    assert data["neutral_record_missing_ignored"] == 1
    assert response.json()["contributing_capability_refs"] == ["peo02"]
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    vacancy_id = data["items"][0]["id"]
    affected_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-a"))
    candidate_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-b"))
    assert affected_self.status_code == candidate_self.status_code == 200
    assert "affected_staff" in affected_self.json()["data"]["relations"]
    candidate_data = candidate_self.json()["data"]
    assert candidate_data["relations"] == ["candidate"]
    assert candidate_data["candidate_eligible"] is True
    assert candidate_data["available_response_options"] == [
        "available",
        "unavailable",
        "question",
    ]
    assert candidate_self.json()["available_actions"] == [
        "submit_response",
        "submit_objection",
    ]
    assert {
        "attendance_record_id",
        "absence_evidence_ref",
        "staff_id",
        "candidate_order",
        "candidate_snapshot",
        "responses",
        "fairness_reviews",
        "payload",
    }.isdisjoint(candidate_data)

    admin.execute(
        "INSERT INTO staff(id,tenant_id,staff_id,name,employment_status,"
        "self_consent_ref,is_minor) VALUES (%s,%s,%s,%s,'employed','consent:test',false)",
        (
            str(uuid4()),
            DB_TENANT_A,
            _STAFF_AFTER_SNAPSHOT,
            _STAFF_AFTER_SNAPSHOT,
        ),
    )
    admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'staff','active')",
        (
            str(uuid4()),
            DB_TENANT_A,
            _STAFF_AFTER_SNAPSHOT,
            DB_STORE_A,
        ),
    )
    assert (
        client.get(
            f"/v1/vacancies/{vacancy_id}/me",
            headers=_auth("staff-after-snapshot"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/v1/vacancies/{vacancy_id}/me",
            headers=_auth("staff-b-cross-store"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/v1/vacancies/{vacancy_id}/me",
            headers=_auth("staff-b-cross-tenant"),
        ).status_code
        == 422
    )
    assert client.get(f"/v1/vacancies/{vacancy_id}", headers=_auth("staff-b")).status_code == 403
    manager_case = admin.execute(
        "SELECT feature_id,lifecycle,approval_refs,outbox_refs,receipt_refs "
        "FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
        (DB_TENANT_A, f"schedule-vacancy:{vacancy_id}"),
    ).fetchone()
    assert manager_case is not None
    assert manager_case["feature_id"] == "F03"
    assert manager_case["lifecycle"] == "detected"
    assert manager_case["approval_refs"] == []
    assert manager_case["outbox_refs"] == []
    assert manager_case["receipt_refs"] == []
    preview = client.post(
        f"/v1/vacancies/{vacancy_id}/approval-previews",
        headers=_auth("manager"),
        json={
            "candidate_ids": [_STAFF_B],
            "channel": "app",
            "execute_before": datetime(2026, 7, 15, 14, tzinfo=UTC).isoformat(),
            "idempotency_key": "vacancy-preview:1",
        },
    )
    assert preview.status_code == 201
    assert preview.json()["approval_contract"] == "A1"
    assert preview.json()["risk_tier"] == "R3"
    assert preview.json()["external_effect_count"] == 0

    accepted = client.post(
        f"/v1/vacancies/{vacancy_id}/responses/me",
        headers=_auth("staff-b"),
        json={"response": "available", "idempotency_key": "vacancy-response:1"},
    )
    assert accepted.status_code == 201
    assert accepted.json()["payload"]["constraint_revalidation"]["status"] == "passed"
    accepted_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-b"))
    assert accepted_self.json()["data"]["response_state"] == "available"
    assert "withdraw_response" in accepted_self.json()["available_actions"]
    selected = client.post(
        f"/v1/vacancies/{vacancy_id}/selection-proposals",
        headers=_auth("manager"),
        json={"candidate_id": _STAFF_B, "idempotency_key": "vacancy-selection:1"},
    )
    assert selected.status_code == 201
    withdrawn = client.post(
        f"/v1/vacancies/{vacancy_id}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "schedule changed", "idempotency_key": "vacancy-withdraw:1"},
    )
    assert withdrawn.status_code == 201
    assert withdrawn.json()["payload"]["vacancy_reopened"] is True
    objection = client.post(
        f"/v1/vacancies/{vacancy_id}/objections/me",
        headers=_auth("staff-b"),
        json={"reason": "burden review", "idempotency_key": "vacancy-objection:1"},
    )
    assert objection.status_code == 201
    review = client.post(
        f"/v1/vacancies/{vacancy_id}/fairness-reviews",
        headers=_auth("manager"),
        json={
            "objection_id": objection.json()["id"],
            "outcome": "adjustment_required",
            "reason": "withdrawn candidate removed",
            "idempotency_key": "vacancy-review:1",
        },
    )
    assert review.status_code == 201
    completed_self = client.get(f"/v1/vacancies/{vacancy_id}/me", headers=_auth("staff-b"))
    assert completed_self.json()["data"]["response_state"] == "withdrawn"
    assert completed_self.json()["data"]["objection_state"] == "reviewed"
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND source_ref=%s",
            (DB_TENANT_A, f"schedule-vacancy:{vacancy_id}"),
        ).fetchone()["lifecycle"]
        == "needs_takeover"
    )
    detail = client.get(f"/v1/vacancies/{vacancy_id}", headers=_auth("manager"))
    assert detail.status_code == 200
    assert detail.json()["data"]["coordination_state"] == "reopened"
    assert (
        detail.json()["data"]["candidate_snapshot"]["fairness_audit"]["response_penalty_applied"]
        is False
    )
    assert (
        admin.execute("SELECT count(*) AS count FROM notification_deliveries").fetchone()["count"]
        == 0
    )
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    replay = client.post(
        "/v1/vacancies/detect",
        headers=_auth("manager"),
        json={
            "store_id": DB_STORE_A,
            "date_from": _WEEK.isoformat(),
            "date_to": "2026-07-19",
        },
    )
    assert replay.status_code == 200
    assert len(replay.json()["data"]["items"]) == 1


@pytest.mark.security
def test_schedule_api_enforces_role_membership_and_store_scope(schedule_client):
    client, _ = schedule_client
    params = {
        "store_id": DB_STORE_A,
        "date_from": _WEEK.isoformat(),
        "date_to": "2026-07-19",
    }

    assert client.get("/v1/schedules", headers=_auth("staff"), params=params).status_code == 403
    assert client.get("/v1/schedules", headers=_auth("forged"), params=params).status_code == 403
    assert (
        client.get(
            "/v1/schedules",
            headers=_auth("manager"),
            params={**params, "store_id": DB_STORE_B},
        ).status_code
        == 403
    )


@pytest.mark.security
def test_availability_subject_is_always_derived_from_verified_staff_identity(schedule_client):
    client, admin = schedule_client
    cycle_id = _create_cycle(client)
    payload = {
        "expected_version": 0,
        "available_windows": [
            {
                "start_at": datetime(2026, 7, 13, 0, tzinfo=UTC).isoformat(),
                "end_at": datetime(2026, 7, 13, 8, tzinfo=UTC).isoformat(),
            }
        ],
        "idempotency_key": "subject-scope:1",
    }

    assert (
        client.put(
            f"/v1/schedules/cycles/{cycle_id}/availability/me",
            headers=_auth("owner"),
            json=payload,
        ).status_code
        == 403
    )
    assert (
        client.put(
            f"/v1/schedules/cycles/{cycle_id}/availability/me",
            headers=_auth("staff-a"),
            json={**payload, "staff_id": _STAFF_B},
        ).status_code
        == 422
    )
    accepted = client.put(
        f"/v1/schedules/cycles/{cycle_id}/availability/me",
        headers=_auth("staff-a"),
        json=payload,
    )
    assert accepted.status_code == 200
    assert accepted.json()["staff_id"] == _STAFF_A
    assert admin.execute(
        "SELECT staff_id FROM schedule_availability_versions WHERE cycle_id=%s",
        (cycle_id,),
    ).fetchall() == [{"staff_id": _STAFF_A}]
