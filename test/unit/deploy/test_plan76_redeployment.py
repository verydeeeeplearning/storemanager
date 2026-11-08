import json

from scripts.checks import check_plan76_redeployment as checks


def test_no_unsigned_or_unconfigured_candidate_is_promoted():
    plan = json.loads(checks.DEFAULT.read_text("utf-8"))
    result = checks.preflight(plan, {})
    assert not result["configuration_ready_for_api_candidate"]
    assert "independent_lab01_signed_review" in result["blockers"]
    assert "current_image_runtime_artifact_manifest" in result["blockers"]
    assert result["network_calls"] == result["resource_creations"] == 0
    assert not result["live_cloud_acceptance_qualified"]
    assert result["review_target_sha256"]


def test_preflight_reports_names_without_echoing_credentials():
    plan = json.loads(checks.DEFAULT.read_text("utf-8"))
    credential = "do-not-echo-this-credential"
    result = checks.preflight(
        plan,
        {
            "STOREOS_WORKSPACE_PROVISIONING_DSN": credential,
            "LAB01_TRUSTED_REVIEWER_KEYS_JSON": credential,
            "RUNTIME_ARTIFACT_MANIFEST_JSON": credential,
            "SERVICE_VERSION": "test-version",
        },
    )
    assert credential not in json.dumps(result)
    assert not result["signup_dsn_identity_valid"]
    assert not result["runtime_manifest_matches_current_source"]
