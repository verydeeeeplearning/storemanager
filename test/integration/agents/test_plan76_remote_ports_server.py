"""Native Server→실제 HTTP→기존 정책/도구→합성 업무 저장의 P4 평가입니다."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from test.integration.agents import test_plan76_execution_server as p3
from test.support.plan76_p3_files import replace_json

pytestmark = pytest.mark.integration
OUT = Path(__file__).resolve().parents[3] / "docs/release/plan76/p4/evidence/local-server"


@pytest.fixture(scope="module")
def environment():
    if os.environ.get("STOREOS_P4_SYNTHETIC_SERVER") != "1":
        pytest.skip("requires explicit P4 local synthetic servers")
    OUT.mkdir(parents=True, exist_ok=True)
    return Path(os.environ["STOREOS_P3_SOURCE_FILE"])


@pytest.mark.parametrize(
    "mode", ["normal", "lost_ack", "budget", "tool_denied", "stop_after_model"]
)
def test_native_model_tool_storage_and_failure_boundaries(environment, mode):
    client, record = p3.prepare(environment, text="synthetic grant draft")
    source = json.loads(environment.read_text(encoding="utf-8"))
    source.setdefault("modes", {})[record.run_id] = mode
    replace_json(environment, source)
    p3.start(client, record)
    final = p3.settled(client, record)
    stored = client.get("/synthetic/p4/" + record.run_id)
    assert stored.status_code == 200, stored.text
    evidence = stored.json()
    (OUT / (mode + ".json")).write_text(
        json.dumps(
            {"record": record.wire(), "final": final, "business": evidence},
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    if mode in {"budget", "stop_after_model"}:
        assert final["native_status"] == "error", final
        assert evidence["provider_calls"] == (1 if mode == "stop_after_model" else 0)
        assert not evidence["rows"]
    else:
        assert final["native_status"] == "success", final
        assert evidence["provider_calls"] == 2, evidence
        messages = final["messages"]
        assert any(m.get("name") == "draft_grant_match" for m in messages), messages
        if mode == "tool_denied":
            assert messages[-1]["content"] == "synthetic not executed"
            assert (
                next(m for m in messages if m.get("name") == "draft_grant_match")["status"]
                == "error"
            )
            assert not evidence["rows"]
        else:
            assert messages[-1]["content"] == "synthetic draft stored", messages
            assert len(evidence["rows"]) == 1, evidence
            assert evidence["rows"][0]["status"] == "draft"
            repeated = p3.start(client, record)
            assert repeated["native_run_id"] == final["native_run_id"]
            assert client.get("/synthetic/p4/" + record.run_id).json()["provider_calls"] == 2
