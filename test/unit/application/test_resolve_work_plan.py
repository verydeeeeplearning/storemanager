"""PLAN_61 Phase 1.2 — 매장이 브랜드 선언을 상속하고, 오버라이드는 **보인다**.

🥇 오버라이드가 보이지 않으면 본사가 *"왜 내 표준이 안 도는지"* 를 물을 때 답할 데이터가 없다.
그래서 `resolve` 는 선언만 주지 않고 **어느 층위가 이겼는지**를 함께 준다.
"""

from __future__ import annotations

from datetime import UTC, datetime

from src.application.use_cases.resolve_work_plan import resolve_work_plan
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import WorkPlan, WorkScope

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE_A = "aaaaaaaa-1111-1111-1111-111111111111"
_STORE_B = "bbbbbbbb-2222-2222-2222-222222222222"
_AT = datetime(2026, 8, 31, 0, 0, tzinfo=UTC)


def _plan(*, store_id: str | None, label: str, template_id: str) -> WorkPlan:
    return WorkPlan(
        template_id=template_id,
        tenant_id=_TENANT,
        store_id=store_id,
        operation_kind="open",
        version=1,
        effective_from=_AT,
        timezone="Asia/Seoul",
        calendar_rule="daily",
        items=(
            OperationItemDefinition(
                item_id="i1",
                label=label,
                required_role="staff",
                due_offset_minutes=0,
                severity_on_miss="warning",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1
                ),
                privacy_class="internal",
            ),
        ),
        created_by="owner@example.com",
    )


_BRAND = _plan(
    store_id=None, label="본사 표준 점검", template_id="cccccccc-1111-1111-1111-111111111111"
)
_STORE_PLAN = _plan(
    store_id=_STORE_A, label="A점 자체 점검", template_id="dddddddd-1111-1111-1111-111111111111"
)


class FakeWorkPlanRepo:
    """in-memory 선언 저장소 — 포트 계약에 대해서만 테스트한다."""

    def __init__(self, plans: tuple[WorkPlan, ...]) -> None:
        self._plans = plans

    def find(
        self, *, tenant_id: str, store_id: str | None, operation_kind: str, at: datetime
    ) -> WorkPlan | None:
        for plan in self._plans:
            if (
                plan.tenant_id == tenant_id
                and plan.store_id == store_id
                and plan.operation_kind == operation_kind
                and plan.effective_from <= at
            ):
                return plan
        return None


def test_brand_plan_resolves_for_every_store() -> None:
    """브랜드 선언 하나가 여러 매장에서 조회된다 — 40개 매장이면 40벌이던 것이 1벌이 된다."""
    repo = FakeWorkPlanRepo((_BRAND,))
    for store in (_STORE_A, _STORE_B):
        resolved = resolve_work_plan(
            repo=repo, tenant_id=_TENANT, store_id=store, operation_kind="open", at=_AT
        )
        assert resolved is not None
        assert resolved.plan is _BRAND
        assert resolved.layer is WorkScope.BRAND
        assert resolved.overridden is False


def test_store_override_wins_over_brand() -> None:
    repo = FakeWorkPlanRepo((_BRAND, _STORE_PLAN))
    resolved = resolve_work_plan(
        repo=repo, tenant_id=_TENANT, store_id=_STORE_A, operation_kind="open", at=_AT
    )
    assert resolved is not None
    assert resolved.plan is _STORE_PLAN
    assert resolved.layer is WorkScope.STORE


def test_resolution_reports_that_an_override_happened() -> None:
    """🔒 브랜드 선언이 **있는데도** 매장 것이 이겼다는 사실이 남는다 — 조용히 덮이지 않는다."""
    resolved = resolve_work_plan(
        repo=FakeWorkPlanRepo((_BRAND, _STORE_PLAN)),
        tenant_id=_TENANT,
        store_id=_STORE_A,
        operation_kind="open",
        at=_AT,
    )
    assert resolved is not None and resolved.overridden is True


def test_store_only_plan_is_not_an_override() -> None:
    """🥇 브랜드 선언이 **없으면** 오버라이드가 아니다 — 덮을 것이 없었다.

    이 구별이 없으면 본사 표준이 없는 테넌트의 모든 선언이 '오버라이드' 로 보이고,
    그 목록은 아무것도 뜻하지 않는다.
    """
    resolved = resolve_work_plan(
        repo=FakeWorkPlanRepo((_STORE_PLAN,)),
        tenant_id=_TENANT,
        store_id=_STORE_A,
        operation_kind="open",
        at=_AT,
    )
    assert resolved is not None
    assert resolved.layer is WorkScope.STORE
    assert resolved.overridden is False


def test_missing_plan_resolves_to_none() -> None:
    """선언이 없으면 None 이다. 🔒 빈 선언을 지어내지 않는다 — 그것이 `PASS` 로 읽힌다."""
    resolved = resolve_work_plan(
        repo=FakeWorkPlanRepo(()),
        tenant_id=_TENANT,
        store_id=_STORE_A,
        operation_kind="open",
        at=_AT,
    )
    assert resolved is None
