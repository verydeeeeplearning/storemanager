"""PLAN_68A K04 durability: hard exits after model return, intent commit and confirm commit.

Each case kills a real worker or API process with ``os._exit(137)`` (no cleanup, no
``finally``) at one point. A fresh worker, or the same request retried, then finishes the
work. Idempotency is judged by receipt, answer, draft, decision and Case counts, never by
matching text. The fourth point (right after claim) lives in
``test_manager_message_tick_e2e_pg.py``.

🔒 The model is the fixed test Gateway, so this proves durable recovery of the wiring,
not model quality, a live provider or a deployment.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
import src.infrastructure.composition as composition
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.api.main import create_app
from src.infrastructure.runtime.artifact_manifest import compose_runtime_artifact_manifest
from src.infrastructure.runtime.executable_digest import current_executable_digest

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import (
    BUNDLE,
    MODEL,
    _artifacts,
    _count,
    _receipt,
    _tick_until_completed,
)
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
# Cover a 10s provider window plus setup/storage before the next pass renews the claim.
# A 2s test claim can expire before the kill point; the outer lease still bounds recovery to 40s.
_SHORT_LEASES = {
    "MANAGER_MESSAGE_LEASE_SECONDS": "30",
    "OUTER_RUN_LEASE_SECONDS": "40",
    "OUTER_RUN_LEASE_HEARTBEAT_SECONDS": "10",
    "DEEPSEEK_TIMEOUT_S": "10",
    "DEEPSEEK_MAX_RETRIES": "0",
    "INNER_AGENT_MAX_TURNS": "1",
}

_WORKER = """
import os, sys, time
import src.infrastructure.composition as composition
from src.infrastructure.composition import config
from src.infrastructure.persistence.manager_intent_repository import (
    PostgresManagerIntentRepository,
)
from test.integration.test_manager_message_tick_e2e_pg import FixedModelGateway, _start_worker

tenant, point = sys.argv[1], sys.argv[2]


class DiesAfterModel(FixedModelGateway):
    def complete(self, request, policy, budget):
        result = super().complete(request, policy, budget)
        time.sleep(2.25)  # Real model latency must not consume the old 2s test claim.
        if point == "model:" + self.stages[-1]:
            os._exit(137)  # the model answered; nothing from that answer is committed
        return result


def dies_after(method):
    def call(self, *args, **kwargs):
        method(self, *args, **kwargs)
        os._exit(137)  # the publication committed; the tick never reports it

    return call


if point == "publish":
    for name in ("publish", "publish_text"):
        original = getattr(PostgresManagerIntentRepository, name)
        setattr(PostgresManagerIntentRepository, name, dies_after(original))

composition.config._list_tenant_ids = lambda _factory: [tenant]
runner, _ = _start_worker(
    config._conn_factory(os.environ["STOREOS_APP_DSN"]),
    config._conn_factory(os.environ["MANAGER_MESSAGE_MAINTENANCE_DSN"]),
    DiesAfterModel(),
)
for _ in range(6):
    runner()
sys.exit(3)  # the kill point was never reached
"""

_CONFIRM = """
import json, os, sys
import src.infrastructure.composition as composition
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    PostgresManagerIntentAcceptanceRepository,
)
from test.integration.test_manager_message_tick_e2e_pg import _artifacts

tenant, actor, role, key, body = sys.argv[1:6]
original = PostgresManagerIntentAcceptanceRepository.confirm


def dies_after(self, *args, **kwargs):
    original(self, *args, **kwargs)
    os._exit(137)  # the confirm transaction committed; the HTTP response is never sent


PostgresManagerIntentAcceptanceRepository.confirm = dies_after
composition.parts.build_runtime_artifact_resolver = lambda **_kwargs: _artifacts()
owner = ProductIdentity(tenant, actor, role)
client = TestClient(create_app(product_identity_resolver=lambda _token: owner))
client.post(
    "/v1/manager/intents/confirm",
    headers={"Authorization": "Bearer owner", "Idempotency-Key": key},
    json=json.loads(body),
)
sys.exit(3)  # the kill point was never reached
"""


def _killed(script: str, *args: str) -> None:
    done = subprocess.run(
        [sys.executable, "-c", script, *args],
        cwd=_ROOT,
        env={**os.environ, **_SHORT_LEASES},
        capture_output=True,
        text=True,
        timeout=300,
    )
    # Show the traceback, not the pool warnings the abandoned process prints after it.
    if done.returncode != 137:
        start = max(done.stderr.find("Traceback"), 0)
        pytest.fail(f"exit {done.returncode}\n{done.stderr[start:][:6000]}", pytrace=False)


def _wait_for_dead_leases(env) -> None:
    """Sleep until the dead process's message claim and graph run leases have run out."""
    remaining = (
        env["admin"]
        .execute(
            "SELECT greatest(coalesce(max(extract(epoch FROM r.lease_expires_at-now())),0),"
            "coalesce(max(extract(epoch FROM p.lease_until-clock_timestamp())),0)) n "
            "FROM agent_message_processing p "
            "LEFT JOIN graph_runs r ON r.capability='mgr01' AND r.lease_owner IS NOT NULL "
            "AND NOT r.status=ANY(%s) WHERE p.message_id=%s",
            ([str(state) for state in TERMINAL_STATES], env["message"].message_id),
        )
        .fetchone()["n"]
    )
    # A bound, so a lease the short settings did not reach fails here instead of hanging.
    assert remaining <= 45, f"dead lease outlives the short test lease: {remaining}s"
    time.sleep(float(remaining) + 0.5)


def _mgr01_runs(env) -> list[dict[str, Any]]:
    return (
        env["admin"]
        .execute(
            "SELECT runtime_identity->'authority_context'->>'manager_stage' stage,status "
            "FROM graph_runs WHERE capability='mgr01'"
        )
        .fetchall()
    )


def _drain(env, runner, *, attempts: int = 4) -> list[dict[str, Any]]:
    """Tick until every mgr01 run is terminal; an abandoned run must end, not stay live.

    The queue records a dead lease as a timeout failure and retries it after the frozen
    outer backoff (30s by default), so this waits for that retry instead of ticking early.
    """
    runs = _mgr01_runs(env)
    for _ in range(attempts):
        if all(run["status"] in TERMINAL_STATES for run in runs):
            break
        wait = (
            env["admin"]
            .execute(
                "SELECT coalesce(max(extract(epoch FROM retry_not_before-now())),0) n "
                "FROM graph_runs WHERE capability='mgr01' AND lease_owner IS NULL "
                "AND NOT status=ANY(%s)",
                ([str(state) for state in TERMINAL_STATES],),
            )
            .fetchone()["n"]
        )
        assert wait <= 35, f"abandoned run retry is further away than the outer backoff: {wait}s"
        time.sleep(max(float(wait), 0.0) + 0.5)
        runner()
        runs = _mgr01_runs(env)
    return runs


def _assert_one_review(env) -> None:
    assert _receipt(env)["status"] == "completed", _receipt(env)
    assert _count(env, "agent_conversation_messages", "WHERE role='assistant'") == 1
    assert _count(env, "agent_intent_drafts") == 1
    assert _count(env, "agent_action_decisions") == 1
    for table in ("manager_cases", "agent_responsibilities", "outbox"):
        assert _count(env, table) == 0, table


@pytest.mark.parametrize("point", ["model:interpret", "model:plan"])
def test_worker_killed_after_the_model_returns_finishes_with_one_review(env, start_worker, point):
    """The model answered but the process died before committing that answer."""
    _killed(_WORKER, env["access"].tenant_id, point)
    assert _receipt(env)["status"] == "processing"
    assert _count(env, "agent_conversation_messages", "WHERE role='assistant'") == 0
    assert _count(env, "agent_intent_drafts") == 0
    _wait_for_dead_leases(env)

    runner, gateway = start_worker()  # a restarted worker with a different owner
    report = _tick_until_completed(env, runner, attempts=6)
    assert _receipt(env)["status"] == "completed", report["manager_message_errors"]
    runs = _drain(env, runner)
    _assert_one_review(env)
    assert all(run["status"] in TERMINAL_STATES for run in runs), runs
    assert gateway.stages.count("plan") >= 1


def test_worker_killed_right_after_the_review_commits_is_not_published_twice(env, start_worker):
    """Drafts, decision, answer and DONE committed together; the tick never reported it."""
    _killed(_WORKER, env["access"].tenant_id, "publish")
    _assert_one_review(env)
    receipt = _receipt(env)
    _wait_for_dead_leases(env)

    runner, gateway = start_worker()
    runs = _drain(env, runner)
    assert all(run["status"] in TERMINAL_STATES for run in runs), runs
    runner()
    assert gateway.stages == [], "a committed review must not call the model again"
    assert _receipt(env) == receipt
    _assert_one_review(env)


def _open_review_api(monkeypatch) -> None:
    monkeypatch.setenv(
        "MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "retention:synthetic-acceptance"
    )
    monkeypatch.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "86400")
    monkeypatch.setenv(
        "RUNTIME_ARTIFACT_MANIFEST_JSON",
        compose_runtime_artifact_manifest(
            [
                {"artifact_ref": "mgr01-v1", "capability": capability, "model_name": MODEL}
                | {key: value for key, value in BUNDLE.items() if key != "executable_digest"}
                for capability in sorted({*AGENT_RUN_CAPABILITY_IDS, "mgr01"})
            ],
            deployment_id="synthetic-m1",
            executable_digest=current_executable_digest(),
        ),
    )
    monkeypatch.setenv("SERVICE_VERSION", "synthetic-m1")
    monkeypatch.setattr(
        composition.parts, "build_runtime_artifact_resolver", lambda **_kwargs: _artifacts()
    )


def test_confirm_killed_after_commit_is_answered_by_the_same_receipt_on_retry(
    env, start_worker, monkeypatch
):
    """The owner's retry after a lost response gets the committed receipt, one Case."""
    runner, _ = start_worker()
    _tick_until_completed(env, runner, attempts=4)
    assert _receipt(env)["status"] == "completed"
    _open_review_api(monkeypatch)
    access = env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    client = TestClient(create_app(product_identity_resolver=lambda _token: owner))
    key = "synthetic:recovery-confirm"
    headers = {"Authorization": "Bearer owner", "Idempotency-Key": key}
    listed = client.get(
        "/v1/manager/intents", params={"message_id": env["message"].message_id}, headers=headers
    )
    assert listed.status_code == 200, listed.text
    [draft] = listed.json()["items"]
    body = {
        "items": [
            {
                "intent_id": draft["intent_id"],
                "draft_version": draft["draft_version"],
                "expected_version": draft["draft_version"],
                "preview_hash": draft["preview_hash"],
                "resolved_target_refs": draft["target_refs"],
            }
        ]
    }

    _killed(_CONFIRM, access.tenant_id, access.actor_id, access.role, key, json.dumps(body))
    assert _count(env, "agent_intent_commands") == 1
    assert _count(env, "manager_cases") == 1
    committed = (
        env["admin"].execute("SELECT command_receipt_id FROM agent_intent_commands").fetchone()
    )

    retried = client.post("/v1/manager/intents/confirm", headers=headers, json=body)
    assert retried.status_code == 200, retried.text
    assert retried.json()["command_receipt_id"] == str(committed["command_receipt_id"])
    [outcome] = retried.json()["outcomes"]
    assert outcome["status"] == "accepted" and len(outcome["case_ids"]) == 1
    assert _count(env, "agent_intent_commands") == 1
    assert _count(env, "manager_cases") == 1
    assert _count(env, "outbox") == 0
