"""Read-only PLAN68 baseline inventory. Never loads .env or resets/connects a DB."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs/release/plan68"
EVIDENCE = OUT / "evidence"


def command(args: list[str], timeout: int = 15) -> dict:
    try:
        result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout)
        return {"exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"exit_code": None, "stdout": b"", "stderr": type(exc).__name__.encode()}


def digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def target(name: str, default: str | None = None) -> dict:
    value = os.environ.get(name) or default
    if not value:
        return {"variable": name, "configured": False, "source": "absent"}
    try:
        parsed = urlsplit(value)
        local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        return {
            "variable": name,
            "configured": True,
            "source": "process_env" if os.environ.get(name) else "conftest_default",
            "scheme": parsed.scheme,
            "host_class": "loopback" if local else "non_loopback_not_contacted",
            "host": parsed.hostname if local else "REDACTED_NONLOCAL",
            "port": parsed.port,
            "database": parsed.path.lstrip("/") if local else "REDACTED_NONLOCAL",
            "username_and_password": "omitted",
        }
    except (ValueError, TypeError):
        return {"variable": name, "configured": True, "parse": "unavailable", "value": "redacted"}


def local_docker_host(value: str) -> bool:
    if value.startswith(("npipe://", "unix://")):
        return True
    try:
        return urlsplit(value).hostname in {"127.0.0.1", "localhost", "::1"}
    except ValueError:
        return False


def docker_inventory() -> dict:
    context = command(["docker", "context", "show"])
    if context["exit_code"] != 0:
        return {
            "available": False,
            "context_exit": context["exit_code"],
            "reason": "context_unavailable",
        }
    name = context["stdout"].decode("utf-8", "replace").strip()
    host_result = command(
        ["docker", "context", "inspect", name, "--format", "{{.Endpoints.docker.Host}}"]
    )
    host = os.environ.get("DOCKER_HOST") or host_result["stdout"].decode("utf-8", "replace").strip()
    if not local_docker_host(host):
        return {
            "available": None,
            "context": name,
            "reason": "nonlocal_or_unknown_endpoint_not_contacted",
        }
    result = command(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"]
    )
    rows = []
    for line in result["stdout"].decode("utf-8", "replace").splitlines():
        values = line.split("\t", 3)
        if len(values) == 4:
            rows.append(dict(zip(("name", "image", "status", "ports"), values, strict=True)))
    return {
        "available": result["exit_code"] == 0,
        "context": name,
        "endpoint_class": "local",
        "exit_code": result["exit_code"],
        "containers": rows,
        "environment_not_inspected": True,
    }


def main() -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    status = command(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"])
    raw = status["stdout"]
    (EVIDENCE / "qa-baseline-git-status.z").write_bytes(raw)
    chunks = raw.decode("utf-8", "replace").split("\0")
    entries = []
    index = 0
    while index < len(chunks):
        part = chunks[index]
        index += 1
        if not part:
            continue
        row = {"status": part[:2], "path": part[3:]}
        if "R" in part[:2] or "C" in part[:2]:
            if index < len(chunks):
                row["original_path"] = chunks[index]
                index += 1
        entries.append(row)
    diff = command(["git", "diff", "--no-ext-diff", "--binary", "HEAD"], timeout=60)
    migrations = sorted((ROOT / "src/infrastructure/persistence/migrations").glob("*.sql"))
    paths = [
        "AGENTS.md",
        "docs/HARNESS_PROTOCOL.md",
        "docs/agents/e2e-control.md",
        "TESTING.md",
        "package.json",
        "web/package.json",
        "pyproject.toml",
        "uv.lock",
        "pnpm-lock.yaml",
        "test/conftest.py",
        "src/infrastructure/api/assistant.py",
        "src/domain/entities/manager_case.py",
        "src/infrastructure/runtime/automation_scheduler.py",
        "src/infrastructure/runtime/automation_worker.py",
        "src/infrastructure/runtime/manager_case_control.py",
        "scripts/workers/run_automation_scheduler.py",
        "src/infrastructure/api/finance.py",
        "src/infrastructure/composition/config.py",
        "src/infrastructure/api/worker_main.py",
    ]
    targets = [
        target("STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"),
        target("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
        target("STOREOS_LIVE_ADMIN_DSN"),
        target("STOREOS_LIVE_APP_DSN"),
        target("DATABASE_URL"),
        target("KP_DATABASE_URL"),
    ]
    port_states = []
    for port in (5433, 5434, 3000, 3100, 8080, 8100):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                port_states.append(
                    {
                        "host": "127.0.0.1",
                        "port": port,
                        "tcp_accepting": True,
                        "protocol_not_verified": True,
                    }
                )
        except OSError:
            port_states.append({"host": "127.0.0.1", "port": port, "tcp_accepting": False})
    flags = {}
    for name in (
        "APP_ENV",
        "STORE_OS_LIVE_TESTS",
        "STOREOS_REQUIRE_PG",
        "E2E_MOCK",
        "QA_AGENT_LIVE",
        "MANAGER_CASES_READ",
        "MANAGER_CASES_WRITE",
    ):
        value = os.environ.get(name)
        flags[name] = (
            value
            if value
            in {None, "0", "1", "dev", "test", "prod", "development", "production", "true", "false"}
            else "SET_REDACTED"
        )
    data = {
        "schema_version": 1,
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "client_date": "2026-10-03",
        "client_timezone": "Asia/Seoul",
        "scope": "C01_Q01_baseline_only_no_product_or_db_mutation",
        "head": command(["git", "rev-parse", "HEAD"])["stdout"].decode().strip(),
        "branch": command(["git", "branch", "--show-current"])["stdout"].decode().strip(),
        "status_format": "git status --porcelain=v1 -z --untracked-files=all",
        "git_status_sha256": hashlib.sha256(raw).hexdigest(),
        "dirty_entries": entries,
        "tracked_diff_sha256": hashlib.sha256(diff["stdout"]).hexdigest()
        if diff["exit_code"] == 0
        else None,
        "source_sha256": {path: digest(ROOT / path) for path in paths},
        "source_migration_head": migrations[-1].name if migrations else None,
        "source_migration_count": len(migrations),
        "database_applied_schema_head": "not_queried_at_initial_snapshot",
        "env_files": {
            p: {"exists": (ROOT / p).exists(), "contents_read": False}
            for p in (".env", "web/.env.local", "e2e/.env")
        },
        "process_environment_flags": flags,
        "database_targets_sanitized": targets,
        "loopback_tcp_probe": port_states,
        "docker": docker_inventory(),
        "test_runs": [],
        "safety": {
            "dotenv_loaded": False,
            "database_reset": False,
            "migrations_applied": False,
            "seed_run": False,
            "hosted_contact": False,
            "container_env_read": False,
        },
        "limitations": [
            "Working tree is shared and may change after snapshot; "
            "this is not a clean release candidate.",
            "TCP accept does not prove PostgreSQL authentication/schema/checkpointer readiness.",
            "PLAN66 external holds and PLAN68 unimplemented paths are independent.",
        ],
    }
    (OUT / "baseline.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "head": data["head"],
                "dirty_entry_count": len(entries),
                "source_migration_head": data["source_migration_head"],
                "database_targets": targets,
                "ports": port_states,
                "docker": data["docker"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
