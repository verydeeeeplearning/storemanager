"""Server-only schedule/event boundary for trusted proactive graph runs."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID

from src.domain.errors import InvalidValue, PermissionDenied

_SHA256 = re.compile(r"sha256:[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class AutomationTriggerEvent:
    tenant_id: str
    automation_id: str
    trigger_kind: Literal["schedule", "event"]
    event_id: str
    event_name: str | None
    occurred_at: datetime
    observed_at: datetime
    payload_ref: str
    payload_hash: str


@dataclass(frozen=True)
class PlatformServicePrincipal:
    tenant_id: str
    principal_id: str
    credential_version: str
    revocation_epoch: int
    active: bool


@dataclass(frozen=True)
class CreatedAutomationRun:
    run_id: str
    status: str
    assignment: str
    variant_ref: str
    model_name: str
    created: bool


class AutomationRunGateway(Protocol):
    def create_automation_run(
        self,
        *,
        event: AutomationTriggerEvent,
        principal: PlatformServicePrincipal,
        salt_version: str,
        allow_tenant_wide: bool,
    ) -> CreatedAutomationRun: ...


PrincipalResolver = Callable[[str], PlatformServicePrincipal]


def _uuid(value: str, field: str) -> None:
    try:
        UUID(value)
    except (ValueError, AttributeError) as exc:
        raise InvalidValue(f"{field} must be a UUID") from exc


def _validate_event(event: AutomationTriggerEvent, max_event_age: timedelta) -> None:
    _uuid(event.tenant_id, "tenant_id")
    _uuid(event.automation_id, "automation_id")
    if not event.event_id.strip() or len(event.event_id) > 300:
        raise InvalidValue("event_id is required and must be at most 300 characters")
    if event.trigger_kind == "event":
        if event.event_name is None or not event.event_name.strip():
            raise InvalidValue("event trigger requires event_name")
    elif event.event_name is not None:
        raise InvalidValue("schedule trigger cannot provide event_name")
    if (
        not event.payload_ref
        or ":" not in event.payload_ref
        or any(char.isspace() for char in event.payload_ref)
    ):
        raise InvalidValue("payload_ref must be an opaque non-whitespace reference")
    if not _SHA256.fullmatch(event.payload_hash):
        raise InvalidValue("payload_hash must be a canonical sha256 digest")
    if (
        event.occurred_at.utcoffset() is None
        or event.observed_at.utcoffset() is None
        or max_event_age <= timedelta(0)
    ):
        raise InvalidValue("event timestamps and max age must be timezone-aware and positive")
    age = event.observed_at - event.occurred_at
    if age < timedelta(0) or age > max_event_age:
        raise InvalidValue("automation event is future-dated or stale")


def _validate_principal(principal: PlatformServicePrincipal, *, tenant_id: str) -> None:
    try:
        _uuid(principal.principal_id, "principal_id")
    except InvalidValue as exc:
        raise PermissionDenied("platform service identity is invalid") from exc
    if (
        not principal.active
        or principal.tenant_id != tenant_id
        or not principal.credential_version.strip()
        or type(principal.revocation_epoch) is not int
        or principal.revocation_epoch < 0
    ):
        raise PermissionDenied("platform service identity is inactive or outside tenant scope")


def create_automation_run(
    event: AutomationTriggerEvent,
    *,
    resolve_principal: PrincipalResolver,
    gateway: AutomationRunGateway,
    salt_version: str,
    max_event_age: timedelta,
    allow_tenant_wide: bool = False,
) -> CreatedAutomationRun:
    """Resolve server authority and atomically create/replay one frozen graph run.

    No actor, capability, model, or policy version is accepted from the caller.
    The gateway resolves those values from the locked automation and control plane.
    """

    _validate_event(event, max_event_age)
    if not salt_version.strip():
        raise InvalidValue("runtime routing salt version is required")
    try:
        principal = resolve_principal(event.tenant_id)
    except Exception as exc:  # fail closed when server identity control plane is unavailable
        raise PermissionDenied("platform service identity is unavailable") from exc
    _validate_principal(principal, tenant_id=event.tenant_id)
    return gateway.create_automation_run(
        event=event,
        principal=principal,
        salt_version=salt_version,
        allow_tenant_wide=allow_tenant_wide,
    )


@dataclass(frozen=True)
class AutomationEventWorker:
    """Minimal scheduler/event-worker adapter; intentionally not an HTTP surface."""

    resolve_principal: PrincipalResolver
    gateway: AutomationRunGateway
    salt_version: str
    max_event_age: timedelta
    allow_tenant_wide: bool = False

    def handle(self, event: AutomationTriggerEvent) -> CreatedAutomationRun:
        return create_automation_run(
            event,
            resolve_principal=self.resolve_principal,
            gateway=self.gateway,
            salt_version=self.salt_version,
            max_event_age=self.max_event_age,
            allow_tenant_wide=self.allow_tenant_wide,
        )
