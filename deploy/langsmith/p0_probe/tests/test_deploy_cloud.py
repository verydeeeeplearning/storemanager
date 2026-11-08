"""Financial and upload boundaries for the one approved synthetic deployment."""

import json
import sys
from types import SimpleNamespace

import pytest
from deploy_cloud import check_free_capacity, deploy, safe_deployment


def test_accepts_unused_free_slot_and_empty_trace_usage():
    assert (
        check_free_capacity(
            tier="plus_10_2026", free_limit=1, free_used=0, traces_used=0, zero_enabled=True
        )["deployment_type"]
        == "dev_free_zero"
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"tier": "developer"},
        {"free_limit": 0},
        {"free_used": 1},
        {"traces_used": 9901},
        {"traces_used": -1},
        {"zero_enabled": False},
        {"free_used": None},
    ],
)
def test_does_not_fall_back_to_a_paid_deployment(changes):
    values = dict(tier="plus_10_2026", free_limit=1, free_used=0, traces_used=0, zero_enabled=True)
    values.update(changes)
    with pytest.raises(ValueError):
        check_free_capacity(**values)


def test_deployment_receipt_excludes_secret_values():
    result = safe_deployment(
        {
            "id": "synthetic-id",
            "tenant_id": "synthetic-workspace",
            "source_config": {"deployment_type": "dev_free_zero"},
            "deployment_tier": "SERVERLESS_S",
            "secrets": [{"name": "secret-name", "value": "do-not-persist"}],
        }
    )
    assert result["deployment_type"] == "dev_free_zero"
    assert "secrets" not in result
    assert "do-not-persist" not in repr(result)


def test_upload_and_secret_boundaries_survive_the_upstream_cli(monkeypatch, tmp_path):
    """Exercise the adapter with an inert CLI: a paid request must become free-only."""
    import click.testing
    import deploy_cloud
    import langgraph_cli.deploy as upstream
    from langgraph_cli.host_backend import HostBackendClient

    secret_map = json.dumps(
        {"synthetic-token-a": "synthetic-a", "synthetic-token-b": "synthetic-b"}
    )
    values = {
        "LANGSMITH_API_KEY": "synthetic-local-api-key",
        "P0_PROBE_TENANT_TOKENS": secret_map,
        "LANGGRAPH_AES_KEY": "a" * 32,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(deploy_cloud, "version", lambda _: "0.4.40")
    monkeypatch.setattr(deploy_cloud, "preflight", lambda _: {"free_used": 0})
    monkeypatch.setattr(HostBackendClient, "list_deployments", lambda *args, **kwargs: [])
    requests = []

    def create(client, **kwargs):
        requests.append(kwargs)
        assert kwargs["source_config"] == {"deployment_type": "dev_free_zero"}
        return {
            "id": "synthetic-id",
            "deployment_tier": "SERVERLESS_S",
            "source_config": kwargs["source_config"],
            "secrets": kwargs["secrets"],
        }

    monkeypatch.setattr(HostBackendClient, "create_deployment", create)

    def invoke(runner, command, arguments, **kwargs):
        secrets = upstream._parse_env_from_config({}, tmp_path / "langgraph.json")
        assert set(secrets) == {"P0_PROBE_TENANT_TOKENS", "LANGGRAPH_AES_KEY"}
        HostBackendClient("https://example.com", "synthetic").create_deployment(
            name=deploy_cloud.NAME,
            source="internal_source",
            source_config={"deployment_type": "dev_zero"},
            source_revision_config={},
            secrets=[{"name": key, "value": value} for key, value in secrets.items()],
        )
        return SimpleNamespace(exit_code=0, exception=None, output=" ".join(values.values()))

    monkeypatch.setattr(click.testing.CliRunner, "invoke", invoke)
    stage, evidence = tmp_path / "stage", tmp_path / "evidence"
    assert deploy(stage, evidence) == 0
    assert len(requests) == 1
    assert {path.name for path in stage.iterdir()} == set(deploy_cloud.UPLOAD_FILES)
    for path in [*stage.iterdir(), *evidence.iterdir()]:
        text = path.read_text(encoding="utf-8")
        assert all(value not in text for value in values.values())


def test_existing_deployment_stops_before_upload(monkeypatch, tmp_path):
    import deploy_cloud
    from langgraph_cli.host_backend import HostBackendClient

    monkeypatch.setenv("LANGSMITH_API_KEY", "synthetic-local-api-key")
    monkeypatch.setattr(deploy_cloud, "version", lambda _: "0.4.40")
    monkeypatch.setattr(deploy_cloud, "preflight", lambda _: {"free_used": 0})
    monkeypatch.setattr(
        HostBackendClient, "list_deployments", lambda *args, **kwargs: [{"id": "existing"}]
    )
    stage = tmp_path / "stage"
    with pytest.raises(ValueError, match="already exists"):
        deploy(stage, tmp_path / "evidence")
    assert not stage.exists()


def test_capacity_reads_have_no_write_and_use_the_current_billing_period(monkeypatch):
    import deploy_cloud
    import httpx

    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.headers["X-Tenant-ID"] == deploy_cloud.WORKSPACE
        if request.url.path.endswith("/billing"):
            body = {
                "tier": "plus_10_2026",
                "end_of_billing_period": "2026-12-01",
                "current_plan": {"started_on": "2026-11-03T00:00:00Z"},
                "config": {
                    "max_free_langgraph_cloud_deployments": 1,
                    "dev_zero_deployments_enabled": True,
                },
            }
        elif request.url.path.endswith("free-count"):
            body = {"count": 0}
        else:
            assert request.url.params["start_time"] == "2026-11-03T00:00:00Z"
            assert request.url.params["kind"] == "traces"
            body = {"usage": [{"traces": 7}]}
        return httpx.Response(200, json=body)

    original = httpx.Client
    monkeypatch.setattr(
        deploy_cloud.httpx,
        "Client",
        lambda **kwargs: original(**kwargs, transport=httpx.MockTransport(respond)),
    )
    result = deploy_cloud.preflight("synthetic-api-key")
    assert result["traces_used"] == 7
    assert result["free_used"] == 0
    assert len(requests) == 3


def test_repeating_the_cli_cannot_reuse_evidence_or_expose_the_key(monkeypatch, tmp_path, capsys):
    import deploy_cloud

    monkeypatch.setenv("LANGSMITH_API_KEY", "synthetic-local-api-key")
    monkeypatch.setattr(deploy_cloud, "version", lambda _: "0.4.40")
    evidence = tmp_path / "existing-evidence"
    evidence.mkdir()
    stage = tmp_path / "stage"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "deploy_cloud.py",
            "--stage",
            str(stage),
            "--evidence",
            str(evidence),
        ],
    )
    monkeypatch.setattr(
        deploy_cloud, "preflight", lambda _: pytest.fail("must not call Cloud again")
    )
    assert deploy_cloud.main() == 1
    assert not stage.exists()
    output = capsys.readouterr().err
    assert "FileExistsError" in output
    assert "synthetic-local-api-key" not in output
