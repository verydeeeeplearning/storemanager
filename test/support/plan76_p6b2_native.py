"""The real Native production bootstrap with synthetic-only local trace callbacks."""

import os
from pathlib import Path

import httpx
from agents.shared.access import auth as auth
from agents.shared.bootstrap import configure_remote_native

from test.support.plan76_p6b_trace import Trace

if os.environ.get("STOREOS_P6B2_EVAL") != "1":
    raise RuntimeError("isolated P6-B2 evaluation only")
client = httpx.Client(
    base_url="http://127.0.0.1:20390",
    timeout=90,
    trust_env=False,
    headers={"x-storeos-agent-service": "p6b2-synthetic-service-token-at-least-32-bytes"},
)
configure_remote_native(
    client,
    trace_for=lambda request: Trace(
        Path(os.environ["STOREOS_P6B2_SCRATCH"]) / "trace.jsonl",
        request.user.storage_ref,
        request.thread_id,
    ),
)
