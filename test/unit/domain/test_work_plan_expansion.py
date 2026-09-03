"""PLAN_61 Phase 2 — 한 스키마가 `P1`(주기)·`P2`(기한)·`P3`(단계)를 표현한다.

전개는 **결정론**이다 — LLM 없음, I/O 없음. 판정만 agent 의 몫이다(Q3).

🔴 **성숙도(M0~M3)가 여기서 처음 등장한다.** `BLOCK` 은 M2 이상에서만 성립하고(Q5),
미만이면 `WARN` 으로 **강등되며 그 사실이 남는다** — 조용히 내리면 점주가 *"왜 안 막았지"* 를
물을 때 답할 데이터가 없다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Anchor, Recurrence, TriggerKind, WorkGate, WorkPlan
from src.domain.errors import InvalidValue
from src.domain.services.work_plan_expansion import expand
from src.domain.value_objects.maturity import Maturity

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TPL = "cccccccc-1111-1111-1111-111111111111"
_SEOUL = ZoneInfo("Asia/Seoul")


def _item(
    item_id: str = "i1",
    *,
    depends_on: tuple[str, ...] = (),
    due_offset_minutes: int = 0,
    standard_text: str | None = None,
    provisional: bool = False,
    default_source: str | None = None,
) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"항목 {item_id}",
        required_role="staff",
        due_offset_minutes=due_offset_minutes,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1),
        privacy_class="internal",
        depends_on=depends_on,
        standard_text=standard_text,
        provisional=provisional,
        default_source=default_source,
    )


def _plan(**kw: object) -> WorkPlan:
    base: dict[str, object] = {
        "template_id": _TPL,
        "tenant_id": _TENANT,
        "store_id": _STORE,
        "operation_kind": "open",
        "version": 1,
        "effective_from": datetime(2026, 1, 1, tzinfo=UTC),
        "timezone": "Asia/Seoul",
        "calendar_rule": "daily",
        "items": (_item(),),
        "created_by": "owner@example.com",
    }
    base.update(kw)
    return WorkPlan(**base)  # type: ignore[arg-type]


# ── 2.1 주기 ───────────────────────────────────────────────────────────────────


def test_operation_kind_admits_a_new_name() -> None:
    """`open`·`close` 밖의 종류가 산다 — 주간 재고실사·SV 점검이 같은 엔진을 탄다."""
    plan = _plan(operation_kind="weekly_inventory", recurrence=Recurrence.WEEKLY)
    assert plan.operation_kind == "weekly_inventory"


def test_daily_recurrence_expands_today() -> None:
    at = datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL)
    occurrences = expand(_plan(recurrence=Recurrence.DAILY), at=at)
    assert len(occurrences) == 1
    assert occurrences[0].due_at.date() == date(2026, 8, 31)


def test_weekly_recurrence_expands_once_per_week() -> None:
    """주기가 주 단위면 같은 주에 두 번 전개되지 않는다."""
    plan = _plan(recurrence=Recurrence.WEEKLY)
    monday = expand(plan, at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL))
    wednesday = expand(plan, at=datetime(2026, 9, 2, 9, 0, tzinfo=_SEOUL))
    assert monday and wednesday
    assert monday[0].due_at == wednesday[0].due_at, "같은 주가 다른 회차로 갈라졌다"


def test_cron_recurrence_requires_an_expression() -> None:
    """🔒 이름만 있고 식이 없으면 **조용히 안 돈다** — 생성 시점에 막는다."""
    with pytest.raises(InvalidValue):
        _plan(recurrence=Recurrence.CRON)


# ── 2.2 의존 ───────────────────────────────────────────────────────────────────


def test_dependent_item_is_locked_until_predecessor_done() -> None:
    plan = _plan(items=(_item("a"), _item("b", depends_on=("a",))), recurrence=Recurrence.DAILY)
    at = datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL)

    locked = {o.item_id: o.blocked_by for o in expand(plan, at=at)}
    assert locked["a"] == ()
    assert locked["b"] == ("a",)

    unlocked = {o.item_id: o.blocked_by for o in expand(plan, at=at, completed=frozenset({"a"}))}
    assert unlocked["b"] == ()


def test_cyclic_dependency_is_rejected() -> None:
    """🔒 A→B→A 는 생성 시점에 막는다 — 실행 중에 발견하면 늦다."""
    with pytest.raises(InvalidValue):
        _plan(items=(_item("a", depends_on=("b",)), _item("b", depends_on=("a",))))


def test_self_dependency_is_rejected() -> None:
    with pytest.raises(InvalidValue):
        _plan(items=(_item("a", depends_on=("a",)),))


def test_missing_dependency_target_is_rejected() -> None:
    with pytest.raises(InvalidValue):
        _plan(items=(_item("a", depends_on=("nope",)),))


# ── 2.3 역산 ───────────────────────────────────────────────────────────────────


def test_backward_anchor_computes_due_dates_from_target() -> None:
    """목표일에서 거슬러 항목 기한을 만든다 — 출점은 개점일에서 역산한다."""
    plan = _plan(
        anchor=Anchor.BACKWARD,
        trigger_kind=TriggerKind.MANUAL,
        items=(_item("permit", due_offset_minutes=-90 * 1440),),
    )
    occurrences = expand(plan, at=datetime(2026, 6, 1, tzinfo=_SEOUL), target_date=date(2026, 9, 1))
    assert occurrences[0].due_at.date() == date(2026, 6, 3), "90일 역산이 맞지 않는다"


def test_offset_beyond_one_day_needs_backward_anchor() -> None:
    """🔴 ±1440 상한은 `P1` 에서는 **옳은 제약**이다. 넓히되 없애지 않는다."""
    with pytest.raises(InvalidValue):
        _plan(recurrence=Recurrence.DAILY, items=(_item(due_offset_minutes=-90 * 1440),))


# ── 2.4 예고 ───────────────────────────────────────────────────────────────────


def test_lead_days_produce_one_occurrence_each() -> None:
    """D-90·D-30·D-7 이 각각 한 회차씩 — 이른 순서로."""
    plan = _plan(trigger_kind=TriggerKind.DEADLINE, lead_days=(90, 30, 7))
    occurrences = expand(plan, at=datetime(2026, 6, 1, tzinfo=_SEOUL), target_date=date(2026, 9, 1))
    assert [o.due_at.date() for o in occurrences] == [
        date(2026, 6, 3),
        date(2026, 8, 2),
        date(2026, 8, 25),
    ]


def test_past_lead_days_are_not_replayed() -> None:
    """🥇 오늘이 D-45 면 **D-90 회차는 만들지 않는다** — 늦게 등록해도 과거가 쏟아지지 않는다.

    이것이 없으면 계약 만료 3개월 전 항목을 오늘 등록했을 때 지난 예고가 한꺼번에 열리고,
    점주는 이미 지난 날짜의 할 일을 본다.
    """
    plan = _plan(trigger_kind=TriggerKind.DEADLINE, lead_days=(90, 30, 7))
    occurrences = expand(
        plan, at=datetime(2026, 7, 18, tzinfo=_SEOUL), target_date=date(2026, 9, 1)
    )
    assert [o.due_at.date() for o in occurrences] == [date(2026, 8, 2), date(2026, 8, 25)], (
        "D-90(2026-06-03)이 되살아났다"
    )


# ── 2.5 게이트 + 성숙도 강등 (Q5) ──────────────────────────────────────────────


def test_blocking_gate_stops_expansion() -> None:
    plan = _plan(
        recurrence=Recurrence.DAILY,
        items=(_item("a", standard_text="냉장 5℃ 이하"),),
        gates=(WorkGate(gate_id="g1", condition="temp_ok", on_violation="block"),),
    )
    occurrences = expand(plan, at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL), violated=("g1",))
    assert occurrences == (), "차단 게이트가 전개를 멈추지 않았다"


def test_warning_gate_annotates_but_proceeds() -> None:
    plan = _plan(
        recurrence=Recurrence.DAILY,
        gates=(WorkGate(gate_id="g1", condition="temp_ok", on_violation="warn"),),
    )
    occurrences = expand(plan, at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL), violated=("g1",))
    assert occurrences and occurrences[0].gate_warnings == ("g1",)


def test_block_is_demoted_to_warn_below_m2() -> None:
    """🔒 **Q5** — 기준이 확인 전(M0·M1)이면 `BLOCK` 이 `WARN` 으로 내려간다."""
    plan = _plan(
        recurrence=Recurrence.DAILY,
        items=(_item("a", provisional=True, default_source="industry:cafe"),),
        gates=(WorkGate(gate_id="g1", condition="temp_ok", on_violation="block"),),
    )
    occurrences = expand(plan, at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL), violated=("g1",))
    assert occurrences, "M1 인데 차단됐다 — 확인 전 기준이 영업을 막았다"
    assert occurrences[0].gate_warnings == ("g1",)


def test_demotion_is_recorded_not_silent() -> None:
    """🥇 강등을 조용히 하지 않는다 — 점주가 *"왜 안 막았지"* 를 물을 때 답할 데이터."""
    plan = _plan(
        recurrence=Recurrence.DAILY,
        items=(_item("a", provisional=True, default_source="industry:cafe"),),
        gates=(WorkGate(gate_id="g1", condition="temp_ok", on_violation="block"),),
    )
    occurrences = expand(plan, at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL), violated=("g1",))
    assert occurrences[0].demoted_gates == ("g1",)


def test_block_holds_once_the_provisional_standard_is_confirmed() -> None:
    """🥇 같은 선언이 **확인 하나로** 강등에서 차단으로 바뀐다 — Q5 의 실체."""
    plan = _plan(
        recurrence=Recurrence.DAILY,
        items=(_item("a", provisional=True, default_source="industry:cafe"),),
        gates=(WorkGate(gate_id="g1", condition="temp_ok", on_violation="block"),),
    )
    at = datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL)

    assert expand(plan, at=at, violated=("g1",)), "확인 전인데 차단됐다"
    assert expand(plan, at=at, violated=("g1",), confirmed_items=frozenset({"a"})) == ()


# ── 2.6 시간대 ─────────────────────────────────────────────────────────────────


def test_expansion_uses_store_timezone_not_utc() -> None:
    """🔴 KST 00~09시에 전개해도 날짜가 하루 밀리지 않는다.

    🥇 이 결함은 **낮에 확인하면 영원히 정상으로 보인다** — 서버 UTC × 매장 서울.
    """
    at_kst_dawn = datetime(2026, 8, 31, 2, 0, tzinfo=_SEOUL)  # = 2026-08-30 17:00 UTC
    occurrences = expand(_plan(recurrence=Recurrence.DAILY), at=at_kst_dawn)
    assert occurrences[0].due_at.date() == date(2026, 8, 31), "UTC 날짜로 전개해 하루가 밀렸다"


def test_due_at_is_timezone_aware() -> None:
    occurrences = expand(
        _plan(recurrence=Recurrence.DAILY), at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL)
    )
    assert occurrences[0].due_at.tzinfo is not None


# ── 2.7 성숙도 파생 ────────────────────────────────────────────────────────────


def test_item_defaults_to_m0_without_a_standard() -> None:
    """기준 서술도 근거도 없으면 M0 — 기본값이 '없음' 이다."""
    occurrences = expand(
        _plan(recurrence=Recurrence.DAILY, items=(_item("a"),)),
        at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL),
    )
    assert occurrences[0].maturity is Maturity.M0


def test_industry_default_lands_as_m1_not_m2() -> None:
    """🔒 업종 기본값으로 채운 항목은 M1 — **사람이 확인한 것이 아니다**."""
    occurrences = expand(
        _plan(
            recurrence=Recurrence.DAILY,
            items=(_item("a", provisional=True, default_source="industry:cafe"),),
        ),
        at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL),
    )
    assert occurrences[0].maturity is Maturity.M1


def test_authored_standard_is_already_m2() -> None:
    """🥇 사람이 선언에 **직접 쓴** 기준은 그 자체가 확인이다 — 업종 기본값과 다르다."""
    occurrences = expand(
        _plan(recurrence=Recurrence.DAILY, items=(_item("a", standard_text="냉장 5℃ 이하"),)),
        at=datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL),
    )
    assert occurrences[0].maturity is Maturity.M2


def test_confirmation_promotes_provisional_to_m2() -> None:
    """🔴 **확인 하나가 M1 → M2 로 올리고, 그때부터 차단이 성립한다**(Q5)."""
    item = _item("a", provisional=True, default_source="industry:cafe")
    plan = _plan(recurrence=Recurrence.DAILY, items=(item,))
    at = datetime(2026, 8, 31, 9, 0, tzinfo=_SEOUL)

    assert expand(plan, at=at)[0].maturity is Maturity.M1
    assert expand(plan, at=at, confirmed_items=frozenset({"a"}))[0].maturity is Maturity.M2


def test_provisional_item_must_name_its_source() -> None:
    """🔒 `provisional=True` 인데 출처가 없으면 *"임시 기준"* 이라 말할 근거가 없다."""
    with pytest.raises(InvalidValue):
        _item("a", provisional=True)


def test_maturity_is_derived_not_settable() -> None:
    """🔒 성숙도는 **차단 권한**이다 — 손으로 올릴 수 있으면 시드가 M2 를 박는다."""
    import dataclasses

    from src.domain.services.work_plan_expansion import Occurrence

    names = {f.name for f in dataclasses.fields(OperationItemDefinition)}
    assert "maturity" not in names, "성숙도가 항목의 쓰기 가능 필드가 됐다"
    assert "maturity" in {f.name for f in dataclasses.fields(Occurrence)}


# ── 해시 회귀 ──────────────────────────────────────────────────────────────────


def test_new_item_fields_do_not_change_existing_hashes() -> None:
    """🔴 새 필드가 **기본값이면 해시에서 빠진다** — 기존 매장 행이 흔들리지 않는다.

    Phase 1 의 브랜드 키 생략과 같은 규율이다. `operation_sessions.template_sha256` 이
    FK 로 그 값을 본다.
    """
    plain = _plan(items=(_item("a"),))
    with_dep = _plan(items=(_item("a"), _item("b", depends_on=("a",))))

    import json

    assert '"depends_on"' not in json.dumps(plain.canonical_payload(), ensure_ascii=True)
    assert '"depends_on"' in json.dumps(with_dep.canonical_payload(), ensure_ascii=True), (
        "의존이 해시에 안 들어간다 — 다른 선언이 같은 해시를 갖는다"
    )


def test_standard_text_participates_in_the_hash() -> None:
    a = _plan(items=(_item("a", standard_text="냉장 5℃ 이하"),))
    b = _plan(items=(_item("a", standard_text="냉장 3℃ 이하"),))
    assert a.content_sha256 != b.content_sha256, "기준이 다른데 해시가 같다"
