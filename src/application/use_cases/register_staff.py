"""직원 등록 use case — 개인정보보호법 동의 게이트 (PLAN_05 PEO-01 Phase 2 · D6).

고용된 직원만, 본인 동의 증빙(self_consent_ref)이 있어야 등록한다. 미고용/제3자(지원자)
정보의 임의 입력은 거부한다. 불변식은 도메인 `StaffRegistration`이 강제(방어적 이중화).
`staff` 엔티티에 테넌트 스코프로 적재(RLS). 도메인·포트에만 의존(Clean Arch).
"""

from __future__ import annotations

from uuid import uuid4

from src.domain.entities.shift import EmploymentStatus, StaffRegistration
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import Row, StateRepository, TenantScope


def _coerce_employment(value: EmploymentStatus | str) -> EmploymentStatus:
    try:
        return EmploymentStatus(value)
    except ValueError as exc:
        raise InvalidValue(f"알 수 없는 고용상태: {value!r}") from exc


def register_staff(
    *,
    staff_id: str,
    name: str,
    employment_status: EmploymentStatus | str,
    self_consent_ref: str,
    repo: StateRepository,
    scope: TenantScope,
    is_minor: bool = False,
) -> Row:
    """직원을 등록 — 동의/고용 게이트를 통과한 경우에만 적재.

    동의 없음 → ConsentRequired, 미고용/제3자 → ThirdPartyDataRejected (도메인이 raise).
    """
    registration = StaffRegistration(
        staff_id=staff_id,
        name=name,
        employment_status=_coerce_employment(employment_status),
        self_consent_ref=self_consent_ref,
        is_minor=is_minor,
    )
    row: Row = {
        "id": str(uuid4()),
        "tenant_id": scope.tenant_id,
        "staff_id": registration.staff_id,
        "name": registration.name,
        "role": "staff",
        "employment_status": registration.employment_status.value,
        "self_consent_ref": registration.self_consent_ref,
        "is_minor": registration.is_minor,
        # 🔴 2026-08-17 추가. 그 전에는 `StaffRegistration` 이 들고 온 `hire_date` 를 이 dict
        #    이 **조용히 버렸고**(컬럼도 없었다), 그래서 LAB-01 계속근로기간 판정이 전원
        #    "입사일 미상" 으로 fail-closed 했다. 도메인이 실어 온 것을 떨어뜨리지 않는다.
        "hire_date": registration.hire_date,
    }
    return repo.insert("staff", row, scope)
