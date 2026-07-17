"""실 LangGraph GraphDriver — StateGraph + checkpointer + interrupt/resume (TRAJECTORY B).

Phase A의 seam driver를 실 LangGraph로 교체한다. `/tick`이 호출하는 콜러블 시그니처
(claimed, scope)→DriveOutcome를 유지하므로 run_tick은 무변경으로 실 그래프를 구동한다.
tenant scope가 있으면 `thread_id={tenant_id}:{run_id}`로 체크포인트를 격리한다.
state.next가 비면 완료, 남으면 interrupt(사람 대기)로 판정한다.

체크포인터는 composition root(`build_graph_checkpointer`)에서 주입된다 — state DSN이 있으면
PostgresSaver(크로스-tick durable HITL), 없으면 InMemorySaver로 degrade(운영 실패 시 fail-loud,
감사 F-B). build_ooda_graph/build_hitl_graph의 `checkpointer or InMemorySaver()`는 직접 호출·테스트
기본값일 뿐, production `/tick`은 tenant-bound PostgresSaver를 필수로 받는다.
시크릿/외부 의존은 composition root에서만(여기 import는 infra 한정, domain/application 무참조).

안정성(감사 R3/R6): 외부효과 노드(act)에 transient RetryPolicy, drive()는 recursion_limit를
적용한다. production `/tick`은 factual sensor→typed decision→ModelGateway/ToolPolicyGateway→
real executor 또는 durable HITL/outbox의 active capability graph를 이 driver로 구동한다.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections.abc import Callable
from typing import Any, TypedDict, cast

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, RetryPolicy, interrupt

from src.application.mon03_dossier import DossierDispatcherPort, DossierJobStatus
from src.domain.errors import InvalidValue, RunStopRequested
from src.domain.interfaces.ports import ModelDecision, TenantScope
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.capability_catalog import AGENT_RUN_CAPABILITY_IDS
from src.domain.services.safe_model_data import contains_sensitive_identity_data
from src.infrastructure.app_env import is_prod
from src.infrastructure.runtime.node_safety import (
    GRAPH_TASK_FAILURE_REF,
    VERSION_UNAVAILABLE_FAILURE_REF,
    GraphTransientNodeError,
    checkpoint_failure_reason,
    safe_graph_node,
)
from src.infrastructure.runtime.tick import DriveOutcome

_log = logging.getLogger(__name__)

# 노드 단위 transient 재시도(감사 R3) — 네트워크/timeout 한정. 결정적 예외(ValueError 등)는
# 재시도하지 않아 버그를 은폐하지 않는다(HARNESS_PROTOCOL §7). active graph는 raw 오류를 먼저
# GraphTransientNodeError로 정규화한 뒤, 멱등 carrier 노드에만 native retry를 붙인다.
_TRANSIENT_NODE_ERRORS = (TimeoutError, ConnectionError)
_NODE_RETRY = RetryPolicy(max_attempts=3, retry_on=_TRANSIENT_NODE_ERRORS)
_SAFE_TRANSIENT_NODE_RETRY = RetryPolicy(
    max_attempts=3,
    retry_on=GraphTransientNodeError,
)
_SYNC_EFFECT_MAX_ATTEMPTS = 3

# 그래프 재귀 상한(감사 R6) — 무한루프 차단. invoke config 최상위 키(configurable 밖).
_RECURSION_LIMIT = int(os.environ.get("GRAPH_RECURSION_LIMIT", "50"))

# 외부 dispatch(outbox)가 필요한 tool category (deferrable ③). read/context/driver/domain은
# EXECUTE_SYNC라도 즉시 sync 실행(외부 발신 없음)이라 outbox에 적재하지 않는다 — 불필요한 dispatch
# 행을 만들지 않는다. notify(발신)·commit(집행)·propose(승인 후 집행)만 outbox로 비동기 dispatch.
_OUTBOX_DISPATCH_CATEGORIES: frozenset[str] = frozenset({"notify", "commit", "propose"})
_MAX_CHECKPOINT_SIGNAL_VALUE_LEN = 128
_CHECKPOINT_REF = re.compile(
    r"^[A-Za-z][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]{1,480}$"
)
_CHECKPOINT_DATA_CLASSES = frozenset({"public", "internal", "confidential", "restricted"})
_CHECKPOINT_TRUST_LEVELS = frozenset({"trusted", "reviewed", "untrusted", "blocked"})
_CHECKPOINT_ROW_COUNT = re.compile(r"^(?:0|[1-9][0-9]{0,8})$")
_MAX_CHECKPOINT_FACTS = 20
_MAX_CHECKPOINT_FACT_TEXT_BYTES = 4_000
_TRACE_FAILURE_REASONS = frozenset(
    {"failed", "timed_out", "cancelled", "version_unavailable", "no_progress", "stalled"}
)


def _supports_direct_execution(call: Any, registry: Any) -> bool:
    """Only pure/synchronous categories may reach an in-process adapter."""

    return call.category not in _OUTBOX_DISPATCH_CATEGORIES and call.tool_name in tuple(
        registry.supported_tools
    )


def _checkpoint_ref(value: Any, field: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) > 544
        or not _CHECKPOINT_REF.fullmatch(value)
        or contains_sensitive_identity_data(value)
    ):
        raise ValueError(f"checkpoint {field} must be a bounded opaque reference")
    return value


def _checkpoint_safe_signals(signals: dict[str, Any]) -> dict[str, str]:
    if len(signals) > 16:
        raise ValueError("checkpoint signals exceed the bounded input limit")
    admitted: dict[str, str] = {}
    for key in ("source", "row_count", "data_class"):
        if key not in signals:
            continue
        value = signals[key]
        if not isinstance(value, str) or len(value) > _MAX_CHECKPOINT_SIGNAL_VALUE_LEN:
            raise ValueError(f"checkpoint signal {key} is invalid")
        if key == "source":
            admitted[key] = _checkpoint_ref(value, "signal source")
        elif key == "row_count":
            if not _CHECKPOINT_ROW_COUNT.fullmatch(value):
                raise ValueError("checkpoint signal row_count is invalid")
            admitted[key] = value
        elif key == "data_class":
            if value not in _CHECKPOINT_DATA_CLASSES:
                raise ValueError("checkpoint signal data_class is invalid")
            admitted[key] = value
    return admitted


def _checkpoint_fact(fact: Any) -> dict[str, Any]:
    """Persist authority metadata; omit text-derived digests for sensitive facts."""

    if not isinstance(fact.text, str):
        raise ValueError("checkpoint fact text must be a bounded string")
    encoded = fact.text.encode("utf-8")
    if len(encoded) > _MAX_CHECKPOINT_FACT_TEXT_BYTES:
        raise ValueError("checkpoint fact text exceeds the bounded input limit")
    if fact.data_class not in _CHECKPOINT_DATA_CLASSES:
        raise ValueError("checkpoint fact data_class is invalid")
    if fact.trust_level not in _CHECKPOINT_TRUST_LEVELS:
        raise ValueError("checkpoint fact trust_level is invalid")
    if type(fact.contains_pii) is not bool:
        raise ValueError("checkpoint fact contains_pii must be boolean")
    contains_sensitive_text = fact.contains_pii or contains_sensitive_identity_data(fact.text)
    content_ref = (
        None if contains_sensitive_text else f"sha256:{hashlib.sha256(encoded).hexdigest()}"
    )
    return {
        "fact_ref": _checkpoint_ref(fact.fact_ref, "fact_ref"),
        "content_ref": content_ref,
        "citation_ref": _checkpoint_ref(fact.citation_ref, "citation_ref"),
        "data_class": fact.data_class,
        "trust_level": fact.trust_level,
        "contains_pii": contains_sensitive_text,
    }


def _checkpoint_observation(observation: Any) -> dict[str, Any]:
    if observation.capability not in AGENT_RUN_CAPABILITY_IDS:
        raise ValueError("checkpoint observation capability is invalid")
    if len(observation.facts) > _MAX_CHECKPOINT_FACTS:
        raise ValueError("checkpoint observation facts exceed the bounded input limit")
    facts = [_checkpoint_fact(fact) for fact in observation.facts]
    fact_refs = [fact["fact_ref"] for fact in facts]
    if len(fact_refs) != len(set(fact_refs)):
        raise ValueError("checkpoint observation fact refs must be unique")
    return {
        "capability": observation.capability,
        "summary_ref": _checkpoint_ref(observation.summary_ref, "summary_ref"),
        "signals": _checkpoint_safe_signals(dict(observation.signals)),
        "facts": facts,
    }


def _execute_sync_with_transient_retry(effect: Callable[[], str]) -> str:
    """Retry an idempotent sync effect before emitting its one terminal audit result."""

    for attempt in range(1, _SYNC_EFFECT_MAX_ATTEMPTS + 1):
        try:
            return effect()
        except _TRANSIENT_NODE_ERRORS:
            if attempt == _SYNC_EFFECT_MAX_ATTEMPTS:
                raise RuntimeError("synchronous tool retry exhausted") from None
    raise AssertionError("unreachable")


class OodaState(TypedDict):
    """capability 운영 루프 상태(최소) — Sense→Decide→Act 단계 기록."""

    steps: list[str]
    approved: bool


def _sense(state: OodaState) -> dict[str, Any]:
    return {"steps": [*state["steps"], "sense"]}


def _decide(state: OodaState) -> dict[str, Any]:
    return {"steps": [*state["steps"], "decide"]}


def _act(state: OodaState) -> dict[str, Any]:
    return {"steps": [*state["steps"], "act"]}


def build_ooda_graph(*, checkpointer: Any | None = None) -> Any:
    """완결형 capability 루프 그래프(Sense→Decide→Act) — 자동 실행(HITL 없음)."""
    graph = StateGraph(OodaState)
    graph.add_node("sense", _sense)
    graph.add_node("decide", _decide)
    graph.add_node("act", _act, retry_policy=_NODE_RETRY)  # 외부효과 노드 — transient 재시도
    graph.add_edge(START, "sense")
    graph.add_edge("sense", "decide")
    graph.add_edge("decide", "act")
    graph.add_edge("act", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


def _gate(state: OodaState) -> dict[str, Any]:
    answer = interrupt({"ask": "approve?"})  # 사람 승인 대기(HITL)
    return {"approved": answer == "yes", "steps": [*state["steps"], "gate"]}


def build_hitl_graph(*, checkpointer: Any | None = None) -> Any:
    """HITL 그래프(Sense→승인 게이트→Act) — interrupt에서 멈추고 Command(resume)로 재개."""
    graph = StateGraph(OodaState)
    graph.add_node("sense", _sense)
    graph.add_node("gate", _gate)
    graph.add_node("act", _act, retry_policy=_NODE_RETRY)  # 외부효과 노드 — transient 재시도
    graph.add_edge(START, "sense")
    graph.add_edge("sense", "gate")
    graph.add_edge("gate", "act")
    graph.add_edge("act", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


# ── 통합 capability HITL 그래프 (F-D-3, §2.1.1 INV-2/3/4/5) ──


class CapabilityState(TypedDict, total=False):
    """capability HITL 루프 상태 — **JSON refs만**(INV-4: PolicySnapshot/RunContext 직렬화 금지).

    run_id·tenant_id로 각 super-step이 ctx_resolver에서 frozen RunContext를 재복원한다.
    decide 산출은 JSON 투영(needs_approval·kind·intent)만 싣고 무거운 DTO는 싣지 않는다.
    """

    run_id: str
    tenant_id: str
    steps: list[str]
    observation: dict[str, Any]
    needs_approval: bool
    approved: bool
    blocked: bool
    termination_reason: str
    tool_decision_kind: str | None
    tool_reason: str
    tool_intent: dict[str, Any] | None
    preview_ref: str | None
    approval_request_id: str
    already_consumed: bool
    side_effect_ref: str | None
    async_job_ref: str | None
    memory_proposal_refs: list[str]
    # 정책 스냅샷 pin(deferrable ①, INV-4 sub-clause) — decide(preview) 시점 정책 hash/version을
    # 박아 act(execution) 시점 라이브 정책과 비교, 드리프트면 집행 0(fail-closed). JSON refs만.
    policy_snapshot_hash: str
    policy_version: str


class ExecutionClaim(TypedDict, total=False):
    """Invocation-only queue claim; LangGraph runtime context is not checkpointed."""

    lease_owner: str
    run_version: int


def _capability_gate(state: CapabilityState) -> dict[str, Any]:
    """승인 게이트 — **부작용 0**(INV-5: 모델·executor·outbox 의존 금지).

    needs_approval이면 interrupt로 정지(사람 승인 대기), 아니면 통과(read starvation 방지).
    이 노드는 state 읽기 + interrupt만 한다 — 정적 guard 테스트가 무부작용을 강제한다.
    """
    steps = [*state.get("steps", []), "gate"]
    if not state.get("needs_approval"):
        return {"approved": True, "steps": steps}  # read/no-approval → 즉시 통과
    answer = interrupt({"preview_ref": state.get("preview_ref"), "ask": "approve?"})
    return {"approved": answer == "yes", "steps": steps}


def build_capability_graph(
    *,
    service: Any,
    ctx_resolver: Any,
    scope_factory: Callable[[str], Any],
    approval_stager: Callable[[str, Any, dict[str, Any] | None], str],
    nonce_consumer: Callable[[str, str, Any], bool],
    executor_factory: Callable[[str, Any, dict[str, Any] | None], Callable[[], str]],
    action_exists: Callable[[str, Any, dict[str, Any] | None], bool] | None = None,
    checkpointer: Any | None = None,
    sensor_resolver: Callable[[str], Any] | None = None,
    tool_authorization_store: Any | None = None,
    tool_execution_registry: Any | None = None,
    runtime_tracer: Any | None = None,
    dossier_dispatcher: DossierDispatcherPort | None = None,
    prepared_decision_resolver: Callable[[Any, Any], tuple[Any, dict[str, Any]] | None]
    | None = None,
) -> Any:
    """capability HITL 그래프: sense→decide→gate(interrupt)→[consume_resume→]act.

    브레인(CapabilityTickService)에 위임하는 얇은 어댑터(AD-2). state는 JSON refs만(INV-4),
    각 노드는 ctx_resolver로 frozen RunContext 재복원. gate는 무부작용(INV-5), consume_resume는
    nonce 단일소비(INV-2), act는 run_id 파생 멱등 executor(INV-5). 거부는 END로 terminal(INV-3).
    sensor_resolver(capability)로 sense 노드가 capability별 sensor를 선택(F-D-4 레지스트리, 미주입
    시 service 기본 sensor).
    """
    from src.application.capability_tick import DecideResult
    from src.application.kernel import _INTERRUPT_KINDS, _SYNC_KINDS
    from src.domain.interfaces.ports import (
        ActionRiskTier,
        Observation,
        TerminationReason,
        ToolCallEnvelope,
        ToolDecision,
    )

    def _resolve_context(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
        node_name: str,
    ) -> tuple[Any, Any]:
        scope = scope_factory(state["tenant_id"])
        claim = runtime.context or {}
        owner = claim.get("lease_owner")
        version = claim.get("run_version")
        # Capability nodes are acyclic and execute at most once per run.  Do not use
        # LangGraph's attempt task id here: native retries may allocate a new one,
        # which would turn one logical model/child call into multiple durable calls.
        model_call_id = f"{state['run_id']}:{node_name}"
        ctx = ctx_resolver.resolve(
            state["run_id"],
            scope,
            lease_owner=owner if isinstance(owner, str) and owner else None,
            run_version=version if type(version) is int else None,
            model_call_id=model_call_id,
        )
        return scope, ctx

    observation_cache: dict[tuple[str, str], Observation] = {}

    def _admit_observation(
        observation: Observation,
        expected_capability: str,
    ) -> Observation:
        if (
            expected_capability not in AGENT_RUN_CAPABILITY_IDS
            or observation.capability != expected_capability
        ):
            raise ValueError("sensor observation capability does not match frozen runtime")
        _checkpoint_observation(observation)
        return Observation(
            capability=observation.capability,
            summary_ref=observation.summary_ref,
            signals=_checkpoint_safe_signals(dict(observation.signals)),
            facts=tuple(observation.facts),
        )

    def _observation_for_state(
        state: CapabilityState,
        scope: Any,
        ctx: Any,
    ) -> Observation:
        key = (state["tenant_id"], state["run_id"])
        checkpoint_capability = state["observation"].get("capability")
        if checkpoint_capability != ctx.capability:
            raise RuntimeError("checkpoint observation capability does not match frozen runtime")
        observation = observation_cache.get(key)
        if observation is None:
            checkpoint_facts = state["observation"].get("facts", ())
            if any(
                fact.get("contains_pii") is True or fact.get("content_ref") is None
                for fact in checkpoint_facts
                if isinstance(fact, dict)
            ):
                raise RuntimeError(
                    "sensitive checkpoint observation cannot be rehydrated without its "
                    "ephemeral fact text"
                )
            sensor = sensor_resolver(ctx.capability) if sensor_resolver else None
            observation = _admit_observation(
                service.sense(ctx, scope, sensor=sensor),
                ctx.capability,
            )
            observation_cache[key] = observation
        if _checkpoint_observation(observation) != state["observation"]:
            observation_cache.pop(key, None)
            raise RuntimeError("checkpoint observation content is no longer available")
        return observation

    def _sense(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        scope, ctx = _resolve_context(state, runtime, "sense")
        if runtime_tracer is not None:
            runtime_tracer.record(ctx, "agent.run", "run:start")
        sensor = sensor_resolver(ctx.capability) if sensor_resolver else None
        obs = _admit_observation(
            service.sense(ctx, scope, sensor=sensor),
            ctx.capability,
        )
        if runtime_tracer is not None:
            runtime_tracer.record(
                ctx,
                "agent.step",
                "step:sense",
                payload_ref=obs.summary_ref,
            )
        observation_cache[(state["tenant_id"], state["run_id"])] = obs
        return {
            "observation": _checkpoint_observation(obs),
            "steps": [*state.get("steps", []), "sense"],
        }

    def _decide(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        scope, ctx = _resolve_context(state, runtime, "decide")
        prepared = (
            prepared_decision_resolver(ctx, scope)
            if prepared_decision_resolver is not None
            else None
        )
        prepared_intent: dict[str, Any] = {}
        if prepared is not None:
            dr, prepared_intent = prepared
            observation_cache.pop((state["tenant_id"], state["run_id"]), None)
            memory_proposal_refs: tuple[str, ...] = ()
        else:
            observation = _observation_for_state(state, scope, ctx)
            observation_cache.pop((state["tenant_id"], state["run_id"]), None)
            has_context = bool(observation.signals or observation.facts)
            if runtime_tracer is not None and has_context:
                runtime_tracer.record(
                    ctx,
                    "privacy.policy_decision",
                    "model:privacy",
                )
                runtime_tracer.record(ctx, "redaction.apply", "model:redaction")
            try:
                dr = service.decide(ctx, observation)
            except Exception as exc:
                if runtime_tracer is not None:
                    runtime_tracer.record(
                        ctx,
                        "guardrail.block",
                        f"decide:error:{type(exc).__name__}",
                    )
                raise
            memory_proposal_refs = service.propose_memory(ctx, dr)
        if runtime_tracer is not None and dr.model_result is not None:
            result = dr.model_result
            cost_resolver = getattr(runtime_tracer, "model_cost_ref", None)
            request_ids = result.model_request_ids or (result.request_id,)
            cost_refs: list[tuple[str, str]] = []
            for request_id in request_ids:
                cost_ref = (
                    cost_resolver(ctx, request_id)
                    if callable(cost_resolver)
                    else f"model-budget:{request_id}"
                )
                if cost_ref is None:
                    if result.decision is not ModelDecision.BLOCK:
                        raise RuntimeError("model turn is missing durable cost evidence")
                    continue
                cost_refs.append((request_id, cost_ref))
            for request_id, cost_ref in cost_refs:
                runtime_tracer.record(
                    ctx,
                    "model.turn",
                    f"model:{request_id}",
                    payload_ref=result.output_ref,
                    cost_ref=cost_ref,
                )
            if cost_refs:
                runtime_tracer.record(
                    ctx,
                    "output.sanitize",
                    f"output:{result.request_id}",
                    payload_ref=result.output_ref,
                )
                runtime_tracer.record(
                    ctx,
                    "eval.sample_decision",
                    f"eval-decision:{result.request_id}",
                )
        if runtime_tracer is not None and (
            dr.blocked or dr.termination_reason.value in {"policy_denied", "budget_exhausted"}
        ):
            runtime_tracer.record(
                ctx,
                "guardrail.block",
                f"guardrail:{dr.termination_reason.value}",
            )
        if runtime_tracer is not None and dr.tool_call is not None:
            runtime_tracer.record(
                ctx,
                "tool.call",
                f"tool:{dr.tool_call.tool_call_id}",
                payload_ref=dr.tool_call.input_payload_ref,
            )
        approves = dr.tool_decision is not None and dr.tool_decision.kind in _INTERRUPT_KINDS
        intent = None
        if dr.tool_call is not None:
            requester_actor_id = (
                ctx.identity.caller_actor_id
                if ctx.identity.auth_type == "on_behalf_of"
                else ctx.identity.actor_id
            )
            if approves and (
                not requester_actor_id
                or (ctx.identity.auth_type == "on_behalf_of" and not ctx.identity.caller_actor_id)
            ):
                raise InvalidValue("tool approval requires a durable requester identity")
            authorization_ref = None
            if tool_authorization_store is not None and dr.tool_decision is not None:
                scope = scope_factory(state["tenant_id"])
                authorization_ref = tool_authorization_store.put(
                    dr.tool_call, dr.tool_decision, ctx, scope
                )
            intent = {
                "tool_name": dr.tool_call.tool_name,
                "category": dr.tool_call.category,
                "tier": dr.tool_call.action_risk_tier.value,
                "idempotency_key": dr.tool_call.idempotency_key,
                "requester_actor_id": requester_actor_id,
                "auth_type": ctx.identity.auth_type,
                "caller_actor_id": ctx.identity.caller_actor_id or "",
                "store_id": ctx.identity.store_id or "",
                "required_approval_role": (
                    dr.tool_decision.required_approval_role if dr.tool_decision else None
                )
                or "tenant",
                "tool_call_id": dr.tool_call.tool_call_id,
                "preview_ref": (dr.tool_decision.preview_ref if dr.tool_decision else None)
                or dr.tool_call.tool_call_id,
                "payload_ref": authorization_ref
                or dr.tool_call.input_payload_ref
                or f"act:{ctx.identity.run_id}",
                "authorization_ref": authorization_ref,
                "outbox_idempotency_key": f"act:{ctx.identity.run_id}",
                "job_type": (
                    "sandbox_execute"
                    if dr.tool_call.tool_name == "sandbox_execute"
                    else "capability_act"
                ),
                "requires_approval": "true" if approves else "false",
            }
            if prepared_intent:
                allowed_prepared_keys = {
                    "aggregate_steps",
                    "execute_before",
                    "job_type",
                    "outbox_idempotency_key",
                    "payload_ref",
                    "preview_ref",
                }
                if set(prepared_intent).difference(allowed_prepared_keys):
                    raise InvalidValue("prepared decision attempted to replace runtime authority")
                intent.update(prepared_intent)
            # Tests and non-durable local graphs may omit the authorization store. In that
            # case the exact typed envelope is still checkpointed, never a model-owned
            # category/risk binding. Production always uses the immutable PG carrier.
            if authorization_ref is None:
                intent.update(
                    {
                        "args_schema_ref": dr.tool_call.args_schema_ref,
                        "arguments": dict(dr.tool_call.arguments),
                        "input_schema_hash": dr.tool_call.input_schema_hash,
                        "input_payload_ref": dr.tool_call.input_payload_ref,
                        "evidence_refs": list(dr.tool_call.evidence_refs),
                        "decision": {
                            "kind": dr.tool_decision.kind if dr.tool_decision else None,
                            "reason": dr.tool_decision.reason if dr.tool_decision else "",
                            "preview_ref": dr.tool_decision.preview_ref
                            if dr.tool_decision
                            else None,
                            "required_approval_role": dr.tool_decision.required_approval_role
                            if dr.tool_decision
                            else None,
                            "audit_ref": dr.tool_decision.audit_ref if dr.tool_decision else None,
                            "rate_limit_key": dr.tool_decision.rate_limit_key
                            if dr.tool_decision
                            else None,
                            "sanitizer_policy_ref": dr.tool_decision.sanitizer_policy_ref
                            if dr.tool_decision
                            else None,
                            "output_schema_hash": dr.tool_decision.output_schema_hash
                            if dr.tool_decision
                            else None,
                            "degraded_reason": dr.tool_decision.degraded_reason
                            if dr.tool_decision
                            else None,
                        },
                    }
                )
        return {
            "needs_approval": approves,
            "blocked": dr.blocked,
            "termination_reason": dr.termination_reason.value,
            "tool_decision_kind": dr.tool_decision.kind if dr.tool_decision else None,
            "tool_reason": dr.tool_decision.reason if dr.tool_decision else "",
            "tool_intent": intent,
            "preview_ref": (
                dr.tool_decision.preview_ref if (approves and dr.tool_decision) else None
            ),
            # ① preview 시점 정책 pin — act가 execution 시점 라이브 정책과 대조(드리프트 감지).
            "policy_snapshot_hash": ctx.policy.snapshot_hash,
            "policy_version": ctx.policy.policy_version,
            "memory_proposal_refs": list(memory_proposal_refs),
            "steps": [*state.get("steps", []), "decide"],
        }

    def _enqueue_dossier(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        """Enqueue ref-only MON-03 research while the parent queue claim is live."""

        scope, ctx = _resolve_context(state, runtime, "enqueue_dossier")
        if dossier_dispatcher is None:
            return {"steps": [*state.get("steps", []), "enqueue_dossier:skipped"]}
        observation = _observation_for_state(state, scope, ctx)
        try:
            request = service.prepare_model_request(ctx, observation)
            job_ref = dossier_dispatcher.enqueue(
                ctx=ctx,
                observation=observation,
                request=request,
                scope=scope,
                parent_step_id="capability:enqueue-dossier",
            )
        except Exception:
            observation_cache.pop((state["tenant_id"], state["run_id"]), None)
            raise
        if job_ref is not None:
            observation_cache.pop((state["tenant_id"], state["run_id"]), None)
        if runtime_tracer is not None and job_ref is not None:
            runtime_tracer.record(
                ctx,
                "agent.step",
                f"deep-agent:enqueue:{ctx.identity.run_id}",
                payload_ref=job_ref,
            )
        return {
            "async_job_ref": job_ref,
            "termination_reason": TerminationReason.COMPLETED.value,
            "steps": [*state.get("steps", []), "enqueue_dossier"],
        }

    def _stage(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        # gate 이전 단계 — needs_approval이면 approval_requests를 멱등 생성(INV-5: gate는 순수,
        # 승인행 생성은 별도 stage 노드 책임). resume 시엔 gate만 재실행돼 stage는 1회만 돈다.
        scope, ctx = _resolve_context(state, runtime, "stage")
        if not state.get("needs_approval"):
            return {"steps": [*state.get("steps", []), "stage"]}
        approval_request_id = approval_stager(state["run_id"], scope, state.get("tool_intent"))
        if runtime_tracer is not None:
            runtime_tracer.record(
                ctx,
                "approval.gate",
                f"approval:{approval_request_id}:pending",
                payload_ref=f"approval:{approval_request_id}",
            )
        return {
            "approval_request_id": approval_request_id,
            "steps": [*state.get("steps", []), "stage"],
        }

    def _gate(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        _, ctx = _resolve_context(state, runtime, "gate")
        result = _capability_gate(state)
        if runtime_tracer is not None and state.get("needs_approval"):
            decision = "approved" if result.get("approved") else "rejected"
            approval_id = state.get("approval_request_id", "missing")
            runtime_tracer.record(
                ctx,
                "approval.gate",
                f"approval:{approval_id}:{decision}",
                payload_ref=f"approval:{approval_id}",
            )
        return result

    def _consume_resume(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        scope, _ = _resolve_context(state, runtime, "consume_resume")
        # graph_resumes UNIQUE 단일소비(INV-2): True=이번에 소비, False=이미 소비(act 우회).
        consumed_now = nonce_consumer(state["run_id"], state["approval_request_id"], scope)
        action_done = False
        if not consumed_now:
            action_done = (
                action_exists(state["run_id"], scope, state.get("tool_intent"))
                if action_exists is not None
                else False
            )
        return {
            "already_consumed": action_done,
            "steps": [*state.get("steps", []), "consume_resume"],
        }

    def _act(
        state: CapabilityState,
        runtime: Runtime[ExecutionClaim],
    ) -> dict[str, Any]:
        scope, ctx = _resolve_context(state, runtime, "act")
        # ① snapshot 정합(INV-4): preview pin과 durable policy가 다르면 집행 0(fail-closed).
        # 정상 resume은 같은 stored snapshot을 복원하며, 손상/잘못된 resolver만 terminal로 종료한다.
        pinned = state.get("policy_snapshot_hash")
        if pinned is not None:
            if pinned != ctx.policy.snapshot_hash:
                if runtime_tracer is not None:
                    runtime_tracer.record(ctx, "guardrail.block", "act:policy-drift")
                return {
                    "side_effect_ref": None,
                    "termination_reason": TerminationReason.POLICY_DRIFT.value,
                    "steps": [*state.get("steps", []), "act:drift_blocked"],
                }
        intent = state.get("tool_intent") or {}
        call = None
        decision = None
        authorization_ref = intent.get("authorization_ref")
        if authorization_ref and tool_authorization_store is not None:
            stored = tool_authorization_store.load(authorization_ref, ctx, scope)
            call, decision = stored.call, stored.decision
        elif intent.get("tool_name"):
            call = ToolCallEnvelope(
                tool_call_id=str(intent["tool_call_id"]),
                identity=ctx.identity,
                tool_name=str(intent["tool_name"]),
                category=intent["category"],
                action_risk_tier=ActionRiskTier(intent["tier"]),
                args_schema_ref=str(intent.get("args_schema_ref") or "schema:missing"),
                arguments=intent.get("arguments") or {},
                idempotency_key=str(intent["idempotency_key"]),
                policy_version=ctx.policy.policy_version,
                input_schema_hash=intent.get("input_schema_hash"),
                input_payload_ref=intent.get("input_payload_ref"),
                evidence_refs=tuple(intent.get("evidence_refs") or ()),
            )
            raw_decision = intent.get("decision")
            if isinstance(raw_decision, dict) and raw_decision.get("kind"):
                decision = ToolDecision(**raw_decision)
        if decision is None:
            kind = state.get("tool_decision_kind")
            decision = (
                ToolDecision(kind=cast(Any, kind), reason=state.get("tool_reason", ""))
                if kind
                else None
            )
        decide_result = DecideResult(
            model_result=None,
            termination_reason=TerminationReason(state["termination_reason"]),
            blocked=state.get("blocked", False),
            tool_call=call,
            tool_decision=decision,
        )
        fallback_executor = executor_factory(state["run_id"], scope, state.get("tool_intent"))

        def _execute_once() -> str:
            if call is not None and tool_execution_registry is not None:
                if _supports_direct_execution(call, tool_execution_registry):
                    tool_result = tool_execution_registry.execute(
                        call,
                        scope,
                        context=ctx,
                        decision=decision,
                    )
                    if not tool_result.success or not tool_result.payload_ref:
                        raise RuntimeError(tool_result.error or "tool execution failed without ref")
                    return tool_result.payload_ref
            return fallback_executor()

        def _execute() -> str:
            return _execute_sync_with_transient_retry(_execute_once)

        try:
            result = service.act(
                decide_result,
                executor=_execute,
                approved=bool(state.get("approved") and state.get("needs_approval")),
                async_result_pending=bool(
                    call is not None and call.category in _OUTBOX_DISPATCH_CATEGORIES
                ),
            )
        except Exception as exc:
            if runtime_tracer is not None:
                runtime_tracer.record(
                    ctx,
                    "guardrail.block",
                    f"act:error:{type(exc).__name__}",
                )
            raise
        if runtime_tracer is not None and result.executed:
            runtime_tracer.record(
                ctx,
                "driver.call",
                f"driver:{(call.tool_call_id if call is not None else state['run_id'])}",
                payload_ref=result.side_effect,
            )
        return {"side_effect_ref": result.side_effect, "steps": [*state.get("steps", []), "act"]}

    def _route_after_gate(state: CapabilityState) -> str:
        if state.get("needs_approval"):
            return "consume_resume" if state.get("approved") else END  # 승인→소비 / 거부→END(INV-3)
        # 비승인: 집행 대상(_SYNC_KINDS)만 act, DENY/blocked/budget/no-tool은 END(act 미도달).
        return "act" if state.get("tool_decision_kind") in _SYNC_KINDS else END

    def _route_after_dossier(state: CapabilityState) -> str:
        return END if state.get("async_job_ref") else "decide"

    def _route_after_consume(state: CapabilityState) -> str:
        return END if state.get("already_consumed") else "act"  # 재소비 → act 우회(INV-2)

    graph = StateGraph(CapabilityState, context_schema=ExecutionClaim)
    # sense는 attempt별 policy result audit, decide는 provider replay claim, gate는
    # interrupt, act는 effect-level retry를 각각 소유한다. 노드 전체를 다시 실행하면
    # audit/claim/effect가 중복될 수 있으므로 native retry를 붙이지 않는다.
    graph.add_node("sense", safe_graph_node("capability:sense", _sense))
    # The three retried carriers have durable idempotency: child enqueue key,
    # approval UNIQUE key, and single-use resume nonce plus action reconciliation.
    graph.add_node(
        "enqueue_dossier",
        safe_graph_node("capability:enqueue_dossier", _enqueue_dossier),
        retry_policy=_SAFE_TRANSIENT_NODE_RETRY,
    )
    graph.add_node("decide", safe_graph_node("capability:decide", _decide))
    graph.add_node(
        "stage",
        safe_graph_node("capability:stage", _stage),
        retry_policy=_SAFE_TRANSIENT_NODE_RETRY,
    )
    graph.add_node("gate", safe_graph_node("capability:gate", _gate))
    graph.add_node(
        "consume_resume",
        safe_graph_node("capability:consume_resume", _consume_resume),
        retry_policy=_SAFE_TRANSIENT_NODE_RETRY,
    )
    graph.add_node(
        "act",
        safe_graph_node("capability:act", _act),
    )
    graph.add_edge(START, "sense")
    graph.add_edge("sense", "enqueue_dossier")
    graph.add_conditional_edges("enqueue_dossier", _route_after_dossier, ["decide", END])
    graph.add_edge("decide", "stage")
    graph.add_edge("stage", "gate")
    graph.add_conditional_edges("gate", _route_after_gate, ["consume_resume", "act", END])
    graph.add_conditional_edges("consume_resume", _route_after_consume, ["act", END])
    graph.add_edge("act", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


class GraphRunDriver:
    """compiled StateGraph를 /tick driver 시그니처로 감싼다 — (claimed, scope)→DriveOutcome.

    크로스-tick durable HITL: interrupt에서 멈춘 run은 다음 tick(혹은 새 프로세스)이 재claim한다.
    재구동 시 `resume_resolver(run_id, scope)`로 승인 결정을 조회 — 결정이 있으면 Command(resume),
    없으면(아직 미승인) 그래프를 다시 invoke하지 않고 대기 유지(durable interrupt 보존). 결정 소스는
    composition root에서 주입한다(승인 테이블 reader 등) — 본 클래스는 그 seam만 제공한다.
    """

    def __init__(
        self,
        graph: Any,
        *,
        initial_state: dict[str, Any] | None = None,
        resume_resolver: Callable[[str, Any], Any] | None = None,
        seed_identity: bool = False,
        runtime_tracer: Any | None = None,
        async_job_resolver: Callable[[str, str], DossierJobStatus] | None = None,
        runtime_preflight: Callable[[str, str | None, str | None, int | None], Any] | None = None,
    ) -> None:
        self._graph = graph
        self._initial = initial_state or {"steps": [], "approved": False}
        self._resume_resolver = resume_resolver
        # capability 그래프는 초기 state에 run_id/tenant_id가 필요(노드가 ctx_resolver로 재해결).
        self._seed_identity = seed_identity
        self._runtime_tracer = runtime_tracer
        self._async_job_resolver = async_job_resolver
        self._runtime_preflight = runtime_preflight

    def __call__(self, claimed: Any, scope: Any) -> DriveOutcome:
        resume = self._resume_resolver(claimed.run_id, scope) if self._resume_resolver else None
        lease_owner = getattr(claimed, "lease_owner", None)
        tenant_id = getattr(scope, "tenant_id", None)
        try:
            outcome = self.drive(
                claimed.run_id,
                resume=resume,
                tenant_id=tenant_id,
                lease_owner=lease_owner or None,
                run_version=claimed.run_version if lease_owner else None,
            )
        except Exception as exc:
            if self._runtime_tracer is not None and tenant_id:
                try:
                    self._runtime_tracer.record_run(
                        claimed.run_id,
                        tenant_id,
                        "guardrail.block",
                        f"driver:error:{claimed.run_version}:{type(exc).__name__}",
                    )
                    self._runtime_tracer.record_run(
                        claimed.run_id,
                        tenant_id,
                        "trace.persist",
                        f"driver:error:{claimed.run_version}:persist",
                    )
                except Exception:
                    _log.exception("runtime trace failed while recording graph failure")
            raise
        if self._runtime_tracer is not None and tenant_id:
            if outcome.done and outcome.termination_reason in _TRACE_FAILURE_REASONS:
                self._runtime_tracer.record_run(
                    claimed.run_id,
                    tenant_id,
                    "guardrail.block",
                    f"driver:{claimed.run_version}:{outcome.event_name}:failed",
                )
            self._runtime_tracer.record_run(
                claimed.run_id,
                tenant_id,
                "trace.persist",
                f"driver:{claimed.run_version}:{outcome.event_name}:persist",
                payload_ref=outcome.payload_ref,
            )
            validator = getattr(self._runtime_tracer, "validate_terminal", None)
            if callable(validator) and (
                outcome.done or outcome.termination_reason == "waiting_approval"
            ):
                validator(claimed.run_id, tenant_id, outcome.termination_reason)
        return outcome

    def close(self) -> None:
        """Release a tenant-bound checkpointer connection owned by this driver."""
        checkpointer = getattr(
            self._graph, "checkpointer", getattr(self._graph, "_checkpointer", None)
        )
        conn = getattr(checkpointer, "conn", None)
        if conn is not None and not getattr(conn, "closed", False):
            conn.close()

    @staticmethod
    def _thread_id(run_id: str, tenant_id: str | None) -> str:
        """checkpoint thread 키 — 테넌트 제공 시 '{tenant_id}:{run_id}'로 격리(PLAN_34 A.5·D34-8).

        scope 없으면 run_id 그대로(하위호환). 동일 run_id라도 테넌트가 다르면 독립 thread.
        """
        return f"{tenant_id}:{run_id}" if tenant_id else run_id

    def drive(
        self,
        run_id: str,
        *,
        resume: Any | None = None,
        tenant_id: str | None = None,
        lease_owner: str | None = None,
        run_version: int | None = None,
    ) -> DriveOutcome:
        """run을 interrupt/완료까지 구동 — INV-1 fresh/completed/interrupted 3분기(§2.1.1).

          · interrupted(next!=()): 승인 대기 — 결정 없으면 보존(재invoke 0), 있으면 resume.
          · completed(history존재 ∧ next==()): 이미 완료. 크래시창(invoke commit 후 complete
            전 사망)에서 재claim돼도 재invoke/재시드 금지 — 멱등 done(중복 모델콜·effect 0).
          · never-run(created_at None ∧ next==()): 최초 — fresh 초기 입력 invoke.
        `next`만으론 never-run·completed가 둘 다 ()라 구별 불가 → created_at으로 분기.
        """
        if self._runtime_preflight is not None:
            try:
                self._runtime_preflight(run_id, tenant_id, lease_owner, run_version)
            except RunStopRequested:
                return DriveOutcome(
                    done=True,
                    event_name="runtime.stop.requested",
                    termination_reason="cancelled",
                )
            except VersionUnavailable:
                return DriveOutcome(
                    done=True,
                    event_name="runtime.version_unavailable",
                    payload_ref=VERSION_UNAVAILABLE_FAILURE_REF,
                    termination_reason="version_unavailable",
                )
        configurable: dict[str, Any] = {"thread_id": self._thread_id(run_id, tenant_id)}
        config = {
            "configurable": configurable,
            "recursion_limit": _RECURSION_LIMIT,  # 무한루프 차단(감사 R6) — 최상위 키
        }
        runtime_context: ExecutionClaim | None = None
        if lease_owner and type(run_version) is int:
            runtime_context = {"lease_owner": lease_owner, "run_version": run_version}
        snapshot = self._graph.get_state(config)
        if snapshot.next:
            failure = self._snapshot_failure(snapshot)
            if failure is not None:
                return failure
            if self._snapshot_has_interrupt(snapshot):
                if resume is None:
                    return DriveOutcome(  # 미승인 — durable interrupt 보존, 진행 0
                        done=False,
                        event_name="graph.waiting",
                        termination_reason="waiting_approval",
                    )
                payload: Any = Command(resume=resume)
            else:
                payload = None
        elif snapshot.created_at is not None:
            # INV-1: history는 있는데 next==() → 이미 완료. 재invoke 없이 멱등 종료(re-seed 차단).
            return self._terminal_outcome(snapshot.values, tenant_id=tenant_id)
        else:
            payload = dict(self._initial)
            if self._seed_identity:  # capability 그래프 — 노드가 쓸 run/tenant 식별자 시드
                payload["run_id"] = run_id
                payload["tenant_id"] = tenant_id or ""
        try:
            if runtime_context is None:
                self._graph.invoke(payload, config)
            else:
                self._graph.invoke(payload, config, context=runtime_context)
        except Exception:
            # LangGraph persists a failed task before ``invoke`` re-raises it.  Close
            # only our sanitized node failures in this tick; raw/unpersisted errors
            # remain visible to the caller.
            try:
                failure = self._snapshot_failure(self._graph.get_state(config))
            except Exception:
                failure = None
            if failure is not None:
                return failure
            raise
        final = self._graph.get_state(config)
        if final.next:
            failure = self._snapshot_failure(final)
            if failure is not None:
                return failure
            if not self._snapshot_has_interrupt(final):
                return DriveOutcome(
                    done=False,
                    event_name="graph.pending",
                    termination_reason="running",
                )
            return DriveOutcome(
                done=False,
                event_name="graph.interrupted",
                termination_reason="waiting_approval",
            )
        return self._terminal_outcome(final.values, tenant_id=tenant_id)

    @staticmethod
    def _snapshot_has_interrupt(snapshot: Any) -> bool:
        if getattr(snapshot, "interrupts", ()):
            return True
        return any(getattr(task, "interrupts", ()) for task in getattr(snapshot, "tasks", ()))

    @staticmethod
    def _snapshot_failure(snapshot: Any) -> DriveOutcome | None:
        for task in getattr(snapshot, "tasks", ()):
            error = getattr(task, "error", None)
            if error is not None:
                reason = checkpoint_failure_reason(error)
                if reason is not None:
                    # 종료 전 반드시 표면화 — sanitized 메시지(노드명 포함)만 담겨 PII 무해.
                    # 이 로그가 없으면 일시 인프라 오류가 무음으로 terminal 전이돼 진단 불가.
                    _log.warning("graph task failure terminalizes run as %s: %s", reason, error)
                if reason == "version_unavailable":
                    return DriveOutcome(
                        done=True,
                        event_name="runtime.version_unavailable",
                        payload_ref=VERSION_UNAVAILABLE_FAILURE_REF,
                        termination_reason="version_unavailable",
                    )
                if reason == "failed":
                    return DriveOutcome(
                        done=True,
                        event_name="graph.failed",
                        payload_ref=GRAPH_TASK_FAILURE_REF,
                        termination_reason="failed",
                    )
                if reason == "cancelled":
                    return DriveOutcome(
                        done=True,
                        event_name="runtime.stop.requested",
                        termination_reason="cancelled",
                    )
        return None

    def _terminal_outcome(
        self,
        values: dict[str, Any],
        *,
        tenant_id: str | None,
    ) -> DriveOutcome:
        """완료 체크포인트 값 → terminal DriveOutcome (INV-1 멱등 종료·INV-3 거부 공용).

        needs_approval인데 미승인으로 END 도달 → 거부(APPROVAL_REJECTED). 그 외엔 decide가 기록한
        termination_reason을 그대로 전달한다 — budget_exhausted 등 비정상 종료를 거짓 'completed'로
        덮지 않는다(queue.complete가 실 사유를 기록).
        """
        if values.get("needs_approval") and not values.get("approved"):
            return DriveOutcome(
                done=True, event_name="graph.rejected", termination_reason="approval_rejected"
            )
        async_job_ref = values.get("async_job_ref")
        if async_job_ref and self._async_job_resolver is None:
            return DriveOutcome(
                done=True,
                event_name="deep_agent.status_unavailable",
                payload_ref=str(async_job_ref),
                termination_reason="failed",
            )
        if async_job_ref and self._async_job_resolver is not None:
            if not tenant_id:
                raise InvalidValue("async child status resolution requires tenant scope")
            try:
                child = self._async_job_resolver(str(async_job_ref), tenant_id)
            except KeyError:
                return DriveOutcome(
                    done=True,
                    event_name="deep_agent.failed",
                    payload_ref=str(async_job_ref),
                    termination_reason="failed",
                )
            if child.status in {"queued", "running"}:
                return DriveOutcome(
                    done=False,
                    event_name="deep_agent.pending",
                    payload_ref=str(async_job_ref),
                    termination_reason="running",
                )
            if child.status == "completed":
                return DriveOutcome(
                    done=True,
                    event_name="deep_agent.completed",
                    payload_ref=str(async_job_ref),
                    termination_reason="completed",
                )
            return DriveOutcome(
                done=True,
                event_name=f"deep_agent.{child.status}",
                payload_ref=str(async_job_ref),
                termination_reason=child.status,
            )
        reason = values.get("termination_reason") or "completed"
        event = "graph.completed" if reason == "completed" else "graph.terminated"
        memory_refs = values.get("memory_proposal_refs") or ()
        payload_ref = (
            async_job_ref or values.get("side_effect_ref") or next(iter(memory_refs), None)
        )
        return DriveOutcome(
            done=True,
            event_name=event,
            payload_ref=payload_ref,
            termination_reason=reason,
        )


def build_capability_driver(
    *,
    service: Any,
    ctx_resolver: Any,
    conn_factory: Callable[[], Any],
    checkpointer: Any | None = None,
    scope_factory: Callable[[str], Any] | None = None,
    sensor_resolver: Callable[[str], Any] | None = None,
    tool_authorization_store: Any | None = None,
    tool_execution_registry: Any | None = None,
    runtime_tracer: Any | None = None,
    dossier_dispatcher: DossierDispatcherPort | None = None,
    prepared_decision_resolver: Callable[[Any, Any], tuple[Any, dict[str, Any]] | None]
    | None = None,
) -> GraphRunDriver:
    """capability HITL 그래프 + PG durable 어댑터를 /tick driver로 조립 (F-D-3 6.4 · F-D-4).

    PG 백킹: `PostgresApprovalStager`(승인행 멱등)·`PostgresResumeNonceConsumer`(graph_resumes 단일
    소비, INV-2)·`OutboxService`(run_id 파생 멱등 enqueue, INV-5)·`PostgresApprovalDecisionReader`
    (tri-state resume_resolver, INV-3). model_gateway는 `service`에 주입, sensor는 `sensor_resolver`
    (capability 레지스트리, 미주입 시 service 기본). 무조건-interrupt 아님 — read는 즉시 완료.
    """
    from src.infrastructure.kernel.approval_reader import (
        PostgresApprovalDecisionReader,
        PostgresApprovalStager,
    )
    from src.infrastructure.kernel.run_state_store import (
        PostgresResumeNonceConsumer,
        PostgresRunStateStore,
    )
    from src.infrastructure.outbox.worker import OutboxService
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    factory = scope_factory or GucTenantScope
    outbox = OutboxService(conn_factory)
    stager = PostgresApprovalStager(conn_factory)
    nonce_consumer = PostgresResumeNonceConsumer(PostgresRunStateStore(conn_factory))
    reader = PostgresApprovalDecisionReader(conn_factory)

    def executor_factory(
        run_id: str, scope: Any, intent: dict[str, Any] | None
    ) -> Callable[[], str]:
        category = (intent or {}).get("category", "")

        def _enqueue() -> str:
            # ③: 비dispatch sync(read/context/driver/domain)는 즉시 실행 — outbox 미적재.
            if category not in _OUTBOX_DISPATCH_CATEGORIES:
                raise RuntimeError(
                    f"no real executor is registered for {(intent or {}).get('tool_name', 'tool')}"
                )
            # run_id 파생 결정적 멱등키(INV-5) — 재시도/재구동에도 outbox 1행. 중복=None→키 참조.
            if (intent or {}).get("requires_approval") != "true":
                authorization_ref = (intent or {}).get("authorization_ref")
                if not authorization_ref and is_prod():
                    raise RuntimeError(
                        "production async tool requires a durable authorization carrier"
                    )
                payload_ref = authorization_ref or f"act:{run_id}"
                ref = outbox.enqueue(
                    idempotency_key=f"act:{run_id}",
                    job_type="capability_act",
                    payload_ref=payload_ref,
                    scope=scope,
                    run_id=run_id,
                )
                return ref or payload_ref
            ref = outbox.approval_outbox_ref(run_id, scope)
            if ref is None:
                raise RuntimeError("approved runtime action is missing its linked outbox row")
            return ref

        return _enqueue

    def action_exists(run_id: str, scope: Any, intent: dict[str, Any] | None) -> bool:
        category = (intent or {}).get("category", "")
        if category not in _OUTBOX_DISPATCH_CATEGORIES:
            # A consumed resume nonce is not proof of side-effect completion. Real
            # synchronous handlers own their idempotency key and may safely replay.
            return False
        if (intent or {}).get("requires_approval") == "true":
            return outbox.approval_outbox_ref(run_id, scope) is not None
        with conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM outbox WHERE idempotency_key = %s LIMIT 1",
                    (f"act:{run_id}",),
                )
                return cur.fetchone() is not None

    def resume_resolver(run_id: str, scope: Any) -> Any:
        return reader.decision_for_run(run_id, scope)

    def runtime_preflight(
        run_id: str,
        tenant_id: str | None,
        lease_owner: str | None,
        run_version: int | None,
    ) -> None:
        if not tenant_id:
            raise VersionUnavailable("capability runtime requires tenant scope")
        ctx_resolver.resolve(
            run_id,
            factory(tenant_id),
            lease_owner=lease_owner,
            run_version=run_version,
        )

    graph = build_capability_graph(
        service=service,
        ctx_resolver=ctx_resolver,
        scope_factory=factory,
        approval_stager=stager,
        nonce_consumer=nonce_consumer,
        executor_factory=executor_factory,
        action_exists=action_exists,
        checkpointer=checkpointer,
        sensor_resolver=sensor_resolver,
        tool_authorization_store=tool_authorization_store,
        tool_execution_registry=tool_execution_registry,
        runtime_tracer=runtime_tracer,
        dossier_dispatcher=dossier_dispatcher,
        prepared_decision_resolver=prepared_decision_resolver,
    )
    return GraphRunDriver(
        graph,
        initial_state={"steps": []},
        resume_resolver=resume_resolver,
        seed_identity=True,
        runtime_tracer=runtime_tracer,
        runtime_preflight=runtime_preflight,
        async_job_resolver=(
            lambda job_ref, tenant_id: dossier_dispatcher.job_status(
                job_ref=job_ref,
                scope=cast(TenantScope, factory(tenant_id)),
            )
        )
        if dossier_dispatcher is not None
        else None,
    )
