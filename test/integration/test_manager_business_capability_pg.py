"""Business/runtime SQL structure, with actual mgr01 runtime admission still closed.

The lower-level procedure tests deliberately use synthetic producer rows. They
prove database binding only; the public repository must still deny staged mgr01.
"""

import json
from dataclasses import asdict, replace
from hashlib import sha256
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation
from psycopg.types.json import Jsonb
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.manager_decision_repository import (
    _decode,
    _payload,
)

from test.integration.test_manager_decisions_pg import audit, decision
from test.integration.test_manager_decisions_pg import decision_env as decision_env
from test.integration.test_manager_events_pg import event_env as event_env

pytestmark = pytest.mark.integration


def manager_action(env, business="mon03", instruction="manager.grants.v1"):
    run_id = str(uuid4())
    action = decision(
        env, capability_ref="mgr01", business_capability_ref=business, producer_run_id=run_id
    )
    env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
        "runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,%s,'mgr01','completed',0,%s,%s,4)",
        (
            run_id,
            env["tenant"],
            env["store"],
            Jsonb(
                asdict(
                    replace(
                        env["identity"],
                        run_id=run_id,
                        authority_context={
                            **env["identity"].authority_context,
                            "manager_feature_id": "F06",
                            "manager_stage": "plan",
                            "manager_instruction_ref": instruction,
                        },
                    )
                )
            ),
            Jsonb(asdict(replace(env["policy"], data_classification_policy_ref="manager-dc-v1"))),
        ),
    )
    return action


def append_structure(env, action, payload=None):
    data = payload if payload is not None else _payload(action)
    digest = sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    event = replace(audit(env, action), payload_hash=digest)
    with env["access"].session(env["scope"], env["actors"]["owner"]) as cur:
        env["repo"].append_in_transaction(cur, event)
        return env["decision_repo"]._commit(
            cur,
            "append",
            {
                "payload": data,
                "payload_hash": digest,
                "event_id": event.event_id,
                "retention_policy_ref": "retention:synthetic-decisions",
                "retention_seconds": 3600,
            },
        )


def test_structural_manager_decision_preserves_the_business_owner(decision_env):
    env = decision_env
    action = manager_action(env)
    stored = _decode(append_structure(env, action))
    assert stored.capability_ref == "mgr01" and stored.business_capability == "mon03"
    assert stored == action


@pytest.mark.security
def test_manager_cannot_launder_an_unrelated_business_owner(decision_env):
    env = decision_env
    action = manager_action(env, business="mon02")
    with pytest.raises(ForeignKeyViolation, match="business owner differs"):
        append_structure(env, action)
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_action_decisions").fetchone()["n"] == 0
    )


@pytest.mark.security
def test_nonmanager_cannot_add_business_authority_by_raw_metadata(decision_env):
    env = decision_env
    action = decision(env)
    payload = _payload(action)
    payload["business_capability_ref"] = "mon02"
    with pytest.raises((CheckViolation, ForeignKeyViolation)):
        append_structure(env, action, payload)


def test_public_writer_does_not_admit_manager_runs_without_real_runtime(decision_env):
    env = decision_env
    action = manager_action(env)
    with pytest.raises(InvalidValue, match="not enabled"):
        env["decision_repo"].append(action, actor=env["actors"]["owner"], event=audit(env, action))
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_action_decisions").fetchone()["n"] == 0
    )


@pytest.mark.security
def test_correct_business_cannot_borrow_another_workload_instruction(decision_env):
    env = decision_env
    action = manager_action(env, instruction="manager.margin.v1")
    with pytest.raises(ForeignKeyViolation, match="producer workload/profile differs"):
        append_structure(env, action)
