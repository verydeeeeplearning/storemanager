"""Real Native/HTTP/processes with canonical PG source, lease and publication."""

import json
import os
import subprocess
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import jwt
import pytest

from test.integration.test_manager_agent_wakeup_pg import ensure
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("STOREOS_P6B_MANAGER_EVAL") != "1",
        reason="requires isolated P6-B Native and PostgreSQL servers",
    ),
]
ROOT = Path(__file__).resolve().parents[3]
SCRATCH = ROOT / "tmp/plan76-p6b-manager-20261104"


def token(access):
    return jwt.encode(
        {
            "sub": access.actor_id,
            "tenant_id": access.tenant_id,
            "role": access.role,
            "exp": datetime.now(UTC) + timedelta(minutes=30),
        },
        "p6b-synthetic-jwt-signing-key-32-bytes",
        algorithm="HS256",
    )


def worker(env):
    settings = os.environ.copy()
    settings.update(
        STOREOS_P6B_MANAGER_EVAL="1",
        STOREOS_P6B_SCRATCH=str(SCRATCH),
        STOREOS_P6B_TENANT=env["access"].tenant_id,
        STOREOS_P6B_ACTOR=env["access"].actor_id,
        PYTHONUTF8="1",
        UV_NO_SYNC="true",
        LANGSMITH_TRACING="false",
        LANGSMITH_TRACING_V2="false",
        LANGCHAIN_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        STOREOS_TRACE_SINK="none",
    )
    result = subprocess.run(
        ["uv", "run", "--frozen", "--no-sync", "python", "-m", "test.support.plan76_p6b_pass"],
        cwd=ROOT,
        env=settings,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
    )
    with (SCRATCH / "worker-passes.log").open("a", encoding="utf-8") as log:
        log.write(result.stdout + result.stderr + f"\nEXIT={result.returncode}\n")
    assert result.returncode == 0, result.stdout + result.stderr


def read(client, run_id):
    result = client.get("/v1/manager/agent-executions/" + run_id)
    assert result.status_code == 200, result.text
    return result.json()


@pytest.mark.parametrize("mode", ["normal", "stop_after_model"])
def test_native_result_reaches_the_real_private_conversation_and_terminal_receipt(
    wakeups, env, mode
):
    original = wakeups._runs._policy_provider.snapshot_from_cursor()
    policy = replace(
        original,
        provider_allowlist=("deepseek",),
        allowed_tools={"draft_grant_match": "R2"},
        budget_caps={**original.budget_caps, "max_output_tokens_per_call": 2000},
    )
    wakeups._runs._policy_provider = SimpleNamespace(
        snapshot_from_cursor=lambda *_args, **_kwargs: policy
    )
    wakeups._inputs._input_ttl = timedelta(seconds=900)
    run_id = ensure(wakeups, env).run_id
    modes = SCRATCH / "modes.json"
    data = json.loads(modes.read_text("utf-8")) if modes.exists() else {}
    data[run_id] = mode
    modes.write_text(json.dumps(data), "utf-8")
    with httpx.Client(
        base_url="http://127.0.0.1:20389",
        headers={"authorization": "Bearer " + token(env["access"])},
        timeout=120,
        trust_env=False,
    ) as client:
        worker(env)
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            value = read(client, run_id)
            if value.get("native_status") in {"success", "error", "timeout", "interrupted"}:
                break
            time.sleep(1)
        else:
            pytest.fail("Native did not complete in the bounded synthetic scenario")
        (SCRATCH / (mode + "-native.json")).write_text(
            json.dumps(value, ensure_ascii=False, indent=2), "utf-8"
        )
        worker(env)
        final = read(client, run_id)
        row = env["admin"].execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()
        expected = "completed" if mode == "normal" else "cancelled"
        assert row["status"] == expected == final["business_status"]
        assert row["lease_owner"] is None
        receipt = (
            env["admin"]
            .execute("SELECT * FROM agent_remote_executions WHERE run_id=%s", (run_id,))
            .fetchone()
        )
        assert final["result_ref"] == str(receipt["result_ref"])
        assert (
            env["admin"]
            .execute(
                "SELECT count(*) n FROM agent_remote_operations WHERE run_id=%s "
                "AND value->>'action'='start' AND consumed",
                (run_id,),
            )
            .fetchone()["n"]
            == 1
        )
        publications = (
            env["admin"]
            .execute("SELECT * FROM agent_manager_message_publications WHERE run_id=%s", (run_id,))
            .fetchall()
        )
        assert len(publications) == (1 if mode == "normal" else 0)
        if mode == "normal":
            response = client.get(
                f"/v1/manager/conversations/{env['conversation'].conversation_id}/messages"
            )
            assert response.status_code == 200, response.text
            visible = response.json()
            stored = (
                env["admin"]
                .execute(
                    "SELECT c.body FROM agent_conversation_messages m "
                    "JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id "
                    "AND c.conversation_id=m.conversation_id AND c.content_id=m.content_id "
                    "WHERE m.message_id=%s",
                    (publications[0]["result_message_id"],),
                )
                .fetchone()["body"]
            )
            assert stored and stored in json.dumps(visible, ensure_ascii=False)
        else:
            visible = {"cancelled_without_answer": True}
        worker(env)
        assert read(client, run_id) == final
        assert env["admin"].execute(
            "SELECT count(*) n FROM agent_manager_message_publications WHERE run_id=%s", (run_id,)
        ).fetchone()["n"] == len(publications)
        evidence = {
            "run_id": run_id,
            "mode": mode,
            "native": value,
            "final": final,
            "visible": visible,
            "database": {
                "status": row["status"],
                "run_version": row["run_version"],
                "receipt": str(receipt["result_ref"]),
                "publication_count": len(publications),
            },
        }
        (SCRATCH / (mode + "-result.json")).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), "utf-8"
        )
