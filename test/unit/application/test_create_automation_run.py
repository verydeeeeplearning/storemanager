from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.application.automations.create_automation_run import (
    AutomationEventWorker,
    AutomationTriggerEvent,
    CreatedAutomationRun,
    PlatformServicePrincipal,
    create_automation_run,
)
from src.domain.errors import InvalidValue, PermissionDenied

TENANT_ID = "11111111-1111-1111-1111-111111111111"
AUTOMATION_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PRINCIPAL_ID = "99999999-9999-9999-9999-999999999999"
NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)


def _event() -> AutomationTriggerEvent:
    return AutomationTriggerEvent(
        tenant_id=TENANT_ID,
        automation_id=AUTOMATION_ID,
        trigger_kind="event",
        event_id="grant:deadline:2026-07-14",
        event_name="grant.deadline_near",
        occurred_at=NOW - timedelta(minutes=1),
        observed_at=NOW,
        payload_ref="normalized:grant:42",
        payload_hash="sha256:" + ("a" * 64),
    )


def _principal(**changes: object) -> PlatformServicePrincipal:
    values: dict[str, object] = {
        "tenant_id": TENANT_ID,
        "principal_id": PRINCIPAL_ID,
        "credential_version": "scheduler-2026-07",
        "revocation_epoch": 3,
        "active": True,
    }
    values.update(changes)
    return PlatformServicePrincipal(**values)  # type: ignore[arg-type]


class _Gateway:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def create_automation_run(self, **kwargs: object) -> CreatedAutomationRun:
        self.calls.append(kwargs)
        return CreatedAutomationRun(
            run_id=str(uuid4()),
            status="created",
            assignment="baseline",
            variant_ref="known-v1",
            model_name="deepseek-chat",
            created=True,
        )


def test_worker_boundary_resolves_server_principal_and_forwards_no_caller_identity() -> None:
    gateway = _Gateway()
    worker = AutomationEventWorker(
        resolve_principal=lambda tenant_id: _principal(tenant_id=tenant_id),
        gateway=gateway,
        salt_version="routing-v1",
        max_event_age=timedelta(minutes=5),
    )

    result = worker.handle(_event())

    assert result.created is True
    assert gateway.calls == [
        {
            "event": _event(),
            "principal": _principal(),
            "salt_version": "routing-v1",
            "allow_tenant_wide": False,
        }
    ]


@pytest.mark.parametrize(
    "event",
    (
        replace(_event(), observed_at=NOW - timedelta(minutes=2)),
        replace(_event(), occurred_at=NOW - timedelta(minutes=6)),
        replace(_event(), payload_hash="not-a-digest"),
        replace(_event(), payload_ref="raw ref with whitespace"),
        replace(_event(), event_id=""),
    ),
)
def test_invalid_or_stale_event_fails_before_runtime_creation(
    event: AutomationTriggerEvent,
) -> None:
    gateway = _Gateway()

    with pytest.raises(InvalidValue):
        create_automation_run(
            event,
            resolve_principal=lambda _tenant_id: _principal(),
            gateway=gateway,
            salt_version="routing-v1",
            max_event_age=timedelta(minutes=5),
        )

    assert gateway.calls == []


@pytest.mark.parametrize(
    "principal",
    (
        _principal(active=False),
        _principal(tenant_id="22222222-2222-2222-2222-222222222222"),
        _principal(principal_id="caller-controlled"),
        _principal(credential_version=""),
        _principal(revocation_epoch=-1),
    ),
)
def test_invalid_or_revoked_platform_principal_fails_closed(
    principal: PlatformServicePrincipal,
) -> None:
    gateway = _Gateway()

    with pytest.raises(PermissionDenied):
        create_automation_run(
            _event(),
            resolve_principal=lambda _tenant_id: principal,
            gateway=gateway,
            salt_version="routing-v1",
            max_event_age=timedelta(minutes=5),
        )

    assert gateway.calls == []
