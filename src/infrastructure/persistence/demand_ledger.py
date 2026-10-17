"""수요와 공급 예정량의 할당 장부 (PLAN71 R3, RT-02, REV-05/06).

장부 규칙은 `DemandLedgerSql` 한 곳에 있다. 이미 열린 트랜잭션의 커서에서 실행하므로, 운영 run의
어댑터(`PostgresDemandLedger`)와 담당자가 직접 누른 요청(예: 결원 선정 API)이 같은 코드를 쓴다.
같은 수요를 건드리는 호출은 수요 단위 트랜잭션 잠금으로 직렬화하고, 잠금 아래에서 읽은 장부에 도메인
규칙(`demand_allocation`)을 적용한 결과만 쓴다. 이 잠금은 트리거가 쓰는 잠금과 같은 키이다. 수요
표는 추가만 허용하므로 행 잠금(`FOR UPDATE`)에 필요한 수정 권한을 주지 않는다. 데이터베이스 트리거가
같은 합계 규칙을 한 번 더 확인하므로, 이 코드를 우회한 쓰기도 수요를 넘겨 점유하지 못한다.

수요 ID와 할당 ID는 매장과 참조에서 정해지는 값이다. 같은 참조의 재전송은 같은 행을 가리킨다.
쓰는 쪽은 `LedgerWriter` 로 밝힌다. 로그인한 담당자는 항상 필요하고, 운영 run이면 그 run도 필요하다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.demand_allocation import (
    Allocation,
    AllocationDecision,
    AllocationRequest,
    AllocationState,
    AllocationUpdate,
    Demand,
    DemandKind,
    confirm_allocation,
    decide_allocation,
    receive_allocation,
    release_allocation,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.domain.interfaces.ports.demand_ledger import DemandLedgerPort
    from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks

_DEMAND_COLUMNS = (
    "demand_id::text AS demand_id, kind, subject, needed_from, needed_until, quantity, "
    "allowed_surplus"
)
_ALLOCATION_COLUMNS = (
    "allocation_id::text AS allocation_id, source_ref, quantity, available_at, state, received, "
    "released, app.inventory_confirmed_pending(tenant_id,allocation_id) "
    "AS confirmed_pending_quantity"
)


def demand_id_of(tenant_id: str, store_id: str, kind: DemandKind, source_ref: str) -> str:
    return str(
        uuid5(NAMESPACE_URL, f"store-os:demand:{tenant_id}:{store_id}:{kind.value}:{source_ref}")
    )


def allocation_id_of(demand_id: str, source_ref: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"store-os:demand-allocation:{demand_id}:{source_ref}"))


@dataclass(frozen=True, slots=True)
class LedgerWriter:
    """장부에 쓰는 쪽. 매장과 로그인한 담당자는 필수이고, 운영 run이면 그 run을 함께 적는다."""

    tenant_id: str
    store_id: str
    actor_id: str
    run_id: str | None = None

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.store_id, self.actor_id):
            if not isinstance(value, str) or not value.strip():
                raise InvalidValue("a ledger write names its tenant, store and signed-in actor")
        if self.run_id is not None and (not isinstance(self.run_id, str) or not self.run_id):
            raise InvalidValue("a ledger write names its operating run or none")


class DemandLedgerSql:
    """열린 트랜잭션 안에서 장부를 읽고 쓴다. 연결과 트랜잭션은 부르는 쪽이 소유한다."""

    @staticmethod
    def open_demand(  # noqa: PLR0913
        cur: Any,
        writer: LedgerWriter,
        *,
        kind: DemandKind,
        subject: str,
        source_ref: str,
        needed_from: datetime,
        needed_until: datetime,
        quantity: Decimal,
        allowed_surplus: Decimal = Decimal(0),
    ) -> Demand:
        if not isinstance(kind, DemandKind) or not isinstance(source_ref, str):
            raise InvalidValue("a demand names its kind and its stable source reference")
        demand_id = demand_id_of(writer.tenant_id, writer.store_id, kind, source_ref)
        wanted = Demand(
            demand_id, kind, subject, needed_from, needed_until, quantity, allowed_surplus
        )
        cur.execute(
            "INSERT INTO manager_demands(tenant_id,demand_id,store_id,kind,subject,source_ref,"
            "needed_from,needed_until,quantity,allowed_surplus,opened_by_actor_id,"
            "opened_by_run_id,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id,demand_id) DO NOTHING",
            (
                writer.tenant_id,
                demand_id,
                writer.store_id,
                kind.value,
                subject,
                source_ref,
                needed_from,
                needed_until,
                quantity,
                allowed_surplus,
                writer.actor_id,
                writer.run_id,
                db_now(cur),
            ),
        )
        held = DemandLedgerSql.read(cur, writer, demand_id, lock=True)
        assert held is not None
        if _same_demand(held, wanted):
            return held
        raise ManagerContractConflict(
            "this demand reference was opened with other content; a change needs a new reference"
        )

    @staticmethod
    def read(
        cur: Any, writer: LedgerWriter, demand_id: str, *, lock: bool = False
    ) -> Demand | None:
        """수요와 모든 할당. 매장에 없는 수요는 None이다.

        `lock` 이면 같은 수요의 쓰기를 직렬화한다.
        """
        if lock:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended("
                "%s::uuid::text||':demand:'||%s::uuid::text,0))",
                (writer.tenant_id, demand_id),
            )
        cur.execute(
            f"SELECT {_DEMAND_COLUMNS} FROM manager_demands WHERE tenant_id=%s AND store_id=%s "
            "AND demand_id=%s",
            (writer.tenant_id, writer.store_id, demand_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        cur.execute(
            f"SELECT {_ALLOCATION_COLUMNS} FROM manager_demand_allocations WHERE tenant_id=%s "
            "AND demand_id=%s ORDER BY created_at, allocation_id",
            (writer.tenant_id, demand_id),
        )
        allocations = tuple(
            Allocation(
                item["allocation_id"],
                item["source_ref"],
                item["quantity"],
                item["available_at"],
                AllocationState(item["state"]),
                item["received"],
                item["released"],
                item["confirmed_pending_quantity"],
            )
            for item in cur.fetchall()
        )
        return Demand(
            row["demand_id"],
            DemandKind(row["kind"]),
            row["subject"],
            row["needed_from"],
            row["needed_until"],
            row["quantity"],
            row["allowed_surplus"],
            allocations,
        )

    @staticmethod
    def allocate(  # noqa: PLR0913
        cur: Any,
        writer: LedgerWriter,
        demand_id: str,
        *,
        source_ref: str,
        quantity: Decimal,
        available_at: datetime,
    ) -> AllocationDecision:
        demand = DemandLedgerSql.require(cur, writer, demand_id)
        request = AllocationRequest(
            allocation_id_of(demand_id, source_ref), source_ref, quantity, available_at
        )
        decision = decide_allocation(demand, request)
        if decision.allocated and not decision.replayed and decision.allocation is not None:
            now = db_now(cur)
            cur.execute(
                "INSERT INTO manager_demand_allocations(tenant_id,demand_id,allocation_id,"
                "store_id,source_ref,quantity,available_at,state,created_by_actor_id,"
                "created_by_run_id,created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,'potential',%s,%s,%s,%s)",
                (
                    writer.tenant_id,
                    demand_id,
                    decision.allocation.allocation_id,
                    writer.store_id,
                    source_ref,
                    quantity,
                    available_at,
                    writer.actor_id,
                    writer.run_id,
                    now,
                    now,
                ),
            )
        return decision

    @staticmethod
    def confirm(
        cur: Any, writer: LedgerWriter, demand_id: str, allocation_id: str
    ) -> AllocationUpdate:
        return DemandLedgerSql._update(cur, writer, demand_id, allocation_id, confirm_allocation)

    @staticmethod
    def receive(
        cur: Any, writer: LedgerWriter, demand_id: str, allocation_id: str, quantity: Decimal
    ) -> AllocationUpdate:
        return DemandLedgerSql._update(
            cur,
            writer,
            demand_id,
            allocation_id,
            lambda demand, ident: receive_allocation(demand, ident, quantity),
        )

    @staticmethod
    def release(
        cur: Any,
        writer: LedgerWriter,
        demand_id: str,
        allocation_id: str,
        quantity: Decimal | None = None,
    ) -> AllocationUpdate:
        return DemandLedgerSql._update(
            cur,
            writer,
            demand_id,
            allocation_id,
            lambda demand, ident: release_allocation(demand, ident, quantity),
        )

    @staticmethod
    def require(cur: Any, writer: LedgerWriter, demand_id: str) -> Demand:
        demand = DemandLedgerSql.read(cur, writer, demand_id, lock=True)
        if demand is None:
            raise PermissionDenied("this store has no such demand")
        return demand

    @staticmethod
    def _update(
        cur: Any,
        writer: LedgerWriter,
        demand_id: str,
        allocation_id: str,
        decide: Callable[[Demand, str], AllocationUpdate],
    ) -> AllocationUpdate:
        demand = DemandLedgerSql.require(cur, writer, demand_id)
        update = decide(demand, allocation_id)
        if update.applied and update.allocation is not None:
            item = update.allocation
            cur.execute(
                "UPDATE manager_demand_allocations SET state=%s,received=%s,released=%s "
                "WHERE tenant_id=%s AND demand_id=%s AND allocation_id=%s",
                (
                    item.state.value,
                    item.received,
                    item.released,
                    writer.tenant_id,
                    demand_id,
                    allocation_id,
                ),
            )
        return update


class PostgresDemandLedger:
    """서버가 검증한 운영 run 문맥에서 장부를 부른다. 한 호출이 한 트랜잭션이다."""

    def __init__(self, derived: PostgresManagerDerivedTasks) -> None:
        self._derived = derived

    def open_demand(  # noqa: PLR0913
        self,
        context: RunContext,
        *,
        kind: DemandKind,
        subject: str,
        source_ref: str,
        needed_from: datetime,
        needed_until: datetime,
        quantity: Decimal,
        allowed_surplus: Decimal = Decimal(0),
    ) -> Demand:
        with self._command(context) as (cur, writer):
            return DemandLedgerSql.open_demand(
                cur,
                writer,
                kind=kind,
                subject=subject,
                source_ref=source_ref,
                needed_from=needed_from,
                needed_until=needed_until,
                quantity=quantity,
                allowed_surplus=allowed_surplus,
            )

    def read(self, context: RunContext, demand_id: str) -> Demand | None:
        with self._command(context) as (cur, writer):
            return DemandLedgerSql.read(cur, writer, demand_id)

    def allocate(
        self,
        context: RunContext,
        demand_id: str,
        *,
        source_ref: str,
        quantity: Decimal,
        available_at: datetime,
    ) -> AllocationDecision:
        with self._command(context) as (cur, writer):
            return DemandLedgerSql.allocate(
                cur,
                writer,
                demand_id,
                source_ref=source_ref,
                quantity=quantity,
                available_at=available_at,
            )

    def confirm(self, context: RunContext, demand_id: str, allocation_id: str) -> AllocationUpdate:
        with self._command(context) as (cur, writer):
            return DemandLedgerSql.confirm(cur, writer, demand_id, allocation_id)

    def receive(
        self, context: RunContext, demand_id: str, allocation_id: str, quantity: Decimal
    ) -> AllocationUpdate:
        with self._command(context) as (cur, writer):
            return DemandLedgerSql.receive(cur, writer, demand_id, allocation_id, quantity)

    def release(
        self,
        context: RunContext,
        demand_id: str,
        allocation_id: str,
        quantity: Decimal | None = None,
    ) -> AllocationUpdate:
        with self._command(context) as (cur, writer):
            return DemandLedgerSql.release(cur, writer, demand_id, allocation_id, quantity)

    @contextmanager
    def _command(self, context: RunContext) -> Iterator[tuple[Any, LedgerWriter]]:
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str) or not case_id:
            raise PermissionDenied("a demand is handled from its server-bound Case")
        if not context.identity.store_id:
            raise PermissionDenied("a demand belongs to the actual store of its run")
        with self._derived.command(context, case_id) as (cur, access, _source):
            yield (
                cur,
                LedgerWriter(
                    access.tenant_id,
                    str(context.identity.store_id),
                    access.actor_id,
                    context.identity.run_id,
                ),
            )


def _same_demand(held: Demand, wanted: Demand) -> bool:
    return (
        held.demand_id == wanted.demand_id
        and held.kind is wanted.kind
        and held.subject == wanted.subject
        and held.needed_from == wanted.needed_from
        and held.needed_until == wanted.needed_until
        and held.quantity == wanted.quantity
        and held.allowed_surplus == wanted.allowed_surplus
    )


if TYPE_CHECKING:

    def _conformance(adapter: PostgresDemandLedger) -> DemandLedgerPort:
        return adapter
