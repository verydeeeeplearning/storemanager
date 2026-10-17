"""The verified repository principal shared by the manager persistence owners.

The Decision, event, and responsibility repository ports that lived here were removed in
PLAN_70 8.4 with their only adapters; native owners take this actor as lookup context.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from src.domain.errors import CrossTenantAccess, InvalidValue

if TYPE_CHECKING:
    from src.domain.entities.manager_responsibility import ManagerWorkScope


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
