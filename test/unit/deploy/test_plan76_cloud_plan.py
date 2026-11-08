import json
from decimal import Decimal

import pytest
from scripts.checks.check_plan76_cloud_plan import DEFAULT, assess


@pytest.fixture
def plan():
    return json.loads(DEFAULT.read_text("utf-8"))


def test_plan_is_valid_but_does_not_claim_approved_provisioning(plan):
    result = assess(plan)
    assert result["configuration_valid"] and result["network_calls"] == 0
    assert not result["ready_to_provision"] and not result["cloud_acceptance_complete"]
    assert "gcp.billing_account_id" in result["provisioning_blockers"]


def test_public_api_signup_has_its_own_non_admin_database_credential(plan):
    assert "STOREOS_WORKSPACE_PROVISIONING_DSN" in plan["secret_env_names"]["api"]
    assert "STOREOS_SERVICE_DSN" not in plan["secret_env_names"]["api"]


def test_signup_credential_does_not_reach_the_dispatcher(plan):
    plan["secret_env_names"]["dispatcher"].append("STOREOS_WORKSPACE_PROVISIONING_DSN")
    with pytest.raises(ValueError, match="dispatcher"):
        assess(plan)


def test_two_hour_trial_does_not_hide_the_monthly_dedicated_charge(plan):
    result = assess(plan)
    assert Decimal(result["trial_usd"]["agent"]) == Decimal("0.5335") * 2
    assert Decimal(result["monthly_usd"]["agent"]) == Decimal("0.5335") * 720
    assert Decimal(result["trial_total_usd"]) < Decimal("5.00")


@pytest.mark.parametrize(
    "violation", ["region", "public-dsn", "worker-model-key", "legacy-web", "graph-scope"]
)
def test_unreviewed_placement_or_privileges_are_rejected(plan, violation):
    if violation == "region":
        plan["gcp"]["region"] = "us-central1"
    elif violation == "public-dsn":
        plan["secret_env_names"]["api"].append("STOREOS_SERVICE_DSN")
    elif violation == "worker-model-key":
        plan["secret_env_names"]["dispatcher"].append("DEEPSEEK_API_KEY")
    elif violation == "legacy-web":
        plan["gcp"]["legacy_cloud_run_web_included"] = True
    else:
        plan["langsmith"]["graphs_declared"].remove("replay")
    with pytest.raises(ValueError):
        assess(plan)
