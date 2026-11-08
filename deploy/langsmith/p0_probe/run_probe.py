"""Measure a synthetic probe with the SDK; never persist credentials or raw headers."""

import argparse
import asyncio
import json
import math
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from langgraph_sdk import get_client
from summarize import split_cold_start, summarize


def validate_options(*, url: str, runs: int, steps: int, mode: str) -> None:
    parsed = urlsplit(url)
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or (parsed.scheme != "https" and not (parsed.scheme == "http" and local))
    ):
        raise ValueError("use a credential-free HTTPS URL or loopback HTTP URL")
    if type(runs) is not int or runs < 20:
        raise ValueError("runs must include at least 20 warm samples")
    if type(steps) is not int or not 1 <= steps <= 50:
        raise ValueError("steps must be an integer between 1 and 50")
    if mode not in ("new-thread", "same-thread"):
        raise ValueError("invalid measurement mode")


async def measure(*, url: str, runs: int, steps: int, mode: str, token: str) -> dict[str, Any]:
    validate_options(url=url, runs=runs, steps=steps, mode=mode)
    if not token:
        raise ValueError("P0_PROBE_CLIENT_TOKEN is required")
    # Explicit None prevents the SDK from adding a LangSmith API key from this shell.
    client = get_client(url=url, api_key=None, headers={"Authorization": "Bearer " + token})
    records = []
    thread_id = None
    for index in range(runs + 1):
        if mode == "new-thread" or thread_id is None:
            thread = await client.threads.create(metadata={"synthetic": True})
            thread_id = thread["thread_id"]
        started = time.perf_counter()
        run_id = None
        nodes: list[str] = []
        streamed_report = None
        async for part in client.runs.stream(
            thread_id,
            "probe",
            input={"synthetic": True, "steps": steps},
            config={"recursion_limit": steps + 5},
            stream_mode=["updates", "values"],
        ):
            event, data = part.event, part.data
            if event == "metadata":
                run_id = data.get("run_id")
            elif event == "updates" and isinstance(data, dict):
                nodes.extend(name for name in data if name in ("guard", "step", "report"))
            elif event == "values" and isinstance(data, dict) and data.get("report"):
                streamed_report = data["report"]
            elif event == "error":
                raise RuntimeError("probe stream reported an error")
        elapsed_ms = (time.perf_counter() - started) * 1000
        if not run_id or not streamed_report:
            raise RuntimeError("probe stream is missing run identity or final report")
        stored_run = await client.runs.get(thread_id, run_id)
        state = await client.threads.get_state(thread_id)
        history = await client.threads.get_history(thread_id, limit=steps + 5)
        values = state["values"]
        if (
            stored_run["status"] != "success"
            or not isinstance(values, dict)
            or values.get("report") != streamed_report
        ):
            raise RuntimeError("stream, stored run, and checkpoint state disagree")
        if nodes != ["guard", *(["step"] * steps), "report"]:
            raise RuntimeError("probe execution did not follow the expected supersteps")
        durations = streamed_report.get("durations_ms", [])
        if streamed_report.get("steps") != steps or len(durations) != steps:
            raise RuntimeError("probe timing report does not match requested steps")
        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
            for value in durations
        ):
            raise RuntimeError("probe durations must be finite nonnegative numbers")
        records.append(
            {
                "index": index,
                "thread_id": thread_id,
                "run_id": run_id,
                "elapsed_ms": elapsed_ms,
                "server_status": stored_run["status"],
                "observed_nodes": nodes,
                "history_entries_returned": len(history),
                "stream_matches_stored_state": True,
                "report": {
                    name: streamed_report.get(name)
                    for name in (
                        "steps",
                        "durations_ms",
                        "started_at",
                        "finished_at",
                        "revision_id",
                    )
                },
            }
        )
    cold, warm = split_cold_start(records)
    return {
        "recorded_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "synthetic": True,
        "model_calls": 0,
        "warm_runs": runs,
        "steps_per_run": steps,
        "cold_start": cold,
        "warm_round_trip_ms": summarize([item["elapsed_ms"] for item in warm]),
        "warm_superstep_ms": summarize(
            [duration for item in warm for duration in item["report"]["durations_ms"]]
        ),
        "runs": records,
        "notes": [
            "The first run in this invocation is separate; a fresh cloud container is not proven.",
            "Superstep timing includes node and checkpoint overhead, not database-only latency.",
            "The tool adds no retries, deletion, model calls, or external trace client.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--runs", type=int, default=20, help="warm runs, plus one first run")
    parser.add_argument("--steps", type=int, default=5)
    parser.add_argument("--mode", choices=("new-thread", "same-thread"), default="new-thread")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise FileExistsError("measurement output already exists")
        result = asyncio.run(
            measure(
                url=args.url,
                runs=args.runs,
                steps=args.steps,
                mode=args.mode,
                token=os.environ.get("P0_PROBE_CLIENT_TOKEN", ""),
            )
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
        print(json.dumps({"mode": args.mode, "warm_runs": args.runs, "saved": True}))
        return 0
    except Exception as error:
        # Exception messages can echo URLs, request headers, or server responses.
        print(
            f"P0 measurement failed ({type(error).__name__}); no automatic retry", file=sys.stderr
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
