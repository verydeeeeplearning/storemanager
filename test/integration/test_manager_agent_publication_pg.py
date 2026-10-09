"""PLAN70 answers and source-only scope questions use atomic private publication."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied, RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.persistence.manager_agent_message_processing import (
    PostgresManagerAgentMessageProcessingRepository,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource

from test.integration.test_manager_agent_wakeup_pg import context, ensure
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def live_context(wakeups, env):
    result = ensure(wakeups, env)
    env["admin"].execute(
        "UPDATE graph_runs SET status='running',run_version=1,lease_owner='graph-worker',"
        "lease_expires_at=clock_timestamp()+interval '120 seconds' WHERE run_id=%s",
        (result.run_id,),
    )
    return replace(context(env, result), run_version=1, lease_owner="graph-worker")


def test_one_answer_commits_result_receipt_sequence_audit_and_is_replayed(wakeups, env):
    ctx = live_context(wakeups, env)
    messages = PostgresManagerAgentMessages(wakeups)
    result_id = messages.publish_answer(ctx, "매장 원가를 확인할 수 있습니다.", "answer-one")
    assert (
        messages.publish_answer(ctx, "매장 원가를 확인할 수 있습니다.", "answer-one") == result_id
    )
    assert messages.publish_answer(ctx, "추가 최종 문장입니다.", "final-answer") == result_id
    with pytest.raises(ManagerContractConflict, match="changed its body"):
        messages.publish_answer(ctx, "같은 호출의 바뀐 문장입니다.", "answer-one")
    receipt = env["processing"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert (
        receipt.status is MessageProcessingStatus.COMPLETED
        and receipt.result_message_id == result_id
    )
    item = env["repo"].load(
        env["conversation"].conversation_id, env["access"], now=datetime.now(UTC)
    )
    assert (item.version, item.last_sequence) == (3, 2)
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 1
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM audit_log WHERE action='manager_agent_answer'")
        .fetchone()["n"]
        == 1
    )
    # Publishing an answer never revokes a still-live agent's proposal tool authority.
    assert wakeups.assert_current(ctx) is None


@pytest.mark.parametrize("source_claim", ["expired", "reclaimed"])
def test_run_output_survives_expired_or_reclaimed_original_source_claim(wakeups, env, source_claim):
    ctx = live_context(wakeups, env)
    # Fixture's initial lease is safely shortened by a fresh fail/reclaim rather
    # than bypassing the processing lifecycle trigger.
    env["processing"].fail(
        env["message"].message_id,
        env["access"],
        owner="worker-one",
        expected_generation=1,
        now=datetime.now(UTC),
        error_code="retry",
        max_attempts=3,
        retry_at=datetime.now(UTC) + timedelta(milliseconds=30),
    )
    sleep(1.05)
    env["processing"].claim(
        env["message"].message_id,
        env["access"],
        owner="another-worker",
        now=datetime.now(UTC),
        lease_seconds=1,
        max_attempts=3,
    )
    if source_claim == "expired":
        sleep(1.1)
    messages = PostgresManagerAgentMessages(wakeups)
    result_id = messages.publish_answer(ctx, "확인을 마쳤습니다.", "answer-one")
    receipt = env["processing"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert (
        receipt.result_message_id == result_id
        and receipt.status is MessageProcessingStatus.COMPLETED
    )


@pytest.mark.security
@pytest.mark.parametrize("change", ["stop", "version", "lease", "membership", "retention"])
def test_no_answer_is_saved_after_current_execution_authority_changes(wakeups, env, change):
    ctx = live_context(wakeups, env)
    if change == "stop":
        env["admin"].execute(
            "UPDATE graph_runs SET stop_requested_at=clock_timestamp(),"
            "stop_requested_run_version=run_version,stop_reason='owner_request',"
            "stop_requested_by=%s WHERE run_id=%s",
            (env["access"].actor_id, ctx.identity.run_id),
        )
    elif change == "version":
        env["admin"].execute(
            "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s",
            (ctx.identity.run_id,),
        )
    elif change == "lease":
        env["admin"].execute(
            "UPDATE graph_runs SET lease_owner='new-worker' WHERE run_id=%s", (ctx.identity.run_id,)
        )
    elif change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    else:
        sleep(0.02)
        env["admin"].execute(
            "UPDATE agent_conversation_contents SET "
            "expires_at=clock_timestamp()-interval '1 millisecond'"
        )
    with pytest.raises((PermissionDenied, RunStopRequested, VersionUnavailable)):
        PostgresManagerAgentMessages(wakeups).publish_answer(
            ctx, "허용되지 않은 결과입니다.", "answer-one"
        )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_conversation_messages WHERE role='assistant'")
        .fetchone()["n"]
        == 0
    )


def test_store_question_closes_processing_without_any_graph_run_or_tool_authority(wakeups, env):
    second = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'분점')",
        (second, env["access"].tenant_id),
    )
    access = replace(
        env["access"], authorized_store_ids=frozenset({*env["access"].authorized_store_ids, second})
    )
    item = replace(
        env["conversation"],
        conversation_id=str(uuid4()),
        store_ids=tuple(sorted(access.authorized_store_ids)),
    )
    env["repo"].create(
        item,
        access,
        idempotency_key="question-conversation",
        request_hash="a" * 64,
        now=datetime.now(UTC),
    )
    source = env["repo"].append_text(
        item.conversation_id,
        access,
        "어느 매장인가요?",
        client_message_id=str(uuid4()),
        expected_version=1,
        idempotency_key="question-source",
        request_hash="b" * 64,
        now=datetime.now(UTC),
    )
    claim = env["processing"].claim(
        source.message_id,
        access,
        owner="worker-one",
        now=datetime.now(UTC),
        lease_seconds=30,
        max_attempts=3,
    )
    assert (
        wakeups.ensure_message(
            source.message_id,
            access,
            owner="worker-one",
            generation=claim.claim_generation,
            salt_version="v1",
        ).status
        == "selection_required"
    )
    messages = PostgresManagerAgentMessages(wakeups)
    result_id = messages.request_store_selection(
        source.message_id, access, owner="worker-one", generation=claim.claim_generation
    )
    assert (
        messages.request_store_selection(
            source.message_id, access, owner="worker-one", generation=claim.claim_generation
        )
        == result_id
    )
    receipt = env["processing"].processing_receipt(source.message_id, access, now=datetime.now(UTC))
    assert (
        receipt.status is MessageProcessingStatus.COMPLETED
        and receipt.result_message_id == result_id
    )
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == 0


def test_terminal_run_without_an_answer_closes_source_as_failed(wakeups, env):
    ctx = live_context(wakeups, env)
    env["admin"].execute(
        "UPDATE graph_runs SET status='failed',lease_owner=NULL,"
        "lease_expires_at=NULL WHERE run_id=%s",
        (ctx.identity.run_id,),
    )
    PostgresManagerAgentMessages(wakeups).finish_terminal(ctx.identity.run_id, env["access"])
    receipt = env["processing"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert receipt.status is MessageProcessingStatus.FAILED and receipt.error_code == "agent_failed"
    assert receipt.result_message_id is None


@pytest.mark.parametrize("change", ["membership", "service", "source_expiry"])
def test_metadata_discovery_and_retirement_explicitly_close_unusable_sources(wakeups, env, change):
    if change == "source_expiry":
        wakeups._inputs = PostgresManagerMessageInputSource(env["processing"], input_ttl_seconds=1)
    ctx = live_context(wakeups, env)
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "service":
        env["admin"].execute(
            "UPDATE proactive_service_principals SET credential_version='manager-rotated',"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://rotation'"
        )
    else:
        sleep(1.1)
    processing = PostgresManagerAgentMessageProcessingRepository(
        env["app"], maintenance_conn_factory=env["maintenance"]
    )
    found = processing.due_messages(tenant_id=env["access"].tenant_id, limit=10)
    assert tuple(source.message_id for source in found) == (env["message"].message_id,)
    with pytest.raises(PermissionDenied):
        wakeups.assert_current(ctx)
    retired = processing.retire_unprocessable(
        tenant_id=env["access"].tenant_id,
        message_id=env["message"].message_id,
        now=datetime.now(UTC),
    )
    assert retired.status is MessageProcessingStatus.FAILED
    assert retired.error_code == (
        "retention_expired" if change == "source_expiry" else "access_revoked"
    )
    assert processing.due_messages(tenant_id=env["access"].tenant_id, limit=10) == ()
