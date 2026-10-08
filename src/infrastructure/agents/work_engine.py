"""업무 엔진 — 한 그래프가 `P1`(주기)·`P2`(기한)·`P3`(단계)를 돈다 (PLAN_61 Phase 3).

노드는 아홉이다:

    plan → gate → observe → compute → judge → route → decide → act → record

🔒 **커널을 새로 만들지 않는다.** 이 그래프는 `/tick` 이 주는 `GraphDriver` 자리
(`AgentGraphDriver.graph`)에 들어간다 — 체크포인터·HITL·멱등 3분기는 이미 거기 있다.

## 권한 경계 (Q3 — 계산은 tool · 판정은 agent · 권한은 사람)

| 노드 | 모델 | 왜 |
|---|---|---|
| `plan`·`gate` | ❌ | 전개와 차단은 **결정론**이다(`work_plan_expansion`) |
| `observe` | ❌ | 관측은 센서가 한다 |
| `compute` | ❌ | 🔒 **산술은 tool 이 낸다.** 모델이 말한 숫자는 결과에 못 들어온다 |
| `judge` | ✅ | 판정만 agent 의 몫이다 |
| `route`·`decide` | ❌ | 행선지·인가는 정책이 정한다 |
| `act` | ❌ | 🔒 **집행은 판단이 아니다.** 승인 행이 없으면 outbox 적재 0 |
| `record` | ❌ | |

`test/security/test_work_engine_authority.py` 가 이 표를 단언으로 들고 있다 — 행동
단언과 **AST 구조 단언** 둘 다다(지금 안 부른다 ≠ 부를 수단이 없다).

## 🔴 상태에는 **평범한 값만** 넣는다

도메인 dataclass 를 그래프 상태에 넣으면 지금은 돌지만 두 가지가 새어 나온다(실측
2026-08-31): ① langgraph 가 *"Deserializing unregistered type … will be blocked in a
future version"* 을 낸다 ② 복원이 **무손실이 아니다** — `tuple` 이 `list` 로 돌아온다.
그래서 회차는 dict 로 실어 나르고, 판정 노드가 `_occurrence()` 로 **명시적으로** 되짓는다.
"""

from __future__ import annotations

import operator
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal, NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph

from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    ActionRiskTier,
    ModelGatewayPort,
    Observation,
    Outbox,
    PolicySnapshot,
    RuntimeIdentity,
    SensorPort,
    ToolCallEnvelope,
    ToolPolicyGateway,
)
from src.domain.services.async_handoff import build_side_effect_job, to_policy_snapshot_ref
from src.domain.services.checkpoint_safety import (
    checkpoint_ref,
    checkpoint_safe_signals,
    mask_identity_in_model_text,
)
from src.domain.services.work_plan_expansion import Occurrence, blocking_gates, expand
from src.domain.value_objects.maturity import Maturity

if TYPE_CHECKING:  # pragma: no cover - 타입 전용
    from langgraph.graph.state import CompiledStateGraph


NODE_SEQUENCE: tuple[str, ...] = (
    "plan",
    "gate",
    "observe",
    "compute",
    "judge",
    "route",
    "decide",
    "act",
    "record",
)
"""정상 경로의 노드 발화 순서. 🥇 세 패턴이 **이것 하나를 공유한다**는 것이 Q1 의 증거다."""


# ── 주입 계약 ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ActionBinding:
    """`act` 가 무엇을 집행하는가.

    🔒 도구 이름은 **서버가** 정한다 — 모델이 고르지 않는다. 기본값을 두지 않는 이유도
    같다: 안 넘기면 *"미설정"* 이 아니라 **동작**이 된다
    ([[hard-fail-default-needs-a-supplier]]).
    """

    tool_name: str
    category: Literal["context", "driver", "domain", "read", "propose", "commit", "notify"]
    action_risk_tier: ActionRiskTier
    args_schema_ref: str
    target: str


@dataclass(frozen=True)
class Verdict:
    """판정 하나. 🔒 `asserted=False` 면 **단정하지 않았다**(M0·M1).

    🔴 **불변식이지 지침이 아니다.** 계획서 §2.1.1 의 *"M0·M1 은 단정 금지"* 를 프롬프트나
    주석으로 두면 판정자를 하나 더 만드는 사람이 그것을 안 읽는다. 생성자가 막는다.
    """

    item_id: str
    status: str
    maturity: Maturity
    asserted: bool
    projection: Mapping[str, Any]

    def __post_init__(self) -> None:
        if self.asserted and not self.maturity.may_assert_a_verdict():
            raise InvalidValue(
                f"{self.maturity.name} 기준으로는 단정할 수 없다 — "
                "관측·신호까지다(item_id="
                f"{self.item_id!r}). 사람이 한 번 확인하면 M2 가 되고 그때 단정한다."
            )


@dataclass(frozen=True)
class JudgeJob:
    """판정 노드가 판정자에게 건네는 것. 게이트웨이가 여기 실린다 — `act` 에는 안 실린다."""

    occurrence: Occurrence
    observation: Observation
    computed: Mapping[str, Any]
    identity: RuntimeIdentity
    policy: PolicySnapshot
    model_gateway: ModelGatewayPort


ComputeTool = Callable[[Observation], Mapping[str, Any]]
Judge = Callable[[JudgeJob], Verdict]


class WorkEngineContext(TypedDict):
    """invoke 마다 새로 공급된다 — 체크포인트에 얼지 않는다.

    🔒 권한(`identity`·`policy`)이 상태가 아니라 컨텍스트에 있는 이유다. 상태에 얼면
    승인 재개 때 **낡은 권한으로** 이어 달린다.
    """

    plan: WorkPlan
    identity: RuntimeIdentity
    policy: PolicySnapshot
    scope: Any
    capability: str
    at: datetime
    target_date: date | None
    violated: tuple[str, ...] | None
    # Internal evaluator provenance, never inferred from a checkpoint's empty list.
    # This content binding alone cannot establish facts freshness or legal correctness.
    # Production has no evaluator and supplies None for both fields.
    gate_evaluation_sha256: NotRequired[str | None]
    confirmed_items: frozenset[str]
    approval_ref: str | None


class WorkEngineState(TypedDict, total=False):
    """🔴 평범한 값만 — 위 머리말 참조."""

    node_trace: Annotated[list[str], operator.add]
    occurrences: list[dict[str, Any]]
    blocked: bool
    block_reason: str
    gate_evaluation: str
    unevaluated_gates: list[str]
    gate_warnings: list[str]
    demoted_gates: list[str]
    observation: dict[str, Any]
    computed: dict[str, Any]
    verdicts: list[dict[str, Any]]
    route: str
    decision: str
    effects: list[str]
    record_ref: str


GATE_EVALUATION_UNAVAILABLE = "GATE_EVALUATION_UNAVAILABLE"


def unavailable_gate_ids(context: Mapping[str, Any]) -> tuple[str, ...]:
    """Require a fresh caller-supplied evaluation binding for this declaration.

    A legacy violated=() or saved decision is not evidence of evaluation. The
    production supplier never sets a digest until an evaluator is implemented.
    Future evaluation also needs rule-version and facts-freshness contracts.
    """
    plan = context.get("plan")
    if not isinstance(plan, WorkPlan):
        raise InvalidValue("work engine context needs a WorkPlan")
    if plan.gates and (
        context.get("violated") is None
        or context.get("gate_evaluation_sha256") != plan.content_sha256
    ):
        return tuple(gate.gate_id for gate in plan.gates)
    return ()


def _unavailable_state(context: WorkEngineContext, node: str) -> WorkEngineState:
    return {
        "node_trace": [node],
        "gate_evaluation": "unavailable",
        "unevaluated_gates": list(unavailable_gate_ids(context)),
        "decision": GATE_EVALUATION_UNAVAILABLE,
        "blocked": False,
        "block_reason": "",
        "occurrences": [],
        "verdicts": [],
        "effects": [],
        "gate_warnings": [],
        "demoted_gates": [],
        "observation": {},
        "computed": {},
        "route": "none",
    }


# ── 값 ↔ 상태 ────────────────────────────────────────────────────────────────


def _as_dict(occurrence: Occurrence) -> dict[str, Any]:
    return {
        "item_id": occurrence.item_id,
        "due_at": occurrence.due_at.isoformat(),
        "blocked_by": list(occurrence.blocked_by),
        "gate_warnings": list(occurrence.gate_warnings),
        "maturity": int(occurrence.maturity),
        "demoted_gates": list(occurrence.demoted_gates),
    }


def _occurrence(row: Mapping[str, Any]) -> Occurrence:
    """상태 dict → 회차. 🔒 serde 마법에 기대지 않고 **명시적으로** 되짓는다."""
    return Occurrence(
        item_id=str(row["item_id"]),
        due_at=datetime.fromisoformat(str(row["due_at"])),
        blocked_by=tuple(row["blocked_by"]),
        gate_warnings=tuple(row["gate_warnings"]),
        maturity=Maturity(int(row["maturity"])),
        demoted_gates=tuple(row["demoted_gates"]),
    )


_MODEL_AUTHORED_PROJECTION_TEXT: tuple[str, ...] = ("rationale", "signal")
"""투사에서 판정 **모델이 쓴 자유 문장**이 담기는 키. 🔒 체크포인트에 싣기 전에 식별번호를 가린다.

`rationale` 은 판정 이유, `signal` 은 M1 의 확인 요청 문구다(`standard_judge.py`). 나머지 키
(`confidence`·`escalated`·`grounding_kinds`·`check_id`)는 구조화된 값이라 문장이 아니다.
"""


def _verdict_dict(verdict: Verdict) -> dict[str, Any]:
    projection = dict(verdict.projection)
    for key in _MODEL_AUTHORED_PROJECTION_TEXT:
        if isinstance(projection.get(key), str):
            projection[key] = mask_identity_in_model_text(projection[key])
    return {
        "item_id": verdict.item_id,
        "status": verdict.status,
        "maturity": int(verdict.maturity),
        "asserted": verdict.asserted,
        "projection": projection,
    }


# ── 엔진 ─────────────────────────────────────────────────────────────────────


def build_work_engine(
    *,
    model_gateway: ModelGatewayPort,
    policy: ToolPolicyGateway,
    sensors: Mapping[str, SensorPort],
    compute_tools: Mapping[str, ComputeTool],
    judges: Mapping[str, Judge],
    outbox: Outbox,
    checkpointer: Any,
    action: ActionBinding,
) -> CompiledStateGraph[Any, Any, Any]:
    """노드 아홉을 LangGraph 로 배선한다. 커널 계약(체크포인터·HITL)은 **밖에서** 받는다.

    ⚠️ 인자에 기본값이 하나도 없다. `judges` 가 없으면 판정이 안 나고, `outbox` 가 없으면
    적재가 안 되고, `checkpointer` 가 없으면 `AgentGraphDriver.get_state` 가 죽는다.
    `action` 은 특히 그렇다 — 그럴듯한 이름을 기본값으로 두면 그것은 **등록되지 않은
    도구**라 정책 게이트웨이가 언제나 DENY 하고, 엔진은 *"집행이 없었다"* 로 조용히 지나간다
    ([[hard-fail-default-needs-a-supplier]]).
    """
    if not sensors:
        raise InvalidValue("work engine needs at least one sensor")
    if not judges:
        raise InvalidValue("work engine needs at least one judge")

    def _plan(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        ctx: WorkEngineContext = runtime.context
        if unavailable_gate_ids(ctx):
            return _unavailable_state(ctx, "plan")
        occurrences = expand(
            ctx["plan"],
            at=ctx["at"],
            target_date=ctx["target_date"],
            violated=ctx["violated"],
            confirmed_items=ctx["confirmed_items"],
        )
        first = occurrences[0] if occurrences else None
        return {
            "node_trace": ["plan"],
            "gate_evaluation": "evaluated" if ctx["plan"].gates else "not_applicable",
            "unevaluated_gates": [],
            "decision": "",
            "verdicts": [],
            "effects": [],
            "occurrences": [_as_dict(o) for o in occurrences],
            "gate_warnings": list(first.gate_warnings) if first else [],
            "demoted_gates": list(first.demoted_gates) if first else [],
        }

    def _gate(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """🔒 차단과 한가함을 **가른다.** 둘 다 회차 0이지만 뜻이 정반대다."""
        ctx: WorkEngineContext = runtime.context
        if unavailable_gate_ids(ctx):
            return _unavailable_state(ctx, "gate")
        blocking = blocking_gates(
            ctx["plan"], violated=ctx["violated"], confirmed_items=ctx["confirmed_items"]
        )
        return {
            "node_trace": ["gate"],
            "blocked": bool(blocking),
            "block_reason": ",".join(blocking),
        }

    def _observe(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        ctx: WorkEngineContext = runtime.context
        sensor = sensors.get(ctx["capability"])
        if sensor is None:
            raise InvalidValue(f"no sensor for capability {ctx['capability']!r}")
        observation = sensor.observe(ctx["identity"], ctx["scope"])
        return {
            "node_trace": ["observe"],
            "observation": {
                "capability": observation.capability,
                "summary_ref": checkpoint_ref(observation.summary_ref, "summary_ref"),
                "signals": checkpoint_safe_signals(dict(observation.signals)),
            },
        }

    def _compute(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """🔒 여기가 **산술의 유일한 출처**다. 모델은 이 노드에 닿지 않는다."""
        observation = Observation(
            capability=str(state["observation"]["capability"]),
            summary_ref=str(state["observation"]["summary_ref"]),
            signals=dict(state["observation"]["signals"]),
        )
        computed: dict[str, Any] = {}
        for name, tool in compute_tools.items():
            produced = tool(observation)
            overlap = set(produced) & set(computed)
            if overlap:
                raise InvalidValue(f"compute tool {name!r} overwrites {sorted(overlap)}")
            computed.update(produced)
        return {"node_trace": ["compute"], "computed": computed}

    def _judge(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """판정만 agent 의 몫이다(Q3).

        🔒 반환에 `computed` 가 **없다.** 모델이 *"합계 999"* 라고 답해도 결과의 합계는
        tool 값이다 — 이 노드가 그 키를 돌려주는 순간 그 보장이 사라진다.
        """
        ctx: WorkEngineContext = runtime.context
        judge = judges.get(ctx["capability"])
        if judge is None:
            raise InvalidValue(f"no judge for capability {ctx['capability']!r}")
        observation = Observation(
            capability=str(state["observation"]["capability"]),
            summary_ref=str(state["observation"]["summary_ref"]),
            signals=dict(state["observation"]["signals"]),
        )
        verdicts = [
            judge(
                JudgeJob(
                    occurrence=_occurrence(row),
                    observation=observation,
                    computed=state["computed"],
                    identity=ctx["identity"],
                    policy=ctx["policy"],
                    model_gateway=model_gateway,
                )
            )
            for row in state["occurrences"]
        ]
        return {"node_trace": ["judge"], "verdicts": [_verdict_dict(v) for v in verdicts]}

    def _route(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """🔴 **단정하지 않은 판정은 사람에게 간다**(Q4·Q5). M0·M1 이 자동 조치를 내면
        확인받지 않은 기준이 매장을 움직인다."""
        verdicts = state.get("verdicts", [])
        if not verdicts:
            route = "none"
        elif any(not v["asserted"] for v in verdicts):
            route = "human"
        elif any(v["status"] in {"FAIL", "INVALID"} for v in verdicts):
            route = "act"
        else:
            route = "none"
        return {"node_trace": ["route"], "route": route}

    def _decide(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """인가는 정책 게이트웨이가 낸다 — 엔진이 스스로 허락하지 않는다.

        🔴 *"할 일이 없다"* 와 *"사람이 봐야 한다"* 를 **같은 값으로 적지 않는다.**
        둘 다 집행이 없다는 점에서는 같지만 뜻이 정반대이고, 하나로 적으면 사람을
        기다리는 run 이 **완료처럼 보인다**([[zero-firings-looks-like-idle]]).

        ⚠️ `NEEDS_HUMAN` 을 실제로 **받아 가는 쪽은 아직 없다.** 검토함 행을 만드는 다리는
        `AgentGraphDriver.stage_for` 이고 그 결속은 **Phase 4**, 확인 카드는 **Phase 6** 다.
        그때까지 이 값은 *"여기서 멈췄다"* 를 읽을 수 있게 남겨 두는 표식이다.
        """
        route = state.get("route")
        if route == "human":
            return {"node_trace": ["decide"], "decision": "NEEDS_HUMAN"}
        if route != "act":
            return {"node_trace": ["decide"], "decision": "NO_ACTION"}
        ctx: WorkEngineContext = runtime.context
        identity = ctx["identity"]
        envelope = ToolCallEnvelope(
            tool_call_id=f"work:{identity.run_id}:{action.tool_name}",
            identity=identity,
            tool_name=action.tool_name,
            category=action.category,
            action_risk_tier=action.action_risk_tier,
            args_schema_ref=action.args_schema_ref,
            arguments={"template_id": ctx["plan"].template_id, "route": state["route"]},
            idempotency_key=identity.idempotency_key,
            policy_version=ctx["policy"].policy_version,
        )
        decision = policy.authorize(envelope, ctx["policy"])
        return {"node_trace": ["decide"], "decision": decision.kind}

    def _act(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """🔒 **집행이지 판단이 아니다** — 이 함수는 모델 게이트웨이를 손에 쥐지 않는다.

        승인 행이 없으면 적재하지 않는다. 사람의 권한을 코드가 대신 쓰는 자리가
        정확히 여기다.
        """
        ctx: WorkEngineContext = runtime.context
        approval_ref = ctx["approval_ref"]
        if state.get("decision") != "ENQUEUE_OUTBOX_AFTER_APPROVAL" or approval_ref is None:
            return {"node_trace": ["act"], "effects": []}
        identity = ctx["identity"]
        job = build_side_effect_job(
            job_id=f"work:{identity.run_id}:{action.tool_name}",
            identity=identity,
            policy_snapshot_ref=to_policy_snapshot_ref(ctx["policy"]),
            proposer_actor_id=identity.actor_id,
            approver_actor_id=None,
            tool_call_id=f"work:{identity.run_id}:{action.tool_name}",
            approval_request_id=approval_ref,
            action_risk_tier=str(action.action_risk_tier),
            idempotency_key=identity.idempotency_key,
            payload_ref=f"work:{ctx['plan'].template_id}:{ctx['plan'].version}",
            target=action.target,
        )
        outbox.enqueue(job, identity.idempotency_key)
        return {"node_trace": ["act"], "effects": [job.job_id]}

    def _record(state: WorkEngineState, runtime: Any) -> WorkEngineState:
        """차단이든 완주든 **기록은 남는다.** 아무 흔적 없는 종료가 가장 진단하기 어렵다."""
        ctx: WorkEngineContext = runtime.context
        plan_ = ctx["plan"]
        return {
            "node_trace": ["record"],
            "record_ref": f"work:{plan_.template_id}:{plan_.version}:{ctx['at'].isoformat()}",
        }

    def _after_gate(state: WorkEngineState) -> str:
        if state.get("blocked") or state.get("decision") == GATE_EVALUATION_UNAVAILABLE:
            return "record"
        return "observe"

    graph: Any = StateGraph(WorkEngineState, context_schema=WorkEngineContext)
    for name, node in (
        ("plan", _plan),
        ("gate", _gate),
        ("observe", _observe),
        ("compute", _compute),
        ("judge", _judge),
        ("route", _route),
        ("decide", _decide),
        ("act", _act),
        ("record", _record),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "gate")
    graph.add_conditional_edges("gate", _after_gate, {"observe": "observe", "record": "record"})
    for src, dst in zip(NODE_SEQUENCE[2:-1], NODE_SEQUENCE[3:], strict=True):
        graph.add_edge(src, dst)
    graph.add_edge("record", END)
    compiled: CompiledStateGraph[Any, Any, Any] = graph.compile(checkpointer=checkpointer)
    return compiled
