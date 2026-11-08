"""Compare received Langfuse spans, recorded model calls, DB rows and API for one run. Read-only."""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import httpx  # noqa: E402
import p72_live as e  # noqa: E402
from src.domain.services.observability import otel_span_hex, otel_trace_hex  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("run_id")
parser.add_argument("label")
args = parser.parse_args()
events = e.rows(
    "SELECT * FROM agent_trajectory_events WHERE run_id=%s ORDER BY event_seq", (args.run_id,)
)
keys = e.evaluation.read_allowlisted(e.ENV)
response = httpx.get(
    "http://localhost:3001/api/public/traces/" + otel_trace_hex("trace:" + args.run_id),
    auth=(keys["LANGFUSE_PUBLIC_KEY"], keys["LANGFUSE_SECRET_KEY"]),
    timeout=30,
)
response.raise_for_status()
trace = response.json()
received = {row["id"]: row for row in trace["observations"]}
missing = [event["span_id"] for event in events if otel_span_hex(event["span_id"]) not in received]
mismatched = []
for event in events:
    observation = received.get(otel_span_hex(event["span_id"]))
    if observation is None:
        continue
    parent = otel_span_hex(event["parent_span_id"]) if event["parent_span_id"] else None
    if (
        observation["metadata"]["attributes"].get("storeos.run_id") != args.run_id
        or observation.get("parentObservationId") != parent
    ):
        mismatched.append(event["span_id"])
calls_path = e.OUT / "model-calls.jsonl"
calls = [
    json.loads(line)
    for line in (calls_path.read_text(encoding="utf-8").splitlines() if calls_path.exists() else [])
    if json.loads(line)["run_id"] == args.run_id
]
run = e.rows("SELECT * FROM graph_runs WHERE run_id=%s", (args.run_id,))[0]
processing = e.rows(
    "SELECT p.*, w.conversation_id FROM agent_message_processing p "
    "JOIN agent_manager_wakeups w USING(tenant_id, message_id) WHERE w.run_id=%s",
    (args.run_id,),
)
prepared = e.read("prepared.json")
wid = prepared["workflow"]["workflow_id"]
# A scheduled run answers in its own conversation; the wakeup row names it.
cid = (
    str(processing[0]["conversation_id"])
    if processing
    else prepared["conversation"]["conversation_id"]
)
db_messages = e.rows(
    "SELECT * FROM agent_conversation_messages WHERE conversation_id=%s ORDER BY sequence", (cid,)
)
api_messages = e.api("GET", f"/v1/manager/conversations/{cid}/messages")["items"]
answer_check = None
if processing and processing[0]["status"] == "completed":
    result_id = str(processing[0]["result_message_id"])
    stored = [row for row in db_messages if str(row["message_id"]) == result_id]
    shown = [row for row in api_messages if row["message_id"] == result_id]
    answers = [
        tool["arguments"].get("text")
        for call in calls
        for tool in call["tool_calls_full"]
        if tool["name"] == "manager_answer"
    ]
    answer_check = {
        "stored_once": len(stored) == 1,
        "api_text_is_model_answer": bool(shown) and shown[0]["text"] in answers,
        "api_text_hash_matches_db": bool(shown and stored)
        and hashlib.sha256(shown[0]["text"].encode()).hexdigest() == stored[0]["content_sha256"],
    }
result = {
    "at": datetime.now(UTC),
    "run": run,
    "events": events,
    "received_trace": trace,
    "model_calls": calls,
    "processing": processing,
    "db_messages": db_messages,
    "api_messages": api_messages,
    "workflow": e.rows("SELECT * FROM store_workflows WHERE workflow_id=%s", (wid,))[0],
    "change_sets": e.rows(
        "SELECT * FROM store_workflow_change_sets WHERE workflow_id=%s ORDER BY created_at", (wid,)
    ),
    "trials": e.rows(
        "SELECT * FROM store_workflow_trials WHERE workflow_id=%s ORDER BY created_at", (wid,)
    ),
    "workflow_runs": e.rows(
        "SELECT * FROM store_workflow_runs WHERE workflow_id=%s ORDER BY created_at", (wid,)
    ),
    "workflow_steps": e.rows(
        "SELECT s.* FROM store_workflow_run_steps s JOIN store_workflow_runs r USING(run_id) "
        "WHERE r.workflow_id=%s ORDER BY s.run_id, s.ordinal",
        (wid,),
    ),
    "ledger": e.rows(
        "SELECT * FROM model_budget_reservations WHERE run_id=%s ORDER BY created_at",
        (args.run_id,),
    ),
    "financial": e.financial(),
    "answer_check": answer_check,
    "trace_missing_spans": missing,
    "trace_mismatched_spans": mismatched,
}
e.write(f"trace-review-{args.label}.json", result)
print(
    json.dumps(
        {
            "label": args.label,
            "run_id": args.run_id,
            "status": run["status"],
            "events": len(events),
            "received": len(received),
            "missing": len(missing),
            "mismatched": len(mismatched),
            "requests": len(calls),
            "processing": [row["status"] for row in processing],
            "actual_krw": sum(int(row["actual_cost_krw"] or 0) for row in result["ledger"]),
            "answer_check": answer_check,
            "actions": [
                tool["name"] + ":" + str(tool["arguments"].get("action", ""))
                for call in calls
                for tool in call["tool_calls_full"]
            ],
        },
        ensure_ascii=False,
        default=str,
    )
)
