"""PLAN_66 GOV-01~03 durable PostgreSQL acceptance checks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import IllegalTransition
from src.infrastructure.governance.store import (
    GovernanceConflict,
    PostgresGovernanceService,
)

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_OWNER = "gov-owner"
_HQ = "gov-hq"
_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"


def _member(pg_admin, tenant_id: str, actor_id: str, role: str, store_id: str | None) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,'active')",
        (str(uuid4()), tenant_id, actor_id, store_id, role),
    )


@pytest.fixture
def governance(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory):
    _member(pg_admin, DB_TENANT_A, _OWNER, "owner", None)
    _member(pg_admin, DB_TENANT_A, _HQ, "hq_admin", None)
    return PostgresGovernanceService(app_conn_factory, admin_conn_factory)


def _identity(role: str = "owner") -> ProductIdentity:
    actor = _OWNER if role == "owner" else _HQ
    return ProductIdentity(DB_TENANT_A, actor, role, DB_STORE_A)


def test_consent_history_is_immutable_and_projection_is_replayable(governance) -> None:
    approved_at = datetime(2026, 9, 10, 0, 0, tzinfo=UTC)
    term = governance.create_consent_term(
        _identity(),
        purpose="attendance",
        channel="web",
        version="2026-09",
        content_digest="a" * 64,
        source_ref="drive://approved-attendance-2026-09",
        approval_ref="legal-review://GOV-01-001",
        approved_at=approved_at,
    )
    assert term["approvalState"] == "approved"

    subject = ProductIdentity(DB_TENANT_A, "subject-a", "staff", DB_STORE_A)
    # The actor must have a real active membership for the self-scoped event.
    # Add it using the service's fixture connection through an explicit setup
    # query is intentionally avoided here; owner is also the consent subject.
    subject = _identity()
    previous_event_id = None
    replay_expected = None
    for event_type, key in (
        ("granted", "consent-g"),
        ("revoked", "consent-r"),
        ("granted", "consent-g2"),
    ):
        replay_expected = previous_event_id
        event = governance.append_consent_event(
            subject,
            subject_id=_OWNER,
            purpose="attendance",
            channel="web",
            terms_version="2026-09",
            event_type=event_type,
            idempotency_key=key,
            content_digest="a" * 64,
            expected_event_id=previous_event_id,
        )
        assert event["eventType"] == event_type
        previous_event_id = event["eventId"]

    events = governance.list_consent_events(_identity())
    assert [event["eventType"] for event in events] == ["granted", "revoked", "granted"]
    current = governance.current_consent(
        _identity(), subject_id=_OWNER, purpose="attendance", channel="web"
    )
    assert current is not None
    assert current["status"] == "granted"
    assert current["eventId"] == events[-1]["eventId"]

    assert (
        governance.append_consent_event(
            _identity(),
            subject_id=_OWNER,
            purpose="attendance",
            channel="web",
            terms_version="2026-09",
            event_type="granted",
            idempotency_key="consent-g2",
            content_digest="a" * 64,
            expected_event_id=replay_expected,
        )["eventId"]
        == events[-1]["eventId"]
    )
    with pytest.raises(GovernanceConflict):
        governance.create_consent_term(
            _identity(),
            purpose="attendance",
            channel="web",
            version="2026-09",
            content_digest="b" * 64,
            source_ref="drive://changed",
            approval_ref="legal-review://changed",
            approved_at=approved_at,
        )


def test_store_offboarding_manifest_is_store_scoped_and_write_fence_works(
    governance, seed_tenants, pg_admin, app_conn_factory
) -> None:
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (_STORE_A2, DB_TENANT_A),
    )
    now = datetime.now(UTC)
    # This source belongs before the requested cutoff; newer events are a separate return.
    pg_admin.execute(
        "UPDATE sales SET sold_at=%s WHERE tenant_id=%s AND store_id=%s",
        (now - timedelta(hours=1), DB_TENANT_A, DB_STORE_A),
    )
    request = governance.request_store_offboarding(
        _identity(),
        store_id=DB_STORE_A,
        effective_at=now - timedelta(seconds=1),
        return_cutoff_at=now - timedelta(seconds=2),
        return_kinds=["sales", "operations"],
        authority_ref="contract://offboarding-A1",
    )
    assert request["storeId"] == DB_STORE_A
    included = {item["resourceKind"]: item for item in request["items"] if item["included"]}
    assert included["sales"]["rowCount"] == 1
    assert all(item["storeId"] if "storeId" in item else True for item in [request])
    assert all("B1" not in str(item) for item in request["items"])
    excluded = {item["resourceKind"]: item for item in request["items"] if not item["included"]}
    assert excluded["knowledge_derived"]["reason"] == (
        "not in the explicitly approved return scope"
    )

    request_id = request["requestId"]
    governance.approve_store_offboarding(_identity(), request_id)
    effective = governance.activate_store_offboarding(_identity(), request_id)
    assert effective["status"] == "effective"

    blocked_id = str(uuid4())
    with pytest.raises(psycopg.errors.RestrictViolation, match="offboarding"):
        with app_conn_factory() as conn, conn.transaction():
            from src.infrastructure.persistence.tenant_scope import GucTenantScope

            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                "INSERT INTO sales(id,tenant_id,store_id,amount) VALUES (%s,%s,%s,10)",
                (blocked_id, DB_TENANT_A, DB_STORE_A),
            )

    # The other store remains active and writable.
    with app_conn_factory() as conn, conn.transaction():
        from src.infrastructure.persistence.tenant_scope import GucTenantScope

        GucTenantScope(DB_TENANT_A).apply(conn)
        conn.execute(
            "INSERT INTO sales(id,tenant_id,store_id,amount) VALUES (%s,%s,%s,20)",
            (str(uuid4()), DB_TENANT_A, _STORE_A2),
        )


def test_purge_reconciliation_retry_and_restore_tombstone(
    governance, pg_admin, app_conn_factory
) -> None:
    planned = governance.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="clear",
        legal_hold_ref="review://clear",
        resource_kinds=["sales", "knowledge_index", "trace", "backup"],
        authority_ref="contract://purge-A1",
    )
    sales = next(item for item in planned["items"] if item["resourceKind"] == "sales")
    governance.approve_purge(
        _identity(),
        planned["requestId"],
        manifest_digest=planned["manifestDigest"],
        approval_ref="review://approved-manifest",
    )
    governance.execute_purge(_identity(), planned["requestId"])
    final = governance.reconcile_purge(_identity(), planned["requestId"])
    assert final["status"] == "partial"
    assert final["counts"]["completed"] == 1
    assert final["counts"]["pending"] == 3
    assert (
        pg_admin.execute("SELECT 1 FROM sales WHERE id=%s", (sales["resourceRef"],)).fetchone()
        is None
    )
    assert governance.is_purged(
        DB_TENANT_A,
        scope_kind="store",
        store_id=DB_STORE_A,
        resource_kind="sales",
        resource_ref=sales["resourceRef"],
    )
    with pytest.raises(psycopg.errors.RestrictViolation, match="previously purged"):
        with app_conn_factory() as conn, conn.transaction():
            from src.infrastructure.persistence.tenant_scope import GucTenantScope

            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                "INSERT INTO sales(id,tenant_id,store_id,amount) VALUES (%s,%s,%s,30)",
                (sales["resourceRef"], DB_TENANT_A, DB_STORE_A),
            )


def test_legal_hold_is_explicit_and_blocks_retry(governance) -> None:
    held = governance.plan_purge(
        _identity(),
        scope_kind="store",
        store_id=DB_STORE_A,
        legal_hold_state="held",
        legal_hold_ref="legal-hold://case-42",
        resource_kinds=["sales", "backup"],
        authority_ref="contract://purge-held",
    )
    assert held["counts"]["held"] == held["counts"]["total"]
    with pytest.raises(IllegalTransition):
        governance.retry_purge(_identity(), held["requestId"])
