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

from dataclasses import dataclass
from typing import Literal, cast, get_args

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
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    ModelResult,
    Observation,
    PrivacyDecision,
    RunContext,
    SensorPort,
    TenantScope,
    TerminationReason,
    ToolCallEnvelope,
    ToolDecision,
    ToolPolicyGateway,
)
from src.domain.services.budget import evaluate_budget, model_usage_to_budget_usage

_Purpose = Literal[
    "manual_check",
    "grant_match",
    "grant_draft",
    "schedule_explain",
    "support_reply",
    "eval",
    "okf_ingest",
]
_DataClass = Literal["public", "internal", "confidential", "restricted"]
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
_TOOL_CATEGORIES: frozenset[str] = frozenset(get_args(_ToolCategory))
_DATA_CLASS_RANK = {"public": 0, "internal": 1, "confidential": 2, "restricted": 3}
_ACTION_RISK_VALUES = {tier.value for tier in ActionRiskTier}
# 민감 등급 — provider egress 전 redact/block 대상(gateway._decide). transfer 미허용 기본.
_SENSITIVE_CLASSES: frozenset[str] = frozenset({"confidential", "restricted"})

# capability → 모델 호출 purpose. 미매핑은 보수적 기본(manual_check).
_CAPABILITY_PURPOSE: dict[str, _Purpose] = {
    "mon03": "grant_match",
    "exe01": "manual_check",
    "peo01": "schedule_explain",
    "peo02": "schedule_explain",
}

# capability → 데이터 분류. 직원/근태/노무 PII는 confidential. **미매핑은 보수적 confidential**
# (transfer 미허용 → gateway가 redact/block) — 일률 'internal'로 분류 게이트를 무력화하지 않는다.
_CAPABILITY_DATA_CLASS: dict[str, _DataClass] = {
    "mon03": "internal",
    "exe01": "internal",
    "peo01": "confidential",
    "peo02": "confidential",
    "lab01": "confidential",
}


@dataclass(frozen=True)
class DecideResult:
    """decide 산출 — 모델 결정 + 게이트 결정 + 종료사유(act 분기 입력)."""

    model_result: ModelResult | None
    termination_reason: TerminationReason
    blocked: bool = False
    tool_call: ToolCallEnvelope | None = None
    tool_decision: ToolDecision | None = None


@dataclass(frozen=True)
class ActResult:
    """act 산출 — side-effect 실행 결과 + 승인대기/degrade/거부 플래그."""

    executed: bool = False
    side_effect: str | None = None
    needs_approval: bool = False
    degraded: bool = False
    denied: bool = False


@dataclass(frozen=True)
class CapabilityTickService:
    """한 capability tick의 sense/decide/act — 포트 전용(프레임워크 독립)."""

    sensor: SensorPort
    model_gateway: ModelGatewayPort
    tool_policy: ToolPolicyGateway

    def sense(
        self, ctx: RunContext, scope: TenantScope, *, sensor: SensorPort | None = None
    ) -> Observation:
        """capability별 sensor로 외부 상태를 관측 — 주입 sensor 우선, 없으면 기본 self.sensor.

        driver가 capability 레지스트리(F-D-4)로 sensor를 선택해 주입한다. 미주입이면 생성 시
        주입된 기본 sensor를 쓴다(Phase 5/6 하위호환).
        """
        return (sensor or self.sensor).observe(ctx.identity, scope)

    def decide(self, ctx: RunContext, observation: Observation) -> DecideResult:
        """PrivacyDecision 포함 모델콜 + budget 강제 + 정책 게이트로 결정을 합성한다."""
        # 예산 게이트 불가 → 가짜 진행 대신 fail-closed(F-D-2 fail-closed와 정합).
        budget = ctx.control.token_budget
        if budget is None:
            raise InvalidValue("RunContext.control.token_budget 미설정 — 예산 게이트 불가")
        # deferrable ④: 관측 신호 0(no-op)이면 결정할 게 없다 → 유료 모델콜 단락 후 완료.
        if not observation.signals:
            return DecideResult(
                model_result=None, termination_reason=TerminationReason.COMPLETED
            )
        request = self._model_request(ctx, observation)
        holder: dict[str, ModelResult] = {}

        def _agent(turn: int) -> PlannedStep:
            # turn 0: 모델콜 정확히 1회(게이트웨이가 privacy/budget/trace 단일 경계 강제).
            if turn == 0:
                holder["result"] = self.model_gateway.complete(request, ctx.policy, budget)
                return PlannedStep(kind="model_turn")
            return PlannedStep(kind="finish")

        loop = run_agent_loop(ctx.control, _agent)
        result = holder.get("result")
        # privacy 미합성/거부 → 게이트웨이 BLOCK → tool 미도달·act 미실행(egress-0).
        if result is not None and result.decision == ModelDecision.BLOCK:
            return DecideResult(
                model_result=result,
                termination_reason=TerminationReason.MODEL_BLOCKED,
                blocked=True,
            )
        if result is not None:
            usage_reason = evaluate_budget(
                ctx.control, model_usage_to_budget_usage(result.usage)
            )
            if usage_reason is not None:
                return DecideResult(model_result=result, termination_reason=usage_reason)
        # budget 소진 등 비정상 종료 → 게이트 미도달.
        if loop.termination_reason is not TerminationReason.COMPLETED:
            return DecideResult(model_result=result, termination_reason=loop.termination_reason)
        # 모델 정상 → tool 의도 구성 → 정책 게이트.
        tool_call = self._tool_intent(ctx, observation)
        if tool_call is None:
            return DecideResult(model_result=result, termination_reason=TerminationReason.COMPLETED)
        decision = self.tool_policy.authorize(tool_call, ctx.policy)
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
        )

    def act(
        self, decide_result: DecideResult, *, executor: SideEffectExecutor | None = None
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
        if decision.kind in _INTERRUPT_KINDS:
            return ActResult(needs_approval=True)  # 승인 전 side-effect 0
        if decision.kind not in _SYNC_KINDS:  # 미지 게이트 kind → fail-closed(가짜 실행 금지).
            raise InvalidValue(f"알 수 없는 게이트 kind: {decision.kind}")
        if decision.kind == "DEGRADE":
            return ActResult(degraded=True)  # 의도적 degrade — executor 불요
        # EXECUTE_SYNC — 실제 executor 필수(가짜 완료 금지, 감사 app-3).
        if executor is None:
            raise ExecutorRequired("EXECUTE_SYNC은 side-effect executor가 필수 (가짜 완료 금지)")
        return ActResult(executed=True, side_effect=executor())

    # ── 내부 헬퍼 ──
    def _model_request(self, ctx: RunContext, observation: Observation) -> ModelRequest:
        """RunContext로 PrivacyDecision 포함 ModelRequest를 구성한다.

        data_class는 capability/sensor에서 파생하고 transfer는 비민감 등급에만 허용한다 —
        일률 'internal/transfer-OK'로 gateway의 데이터분류 게이트(egress)를 무력화하지 않는다.
        민감 등급은 gateway가 redact/block(`_decide`). PrivacyDecision은 gateway BLOCK(privacy
        부재)을 피하되, 실제 egress 허용 여부는 등급으로 결정한다.
        """
        purpose = _CAPABILITY_PURPOSE.get(ctx.capability, "manual_check")
        data_class = self._data_class(ctx, observation)
        transfer_ok = data_class not in _SENSITIVE_CLASSES
        request_id = f"mr:{ctx.identity.run_id}"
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
            prompt_ref=observation.summary_ref,
            privacy_decision=privacy,
        )

    @staticmethod
    def _data_class(ctx: RunContext, observation: Observation) -> _DataClass:
        """sensor 신호(있으면) → capability 분류 → 보수적 confidential 순으로 등급을 정한다."""
        base = _CAPABILITY_DATA_CLASS.get(ctx.capability, "confidential")
        hint = observation.signals.get("data_class")
        if hint in _DATA_CLASSES and _DATA_CLASS_RANK[hint] >= _DATA_CLASS_RANK[base]:
            return cast(_DataClass, hint)
        return base

    def _tool_intent(self, ctx: RunContext, observation: Observation) -> ToolCallEnvelope | None:
        """observation.signals가 제안한 tool 의도를 ToolCallEnvelope로 환원(없으면 no-op)."""
        signals = observation.signals
        tool_name = signals.get("tool_name")
        if not tool_name:
            return None  # read-only/no-op capability — 게이트할 tool 없음
        category_str = signals.get("category", "read")
        if category_str not in _TOOL_CATEGORIES:  # tier처럼 미지 카테고리는 raise(cast 우회 방지).
            raise InvalidValue(f"알 수 없는 tool category: {category_str}")
        category = cast(_ToolCategory, category_str)
        raw_tier = ctx.policy.allowed_tools.get(tool_name)
        tier = (
            ActionRiskTier(raw_tier)
            if raw_tier in _ACTION_RISK_VALUES
            else ActionRiskTier(signals.get("tier", "R1"))
        )
        return ToolCallEnvelope(
            tool_call_id=f"tc:{ctx.identity.run_id}",
            identity=ctx.identity,
            tool_name=tool_name,
            category=category,
            action_risk_tier=tier,
            args_schema_ref=f"schema:{tool_name}",
            arguments={},
            idempotency_key=f"idem:{ctx.identity.run_id}:{tool_name}",
            policy_version=ctx.policy.policy_version,
        )
