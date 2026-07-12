"""실 LangGraph GraphDriver — StateGraph + checkpointer + interrupt/resume (TRAJECTORY B).

Phase A의 seam driver를 실 LangGraph로 교체한다. `/tick`이 호출하는 콜러블 시그니처
(claimed, scope)→DriveOutcome를 유지하므로 run_tick은 무변경으로 실 그래프를 구동한다.
thread_id=run_id로 체크포인트 격리. state.next가 비면 완료, 남으면 interrupt(사람 대기).

체크포인터는 composition root(`build_graph_checkpointer`)에서 주입된다 — state DSN이 있으면
PostgresSaver(크로스-tick durable HITL), 없으면 InMemorySaver로 degrade(운영 실패 시 fail-loud,
감사 F-B). build_ooda_graph/build_hitl_graph의 `checkpointer or InMemorySaver()`는 직접 호출·테스트
기본값일 뿐, /tick 실경로는 PostgresSaver를 받는다(PLAN_34 §3.6 운영 pool/직결 분리는 잔여).
시크릿/외부 의존은 composition root에서만(여기 import는 infra 한정, domain/application 무참조).

안정성(감사 R3/R6): 외부효과 노드(act)에 transient RetryPolicy, drive()는 recursion_limit를
적용한다. 단 현재 노드는 placeholder seam(no-op)이며 실 capability/정책 게이트 배선은 잔여다
(docs/audits/AUDIT_langgraph_deepagents_20260627.md F-D — KernelOrchestrator 미배선).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any, TypedDict
from uuid import NAMESPACE_URL, uuid5

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt

from src.domain.errors import InvalidValue
from src.infrastructure.runtime.tick import DriveOutcome

# 노드 단위 transient 재시도(감사 R3) — 네트워크/timeout 한정. 결정적 예외(ValueError 등)는
# 재시도하지 않아 버그를 은폐하지 않는다(HARNESS_PROTOCOL §7). 실 capability 노드가 ModelGateway/
# 드라이버를 호출하기 시작하면 이 정책이 transient 실패를 super-step 실패로 격상시키지 않게 막는다.
_NODE_RETRY = RetryPolicy(max_attempts=3, retry_on=(TimeoutError, ConnectionError))

# 그래프 재귀 상한(감사 R6) — 무한루프 차단. invoke config 최상위 키(configurable 밖).
_RECURSION_LIMIT = int(os.environ.get("GRAPH_RECURSION_LIMIT", "50"))

# 외부 dispatch(outbox)가 필요한 tool category (deferrable ③). read/context/driver/domain은
# EXECUTE_SYNC라도 즉시 sync 실행(외부 발신 없음)이라 outbox에 적재하지 않는다 — 불필요한 dispatch
# 행을 만들지 않는다. notify(발신)·commit(집행)·propose(승인 후 집행)만 outbox로 비동기 dispatch.
_OUTBOX_DISPATCH_CATEGORIES: frozenset[str] = frozenset({"notify", "commit", "propose"})
_CHECKPOINT_SIGNAL_KEYS = frozenset({"tool_name", "category", "tier", "data_class"})
_MAX_CHECKPOINT_SIGNAL_VALUE_LEN = 128


def _checkpoint_safe_signals(signals: dict[str, Any]) -> dict[str, str]:
    return {
        key: value
        for key, value in signals.items()
        if key in _CHECKPOINT_SIGNAL_KEYS
        and isinstance(value, str)
        and len(value) <= _MAX_CHECKPOINT_SIGNAL_VALUE_LEN
    }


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

    run_id·tenant_id로 각 super-step이 ctx_resolver로 라이브 RunContext를 재해결한다. decide 산출은
    JSON 투영(needs_approval·kind·intent)만 싣고 무거운 DTO는 싣지 않는다(체크포인터 안전).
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
    tool_intent: dict[str, str] | None
    preview_ref: str | None
    approval_request_id: str
    already_consumed: bool
    side_effect_ref: str | None
    # 정책 스냅샷 pin(deferrable ①, INV-4 sub-clause) — decide(preview) 시점 정책 hash/version을
    # 박아 act(execution) 시점 라이브 정책과 비교, 드리프트면 집행 0(fail-closed). JSON refs만.
    policy_snapshot_hash: str
    policy_version: str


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
    approval_stager: Callable[[str, Any, dict[str, str] | None], str],
    nonce_consumer: Callable[[str, str, Any], bool],
    executor_factory: Callable[[str, Any, dict[str, str] | None], Callable[[], str]],
    action_exists: Callable[[str, Any, dict[str, str] | None], bool] | None = None,
    checkpointer: Any | None = None,
    sensor_resolver: Callable[[str], Any] | None = None,
) -> Any:
    """capability HITL 그래프: sense→decide→gate(interrupt)→[consume_resume→]act.

    브레인(CapabilityTickService)에 위임하는 얇은 어댑터(AD-2). state는 JSON refs만(INV-4),
    각 노드는 ctx_resolver로 라이브 RunContext 재해결. gate는 무부작용(INV-5), consume_resume는
    nonce 단일소비(INV-2), act는 run_id 파생 멱등 executor(INV-5). 거부는 END로 terminal(INV-3).
    sensor_resolver(capability)로 sense 노드가 capability별 sensor를 선택(F-D-4 레지스트리, 미주입
    시 service 기본 sensor).
    """
    from src.application.capability_tick import DecideResult
    from src.application.kernel import _INTERRUPT_KINDS, _SYNC_KINDS
    from src.domain.interfaces.ports import Observation, TerminationReason, ToolDecision

    def _sense(state: CapabilityState) -> dict[str, Any]:
        scope = scope_factory(state["tenant_id"])
        ctx = ctx_resolver.resolve(state["run_id"], scope)
        sensor = sensor_resolver(ctx.capability) if sensor_resolver else None
        obs = service.sense(ctx, scope, sensor=sensor)
        return {
            "observation": {
                "capability": obs.capability,
                "summary_ref": obs.summary_ref,
                "signals": _checkpoint_safe_signals(dict(obs.signals)),
            },
            "steps": [*state.get("steps", []), "sense"],
        }

    def _decide(state: CapabilityState) -> dict[str, Any]:
        scope = scope_factory(state["tenant_id"])
        ctx = ctx_resolver.resolve(state["run_id"], scope)
        dr = service.decide(ctx, Observation(**state["observation"]))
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
                "tool_call_id": str(
                    uuid5(NAMESPACE_URL, f"storeos:tool-call:{dr.tool_call.tool_call_id}")
                ),
                "preview_ref": (dr.tool_decision.preview_ref if dr.tool_decision else None)
                or dr.tool_call.tool_call_id,
                "payload_ref": dr.tool_call.input_payload_ref or f"act:{ctx.identity.run_id}",
                "outbox_idempotency_key": f"act:{ctx.identity.run_id}",
                "job_type": "capability_act",
                "requires_approval": "true" if approves else "false",
            }
        return {
            "needs_approval": approves,
            "blocked": dr.blocked,
            "termination_reason": dr.termination_reason.value,
            "tool_decision_kind": dr.tool_decision.kind if dr.tool_decision else None,
            "tool_reason": dr.tool_decision.reason if dr.tool_decision else "",
            "tool_intent": intent,
            "preview_ref": dr.tool_call.tool_call_id if (approves and dr.tool_call) else None,
            # ① preview 시점 정책 pin — act가 execution 시점 라이브 정책과 대조(드리프트 감지).
            "policy_snapshot_hash": ctx.policy.snapshot_hash,
            "policy_version": ctx.policy.policy_version,
            "steps": [*state.get("steps", []), "decide"],
        }

    def _stage(state: CapabilityState) -> dict[str, Any]:
        # gate 이전 단계 — needs_approval이면 approval_requests를 멱등 생성(INV-5: gate는 순수,
        # 승인행 생성은 별도 stage 노드 책임). resume 시엔 gate만 재실행돼 stage는 1회만 돈다.
        if not state.get("needs_approval"):
            return {"steps": [*state.get("steps", []), "stage"]}
        scope = scope_factory(state["tenant_id"])
        approval_request_id = approval_stager(state["run_id"], scope, state.get("tool_intent"))
        return {
            "approval_request_id": approval_request_id,
            "steps": [*state.get("steps", []), "stage"],
        }

    def _consume_resume(state: CapabilityState) -> dict[str, Any]:
        scope = scope_factory(state["tenant_id"])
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

    def _act(state: CapabilityState) -> dict[str, Any]:
        scope = scope_factory(state["tenant_id"])
        # ① 정책 드리프트(INV-4): preview/approve 시점 정책과 execution 시점 라이브 정책이 다르면
        # 집행 0(fail-closed) — 승인은 옛 정책 기준이라 그 위로 집행하면 안 된다. terminal로 종료.
        pinned = state.get("policy_snapshot_hash")
        if pinned is not None:
            ctx = ctx_resolver.resolve(state["run_id"], scope)
            if pinned != ctx.policy.snapshot_hash:
                return {
                    "side_effect_ref": None,
                    "termination_reason": TerminationReason.POLICY_DRIFT.value,
                    "steps": [*state.get("steps", []), "act:drift_blocked"],
                }
        kind = state.get("tool_decision_kind")
        if kind in _INTERRUPT_KINDS and state.get("approved"):
            kind = "EXECUTE_SYNC"  # 승인된 interrupt-kind → 집행 단계로 승격
        decision = ToolDecision(kind=kind, reason=state.get("tool_reason", "")) if kind else None  # type: ignore[arg-type]
        decide_result = DecideResult(
            model_result=None,
            termination_reason=TerminationReason(state["termination_reason"]),
            blocked=state.get("blocked", False),
            tool_decision=decision,
        )
        executor = executor_factory(state["run_id"], scope, state.get("tool_intent"))
        result = service.act(decide_result, executor=executor)
        return {"side_effect_ref": result.side_effect, "steps": [*state.get("steps", []), "act"]}

    def _route_after_gate(state: CapabilityState) -> str:
        if state.get("needs_approval"):
            return "consume_resume" if state.get("approved") else END  # 승인→소비 / 거부→END(INV-3)
        # 비승인: 집행 대상(_SYNC_KINDS)만 act, DENY/blocked/budget/no-tool은 END(act 미도달).
        return "act" if state.get("tool_decision_kind") in _SYNC_KINDS else END

    def _route_after_consume(state: CapabilityState) -> str:
        return END if state.get("already_consumed") else "act"  # 재소비 → act 우회(INV-2)

    graph = StateGraph(CapabilityState)
    graph.add_node("sense", _sense)
    graph.add_node("decide", _decide)
    graph.add_node("stage", _stage)  # 승인행 생성(부작용) — gate 이전, INV-5 gate 순수 유지
    graph.add_node("gate", _capability_gate)
    graph.add_node("consume_resume", _consume_resume)
    graph.add_node("act", _act, retry_policy=_NODE_RETRY)  # 외부효과 노드 — transient 재시도
    graph.add_edge(START, "sense")
    graph.add_edge("sense", "decide")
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
    ) -> None:
        self._graph = graph
        self._initial = initial_state or {"steps": [], "approved": False}
        self._resume_resolver = resume_resolver
        # capability 그래프는 초기 state에 run_id/tenant_id가 필요(노드가 ctx_resolver로 재해결).
        self._seed_identity = seed_identity

    def __call__(self, claimed: Any, scope: Any) -> DriveOutcome:
        resume = self._resume_resolver(claimed.run_id, scope) if self._resume_resolver else None
        return self.drive(
            claimed.run_id, resume=resume, tenant_id=getattr(scope, "tenant_id", None)
        )

    @staticmethod
    def _thread_id(run_id: str, tenant_id: str | None) -> str:
        """checkpoint thread 키 — 테넌트 제공 시 '{tenant_id}:{run_id}'로 격리(PLAN_34 A.5·D34-8).

        scope 없으면 run_id 그대로(하위호환). 동일 run_id라도 테넌트가 다르면 독립 thread.
        """
        return f"{tenant_id}:{run_id}" if tenant_id else run_id

    def drive(
        self, run_id: str, *, resume: Any | None = None, tenant_id: str | None = None
    ) -> DriveOutcome:
        """run을 interrupt/완료까지 구동 — INV-1 fresh/completed/interrupted 3분기(§2.1.1).

          · interrupted(next!=()): 승인 대기 — 결정 없으면 보존(재invoke 0), 있으면 resume.
          · completed(history존재 ∧ next==()): 이미 완료. 크래시창(invoke commit 후 complete
            전 사망)에서 재claim돼도 재invoke/재시드 금지 — 멱등 done(중복 모델콜·effect 0).
          · never-run(created_at None ∧ next==()): 최초 — fresh 초기 입력 invoke.
        `next`만으론 never-run·completed가 둘 다 ()라 구별 불가 → created_at으로 분기.
        """
        config = {
            "configurable": {"thread_id": self._thread_id(run_id, tenant_id)},
            "recursion_limit": _RECURSION_LIMIT,  # 무한루프 차단(감사 R6) — 최상위 키
        }
        snapshot = self._graph.get_state(config)
        if snapshot.next:
            error = self._snapshot_task_error(snapshot)
            if error is not None:
                return DriveOutcome(
                    done=True,
                    event_name="graph.failed",
                    payload_ref=error,
                    termination_reason="failed",
                )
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
            return self._terminal_outcome(snapshot.values)
        else:
            payload = dict(self._initial)
            if self._seed_identity:  # capability 그래프 — 노드가 쓸 run/tenant 식별자 시드
                payload["run_id"] = run_id
                payload["tenant_id"] = tenant_id or ""
        self._graph.invoke(payload, config)
        final = self._graph.get_state(config)
        if final.next:
            error = self._snapshot_task_error(final)
            if error is not None:
                return DriveOutcome(
                    done=True,
                    event_name="graph.failed",
                    payload_ref=error,
                    termination_reason="failed",
                )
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
        return self._terminal_outcome(final.values)

    @staticmethod
    def _snapshot_has_interrupt(snapshot: Any) -> bool:
        if getattr(snapshot, "interrupts", ()):
            return True
        return any(getattr(task, "interrupts", ()) for task in getattr(snapshot, "tasks", ()))

    @staticmethod
    def _snapshot_task_error(snapshot: Any) -> str | None:
        for task in getattr(snapshot, "tasks", ()):
            error = getattr(task, "error", None)
            if error is not None:
                return str(error)
        return None

    @staticmethod
    def _terminal_outcome(values: dict[str, Any]) -> DriveOutcome:
        """완료 체크포인트 값 → terminal DriveOutcome (INV-1 멱등 종료·INV-3 거부 공용).

        needs_approval인데 미승인으로 END 도달 → 거부(APPROVAL_REJECTED). 그 외엔 decide가 기록한
        termination_reason을 그대로 전달한다 — budget_exhausted 등 비정상 종료를 거짓 'completed'로
        덮지 않는다(queue.complete가 실 사유를 기록).
        """
        if values.get("needs_approval") and not values.get("approved"):
            return DriveOutcome(
                done=True, event_name="graph.rejected", termination_reason="approval_rejected"
            )
        reason = values.get("termination_reason") or "completed"
        event = "graph.completed" if reason == "completed" else "graph.terminated"
        return DriveOutcome(done=True, event_name=event, termination_reason=reason)


def build_capability_driver(
    *,
    service: Any,
    ctx_resolver: Any,
    conn_factory: Callable[[], Any],
    checkpointer: Any | None = None,
    scope_factory: Callable[[str], Any] | None = None,
    sensor_resolver: Callable[[str], Any] | None = None,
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
        run_id: str, scope: Any, intent: dict[str, str] | None
    ) -> Callable[[], str]:
        category = (intent or {}).get("category", "")

        def _enqueue() -> str:
            # ③: 비dispatch sync(read/context/driver/domain)는 즉시 실행 — outbox 미적재.
            if category not in _OUTBOX_DISPATCH_CATEGORIES:
                return f"sync:{run_id}"
            # run_id 파생 결정적 멱등키(INV-5) — 재시도/재구동에도 outbox 1행. 중복=None→키 참조.
            if (intent or {}).get("requires_approval") != "true":
                ref = outbox.enqueue(
                    idempotency_key=f"act:{run_id}",
                    job_type="capability_act",
                    payload_ref=f"act:{run_id}",
                    scope=scope,
                )
                return ref or f"act:{run_id}"
            ref = outbox.approval_outbox_ref(run_id, scope)
            if ref is None:
                raise RuntimeError("approved runtime action is missing its linked outbox row")
            return ref

        return _enqueue

    def action_exists(run_id: str, scope: Any, intent: dict[str, str] | None) -> bool:
        category = (intent or {}).get("category", "")
        if category not in _OUTBOX_DISPATCH_CATEGORIES:
            return True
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
    )
    return GraphRunDriver(
        graph, initial_state={"steps": []}, resume_resolver=resume_resolver, seed_identity=True
    )
