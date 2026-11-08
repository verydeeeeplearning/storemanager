"""Actual private intake -> accepted Task settings, replay and current authority."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.persistence.manager_accepted_goal_projection import (
    PostgresManagerAcceptedGoals,
)
from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import (
    propose,
    reviews,
)
from test.integration.test_autonomous_manager_intents_pg import (
    proposed_env as proposed_env,
)
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_conversations_pg import (
    append_text,
    create,
)
from test.integration.test_manager_conversations_pg import (
    conversation_env as conversation_env,
)

pytestmark = pytest.mark.integration


def accept_tasks(value):
    repo, _, source, _, _ = value
    proposal = propose(
        value,
        items=(
            AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "공고 확인"),
            AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "신청 조건 확인"),
        ),
        title="지원사업 준비",
    )
    receipt = repo.confirm(reviews(proposal), source["access"], idempotency_key="mode-accept")
    return tuple(item.case_id for item in receipt.outcomes)


def test_personal_default_is_frozen_at_intake_and_replays_without_touching_tasks(conversation_env):
    source = conversation_env
    create(source)
    access, store = source["access"], source["conversation"].store_ids[0]
    repo = PostgresManagerInteraction(
        source["app"],
        preference_retention_seconds=3600,
        preference_retention_policy_ref="test:interaction-default",
    )
    selected = repo.change_default(
        access,
        store_id=store,
        mode="collaborative",
        expected_version=0,
        idempotency_key="default-choice-one",
    )
    message = append_text(source, interaction_choice_required=True, now=datetime.now(UTC))
    repo.change_default(
        access,
        store_id=store,
        mode="autonomous",
        expected_version=selected.version,
        idempotency_key="default-choice-two",
    )
    assert (
        repo.change_default(
            access,
            store_id=store,
            mode="collaborative",
            expected_version=0,
            idempotency_key="default-choice-one",
        )
        == selected
    )
    stored = (
        source["admin"]
        .execute("SELECT value FROM agent_store WHERE key=%s", (message.message_id,))
        .fetchone()["value"]
    )
    assert stored["mode"] == "collaborative" and stored["source"] == "default"
    with pytest.raises(ManagerContractConflict):
        repo.change_default(
            access,
            store_id=store,
            mode="collaborative",
            expected_version=0,
            idempotency_key="stale-default-key",
        )


def test_new_task_without_any_choice_waits_for_explicit_selection(proposed_env):
    repo, _, source, _, _ = proposed_env
    access = source["access"]
    source["admin"].execute(
        "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES(%s,%s,%s,%s)",
        (
            access.tenant_id,
            ["manager_message_interaction", access.actor_id],
            source["message"].message_id,
            Jsonb(
                {
                    "owner_actor_id": access.actor_id,
                    "mode": None,
                    "choice_required": True,
                    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                }
            ),
        ),
    )
    proposal = propose(proposed_env)
    with pytest.raises(InvalidValue, match="interaction choice"):
        repo.confirm(reviews(proposal), access, idempotency_key="unselected-task")
    assert source["admin"].execute("SELECT count(*) n FROM manager_cases").fetchone()["n"] == 0
    selected = tuple(
        replace(review, interaction_mode="collaborative") for review in reviews(proposal)
    )
    receipt = repo.confirm(selected, access, idempotency_key="selected-task")
    task = PostgresManagerInteraction(source["app"]).get(
        access, store_id=source["conversation"].store_ids[0], case_id=receipt.outcomes[0].case_id
    )
    assert task.mode == "collaborative" and task.source == "task"
    case = proposed_env[4].load(
        task.case_id, GucTenantScope(access.tenant_id), store_id=task.store_id
    )
    context = PostgresManagerAcceptedGoals(source["app"]).conversation_context(
        ProductIdentity(access.tenant_id, access.actor_id, access.role, task.store_id), case
    )
    assert context == {
        "conversation_id": source["conversation"].conversation_id,
        "message_id": source["message"].message_id,
        "store_id": task.store_id,
    }


def test_selected_intake_mode_commits_and_changed_retry_conflicts(conversation_env):
    source = conversation_env
    create(source)
    first = append_text(source, interaction_mode="collaborative")
    row = (
        source["admin"]
        .execute("SELECT value FROM agent_store WHERE key=%s", (first.message_id,))
        .fetchone()
    )
    assert row["value"]["mode"] == "collaborative"
    with pytest.raises(ManagerContractConflict):
        append_text(source, interaction_mode="autonomous")
    assert source["admin"].execute("SELECT count(*) n FROM agent_store").fetchone()["n"] == 1


def test_acceptance_copies_user_selection_and_task_changes_remain_independent(proposed_env):
    _, _, source, _, _ = proposed_env
    access = source["access"]
    source["admin"].execute(
        "INSERT INTO agent_store(tenant_id,namespace,key,value) VALUES(%s,%s,%s,%s)",
        (
            access.tenant_id,
            ["manager_message_interaction", access.actor_id],
            source["message"].message_id,
            Jsonb(
                {
                    "owner_actor_id": access.actor_id,
                    "mode": "collaborative",
                    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                }
            ),
        ),
    )
    cases = accept_tasks(proposed_env)
    repo = PostgresManagerInteraction(source["app"])
    store = source["conversation"].store_ids[0]
    first = repo.get(access, store_id=store, case_id=cases[0])
    assert first.mode == "collaborative" and first.version == 1
    changed = repo.change(
        access,
        store_id=store,
        case_id=cases[0],
        mode="autonomous",
        expected_version=1,
        idempotency_key="mode-change-1",
    )
    assert changed.mode == "autonomous" and changed.version == 2
    assert repo.get(access, store_id=store, case_id=cases[1]).mode == "collaborative"
    assert (
        repo.change(
            access,
            store_id=store,
            case_id=cases[0],
            mode="autonomous",
            expected_version=1,
            idempotency_key="mode-change-1",
        )
        == changed
    )
    with pytest.raises(ManagerContractConflict):
        repo.change(
            access,
            store_id=store,
            case_id=cases[0],
            mode="collaborative",
            expected_version=1,
            idempotency_key="mode-change-1",
        )
    source["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (access.actor_id,)
    )
    with pytest.raises(PermissionDenied):
        repo.change(
            access,
            store_id=store,
            case_id=cases[0],
            mode="autonomous",
            expected_version=1,
            idempotency_key="mode-change-1",
        )


def test_legacy_tasks_have_no_inferred_choice_and_two_connections_cannot_overwrite(proposed_env):
    _, _, source, _, _ = proposed_env
    case = accept_tasks(proposed_env)[0]
    access, store = source["access"], source["conversation"].store_ids[0]
    repo = PostgresManagerInteraction(source["app"])
    assert repo.get(access, store_id=store, case_id=case) is None

    def change(mode):
        try:
            return repo.change(
                access,
                store_id=store,
                case_id=case,
                mode=mode,
                expected_version=0,
                idempotency_key=f"mode-{mode}",
            )
        except ManagerContractConflict:
            return "conflict"

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(change, ["autonomous", "collaborative"]))
    assert outcomes.count("conflict") == 1
    other = replace(access, actor_id=source["other"].actor_id)
    with pytest.raises(PermissionDenied):
        repo.get(other, store_id=store, case_id=case)
