import importlib.util
import os
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("script", "args"),
    [
        ("put_secrets.py", ["put_secrets.py", "openai-api-key"]),
        ("provision_db_credentials.py", ["provision_db_credentials.py", "pre"]),
        ("seed_structural_config.py", None),
    ],
)
def test_missing_project_stops_before_any_cloud_call(monkeypatch, script, args) -> None:
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    path = Path("scripts/ops") / script
    spec = importlib.util.spec_from_file_location("operator_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def unexpected_call(*args, **kwargs):
        pytest.fail("A cloud command ran without an explicit project")

    monkeypatch.setattr(subprocess, "run", unexpected_call)
    with pytest.raises(SystemExit, match="GCP_PROJECT_ID"):
        module.main() if args is None else module.main(args)


def test_bootstrap_requires_an_explicit_project_before_cloud_access() -> None:
    bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    env = {key: value for key, value in os.environ.items() if key != "GCP_PROJECT_ID"}
    source = Path("deploy/gcp/bootstrap-production.sh").read_text(encoding="utf-8")
    result = subprocess.run(
        [str(bash) if bash.is_file() else "bash", "-s"],
        input=source.split("readonly REGION", 1)[0].encode(),
        capture_output=True,
        env=env,
        check=False,
        timeout=15,
    )
    assert result.returncode != 0
    assert b"GCP_PROJECT_ID" in result.stderr


@pytest.mark.parametrize(
    "script", ["put_secrets.py", "provision_db_credentials.py", "seed_structural_config.py"]
)
def test_cloud_commands_use_the_explicit_project(monkeypatch, script) -> None:
    monkeypatch.setenv("GCP_PROJECT_ID", "mypaiso-test-project")
    spec = importlib.util.spec_from_file_location(
        "operator_under_test", Path("scripts/ops") / script
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def capture_call(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "[]", "")

    monkeypatch.setattr(subprocess, "run", capture_call)
    if script == "provision_db_credentials.py":
        module.gcloud(["sql", "instances", "list"])
    else:
        module.has_version("example")
    assert len(calls) == 1
    assert "--project=mypaiso-test-project" in calls[0]
