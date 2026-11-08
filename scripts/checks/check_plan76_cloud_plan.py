"""Offline staging plan/cost review. Never contacts or creates Cloud resources."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "deploy/langsmith/staging-plan.json"


def assess(plan: dict[str, Any]) -> dict[str, Any]:
    gcp, cloud, controls, rates = (plan[name] for name in ("gcp", "langsmith", "controls", "rates"))
    if plan["environment"] != "staging" or gcp["region"] != "asia-northeast3":
        raise ValueError("only the proposed Seoul staging environment is reviewed")
    if cloud["region"] != "apac" or cloud["deployment_type"] != "dedicated":
        raise ValueError("staging must retain the approved APAC Dedicated architecture")
    if gcp["legacy_cloud_run_web_included"] or not controls["synthetic_only"]:
        raise ValueError("retired web or real business data is outside this trial")
    secrets = plan["secret_env_names"]
    if "STOREOS_SERVICE_DSN" in secrets["api"] or "DEEPSEEK_API_KEY" in secrets["dispatcher"]:
        raise ValueError("public API and dispatcher credentials must remain separate")
    if "STOREOS_WORKSPACE_PROVISIONING_DSN" not in secrets["api"]:
        raise ValueError("public signup requires its dedicated database credential")
    if "STOREOS_WORKSPACE_PROVISIONING_DSN" in secrets["dispatcher"]:
        raise ValueError("signup credential must not be assigned to the dispatcher")
    if set(cloud["graphs_declared"]) != {"manager", "patrol", "concierge", "dossier", "replay"}:
        raise ValueError("the partial trial must not reduce the five-graph product scope")
    if gcp["api_max_instances"] != 1 or gcp["api_min_instances"] != 0:
        raise ValueError("trial API scaling differs from the reviewed cost envelope")
    if controls["external_payments_and_messages"]:
        raise ValueError("external payments and messages are outside synthetic acceptance")
    hours = Decimal(str(controls["trial_hours"]))
    if not 0 < hours <= 2:
        raise ValueError("the initial cost scenario is limited to two hours")

    def number(key: str) -> Decimal:
        return Decimal(str(rates[key]))

    sql = gcp["sql_cpu"] * number("cloud_sql_cpu_hour") + Decimal(gcp["sql_memory_gib"]) * number(
        "cloud_sql_memory_gib_hour"
    )
    sql += gcp["sql_disk_gib"] * number("cloud_sql_ssd_gib_hour")
    sql += gcp["backup_used_gib_assumption"] * number("cloud_sql_backup_gib_hour")
    api_second = gcp["api_cpu"] * number("cloud_run_request_cpu_per_second") + gcp[
        "api_memory_gib"
    ] * number("cloud_run_request_memory_gib_second")
    worker_second = gcp["dispatcher_cpu"] * number("cloud_run_job_cpu_per_second") + gcp[
        "dispatcher_memory_gib"
    ] * number("cloud_run_job_memory_gib_second")
    registry_hour = gcp["artifact_storage_gib_assumption"] * number("artifact_storage_gib_hour")
    trial = {
        "agent": hours * number("langsmith_dedicated_small_hour"),
        "state_db_and_storage": hours * sql,
        "api_full_active_window": hours * 3600 * api_second,
        "dispatcher": gcp["dispatcher_max_passes"]
        * gcp["dispatcher_timeout_seconds"]
        * worker_second,
        "artifact_storage": hours * registry_hour,
        "other_allowance": number("trial_other_allowance_usd"),
    }
    month = Decimal(str(rates["monthly_hours_assumption"]))
    monthly = {
        "agent": month * number("langsmith_dedicated_small_hour"),
        "state_db_and_storage": month * sql,
        "api_assumed_active": Decimal(rates["monthly_api_active_hours_assumption"])
        * 3600
        * api_second,
        "dispatcher_assumed_active": Decimal(rates["monthly_dispatcher_active_hours_assumption"])
        * 3600
        * worker_second,
        "artifact_storage": month * registry_hour,
        "other_allowance": number("monthly_other_allowance_usd"),
    }
    blockers = []
    for key in ("project_id", "billing_account_id"):
        if not gcp.get(key):
            blockers.append("gcp." + key)
    for key in (
        "gcp_contact_approved",
        "cloud_resource_creation_approved",
        "cloud_budget_approval_ref",
        "staging_terraform_root_implemented",
        "auth_project_configured",
        "migration_and_runtime_adapters_qualified",
    ):
        if not controls.get(key):
            blockers.append("controls." + key)
    return {
        "configuration_valid": True,
        "network_calls": 0,
        "ready_to_provision": not blockers,
        "provisioning_blockers": blockers,
        "cloud_acceptance_complete": False,
        "acceptance_connections_missing": [
            key
            for key, value in {
                "seoul_api_origin": gcp.get("api_origin"),
                "dedicated_deployment_id": cloud.get("deployment_id"),
            }.items()
            if not value
        ],
        "trial_usd": {key: str(value) for key, value in trial.items()},
        "trial_total_usd": str(sum(trial.values())),
        "monthly_usd": {key: str(value) for key, value in monthly.items()},
        "monthly_total_usd": str(sum(monthly.values())),
        "boundary": (
            "Scenario, not a quote or hard billing cap. No credits assumed; "
            "FX/tax/model calls/Vercel/KP VM excluded. "
            "Other allowances are not confirmed SKU prices."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT)
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args()
    report = assess(json.loads(args.plan.read_text("utf-8")))
    print(json.dumps(report, indent=2))
    return 2 if args.require_ready and not report["ready_to_provision"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
