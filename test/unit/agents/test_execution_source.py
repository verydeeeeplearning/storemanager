import json
from dataclasses import asdict, replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.services.approval_action_policy import ACTIVE_SNAPSHOT_SCHEMA_VERSION
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agent_execution.postgres_source import PostgresExecutionSource
from src.infrastructure.agent_execution.replay import ReplayExecutionBridge

from test.builders import make_identity, make_policy
from test.unit.agents.test_execution_authority import NOW
from test.unit.agents.test_execution_authority import setup as setup

pytestmark = pytest.mark.security


def source(setup):
    _, _, record, state = setup
    access = ConversationAccess(
        record.tenant_id, record.actor_id, frozenset({record.store_id}), "owner"
    )
    runtime_checks = []
    adapter = PostgresExecutionSource(
        connect=lambda: None,
        scope=None,
        access=SimpleNamespace(resolve=lambda who: access),
        check_runtime=runtime_checks.append,
        load_payload=lambda rec: {},
        resume_from_approval=lambda *args: (_ for _ in ()).throw(PermissionDenied("unbound")),
    )
    identity = make_identity(
        tenant_id=record.tenant_id,
        run_id=record.run_id,
        store_id=record.store_id,
        actor_id=record.actor_id,
        actor_role="owner",
        authority_context={
            "source_ref": record.source_ref,
            "input_expires_at": record.input_expires_at.isoformat(),
            "input_sha256": record.input_sha256,
        },
    )
    policy = make_policy(tenant_id=record.tenant_id)
    row = {
        "run_id": record.run_id,
        "tenant_id": record.tenant_id,
        "store_id": record.store_id,
        "run_version": 1,
        "status": "created",
        "snapshot_schema_version": ACTIVE_SNAPSHOT_SCHEMA_VERSION,
        "runtime_identity": asdict(identity),
        "policy_snapshot": json.loads(json.dumps(asdict(policy))),
        "capability": "mgr01",
    }
    return adapter, row, runtime_checks


def test_real_snapshot_decoder_and_current_runtime_checker_are_used(setup):
    adapter, row, checks = source(setup)
    result = adapter._decode(row, now=NOW)
    assert result.graph == "manager" and result.input_sha256 == setup[2].input_sha256
    assert len(result.authority_sha256) == 64 and checks[0].identity.run_id == result.run_id


def test_existing_message_content_hash_is_not_confused_with_graph_json_hash(setup):
    from src.infrastructure.agent_execution.authority import payload_digest

    adapter, row, checks = source(setup)
    context = row["runtime_identity"]["authority_context"]
    context.pop("input_sha256")
    context["manager_input_sha256"] = "b" * 64  # Existing private content owner digest.
    payload = {"messages": [{"role": "user", "content": "canonical prepared input"}]}
    adapter._payload = lambda rec: payload
    record = adapter._decode(row, now=NOW)
    assert record.input_sha256 == payload_digest(payload)
    assert context["manager_input_sha256"] == "b" * 64


@pytest.mark.parametrize("change", ["store", "role", "expiry", "pin", "terminal"])
def test_source_cannot_create_a_new_executable_identity(setup, change):
    adapter, row, checks = source(setup)
    if change == "store":
        adapter._access = SimpleNamespace(
            resolve=lambda who: ConversationAccess(
                who.tenant_id, who.actor_id, frozenset(), "owner"
            )
        )
    elif change == "role":
        row["runtime_identity"]["actor_role"] = "staff"
        adapter._access = SimpleNamespace(
            resolve=lambda who: ConversationAccess(
                who.tenant_id, who.actor_id, frozenset({row["store_id"]}), "staff"
            )
        )
    elif change == "expiry":
        row["runtime_identity"]["authority_context"]["input_expires_at"] = NOW.isoformat()
    elif change == "pin":
        row["runtime_identity"]["policy_version"] = "different"
    else:
        row["status"] = "completed"
        assert adapter._decode(row, now=NOW).stopped
        return
    with pytest.raises((PermissionDenied, VersionUnavailable)):
        adapter._decode(row, now=NOW)


def test_replay_keeps_its_original_source_and_persistent_one_use_owner(setup):
    from src.infrastructure.evaluation.replay_auth import ReplaySource

    authority, ledger, record, state = setup
    record = replace(record, graph="replay", run_id=str(uuid4()))
    state["source"] = record
    ledger.admit(record, "replay-key")
    original = ReplaySource(
        "original-run", record.tenant_id, record.store_id, record.actor_id, "owner"
    )
    access = SimpleNamespace(
        resolve=lambda who: ConversationAccess(
            who.tenant_id, who.actor_id, frozenset({record.store_id}), "owner"
        )
    )
    bridge = ReplayExecutionBridge(
        key=b"synthetic-p3-key-32-bytes-only!!",
        execution=authority,
        access=access,
        source_for=lambda rec: original,
    )
    ticket = bridge.ticket(record)
    assert bridge.validate(record, ticket)["source_run_id"] == "original-run"
    bridge.validate(record, ticket, consume=True)
    with pytest.raises(PermissionDenied):
        bridge.validate(record, ticket, consume=True)
    bridge.source_for = lambda rec: replace(original, run_id="another-original")
    with pytest.raises(PermissionDenied):
        bridge.validate(record, ticket)
