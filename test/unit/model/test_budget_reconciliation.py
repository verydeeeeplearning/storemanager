from __future__ import annotations

from src.infrastructure.model.budget_reconciliation import (
    _safe_reason,
    _safe_usage,
    run_reservation_key,
)


def test_run_reservation_key_keeps_run_and_request_identity() -> None:
    assert run_reservation_key("run-1", "request-1") == "run-1:request-1"
    assert run_reservation_key("run-1", "request:1") != run_reservation_key("run", "1:request:1")


def test_queue_reason_is_bounded_and_control_free() -> None:
    reason = _safe_reason(" provider\n timeout\tfrom upstream " + ("x" * 500))
    assert len(reason) == 200
    assert reason == reason.strip()
    assert "\n" not in reason and "\t" not in reason
    assert _safe_reason("") == "reconciliation_unknown"


def test_queue_keeps_only_complete_scalar_usage_evidence() -> None:
    usage = {
        "input_tokens": 10,
        "output_tokens": 20,
        "model_name": "claude",
        "latency_ms": 30,
        "estimated_cost_krw": 40,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
        "untrusted_payload": {"prompt": "must not be copied"},
    }
    assert _safe_usage(usage) == {
        key: usage[key]
        for key in (
            "input_tokens",
            "output_tokens",
            "model_name",
            "latency_ms",
            "estimated_cost_krw",
            "usage_provenance",
            "usage_estimator_version",
        )
    }
    assert _safe_usage({**usage, "estimated_cost_krw": -1}) is None
    assert _safe_usage({**usage, "usage_provenance": ["measured"]}) is None
