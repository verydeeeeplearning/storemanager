from datetime import UTC, datetime, timedelta

import pytest
from scripts.db import migrate_storeos as migrations
from src.infrastructure.deployment_scope import deployment_scope


def trial_env():
    return {
        "STOREOS_DEPLOYMENT_SCOPE": "nonlabor-cloud-trial",
        "STOREOS_TRIAL_EXPIRES_AT": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    }


def test_full_scope_remains_the_default():
    assert deployment_scope({}) == "full"


def test_unknown_scope_never_relaxes_the_full_deployment():
    with pytest.raises(RuntimeError):
        deployment_scope({"STOREOS_DEPLOYMENT_SCOPE": "skip-review"})


@pytest.mark.parametrize(
    "flag",
    [
        "F04_PAYROLL_CLOSE_READ",
        "F03_SCHEDULE_CYCLES",
        "AGENT_REMOTE_EXECUTION",
        "AGENT_REMOTE_PORTS",
        "AGENT_REMOTE_DISPATCH",
    ],
)
def test_trial_cannot_open_labor_or_business_execution(flag):
    with pytest.raises(RuntimeError):
        deployment_scope(trial_env() | {flag: "true"})


def test_trial_must_have_a_current_bounded_deadline():
    for expiry in (
        "",
        "invalid",
        datetime.now(UTC).isoformat(),
        (datetime.now(UTC) + timedelta(days=2)).isoformat(),
    ):
        with pytest.raises(RuntimeError):
            deployment_scope(trial_env() | {"STOREOS_TRIAL_EXPIRES_AT": expiry})


def test_nonlabor_migration_installs_schema_without_claiming_review(monkeypatch):
    calls = []
    monkeypatch.setattr(migrations, "provision_production_app_role", lambda *_: calls.append("app"))
    monkeypatch.setattr(
        migrations, "provision_production_workspace_role", lambda *_: calls.append("signup")
    )
    monkeypatch.setattr(migrations, "apply_migrations", lambda *_: (["0388.sql"], []))
    monkeypatch.setattr(
        migrations,
        "load_reviewed_lab01_bundle",
        lambda **_: pytest.fail("labor review must not be fabricated"),
    )
    env = trial_env() | {
        "APP_ENV": "prod",
        "STOREOS_PRODUCTION_MIGRATIONS": "1",
        "STOREOS_MIGRATION_DSN": "postgresql://admin/db",
        "STOREOS_APP_DSN": "user=app password=StrongAppRuntime-2026!Key",
        "STOREOS_WORKSPACE_PROVISIONING_DSN": (
            "user=workspace_bootstrap password=StrongBootstrapRuntime-2026!Key"
        ),
    }
    assert migrations.run_migrations(env) == (["0388.sql"], [])
    assert calls == ["app", "signup"]


def test_component_api_cannot_expose_labor_payments_or_agent_execution(monkeypatch):
    from fastapi.testclient import TestClient
    from src.infrastructure.api.cloud_trial import create_cloud_trial_app

    values = trial_env() | {
        "APP_ENV": "prod",
        "DATABASE_URL": "postgresql://app:synthetic@127.0.0.1:9/test",
        "STOREOS_WORKSPACE_PROVISIONING_DSN": (
            "postgresql://workspace_bootstrap:synthetic@127.0.0.1:9/test"
        ),
        "STOREOS_PHONE_HASH_PEPPER": "synthetic-phone-pepper-2026",
        "STOREOS_AGENT_INTERNAL_TOKEN": "synthetic-internal-token-at-least-32-characters",
        "STOREOS_TRACE_SINK": "none",
        "IDENTITY_PLATFORM_PROJECT_ID": "synthetic-trial",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    with TestClient(create_cloud_trial_app()) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 401
        for path in (
            "/v1/labor/payslips",
            "/v1/attendance/sessions",
            "/v1/schedules",
            "/v1/billing/subscriptions/current",
            "/v1/agent-runtime/catalog",
            "/v1/manager/agent-executions",
            "/tick",
        ):
            assert client.post(path, json={}).status_code == 503
        result = client.get(
            "/v1/deployment-scope",
            headers={"Authorization": "Bearer " + values["STOREOS_AGENT_INTERNAL_TOKEN"]},
        ).json()
        assert result["labor_enabled"] is result["agent_execution_enabled"] is False
        assert result["full_application_qualified"] is False
