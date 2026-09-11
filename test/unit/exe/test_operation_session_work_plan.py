"""HQ03 first domain slice: declaration pin and execution store are distinct."""

from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from src.domain.entities.operation_session import OperationKind, OperationSession
from src.domain.entities.work_plan import Recurrence, WorkGate, WorkPlan
from src.domain.errors import InvalidValue

from test.unit.exe.test_operation_session import NOW, _template


def _plan(*, store_id: str | None = None, kind: str = "open") -> WorkPlan:
    legacy = _template()
    first = replace(
        legacy.items[0],
        standard_text="문을 닫고 냉장 온도를 확인합니다.",
        provisional=True,
        default_source="manual:head-office",
    )
    second = replace(first, item_id="second-check", label="재확인", depends_on=(first.item_id,))
    return WorkPlan(
        template_id=legacy.template_id,
        tenant_id=legacy.tenant_id,
        store_id=store_id,
        operation_kind=kind,
        version=1,
        effective_from=NOW,
        timezone=legacy.timezone,
        calendar_rule=legacy.calendar_rule,
        items=(first, second),
        created_by=legacy.created_by,
        recurrence=Recurrence.DAILY,
        lead_days=(1,),
        gates=(WorkGate("safety", "safety_check_recorded", "warn"),),
    )


def _arguments(plan: WorkPlan, *, actor: str = "staff:a") -> dict:
    return dict(
        session_id=str(uuid4()),
        template=plan,
        business_date=NOW.date(),
        due_at=NOW + timedelta(hours=1),
        now=NOW,
        assignments=tuple((item.item_id, actor) for item in plan.items),
    )


def test_brand_plan_pins_unchanged_declaration_in_two_distinct_execution_stores() -> None:
    plan = _plan()
    store_a, store_b = str(uuid4()), str(uuid4())
    first = OperationSession.schedule(**_arguments(plan), execution_store_id=store_a)
    second = OperationSession.schedule(
        **_arguments(plan, actor="staff:b"), execution_store_id=store_b
    )
    assert (first.store_id, second.store_id) == (store_a, store_b)
    assert first.template_id == second.template_id == plan.template_id
    assert first.template_version == second.template_version == plan.version
    assert first.template_sha256 == second.template_sha256 == plan.content_sha256
    assert first.template_items == second.template_items == plan.items
    assert first.template_items[1].depends_on == (first.template_items[0].item_id,)
    assert first.template_items[0].standard_text == plan.items[0].standard_text
    assert first.operation_kind is second.operation_kind is OperationKind.OPEN
    assert {item.assignee_id for item in first.item_results} == {"staff:a"}
    assert {item.assignee_id for item in second.item_results} == {"staff:b"}
    assert plan.store_id is None and "store_id" not in plan.canonical_payload()


def test_brand_plan_requires_an_explicit_execution_store() -> None:
    with pytest.raises(InvalidValue):
        OperationSession.schedule(**_arguments(_plan()))


@pytest.mark.parametrize("store_id", ["", "not-a-store-id"])
def test_brand_plan_rejects_invalid_execution_store(store_id: str) -> None:
    with pytest.raises(InvalidValue):
        OperationSession.schedule(**_arguments(_plan()), execution_store_id=store_id)


def test_store_plan_keeps_its_scope_and_hash_without_new_caller_arguments() -> None:
    plan = _plan(store_id=str(uuid4()))
    session = OperationSession.schedule(**_arguments(plan))
    assert session.store_id == plan.store_id
    assert session.template_sha256 == plan.content_sha256
    assert session.operation_kind is OperationKind.OPEN


def test_execution_store_cannot_move_a_store_scoped_declaration() -> None:
    plan = _plan(store_id=str(uuid4()))
    with pytest.raises(InvalidValue):
        OperationSession.schedule(**_arguments(plan), execution_store_id=str(uuid4()))


def test_execution_store_cannot_move_a_legacy_store_template() -> None:
    template = _template()
    with pytest.raises(InvalidValue):
        OperationSession.schedule(
            session_id=str(uuid4()),
            template=template,
            business_date=NOW.date(),
            due_at=NOW + timedelta(hours=1),
            now=NOW,
            assignments=((template.items[0].item_id, "staff:a"),),
            execution_store_id=str(uuid4()),
        )


def test_non_f02_kind_is_not_silently_admitted_by_accepting_work_plan() -> None:
    with pytest.raises(InvalidValue):
        OperationSession.schedule(**_arguments(_plan(store_id=str(uuid4()), kind="campaign")))


def test_new_plan_version_does_not_change_the_pinned_session() -> None:
    plan = _plan()
    session = OperationSession.schedule(**_arguments(plan), execution_store_id=str(uuid4()))
    newer = replace(
        plan, version=2, items=(replace(plan.items[0], standard_text="개정 기준"), plan.items[1])
    )
    assert newer.content_sha256 != plan.content_sha256
    assert session.template_sha256 == plan.content_sha256
    assert session.template_items == plan.items
