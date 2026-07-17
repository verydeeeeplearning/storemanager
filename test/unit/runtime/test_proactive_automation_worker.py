from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)
from src.infrastructure.runtime.run_factory import (
    _automation_authority_context_matches,
)

TENANT_ID = "11111111-1111-1111-1111-111111111111"
PRINCIPAL_ID = "99999999-9999-9999-9999-999999999999"


class _Cursor:
    def __init__(self, row: dict[str, Any] | None) -> None:
        self.row = row
        self.query = ""
        self.params: tuple[object, ...] = ()

    def execute(self, query: str, params: tuple[object, ...]) -> None:
        self.query = query
        self.params = params

    def fetchone(self) -> dict[str, Any] | None:
        return self.row


def _row(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "tenant_id": TENANT_ID,
        "principal_id": PRINCIPAL_ID,
        "credential_version": "scheduler-2026-07",
        "revocation_epoch": 3,
        "active": True,
        "audit_principal_id": PRINCIPAL_ID,
        "audit_credential_version": "scheduler-2026-07",
        "audit_revocation_epoch": 3,
        "audit_action": "rotated",
        "human_membership": False,
    }
    row.update(changes)
    return row


def test_resolver_locks_and_returns_only_audited_current_credential() -> None:
    cursor = _Cursor(_row())

    principal = resolve_platform_service_principal_from_cursor(cursor, TENANT_ID)

    assert principal.principal_id == PRINCIPAL_ID
    assert principal.credential_version == "scheduler-2026-07"
    assert principal.revocation_epoch == 3
    assert cursor.params == (TENANT_ID,)
    # The row lock itself lives inside app.lock_proactive_service_principal so the
    # app role stays SELECT-only (FOR SHARE would require UPDATE privilege).
    # Migration 0069 owns the FOR SHARE assertion; here we only pin that the app
    # layer never inlines its own lock query and always goes through the function.
    assert "app.lock_proactive_service_principal(%s::uuid)" in cursor.query
    assert "FOR SHARE" not in cursor.query


@pytest.mark.parametrize(
    "change",
    [
        {"active": False, "audit_action": "revoked"},
        {"audit_credential_version": "scheduler-stale"},
        {"audit_revocation_epoch": 2},
        {"human_membership": True},
    ],
)
def test_resolver_rejects_revoked_stale_or_human_identity(
    change: dict[str, object],
) -> None:
    with pytest.raises(PermissionDenied, match="revoked or inconsistent"):
        resolve_platform_service_principal_from_cursor(_Cursor(_row(**change)), TENANT_ID)


def test_resolver_rejects_missing_tenant_identity() -> None:
    with pytest.raises(PermissionDenied, match="unavailable"):
        resolve_platform_service_principal_from_cursor(_Cursor(None), TENANT_ID)


def test_rotation_retry_keeps_exact_event_authority_but_not_old_credential() -> None:
    frozen = {
        "authority_kind": "automation",
        "automation_id": "a1",
        "source_event_id": "event-1",
        "service_credential_version": "v1",
        "service_revocation_epoch": 1,
    }
    rotated = {
        **frozen,
        "service_credential_version": "v2",
        "service_revocation_epoch": 2,
    }

    assert _automation_authority_context_matches(frozen, rotated)
    assert not _automation_authority_context_matches(
        frozen, {**rotated, "source_event_id": "event-2"}
    )
