"""하나의 수요를 여러 행동이 중복으로 채우지 않게 하는 할당 장부 (PLAN71 R3, RT-02, REV-05/06).

부족한 재고 10개를 A 공급자에게 주문했는데 결과를 알 수 없다고 하자. 새 계획이 B 공급자 주문이나
지점 이동을 다른 행동으로 만들면, 남은 예산과 현재 위임을 모두 통과해도 나중에 A의 성공이 확인될 때
같은 부족분을 두 번 채우게 된다. 결원도 같다. 가용성 문의에 여러 명이 "가능하다"고 답했다고 해서
한 자리를 여러 명이 채운 것이 아니다. 이 모듈은 수요와 그 수요를 채우려는 공급 예정량을 한 장부로
묶고, 다음 규칙을 정한다.

1. 수요는 대상(품목 또는 직무), 필요 시점, 수량, 허용하는 초과량을 가진다.
2. 공급 예정량(할당)은 결과가 불명이어도 수량을 점유한다. 점유한 합이 수요와 허용 초과량의 합을
   넘으면 새 할당을 거절한다. 거절된 행동은 실제 미충족분이 남아 있는 만큼만 다시 낸다.
3. 필요 시점 뒤에 도착하는 공급은 이 수요를 채우지 못한다. 같은 공급은 다른 날의 수요에 따로
   할당한다. 오늘 수요 때문에 모레 공급이 막히지 않는다.
4. 받은 양과 풀어 준 양을 나누어 센다. 일부만 도착하면 받은 만큼만 충족이고, 남은 예정량은
   기다리거나 풀어 준다. 풀어 준 할당에 늦게 도착한 성공은 이 수요를 다시 채운 것으로 세지 않고
   초과 수령으로 남긴다. 같은 물량이 두 번 합산되지 않는다.
5. 같은 행동의 재전송은 같은 할당을 돌려주고, 같은 행동이 다른 수량으로 오면 충돌이다.

이 모듈은 시계와 저장소를 갖지 않는다. 데이터베이스가 같은 합계 규칙을 잠금 아래에서 다시 확인한다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.errors import InvalidValue

MAX_QUANTITY = Decimal("1000000")
SUBJECT_MAX_LENGTH = 120
SOURCE_REF_MAX_LENGTH = 200


class DemandKind(StrEnum):
    STAFFING = "staffing"  # 결원: 수량은 필요한 인원이다.
    INVENTORY = "inventory"  # 재고: 수량은 부족한 단위 수이다.


class AllocationState(StrEnum):
    POTENTIAL = "potential"  # 결과를 알 수 없거나 아직 확정되지 않았다. 수량을 점유한다.
    CONFIRMED = "confirmed"  # 공급자나 담당자가 받아들였다. 수량을 점유한다.


class AllocationRefusal(StrEnum):
    NOT_IN_TIME = "not_in_time"
    OVER_ALLOCATED = "over_allocated"
    CONFLICTING_SOURCE = "conflicting_source"
    UNKNOWN_ALLOCATION = "unknown_allocation"
    ALREADY_SETTLED = "already_settled"
    EXCEEDS_ALLOCATION = "exceeds_allocation"  # 풀어 줄 양이 남은 예정량보다 많다.
    SOURCE_RELEASED = "source_released"  # 이 참조는 전부 풀렸다. 다시 채우려면 새 참조가 필요하다.


def _quantity(value: object, what: str, *, allow_zero: bool = False) -> None:
    valid = (
        isinstance(value, Decimal)
        and value.is_finite()
        and value <= MAX_QUANTITY
        and (value >= 0 if allow_zero else value > 0)
    )
    if not valid:
        raise InvalidValue(f"{what} must be a finite decimal within the allowed quantity range")


def _text(value: object, what: str, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidValue(f"{what} must be nonblank text of at most {limit} characters")


@dataclass(frozen=True, slots=True)
class Allocation:
    """수요에 연결된 공급 예정량 하나. 받은 양과 풀어 준 양을 따로 센다."""

    allocation_id: str
    source_ref: str
    quantity: Decimal
    available_at: datetime
    state: AllocationState
    received: Decimal = Decimal(0)
    released: Decimal = Decimal(0)
    # Source-derived quantity; None keeps the binary contract for other supply domains.
    confirmed_pending_quantity: Decimal | None = None

    def __post_init__(self) -> None:
        _uuid(self.allocation_id, "allocation")
        _text(self.source_ref, "allocation source", SOURCE_REF_MAX_LENGTH)
        _quantity(self.quantity, "allocation quantity")
        _quantity(self.received, "received quantity", allow_zero=True)
        _quantity(self.released, "released quantity", allow_zero=True)
        _aware(self.available_at, "allocation supply time")
        if not isinstance(self.state, AllocationState):
            raise InvalidValue("allocation needs its closed state")
        if self.received + self.released > self.quantity:
            raise InvalidValue("received and released quantities cannot exceed the allocation")
        if self.confirmed_pending_quantity is not None:
            _quantity(
                self.confirmed_pending_quantity, "confirmed pending quantity", allow_zero=True
            )
            if self.confirmed_pending_quantity > self.pending:
                raise InvalidValue("confirmed pending quantity cannot exceed pending supply")

    @property
    def occupied(self) -> Decimal:
        """수요를 채운 것으로 잡힌 양. 받은 양과 아직 기다리는 양을 모두 포함한다."""
        return self.quantity - self.released

    @property
    def pending(self) -> Decimal:
        """아직 받지 못했고 풀어 주지도 않은 양."""
        return self.quantity - self.received - self.released

    @property
    def settled(self) -> bool:
        return self.pending == 0

    @property
    def confirmed_pending(self) -> Decimal:
        if self.confirmed_pending_quantity is not None:
            return self.confirmed_pending_quantity
        return self.pending if self.state is AllocationState.CONFIRMED else Decimal(0)

    @property
    def potential_pending(self) -> Decimal:
        return self.pending - self.confirmed_pending


@dataclass(frozen=True, slots=True)
class Demand:
    demand_id: str
    kind: DemandKind
    subject: str
    needed_from: datetime
    needed_until: datetime
    quantity: Decimal
    allowed_surplus: Decimal = Decimal(0)
    allocations: tuple[Allocation, ...] = ()

    def __post_init__(self) -> None:
        _uuid(self.demand_id, "demand")
        _text(self.subject, "demand subject", SUBJECT_MAX_LENGTH)
        _aware(self.needed_from, "demand start")
        _aware(self.needed_until, "demand deadline")
        _quantity(self.quantity, "demand quantity")
        _quantity(self.allowed_surplus, "allowed surplus", allow_zero=True)
        if not isinstance(self.kind, DemandKind):
            raise InvalidValue("demand needs its closed kind")
        if self.needed_until < self.needed_from:
            raise InvalidValue("a demand ends no earlier than it starts")
        if not isinstance(self.allocations, tuple):
            raise InvalidValue("demand allocations are an immutable tuple")
        refs = [item.source_ref for item in self.allocations]
        ids = [item.allocation_id for item in self.allocations]
        if len(set(refs)) != len(refs) or len(set(ids)) != len(ids):
            raise InvalidValue("an allocation is identified once by its id and once by its source")
        if self.occupied > self.quantity + self.allowed_surplus:
            raise InvalidValue("allocations cannot occupy more than the demand and its surplus")

    @property
    def occupied(self) -> Decimal:
        return sum((item.occupied for item in self.allocations), Decimal(0))

    @property
    def received(self) -> Decimal:
        return sum((item.received for item in self.allocations), Decimal(0))

    @property
    def confirmed_pending(self) -> Decimal:
        """받아들여졌지만 아직 도착하지 않은 양."""
        return sum(
            (item.confirmed_pending for item in self.allocations),
            Decimal(0),
        )

    @property
    def potential_pending(self) -> Decimal:
        """결과를 모르거나 확정 전이어서 아직 도착하지 않은 양."""
        return sum(
            (item.potential_pending for item in self.allocations),
            Decimal(0),
        )

    @property
    def unmet(self) -> Decimal:
        """어떤 할당도 점유하지 않은 실제 미충족분. 이만큼은 새 행동으로 채울 수 있다."""
        return max(Decimal(0), self.quantity - self.occupied)

    @property
    def room(self) -> Decimal:
        """허용 초과량까지 합해 더 점유할 수 있는 양."""
        return max(Decimal(0), self.quantity + self.allowed_surplus - self.occupied)

    @property
    def fulfilled(self) -> bool:
        """실제로 받은 양이 수요를 채웠다. 예정량이나 문의에 대한 답은 세지 않는다."""
        return self.received >= self.quantity

    def allocation(self, allocation_id: str) -> Allocation | None:
        return next(
            (item for item in self.allocations if item.allocation_id == allocation_id), None
        )


@dataclass(frozen=True, slots=True)
class AllocationRequest:
    allocation_id: str
    source_ref: str
    quantity: Decimal
    available_at: datetime

    def __post_init__(self) -> None:
        _uuid(self.allocation_id, "allocation")
        _text(self.source_ref, "allocation source", SOURCE_REF_MAX_LENGTH)
        _quantity(self.quantity, "allocation quantity")
        _aware(self.available_at, "allocation supply time")


@dataclass(frozen=True, slots=True)
class AllocationDecision:
    allocated: bool
    refusal: AllocationRefusal | None = None
    demand: Demand | None = None
    allocation: Allocation | None = None
    replayed: bool = False
    #: 거절했을 때 더 점유할 수 있는 양. 행동은 이 만큼 이하로 다시 낸다.
    room: Decimal | None = None


def decide_allocation(demand: Demand, request: AllocationRequest) -> AllocationDecision:
    """공급 예정량을 수요에 연결할 수 있는지 정한다. 점유한 합이 허용량을 넘으면 거절한다."""
    held = next(
        (item for item in demand.allocations if item.source_ref == request.source_ref), None
    )
    if held is not None:
        same = (
            held.quantity == request.quantity
            and held.available_at == request.available_at
            and held.allocation_id == request.allocation_id
        )
        if not same:
            return AllocationDecision(False, AllocationRefusal.CONFLICTING_SOURCE, demand)
        if held.occupied == 0:
            # 전부 풀린 참조를 다시 보내면 점유한 것처럼 답하지 않는다. 풀린 자리는 이미 다른
            # 행동이 채웠을 수 있으므로, 다시 채우려면 새 참조로 새로 요청한다.
            return AllocationDecision(False, AllocationRefusal.SOURCE_RELEASED, demand, held)
        return AllocationDecision(True, None, demand, held, replayed=True)
    if request.available_at > demand.needed_until:
        return AllocationDecision(False, AllocationRefusal.NOT_IN_TIME, demand, room=demand.room)
    if request.quantity > demand.room:
        return AllocationDecision(False, AllocationRefusal.OVER_ALLOCATED, demand, room=demand.room)
    created = Allocation(
        request.allocation_id,
        request.source_ref,
        request.quantity,
        request.available_at,
        AllocationState.POTENTIAL,
    )
    return AllocationDecision(
        True,
        None,
        replace(demand, allocations=(*demand.allocations, created)),
        created,
        room=demand.room,
    )


@dataclass(frozen=True, slots=True)
class AllocationUpdate:
    applied: bool
    refusal: AllocationRefusal | None = None
    demand: Demand | None = None
    allocation: Allocation | None = None
    #: 풀어 준 할당에 늦게 도착한 양처럼 이 수요를 채우는 데 세지 않는 수령량.
    surplus_received: Decimal = Decimal(0)


def _swap(demand: Demand, updated: Allocation) -> Demand:
    return replace(
        demand,
        allocations=tuple(
            updated if item.allocation_id == updated.allocation_id else item
            for item in demand.allocations
        ),
    )


def confirm_allocation(demand: Demand, allocation_id: str) -> AllocationUpdate:
    """공급자나 담당자가 받아들였다. 점유량은 그대로이고 상태만 확정으로 바뀐다."""
    item = demand.allocation(allocation_id)
    if item is None:
        return AllocationUpdate(False, AllocationRefusal.UNKNOWN_ALLOCATION, demand)
    if item.settled:
        return AllocationUpdate(False, AllocationRefusal.ALREADY_SETTLED, demand, item)
    updated = replace(
        item,
        state=AllocationState.CONFIRMED,
        confirmed_pending_quantity=item.pending
        if item.confirmed_pending_quantity is not None
        else None,
    )
    return AllocationUpdate(True, None, _swap(demand, updated), updated)


def receive_allocation(demand: Demand, allocation_id: str, quantity: Decimal) -> AllocationUpdate:
    """실제로 받았다(입고 또는 출근). 받을 예정이던 양까지만 충족으로 센다.

    예정량을 넘는 양은 충족이 아니라 초과 수령으로 돌려준다. 풀어 준 양에 늦게 도착한 성공도
    여기에 든다. 그래서 같은 물량이 이 수요를 두 번 채우는 일이 없다.
    """
    _quantity(quantity, "received quantity")
    item = demand.allocation(allocation_id)
    if item is None:
        return AllocationUpdate(False, AllocationRefusal.UNKNOWN_ALLOCATION, demand)
    counted = min(quantity, item.pending)
    surplus = quantity - counted
    if counted == 0:
        return AllocationUpdate(
            False, AllocationRefusal.ALREADY_SETTLED, demand, item, surplus_received=surplus
        )
    # An actual part does not prove that the supplier accepted the unreceived balance.
    state = AllocationState.CONFIRMED if counted == item.pending else item.state
    updated = replace(
        item,
        received=item.received + counted,
        state=state,
        confirmed_pending_quantity=(
            max(Decimal(0), item.confirmed_pending - counted)
            if item.confirmed_pending_quantity is not None
            else None
        ),
    )
    return AllocationUpdate(True, None, _swap(demand, updated), updated, surplus_received=surplus)


def release_allocation(
    demand: Demand, allocation_id: str, quantity: Decimal | None = None
) -> AllocationUpdate:
    """아직 받지 못한 예정량을 풀어 준다. 취소, 거절, 만료, 일부 도착 뒤의 남은 양이 여기에 든다."""
    item = demand.allocation(allocation_id)
    if item is None:
        return AllocationUpdate(False, AllocationRefusal.UNKNOWN_ALLOCATION, demand)
    if item.settled:
        return AllocationUpdate(False, AllocationRefusal.ALREADY_SETTLED, demand, item)
    amount = item.pending if quantity is None else quantity
    _quantity(amount, "released quantity")
    if amount > item.pending:
        return AllocationUpdate(False, AllocationRefusal.EXCEEDS_ALLOCATION, demand, item)
    updated = replace(
        item,
        released=item.released + amount,
        confirmed_pending_quantity=(
            max(Decimal(0), item.confirmed_pending - amount)
            if item.confirmed_pending_quantity is not None
            else None
        ),
    )
    return AllocationUpdate(True, None, _swap(demand, updated), updated)


__all__ = [
    "MAX_QUANTITY",
    "Allocation",
    "AllocationDecision",
    "AllocationRefusal",
    "AllocationRequest",
    "AllocationState",
    "AllocationUpdate",
    "Demand",
    "DemandKind",
    "confirm_allocation",
    "decide_allocation",
    "receive_allocation",
    "release_allocation",
]
