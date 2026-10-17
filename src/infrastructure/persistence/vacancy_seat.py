"""결원 한 자리를 선정 제안으로 점유한다 (PLAN71 R3-A, RT-02, REV-06).

결원 하나는 1명을 필요로 하는 인력 수요이다. 후보를 선정하면 그 후보의 회신(가능하다는 답) 하나가
그 자리를 점유한다. 같은 결원의 다른 후보를 선정하려면, 먼저 점유한 회신이 더 이상 유효하지 않아야
한다. 가용성 문의와 후보의 회신 자체는 점유가 아니다.

후보가 철회하거나 회신을 바꿔도 직원 세션은 장부에 쓰지 못한다. 그래서 낡은 점유는 다른 선정이
그 자리를 요구할 때 점주 세션에서 풀고 넘긴다. 점유의 기준이 되는 회신이 최신 회신이고 가능하다는
답이며 그 뒤 철회가 없을 때만 유효하다.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.demand_allocation import AllocationRefusal, Demand, DemandKind
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter

SEAT_SUBJECT = "결원 근무 1자리"
_RESPONSE_PREFIX = "response:"


class VacancySeatTaken(InvalidValue):
    """같은 결원의 자리를 다른 후보의 유효한 회신이 이미 점유했다."""


def vacancy_demand_ref(vacancy_id: str) -> str:
    return f"vacancy:{vacancy_id}"


def seat_claim_ref(response_id: str) -> str:
    """점유의 기준은 후보의 회신 하나이다. 같은 후보의 새 회신은 새 점유 참조가 된다."""
    return f"{_RESPONSE_PREFIX}{response_id}"


def claim_vacancy_seat(
    cur: Any,
    identity: ProductIdentity,
    vacancy: Mapping[str, Any],
    *,
    response_id: str,
) -> Demand:
    """후보의 회신 하나로 결원의 자리를 점유한다. 이미 다른 유효한 점유가 있으면 거절한다."""
    writer = LedgerWriter(identity.tenant_id, str(vacancy["store_id"]), identity.actor_id)
    demand = DemandLedgerSql.open_demand(
        cur,
        writer,
        kind=DemandKind.STAFFING,
        subject=SEAT_SUBJECT,
        source_ref=vacancy_demand_ref(str(vacancy["id"])),
        needed_from=vacancy["shift_start_at"],
        needed_until=vacancy["shift_end_at"],
        quantity=Decimal(1),
    )
    own_ref = seat_claim_ref(response_id)
    for held in demand.allocations:
        if (
            held.occupied > 0
            and held.source_ref != own_ref
            and not _still_stands(cur, identity.tenant_id, held.source_ref)
        ):
            DemandLedgerSql.release(cur, writer, demand.demand_id, held.allocation_id)
    decision = DemandLedgerSql.allocate(
        cur,
        writer,
        demand.demand_id,
        source_ref=own_ref,
        quantity=Decimal(1),
        available_at=vacancy["shift_start_at"],
    )
    if not decision.allocated:
        if decision.refusal is AllocationRefusal.OVER_ALLOCATED:
            raise VacancySeatTaken("another candidate's reply already holds this vacancy's seat")
        raise InvalidValue(f"the vacancy seat could not be claimed: {decision.refusal}")
    assert decision.demand is not None
    return decision.demand


def _still_stands(cur: Any, tenant_id: str, source_ref: str) -> bool:
    """점유의 기준 회신이 지금도 그 후보의 최신이고, 가능하다는 답이며, 철회되지 않았는가."""
    if not source_ref.startswith(_RESPONSE_PREFIX):
        return True
    cur.execute(
        "SELECT r.payload->>'response' AS response, "
        "EXISTS(SELECT 1 FROM schedule_vacancy_artifacts w WHERE w.tenant_id=r.tenant_id "
        "AND w.vacancy_id=r.vacancy_id AND w.artifact_kind='withdrawal' "
        "AND w.subject_staff_id=r.subject_staff_id AND w.created_at>r.created_at) AS withdrawn, "
        "EXISTS(SELECT 1 FROM schedule_vacancy_artifacts n WHERE n.tenant_id=r.tenant_id "
        "AND n.vacancy_id=r.vacancy_id AND n.artifact_kind='candidate_response' "
        "AND n.subject_staff_id=r.subject_staff_id "
        "AND (n.created_at,n.id)>(r.created_at,r.id)) AS superseded "
        "FROM schedule_vacancy_artifacts r WHERE r.tenant_id=%s AND r.id=%s "
        "AND r.artifact_kind='candidate_response'",
        (tenant_id, source_ref[len(_RESPONSE_PREFIX) :]),
    )
    row = cur.fetchone()
    if row is None:
        return False
    return row["response"] == "available" and not row["withdrawn"] and not row["superseded"]
