"""P2 실제 loopback Agent Server + 별도 서울 HTTP 서비스. 모델·업무 DB는 명시적 대역."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from agents.shared.seoul_store import SeoulStore
from agents.shared.storage import StorageBinding
from agents.shared.storage_cleanup import purge_thread
from langgraph_sdk import get_sync_client
from langgraph_sdk.errors import NotFoundError
from src.infrastructure.agents.dossier_draft_seam import _projection_input
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.evaluation.replay_auth import ReplayGrant, encode_grant, sign_grant

from test.support.plan76_graphs import DRAFT, SCOPE, bindings

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "docs/release/plan76/p2/evidence/local-server"


@pytest.fixture(scope="module")
def environment():
    if os.environ.get("STOREOS_P2_SERVER_URL") != "http://127.0.0.1:20278":
        pytest.skip("requires explicit P2 synthetic Agent Server and Seoul HTTP service")
    OUT.mkdir(parents=True, exist_ok=True)
    return Path(os.environ["STOREOS_P2_SOURCE_FILE"])


def state(environment):
    return json.loads(environment.read_text(encoding="utf-8"))


def update(environment, data):
    path = environment.with_suffix(".test-swap")
    path.write_text(json.dumps(data), encoding="utf-8")
    path.replace(environment)


def new(environment, owner="a", *, ref=None):
    data = state(environment)
    ref, thread = ref or "storage:" + str(uuid4()), str(uuid4())
    deadline = datetime.fromisoformat(data["now"]) + timedelta(minutes=3)
    row = {
        "owner": owner,
        "thread_id": thread,
        "source_ref": "input:" + str(uuid4()),
        "expires_at": deadline.isoformat(),
    }
    data["records"][ref] = row
    update(environment, data)
    client = get_sync_client(
        url="http://127.0.0.1:20278",
        headers={
            "x-p2-token": "owner-" + owner,
            "x-p2-storage-ref": ref,
        },
    )
    client.threads.create(
        thread_id=thread,
        metadata={
            "tenant_id": "forged",
            "input_expires_at": "2999-01-01T00:00:00+00:00",
        },
        ttl={"ttl": 999999, "strategy": "keep_latest"},
    )
    return client, ref, row


def save(name, data):
    (OUT / f"{name}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


def run(client, row, name, *, kind="manager", text="synthetic", command=None, cutoff=False):
    initial = None if command else {"messages": [{"role": "user", "content": text}]}
    if initial is not None and kind in {"manager", "replay"}:
        initial = manager_agent_initial_input(initial)
    if initial is not None and kind == "dossier":
        initial = _projection_input(bindings("dossier").job)
    chunks = list(
        client.runs.stream(
            row["thread_id"],
            kind,
            input=initial,
            command=command,
            context={"store_id": SCOPE.store_id},
            config={"recursion_limit": 150},
            stream_mode=["updates", "values"],
        )
    )
    save(name + "-stream", [{"event": chunk.event, "data": chunk.data} for chunk in chunks])
    if not cutoff:
        assert not [chunk.data for chunk in chunks if chunk.event == "error"]
    return chunks


def test_all_five_graphs_keep_their_native_schemas_and_normal_checkpoint_path(environment):
    client, ref, row = new(environment)
    now = datetime.fromisoformat(state(environment)["now"])
    grant = sign_grant(
        b"p2-synthetic-replay-key-32-bytes-only",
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
    replay = get_sync_client(
        url="http://127.0.0.1:20278",
        headers={
            "x-p2-token": "owner-a",
            "x-p2-storage-ref": ref,
            "x-storeos-replay-grant": encode_grant(grant),
        },
    )
    assistants = {item["graph_id"]: item["assistant_id"] for item in client.assistants.search()}
    assert set(assistants) == {"manager", "patrol", "concierge", "dossier", "replay"}
    schemas = {
        kind: (replay if kind == "replay" else client).assistants.get_schemas(assistant)
        for kind, assistant in assistants.items()
    }
    assert all("messages" in schema["input_schema"]["properties"] for schema in schemas.values())
    from agents.shared.payloads import PRIVATE_STATE_KEYS

    assert all(
        set(schema["state_schema"]["properties"]) <= PRIVATE_STATE_KEYS
        for schema in schemas.values()
    )
    save("schemas", schemas)
    run(replay, row, "replay", kind="replay")
    replayed = replay.threads.get_state(row["thread_id"])
    assert any(
        message.get("name") == "manager_margin_evidence"
        for message in replayed["values"]["messages"]
    )
    save("replay-state", replayed)
    for kind in ("manager", "patrol", "dossier"):
        current, _, record = new(environment)
        run(current, record, kind, kind=kind)
        saved = current.threads.get_state(record["thread_id"])
        if kind == "dossier":
            assert saved["values"]["structured_response"] == DRAFT
        else:
            assert any(
                message.get("name") == "retrieve_criteria"
                for message in saved["values"]["messages"]
            )
        save(kind + "-state", saved)
    current, _, record = new(environment)
    run(current, record, "concierge-normal-pause", kind="concierge")
    run(
        current,
        record,
        "concierge-normal-resume",
        kind="concierge",
        command={
            "resume": {"decisions": [{"type": "approve"}]},
        },
    )
    resumed = current.threads.get_state(record["thread_id"])
    assert (
        sum(message.get("name") == "agent_execute" for message in resumed["values"]["messages"])
        == 1
    )
    save("concierge-resumed-state", resumed)


def test_unknown_private_fields_are_rejected_before_a_run_is_persisted(environment):
    client, ref, row = new(environment)
    with httpx.Client(
        base_url="http://127.0.0.1:20278",
        trust_env=False,
        headers={
            "x-p2-token": "owner-a",
            "x-p2-storage-ref": ref,
        },
    ) as http:
        for payload in (
            {"input": {"unknown_private_field": "P2 UNKNOWN SENTINEL"}},
            {"config": {"metadata": {"private": "P2 UNKNOWN SENTINEL"}}},
        ):
            response = http.post(
                f"/threads/{row['thread_id']}/runs/wait",
                json={
                    "assistant_id": "manager",
                    **payload,
                },
            )
            assert response.status_code == 422
            assert "P2 UNKNOWN SENTINEL" not in response.text
    assert client.runs.list(row["thread_id"]) == []
    run(client, row, "recovery-after-payload-rejection")


def expire(environment, row):
    data = state(environment)
    data["now"] = row["expires_at"]
    update(environment, data)


def test_owner_index_is_server_owned_and_another_tenant_cannot_read_state_or_runs(environment):
    first, ref, row = new(environment)
    second, _, _ = new(environment, "b")
    stored = first.threads.get(row["thread_id"])
    assert stored["metadata"]["tenant_id"] == SCOPE.tenant_id
    assert stored["metadata"]["input_expires_at"] == row["expires_at"]
    for action in (
        lambda: second.threads.get(row["thread_id"]),
        lambda: second.threads.get_state(row["thread_id"]),
        lambda: second.threads.get_history(row["thread_id"]),
        lambda: second.runs.list(row["thread_id"]),
    ):
        with pytest.raises(NotFoundError):
            action()
    save("owner-index", stored)


def test_longterm_memory_crosses_real_http_and_survives_a_new_thread(environment):
    first, _, row = new(environment)
    run(first, row, "memory-write", text="p2:remember")
    written = first.threads.get_state(row["thread_id"])
    assert any(message.get("name") == "memory_write" for message in written["values"]["messages"])
    second, _, next_row = new(environment)
    run(second, next_row, "memory-query", text="p2:recall")
    recalled = second.threads.get_state(next_row["thread_id"])
    query = next(
        message
        for message in recalled["values"]["messages"]
        if message.get("name") == "memory_query"
    )
    assert "P2 합성 선호" in query["content"]
    save("memory-write-state", written)
    save("memory-query-state", recalled)


def test_native_filesystem_uses_seoul_store_across_threads_and_keeps_tenant_scope(environment):
    first, _, row = new(environment)
    run(first, row, "store-write", text="p2:write-file")
    refused = first.threads.get_state(row["thread_id"])
    write = next(
        message for message in refused["values"]["messages"] if message.get("name") == "write_file"
    )
    assert "permission denied" in write["content"]
    # Existing manager filesystem permissions stay read-only. Seed through the authenticated
    # Seoul service, then verify that native agent reads use that service across threads.
    with httpx.Client(
        base_url="http://127.0.0.1:20379",
        trust_env=False,
        headers={"Authorization": "Bearer synthetic-a"},
    ) as http:
        store = SeoulStore(http, store_id=SCOPE.store_id, assert_current=lambda: None)
        store.put(
            ("store", SCOPE.store_id),
            "/profile/p2-synthetic.txt",
            {
                "content": ["P2 SEOUL FILE SENTINEL"],
                "created_at": state(environment)["now"],
                "modified_at": state(environment)["now"],
            },
        )
    second, _, row = new(environment)
    run(second, row, "store-read", text="p2:read-file")
    actual = second.threads.get_state(row["thread_id"])
    tool = next(
        message for message in actual["values"]["messages"] if message.get("name") == "read_file"
    )
    assert "P2 SEOUL FILE SENTINEL" in tool["content"]
    other, _, foreign = new(environment, "b")
    run(other, foreign, "store-cross-tenant", text="p2:read-other")
    isolated = other.threads.get_state(foreign["thread_id"])
    tool = next(
        message for message in isolated["values"]["messages"] if message.get("name") == "read_file"
    )
    assert "P2 SEOUL FILE SENTINEL" not in tool["content"]
    save("store-read-state", actual)
    save("store-cross-tenant-state", isolated)


def test_expiry_blocks_read_history_search_update_and_resume_before_any_sweeper(environment):
    client, ref, row = new(environment)
    run(client, row, "pause", kind="concierge")
    paused = client.threads.get_state(row["thread_id"])
    assert paused["next"] and any(task.get("interrupts") for task in paused["tasks"])
    expire(environment, row)
    results = {}
    for name, operation in (
        ("thread", lambda: client.threads.get(row["thread_id"])),
        ("state", lambda: client.threads.get_state(row["thread_id"])),
        ("history", lambda: client.threads.get_history(row["thread_id"])),
        ("runs", lambda: client.runs.list(row["thread_id"])),
        ("search", lambda: client.threads.search()),
        (
            "update",
            lambda: client.threads.update(row["thread_id"], metadata={"input_expires_at": "2999"}),
        ),
    ):
        try:
            operation()
        except Exception as error:
            results[name] = {
                "rejected": isinstance(error, NotFoundError),
                "type": type(error).__name__,
            }
        else:
            results[name] = {"rejected": False}
    assert all(result["rejected"] for result in results.values())
    with pytest.raises(NotFoundError):
        run(
            client,
            row,
            "expired-resume",
            kind="concierge",
            command={
                "resume": {"decisions": [{"type": "approve"}]},
            },
        )
    save("expired-access", {"before": paused, "checks": results, "source": row})
    # Valid cleanup can still observe this thread: the cutoff was not a deletion side effect.
    headers = {"x-p2-token": "cleanup-a", "x-p2-storage-ref": ref}
    with httpx.Client(
        base_url="http://127.0.0.1:20278", headers=headers, trust_env=False
    ) as cleanup:
        assert cleanup.head("/threads/" + row["thread_id"]).status_code == 200
        binding = StorageBinding(
            ref,
            SCOPE,
            row["thread_id"],
            row["source_ref"],
            datetime.fromisoformat(row["expires_at"]),
        )
        receipt = purge_thread(
            cleanup, binding, clock=lambda: datetime.fromisoformat(state(environment)["now"])
        )
        assert receipt.confirmed, receipt
        assert cleanup.head("/threads/" + row["thread_id"]).status_code == 404
    save(
        "cleanup-receipt",
        receipt.__dict__
        if hasattr(receipt, "__dict__")
        else {
            "thread_id": receipt.thread_id,
            "confirmed": receipt.confirmed,
            "status": receipt.status,
        },
    )


def test_expiry_during_a_model_turn_stops_the_next_tool_and_closes_the_response(environment):
    import time

    client, _, row = new(environment)
    chunks = run(client, row, "expire-during-run", text="p2:expire", cutoff=True)
    assert not any(
        "retrieve_criteria" in str(chunk.data) and "ToolMessage" in str(chunk.data)
        for chunk in chunks
    )
    assert state(environment)["now"] == row["expires_at"]
    with pytest.raises(NotFoundError):
        client.threads.get_state(row["thread_id"])
    run_id = next(chunk.data["run_id"] for chunk in chunks if chunk.event == "metadata")
    for _ in range(100):
        events = [
            json.loads(line)
            for line in (OUT / "trace.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        if any(
            event["event"] == "chain_error" and event.get("run_id") == run_id for event in events
        ):
            break
        time.sleep(0.05)
    related = {run_id}
    for event in events:
        if event.get("parent_run_id") in related:
            related.add(event["run_id"])
    observed = [event for event in events if event.get("run_id") in related]
    assert any(event["event"] == "model_end" for event in observed)
    assert any(
        event["event"] == "chain_error" and "storage source has expired" in event.get("error", "")
        for event in observed
    )
    assert not any(event["event"] == "tool_start" for event in observed)
    save(
        "expired-during-trace-review",
        {
            "api_run_id": run_id,
            "span_ids": sorted(related),
            "model_completed": True,
            "next_tool_started": False,
            "error": "storage source has expired",
        },
    )
    save("expired-during-source", row)
