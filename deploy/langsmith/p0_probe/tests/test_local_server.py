"""Run a real isolated Agent Server; no Store OS imports, DB, model, or exporter."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from run_probe import main, validate_options

pytestmark = [pytest.mark.integration, pytest.mark.security]
PROBE = Path(__file__).resolve().parents[1]


class PrivateHeaders(dict):
    def __repr__(self):
        return "<synthetic authorization headers redacted>"


@pytest.fixture(scope="module")
def probe_server(tmp_path_factory):
    remote_url = os.environ.get("P0_PROBE_REMOTE_URL")
    if remote_url:
        validate_options(url=remote_url, runs=20, steps=5, mode="same-thread")
        first = os.environ.get("P0_PROBE_CLIENT_TOKEN", "")
        second = os.environ.get("P0_PROBE_OTHER_TOKEN", "")
        if (
            os.environ.get("P0_PROBE_REMOTE_CONFIRM") != "synthetic-only"
            or not first
            or not second
            or first == second
        ):
            raise pytest.UsageError(
                "remote P0 requires explicit synthetic-only opt-in and two tokens"
            )
        with httpx.Client(base_url=remote_url, timeout=60) as client:
            yield (
                client,
                PrivateHeaders(Authorization="Bearer " + first),
                PrivateHeaders(Authorization="Bearer " + second),
            )
        return
    folder = tmp_path_factory.mktemp("p0-agent-server")
    first, second = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    for name in ("auth.py", "probe_graph.py", "langgraph.json", "requirements.txt"):
        shutil.copyfile(PROBE / name, folder / name)
    config_path = folder / "langgraph.json"
    variables = {**os.environ}
    for name in tuple(variables):
        if name.startswith(("LANGSMITH_", "LANGCHAIN_", "LANGGRAPH_", "OTEL_")):
            variables.pop(name)
    variables.update(
        {
            "PYTHONUTF8": "1",
            "PYTHONPATH": str(folder),
            "LANGGRAPH_CLI_NO_ANALYTICS": "1",
            "LANGSMITH_TRACING": "false",
            "LANGSMITH_TRACING_V2": "false",
            "LANGCHAIN_TRACING_V2": "false",
            "LANGCHAIN_TRACING": "false",
            "LANGSMITH_API_KEY": "",
            "LANGCHAIN_API_KEY": "",
            "LANGGRAPH_HOST_API_KEY": "",
            "P0_PROBE_TENANT_TOKENS": json.dumps({first: "synthetic-a", second: "synthetic-b"}),
        }
    )
    log_path = folder / "server.log"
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
            cwd=folder,
            env=variables,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    assert process.poll() is None, log_path.read_text(encoding="utf-8")[-4000:]
                    try:
                        if client.get("/ok").status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.2)
                else:
                    pytest.fail("P0 local Agent Server did not become ready")
                yield (
                    client,
                    PrivateHeaders(Authorization="Bearer " + first),
                    PrivateHeaders(Authorization="Bearer " + second),
                )
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            logs = log_path.read_text(encoding="utf-8")
            assert first not in logs and second not in logs


def make_thread(client, headers):
    response = client.post("/threads", headers=headers, json={"metadata": {"tenant_id": "forged"}})
    assert response.status_code == 200, response.text
    assert response.json()["metadata"]["tenant_id"] == "synthetic-a"
    return response.json()["thread_id"]


def test_missing_and_unknown_tokens_are_unauthorized(probe_server):
    client, _, _ = probe_server
    for headers in ({}, {"Authorization": "Bearer " + secrets.token_urlsafe(32)}):
        assert client.post("/threads", headers=headers, json={}).status_code == 401


def test_real_server_scopes_all_thread_operations_with_positive_controls(probe_server):
    client, first, second = probe_server
    thread_id = make_thread(client, first)
    path = "/threads/" + thread_id
    payload = {"assistant_id": "probe", "input": {"synthetic": True, "steps": 3}}
    result = client.post(path + "/runs/wait", headers=first, json=payload)
    assert result.status_code == 200, result.text
    assert len(result.json()["report"]["durations_ms"]) == 3
    assert client.get(path, headers=first).status_code == 200
    assert client.get(path + "/state", headers=first).status_code == 200
    assert client.post(path + "/history", headers=first, json={}).status_code == 200
    assert client.get(path + "/runs", headers=first).status_code == 200
    for suffix in ("", "/state", "/runs"):
        assert client.get(path + suffix, headers=second).status_code in (403, 404)
    assert client.post(path + "/history", headers=second, json={}).status_code in (403, 404)
    assert client.post(path + "/runs/wait", headers=second, json=payload).status_code in (403, 404)
    assert client.patch(
        path, headers=second, json={"metadata": {"tenant_id": "synthetic-b"}}
    ).status_code in (403, 404)
    assert client.delete(path, headers=second).status_code in (403, 404)
    assert client.get(path, headers=first).status_code == 200
    found = client.post(
        "/threads/search", headers=second, json={"metadata": {"tenant_id": "synthetic-a"}}
    )
    assert found.status_code == 200, found.text
    assert thread_id not in {item["thread_id"] for item in found.json()}
    own = client.post("/threads/search", headers=first, json={})
    assert own.status_code == 200
    assert thread_id in {item["thread_id"] for item in own.json()}
    changed = client.patch(
        path, headers=first, json={"metadata": {"tenant_id": "forged", "synthetic": True}}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["metadata"]["tenant_id"] == "synthetic-a"
    assert client.delete(path, headers=first).status_code == 204
    assert client.get(path, headers=first).status_code == 404


def test_unexposed_resources_and_threadless_run_are_denied(probe_server):
    client, first, _ = probe_server
    for method, path, payload in (
        ("POST", "/assistants", {"graph_id": "probe"}),
        ("POST", "/runs/wait", {"assistant_id": "probe", "input": {"synthetic": True, "steps": 1}}),
        ("POST", "/crons", {"assistant_id": "probe", "schedule": "0 0 * * *"}),
        ("POST", "/store/items/search", {"namespace_prefix": []}),
    ):
        response = client.request(method, path, headers=first, json=payload)
        assert response.status_code in (403, 404), (path, response.text)


def test_invalid_input_fails_and_next_explicit_run_recovers(probe_server):
    client, first, _ = probe_server
    thread_id = make_thread(client, first)
    path = f"/threads/{thread_id}/runs/wait"
    bad = client.post(path, headers=first, json={"assistant_id": "probe", "input": {"steps": 1}})
    assert bad.status_code != 200 or "__error__" in bad.json(), bad.text
    good = client.post(
        path,
        headers=first,
        json={"assistant_id": "probe", "input": {"synthetic": True, "steps": 2}},
    )
    assert good.status_code == 200, good.text
    assert good.json()["report"]["steps"] == 2


@pytest.mark.parametrize("mode", ["same-thread", "new-thread"])
def test_measurement_runner_reviews_stream_run_and_checkpoint(
    probe_server, tmp_path, monkeypatch, capsys, mode
):
    client, first, _ = probe_server
    token = first["Authorization"].removeprefix("Bearer ")
    monkeypatch.setenv("P0_PROBE_CLIENT_TOKEN", token)
    result_path = tmp_path / "measurements.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_probe.py",
            "--url",
            str(client.base_url),
            "--runs",
            "20",
            "--steps",
            "5",
            "--mode",
            mode,
            "--out",
            str(result_path),
        ],
    )
    assert main() == 0, capsys.readouterr().err
    contents = result_path.read_text(encoding="utf-8")
    assert token not in contents
    assert "Authorization" not in contents
    result = json.loads(contents)
    assert result["warm_round_trip_ms"]["count"] == 20
    assert len(result["runs"]) == 21
    assert len({item["run_id"] for item in result["runs"]}) == 21
    assert len({item["thread_id"] for item in result["runs"]}) == (
        1 if mode == "same-thread" else 21
    )
    assert all(item["stream_matches_stored_state"] for item in result["runs"])
    evidence = os.environ.get("P0_PROBE_EVIDENCE_DIR")
    if evidence:
        destination = Path(evidence) / ("measurement-" + mode + ".json")
        destination.write_text(contents, encoding="utf-8")
