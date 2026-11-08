"""Read-only Cloud trace review and bounded synthetic per-thread TTL checks."""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph_sdk import get_sync_client


def _spans(root: dict[str, Any]) -> list[dict[str, Any]]:
    return [root, *[span for child in root.get("child_runs") or [] for span in _spans(child)]]


def _has_actor_id(value: Any) -> bool:
    if isinstance(value, dict):
        return "actor_id" in value or any(_has_actor_id(child) for child in value.values())
    if isinstance(value, list):
        return any(_has_actor_id(child) for child in value)
    return False


def review_trace(root: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    spans = _spans(root)
    identifiers = {str(span["id"]) for span in spans}
    if (
        root.get("inputs", {}).get("synthetic") is not True
        or root.get("inputs", {}).get("steps") != expected["steps"]
        or root.get("outputs", {}).get("report") != expected
        or not expected.get("revision_id")
        or root.get("parent_run_id") is not None
        or _has_actor_id(root)
    ):
        raise ValueError("trace input, output, revision, or privacy boundary does not match")
    for span in spans:
        if span.get("error") or not span.get("end_time"):
            raise ValueError("trace contains an error or an unfinished span")
        if span is not root and str(span.get("parent_run_id")) not in identifiers:
            raise ValueError("trace contains an unrelated parent")
        if span.get("trace_id") != root.get("trace_id"):
            raise ValueError("trace spans do not share a trace identity")
    names = Counter(span.get("name") for span in spans[1:])
    if names["guard"] != 1 or names["step"] != expected["steps"] or names["report"] != 1:
        raise ValueError("trace is missing a probe superstep")
    return {
        "matched": True,
        "run_id": str(root["id"]),
        "span_count": len(spans),
        "node_counts": dict(names),
        "revision_id": expected["revision_id"],
    }


def sdk(url: str) -> Any:
    from run_probe import validate_options

    validate_options(url=url, runs=20, steps=2, mode="same-thread")
    token = os.environ["P0_PROBE_CLIENT_TOKEN"]
    return get_sync_client(url=url, api_key=None, headers={"Authorization": "Bearer " + token})


def start_ttl(url: str, out: Path) -> dict[str, Any]:
    if out.exists():
        raise FileExistsError("TTL evidence already exists; inspect the original threads")
    client = sdk(url)
    result: dict[str, Any] = {"started_at": datetime.now(UTC).isoformat(), "threads": []}
    out.parent.mkdir(parents=True, exist_ok=True)
    for minutes in (1, 3):
        thread = client.threads.create(
            metadata={"synthetic": True, "p0_ttl_minutes": minutes},
            ttl={"strategy": "delete", "ttl": minutes},
        )
        entry: dict[str, Any] = {
            "thread_id": thread["thread_id"],
            "ttl_minutes": minutes,
            "created_at": thread["created_at"],
        }
        result["threads"].append(entry)
        # Preserve identity before running; observation failures must not create replacements.
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        output = client.runs.wait(
            thread["thread_id"], "probe", input={"synthetic": True, "steps": 2}
        )
        run = client.runs.list(thread["thread_id"], limit=1)[0]
        state = client.threads.get_state(thread["thread_id"])
        if state["values"].get("report") != output["report"] or run["status"] != "success":
            raise ValueError("TTL run, checkpoint, and output disagree")
        entry.update({"run_id": run["run_id"], "report": output["report"], "state_matches": True})
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def observe_ttl(url: str, path: Path) -> dict[str, Any]:
    import httpx

    data = json.loads(path.read_text(encoding="utf-8"))
    token = os.environ["P0_PROBE_CLIENT_TOKEN"]
    observation: dict[str, Any] = {"observed_at": datetime.now(UTC).isoformat(), "threads": []}
    with httpx.Client(headers={"Authorization": "Bearer " + token}, timeout=30) as client:
        for item in data["threads"]:
            response = client.get(url.rstrip("/") + "/threads/" + item["thread_id"])
            if response.status_code not in (200, 404):
                raise ValueError("unexpected response while observing TTL")
            observation["threads"].append(
                {
                    "thread_id": item["thread_id"],
                    "ttl_minutes": item["ttl_minutes"],
                    "http_status": response.status_code,
                }
            )
    with path.with_suffix(".observations.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps(observation) + "\n")
    return observation


def traces(measurement: Path, destination: Path) -> dict[str, Any]:
    from langsmith import Client

    data = json.loads(measurement.read_text(encoding="utf-8"))
    records = data.get("runs") or data.get("threads")
    client = Client(
        api_url="https://apac.api.smith.langchain.com",
        api_key=os.environ["LANGSMITH_API_KEY"],
        workspace_id=os.environ["LANGSMITH_WORKSPACE_ID"],
        auto_batch_tracing=False,
    )
    destination.mkdir(parents=True, exist_ok=True)
    summaries = []
    for item in records:
        path = destination / (item["run_id"] + ".json")
        if path.exists():
            receipt = json.loads(path.read_text(encoding="utf-8"))
            summaries.append(review_trace(receipt["received_trace"], item["report"]))
            continue
        run = client.read_run(item["run_id"], load_child_runs=True)
        received = json.loads(run.model_dump_json())
        review = review_trace(received, item["report"])
        serialized = json.dumps({"review": review, "received_trace": received}, indent=2)
        for name in (
            "LANGSMITH_API_KEY",
            "P0_PROBE_CLIENT_TOKEN",
            "P0_PROBE_OTHER_TOKEN",
            "LANGGRAPH_AES_KEY",
        ):
            secret = os.environ.get(name)
            if secret and secret in serialized:
                raise ValueError("a credential was found in the received trace")
        path.write_text(serialized, encoding="utf-8")
        summaries.append(review)
    result = {"received_and_reviewed": len(summaries), "reviews": summaries}
    (destination / (measurement.stem + "-summary.json")).write_text(
        json.dumps(result, indent=2), encoding="utf-8"
    )
    return {"received_and_reviewed": len(summaries)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("ttl-start", "ttl-observe", "traces"))
    parser.add_argument("--url")
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--traces-out", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "ttl-start":
            result = start_ttl(args.url, args.evidence)
        elif args.operation == "ttl-observe":
            result = observe_ttl(args.url, args.evidence)
        else:
            result = traces(args.evidence, args.traces_out)
        print(json.dumps(result))
        return 0
    except Exception as error:
        print("P0 Cloud check stopped: " + type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
