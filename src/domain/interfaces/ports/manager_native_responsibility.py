"""PLAN_70 Phase 7: native repeating responsibilities, their rounds and the shared controls.

Ports for the adoption pass, the due round pass and the responsibility read/stop surface. Each
call rechecks the original acceptor, the current service and the parent state in its own
transaction; callers never choose actor, store, epoch or slot.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_native_responsibility import NativeResponsibility
    from src.domain.interfaces.ports.manager_wakeups import DueWakeup


@dataclass(frozen=True, slots=True)
class NativeRoundResult:
    """A round that was opened, replayed or closed without opening anything."""

    status: Literal["created", "existing", "closed"]
    run_id: str | None = None
    round_id: str | None = None
    child_case_id: str | None = None
    responsibility_id: str | None = None


class ManagerNativeResponsibilityAdoptionPort(Protocol):
    def adopt_in_transaction(
        self, cur: Any, *, snapshot_id: str, access: Any
    ) -> NativeResponsibility | None:
        """Adopt one exact signed responsibility once, in the acceptor's own session."""
        ...

    def adopt_pending(self, tenant_id: str, *, limit: int = 100) -> tuple[tuple[str, str], ...]:
        """Bounded backlog pass over accepted responsibilities that have no parent yet."""
        ...


class ManagerNativeRoundsPort(Protocol):
    def ensure_due(self, due: DueWakeup, *, owner: str, salt_version: str) -> NativeRoundResult:
        """Claim CAS -> child Case -> witness -> next promise -> service run, atomically."""
        ...


@dataclass(frozen=True, slots=True)
class NativeRoundView:
    round_id: str
    ordinal: int
    slot_at: datetime
    business_date: date
    child_case_id: str
    child_lifecycle: str


#: 완료 조건 문구의 종류. 점주에게 보이는 `fact:...` 형태의 앞 토큰이며 웹 라벨 표가 대조한다.
NativeConditionKind = Literal["fact", "internal_write", "approval", "external_receipt"]


@dataclass(frozen=True, slots=True)
class NativeResponsibilityReview:
    """Private to the original acceptor: the reviewed work text and completion conditions."""

    work_summary: str
    completion_conditions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class NativeResponsibilityView:
    """Shared metadata. It names no acceptor and carries no review text."""

    responsibility_id: str
    store_id: str
    feature_id: str
    state: Literal["active", "stopped"]
    phase: Literal["running", "ended", "stopped"]
    version: int
    stop_epoch: int
    starts_at: datetime
    ends_at: datetime
    recurrence_seconds: int
    created_at: datetime
    next_round_at: datetime | None = None
    last_round_at: datetime | None = None
    stopped_at: datetime | None = None
    rounds: tuple[NativeRoundView, ...] = ()
    review: NativeResponsibilityReview | None = None
    can_view_review: bool = False


class ManagerNativeResponsibilityControlsPort(Protocol):
    def list(self, identity: Any, *, store_id: str) -> tuple[NativeResponsibilityView, ...]:
        """Shared metadata for the store; every store manager may read it."""
        ...

    def get(
        self, identity: Any, responsibility_id: str, *, store_id: str
    ) -> NativeResponsibilityView:
        """Metadata and recent rounds; the review text only for the original acceptor."""
        ...

    def stop(
        self,
        identity: Any,
        responsibility_id: str,
        *,
        store_id: str,
        expected_version: int,
        expected_stop_epoch: int,
        idempotency_key: str,
    ) -> NativeResponsibilityView:
        """Version/epoch CAS stop. One transaction closes promises and stops linked work."""
        ...

    def resume(
        self, identity: Any, responsibility_id: str, *, store_id: str
    ) -> NativeResponsibilityView:
        """Always refused: a stopped responsibility needs a new review, never a resume."""
        ...
