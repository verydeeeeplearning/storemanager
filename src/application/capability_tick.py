"""CapabilityTickService — /tick 브레인: sense→decide→act 한 경로 (PLAN_38 F-D-1).

RunContext(F-D-2)로 한 capability tick을 구동한다: SensorPort로 외부 상태 관측(sense) →
ModelGatewayPort로 PrivacyDecision 포함 모델콜 + budget 강제 + ToolPolicyGateway 정책 게이트
(decide) → 게이트 결정에 따라 side-effect 분기(act). 정책·모델·budget 없는 placeholder OODA
seam(감사 F-D)을 대체할 실 경로다. Clean Arch: 포트(ports.py)와 application kernel에만 의존 —
실 sensor/gateway/tool_policy는 composition root에서 주입한다.

게이트 분기 의미(DENY/interrupt/sync/degrade)는 kernel의 `_INTERRUPT_KINDS/_SYNC_KINDS`를
재사용한다(1 구현 공유). EXECUTE_SYNC executor 부재는 가짜 완료 대신 fail-closed(감사 app-3).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Literal, cast, get_args

from src.application.agent_context import build_agent_context_projection
from src.application.kernel import (
    _INTERRUPT_KINDS,
    _SYNC_KINDS,
    PlannedStep,
    SideEffectExecutor,
    run_agent_loop,
)
from src.domain.errors import ExecutorRequired, InvalidValue
from src.domain.interfaces.ports import (
    ActionRiskTier,
    AgentContextProjection,
    AgentDecision,
    InnerAgentPort,
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    ModelResult,
    Observation,
    PrivacyDecision,
    RunContext,
    SensorPort,
    SoftMemoryContextPort,
    SoftMemoryProposalPort,
    TenantScope,
    TerminationReason,
    ToolCallEnvelope,
    ToolDecision,
    ToolPolicyGateway,
    ToolRegistryPort,
    ToolResult,
)
from src.domain.services.agent_decision import parse_agent_decision
from src.domain.services.budget import evaluate_budget, model_usage_to_budget_usage
from src.domain.services.capability_catalog import require_agent_run_capability
from src.domain.services.soft_memory import (
    MAX_MEMORY_PROPOSALS_PER_TURN,
    SOFT_MEMORY_PROPOSAL_TOOL,
    MemoryProposalCandidate,
    parse_memory_proposal_candidate,
)
from src.domain.value_objects.model import ModelDataClass

_DataClass = ModelDataClass
_ToolCategory = Literal[
    "context",
    "driver",
    "domain",
    "read",
    "propose",
    "commit",
    "notify",
]

# 런타임 검증 집합 — Literal 멤버에서 파생(중복 명시·드리프트 방지).
_DATA_CLASSES: frozenset[str] = frozenset(get_args(_DataClass))
_DATA_CLASS_RANK = {"public": 0, "internal": 1, "confidential": 2, "restricted": 3}
# 민감 등급 — provider egress 전 redact/block 대상(gateway._decide). transfer 미허용 기본.
_SENSITIVE_CLASSES: frozenset[str] = frozenset({"confidential", "restricted"})

@dataclass(frozen=True)
class DecideResult:
    """decide 산출 — 모델 결정 + 게이트 결정 + 종료사유(act 분기 입력)."""

    model_result: ModelResult | None
    termination_reason: TerminationReason
    blocked: bool = False
    tool_call: ToolCallEnvelope | None = None
    tool_decision: ToolDecision | None = None
    memory_candidates: tuple[MemoryProposalCandidate, ...] = ()


@dataclass(frozen=True)
class ActResult:
    """act 산출 — side-effect 실행 결과 + 승인대기/degrade/거부 플래그."""

    executed: bool = False
    side_effect: str | None = None
    needs_approval: bool = False
    queued: bool = False
    degraded: bool = False
    denied: bool = False


@dataclass(frozen=True)
class CapabilityTickService:
    """한 capability tick의 sense/decide/act — 포트 전용(프레임워크 독립)."""

    sensor: SensorPort
    model_gateway: ModelGatewayPort
    tool_policy: ToolPolicyGateway
    tool_registry: ToolRegistryPort | None = None
    inner_agent: InnerAgentPort | None = None
    memory_context: SoftMemoryContextPort | None = None
    memory_proposals: SoftMemoryProposalPort | None = None

    def sense(
        self, ctx: RunContext, scope: TenantScope, *, sensor: SensorPort | None = None
    ) -> Observation:
        """capability별 sensor로 외부 상태를 관측 — 주입 sensor 우선, 없으면 기본 self.sensor.

        driver가 capability 레지스트리(F-D-4)로 sensor를 선택해 주입한다. 미주입이면 생성 시
        주입된 기본 sensor를 쓴다(Phase 5/6 하위호환).
        """
        selected = sensor or self.sensor
        observe_context = getattr(selected, "observe_context", None)
        if callable(observe_context):
            return observe_context(ctx, scope)
        return selected.observe(ctx.identity, scope)

    def decide(self, ctx: RunContext, observation: Observation) -> DecideResult:
        """PrivacyDecision 포함 모델콜 + budget 강제 + 정책 게이트로 결정을 합성한다."""
        # 예산 게이트 불가 → 가짜 진행 대신 fail-closed(F-D-2 fail-closed와 정합).
        budget = ctx.control.token_budget
        if budget is None:
            raise InvalidValue("RunContext.control.token_budget 미설정 — 예산 게이트 불가")
        # deferrable ④: 관측 신호 0(no-op)이면 결정할 게 없다 → 유료 모델콜 단락 후 완료.
        if not observation.signals and not observation.facts:
            return DecideResult(model_result=None, termination_reason=TerminationReason.COMPLETED)
        request = self._model_request(ctx, observation)
        projection = request.context_projection
        inner_used = bool(
            self.inner_agent is not None
            and projection is not None
            and self.inner_agent.supports(ctx, projection)
        )
        loop_reason = TerminationReason.COMPLETED
        result: ModelResult | None
        if inner_used:
            assert self.inner_agent is not None
            result = self.inner_agent.complete(
                ctx,
                request,
                task_ref=f"task:{ctx.identity.run_id}",
            )
        else:
            holder: dict[str, ModelResult] = {}

            def _agent(turn: int) -> PlannedStep:
                # turn 0: 모델콜 정확히 1회(게이트웨이가 privacy/budget/trace 단일 경계 강제).
                if turn == 0:
                    holder["result"] = self.model_gateway.complete(request, ctx.policy, budget)
                    return PlannedStep(kind="model_turn")
                return PlannedStep(kind="finish")

            loop = run_agent_loop(ctx.control, _agent)
            loop_reason = loop.termination_reason
            result = holder.get("result")
        # privacy 미합성/거부 → 게이트웨이 BLOCK → tool 미도달·act 미실행(egress-0).
        if result is not None and result.decision == ModelDecision.BLOCK:
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.MODEL_BLOCKED,
                blocked=True,
            )
        if result is not None:
            usage_reason = evaluate_budget(ctx.control, model_usage_to_budget_usage(result.usage))
            if usage_reason is not None:
                return DecideResult(model_result=result, termination_reason=usage_reason)
        # budget 소진 등 비정상 종료 → 게이트 미도달.
        if loop_reason is not TerminationReason.COMPLETED:
            return DecideResult(model_result=result, termination_reason=loop_reason)
        # Provider success is not executable until the typed response and its
        # evidence provenance have been validated locally.
        typed = self._validated_decision(result, request.context_projection)
        if typed is None:
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.MODEL_BLOCKED,
                blocked=True,
            )
        memory_candidates = self._validated_memory_candidates(
            result, request.context_projection
        )
        if memory_candidates is None:
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.MODEL_BLOCKED,
                blocked=True,
            )
        if typed.action == "USE_TOOL" and typed.tool_name == SOFT_MEMORY_PROPOSAL_TOOL:
            if not self._memory_proposal_admitted(request.context_projection):
                return DecideResult(
                    model_result=result,
                    termination_reason=TerminationReason.MODEL_BLOCKED,
                    blocked=True,
                )
            tool_call = self._tool_intent(ctx, typed)
            prepared = self.tool_policy.prepare(tool_call, ctx.policy)
            tool_call = prepared.call
            decision = prepared.decision
            if decision.kind != "EXECUTE_SYNC":
                return DecideResult(
                    model_result=result,
                    termination_reason=TerminationReason.POLICY_DENIED,
                    blocked=True,
                )
            try:
                candidate = parse_memory_proposal_candidate(
                    tool_call.arguments, typed.evidence_refs
                )
            except InvalidValue:
                self.tool_policy.record_result(
                    tool_call,
                    decision,
                    ToolResult(
                        tool_call_id=tool_call.tool_call_id,
                        success=False,
                        error="invalid_memory_candidate",
                    ),
                )
                return DecideResult(
                    model_result=result,
                    termination_reason=TerminationReason.MODEL_BLOCKED,
                    blocked=True,
                )
            candidate_digest = hashlib.sha256(
                json.dumps(
                    {
                        "kind": candidate.kind,
                        "key": candidate.key,
                        "value": candidate.value,
                        "confidence": candidate.confidence,
                        "ttl_days": candidate.ttl_days,
                        "evidence_refs": candidate.evidence_refs,
                    },
                    ensure_ascii=False,
                    allow_nan=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            self.tool_policy.record_result(
                tool_call,
                decision,
                ToolResult(
                    tool_call_id=tool_call.tool_call_id,
                    success=True,
                    payload_ref=f"ref:memory-candidate/{candidate_digest}",
                ),
            )
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.COMPLETED,
                memory_candidates=(*memory_candidates, candidate),
            )
        # The inner loop already executed any bounded R0/R1 reads through the
        # ToolPolicyGateway. A residual tool request must never escape into the outer
        # act stage or execute twice.
        if inner_used and typed.action != "NO_ACTION":
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.MODEL_BLOCKED,
                blocked=True,
            )
        if typed.action == "NO_ACTION":
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.COMPLETED,
                memory_candidates=memory_candidates,
            )
        # The model supplies only name/arguments/evidence. Trusted code restores
        # category, risk, schema, and idempotency before policy authorization.
        tool_call = self._tool_intent(ctx, typed)
        prepared = self.tool_policy.prepare(tool_call, ctx.policy)
        tool_call = prepared.call
        decision = prepared.decision
        reason = (
            TerminationReason.POLICY_DENIED
            if decision.kind == "DENY"
            else TerminationReason.COMPLETED
        )
        return DecideResult(
            model_result=result,
            termination_reason=reason,
            tool_call=tool_call,
            tool_decision=decision,
            memory_candidates=memory_candidates,
        )

    def propose_memory(self, ctx: RunContext, result: DecideResult) -> tuple[str, ...]:
        """Persist explicit candidates as pending proposals at the outer graph boundary."""

        if self.memory_proposals is None or not result.memory_candidates:
            return ()
        return self.memory_proposals.propose(ctx, result.memory_candidates)

    def act(
        self,
        decide_result: DecideResult,
        *,
        executor: SideEffectExecutor | None = None,
        approved: bool = False,
        async_result_pending: bool = False,
    ) -> ActResult:
        """게이트 결정에 따라 side-effect를 분기 실행한다(interrupt 전 부작용 0).

        분기 의미는 kernel.run/`_act_and_finalize`의 durable 파이프라인과 동일한 게이트 kind
        집합(`_INTERRUPT_KINDS`/`_SYNC_KINDS`)을 공유한다 — 새 ToolDecisionKind 추가 시 두 곳을
        함께 갱신한다(Phase 6 정합).
        """
        decision = decide_result.tool_decision
        # 모델 BLOCK·budget 종료·tool 부재 → 외부효과 0.
        if decide_result.blocked or decision is None:
            return ActResult()
        if decision.kind == "DENY":
            return ActResult(denied=True)
        if decision.kind in _INTERRUPT_KINDS and not approved:
            return ActResult(needs_approval=True)  # 승인 전 side-effect 0
        executable = decision.kind in _SYNC_KINDS or (
            approved and decision.kind in _INTERRUPT_KINDS
        )
        if not executable:  # 미지 게이트 kind → fail-closed(가짜 실행 금지).
            raise InvalidValue(f"알 수 없는 게이트 kind: {decision.kind}")
        if decision.kind == "DEGRADE":
            return ActResult(degraded=True)  # 의도적 degrade — executor 불요
        # EXECUTE_SYNC — 실제 executor 필수(가짜 완료 금지, 감사 app-3).
        if executor is None:
            raise ExecutorRequired("EXECUTE_SYNC은 side-effect executor가 필수 (가짜 완료 금지)")
        call = decide_result.tool_call
        try:
            side_effect = executor()
        except Exception as exc:
            if call is not None:
                self.tool_policy.record_result(
                    call,
                    decision,
                    ToolResult(
                        tool_call_id=call.tool_call_id,
                        success=False,
                        error=f"{type(exc).__name__}: {exc}"[:500],
                    ),
                )
            raise
        if decision.kind in _INTERRUPT_KINDS or async_result_pending:
            # Outbox insertion is not the external effect, including an R2 notify
            # whose policy decision is EXECUTE_SYNC but whose concrete executor is an
            # asynchronous provider.  The leased worker verifies the stored
            # authorization and owns the sole final result audit after the provider or
            # sandbox effect actually completes.
            return ActResult(side_effect=side_effect, queued=True)
        if call is not None:
            self.tool_policy.record_result(
                call,
                decision,
                ToolResult(
                    tool_call_id=call.tool_call_id,
                    success=True,
                    payload_ref=side_effect,
                ),
            )
        return ActResult(executed=True, side_effect=side_effect)

    def prepare_model_request(
        self, ctx: RunContext, observation: Observation
    ) -> ModelRequest:
        """Build the same admitted request used by decide for an outer-owned async seam."""

        return self._model_request(ctx, observation)

    # ── 내부 헬퍼 ──
    def _model_request(self, ctx: RunContext, observation: Observation) -> ModelRequest:
        """RunContext로 PrivacyDecision 포함 ModelRequest를 구성한다.

        data_class는 capability/sensor에서 파생하고 transfer는 비민감 등급에만 허용한다 —
        일률 'internal/transfer-OK'로 gateway의 데이터분류 게이트(egress)를 무력화하지 않는다.
        민감 등급은 gateway가 redact/block(`_decide`). PrivacyDecision은 gateway BLOCK(privacy
        부재)을 피하되, 실제 egress 허용 여부는 등급으로 결정한다.
        """
        definition = require_agent_run_capability(ctx.capability)
        purpose = definition.purpose
        data_class = self._data_class(definition.default_data_class, observation)
        transfer_ok = data_class not in _SENSITIVE_CLASSES
        logical_call_id = ctx.model_call_id or ctx.identity.event_id
        call_digest = hashlib.sha256(logical_call_id.encode("utf-8")).hexdigest()[:16]
        request_id = f"mr:{ctx.identity.run_id}:{call_digest}"
        row_id = "DCM-001" if data_class == "internal" else "DCM-002"
        privacy = PrivacyDecision(
            decision_id=f"pd:{ctx.identity.run_id}",
            request_id=request_id,
            purpose=purpose,
            data_class=data_class,
            allowed_provider_transfer=transfer_ok,
            redaction_profile="default",
            trace_policy="metrics_only",
            legal_basis="contract",
            consent_refs=(),
            policy_version=ctx.policy.policy_version,
            data_classification_row_id=row_id,
            data_classification_policy_ref=ctx.policy.data_classification_policy_ref,
        )
        registry = self.tool_registry or getattr(self.tool_policy, "registry", None)
        budget = ctx.control.token_budget
        if budget is None:
            raise InvalidValue("RunContext.control.token_budget is required")
        soft_memory = self.memory_context.project(ctx) if self.memory_context is not None else None
        memory_proposal_enabled = bool(
            self.memory_proposals is not None and self.memory_proposals.eligible(ctx)
        )
        projection, provider_payload = build_agent_context_projection(
            observation=observation,
            policy=ctx.policy,
            budget=budget,
            tool_registry=registry,
            soft_memory=soft_memory,
            memory_proposal_enabled=memory_proposal_enabled,
            prompt_version=ctx.identity.prompt_version,
        )
        return ModelRequest(
            request_id=request_id,
            identity=ctx.identity,
            purpose=purpose,
            data_class=data_class,
            pii_categories=(),
            consent_refs=(),
            legal_basis="contract",
            redaction_profile="default",
            trace_policy="metrics_only",
            eval_sampling_policy="none",
            retention_class="short",
            provider_allowlist=ctx.policy.provider_allowlist,
            model_policy_version=ctx.policy.model_policy_version,
            prompt_ref=f"{ctx.identity.prompt_version}:{observation.summary_ref}",
            raw_payload=provider_payload,
            output_schema_ref="agent-decision.v2",
            context_projection=projection,
            privacy_decision=privacy,
            lease_owner=ctx.lease_owner,
            run_version=ctx.run_version,
        )

    @staticmethod
    def _data_class(base: _DataClass, observation: Observation) -> _DataClass:
        """Sensor may only raise the catalog-owned default classification."""
        hint = observation.signals.get("data_class")
        if hint in _DATA_CLASSES and _DATA_CLASS_RANK[hint] >= _DATA_CLASS_RANK[base]:
            return cast(_DataClass, hint)
        return base

    @staticmethod
    def _validated_decision(
        result: ModelResult | None,
        projection: AgentContextProjection | None,
    ) -> AgentDecision | None:
        if result is None or result.structured_output is None or projection is None:
            return None
        value = result.structured_output
        try:
            decision = parse_agent_decision(
                {
                    "action": value.action,
                    "tool_name": value.tool_name,
                    "arguments": value.arguments,
                    "evidence_refs": list(value.evidence_refs),
                    "reason": value.reason,
                    "uncertainty": value.uncertainty,
                }
            )
        except (AttributeError, InvalidValue, TypeError):
            return None
        if not set(decision.evidence_refs).issubset(projection.selected_refs):
            return None
        return decision

    @staticmethod
    def _validated_memory_candidates(
        result: ModelResult | None,
        projection: AgentContextProjection | None,
    ) -> tuple[MemoryProposalCandidate, ...] | None:
        if result is None or projection is None:
            return ()
        if result.memory_candidates and not CapabilityTickService._memory_proposal_admitted(
            projection
        ):
            return None
        if len(result.memory_candidates) > MAX_MEMORY_PROPOSALS_PER_TURN:
            return None
        allowed_evidence = set(projection.selected_refs)
        validated: list[MemoryProposalCandidate] = []
        for candidate in result.memory_candidates:
            try:
                checked = parse_memory_proposal_candidate(
                    {
                        "kind": candidate.kind,
                        "key": candidate.key,
                        "value": candidate.value,
                        "confidence": candidate.confidence,
                        "ttl_days": candidate.ttl_days,
                    },
                    candidate.evidence_refs,
                )
            except (AttributeError, InvalidValue, TypeError):
                return None
            if not set(checked.evidence_refs).issubset(allowed_evidence):
                return None
            validated.append(checked)
        return tuple(validated)

    @staticmethod
    def _memory_proposal_admitted(projection: AgentContextProjection | None) -> bool:
        return bool(
            projection is not None
            and any(
                candidate.get("name") == SOFT_MEMORY_PROPOSAL_TOOL
                for candidate in projection.candidate_tools
            )
        )

    def _tool_intent(self, ctx: RunContext, decision: AgentDecision) -> ToolCallEnvelope:
        """Restore a typed model request into a server-authoritative envelope."""
        tool_name = decision.tool_name
        if not tool_name:
            raise InvalidValue("USE_TOOL requires tool_name")
        registry = self.tool_registry or getattr(self.tool_policy, "registry", None)
        spec = registry.resolve(tool_name, ctx.capability) if registry is not None else None
        category: _ToolCategory = spec.category if spec is not None else "context"
        tier = spec.action_risk_tier if spec is not None else ActionRiskTier.R4
        schema_ref = spec.args_schema_ref if spec is not None else "schema:unbound"
        schema_hash = (
            spec.input_schema_hash
            if spec is not None
            else "sha256:" + hashlib.sha256(schema_ref.encode("utf-8")).hexdigest()
        )
        arguments_json = json.dumps(
            dict(decision.arguments), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        arguments_hash = hashlib.sha256(arguments_json.encode("utf-8")).hexdigest()
        tool_call_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                "store-os/tool-call/"
                f"{ctx.identity.tenant_id}/{ctx.identity.run_id}/{tool_name}/{arguments_hash}",
            )
        )
        return ToolCallEnvelope(
            tool_call_id=tool_call_id,
            identity=ctx.identity,
            tool_name=tool_name,
            category=category,
            action_risk_tier=tier,
            args_schema_ref=schema_ref,
            arguments=dict(decision.arguments),
            idempotency_key=f"idem:{ctx.identity.run_id}:{tool_name}:{arguments_hash[:16]}",
            policy_version=ctx.policy.policy_version,
            input_schema_hash=schema_hash,
            input_payload_ref=f"sha256:{arguments_hash}",
            evidence_refs=decision.evidence_refs,
        )
