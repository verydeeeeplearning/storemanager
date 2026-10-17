"""C07 설치본 서버: 인증·schema·state·run·회수·효과 0을 실제 HTTP로 확인합니다."""

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from src.infrastructure.evaluation.replay_auth import (
    ReplayGrant,
    ReplaySource,
    encode_grant,
    sign_grant,
)

from test import conftest as pg_support
from test.integration.test_manager_message_processing_pg import env as env  # noqa: F401

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_installed_server_enforces_replay_authority_over_http(env: Any, tmp_path: Path) -> None:
    access = env["access"]
    source = ReplaySource(
        run_id="synthetic-source",
        tenant_id=access.tenant_id,
        store_id=next(iter(access.authorized_store_ids)),
        actor_id=access.actor_id,
        role=access.role,
    )
    key = secrets.token_hex(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = json.loads((ROOT / "langgraph.eval.json").read_text(encoding="utf-8"))
    config["graphs"] = {"replay": "test.support.replay_server_fixture:make_graph"}
    config["auth"]["path"] = "test.support.replay_server_fixture:auth"
    config_path = tmp_path / "langgraph.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    variables = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONPATH": str(ROOT),
        "LANGGRAPH_CLI_NO_ANALYTICS": "1",
        "LANGSMITH_TRACING": "false",
        "LANGSMITH_TRACING_V2": "false",
        "LANGCHAIN_TRACING_V2": "false",
        "LANGCHAIN_TRACING": "false",
        "LANGSMITH_API_KEY": "",
        "LANGCHAIN_API_KEY": "",
        "LANGGRAPH_HOST_API_KEY": "",
        "STOREOS_REPLAY_GRANT_KEY": key,
        "STOREOS_REPLAY_TEST_SOURCE": json.dumps(asdict(source)),
        "STOREOS_TEST_ADMIN_DSN": pg_support._ADMIN_DSN,
        "STOREOS_TEST_APP_DSN": pg_support._APP_DSN,
    }
    effects = ("graph_runs", "outbox", "agent_store", "agent_wakeup_commitments", "manager_cases")

    def counts() -> tuple[int, ...]:
        return tuple(
            env["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
            for table in effects
        )

    before = counts()
    log_path = tmp_path / "server.log"
    with log_path.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "from langgraph_cli.cli import cli; cli()",
                "dev",
                "--config",
                str(config_path),
                "--no-reload",
                "--no-browser",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=tmp_path,
            env=variables,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    assert process.poll() is None, log_path.read_text(encoding="utf-8")[-6000:]
                    try:
                        if client.get("/ok").status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.2)
                else:
                    pytest.fail("local replay server did not become ready")
                assert client.post("/threads", json={}).status_code == 401

                def headers(grant_id: str) -> dict[str, str]:
                    now = datetime.now(UTC)
                    grant = sign_grant(
                        key.encode(),
                        ReplayGrant(
                            grant_id,
                            source.run_id,
                            source.tenant_id,
                            source.store_id,
                            source.actor_id,
                            now,
                            now + timedelta(minutes=4),
                        ),
                    )
                    return {"x-storeos-replay-grant": encode_grant(grant)}

                first, other = headers(str(uuid4())), headers(str(uuid4()))
                assistants = client.post(
                    "/assistants/search", json={"graph_id": "replay"}, headers=first
                )
                assert assistants.status_code == 200, assistants.text
                assistant_id = assistants.json()[0]["assistant_id"]
                schema = client.get(f"/assistants/{assistant_id}/schemas", headers=first)
                assert schema.status_code == 200, schema.text
                made = client.post(
                    "/threads", json={"metadata": {"owner": "forged"}}, headers=first
                )
                assert made.status_code == 200, made.text
                thread_id = made.json()["thread_id"]
                assert made.json()["metadata"]["owner"] != "forged"
                assert client.get(f"/threads/{thread_id}", headers=other).status_code == 404
                assert (
                    client.post(
                        "/assistants", json={"graph_id": "replay"}, headers=first
                    ).status_code
                    == 403
                )
                assert (
                    client.post(
                        "/runs/wait", json={"assistant_id": "replay", "input": {}}, headers=first
                    ).status_code
                    == 403
                )
                result = client.post(
                    f"/threads/{thread_id}/runs/wait",
                    headers=first,
                    json={
                        "assistant_id": "replay",
                        "input": {
                            "messages": [{"role": "user", "content": "원천을 확인해 주세요."}]
                        },
                        "context": {"store_id": source.store_id},
                    },
                )
                assert result.status_code == 200, result.text
                assert result.json()["messages"][-1]["content"] == "합성 원천을 확인했습니다."
                assert client.get(f"/threads/{thread_id}/state", headers=first).status_code == 200
                repeated = client.post(
                    f"/threads/{thread_id}/runs/wait",
                    headers=first,
                    json={
                        "assistant_id": "replay",
                        "input": {"messages": []},
                        "context": {"store_id": source.store_id},
                    },
                )
                assert repeated.status_code != 200 or "__error__" in repeated.json(), repeated.text
                env["admin"].execute(
                    "UPDATE tenant_memberships SET status='revoked' "
                    "WHERE tenant_id=%s AND user_id=%s",
                    (source.tenant_id, source.actor_id),
                )
                assert client.get(f"/threads/{thread_id}/state", headers=first).status_code == 401
                assert counts() == before
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
