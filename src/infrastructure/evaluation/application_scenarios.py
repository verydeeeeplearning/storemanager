"""Local scenario seam: no default executor, data access, or product success."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
)
from src.domain.interfaces.ports import (
    FeatureEvaluationScope as EvaluationScope,
)
from src.domain.interfaces.ports import (
    require_feature_eval_digest as require_digest,
)
from src.domain.interfaces.ports import (
    require_feature_eval_ref as require_ref,
)
from src.domain.interfaces.ports import (
    require_feature_eval_tuple as require_tuple,
)
from src.infrastructure.evaluation.feature_registry import FeatureRegistry
from src.infrastructure.evaluation.scenario_slot_ledger import (
    ExecutionEvidence,
    is_product_path_execution,
)


@dataclass(frozen=True)
class AuthenticatedEvalPrincipal:
    """Server authentication reference; caller tags are not authentication evidence."""

    principal_ref: str
    tenant_id: str
    authentication_ref: str

    def __post_init__(self) -> None:
        require_ref(self.principal_ref, "principal_ref")
        require_ref(self.authentication_ref, "authentication_ref")
        if not isinstance(self.tenant_id, str) or not self.tenant_id.strip():
            raise InvalidValue("evaluation tenant is required")


@dataclass(frozen=True)
class ResolvedScenarioFixture:
    principal_ref: str
    tenant_id: str
    case_id: str
    case_revision: str
    case_digest: str
    candidate_ref: str
    environment_ref: str
    registered_fixture_refs: tuple[str, ...]
    executor_approval_ref: str


class ScenarioFixtureResolver(Protocol):
    def resolve(
        self,
        *,
        principal: AuthenticatedEvalPrincipal,
        case: FeatureEvalCaseV1,
        candidate: EvalCandidateManifestV1,
        executor_approval_ref: str,
        environment_ref: str,
    ) -> ResolvedScenarioFixture:
        """Authenticate and verify registered refs, ACL/TTL, review and executor approval.

        Resolution must reject forged/stale principal references and never grant access
        from a feature tag. No raw fixture data enters the runner's evidence contract.
        """
        ...


@dataclass(frozen=True)
class ScenarioExecutionContext:
    principal: AuthenticatedEvalPrincipal
    fixture: ResolvedScenarioFixture
    case: FeatureEvalCaseV1
    candidate: EvalCandidateManifestV1
    repetition_id: str
    environment_ref: str


@dataclass(frozen=True)
class ScenarioExecutorBinding:
    """Reported SDK semantics are read-only; product flows use isolated_application.

    Scope validation does not sandbox execution. Actual permissions and effect
    isolation must be enforced by the authenticated executor integration.
    """

    case_id: str
    case_revision: str
    case_digest: str
    approval_ref: str
    evaluation_scope: EvaluationScope
    execute: Callable[[ScenarioExecutionContext], FeatureEvalObservationV1]

    def __post_init__(self) -> None:
        require_ref(self.approval_ref, "executor approval")
        require_digest(self.case_digest, "executor case digest")
        if not self.case_revision or not callable(self.execute):
            raise InvalidValue("executor requires revision and callable")
        if self.evaluation_scope not in ("protocol_double", "isolated_application", "sdk_semantic"):
            raise InvalidValue("invalid executor scope")


class ApplicationScenarioRunner:
    """Consume approved executor bindings; results do not enable manager workloads."""

    def __init__(
        self,
        *,
        registry: FeatureRegistry,
        fixture_resolver: ScenarioFixtureResolver,
        executors: tuple[ScenarioExecutorBinding, ...],
    ) -> None:
        self.registry = registry
        self._resolver = fixture_resolver
        if not isinstance(executors, tuple):
            raise InvalidValue("executor bindings must be immutable")
        self._executors = {(e.case_id, e.case_revision): e for e in executors}
        if len(self._executors) != len(executors):
            raise InvalidValue("duplicate executor binding")
        if any(e.case_id not in registry.registered_case_ids for e in executors):
            raise InvalidValue("executor must bind a registered scenario")
        # Local accounting only. Persistent attempts/idempotency remain golden_jobs' concern.
        self._attempts: set[tuple[str, ...]] = set()
        self._evidence: list[ExecutionEvidence] = []

    @property
    def authored_case_ids(self) -> tuple[str, ...]:
        return tuple(sorted({case_id for case_id, _ in self._executors}))

    @property
    def evidence(self) -> tuple[ExecutionEvidence, ...]:
        """Every returned observation with its case, in run order, for the slot ledger."""
        return tuple(self._evidence)

    @property
    def executed_case_ids(self) -> tuple[str, ...]:
        """Cases whose isolated-application run gave a verdict from every required oracle.

        Doubles, semantic-only runs, unavailable executors and skipped oracles do not count.
        """
        return tuple(
            sorted({e.case.case_id for e in self._evidence if is_product_path_execution(e)})
        )

    def run(
        self,
        *,
        case: FeatureEvalCaseV1,
        candidate: EvalCandidateManifestV1,
        principal: AuthenticatedEvalPrincipal,
        repetition_id: str,
        environment_ref: str,
    ) -> FeatureEvalObservationV1:
        self.registry.validate_case(case)
        require_ref(environment_ref, "environment_ref")
        if environment_ref not in candidate.environment_manifest:
            raise InvalidValue("environment must be pinned in candidate")
        if not isinstance(repetition_id, str) or not repetition_id.strip():
            raise InvalidValue("repetition_id is required")
        if case.dataset_content_digest != candidate.dataset_content_digest:
            raise InvalidValue("case dataset differs from frozen candidate")
        executor = self._executors.get((case.case_id, case.case_revision))
        if executor is None:
            unavailable = self._unavailable(case, candidate, repetition_id, environment_ref)
            self._evidence.append(ExecutionEvidence(case, unavailable))
            return unavailable
        if executor.case_digest != case.content_digest:
            raise InvalidValue("case content differs from approved executor binding")
        fixture = self._resolver.resolve(
            principal=principal,
            case=case,
            candidate=candidate,
            executor_approval_ref=executor.approval_ref,
            environment_ref=environment_ref,
        )
        if (
            fixture.principal_ref != principal.principal_ref
            or fixture.tenant_id != principal.tenant_id
        ):
            raise PermissionDenied("fixture principal or tenant mismatch")
        if (
            fixture.case_id != case.case_id
            or fixture.case_revision != case.case_revision
            or fixture.case_digest != case.content_digest
            or fixture.candidate_ref != candidate.candidate_id
            or fixture.environment_ref != environment_ref
            or fixture.executor_approval_ref != executor.approval_ref
        ):
            raise InvalidValue("fixture resolution differs from frozen scenario")
        require_tuple(fixture.registered_fixture_refs, "registered_fixture_refs")
        if set(fixture.registered_fixture_refs) != set(case.fixture_refs):
            raise PermissionDenied("fixture references were not all authenticated")
        attempt = (
            principal.tenant_id,
            principal.principal_ref,
            candidate.candidate_id,
            case.case_id,
            case.case_revision,
            repetition_id,
            environment_ref,
        )
        if attempt in self._attempts:
            raise InvalidValue("duplicate local evaluation attempt")
        self._attempts.add(attempt)
        context = ScenarioExecutionContext(
            principal,
            fixture,
            case,
            candidate,
            repetition_id,
            environment_ref,
        )
        result = executor.execute(context)
        if (
            result.candidate_ref != candidate.candidate_id
            or result.case_id != case.case_id
            or result.case_revision != case.case_revision
            or result.case_digest != case.content_digest
            or result.repetition_id != repetition_id
            or result.environment_ref != environment_ref
            or result.evaluation_scope != executor.evaluation_scope
            or result.substitutions != candidate.substitution_manifest
        ):
            raise InvalidValue("observation differs from frozen execution")
        if executor.evaluation_scope == "protocol_double" and (
            result.real_model or result.real_data or result.real_effects
        ):
            raise InvalidValue("protocol double cannot claim real execution")
        self._evidence.append(ExecutionEvidence(case, result))
        return result

    @staticmethod
    def _unavailable(
        case: FeatureEvalCaseV1,
        candidate: EvalCandidateManifestV1,
        repetition_id: str,
        environment_ref: str,
    ) -> FeatureEvalObservationV1:
        return FeatureEvalObservationV1(
            candidate_ref=candidate.candidate_id,
            case_id=case.case_id,
            case_revision=case.case_revision,
            case_digest=case.content_digest,
            repetition_id=repetition_id,
            environment_ref=environment_ref,
            observed_state_ref=None,
            receipt_refs=(),
            trace_binding_refs=(),
            oracle_results=(),
            judge_results=(),
            evaluation_scope="protocol_double",
            substitutions=candidate.substitution_manifest,
            skipped_checks=case.required_assertions,
            cost_by_currency=(),
            unknown_cost=True,
            latency_breakdown=(),
            error_codes=("unsupported_scenario",),
            gate_refs=(),
            real_model=False,
            real_data=False,
            real_effects=False,
        )
