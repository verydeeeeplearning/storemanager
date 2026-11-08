"""The lifecycle controller cannot stop an unrelated or reused PID."""

import json
import os
import subprocess
from types import SimpleNamespace
from uuid import uuid4

from scripts.workers import run_store_workflow_worker as controller


def test_unrelated_pid_never_receives_a_stop_file(tmp_path, monkeypatch):
    state = {"pid": 123, "nonce": "test-nonce", "status": "running"}
    (tmp_path / "process.json").write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(controller, "_identity", lambda state: False)
    assert controller.stop(tmp_path, timeout=0)["status"] == "stopped"
    assert not (tmp_path / "stop-test-nonce").exists()


def test_valid_identity_receives_only_its_nonce_stop_file(tmp_path, monkeypatch):
    state = {"pid": 123, "nonce": "test-nonce", "status": "running"}
    (tmp_path / "process.json").write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(controller, "_identity", lambda state: True)
    assert controller.stop(tmp_path, timeout=0)["status"] == "stopping"
    assert (tmp_path / "stop-test-nonce").exists()


def test_controller_start_uses_hidden_detached_process_without_credential_file(
    tmp_path, monkeypatch
):
    calls = []
    original_popen = subprocess.Popen
    monkeypatch.setattr(
        controller.subprocess,
        "Popen",
        lambda cmd, **kwargs: calls.append((cmd, kwargs)) or SimpleNamespace(pid=999),
    )
    args = SimpleNamespace(
        tenant=str(uuid4()),
        store=[str(uuid4())],
        workflow=None,
        interval=5,
        max_model_calls=8,
        max_output_tokens=2048,
        max_cost_krw=300,
    )
    assert controller.start(args, tmp_path)["pid"] == 999
    command, options = calls[0]
    assert "host" in command and "--nonce" in command
    assert command[command.index("--max-model-calls") + 1] == "8"
    assert command[command.index("--max-output-tokens") + 1] == "2048"
    assert command[command.index("--max-cost-krw") + 1] == "300"
    assert options["close_fds"] is True
    assert not list(tmp_path.glob("*.env"))
    monkeypatch.setattr(subprocess, "Popen", original_popen)
    probe = (
        "import sys,json; from scripts.workers import run_store_workflow_worker as c; "
        "c.host=lambda args,directory: print(json.dumps(c.worker_budget_limits(args))) or 0; "
        "raise SystemExit(c.main(sys.argv[1:]))"
    )
    child = subprocess.run(
        [command[0], "-c", probe, *command[2:]],
        cwd=controller.ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},
        check=True,
    )
    assert json.loads(child.stdout) == {
        "max_turns": 8,
        "max_output_tokens_per_call": 2048,
        "max_output_tokens": 16384,
        "max_cost_krw": 300,
    }


def test_windows_identity_uses_explicit_utf8_for_korean_script_path(monkeypatch):
    if os.name != "nt":
        return
    calls = []
    nonce = str(uuid4())
    command = f"{controller.Path(controller.__file__).resolve()} host --nonce {nonce}"
    monkeypatch.setattr(
        controller.subprocess,
        "run",
        lambda *args, **kwargs: calls.append((args, kwargs)) or SimpleNamespace(stdout=command),
    )
    assert controller._identity({"pid": 123, "nonce": nonce})
    arguments, options = calls[0]
    assert "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)" in arguments[0][-1]
    assert options["encoding"] == "utf-8"
