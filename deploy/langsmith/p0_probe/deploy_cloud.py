"""Create only the approved free APAC probe using the installed upstream CLI.

Credentials enter through the process environment. No environment file is read or
written; the upload directory contains only an allowlist of synthetic probe files.
"""

import argparse
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx

API = "https://apac.api.smith.langchain.com"
CONTROL = "https://apac.api.host.langchain.com"
NAME = "storeos-plan76-p0-probe"
WORKSPACE = "9685d878-dcaf-4455-807d-bd09de628e66"
UPLOAD_FILES = ("auth.py", "probe_graph.py", "langgraph.json", "requirements.txt")
SECRET_NAMES = ("P0_PROBE_TENANT_TOKENS", "LANGGRAPH_AES_KEY")


def check_free_capacity(
    *, tier: str, free_limit: int, free_used: int, traces_used: int, zero_enabled: bool
) -> dict[str, Any]:
    counts = (free_limit, free_used, traces_used)
    if any(type(value) is not int or value < 0 for value in counts):
        raise ValueError("invalid capacity response")
    if not tier.startswith("plus") or zero_enabled is not True:
        raise ValueError("approved Plus Serverless configuration is unavailable")
    if free_limit <= free_used or traces_used > 9900:
        raise ValueError("approved free deployment or trace capacity is unavailable")
    return {
        "deployment_type": "dev_free_zero",
        "free_limit": free_limit,
        "free_used": free_used,
        "traces_used": traces_used,
        "included_trace_limit": 10000,
    }


def preflight(key: str) -> dict[str, Any]:
    with httpx.Client(headers={"X-Api-Key": key, "X-Tenant-ID": WORKSPACE}, timeout=30) as client:
        billing = client.get(API + "/api/v1/orgs/current/billing")
        billing.raise_for_status()
        bill = billing.json()
        free = client.get(CONTROL + "/v2/deployments/free-count")
        free.raise_for_status()
        usage = client.get(
            API + "/api/v1/orgs/current/billing/granular-usage",
            params={
                "start_time": bill["current_plan"]["started_on"],
                "end_time": datetime.now(UTC).isoformat(),
                "kind": "traces",
            },
        )
        usage.raise_for_status()
        rows = usage.json()["usage"]
        capacity = check_free_capacity(
            tier=bill["tier"],
            free_limit=bill["config"]["max_free_langgraph_cloud_deployments"],
            free_used=free.json()["count"],
            traces_used=sum(row["traces"] for row in rows),
            zero_enabled=bill["config"]["dev_zero_deployments_enabled"],
        )
        return {
            "checked_at": datetime.now(UTC).isoformat(),
            "workspace_id": WORKSPACE,
            "tier": bill["tier"],
            "region_endpoint": API,
            "billing_period_end": bill["end_of_billing_period"],
            **capacity,
        }


def safe_deployment(value: dict[str, Any]) -> dict[str, Any]:
    result = {
        name: value.get(name)
        for name in (
            "id",
            "name",
            "tenant_id",
            "status",
            "url",
            "deployment_tier",
            "compute_tier",
            "database_tier",
            "latest_revision_id",
            "active_revision_id",
            "tracer_session_id",
            "created_at",
            "updated_at",
        )
    }
    result["deployment_type"] = value.get("source_config", {}).get("deployment_type")
    return result


def deploy(stage: Path, evidence: Path) -> int:
    from click.testing import CliRunner
    from langgraph_cli import deploy as upstream
    from langgraph_cli.cli import cli
    from langgraph_cli.host_backend import HostBackendClient

    if version("langgraph-cli") != "0.4.40":
        raise ValueError("use the verified isolated CLI 0.4.40 environment")
    key = os.environ["LANGSMITH_API_KEY"].strip()
    if not key:
        raise ValueError("API key is required")
    if evidence.exists():
        raise FileExistsError("use a new evidence directory for this attempt")
    evidence.mkdir(parents=True)
    state = preflight(key)
    (evidence / "preflight.json").write_text(json.dumps(state, indent=2), encoding="utf-8")
    backend = HostBackendClient(CONTROL, key, tenant_id=WORKSPACE)
    if backend.list_deployments(name=NAME):
        raise ValueError(
            "the named deployment already exists; inspect it instead of creating again"
        )
    secret_vars = {name: os.environ[name] for name in SECRET_NAMES}
    if not secret_vars["P0_PROBE_TENANT_TOKENS"] or len(secret_vars["LANGGRAPH_AES_KEY"]) != 32:
        raise ValueError("two trial credentials and an AES key are required")
    if stage.exists():
        raise FileExistsError("the upload stage must be new")
    stage.mkdir(parents=True)
    source = Path(__file__).resolve().parent
    for name in UPLOAD_FILES:
        shutil.copyfile(source / name, stage / name)
    # The staged config never contains env values. Only these four files are uploaded.
    secrets_to_hide = [
        key,
        *secret_vars.values(),
        *json.loads(secret_vars["P0_PROBE_TENANT_TOKENS"]),
    ]
    for path in stage.iterdir():
        content = path.read_text(encoding="utf-8")
        if any(secret and secret in content for secret in secrets_to_hide):
            raise ValueError("a credential was found in the upload stage")
    original_create = HostBackendClient.create_deployment

    def free_create(client: Any, **kwargs: Any) -> dict[str, Any]:
        fresh = preflight(key)
        if kwargs.get("name") != NAME or kwargs.get("source") != "internal_source":
            raise ValueError("only the approved synthetic source deployment may be created")
        kwargs["source_config"] = {"deployment_type": "dev_free_zero"}
        result = original_create(client, **kwargs)
        receipt = safe_deployment(result)
        (evidence / "created.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        (evidence / "capacity-at-create.json").write_text(
            json.dumps(fresh, indent=2), encoding="utf-8"
        )
        if receipt["deployment_type"] != "dev_free_zero":
            raise RuntimeError("the created deployment is not the approved free Serverless type")
        if receipt["deployment_tier"] not in (None, "SERVERLESS_S"):
            raise RuntimeError("the created deployment is not Small")
        return result

    arguments = [
        "deploy",
        "--name",
        NAME,
        "--config",
        str(stage / "langgraph.json"),
        "--deployment-type",
        "serverless",
        "--remote",
        "--no-input",
        "--no-wait",
    ]
    with (
        patch.object(upstream, "_parse_env_from_config", return_value=secret_vars),
        patch.object(HostBackendClient, "create_deployment", free_create),
    ):
        outcome = CliRunner().invoke(cli, arguments, catch_exceptions=True)
    safe_output = outcome.output
    for secret in secrets_to_hide:
        if secret:
            safe_output = safe_output.replace(secret, "[redacted]")
    (evidence / "cli.log").write_text(safe_output, encoding="utf-8")
    print(safe_output)
    if outcome.exception and outcome.exit_code:
        print("Deployment attempt failed: " + type(outcome.exception).__name__)
    return outcome.exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    try:
        return deploy(args.stage.resolve(), args.evidence.resolve())
    except Exception as error:
        print("P0 deployment stopped: " + type(error).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
