"""Explicit local image acceptance; normal suites never start Docker or call models."""

import json
import os
import re
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import pytest
from src.infrastructure.runtime.executable_digest import compute_executable_digest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("STOREOS_IMAGE_SMOKE") != "1", reason="explicit isolated Docker image smoke"
    ),
]
ROOT = Path(__file__).resolve().parents[2]


def docker(*args, check=True, timeout=120):
    result = subprocess.run(
        ["docker", *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout
    )
    if check:
        assert result.returncode == 0, (result.stdout + result.stderr)[-8000:]
    return result


@pytest.fixture
def image():
    image_id = os.environ.get("STOREOS_IMAGE_SMOKE_ID", "")
    assert re.fullmatch(r"sha256:[a-f0-9]{64}", image_id), "supply an immutable local image ID"
    return image_id


def test_runtime_stdlib_abi_and_executable_bundle(image):
    script = """
import json,os,sqlite3,ssl,sys
from pathlib import Path
from src.infrastructure.runtime.executable_digest import (
 compute_executable_digest,EXECUTABLE_BUNDLE_FILES
)
assert os.getuid()==65532
assert sqlite3.connect(':memory:').execute('SELECT 1').fetchone()==(1,)
assert all((Path('/app')/p).is_file() for p in EXECUTABLE_BUNDLE_FILES)
print(json.dumps({'python':sys.version.split()[0],'sqlite':sqlite3.sqlite_version,
 'openssl':ssl.OPENSSL_VERSION,'uid':os.getuid(),'digest':compute_executable_digest('/app')}))
"""
    result = docker(
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--label",
        "codex.task=plan76-image-live-20261105",
        "--entrypoint",
        "python",
        image,
        "-c",
        script,
    )
    observed = json.loads(result.stdout)
    assert observed["digest"] == compute_executable_digest(ROOT)
    print(json.dumps({"image_stdlib_and_bundle": observed}))


def test_default_api_health_and_dispatcher_off(image):
    name = "storeos-p76-image-" + uuid4().hex[:12]
    label = "plan76-image-live-20261105"
    env = {
        "APP_ENV": "dev",
        "PYTHONUTF8": "1",
        "STOREOS_TRACE_SINK": "none",
        "AGENT_REMOTE_EXECUTION": "false",
        "AGENT_REMOTE_PORTS": "false",
        "AGENT_REMOTE_DISPATCH": "false",
        "AGENT_REMOTE_STORE": "false",
        "LANGSMITH_TRACING": "false",
        "LANGSMITH_TRACING_V2": "false",
        "LANGCHAIN_TRACING": "false",
        "LANGCHAIN_TRACING_V2": "false",
        "HTTP_PROXY": "",
        "HTTPS_PROXY": "",
        "ALL_PROXY": "",
        "NO_PROXY": "",
    }
    args = [
        "run",
        "-d",
        "--name",
        name,
        "--label",
        "codex.task=" + label,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "256",
        "--memory",
        "1g",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=128m,uid=65532,gid=65532",
        "--tmpfs",
        "/app/tmp:rw,nosuid,nodev,size=128m,uid=65532,gid=65532",
    ]
    for key, value in env.items():
        args.extend(["-e", key + "=" + value])
    docker(*args, image)
    probe = """
import json,urllib.request,urllib.error
out={}
for path in ('healthz','readyz'):
 try:
  response=urllib.request.urlopen('http://127.0.0.1:8080/'+path,timeout=3)
 except urllib.error.HTTPError as exc: response=exc
 out[path]={'status':response.status,'body':response.read().decode()[:4000]}
print(json.dumps(out))
"""
    try:
        deadline = time.monotonic() + 75
        while True:
            state = json.loads(docker("inspect", "--format", "{{json .State}}", name).stdout)
            assert state["Running"], docker("logs", name).stdout + docker("logs", name).stderr
            result = docker("exec", name, "python", "-c", probe, check=False)
            if result.returncode == 0 and state.get("Health", {}).get("Status") == "healthy":
                break
            assert time.monotonic() < deadline, result.stderr
            time.sleep(1)
        observed = json.loads(result.stdout)
        assert observed["healthz"]["status"] == 200
        off = docker("exec", name, "python", "scripts/workers/run_agent_dispatcher.py", check=False)
        assert off.returncode == 2, off.stdout + off.stderr
        network = docker("inspect", "--format", "{{.HostConfig.NetworkMode}}", name).stdout.strip()
        assert network == "none"
        print(
            json.dumps(
                {
                    "api_http": observed,
                    "docker_health": "healthy",
                    "network": network,
                    "dispatcher_off_exit": off.returncode,
                }
            )
        )
    finally:
        owner = docker(
            "inspect", "--format", '{{index .Config.Labels "codex.task"}}', name
        ).stdout.strip()
        assert owner == label
        docker("rm", "-f", name)
