"""Small PLAN_29 observability helpers.

The real OTLP exporter belongs in infrastructure. This module keeps the
domain contract testable: span vocabulary, model-path event order, OTLP attribute
projection, and pre-export payload redaction.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from src.domain.interfaces.ports import ModelUsage, ObservabilityEnvelope, TokenBudget
from src.domain.services.model_pricing import estimate_cost_krw

REQUIRED_SPAN_NAMES = (
    "agent.run",
    "agent.step",
    "privacy.policy_decision",
    "redaction.apply",
    "model.turn",
    "output.sanitize",
    "tool.call",
    "approval.gate",
    "driver.call",
    "outbox.dispatch",
    "eval.sample_decision",
    "eval.sample",
    "guardrail.block",
    "trace.persist",
)

MODEL_TRACE_EVENT_ORDER = (
    "privacy.policy_decision",
    "redaction.apply",
    "model.turn",
    "output.sanitize",
    "eval.sample_decision",
    "trace.persist",
)

ALLOWED_REDACTION_POLICY_REFS = {
    "redact-none-metadata-v1",
    "redact-contact-v1",
    "redact-staff-v1",
    "redact-image-ref-v1",
    "redact-customer-v1",
    "redact-business-v1",
    "redact-tax-v1",
    "redact-secret-v1",
}

TRACE_POLICY_PAYLOAD_MODE = {
    "trace-telemetry-v1": "none",
    "trace-redacted-v1": "redacted",
    "trace-debug-v1": "redacted",
    "trace-metadata-only-v1": "none",
    "trace-off-v1": "off",
}
METRIC_DIMENSION_KEYS = (
    "run_id",
    "tenant_id",
    "model",
    "tool",
    "prompt",
    "agent",
    "feature",
)
METRIC_FAMILY_DIMENSIONS = {
    "latency": ("tenant_id", "feature", "model", "tool", "prompt", "agent"),
    "reliability": ("tenant_id", "feature", "model", "tool", "prompt", "agent"),
    "cost": ("run_id", "tenant_id", "feature", "model"),
    "quality": ("tenant_id", "feature", "model", "prompt", "agent"),
}
SLO_REQUIRED_METRICS = (
    "ttft_ms",
    "error_rate",
    "degraded_mode_rate",
    "total_cost_krw",
    "success_rate",
    "hallucination_rate",
)
SLO_MINIMUM_METRICS = frozenset({"success_rate"})
PAYLOAD_REF_ONLY_CLASSES = {"confidential", "restricted"}
_SENSITIVE_KEY_PARTS = (
    "address",
    "api_key",
    "credential",
    "email",
    "oauth",
    "password",
    "phone",
    "secret",
    "signed_url",
    "ssn",
    "token",
)
_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]+\b"),
    re.compile(r"\b\d{6}-[1-4]\d{6}\b"),
    re.compile(r"\b\d{2,3}-\d{3,4}-\d{4}\b"),
)


def has_model_trace_event_order(event_names: Sequence[str]) -> bool:
    """Return whether PLAN_29's required model path events appear in order."""
    remaining = iter(event_names)
    return all(required in remaining for required in MODEL_TRACE_EVENT_ORDER)


#: Langfuse가 **읽어서 매핑하는** 속성 이름(공식 docs, context7 확인 2026-08-15).
#: 이 이름이어야 세션 묶기가 동작한다 — 다른 이름이면 generic metadata로만 남는다.
LANGFUSE_SESSION_ID_ATTR = "langfuse.session.id"

#: 우리 필드는 **우리 네임스페이스**로 낸다. 벤더 이름을 접두사로 쓰면(예전 `langsmith.*`)
#: 싱크를 바꿀 때마다 이름이 거짓말이 된다 — 실제로 그렇게 됐다(PLAN_46, 2026-08-15).
STOREOS_ATTR_PREFIX = "storeos."


def to_langfuse_otlp_attributes(envelope: ObservabilityEnvelope) -> dict[str, str]:
    """Project the stable envelope onto the PLAN_29 OTLP attribute namespace.

    ## 필드 집합은 넓히지 않는다

    싱크를 LangSmith(hosted)에서 self-host Langfuse로 옮기면서 **이름만** 바꿨다.
    나가는 정보는 이전과 동일하다 — 싱크 교체가 내보내는 정보를 넓히는 구실이 되면 안 된다.

    특히 `actor_id`·`actor_role`은 여기서도 나가지 않는다. Langfuse는 `langfuse.user.id`를
    읽지만 **우리는 주지 않는다** — 사람 식별자를 관측 도구의 1급 검색 필드로 만드는 것은
    별도의 프라이버시 결정이고, 이 함수가 대신 내릴 결정이 아니다.

    ## 매핑 필드가 하나 있는 이유

    `langfuse.session.id`만 sink 규약 이름을 쓴다. 없으면 Langfuse가 세션을 묶지 못한다
    (실측: `sessionId: null`). 값은 **이전에도 나가던 `session_id` 그대로**다.
    """
    attrs = {
        LANGFUSE_SESSION_ID_ATTR: envelope.session_id,
        "storeos.span.kind": envelope.span_kind,
        "storeos.trace_id": envelope.trace_id,
        "storeos.span_id": envelope.span_id,
        "storeos.run_id": envelope.run_id,
        "storeos.event_seq": str(envelope.event_seq),
        "storeos.event_name": envelope.event_name,
        "storeos.tenant_id": envelope.tenant_id,
        "storeos.capability": envelope.capability,
        "storeos.graph_version": envelope.graph_version,
        "storeos.prompt_version": envelope.prompt_version,
        "storeos.agent_version": envelope.agent_version,
        "storeos.tool_registry_version": envelope.tool_registry_version,
        "storeos.model_policy_version": envelope.model_policy_version,
        "storeos.data_class": envelope.data_class,
        "storeos.retention_class": envelope.retention_class,
        "storeos.policy_snapshot_hash": envelope.policy_snapshot_hash,
        "storeos.redaction_policy_ref": envelope.redaction_policy_ref,
        "storeos.trace_policy_ref": envelope.trace_policy_ref,
    }
    if envelope.parent_span_id is not None:
        attrs["storeos.parent_span_id"] = envelope.parent_span_id
    if envelope.traceparent is not None:
        attrs["storeos.traceparent"] = envelope.traceparent
    if envelope.store_id is not None:
        attrs["storeos.store_id"] = envelope.store_id
    if envelope.model_name is not None:
        attrs["storeos.model_name"] = envelope.model_name
    if envelope.payload_ref is not None:
        attrs["storeos.payload_ref"] = envelope.payload_ref
    if envelope.payload_ref_acl is not None:
        attrs["storeos.payload_ref_acl"] = envelope.payload_ref_acl
    return attrs


def build_metric_dimensions(
    envelope: ObservabilityEnvelope,
    *,
    tool_name: str | None = None,
    feature: str | None = None,
) -> dict[str, str]:
    """Return PLAN_29's stable metric labels without exporter coupling."""
    return {
        "run_id": envelope.run_id,
        "tenant_id": envelope.tenant_id,
        "model": envelope.model_name or "none",
        "tool": tool_name or "none",
        "prompt": envelope.prompt_version,
        "agent": envelope.agent_version,
        "feature": feature or envelope.capability,
    }


def build_cost_budget_evidence(
    budget: TokenBudget,
    usage_by_run: Mapping[str, ModelUsage],
    *,
    envelopes_by_run: Mapping[str, ObservabilityEnvelope],
    cost_estimator: Callable[[str, int, int], int] = estimate_cost_krw,
) -> dict[str, Any]:
    """Aggregate parent/child model usage into cost-readiness evidence."""
    missing_envelopes = tuple(run_id for run_id in usage_by_run if run_id not in envelopes_by_run)
    if missing_envelopes:
        raise ValueError("missing observability envelope for cost run")

    total_input = sum(int(usage["input_tokens"]) for usage in usage_by_run.values())
    total_output = sum(int(usage["output_tokens"]) for usage in usage_by_run.values())
    model_by_run = {
        run_id: usage["model_name"] or envelopes_by_run[run_id].model_name or "none"
        for run_id, usage in usage_by_run.items()
    }
    model_token_totals: dict[str, dict[str, int]] = {}
    for run_id, usage in usage_by_run.items():
        model = model_by_run[run_id]
        bucket = model_token_totals.setdefault(model, {"input_tokens": 0, "output_tokens": 0})
        bucket["input_tokens"] += int(usage["input_tokens"])
        bucket["output_tokens"] += int(usage["output_tokens"])
    by_model_rows: list[dict[str, int | str]] = []
    total_cost = 0
    for model, totals in sorted(model_token_totals.items()):
        model_cost = cost_estimator(model, totals["input_tokens"], totals["output_tokens"])
        total_cost += model_cost
        by_model_rows.append(
            {
                "model": model,
                "input_tokens": totals["input_tokens"],
                "output_tokens": totals["output_tokens"],
                "total_cost_krw": model_cost,
            }
        )
    by_model = tuple(by_model_rows)
    cost_by_run = {
        run_id: int(usage["estimated_cost_krw"]) for run_id, usage in usage_by_run.items()
    }
    cost_by_run = {run_id: 0 for run_id in usage_by_run}
    for model_row in by_model:
        model = str(model_row["model"])
        model_cost = int(model_row["total_cost_krw"])
        run_ids = sorted(run_id for run_id in usage_by_run if model_by_run[run_id] == model)
        run_weights = {
            run_id: int(usage_by_run[run_id]["input_tokens"])
            + int(usage_by_run[run_id]["output_tokens"])
            for run_id in run_ids
        }
        total_weight = sum(run_weights.values())
        if total_weight <= 0:
            for run_id in run_ids[:model_cost]:
                cost_by_run[run_id] += 1
            continue
        allocated = {
            run_id: model_cost * weight // total_weight for run_id, weight in run_weights.items()
        }
        remainder = model_cost - sum(allocated.values())
        for run_id in run_ids[:remainder]:
            allocated[run_id] += 1
        cost_by_run.update(allocated)
    dimension_rows = tuple(
        {
            "run_id": run_id,
            "tenant_id": envelopes_by_run[run_id].tenant_id,
            "feature": envelopes_by_run[run_id].capability,
            "model": usage["model_name"] or envelopes_by_run[run_id].model_name or "none",
            "input_tokens": int(usage["input_tokens"]),
            "output_tokens": int(usage["output_tokens"]),
            "total_cost_krw": cost_by_run[run_id],
            "budget_cap_krw": budget.max_cost_krw,
        }
        for run_id, usage in usage_by_run.items()
    )
    session_ids = sorted({envelopes_by_run[run_id].session_id for run_id in usage_by_run})
    alert_session_id = session_ids[0] if len(session_ids) == 1 else "{session_id}"
    alerts = []
    if total_cost > budget.max_cost_krw:
        alerts.append(_total_cost_alert(total_cost, budget.max_cost_krw, alert_session_id))
    elif budget.warning_threshold_pct is not None:
        warning_limit = budget.max_cost_krw * budget.warning_threshold_pct // 100
        if total_cost >= warning_limit:
            alerts.append(_total_cost_alert(total_cost, warning_limit, alert_session_id))

    return {
        "input_tokens": total_input,
        "output_tokens": total_output,
        "total_cost_krw": total_cost,
        "remaining_input_tokens": budget.max_input_tokens - total_input,
        "remaining_output_tokens": budget.max_output_tokens - total_output,
        "remaining_cost_krw": budget.max_cost_krw - total_cost,
        "within_budget": (
            total_input <= budget.max_input_tokens
            and total_output <= budget.max_output_tokens
            and total_cost <= budget.max_cost_krw
        ),
        "alerts": tuple(alerts),
        "by_run": dict(usage_by_run),
        "by_model": by_model,
        "cost_aggregation": "tokens_by_model",
        "aggregation_dimensions": ("run_id", "tenant_id", "feature", "model"),
        "dimension_rows": dimension_rows,
    }


def _total_cost_alert(value: int, limit: int, session_id: str) -> dict[str, Any]:
    return {
        "endpoint": f"/v1/platform/alerts/{session_id}",
        "attribute": "total_cost",
        "aggregation": "sum",
        "window_minutes": 60,
        "action": "webhook",
        "value": value,
        "limit": limit,
    }


def evaluate_slo_readiness(
    observed: Mapping[str, float | int],
    thresholds: Mapping[str, float | int],
) -> dict[str, Any]:
    """Evaluate the minimal PLAN_29 SLO gate."""
    missing = tuple(
        metric
        for metric in SLO_REQUIRED_METRICS
        if metric not in observed or metric not in thresholds
    )
    checks = {
        metric: (
            observed.get(metric, float("-inf")) >= thresholds.get(metric, float("inf"))
            if metric in SLO_MINIMUM_METRICS
            else observed.get(metric, float("inf")) <= thresholds.get(metric, float("-inf"))
        )
        for metric in SLO_REQUIRED_METRICS
    }
    return {
        "ready": not missing and all(checks.values()),
        "missing": missing,
        "checks": checks,
    }


def prepare_trace_export(
    envelope: ObservabilityEnvelope,
    payload: Mapping[str, Any] | None,
    *,
    tenant_trace_enabled: bool = True,
) -> dict[str, Any]:
    """Apply the fail-closed redaction boundary before any external trace export."""
    if envelope.redaction_policy_ref not in ALLOWED_REDACTION_POLICY_REFS:
        raise ValueError("unknown redaction_policy_ref")
    if envelope.trace_policy_ref not in TRACE_POLICY_PAYLOAD_MODE:
        raise ValueError("unknown trace_policy_ref")

    payload_mode = TRACE_POLICY_PAYLOAD_MODE[envelope.trace_policy_ref]
    external_export = tenant_trace_enabled and payload_mode != "off"
    exported_payload = None
    if (
        external_export
        and payload_mode == "redacted"
        and envelope.data_class not in PAYLOAD_REF_ONLY_CLASSES
    ):
        exported_payload = _redact_mapping(payload or {})

    return {
        "external_export": external_export,
        "attributes": to_langfuse_otlp_attributes(envelope),
        "payload": exported_payload,
    }


def _redact_mapping(payload: Mapping[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        if any(part in key.lower() for part in _SENSITIVE_KEY_PARTS):
            redacted[key] = "[REDACTED]"
        else:
            redacted[key] = _redact_value(value)
    return redacted


def _redact_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return _redact_mapping(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str) and any(
        pattern.search(value) for pattern in _SENSITIVE_VALUE_PATTERNS
    ):
        return "[REDACTED]"
    return value
