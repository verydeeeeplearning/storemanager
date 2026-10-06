"""Real finite recurring review -> atomic parent acceptance, never an umbrella Case."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

from test.integration import test_manager_message_processing_pg as processing_test
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_recovery_pg import _open_review_api
from test.integration.test_manager_message_tick_e2e_pg import (
    _count,
    _receipt,
    _tick_until_completed,
)
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recurring_preview_pg import begin

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture(autouse=True)
def declared_window(monkeypatch, request):
    original = processing_test.append_text
    offset = getattr(request, "param", 0)

    def append_declared(value, **kwargs):
        now = value["admin"].execute("SELECT clock_timestamp() now").fetchone()["now"]
        starts = now + timedelta(days=offset)
        terms = dict(
            starts_at=starts.isoformat(),
            ends_at=(starts + timedelta(days=7)).isoformat(),
            recurrence_seconds=86400,
            restart_mode="latest_only",
        )
        value["recurring_terms"] = terms
        body = (
            f"{terms['starts_at']}부터 {terms['ends_at']}까지 "
            "24시간마다 메뉴 원가를 확인해 주세요. 놓친 확인은 최신 회차 하나로 합쳐 주세요."
        )
        return original(value, body=body, **kwargs)

    monkeypatch.setattr(processing_test, "append_text", append_declared)


@pytest.fixture
def recurring_api(env, start_worker, monkeypatch):
    monkeypatch.setenv("MANAGER_WAKEUPS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RESPONSIBILITIES_ENABLED", "1")
    runner, gateway = begin(env, start_worker)
    _tick_until_completed(env, runner, attempts=4)
    assert _receipt(env)["status"] == "completed"
    _open_review_api(monkeypatch)
    # Explicit approved synthetic operational retention covers the finite period.
    # This never extends the private conversation/evidence retention.
    monkeypatch.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "1209600")
    access = env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    client = TestClient(create_app(product_identity_resolver=lambda _token: owner))
    headers = {"Authorization": "Bearer owner", "Idempotency-Key": "recurring:accept:one"}
    listed = client.get(
        "/v1/manager/intents", params={"message_id": env["message"].message_id}, headers=headers
    )
    assert listed.status_code == 200, listed.text
    [draft] = listed.json()["items"]
    body = {
        "items": [
            dict(
                intent_id=draft["intent_id"],
                draft_version=draft["draft_version"],
                expected_version=draft["draft_version"],
                preview_hash=draft["preview_hash"],
                resolved_target_refs=draft["target_refs"],
            )
        ]
    }
    return dict(
        env=env,
        client=client,
        headers=headers,
        body=body,
        draft=draft,
        gateway=gateway,
        monkeypatch=monkeypatch,
        owner=owner,
    )


def confirm(value, key="recurring:accept:one"):
    response = value["client"].post(
        "/v1/manager/intents/confirm",
        json=value["body"],
        headers={**value["headers"], "Idempotency-Key": key},
    )
    assert response.status_code == 200, response.text
    return response.json()


def accepted_parent(value, expected_state):
    result = confirm(value)
    [outcome] = result["outcomes"]
    assert outcome["status"] == "accepted", result
    assert outcome["case_ids"] == [] and len(outcome["responsibility_ids"]) == 1
    assert outcome["snapshot_id"] and outcome["acceptance_decision_id"]
    env = value["env"]
    [parent] = env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall()
    assert str(parent["responsibility_id"]) == outcome["responsibility_ids"][0]
    assert parent["state"] == expected_state and parent["stop_epoch"] == 0
    assert parent["payload"]["acceptance_ref"] and parent["payload"]["wakeup_ref"]
    assert parent["payload"]["completion_ref"] is None
    assert parent["payload"]["starts_at"] == env["recurring_terms"]["starts_at"]
    assert parent["payload"]["ends_at"] == env["recurring_terms"]["ends_at"]
    [wakeup] = env["admin"].execute("SELECT * FROM agent_wakeup_commitments").fetchall()
    assert (
        wakeup["subject_kind"] == "responsibility" and wakeup["purpose"] == "responsibility_round"
    )
    assert str(wakeup["subject_id"]) == str(parent["responsibility_id"])
    assert wakeup["recurrence_seconds"] == 86400 and wakeup["status"] == "active"
    [snapshot] = (
        env["admin"].execute("SELECT * FROM agent_accepted_responsibility_snapshots").fetchall()
    )
    assert str(snapshot["snapshot_id"]) == outcome["snapshot_id"]
    assert snapshot["payload"]["reviewed_payload"]["schedule"] == env["recurring_terms"]
    assert snapshot["review_hash"] == value["draft"]["preview_hash"]
    assert _count(env, "manager_cases") == 0  # Only a real round creates actual child Cases.
    assert _count(env, "outbox") == 0 and _count(env, "approval_requests") == 0
    assert value["gateway"].stages == ["interpret", "plan"]
    return result, parent, wakeup, snapshot


def test_current_window_accepts_one_real_parent_with_its_exact_registered_wakeup(recurring_api):
    accepted_parent(recurring_api, "ACTIVE")


@pytest.mark.parametrize("declared_window", [1], indirect=True)
def test_future_window_is_scheduled_until_its_original_start_not_claimed_active(recurring_api):
    _, _, wakeup, _ = accepted_parent(recurring_api, "SCHEDULED")
    from datetime import datetime

    assert wakeup["due_at"] == datetime.fromisoformat(
        recurring_api["env"]["recurring_terms"]["starts_at"]
    )


def test_same_and_new_command_keys_replay_one_original_parent_without_duplicate_wakeup(
    recurring_api,
):
    first, parent, wakeup, snapshot = accepted_parent(recurring_api, "ACTIVE")
    assert confirm(recurring_api) == first
    second = confirm(recurring_api, "recurring:accept:second")
    original, replay = first["outcomes"][0], second["outcomes"][0]
    for key in ("responsibility_ids", "snapshot_id", "acceptance_decision_id", "accepted_at"):
        assert replay[key] == original[key]
    env = recurring_api["env"]
    assert env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall() == [parent]
    assert env["admin"].execute("SELECT * FROM agent_wakeup_commitments").fetchall() == [wakeup]
    assert env["admin"].execute(
        "SELECT * FROM agent_accepted_responsibility_snapshots"
    ).fetchall() == [snapshot]


def test_insufficient_operational_retention_does_not_expand_private_ttl_or_activate(recurring_api):
    value = recurring_api
    value["monkeypatch"].setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "3600")
    value["client"] = TestClient(
        create_app(product_identity_resolver=lambda _token: value["owner"])
    )
    [outcome] = confirm(value)["outcomes"]
    assert outcome["status"] == "needs_review"
    assert outcome["reason_code"] == "responsibility_retention_window"
    assert outcome["responsibility_ids"] == [] and outcome["case_ids"] == []
    assert _count(value["env"], "agent_responsibilities") == 0
    assert _count(value["env"], "agent_wakeup_commitments") == 0
    assert _count(value["env"], "manager_cases") == 0


def test_stale_recurring_preview_requires_review_and_cannot_create_a_parent(recurring_api):
    value = recurring_api
    value["body"]["items"][0]["preview_hash"] = "f" * 64
    [outcome] = confirm(value)["outcomes"]
    assert outcome["status"] == "needs_review" and outcome["responsibility_ids"] == []
    assert _count(value["env"], "agent_responsibilities") == 0
    assert _count(value["env"], "agent_wakeup_commitments") == 0


def test_raw_app_cannot_replace_the_registered_wakeup_of_a_genuine_parent(recurring_api):
    _, parent, _, _ = accepted_parent(recurring_api, "ACTIVE")
    env, access = recurring_api["env"], recurring_api["env"]["access"]
    scope = ManagerWorkScope(access.tenant_id, str(parent["store_id"]))
    repository_access = PostgresManagerRepositoryAccess(env["app"])
    actor = repository_access.resolve_human(recurring_api["owner"], scope=scope)
    with pytest.raises((CheckViolation, ForeignKeyViolation, InsufficientPrivilege)):
        with repository_access.session(scope, actor) as cur:
            assert (
                cur.execute(
                    "SELECT responsibility_id FROM agent_responsibilities "
                    "WHERE responsibility_id=%s",
                    (parent["responsibility_id"],),
                ).fetchone()["responsibility_id"]
                == parent["responsibility_id"]
            )
            cur.execute(
                "UPDATE agent_responsibilities SET payload=jsonb_set(payload,'{wakeup_ref}', "
                "'\"wakeup:00000000-0000-4000-8000-000000000099\"'::jsonb) "
                "WHERE responsibility_id=%s",
                (parent["responsibility_id"],),
            )
    assert env["admin"].execute("SELECT * FROM agent_responsibilities").fetchall() == [parent]


def test_cold_private_review_restores_original_parent_receipt_without_any_write(recurring_api):
    value = recurring_api
    result, _, _, _ = accepted_parent(value, "ACTIVE")
    names = (
        "agent_responsibilities",
        "agent_accepted_responsibility_snapshots",
        "agent_accepted_responsibility_links",
        "agent_wakeup_commitments",
        "agent_intent_commands",
        "agent_action_decisions",
        "agent_manager_events",
    )
    before = {
        name: value["env"]["admin"].execute(f"SELECT * FROM {name}").fetchall() for name in names
    }
    cold = TestClient(create_app(product_identity_resolver=lambda _token: value["owner"]))
    response = cold.get(
        "/v1/manager/intents",
        params={"message_id": value["env"]["message"].message_id},
        headers=value["headers"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["accepted_outcomes"] == result["outcomes"]
    assert {
        name: value["env"]["admin"].execute(f"SELECT * FROM {name}").fetchall() for name in names
    } == before


def test_failure_after_real_parent_and_decision_writes_rolls_back_the_entire_acceptance(
    recurring_api,
):
    from src.infrastructure.persistence.manager_decision_repository import (
        PostgresManagerDecisionRepository,
    )

    value = recurring_api
    original = PostgresManagerDecisionRepository._commit
    reached = []

    def fail_receipt(owner, cur, operation, body):
        result = original(owner, cur, operation, body)
        if operation == "confirm_command":
            for name in (
                "agent_responsibilities",
                "agent_accepted_responsibility_snapshots",
                "agent_accepted_responsibility_links",
                "agent_wakeup_commitments",
            ):
                assert cur.execute(f"SELECT count(*) n FROM {name}").fetchone()["n"] == 1
            reached.append(True)
            raise RuntimeError("synthetic failure after real parent acceptance writes")
        return result

    value["monkeypatch"].setattr(PostgresManagerDecisionRepository, "_commit", fail_receipt)
    with pytest.raises(RuntimeError, match="synthetic failure after real parent"):
        confirm(value)
    assert reached == [True]
    for name in (
        "agent_responsibilities",
        "agent_accepted_responsibility_snapshots",
        "agent_accepted_responsibility_links",
        "agent_wakeup_commitments",
        "agent_responsibility_commands",
        "agent_intent_commands",
        "manager_cases",
    ):
        assert _count(value["env"], name) == 0
