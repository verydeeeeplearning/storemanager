"""Start, inspect, stop or restart the detached, scoped Studio worker.

Run through ``uv run --frozen --no-sync --env-file .env python ...``. Credentials
stay in the process environment; the controller saves only scope and lifecycle metadata.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.infrastructure.runtime.store_workflow_worker import WorkflowWorkerScope  # noqa: E402


class FileStopEvent(Event):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path

    def is_set(self) -> bool:
        if self.path.exists():
            self.set()
        return super().is_set()


def _write(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def worker_budget_limits(args: argparse.Namespace) -> dict[str, int]:
    values = (args.max_model_calls, args.max_output_tokens, args.max_cost_krw)
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("workflow worker budgets must be positive integers")
    return {
        "max_turns": args.max_model_calls,
        "max_output_tokens_per_call": args.max_output_tokens,
        "max_output_tokens": args.max_output_tokens * args.max_model_calls,
        "max_cost_krw": args.max_cost_krw,
    }


def _identity(state: dict) -> bool:
    pid, nonce = state.get("pid"), state.get("nonce")
    if type(pid) is not int or pid <= 0 or not isinstance(nonce, str) or not nonce:
        return False
    try:
        if os.name == "nt":
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
                    f'(Get-CimInstance Win32_Process -Filter "ProcessId={pid}").CommandLine',
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            command = result.stdout
        else:
            command = Path(f"/proc/{pid}/cmdline").read_bytes().decode().replace("\0", " ")
        return str(Path(__file__).resolve()) in command and nonce in command and " host " in command
    except (OSError, subprocess.SubprocessError):
        return False


def controller_status(directory: Path) -> dict:
    path = directory / "process.json"
    if not path.exists():
        return {"status": "stopped"}
    state = json.loads(path.read_text(encoding="utf-8"))
    alive = _identity(state)
    return {**state, "status": state.get("status", "starting") if alive else "stopped"}


def start(args: argparse.Namespace, directory: Path) -> dict:
    existing = controller_status(directory)
    if existing["status"] != "stopped":
        return existing
    directory.mkdir(parents=True, exist_ok=True)
    nonce = str(uuid4())
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "host",
        "--tenant",
        args.tenant,
        "--state-dir",
        str(directory),
        "--interval",
        str(args.interval),
        "--nonce",
        nonce,
        "--max-model-calls",
        str(args.max_model_calls),
        "--max-output-tokens",
        str(args.max_output_tokens),
        "--max-cost-krw",
        str(args.max_cost_krw),
    ]
    for store in args.store:
        command.extend(["--store", store])
    if args.workflow is not None:
        for workflow in args.workflow:
            command.extend(["--workflow", workflow])
    flags = (
        (
            subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.CREATE_NO_WINDOW
        )
        if os.name == "nt"
        else 0
    )
    with open(os.devnull, "wb") as sink:
        child = subprocess.Popen(
            command,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=sink,
            stderr=sink,
            close_fds=True,
            creationflags=flags,
            start_new_session=os.name != "nt",
        )
    return {"status": "starting", "pid": child.pid, "nonce": nonce}


def stop(directory: Path, *, timeout: float) -> dict:
    state = controller_status(directory)
    if state["status"] == "stopped":
        return state
    (directory / f"stop-{state['nonce']}").touch()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _identity(state):
            return {**state, "status": "stopped"}
        time.sleep(0.2)
    return {**state, "status": "stopping"}


def host(args: argparse.Namespace, directory: Path) -> int:
    from src.infrastructure.composition import config, parts
    from src.infrastructure.composition.store_workflow_worker import build_store_workflow_worker
    from src.infrastructure.persistence.store_workflow_worker import (
        PostgresWorkflowWorkerHealth,
        workflow_worker_singleton,
    )

    scope = WorkflowWorkerScope(
        args.tenant, tuple(args.store), None if args.workflow is None else tuple(args.workflow)
    )
    directory.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger("storeos.workflow.worker.host")
    log.setLevel(logging.INFO)
    handler = RotatingFileHandler(
        directory / "worker.log", maxBytes=1_048_576, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    state = {
        "pid": os.getpid(),
        "nonce": args.nonce,
        "tenant_id": scope.tenant_id,
        "store_ids": list(scope.store_ids),
        "workflow_ids": scope.workflow_ids,
        "status": "starting",
        "budget_limits": worker_budget_limits(args),
    }
    worker, exporter = None, None
    stop_file = directory / f"stop-{args.nonce}"
    try:
        dsn = config.state_db_dsn()
        if not dsn:
            raise RuntimeError("workflow_worker_database_not_configured")
        connect = config._conn_factory(dsn)
        with workflow_worker_singleton(connect, scope.tenant_id):
            _write(directory / "process.json", state)
            schedules = parts.build_store_workflow_schedules(connect)
            worker, exporter = build_store_workflow_worker(
                scope,
                schedules=schedules,
                worker_id=f"studio:{args.nonce}",
                stop=FileStopEvent(stop_file),
                budget_limits=worker_budget_limits(args),
            )
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: worker.stop.set())
            state["status"] = "running"
            _write(directory / "process.json", state)
            while not worker.stop.is_set():
                if stop_file.exists():
                    worker.stop.set()
                    break
                report = worker.poll()
                log.info(
                    "poll errors=%s advanced=%s",
                    report.get("errors", []),
                    len(report.get("advanced", [])),
                )
                if stop_file.exists():
                    worker.stop.set()
                    break
                worker.stop.wait(args.interval)
            PostgresWorkflowWorkerHealth(connect, parts.manager_maintenance_connector()).record(
                scope, running=False, success=False, error=None
            )
    except Exception as exc:  # noqa: BLE001 — credentials/provider text never enter lifecycle metadata
        state["last_error"] = type(exc).__name__
        log.error("host_failed code=%s", type(exc).__name__)
        return 1
    finally:
        if worker is not None:
            worker.stop.set()
        if exporter is not None:
            for operation in (exporter.force_flush, exporter.shutdown):
                try:
                    operation()
                except Exception as exc:  # noqa: BLE001 — cleanup must still close the DB pools
                    log.error("trace_drain_failed code=%s", type(exc).__name__)
        config.close_connection_pools()
        state["status"] = "stopped"
        # A refused duplicate host must not replace the live host's lifecycle record.
        current = directory / "process.json"
        if (
            current.exists()
            and json.loads(current.read_text(encoding="utf-8")).get("nonce") == args.nonce
        ):
            _write(current, state)
        handler.close()
        log.removeHandler(handler)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["start", "status", "stop", "restart", "host"])
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--store", action="append", default=[])
    parser.add_argument("--workflow", action="append")
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--interval", type=float, default=5)
    parser.add_argument("--timeout", type=float, default=1000)
    parser.add_argument("--nonce")
    parser.add_argument("--max-model-calls", type=int, default=8)
    parser.add_argument("--max-output-tokens", type=int, default=2048)
    parser.add_argument("--max-cost-krw", type=int, default=300)
    args = parser.parse_args(argv)
    worker_budget_limits(args)
    args.tenant = str(UUID(args.tenant))
    if args.nonce is not None:
        args.nonce = str(UUID(args.nonce))
    if not 1 <= args.interval <= 60 or not 0 <= args.timeout <= 1200:
        parser.error("interval must be 1..60 seconds; timeout must be 0..1200 seconds")
    directory = (args.state_dir or ROOT / "tmp" / "store-workflow-worker" / args.tenant).resolve()
    if args.command in {"start", "restart", "host"}:
        WorkflowWorkerScope(
            args.tenant, tuple(args.store), None if args.workflow is None else tuple(args.workflow)
        )
    if args.command == "host":
        if not args.nonce:
            parser.error("host requires controller nonce")
        return host(args, directory)
    if args.command in {"stop", "restart"}:
        result = stop(directory, timeout=args.timeout)
        if args.command == "stop" or result["status"] != "stopped":
            print(json.dumps(result))
            return 0 if result["status"] == "stopped" else 1
    result = (
        start(args, directory)
        if args.command in {"start", "restart"}
        else controller_status(directory)
    )
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
