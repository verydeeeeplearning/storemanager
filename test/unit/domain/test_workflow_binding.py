"""PLAN_61 Phase 4.1 — run 은 **어느 선언으로 무엇에 대해** 도는지를 얼린 채 나른다.

🔴 이 Phase 의 위험은 *"선언을 고치면 진행 중 run 이 따라 바뀌는 것"* 이다. 점주가 오늘
오후에 점검 항목을 하나 더하면, 오전에 시작해 승인 대기 중인 run 이 **없던 항목으로 판정**
된다. 사람은 자기가 보고 승인한 것과 다른 것이 집행됐다는 사실을 **알 방법이 없다.**

그래서 결속은 **버전을 포함**하고, 저장소는 그 핀으로 찾는 길을 따로 연다. 핀만 있고
그것으로 찾는 길이 없으면 핀은 **아무도 지키지 않는 데이터**다([[readers-without-a-writer]]).
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Recurrence, WorkPlan
from src.domain.interfaces.ports import WorkflowBinding

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TPL = "cccccccc-1111-1111-1111-111111111111"


def _item(item_id: str) -> OperationItemDefinition:
    return OperationItemDefinition(
        item_id=item_id,
        label=f"항목 {item_id}",
        required_role="staff",
        due_offset_minutes=0,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule(allowed_kinds=(EvidenceKind.PHOTO,), minimum_count=1),
        privacy_class="internal",
        standard_text="기준",
    )


def _plan(*, version: int, item_ids: tuple[str, ...]) -> WorkPlan:
    return WorkPlan(
        template_id=_TPL,
        tenant_id=_TENANT,
        store_id=_STORE,
        operation_kind="open",
        version=version,
        effective_from=datetime(2026, 1, 1, tzinfo=UTC),
        timezone="Asia/Seoul",
        calendar_rule="daily",
        recurrence=Recurrence.DAILY,
        items=tuple(_item(i) for i in item_ids),
        created_by="owner-1",
    )


def _binding(version: int = 1) -> WorkflowBinding:
    return WorkflowBinding(
        pattern_id="P1",
        declaration_ref=f"template:{_TPL}@{version}",
        subject_ref=f"store:{_STORE}",
    )


def test_binding_carries_a_pinned_version() -> None:
    """`declaration_ref` 가 `(template_id, version)` 을 **함께** 든다."""
    binding = _binding(version=2)

    assert binding.template_id == _TPL
    assert binding.declaration_version == 2


def test_binding_is_frozen() -> None:
    """`RunContext` 의 `identity`·`policy` 와 같은 규율 — 실행 중 못 바꾼다."""
    binding = _binding()

    assert dataclasses.is_dataclass(binding)
    with pytest.raises(dataclasses.FrozenInstanceError):
        binding.pattern_id = "P2"  # type: ignore[misc]


@pytest.mark.parametrize(
    "ref",
    [
        "template:not-a-uuid@1",
        f"template:{_TPL}",  # 버전이 없다 — 🔴 이것이 정확히 막으려는 것
        f"template:{_TPL}@",
        f"{_TPL}@1",
        f"template:{_TPL}@0",  # 버전은 1부터
    ],
)
def test_a_ref_without_a_usable_pin_is_refused(ref: str) -> None:
    """🔒 형식 검사는 **생성자**가 한다. 버전 없는 ref 를 허용하면 핀이 있는 척만 한다."""
    with pytest.raises(ValueError):
        WorkflowBinding(pattern_id="P1", declaration_ref=ref, subject_ref=f"store:{_STORE}")


def test_new_declaration_version_does_not_affect_a_running_run() -> None:
    """🔴 v2 를 넣어도 v1 로 시작한 run 은 **v1 항목으로** 끝난다.

    🥇 핀이 데이터로만 있으면 아무것도 증명하지 못한다 — 그 핀으로 **찾는 길**
    (`find_pinned`)이 있어야 한다. 이 단언이 그 길을 요구한다.
    """
    v1 = _plan(version=1, item_ids=("i1",))
    v2 = _plan(version=2, item_ids=("i1", "i2"))
    repo = _FakeRepo([v1, v2])
    binding = _binding(version=1)

    pinned = repo.find_pinned(tenant_id=_TENANT, declaration_ref=binding.declaration_ref)

    assert pinned is not None
    assert [i.item_id for i in pinned.items] == ["i1"], "새 버전이 진행 중 run 에 새어 들어왔다"
    # 🥇 양성 대조 — 시점으로 찾으면 **최신**이 나온다. 둘이 다르다는 것이 요점이다.
    newest = repo.find(
        tenant_id=_TENANT,
        store_id=_STORE,
        operation_kind="open",
        at=datetime(2026, 8, 31, tzinfo=UTC),
    )
    assert newest is not None
    assert [i.item_id for i in newest.items] == ["i1", "i2"]


def test_pinned_lookup_is_tenant_scoped() -> None:
    """🔒 핀은 테넌트 경계를 넘지 않는다 — ref 에 uuid 가 있다고 남의 선언을 못 읽는다."""
    repo = _FakeRepo([_plan(version=1, item_ids=("i1",))])

    assert (
        repo.find_pinned(tenant_id="other-tenant", declaration_ref=_binding().declaration_ref)
        is None
    )


class _FakeRepo:
    """`WorkPlanRepositoryPort` 인메모리 페이크 — 실 어댑터는 Phase 7 이 붙인다."""

    def __init__(self, plans: list[WorkPlan]) -> None:
        self._plans = plans

    def find(
        self, *, tenant_id: str, store_id: str | None, operation_kind: str, at: datetime
    ) -> WorkPlan | None:
        matches = [
            p
            for p in self._plans
            if p.tenant_id == tenant_id
            and p.store_id == store_id
            and p.operation_kind == operation_kind
            and p.effective_from <= at
        ]
        return max(matches, key=lambda p: p.version, default=None)

    def find_pinned(self, *, tenant_id: str, declaration_ref: str) -> WorkPlan | None:
        binding = WorkflowBinding(
            pattern_id="P1", declaration_ref=declaration_ref, subject_ref="store:x"
        )
        for plan in self._plans:
            if (
                plan.tenant_id == tenant_id
                and plan.template_id == binding.template_id
                and plan.version == binding.declaration_version
            ):
                return plan
        return None


def test_the_fake_satisfies_the_port() -> None:
    """🔒 페이크가 계약을 만족하는지 **여기서** 확인한다.

    안 하면 이 파일의 초록이 *"내가 만든 것과 내가 만든 것이 맞는다"* 가 된다.
    """
    from src.domain.interfaces.ports import WorkPlanRepositoryPort

    assert isinstance(_FakeRepo([]), WorkPlanRepositoryPort)
