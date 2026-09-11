"""선언 전개 — 한 엔진이 `P1`(주기)·`P2`(기한)·`P3`(단계)를 돈다 (PLAN_61 Phase 2).

🔒 **결정론이다.** LLM 없음, I/O 없음. 계산은 tool 이 하고 판정만 agent 가 한다(Q3) —
전개는 그 tool 쪽이다.

🔴 **성숙도가 차단을 가른다**(Q5). `block` 게이트라도 그 항목의 기준이 M2 미만이면
`warn` 으로 **강등되고 그 사실이 `demoted_gates` 에 남는다.** 조용히 내리면 점주가
*"왜 안 막았지"* 를 물을 때 답할 데이터가 없다.

🔴 **시간대는 매장의 것이다.** 서버는 UTC 로 돌지만 *"오늘"* 은 매장 시간대의 오늘이다.
이 결함은 **낮에 확인하면 영원히 정상으로 보인다** — KST 00~09시에만 하루가 밀린다.

외부 무의존(Clean Arch). `zoneinfo`·`datetime`·`enum` 은 stdlib.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.domain.entities.operation_session import OperationItemDefinition
from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkPlan
from src.domain.errors import InvalidValue
from src.domain.value_objects.maturity import Maturity


@dataclass(frozen=True)
class Occurrence:
    """이번 회차의 할 일 하나."""

    item_id: str
    due_at: datetime
    blocked_by: tuple[str, ...]
    gate_warnings: tuple[str, ...]
    maturity: Maturity
    #: `block` 으로 선언됐지만 성숙도 미달로 `warn` 으로 내린 게이트. 🔒 비어 있지 않으면
    #: 화면이 *"기준이 확인되기 전이라 막지 않았습니다"* 라고 말할 수 있다.
    demoted_gates: tuple[str, ...]


def item_maturity(
    item: OperationItemDefinition, *, confirmed_items: frozenset[str] = frozenset()
) -> Maturity:
    """항목의 기준 성숙도. 🔒 **파생값** — 근거에서 계산하고 손으로 못 올린다.

    · 확인 기록이 있으면 M2 — 사람이 ✓ 했다.
    · 사람이 선언에 **직접 쓴** 기준(`standard_text`, `provisional=False`)도 M2 —
      그 저작 자체가 확인이다.
    · 업종 기본값(`provisional=True`)은 M1 — **우리가 깔았지 사람이 고른 것이 아니다.**
    · 아무것도 없으면 M0.

    M3(문서 근거)는 Phase 5 가 `Grounding` 과 함께 연다.
    """
    if item.item_id in confirmed_items:
        return Maturity.M2
    if item.provisional:
        return Maturity.M1
    if item.standard_text:
        return Maturity.M2
    return Maturity.M0


class GateEvaluationUnavailable(InvalidValue):
    """Declared conditions have not been evaluated; this is not a business violation."""


def unevaluated_gate_ids(plan: WorkPlan, violated: tuple[str, ...] | None) -> tuple[str, ...]:
    """None means unknown. An explicit tuple is the caller's evaluated violation set."""
    return tuple(gate.gate_id for gate in plan.gates) if violated is None else ()


def _require_evaluation(plan: WorkPlan, violated: tuple[str, ...] | None) -> None:
    if unevaluated_gate_ids(plan, violated):
        raise GateEvaluationUnavailable("gate evaluation unavailable for declared conditions")


def blocking_gates(
    plan: WorkPlan,
    *,
    violated: tuple[str, ...] | None = None,
    confirmed_items: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """**실제로** 차단하는 게이트. 성숙도 미달로 강등된 것은 여기 없다(Q5).

    🔒 `expand` 가 빈 튜플을 돌려주는 이유는 둘이다 — *"오늘 열 회차가 없다"* 와
    *"차단됐다"*. 둘을 같은 신호로 두면 엔진이 **한가함과 차단을 구별하지 못한다**
    ([[zero-firings-looks-like-idle]]). 그래서 차단은 따로 묻는다.

    ⚠️ 이 판단의 주인은 **도메인**이다. 바깥에서 다시 세면 규칙이 두 벌이 되고
    한쪽만 바뀐다.
    """
    _require_evaluation(plan, violated)
    if not violated:
        return ()
    plan_maturity = max(
        (item_maturity(item, confirmed_items=confirmed_items) for item in plan.items),
        default=Maturity.M0,
    )
    if not plan_maturity.can_block():
        return ()
    return tuple(
        gate.gate_id
        for gate in plan.gates
        if gate.gate_id in violated and gate.on_violation == "block"
    )


def _local_today(at: datetime, timezone: str) -> date:
    """매장 시간대의 '오늘'. 🔴 서버 UTC 날짜를 쓰면 KST 00~09시에 하루가 밀린다."""
    return at.astimezone(ZoneInfo(timezone)).date()


def _at_local_midnight(day: date, timezone: str) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=ZoneInfo(timezone))


def _recurrence_anchor_day(today: date, recurrence: Recurrence) -> date:
    """이 회차가 속한 주기의 시작일 — 같은 주기 안에서는 같은 값이 나와야 한다."""
    if recurrence is Recurrence.DAILY:
        return today
    if recurrence is Recurrence.WEEKLY:
        return today - timedelta(days=today.weekday())
    if recurrence is Recurrence.MONTHLY:
        return today.replace(day=1)
    if recurrence is Recurrence.QUARTERLY:
        return date(today.year, ((today.month - 1) // 3) * 3 + 1, 1)
    if recurrence is Recurrence.YEARLY:
        return date(today.year, 1, 1)
    # CRON 은 식 해석기가 붙기 전까지 일 단위로 취급한다. 🔒 조용히 안 도는 것보다
    # 매일 여는 편이 낫다 — 안 도는 것은 아무 신호도 내지 않는다.
    return today


def _due_days(plan: WorkPlan, *, today: date, target_date: date | None) -> dict[str, date] | None:
    """항목별 기한일. `None` 이면 이번에는 열 회차가 없다.

    ⚠️ `lead_days` 경로는 여기 오지 않는다 — `expand` 가 먼저 처리한다(회차가 항목 수와
    다르기 때문이다: 예고 하나가 회차 하나다).
    """
    if plan.trigger_kind is TriggerKind.DEADLINE and not plan.lead_days:
        # 예고 없이 기한만 있으면 그날 하루가 회차다.
        if target_date is None:
            raise InvalidValue("deadline-triggered plan needs a target_date")
        if target_date < today:
            return None
        return dict.fromkeys((item.item_id for item in plan.items), target_date)

    if plan.anchor is Anchor.BACKWARD:
        if target_date is None:
            raise InvalidValue("backward-anchored plan needs a target_date")
        return {
            item.item_id: target_date + timedelta(minutes=item.due_offset_minutes)
            for item in plan.items
        }

    if plan.recurrence is None:
        return dict.fromkeys((item.item_id for item in plan.items), today)

    anchor_day = _recurrence_anchor_day(today, plan.recurrence)
    return {
        item.item_id: anchor_day + timedelta(minutes=item.due_offset_minutes) for item in plan.items
    }


def _lead_occurrences(
    plan: WorkPlan, *, today: date, target_date: date
) -> tuple[tuple[str, date], ...]:
    """`lead_days` 예고 — 아직 오지 않은 것만, 이른 순서로."""
    days = sorted(target_date - timedelta(days=lead) for lead in plan.lead_days)
    return tuple((f"{plan.items[0].item_id}", day) for day in days if day >= today)


def expand(
    plan: WorkPlan,
    *,
    at: datetime,
    target_date: date | None = None,
    completed: frozenset[str] = frozenset(),
    violated: tuple[str, ...] | None = None,
    confirmed_items: frozenset[str] = frozenset(),
) -> tuple[Occurrence, ...]:
    """선언 → 이번 회차 할 일. 결정론 — LLM 없음, I/O 없음."""
    today = _local_today(at, plan.timezone)
    maturities = {
        item.item_id: item_maturity(item, confirmed_items=confirmed_items) for item in plan.items
    }

    # ── 게이트: block 은 M2 이상에서만 성립한다(Q5) ─────────────────────────
    plan_maturity = max(maturities.values(), default=Maturity.M0)
    _require_evaluation(plan, violated)
    breached = [gate for gate in plan.gates if gate.gate_id in (violated or ())]
    if blocking_gates(plan, violated=violated, confirmed_items=confirmed_items):
        return ()
    demoted = tuple(
        g.gate_id for g in breached if g.on_violation == "block" and not plan_maturity.can_block()
    )
    warnings = tuple(g.gate_id for g in breached if g.on_violation == "warn") + demoted

    # ── 기한 ────────────────────────────────────────────────────────────────
    if plan.lead_days:
        if target_date is None:
            raise InvalidValue("deadline-triggered plan needs a target_date")
        leads = _lead_occurrences(plan, today=today, target_date=target_date)
        return tuple(
            Occurrence(
                item_id=item_id,
                due_at=_at_local_midnight(day, plan.timezone),
                blocked_by=(),
                gate_warnings=warnings,
                maturity=maturities[item_id],
                demoted_gates=demoted,
            )
            for item_id, day in leads
        )

    due_days = _due_days(plan, today=today, target_date=target_date)
    if due_days is None:
        return ()

    return tuple(
        Occurrence(
            item_id=item.item_id,
            due_at=_at_local_midnight(due_days[item.item_id], plan.timezone),
            blocked_by=tuple(dep for dep in item.depends_on if dep not in completed),
            gate_warnings=warnings,
            maturity=maturities[item.item_id],
            demoted_gates=demoted,
        )
        for item in plan.items
    )
