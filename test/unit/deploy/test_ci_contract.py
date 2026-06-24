from src.infrastructure.deploy.contracts import (
    DeployGate,
    deploy_allowed,
    discord_is_notify_only,
    webhook_secret_env_only,
)


def test_gate_failure_blocks_deploy():
    assert deploy_allowed(
        DeployGate(
            readiness_green=True,
            security_green=True,
            manifest_release_allowed=True,
            smoke_readyz_green=True,
        )
    )
    assert not deploy_allowed(
        DeployGate(
            readiness_green=True,
            security_green=False,
            manifest_release_allowed=True,
            smoke_readyz_green=True,
        )
    )


def test_discord_is_notify_only():
    assert discord_is_notify_only(["notify"])
    assert not discord_is_notify_only(["notify", "deploy"])


def test_webhook_secret_env_only():
    assert webhook_secret_env_only(
        ["DISCORD_WEBHOOK_SECRET"],
        {"APP_ENV": "prod"},
    )
    assert not webhook_secret_env_only(
        ["DISCORD_WEBHOOK_SECRET"],
        {"DISCORD_WEBHOOK_SECRET": "do-not-store"},
    )
