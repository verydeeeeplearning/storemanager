"""LangSmith 실 전송 스모크 (C2 · PLAN_29 §4.5).

LANGSMITH_API_KEY + LANGSMITH_TRACING(on) present 시 실 LangSmith로 run 1건을 전송하고 수락됨을
검증(최소 메타·PII 제외). 아니면 skip. 운영 sink 실배선 확인(C1 어댑터 라이브 검증).
"""

import os
import uuid

import pytest

pytestmark = pytest.mark.integration

_LIVE = bool(
    os.environ.get("LANGSMITH_API_KEY")
    and os.environ.get("LANGSMITH_TRACING", "").lower() in {"true", "1", "on"}
)


@pytest.mark.skipif(not _LIVE, reason="LANGSMITH_API_KEY/TRACING 미설정 — 라이브 skip")
def test_langsmith_live_send_minimal_run():
    from src.infrastructure.composition import build_langsmith_tracer

    from test.integration.test_langsmith_tracer import _envelope

    tracer = build_langsmith_tracer()
    run_id = str(uuid.uuid4())
    sent = tracer.record_run(_envelope(run_id=run_id, trace_id=run_id))
    assert sent is True, "LangSmith 전송 실패(enabled/client 확인)"
    print(f"LANGSMITH_LIVE_SEND run_id={run_id}")
