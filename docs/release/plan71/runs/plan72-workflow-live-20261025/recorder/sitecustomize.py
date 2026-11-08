"""Transparent local recording for the PLAN_72 Phase 7 detached worker child only."""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

if Path(sys.argv[0]).name == "run_store_workflow_worker.py" and "host" in sys.argv:
    from scripts.dev.r3b_inventory_trace_eval import RecordingGateway
    from src.infrastructure.composition import runtime

    output = Path(__file__).resolve().parents[1]
    original = runtime._build_tick_model_gateway

    class Recording(RecordingGateway):
        def complete(self, request, policy, budget):
            result = super().complete(request, policy, budget)
            record = self.calls[-1]
            record.update(
                {
                    "at": datetime.now(UTC).isoformat(),
                    "pid": os.getpid(),
                    "run_id": str(request.identity.run_id)
                    if hasattr(request, "identity")
                    else None,
                    "tool_calls_full": [
                        {
                            "name": call.name,
                            "arguments": dict(call.arguments),
                            "call_id": call.call_id,
                        }
                        for call in getattr(result, "tool_calls", ())
                    ],
                }
            )
            with (output / "model-calls.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            return result

    def build(*args, **kwargs):
        return Recording(original(*args, **kwargs))

    runtime._build_tick_model_gateway = build
    with (output / "recorder-started.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(
            json.dumps(
                {
                    "at": datetime.now(UTC).isoformat(),
                    "pid": os.getpid(),
                    "boundary": "Same gateway request/response, budgets and exporter.",
                }
            )
            + "\n"
        )
