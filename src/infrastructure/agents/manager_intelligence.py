"""Bounded ToolStrategy candidates behind ModelGateway; mgr01 assembly is separate.

This adapter has no persistence, checkpoint, tool effects or acceptance methods.
Only a resolver-supplied mgr01 context bound to an actual message/input/claim
can call it. Catalog/read tools/sensors/worker admission must be supplied before
production intake opens; arbitrary mon03 runs cannot stand in for manager runs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware
from langchain.agents.structured_output import (
    MultipleStructuredOutputsError,
    StructuredOutputValidationError,
    ToolStrategy,
)
from langchain_core.runnables.config import set_config_context
from langchain_core.tools import BaseTool
from langgraph.errors import GraphRecursionError
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.domain.agents.errors import GuardrailError
from src.domain.entities.manager_intelligence import (
    ManagerConfidenceBasis,
    ManagerIntelligenceInput,
    ManagerInterpretationItem,
    ManagerMissingInput,
    ManagerNextActionCandidate,
    ManagerReasonCode,
    ManagerWaitCondition,
    ManagerWorkload,
)
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_reassessment import ManagerReassessmentInput
from src.domain.entities.manager_recurring_intent import (
    ManagerRecurringInterpretationItem,
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.entities.manager_responsibility import _aware
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerIntelligencePort, ModelGatewayPort, RunContext
from src.domain.interfaces.ports.manager_reassessment import (
    ReassessmentJudgement,
    ReassessmentStopped,
)
from src.infrastructure.agents.middleware.guardrails import ModelCallBudget
from src.infrastructure.agents.middleware.manager_reassess_tools import (
    ManagerReassessToolMiddleware,
)
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
from src.infrastructure.runtime.manager_instructions import (
    manager_instruction,
    require_private_reassess_context,
)


class _RecurringSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: datetime
    ends_at: datetime
    recurrence_seconds: int = Field(ge=300, le=31622400, strict=True)
    restart_mode: ResponsibilityRestartMode


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ManagerIntentKind
    workload: ManagerWorkload
    work_summary: str = Field(min_length=1, max_length=660)
    target_tokens: list[str] = Field(max_length=100)
    ambiguity_codes: list[str] = Field(max_length=20)
    due_at: datetime | None
    business_date: date | None = None
    schedule: _RecurringSchedule | None = Field(
        default=None,
        description=(
            "Only explicitly supplied finite recurring terms; never infer authority or a cadence."
        ),
    )


class ManagerInterpretationOutput(BaseModel):
    """Interpret a private task into review candidates, never accepted work."""

    model_config = ConfigDict(extra="forbid")
    items: list[_Item] = Field(min_length=1, max_length=20)


class ManagerNextActionOutput(BaseModel):
    """Choose the next bounded candidate from actual supplied evidence/tool options."""

    model_config = ConfigDict(extra="forbid")
    action_kind: NextActionKind
    basis_refs: list[str] = Field(min_length=1, max_length=100)
    tool_name: str | None
    arguments: dict[str, Any]
    expected_result_ref: str
    reason_code: ManagerReasonCode
    confidence_basis: ManagerConfidenceBasis
    missing_inputs: list[ManagerMissingInput] = Field(max_length=7)
    wait_condition: ManagerWaitCondition | None
    next_check_at: datetime | None


class _InvalidStructuredOutput(InvalidValue):
    """The framework rejected the model's structured output. Its diagnostic stays private."""


class _InputGuard(AgentMiddleware[Any, Any]):
    def __init__(self, validate: Callable[[], None]) -> None:
        super().__init__()
        self._validate = validate

    def before_model(self, state: Any, runtime: Any) -> None:
        self._validate()


class GatewayManagerIntelligence(ManagerIntelligencePort):
    def __init__(
        self,
        context: RunContext,
        gateway: ModelGatewayPort,
        *,
        source_validator: Callable[[ManagerIntelligenceInput, str], datetime] | None = None,
        reassessment_validator: Callable[[ManagerReassessmentInput], datetime] | None = None,
    ) -> None:
        self._ctx, self._gateway = context, gateway
        self._source_validator = source_validator
        self._reassessment_validator = reassessment_validator

    def _validate_input(self, value: ManagerIntelligenceInput, stage: str) -> None:
        ctx, identity = self._ctx, self._ctx.identity
        authority = identity.authority_context
        instruction = manager_instruction(stage, authority.get("manager_feature_id"))
        if (
            ctx.capability != "mgr01"
            or identity.auth_type != "on_behalf_of"
            or identity.actor_role not in {"owner", "hq_admin", "store_manager"}
            or identity.actor_id != value.owner_actor_id
            or identity.caller_actor_id != value.owner_actor_id
            or identity.tenant_id != value.scope.tenant_id
            or identity.store_id != value.scope.store_id
            or authority.get("manager_message_id") != value.message_id
            or authority.get("manager_claim_generation") != value.claim_generation
            or type(authority.get("manager_claim_generation")) is not int
            or authority.get("manager_stage") != stage
            or authority.get("manager_instruction_ref") != instruction.reference
            or authority.get("manager_input_sha256") != value.digest
            or not ctx.lease_owner
            or type(ctx.run_version) is not int
            or ctx.run_version < 0
        ):
            raise PermissionDenied("manager model input is not bound to its live producer")
        if ctx.policy.data_classification_policy_ref != "manager-dc-v1":
            raise PermissionDenied(
                "manager intake requires its explicit data-classification policy"
            )
        # Production binds a current source validator. Its clock follows the
        # source/claim locks; a worker clock cannot rebind canonical freshness.
        now = (
            self._source_validator(value, stage)
            if self._source_validator is not None
            else datetime.now(UTC)
        )
        _aware(now, "manager source validation time")
        if value.expires_at <= now or any(
            b.stale_after <= now or b.observed_at > now for b in value.basis
        ):
            raise InvalidValue("manager model source requires fresh review")
        if ctx.control.max_turns < 1 or ctx.control.step_budget < 1:
            raise InvalidValue("manager model requires finite positive turn/step limits")
        if stage == "plan" and any(t.name not in instruction.tool_names for t in value.tools):
            raise PermissionDenied("manager planning tool belongs to another workload")
        if stage == "plan" and any(
            ctx.policy.allowed_tools.get(tool.name) != ("R0" if tool.kind == "read" else "R2")
            for tool in value.tools
        ):
            raise PermissionDenied("manager planning options exceed its frozen policy")

    def _invoke(self, value: ManagerIntelligenceInput, stage: str, schema: type[BaseModel]) -> Any:
        self._validate_input(value, stage)
        return self._run(
            stage,
            schema,
            payload=value.model_payload(),
            pii_categories=value.pii_categories,
            validate=lambda: self._validate_input(value, stage),
        )

    def _run(
        self,
        stage: str,
        schema: type[BaseModel],
        *,
        payload: str,
        pii_categories: tuple[str, ...],
        validate: Callable[[], None],
        tools: Sequence[BaseTool] = (),
        tool_middleware: AgentMiddleware[Any, Any] | None = None,
    ) -> Any:
        ctx, identity = self._ctx, self._ctx.identity
        model = GatewayBoundModelFactory(
            ctx=ctx,
            gateway=self._gateway,
            purpose="manager_intake",
            data_class="confidential",
            data_classification_row_id="DCM-009",
            trace_policy="metrics_only",
            pii_categories=pii_categories,
            legal_basis="contract",
            allowed_provider_transfer=False,
        )(identity.model_name or "")
        middleware: list[AgentMiddleware[Any, Any]] = [
            _InputGuard(validate),
            ModelCallBudget(max_model_calls=min(ctx.control.max_turns, 4)),
        ]
        if tool_middleware is not None:
            middleware.append(tool_middleware)
        graph = create_agent(
            model=model,
            tools=list(tools),
            system_prompt=manager_instruction(
                stage, identity.authority_context.get("manager_feature_id")
            ).prompt,
            response_format=ToolStrategy(schema, handle_errors=False),
            middleware=middleware,
        )
        try:
            # A inherited LangSmith environment must not create a second sink.
            # ModelGateway's self-host Langfuse instrumentation remains the owner.
            with (
                tracing_context(enabled=False, parent=False),
                set_config_context(
                    {"callbacks": [], "tags": [], "metadata": {}}
                ) as private_context,
            ):
                result: Any = private_context.run(
                    lambda: graph.invoke(
                        {"messages": [{"role": "user", "content": payload}]},
                        config={
                            "recursion_limit": min(ctx.control.step_budget, 24),
                            "callbacks": [],
                        },
                    )
                )
        except (ValidationError, StructuredOutputValidationError, MultipleStructuredOutputsError):
            # The framework's diagnostic contains private output. Keep only a code.
            raise _InvalidStructuredOutput(
                "manager model returned an invalid structured candidate"
            ) from None
        output = result.get("structured_response")
        if not isinstance(output, schema):
            raise _InvalidStructuredOutput("manager model did not return a structured candidate")
        return output

    def interpret(self, value: ManagerIntelligenceInput) -> tuple[ManagerInterpretationItem, ...]:
        output = self._invoke(value, "interpret", ManagerInterpretationOutput)
        targets = {t.token: t.reference for t in value.targets}
        items = []
        for item in output.items:
            if len(set(item.target_tokens)) != len(item.target_tokens) or any(
                t not in targets for t in item.target_tokens
            ):
                raise InvalidValue("model target is outside server options")
            if any(
                not re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", code) for code in item.ambiguity_codes
            ):
                raise InvalidValue("model ambiguity must be a bounded code")
            if item.due_at is not None and (item.due_at.tzinfo is None or item.due_at <= value.now):
                raise InvalidValue("model due date requires explicit future timezone")
            interpreted = ManagerInterpretationItem(
                item.kind,
                item.workload,
                normalize_summary_body(item.work_summary),
                tuple(targets[t] for t in item.target_tokens),
                tuple(item.ambiguity_codes),
                item.due_at,
                item.business_date,
            )
            if item.schedule is not None:
                interpreted = ManagerRecurringInterpretationItem(
                    kind=interpreted.kind,
                    workload=interpreted.workload,
                    work_summary=interpreted.work_summary,
                    target_refs=interpreted.target_refs,
                    ambiguity_codes=interpreted.ambiguity_codes,
                    due_at=interpreted.due_at,
                    business_date=interpreted.business_date,
                    schedule=ManagerResponsibilitySchedule(
                        item.schedule.starts_at,
                        item.schedule.ends_at,
                        item.schedule.recurrence_seconds,
                        item.schedule.restart_mode,
                    ),
                )
            items.append(interpreted)
        return tuple(items)

    def plan(self, value: ManagerIntelligenceInput) -> ManagerNextActionCandidate:
        output = self._invoke(value, "plan", ManagerNextActionOutput)
        return _candidate(
            output,
            basis=value.basis,
            expected=value.expected_result_refs,
            tools={t.name: t.kind for t in value.tools},
            now=value.now,
        )

    def _validate_reassess(
        self, value: ManagerReassessmentInput, tools: Sequence[BaseTool]
    ) -> None:
        """PLAN68 K08-A: the judgement is bound to its own live reassessment run."""
        ctx, identity = self._ctx, self._ctx.identity
        try:
            require_private_reassess_context(ctx)
        except InvalidValue as exc:
            raise PermissionDenied(str(exc)) from None
        authority = identity.authority_context
        instruction = manager_instruction("reassess", authority.get("manager_feature_id"))
        options = {t.name: t.kind for t in value.tools}
        if (
            identity.actor_role not in {"owner", "hq_admin", "store_manager"}
            or identity.actor_id != value.owner_actor_id
            or identity.tenant_id != value.scope.tenant_id
            or identity.store_id != value.scope.store_id
            or authority.get("manager_feature_id") != value.feature_id
            or authority.get("manager_case_id") != value.case_id
            or authority.get("manager_wakeup_commitment_id") != value.commitment_id
            or not ctx.lease_owner
            or type(ctx.run_version) is not int
            or ctx.run_version < 0
        ):
            raise PermissionDenied("manager reassessment is not bound to its live run")
        if any(name not in instruction.tool_names for name in options) or any(
            ctx.policy.allowed_tools.get(name) != ("R0" if kind == "read" else "R2")
            for name, kind in options.items()
        ):
            raise PermissionDenied("manager reassessment options exceed its frozen policy")
        if any(tool.name not in options for tool in tools):
            raise PermissionDenied("manager reassessment tool is outside its prepared options")
        now = (
            self._reassessment_validator(value)
            if self._reassessment_validator is not None
            else datetime.now(UTC)
        )
        _aware(now, "canonical reassessment source clock")
        if value.expires_at <= now or any(
            b.stale_after <= now or b.observed_at > now for b in value.basis
        ):
            raise InvalidValue("manager reassessment source requires fresh review")
        if ctx.control.max_turns < 1 or ctx.control.step_budget < 1:
            raise InvalidValue("manager model requires finite positive turn/step limits")

    def reassess(
        self,
        value: ManagerReassessmentInput,
        *,
        tools: Sequence[BaseTool],
        middleware: ManagerReassessToolMiddleware | None,
    ) -> ReassessmentJudgement:
        """PLAN68 K08-A: the model reads through the run's real tools and ends in ToolStrategy.

        An exhausted call budget and a rejected candidate stop the judgement with the record of
        the tool calls made so far.
        """
        # 🔒 Tools never run without the recording policy middleware. The middleware may run
        #    without tools: it still refuses and records a tool the model names anyway.
        if tools and middleware is None:
            raise PermissionDenied("reassessment tools need their recording policy middleware")
        self._validate_reassess(value, tools)

        def recorded() -> tuple[Any, ...]:
            return tuple(middleware.calls) if middleware is not None else ()

        try:
            output = self._run(
                "reassess",
                ManagerNextActionOutput,
                payload=value.model_payload(),
                pii_categories=value.pii_categories,
                validate=lambda: self._validate_reassess(value, tools),
                tools=tools,
                tool_middleware=middleware,
            )
        except (GuardrailError, GraphRecursionError):
            raise ReassessmentStopped("model_budget_exhausted", recorded()) from None
        except _InvalidStructuredOutput:
            raise ReassessmentStopped("candidate_rejected", recorded()) from None
        try:
            candidate = _candidate(
                output,
                basis=value.basis,
                expected=value.expected_result_refs,
                tools={t.name: t.kind for t in value.tools},
                now=value.now,
            )
        except InvalidValue:
            raise ReassessmentStopped("candidate_rejected", recorded()) from None
        return ReassessmentJudgement(candidate, recorded())


def _candidate(
    output: ManagerNextActionOutput,
    *,
    basis: tuple[ManagerActionBasis, ...],
    expected: tuple[str, ...],
    tools: dict[str, str],
    now: datetime,
) -> ManagerNextActionCandidate:
    """Deterministic validation of one model candidate against the supplied options."""
    refs = {b.evidence_ref for b in basis}
    if len(set(output.basis_refs)) != len(output.basis_refs) or not set(output.basis_refs) <= refs:
        raise InvalidValue("model invented or duplicated evidence")
    if output.expected_result_ref not in expected:
        raise InvalidValue("model expected result is outside the supplied contract")
    kind = output.action_kind
    if kind in {NextActionKind.READ, NextActionKind.COMPUTE}:
        if tools.get(output.tool_name or "") != kind.value:
            raise InvalidValue("model tool is unavailable or not a pure matching action")
        if output.arguments:
            raise InvalidValue("manager workload tools accept only their frozen inputs")
    elif output.tool_name is not None or output.arguments:
        raise InvalidValue("non-tool candidate cannot carry tool effects")
    try:
        encoded = json.dumps(
            output.arguments, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError):
        raise InvalidValue("model arguments must be finite JSON values") from None
    if len(encoded.encode()) > 16384:
        raise InvalidValue("model arguments exceed bounded size")
    if kind is NextActionKind.REQUEST_MISSING_INPUT and not output.missing_inputs:
        raise InvalidValue("missing-input candidate requires explicit missing inputs")
    if (kind is NextActionKind.WAIT) != (output.wait_condition is not None):
        raise InvalidValue("wait candidate requires an explicit condition")
    if kind is NextActionKind.RECHECK:
        if (
            output.next_check_at is None
            or output.next_check_at.tzinfo is None
            or output.next_check_at <= now
        ):
            raise InvalidValue("recheck candidate requires an aware future time")
    elif output.next_check_at is not None:
        raise InvalidValue("only recheck may propose a next-check time")
    return ManagerNextActionCandidate(
        kind,
        tuple(output.basis_refs),
        output.tool_name,
        output.arguments,
        output.expected_result_ref,
        output.reason_code,
        output.confidence_basis,
        tuple(output.missing_inputs),
        output.wait_condition,
        output.next_check_at,
    )
