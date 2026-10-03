"""Persistence boundaries for manager contracts; no new execution engine (PLAN_68 K01)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable
from uuid import UUID

from src.domain.errors import CrossTenantAccess, InvalidValue

if TYPE_CHECKING:
    from src.domain.entities.manager_events import ManagerEvent
    from src.domain.entities.manager_next_action import ManagerNextAction, NextActionSubjectKind
    from src.domain.entities.manager_responsibility import ManagerResponsibility, ManagerWorkScope


@dataclass(frozen=True, slots=True)
class ManagerRepositoryActor:
    """Verified request principal, distinct from resource scope and historical audit actor.

    This value carries lookup context, not durable authorization. Every repository
    call must revalidate current human membership/role/store grants, or the service
    credential and revocation state. An old authorization_ref is not an allow flag.
    No event.actor_ref or model-supplied identity can replace this explicit input.

    The current PostgreSQL adapter derives human refs as membership:<row UUID>
    with epoch zero (membership rows have no epoch counter). Service refs are
    proactive-credential:<operator version> with the canonical service epoch.
    Server resolvers produce these refs and each call checks their current rows.
    """

    tenant_id: str
    principal_id: str
    principal_kind: Literal["human", "service"]
    authorization_ref: str
    authenticated_at: datetime
    revocation_epoch: int

    def __post_init__(self) -> None:
        if not isinstance(self.tenant_id, str):
            raise InvalidValue("repository actor tenant_id must be a UUID")
        try:
            UUID(self.tenant_id)
        except ValueError as exc:
            raise InvalidValue("repository actor tenant_id must be a UUID") from exc
        for label in ("principal_id", "authorization_ref"):
            value = getattr(self, label)
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > 512
                or any(ord(char) < 32 for char in value)
            ):
                raise InvalidValue(f"repository actor {label} must be bounded nonempty text")
        if not isinstance(self.principal_kind, str) or self.principal_kind not in {
            "human",
            "service",
        }:
            raise InvalidValue("repository actor principal_kind must be human or service")
        if (
            not isinstance(self.authenticated_at, datetime)
            or self.authenticated_at.tzinfo is None
            or self.authenticated_at.utcoffset() is None
        ):
            raise InvalidValue("repository actor authenticated_at must be timezone-aware")
        if type(self.revocation_epoch) is not int or self.revocation_epoch < 0:
            raise InvalidValue("repository actor revocation_epoch must be a nonnegative integer")

    def require_scope(self, scope: ManagerWorkScope) -> None:
        """Tenant consistency only; the adapter still checks current store/role access."""
        if self.tenant_id != scope.tenant_id:
            raise CrossTenantAccess("repository actor and resource tenant differ")


@runtime_checkable
class ManagerResponsibilityRepositoryPort(Protocol):
    """Implementations enforce current access, composite scope keys and atomic audit.

    A replay with the same key returns the original value; a different payload or
    stale version raises ManagerContractConflict. No provider/model call belongs
    inside these transactions. References are checked against canonical owners.
    Every call revalidates actor's current membership/credential/revocation before
    data access, including idempotent replay. scope and event.actor_ref are not auth.
    """

    def get(
        self, responsibility_id: str, *, scope: ManagerWorkScope, actor: ManagerRepositoryActor
    ) -> ManagerResponsibility | None: ...

    def create(
        self,
        responsibility: ManagerResponsibility,
        *,
        actor: ManagerRepositoryActor,
        event: ManagerEvent,
        idempotency_key: str,
    ) -> ManagerResponsibility: ...

    def compare_and_set(
        self,
        responsibility: ManagerResponsibility,
        *,
        actor: ManagerRepositoryActor,
        expected_version: int,
        expected_stop_epoch: int,
        event: ManagerEvent,
        idempotency_key: str,
    ) -> ManagerResponsibility: ...


@runtime_checkable
class ManagerDecisionRepositoryPort(Protocol):
    """Immutable decisions, with selection fenced by current subject and head versions.

    append does not select or dispatch. Selection rechecks current policy, facts
    and stop state before its transaction and fences those versions in the CAS.
    Intent-draft decisions cannot become executable work without confirmed links.
    Every method revalidates current actor access; select also fences canonical
    lifecycle admission and basis metadata, not only model-provided version values.
    Selection binds runtime_artifact_ref/model/prompt/executable to the actual
    deployment manifest and tool registry; proposal labels cannot supply authority.
    """

    def get(
        self, decision_id: str, *, scope: ManagerWorkScope, actor: ManagerRepositoryActor
    ) -> ManagerNextAction | None: ...

    def append(
        self, decision: ManagerNextAction, *, actor: ManagerRepositoryActor, event: ManagerEvent
    ) -> ManagerNextAction: ...

    def selected(
        self,
        *,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
        subject_kind: NextActionSubjectKind,
        subject_id: str,
    ) -> tuple[int, ManagerNextAction] | None:
        """Return (head version, decision); no head is represented by None."""
        ...

    def select(
        self,
        decision: ManagerNextAction,
        *,
        actor: ManagerRepositoryActor,
        expected_head_version: int,
        expected_subject_version: int,
        expected_stop_epoch: int,
        event: ManagerEvent,
    ) -> int:
        """Atomically select and append audit; return head version (initial expected=0)."""
        ...


@runtime_checkable
class ManagerEventRepositoryPort(Protocol):
    """Normalized inbox/audit boundary; delivery is at least once.

    Check actor's current membership or service credential/revocation on every call.
    event.actor_ref describes the originating audit actor and cannot authorize the
    caller, even for an identical source replay. Enforce actor/resource tenant scope.
    """

    def append(self, event: ManagerEvent, *, actor: ManagerRepositoryActor) -> ManagerEvent:
        """Return original for identical source replay; reject conflicting content."""
        ...

    def find_source(
        self,
        source: str,
        source_event_id: str,
        *,
        scope: ManagerWorkScope,
        actor: ManagerRepositoryActor,
    ) -> ManagerEvent | None: ...
