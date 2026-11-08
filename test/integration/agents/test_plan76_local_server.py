"""명시적으로 실행한 로컬 Agent Server의 합성 전체 경로. 실제 모델·업무 DB는 대역입니다."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from langgraph_sdk import get_sync_client
from src.infrastructure.agents.dossier_draft_seam import _projection_input
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.evaluation.replay_auth import ReplayGrant, encode_grant, sign_grant

from test.support.plan76_graphs import DRAFT, SCOPE, bindings

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "docs/release/plan76/p1/evidence/local-server"


@pytest.fixture(scope="module")
def clients():
    url = os.environ.get("STOREOS_P1_SERVER_URL")
    if url != "http://127.0.0.1:20276":
        pytest.skip("requires the explicit loopback synthetic Agent Server")
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    normal = get_sync_client(url=url, headers={"x-storeos-p1-synthetic": "local-synthetic"})
    now = datetime.now(UTC)
    grant = sign_grant(
        b"p1-synthetic-local-key-32-bytes-only",
        ReplayGrant(
            grant_id=str(uuid4()),
            source_run_id="synthetic-source",
            tenant_id=SCOPE.tenant_id,
            store_id=SCOPE.store_id,
            actor_id=SCOPE.actor_id,
            issued_at=now,
            expires_at=now + timedelta(seconds=120),
        ),
    )
    replay = get_sync_client(url=url, headers={"x-storeos-replay-grant": encode_grant(grant)})
    return normal, replay


def save(name, payload):
    (EVIDENCE / f"{name}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def run(client, kind, name, *, thread=None, text="synthetic", command=None):
    thread = thread or client.threads.create()["thread_id"]
    if command is not None:
        initial = None
    elif kind == "dossier":
        initial = _projection_input(bindings("dossier").job)
        if text != "synthetic":
            initial = {"messages": [{"role": "user", "content": text}]}
    else:
        initial = {"messages": [{"role": "user", "content": text}]}
        if kind in {"manager", "replay"}:
            initial = manager_agent_initial_input(initial)
    chunks = list(
        client.runs.stream(
            thread,
            kind,
            input=initial,
            command=command,
            context={"store_id": SCOPE.store_id},
            config={"recursion_limit": 150},
            stream_mode=["updates", "values"],
        )
    )
    metadata = next(chunk.data for chunk in chunks if chunk.event == "metadata")
    result = client.runs.get(thread, metadata["run_id"])
    state = client.threads.get_state(thread)
    save(
        name,
        {
            "thread_id": thread,
            "run": result,
            "state": state,
            "stream": [{"event": chunk.event, "data": chunk.data} for chunk in chunks],
        },
    )
    return thread, result, state, chunks


def tools(state):
    return [message["name"] for message in state["values"]["messages"] if message["type"] == "tool"]


def test_five_graphs_are_registered_and_have_real_schemas(clients):
    normal, replay = clients
    registered = {item["graph_id"]: item["assistant_id"] for item in normal.assistants.search()}
    assert set(registered) == {"manager", "patrol", "concierge", "dossier", "replay"}
    schemas = {
        kind: (replay if kind == "replay" else normal).assistants.get_schemas(assistant)
        for kind, assistant in registered.items()
    }
    assert all("messages" in schema["input_schema"]["properties"] for schema in schemas.values())
    save("schemas", schemas)


@pytest.mark.parametrize("kind", ("manager", "patrol"))
def test_read_tool_and_saved_answer_are_connected(clients, kind):
    thread, result, state, chunks = run(clients[0], kind, kind)
    assert result["status"] == "success"
    assert tools(state) == ["retrieve_criteria"]
    assert state["values"]["messages"][-1]["content"] == "synthetic complete"
    assert not [chunk for chunk in chunks if chunk.event == "error"]
    history = clients[0].threads.get_history(thread)
    assert len(history) >= 3
    save(f"{kind}-history", history)


def test_concierge_waits_then_resumes_without_a_second_execution(clients):
    normal = clients[0]
    thread, result, state, _ = run(normal, "concierge", "concierge-paused")
    # API 0.13.3 marks a normally emitted LangGraph interrupt as run success.
    # The checkpoint, pending tasks and zero executor calls determine the actual pause.
    assert result["status"] == "success"
    assert tools(state) == []
    assert state["tasks"] and any(task.get("interrupts") for task in state["tasks"])
    _, result, state, _ = run(
        normal,
        "concierge",
        "concierge-resumed",
        thread=thread,
        command={"resume": {"decisions": [{"type": "approve"}]}},
    )
    assert result["status"] == "success"
    assert tools(state) == ["agent_execute"]
    assert state["values"]["messages"][-1]["content"] == "synthetic complete"
    # A completed synthetic thread has no pending execute to resume.
    _, result, state, _ = run(
        normal,
        "concierge",
        "concierge-second-resume",
        thread=thread,
        command={"resume": {"decisions": [{"type": "approve"}]}},
    )
    assert tools(state).count("agent_execute") == 1


def test_dossier_retains_its_structured_output_and_frozen_input(clients):
    _, result, state, _ = run(clients[0], "dossier", "dossier")
    assert result["status"] == "success"
    assert state["values"]["structured_response"] == DRAFT
    _, result, state, chunks = run(
        clients[0], "dossier", "dossier-forged-input", text="forged facts"
    )
    assert result["status"] == "error"
    assert any(
        chunk.data.get("error") == "InvalidValue" for chunk in chunks if chunk.event == "error"
    )
    assert any("frozen context projection" in str(task.get("error")) for task in state["tasks"])


def test_replay_keeps_readonly_execution_and_consumes_the_grant_once(clients):
    replay = clients[1]
    thread, result, state, _ = run(replay, "replay", "replay")
    assert result["status"] == "success"
    assert tools(state) == ["manager_margin_evidence"]
    previous = {item["run_id"] for item in replay.runs.list(thread)}
    # A factory refusal may arrive before SSE metadata. Inspect the persisted run too.
    chunks = list(
        replay.runs.stream(
            thread,
            "replay",
            input={"messages": [{"role": "user", "content": "synthetic"}]},
            context={"store_id": SCOPE.store_id},
            stream_mode=["updates", "values"],
        )
    )
    rejected = [item for item in replay.runs.list(thread) if item["run_id"] not in previous]
    assert len(rejected) == 1 and rejected[0]["status"] == "error"
    assert any(
        chunk.data.get("error") == "PermissionDenied" for chunk in chunks if chunk.event == "error"
    )
    state = replay.threads.get_state(thread)
    save(
        "replay-reused-grant",
        {
            "thread_id": thread,
            "run": rejected[0],
            "state": state,
            "stream": [{"event": chunk.event, "data": chunk.data} for chunk in chunks],
        },
    )
    assert tools(state) == ["manager_margin_evidence"]


def test_model_failure_can_recover_in_the_same_thread(clients):
    normal = clients[0]
    thread, result, _, _ = run(normal, "manager", "failure", text="p1:failure")
    assert result["status"] == "error"
    _, result, state, _ = run(normal, "manager", "recovery", thread=thread, text="p1:recover")
    assert result["status"] == "success"
    assert tools(state) == ["retrieve_criteria"]


def test_stop_after_model_prevents_the_next_tool_call(clients):
    _, result, state, chunks = run(clients[0], "manager", "stop", text="p1:stop")
    assert result["status"] == "error"
    assert any(
        chunk.data.get("error") == "PermissionDenied" for chunk in chunks if chunk.event == "error"
    )
    assert any("synthetic authority stopped" in str(task.get("error")) for task in state["tasks"])
    assert tools(state) == []
