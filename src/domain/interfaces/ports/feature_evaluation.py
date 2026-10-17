"""PLAN71 local evaluation evidence; feature tags never confer authority."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from typing import Literal

from src.domain.errors import InvalidValue

OracleStatus = Literal["passed", "failed", "unknown", "skipped", "unavailable"]
EvaluationScope = Literal["protocol_double", "isolated_application", "sdk_semantic"]
# sdk_semantic is semantic-only/read-only evidence. SDK-driven product flows use
# isolated_application, where actual local state changes may be evaluated.


def require_ref(value: str, name: str) -> None:
    # Ownership and registered-target checks belong to the authenticated resolver.
    if not isinstance(value, str) or ":" not in value or any(c.isspace() for c in value):
        raise InvalidValue(f"{name} must be an opaque reference")


def require_digest(value: str, name: str) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[a-f0-9]{64}", value) is None:
        raise InvalidValue(f"{name} must be a SHA256 content digest")


def require_tuple(values: tuple[str, ...], name: str, *, nonempty: bool = True) -> None:
    if not isinstance(values, tuple) or (nonempty and not values):
        raise InvalidValue(f"{name} must be an immutable tuple")
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise InvalidValue(f"{name} must contain nonempty identifiers")
    if len(set(values)) != len(values):
        raise InvalidValue(f"{name} must be unique")


@dataclass(frozen=True)
class EvalCandidateManifestV1:
    source_tree_digest: str
    dirty_file_manifest_digest: str
    lockfile_digest: str
    schema_digest: str
    runtime_artifact_ref: str
    model_profile_ref: str
    prompt_skill_digest: str
    tool_registry_ref: str
    policy_ref: str
    dataset_content_digest: str
    dataset_vendor_version_pin: str
    grader_version: str
    environment_manifest: tuple[str, ...]
    substitution_manifest: tuple[str, ...]
    baseline_candidate_ref: str
    preregistered_threshold_ref: str

    def __post_init__(self) -> None:
        for field in (
            "source_tree_digest",
            "dirty_file_manifest_digest",
            "lockfile_digest",
            "schema_digest",
            "prompt_skill_digest",
            "dataset_content_digest",
        ):
            require_digest(getattr(self, field), field)
        for field in (
            "runtime_artifact_ref",
            "model_profile_ref",
            "tool_registry_ref",
            "policy_ref",
            "baseline_candidate_ref",
            "preregistered_threshold_ref",
        ):
            require_ref(getattr(self, field), field)
        for field in ("dataset_vendor_version_pin", "grader_version"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise InvalidValue(f"{field} is required")
        require_tuple(self.environment_manifest, "environment_manifest")
        require_tuple(self.substitution_manifest, "substitution_manifest", nonempty=False)
        for ref in (*self.environment_manifest, *self.substitution_manifest):
            require_ref(ref, "manifest entry")

    @property
    def candidate_id(self) -> str:
        value = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return "candidate:" + hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class FeatureEvalCaseV1:
    case_id: str
    case_revision: str
    view_key: str
    canonical_ids: tuple[str, ...]
    fixture_ref: str
    initial_state_ref: str
    authority_fixture_ref: str
    clock_fixture_ref: str
    connector_behavior_ref: str
    expected_state_assertions: tuple[str, ...]
    forbidden_effect_assertions: tuple[str, ...]
    semantic_rubric_ref: str | None
    no_judge_scope: bool
    dataset_content_digest: str
    retention_policy_ref: str
    review_attestation_ref: str

    def __post_init__(self) -> None:
        if re.fullmatch(r"view-\d{3}", self.view_key) is None:
            raise InvalidValue("invalid view key")
        if (
            not isinstance(self.case_id, str)
            or re.fullmatch(re.escape(self.view_key) + r"\.[a-z0-9][a-z0-9._-]{0,79}", self.case_id)
            is None
        ):
            raise InvalidValue("case must have a view-scoped scenario identifier")
        if not isinstance(self.case_revision, str) or not self.case_revision.strip():
            raise InvalidValue("case_revision is required")
        require_tuple(self.canonical_ids, "canonical_ids")
        require_tuple(self.expected_state_assertions, "expected_state_assertions")
        require_tuple(self.forbidden_effect_assertions, "forbidden_effect_assertions")
        assertions = (*self.expected_state_assertions, *self.forbidden_effect_assertions)
        require_tuple(assertions, "assertions")
        for field in (
            "fixture_ref",
            "initial_state_ref",
            "authority_fixture_ref",
            "clock_fixture_ref",
            "connector_behavior_ref",
            "retention_policy_ref",
            "review_attestation_ref",
        ):
            require_ref(getattr(self, field), field)
        for assertion in assertions:
            require_ref(assertion, "assertion")
        require_digest(self.dataset_content_digest, "dataset_content_digest")
        if type(self.no_judge_scope) is not bool:
            raise InvalidValue("no_judge_scope must be explicit")
        if (self.semantic_rubric_ref is None) != self.no_judge_scope:
            raise InvalidValue("absent semantic rubric requires explicit no-judge scope")
        if self.semantic_rubric_ref is not None:
            require_ref(self.semantic_rubric_ref, "semantic_rubric_ref")

    @property
    def required_assertions(self) -> tuple[str, ...]:
        return (*self.expected_state_assertions, *self.forbidden_effect_assertions)

    @property
    def fixture_refs(self) -> tuple[str, ...]:
        refs = (
            self.fixture_ref,
            self.initial_state_ref,
            self.authority_fixture_ref,
            self.clock_fixture_ref,
            self.connector_behavior_ref,
            self.retention_policy_ref,
            self.review_attestation_ref,
            *self.required_assertions,
        )
        if self.semantic_rubric_ref is not None:
            refs = (*refs, self.semantic_rubric_ref)
        return tuple(dict.fromkeys(refs))

    @property
    def content_digest(self) -> str:
        value = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class OracleResult:
    assertion_ref: str
    status: OracleStatus
    evidence_ref: str | None = None

    def __post_init__(self) -> None:
        require_ref(self.assertion_ref, "assertion_ref")
        if self.status not in ("passed", "failed", "unknown", "skipped", "unavailable"):
            raise InvalidValue("invalid oracle status")
        if self.evidence_ref is not None:
            require_ref(self.evidence_ref, "evidence_ref")
        if self.status == "passed" and self.evidence_ref is None:
            raise InvalidValue("passed oracle requires evidence")


@dataclass(frozen=True)
class FeatureEvalObservationV1:
    candidate_ref: str
    case_id: str
    case_revision: str
    case_digest: str
    repetition_id: str
    environment_ref: str
    observed_state_ref: str | None
    receipt_refs: tuple[str, ...]
    trace_binding_refs: tuple[str, ...]
    oracle_results: tuple[OracleResult, ...]
    judge_results: tuple[OracleResult, ...]
    evaluation_scope: EvaluationScope
    substitutions: tuple[str, ...]
    skipped_checks: tuple[str, ...]
    cost_by_currency: tuple[tuple[str, int], ...]
    unknown_cost: bool
    latency_breakdown: tuple[tuple[str, int], ...]
    error_codes: tuple[str, ...]
    gate_refs: tuple[str, ...]
    real_model: bool
    real_data: bool
    real_effects: bool

    def __post_init__(self) -> None:
        require_ref(self.candidate_ref, "candidate_ref")
        require_ref(self.environment_ref, "environment_ref")
        require_digest(self.case_digest, "case_digest")
        for name in ("case_id", "case_revision", "repetition_id"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise InvalidValue(f"{name} is required")
        if self.evaluation_scope not in (
            "protocol_double",
            "isolated_application",
            "sdk_semantic",
        ):
            raise InvalidValue("invalid evaluation scope")
        if self.observed_state_ref is not None:
            require_ref(self.observed_state_ref, "observed_state_ref")
        for name in (
            "receipt_refs",
            "trace_binding_refs",
            "substitutions",
            "skipped_checks",
            "error_codes",
            "gate_refs",
        ):
            require_tuple(getattr(self, name), name, nonempty=False)
        for ref in (
            *self.receipt_refs,
            *self.trace_binding_refs,
            *self.substitutions,
            *self.gate_refs,
        ):
            require_ref(ref, "observation reference")
        for name in ("unknown_cost", "real_model", "real_data", "real_effects"):
            if type(getattr(self, name)) is not bool:
                raise InvalidValue(f"{name} must be boolean")
        if self.evaluation_scope == "sdk_semantic" and self.real_effects:
            raise InvalidValue("semantic-only evaluation cannot claim real effects")
        if self.evaluation_scope == "protocol_double" and (
            self.real_model or self.real_data or self.real_effects
        ):
            raise InvalidValue("protocol double cannot claim real execution")
        for name in ("oracle_results", "judge_results"):
            results = getattr(self, name)
            if not isinstance(results, tuple) or any(
                not isinstance(r, OracleResult) for r in results
            ):
                raise InvalidValue(f"{name} must contain immutable oracle results")
            if len({r.assertion_ref for r in results}) != len(results):
                raise InvalidValue(f"duplicate {name}")
        for name in ("cost_by_currency", "latency_breakdown"):
            entries = getattr(self, name)
            if not isinstance(entries, tuple) or any(
                not isinstance(e, tuple)
                or len(e) != 2
                or not isinstance(e[0], str)
                or not e[0]
                or type(e[1]) is not int
                or e[1] < 0
                for e in entries
            ):
                raise InvalidValue(f"invalid {name}")
            if len({e[0] for e in entries}) != len(entries):
                raise InvalidValue(f"duplicate {name}")

    def passes(self, case: FeatureEvalCaseV1) -> bool:
        """Case acceptance only; this is not a readiness or promotion gate."""
        if (
            (self.case_id, self.case_revision) != (case.case_id, case.case_revision)
            or self.case_digest != case.content_digest
            or self.observed_state_ref is None
            or self.skipped_checks
            or self.error_codes
            or set(r.assertion_ref for r in self.oracle_results) != set(case.required_assertions)
            or any(r.status != "passed" for r in self.oracle_results)
        ):
            return False
        if case.no_judge_scope:
            return not self.judge_results
        return (
            len(self.judge_results) == 1
            and self.judge_results[0].assertion_ref == case.semantic_rubric_ref
            and self.judge_results[0].status == "passed"
        )
