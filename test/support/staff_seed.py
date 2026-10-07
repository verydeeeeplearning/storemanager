"""PEO-01 시험이 `staff` 행을 시드할 때 쓰는 행 생성기 (PLAN_05 · PLAN_70 Phase 2 C3).

직원 등록의 제품 경로는 `api/invitations.py` 의 수락 트랜잭션이다. 그 경로는 도메인
`StaffRegistration` 을 먼저 만들어 동의·고용 게이트를 통과시킨 뒤 `staff` 행을 INSERT 한다
(`_insert_staff`). 예전에는 같은 일을 하는 `register_staff` use case 가 있었으나 `src/`
호출처가 없어 지웠다. 이 모듈은 그 행 모양을 시험이 그대로 쓰게 하되, 게이트는 도메인
엔티티로 계속 통과시킨다.
"""

from __future__ import annotations

from uuid import uuid4

from src.domain.entities.shift import EmploymentStatus, StaffRegistration
from src.domain.interfaces.ports import Row


def staff_row(
    *,
    tenant_id: str,
    staff_id: str = "a",
    name: str = "김직원",
    self_consent_ref: str = "consent:a",
    is_minor: bool = False,
) -> Row:
    """고용 + 본인 동의를 갖춘 `staff` 행. 게이트를 못 넘는 입력이면 도메인이 거부한다."""
    registration = StaffRegistration(
        staff_id=staff_id,
        name=name,
        employment_status=EmploymentStatus.EMPLOYED,
        self_consent_ref=self_consent_ref,
        is_minor=is_minor,
    )
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "staff_id": registration.staff_id,
        "name": registration.name,
        "role": "staff",
        "employment_status": registration.employment_status.value,
        "self_consent_ref": registration.self_consent_ref,
        "is_minor": registration.is_minor,
        "hire_date": registration.hire_date,
    }
