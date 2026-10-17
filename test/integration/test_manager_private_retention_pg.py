"""Agent-independent app-role purge deletes only expired, bounded tenant records."""

from datetime import UTC, datetime
from time import sleep
from uuid import uuid4

import pytest
from psycopg.errors import InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.persistence.manager_agent_attestations import (
    PostgresManagerAgentAttestations,
)
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_private_retention import PostgresManagerPrivateRetention
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import ask_owner
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def wait_until_expired(expires_at):
    sleep(max(0, (expires_at - datetime.now(UTC)).total_seconds()) + 0.05)


def close_agent(monkeypatch):
    monkeypatch.setenv("MANAGER_AGENT_ENABLED", "false")
    monkeypatch.delenv("MANAGER_MESSAGE_MAINTENANCE_DSN", raising=False)
    monkeypatch.delenv("MANAGER_MESSAGE_PROCESSING_ENABLED", raising=False)


def test_expired_outputs_are_erased_in_bounded_tenant_batches_without_agent_or_owner(
    proposed_env, request, monkeypatch
):
    # Retention is declared before actual acceptance; immutable output timestamps stay untouched.
    proposed_env[0]._retention_seconds = 30
    value = request.getfixturevalue("followup_env")
    app, admin = value["env"]["app"], value["env"]["admin"]
    tenant = value["env"]["access"].tenant_id
    writer = PostgresManagerAgentOperationalOutput(app, sources=value["sources"])
    refs = [
        writer.publish_final(value["context"], "기록된 첫 결과입니다.", "purge-result-one"),
        writer.publish_final(value["context"], "기록된 두 번째 결과입니다.", "purge-result-two"),
    ]
    retention = PostgresManagerPrivateRetention(app, batch_size=1)
    close_agent(monkeypatch)
    assert retention.purge_outputs(tenant) == 0
    expiry = admin.execute(
        "SELECT max(expires_at) AS expiry FROM agent_manager_operational_outputs "
        "WHERE tenant_id=%s",
        (tenant,),
    ).fetchone()["expiry"]
    wait_until_expired(expiry)
    # The cleanup carries no actor claim, and an unrelated scope cannot erase these records.
    assert retention.purge_outputs(str(uuid4())) == 0
    assert admin.execute(
        "SELECT count(*) n FROM agent_manager_operational_outputs WHERE tenant_id=%s", (tenant,)
    ).fetchone()["n"] == len(refs)
    assert retention.purge_outputs(tenant) == 1
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_operational_outputs WHERE tenant_id=%s", (tenant,)
        ).fetchone()["n"]
        == 1
    )
    assert retention.purge_outputs(tenant) == 1
    assert retention.purge_outputs(tenant) == 0


def test_expired_private_question_is_physically_erased_after_owner_revocation(
    followup_env, monkeypatch
):
    value = followup_env
    value["tools"]._retention_seconds = 5
    ask_owner(value, text="점주의 결정을 기다리는 비공개 질문입니다.")
    note_ref = value["tools"].terminal_receipt(value["context"]).result_ref
    note_id = note_ref.rsplit(":", 1)[-1]
    app, admin = value["env"]["app"], value["env"]["admin"]
    access = value["env"]["access"]
    retention = PostgresManagerPrivateRetention(app)
    close_agent(monkeypatch)
    assert retention.purge_notes(access.tenant_id) == 0
    expiry = admin.execute(
        "SELECT expires_at FROM agent_manager_case_notes WHERE note_id=%s", (note_id,)
    ).fetchone()["expires_at"]
    admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
        (access.tenant_id, access.actor_id),
    )
    wait_until_expired(expiry)
    assert retention.purge_notes(access.tenant_id) == 1
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_case_notes WHERE note_id=%s", (note_id,)
        ).fetchone()["n"]
        == 0
    )
    # Canonical tool evidence is separate; erasing a private body creates no new decision.
    assert (
        admin.execute(
            "SELECT count(*) n FROM agent_manager_case_tool_receipts WHERE result_ref=%s",
            (note_ref,),
        ).fetchone()["n"]
        == 1
    )


def test_expired_human_confirmation_is_erased_without_a_configured_message_worker(
    proposed_env, monkeypatch
):
    repository, _, value, _, _ = proposed_env
    repository._retention_seconds = 10
    receipt = repository.confirm(
        reviews(propose(proposed_env)), value["access"], idempotency_key="retention-accept"
    )
    access = value["access"]
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    service = PostgresManagerAgentAttestations(value["app"])
    view = service.review(
        identity, store_id=value["conversation"].store_ids[0], case_id=receipt.outcomes[0].case_id
    )
    proof = service.confirm(
        identity,
        store_id=view.store_id,
        case_id=view.case_id,
        accepted_snapshot_id=view.accepted_snapshot_id,
        contract_hash=view.contract_hash,
        expected_case_version=view.case_version,
        confirmed=True,
        idempotency_key="retention-human-proof",
    )
    retention = PostgresManagerPrivateRetention(value["app"])
    close_agent(monkeypatch)
    assert retention.purge_attestations(access.tenant_id) == 0
    wait_until_expired(proof.expires_at)
    assert retention.purge_attestations(access.tenant_id) == 1
    assert (
        value["admin"]
        .execute(
            "SELECT count(*) n FROM agent_manager_human_attestations WHERE attestation_id=%s",
            (proof.attestation_id,),
        )
        .fetchone()["n"]
        == 0
    )


@pytest.mark.security
@pytest.mark.parametrize(
    "query",
    [
        "SELECT app.purge_manager_operational_outputs(%s,%s)",
        "SELECT app.purge_manager_agent_case_notes(%s,%s)",
        "SELECT app.purge_manager_human_attestations(%s,%s)",
    ],
)
@pytest.mark.parametrize("mismatch", ["tenant", "unbounded"])
def test_database_purge_rejects_mismatched_scope_and_unbounded_limit(env, query, mismatch):
    tenant = env["access"].tenant_id
    target, limit = (str(uuid4()), 1) if mismatch == "tenant" else (tenant, 1001)
    with pytest.raises(InsufficientPrivilege), env["app"]() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        conn.execute(query, (target, limit))
