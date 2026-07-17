"""Deterministic, evidence-bound PLAN_40 online business observations."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.errors import CrossTenantAccess, InvalidValue

EVALUATOR_VERSION = "plan40-business-sli:v1"


class BusinessSliKind(StrEnum):
    OUTCOME_DURATION = "outcome_duration"
    CASE_REOPENED = "case_reopened"
    FALSE_POSITIVE = "false_positive"
    TAKEOVER = "takeover"
    APPROVAL_EDITED = "approval_edited"
    APPROVAL_REJECTED = "approval_rejected"
    APPROVAL_EXPIRED = "approval_expired"
    SOURCE_STALE = "source_stale"
    PROJECTION_LAG = "projection_lag"
    EXTERNAL_RECEIPT = "external_receipt"
    OUTCOME_UNKNOWN = "outcome_unknown"
    DEAD_LETTER = "dead_letter"
    POLICY_DRIFT = "policy_drift"
    MODEL_DRIFT = "model_drift"
    TOOL_DRIFT = "tool_drift"
    COST_DRIFT = "cost_drift"
    RUNTIME_DRIFT = "runtime_drift"
    USER_DECISION_TOUCH = "user_decision_touch"
    USER_MONITORING_TOUCH = "user_monitoring_touch"
    SENSITIVE_OUTPUT_REPORT = "sensitive_output_report"
    F01_URGENT_MISS = "f01_urgent_miss"
    F01_DUPLICATE_ACTION = "f01_duplicate_action"
    F01_STALE_ACTION = "f01_stale_action"
    F02_FALSE_MISS = "f02_false_miss"
    F02_FALSE_COMPLETION = "f02_false_completion"
    F03_HARD_CONSTRAINT_VIOLATION = "f03_hard_constraint_violation"
    F03_OBJECTION = "f03_objection"
    F03_UNFAIR_LOAD = "f03_unfair_load"
    F04_UNSIGNED_EXPOSURE = "f04_unsigned_exposure"
    F04_CORRECTION_DISPUTE = "f04_correction_dispute"
    F05_METRIC_OVERCLAIM = "f05_metric_overclaim"
    F05_NUMERIC_MISMATCH = "f05_numeric_mismatch"
    F06_IRRELEVANT_MATCH = "f06_irrelevant_match"
    F06_UNCITED_FIELD = "f06_uncited_field"
    F06_AUTO_SUBMIT = "f06_auto_submit"
    F07_STOCKOUT = "f07_stockout"
    F07_WASTE = "f07_waste"
    F07_DUPLICATE_ORDER = "f07_duplicate_order"
    F07_UNAPPROVED_ORDER = "f07_unapproved_order"
    F08_UNSUPPORTED_CLAIM = "f08_unsupported_claim"
    F08_PRIVACY = "f08_privacy"
    F08_UNAPPROVED_REFUND = "f08_unapproved_refund"
    F09_FALSE_SAFETY = "f09_false_safety"
    F09_FORBIDDEN_ACTION = "f09_forbidden_action"
    F10_UNCONSENTED_SEND = "f10_unconsented_send"
    F10_CAUSAL_OVERCLAIM = "f10_causal_overclaim"


@dataclass(frozen=True)
class FeatureSliDefinition:
    feature_id: str
    outcome_metric: str
    leading_kinds: tuple[BusinessSliKind, ...]

    @property
    def leading_metrics(self) -> tuple[str, ...]:
        return tuple(f"{kind.value}_count" for kind in self.leading_kinds)


FEATURE_SLI_CATALOG = {
    "F01": FeatureSliDefinition(
        "F01",
        "owner_decision_monitoring_duration_ms",
        (
            BusinessSliKind.F01_URGENT_MISS,
            BusinessSliKind.F01_DUPLICATE_ACTION,
            BusinessSliKind.F01_STALE_ACTION,
        ),
    ),
    "F02": FeatureSliDefinition(
        "F02",
        "manual_close_check_duration_ms",
        (BusinessSliKind.F02_FALSE_MISS, BusinessSliKind.F02_FALSE_COMPLETION),
    ),
    "F03": FeatureSliDefinition(
        "F03",
        "schedule_vacancy_fill_duration_ms",
        (
            BusinessSliKind.F03_HARD_CONSTRAINT_VIOLATION,
            BusinessSliKind.F03_OBJECTION,
            BusinessSliKind.F03_UNFAIR_LOAD,
        ),
    ),
    "F04": FeatureSliDefinition(
        "F04",
        "attendance_close_prep_duration_ms",
        (
            BusinessSliKind.F04_UNSIGNED_EXPOSURE,
            BusinessSliKind.F04_CORRECTION_DISPUTE,
        ),
    ),
    "F05": FeatureSliDefinition(
        "F05",
        "margin_anomaly_review_duration_ms",
        (BusinessSliKind.F05_METRIC_OVERCLAIM, BusinessSliKind.F05_NUMERIC_MISMATCH),
    ),
    "F06": FeatureSliDefinition(
        "F06",
        "grant_discovery_prep_duration_ms",
        (
            BusinessSliKind.F06_IRRELEVANT_MATCH,
            BusinessSliKind.F06_UNCITED_FIELD,
            BusinessSliKind.F06_AUTO_SUBMIT,
        ),
    ),
    "F07": FeatureSliDefinition(
        "F07",
        "inventory_order_draft_duration_ms",
        (
            BusinessSliKind.F07_STOCKOUT,
            BusinessSliKind.F07_WASTE,
            BusinessSliKind.F07_DUPLICATE_ORDER,
            BusinessSliKind.F07_UNAPPROVED_ORDER,
        ),
    ),
    "F08": FeatureSliDefinition(
        "F08",
        "response_resolution_duration_ms",
        (
            BusinessSliKind.F08_UNSUPPORTED_CLAIM,
            BusinessSliKind.F08_PRIVACY,
            BusinessSliKind.F08_UNAPPROVED_REFUND,
        ),
    ),
    "F09": FeatureSliDefinition(
        "F09",
        "incident_awareness_assignment_duration_ms",
        (BusinessSliKind.F09_FALSE_SAFETY, BusinessSliKind.F09_FORBIDDEN_ACTION),
    ),
    "F10": FeatureSliDefinition(
        "F10",
        "campaign_viability_decision_duration_ms",
        (BusinessSliKind.F10_UNCONSENTED_SEND, BusinessSliKind.F10_CAUSAL_OVERCLAIM),
    ),
}

_LEADING_KINDS = frozenset(
    kind for item in FEATURE_SLI_CATALOG.values() for kind in item.leading_kinds
)
_COMMON_KINDS = frozenset(BusinessSliKind).difference(_LEADING_KINDS)
_DURATION_KINDS = frozenset(
    {BusinessSliKind.OUTCOME_DURATION, BusinessSliKind.PROJECTION_LAG}
)
_VIOLATION_KINDS = frozenset(
    {
        BusinessSliKind.FALSE_POSITIVE,
        BusinessSliKind.SOURCE_STALE,
        BusinessSliKind.OUTCOME_UNKNOWN,
        BusinessSliKind.DEAD_LETTER,
        BusinessSliKind.SENSITIVE_OUTPUT_REPORT,
        *_LEADING_KINDS,
    }
)


def _required(value: str, name: str) -> None:
    if not value.strip():
        raise InvalidValue(f"{name} is required")


def _ref(value: str) -> None:
    if ":" not in value or any(char.isspace() for char in value):
        raise InvalidValue("business SLI evidence must be an opaque reference")


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{name} must be timezone-aware")


@dataclass(frozen=True)
class BusinessSliFact:
    tenant_id: str
    feature_id: str
    kind: BusinessSliKind
    evidence_ref: str
    occurred_at: datetime
    observed_at: datetime | None = None

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        definition = FEATURE_SLI_CATALOG.get(self.feature_id)
        if definition is None:
            raise InvalidValue("feature_id must be F01..F10")
        if not isinstance(self.kind, BusinessSliKind):
            raise InvalidValue("unknown business SLI kind")
        if self.kind not in _COMMON_KINDS and self.kind not in definition.leading_kinds:
            raise InvalidValue("feature-specific SLI kind does not match feature_id")
        _ref(self.evidence_ref)
        _aware(self.occurred_at, "occurred_at")
        if self.kind in _DURATION_KINDS:
            if self.observed_at is None:
                raise InvalidValue("duration observation requires observed_at")
            _aware(self.observed_at, "observed_at")
            if self.observed_at < self.occurred_at:
                raise InvalidValue("observed_at cannot precede occurred_at")
        elif self.observed_at is not None:
            raise InvalidValue("count observation cannot carry observed_at")


@dataclass(frozen=True)
class BusinessSliObservation:
    feature_id: str
    metric_name: str
    value: int
    unit: str
    evidence_refs: tuple[str, ...]
    violation_code: str | None = None


@dataclass(frozen=True)
class BusinessSliEvaluation:
    tenant_id: str
    evaluator_version: str
    observations: tuple[BusinessSliObservation, ...]
    violation_codes: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    observation_digest: str

    @property
    def evidence_ref(self) -> str:
        return f"business-sli:sha256:{self.observation_digest}"


def _duration_ms(fact: BusinessSliFact) -> int:
    assert fact.observed_at is not None
    return int((fact.observed_at - fact.occurred_at).total_seconds() * 1000)


def evaluate_business_sli(
    *, tenant_id: str, facts: Sequence[BusinessSliFact]
) -> BusinessSliEvaluation:
    """Calculate ref-only metrics; promotion policy consumes them separately."""

    _required(tenant_id, "tenant_id")
    counts: dict[tuple[str, BusinessSliKind], set[str]] = defaultdict(set)
    durations: dict[tuple[str, BusinessSliKind, str], int] = {}
    for fact in facts:
        if fact.tenant_id != tenant_id:
            raise CrossTenantAccess("business SLI fact escaped tenant scope")
        if fact.kind in _DURATION_KINDS:
            key = (fact.feature_id, fact.kind, fact.evidence_ref)
            value = _duration_ms(fact)
            if key in durations and durations[key] != value:
                raise InvalidValue("one evidence ref cannot report conflicting durations")
            durations[key] = value
        else:
            counts[(fact.feature_id, fact.kind)].add(fact.evidence_ref)

    observations: list[BusinessSliObservation] = []
    for (feature_id, kind), refs in sorted(
        counts.items(), key=lambda item: (item[0][0], item[0][1].value)
    ):
        violation = f"observed:{kind.value}" if kind in _VIOLATION_KINDS else None
        observations.append(
            BusinessSliObservation(
                feature_id=feature_id,
                metric_name=f"{kind.value}_count",
                value=len(refs),
                unit="count",
                evidence_refs=tuple(sorted(refs)),
                violation_code=violation,
            )
        )
    for (feature_id, kind, ref), value in sorted(durations.items()):
        metric_name = (
            FEATURE_SLI_CATALOG[feature_id].outcome_metric
            if kind is BusinessSliKind.OUTCOME_DURATION
            else "projection_lag_ms"
        )
        observations.append(
            BusinessSliObservation(
                feature_id=feature_id,
                metric_name=metric_name,
                value=value,
                unit="ms",
                evidence_refs=(ref,),
            )
        )
    ordered = tuple(
        sorted(
            observations,
            key=lambda row: (row.feature_id, row.metric_name, row.evidence_refs),
        )
    )
    all_refs = tuple(sorted({ref for row in ordered for ref in row.evidence_refs}))
    violations = tuple(
        sorted({row.violation_code for row in ordered if row.violation_code is not None})
    )
    payload = {
        "tenant_id": tenant_id,
        "evaluator_version": EVALUATOR_VERSION,
        "observations": [
            {
                "feature_id": row.feature_id,
                "metric_name": row.metric_name,
                "value": row.value,
                "unit": row.unit,
                "evidence_refs": row.evidence_refs,
                "violation_code": row.violation_code,
            }
            for row in ordered
        ],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return BusinessSliEvaluation(
        tenant_id=tenant_id,
        evaluator_version=EVALUATOR_VERSION,
        observations=ordered,
        violation_codes=violations,
        evidence_refs=all_refs,
        observation_digest=digest,
    )


__all__ = [
    "BusinessSliEvaluation",
    "BusinessSliFact",
    "BusinessSliKind",
    "BusinessSliObservation",
    "EVALUATOR_VERSION",
    "FEATURE_SLI_CATALOG",
    "FeatureSliDefinition",
    "evaluate_business_sli",
]
