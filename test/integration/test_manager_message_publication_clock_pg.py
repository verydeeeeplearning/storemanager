"""Q03 Phase 2 actual app-role clock/rollback contracts. Authoring only by child.

계획 단계 run 잠금 대기 시험은 PLAN70 8.4에서 옛 계획 게시와 함께 지웠다. 이 파일에는 메시지
처리 완료의 시계와 롤백 시험이 남아 있다.

No fixture disables triggers or rewrites immutable timestamps/DTOs. The parent
alone executes this file; natural DB deadlines and real queued locks are used.
"""

from datetime import timedelta

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus
from src.domain.errors import IllegalTransition, PermissionDenied

from test.integration.test_manager_message_processing_pg import (
    claim,
    database_now,
    result,
)
from test.integration.test_manager_message_processing_pg import (
    env as env,
)
from test.integration.test_manager_message_processing_pg import (
    short_retention_env as short_retention_env,
)
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration


def wait_until(cur, deadline):
    row = cur.execute("SELECT clock_timestamp() AS now").fetchone()
    current = row["now"] if isinstance(row, dict) else row[0]
    cur.execute("SELECT pg_sleep(%s)", (max(0, (deadline - current).total_seconds()) + 0.05,))


def receipt_row(value):
    return (
        value["admin"]
        .execute(
            "SELECT * FROM agent_message_processing WHERE message_id=%s",
            (value["message"].message_id,),
        )
        .fetchone()
    )


def private_counts(value):
    tables = (
        "agent_conversation_contents",
        "agent_conversation_messages",
        "agent_intent_drafts",
        "agent_intent_revisions",
        "agent_manager_events",
        "manager_cases",
        "outbox",
    )
    assert_decision_ledger_absent(value["admin"])
    return {
        table: value["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        for table in tables
    }


@pytest.mark.parametrize("skew", [-900, 900])
def test_actual_typed_completion_preserves_original_content_and_result_timestamps(env, skew):
    claimed = claim(env)
    answer = result(env)
    before = database_now(env)
    done = env["processing"].complete(
        env["message"].message_id,
        env["access"],
        answer,
        owner="worker-one",
        expected_generation=claimed.claim_generation,
        now=before + timedelta(seconds=skew),
    )
    after = database_now(env)
    row = (
        env["admin"]
        .execute(
            "SELECT m.created_at AS message_at,c.created_at AS prepared_at,c.content_sha256 "
            "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "USING(tenant_id,content_id) WHERE m.message_id=%s",
            (answer.message_id,),
        )
        .fetchone()
    )
    assert done.status is MessageProcessingStatus.COMPLETED
    assert row["message_at"] == answer.created_at
    assert row["prepared_at"] == answer.content.prepared_at
    assert row["content_sha256"] == answer.content.content_sha256
    updated = (
        env["admin"]
        .execute(
            "SELECT updated_at FROM agent_conversations WHERE conversation_id=%s",
            (answer.conversation_id,),
        )
        .fetchone()["updated_at"]
    )
    assert before <= updated <= after


@pytest.mark.parametrize("boundary", ["lease", "retention"])
def test_actual_completion_final_write_wait_rolls_back_answer_and_receipt(
    request, monkeypatch, boundary
):
    value = request.getfixturevalue("short_retention_env" if boundary == "retention" else "env")
    claimed = claim(value, lease_seconds=1 if boundary == "lease" else 30)
    answer = result(value)
    deadline = claimed.lease_until if boundary == "lease" else value["conversation"].expires_at
    before = private_counts(value)
    original = value["processing"]._persist_processing

    def delayed_commit(cur, completed):
        stored = original(cur, completed)
        assert stored.status is MessageProcessingStatus.COMPLETED
        wait_until(cur, deadline)
        return stored

    monkeypatch.setattr(value["processing"], "_persist_processing", delayed_commit)
    with pytest.raises(IllegalTransition if boundary == "lease" else PermissionDenied):
        value["processing"].complete(
            value["message"].message_id,
            value["access"],
            answer,
            owner="worker-one",
            expected_generation=claimed.claim_generation,
            now=database_now(value),
        )
    assert private_counts(value) == before
    assert receipt_row(value)["status"] == "processing"
    assert receipt_row(value)["claim_generation"] == claimed.claim_generation
