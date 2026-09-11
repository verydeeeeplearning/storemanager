"""PLAN_66 OBS-03/04 standalone smoke command contracts."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripts.checks import smoke_langfuse_delivery as smoke

ROOT = Path(__file__).resolve().parents[3]
RUNBOOK = ROOT / "docs/operations/LANGFUSE_SELFHOST_OBSERVABILITY_RUNBOOK.md"


def _set_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv(
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "http://localhost:3001/api/public/otel/v1/traces",
    )
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-should-not-print")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-should-not-print")
    monkeypatch.setenv("LANGFUSE_SMOKE_TENANT_REF", "synthetic-only")
    monkeypatch.setenv("LANGFUSE_SMOKE_INDEX_WAIT_S", "0")
    monkeypatch.setenv("LANGFUSE_SMOKE_POLL_INTERVAL_S", "0")


def test_query_endpoint_stays_on_the_same_self_host_origin() -> None:
    assert (
        smoke._query_endpoint("https://langfuse.internal.example/api/public/otel/v1/traces")
        == "https://langfuse.internal.example/api/public/traces"
    )


def test_configured_v4_query_endpoint_is_explicit_and_not_silently_guessed(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv(
        "LANGFUSE_QUERY_ENDPOINT", "https://langfuse.internal/api/public/v2/observations"
    )
    assert (
        smoke._configured_query_endpoint("https://langfuse.internal/api/public/otel/v1/traces")
        == "https://langfuse.internal/api/public/v2/observations"
    )


def test_runbook_records_external_boundary_and_redacted_evidence_contract() -> None:
    text = RUNBOOK.read_text(encoding="utf-8")
    assert "OBS-03" in text and "OBS-04" in text
    assert "accepted" in text and "received" in text and "query_verified" in text
    assert "LANGFUSE_SECRET_KEY" in text
    assert "Langfuse Cloud" in text
    assert "외부 검증 대기" in text
    assert "trace_ref" in text and "tenant_ref_hash" in text
    assert "Authorization header" in text


def test_smoke_returns_failure_when_only_http_acceptance_is_available(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    _set_env(monkeypatch)

    class _Probe:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def run(self, *, tenant_ref: str) -> SimpleNamespace:
            assert tenant_ref == "synthetic-only"
            return SimpleNamespace(
                success=False,
                redacted=lambda **_kwargs: {
                    "schema_version": 1,
                    "kind": "langfuse_delivery_evidence",
                    "state": "failed",
                    "success": False,
                    "accepted": True,
                    "received": False,
                    "query_verified": False,
                    "failure_code": "index_lag",
                },
            )

    monkeypatch.setattr(smoke, "LangfuseDeliveryProbe", _Probe)
    assert smoke.main() == 1
    captured = capsys.readouterr().out
    output = json.loads(captured)
    assert output["accepted"] is True
    assert output["success"] is False
    assert "pk-should-not-print" not in captured


def test_smoke_returns_zero_only_for_query_verified_result(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    _set_env(monkeypatch)

    class _Probe:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def run(self, *, tenant_ref: str) -> SimpleNamespace:
            assert tenant_ref == "synthetic-only"
            return SimpleNamespace(
                success=True,
                redacted=lambda **_kwargs: {
                    "schema_version": 1,
                    "kind": "langfuse_delivery_evidence",
                    "state": "query_verified",
                    "success": True,
                    "accepted": True,
                    "received": True,
                    "query_verified": True,
                },
            )

    monkeypatch.setattr(smoke, "LangfuseDeliveryProbe", _Probe)
    assert smoke.main() == 0
    output = json.loads(capsys.readouterr().out)
    assert output["state"] == "query_verified"
    assert output["success"] is True


def test_missing_configuration_is_a_redacted_failure(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    for name in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_SMOKE_TENANT_REF",
    ):
        monkeypatch.delenv(name, raising=False)

    assert smoke.main() == 1
    output = json.loads(capsys.readouterr().out)
    assert output == {
        "accepted": False,
        "failure_code": "configuration_error",
        "kind": "langfuse_delivery_evidence",
        "query_verified": False,
        "received": False,
        "schema_version": 1,
        "state": "failed",
        "success": False,
    }


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_smoke_rejects_nonfinite_timing_env(monkeypatch, value: str) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("LANGFUSE_SMOKE_INDEX_WAIT_S", value)
    with pytest.raises(ValueError):
        smoke._float_env("LANGFUSE_SMOKE_INDEX_WAIT_S", 15.0)
