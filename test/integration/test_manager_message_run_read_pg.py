"""Actual private source/run metadata controls polling without rewriting its answer receipt."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_message_run_read import PostgresManagerMessageRunRead

from test.integration.test_manager_agent_publication_pg import live_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def reader(env, *, repository=None):
    return PostgresManagerMessageRunRead(repository or env["repo"], input_ttl_seconds=300)


def read(env, *, access=None, repository=None):
    return reader(env, repository=repository).running_message_ids(
        env["conversation"].conversation_id,
        access or env["access"],
        message_ids=(env["message"].message_id,),
        now=datetime.now(UTC),
    )


def test_legacy_unbound_message_has_no_agent_running_state(env):
    assert read(env) == frozenset()


def test_answer_completed_receipt_still_polls_until_actual_run_is_terminal(wakeups, env):
    ctx = live_context(wakeups, env)
    result = PostgresManagerAgentMessages(wakeups).publish_answer(ctx, "먼저 답변합니다.", "early")
    receipt = env["processing"].processing_receipt(
        env["message"].message_id, env["access"], now=datetime.now(UTC)
    )
    assert (
        receipt.status is MessageProcessingStatus.COMPLETED and receipt.result_message_id == result
    )
    assert read(env) == frozenset({env["message"].message_id})
    env["admin"].execute(
        "UPDATE graph_runs SET status='completed',lease_owner=NULL,lease_expires_at=NULL "
        "WHERE run_id=%s",
        (ctx.identity.run_id,),
    )
    assert read(env) == frozenset()
    assert (
        env["processing"].processing_receipt(
            env["message"].message_id, env["access"], now=datetime.now(UTC)
        )
        == receipt
    )


@pytest.mark.security
@pytest.mark.parametrize("change", ["owner", "tenant", "empty_scope", "membership", "service"])
def test_private_run_read_requires_current_authority(wakeups, env, change):
    live_context(wakeups, env)
    access = env["access"]
    if change == "owner":
        access = replace(access, actor_id=env["other"].actor_id)
    elif change == "tenant":
        access = replace(access, tenant_id=str(uuid4()))
    elif change == "empty_scope":
        access = replace(access, authorized_store_ids=frozenset())
    elif change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (access.actor_id,),
        )
    else:
        env["admin"].execute(
            "UPDATE proactive_service_principals SET credential_version='rotated',"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://run-read-rotation'"
        )
    with pytest.raises(PermissionDenied):
        read(env, access=access)


@pytest.mark.security
def test_rls_bypass_role_cannot_read_private_run_metadata(wakeups, env, admin_conn_factory):
    live_context(wakeups, env)
    privileged = PostgresManagerConversationRepository(admin_conn_factory)
    with pytest.raises(PermissionDenied, match="RLS"):
        read(env, repository=privileged)


def test_expired_private_source_does_not_report_a_nonterminal_run(wakeups, env):
    live_context(wakeups, env)
    env["admin"].execute(
        "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
    )
    assert read(env) == frozenset()
