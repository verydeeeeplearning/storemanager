# ruff: noqa: E501
"""PostgreSQL governance ledger for consent, offboarding, and purge.

The adapter deliberately keeps legal decisions outside the product.  Operators
provide an approved terms digest/reference, a return authority reference, and a
legal-hold decision.  The service persists those inputs and produces bounded
manifest/reconciliation evidence; it does not invent policy text or retention
durations and it does not pretend an external object/index/backup was deleted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from psycopg import Connection, Error, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import StoragePort
from src.domain.services.governance import (
    ALLOWED_MANIFEST_KINDS,
    ALLOWED_PURGE_KINDS,
    ConsentEventType,
    GovernanceConflict,
    counts_for_statuses,
    normalize_kinds,
    require_transition,
    validate_digest,
    validate_reference,
)
from src.infrastructure.api.authz import active_membership_store_ids, require_store_in_scope
from src.infrastructure.governance.manager_data import (
    MANAGER_PURGE_KINDS,
    WORKSPACE_OWNER_SCOPE_SQL,
    agent_workspace_scope_sql,
    bind_manager_reader_for,
    enumerate_refs,
    is_absent,
)
from src.infrastructure.governance.manager_data import execute_item as execute_manager_item
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]
_ADMIN_ROLES = frozenset({"owner", "hq_admin"})


class GovernanceNotFound(LookupError):
    """A tenant-scoped governance object is absent."""


class GovernanceExecutionUnavailable(RuntimeError):
    """A separate privileged purge worker connection is not configured."""


class GovernanceReturnReplacementUnavailable(RuntimeError):
    """The return replacement schema is not available in this database."""


def _canonical_uuid(value: str, field: str) -> str:
    try:
        parsed = UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise InvalidValue(f"{field} must be a UUID") from exc
    return str(parsed)


def _aware(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def _now() -> datetime:
    return datetime.now(UTC)


def _digest_json(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _row(row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return None if row is None else {str(key): value for key, value in row.items()}


def _term_item(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "tenantId": str(row["tenant_id"]),
        "purpose": str(row["purpose"]),
        "channel": str(row["channel"]),
        "version": str(row["version"]),
        "contentDigest": str(row["content_digest"]),
        "sourceRef": str(row["source_ref"]),
        "approvalRef": str(row["approval_ref"]),
        "approvalState": str(row["approval_state"]),
        "approvedBy": str(row["approved_by"]),
        "approvedAt": row["approved_at"],
        "createdAt": row["created_at"],
    }


def _consent_event_item(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "eventId": str(row["event_id"]),
        "tenantId": str(row["tenant_id"]),
        "subjectId": str(row["subject_id"]),
        "purpose": str(row["purpose"]),
        "channel": str(row["channel"]),
        "termsVersion": str(row["terms_version"]),
        "eventType": str(row["event_type"]),
        "actorId": str(row["actor_id"]),
        "occurredAt": row["occurred_at"],
        "idempotencyKey": str(row["idempotency_key"]),
    }


def _projection_item(row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "tenantId": str(row["tenant_id"]),
        "subjectId": str(row["subject_id"]),
        "purpose": str(row["purpose"]),
        "channel": str(row["channel"]),
        "status": str(row["status"]),
        "termsVersion": str(row["terms_version"]),
        "eventId": str(row["event_id"]),
        "recordedAt": row["recorded_at"],
    }


def _require_admin(cur: Any, identity: ProductIdentity) -> None:
    if identity.role not in _ADMIN_ROLES:
        raise PermissionDenied("governance operation requires owner or hq_admin")
    active_membership_store_ids(cur, identity)


def _require_store_scope(
    cur: Any, identity: ProductIdentity, store_id: str, *, store_lock: str | None = "share"
) -> None:
    # A tenant-wide role still honors an explicitly store-bound invocation.
    # authz.py intentionally leaves this verified-identity check to each caller.
    if (
        identity.store_id is not None
        and _canonical_uuid(identity.store_id, "verified store") != store_id
    ):
        raise PermissionDenied("governance target differs from the verified store binding")
    require_store_in_scope(cur, identity, store_id, store_lock=store_lock)


def _scope(identity: ProductIdentity) -> GucTenantScope:
    return GucTenantScope(
        identity.tenant_id,
        actor_id=identity.actor_id,
        actor_role=identity.role,
    )


def _require_purge_scope(cur: Any, identity: ProductIdentity, request: Mapping[str, Any]) -> None:
    if str(request["tenant_id"]) != identity.tenant_id:
        raise PermissionDenied("purge target is outside the tenant scope")
    if request["scope_kind"] == "store":
        _require_store_scope(cur, identity, str(request["store_id"]))
        return
    if identity.store_id is not None:
        raise PermissionDenied("tenant purge requires an unbound tenant-wide identity")
    cur.execute(
        "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
        "AND role=%s AND status='active' AND store_id IS NULL FOR SHARE",
        (identity.tenant_id, identity.actor_id, identity.role),
    )
    if cur.fetchone() is None:
        raise PermissionDenied("tenant purge requires an active tenant-wide membership")


# The manifest is intentionally explicit.  A query returning zero is evidence
# of zero rows for that source, while an external source is marked unavailable
# rather than silently represented as an empty successful export.
_MANIFEST_QUERIES: dict[str, tuple[str, str, str]] = {
    "notification_reminder_attempts": (
        "SELECT count(*) AS count FROM notification_reminder_attempts WHERE tenant_id=%s AND store_id=%s",
        "notification_reminder_attempts",
        "immutable notification admission and receipt references",
    ),
    "grant_application_sources": (
        "SELECT count(*) AS count FROM grant_application_sources WHERE tenant_id=%s AND store_id=%s",
        "grant_application_sources",
        "captured notice metadata (raw original files excluded from this return)",
    ),
    "store_profile": (
        "SELECT count(*) AS count FROM stores WHERE tenant_id=%s AND id=%s",
        "stores",
        "store profile row",
    ),
    "staff": (
        "SELECT count(*) AS count FROM tenant_memberships WHERE tenant_id=%s AND store_id=%s",
        "tenant_memberships",
        "store-scoped membership rows; staff table has no store attribution",
    ),
    "attendance": (
        "SELECT count(*) AS count FROM attendance_records WHERE tenant_id=%s AND store_id=%s",
        "attendance_records",
        "attendance source rows",
    ),
    "sales": (
        "SELECT count(*) AS count FROM sales WHERE tenant_id=%s AND store_id=%s",
        "sales",
        "sales source rows",
    ),
    "sales_file_import_batches": (
        "SELECT (SELECT count(*) FROM sales_file_import_batches WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM sales_file_import_rows WHERE tenant_id=%s AND store_id=%s) AS count",
        "sales_file_import_batches+sales_file_import_rows",
        "uploaded sales file batches and per-row results; original file bytes are not returned",
    ),
    "settlement_ledger_entries": (
        "SELECT count(*) AS count FROM settlement_ledger_entries WHERE tenant_id=%s AND store_id=%s",
        "settlement_ledger_entries",
        "owner-entered settlement statements and bank deposits",
    ),
    "schedule_participant_objections": (
        "SELECT count(*) AS count FROM schedule_participant_objections WHERE tenant_id=%s AND store_id=%s",
        "schedule_participant_objections",
        "owner and staff schedule objections",
    ),
    "schedule_objection_responses": (
        "SELECT count(*) AS count FROM schedule_objection_responses WHERE tenant_id=%s AND store_id=%s",
        "schedule_objection_responses",
        "owner answers to schedule objections",
    ),
    "store_staffing_demand_versions": (
        "SELECT count(*) AS count FROM store_staffing_demand_versions WHERE tenant_id=%s AND store_id=%s",
        "store_staffing_demand_versions",
        "owner-entered required headcount history",
    ),
    "attendance_manual_entries": (
        "SELECT count(*) AS count FROM attendance_manual_entries WHERE tenant_id=%s AND store_id=%s",
        "attendance_manual_entries",
        "owner-entered attendance records with the entry reason",
    ),
    "inventory": (
        "SELECT (SELECT count(*) FROM inventory_items WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_snapshots WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_snapshot_coverage WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_movements WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_reservations WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_reservation_events WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_stock_heads WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_demand_specs WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_order_allocations WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_supply_receipts WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_supplier_events WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_delivery_promises WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_pending_reallocations WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_reallocation_settlements WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_order_reconciliations WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM inventory_supply_apportionments WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM manager_demands WHERE tenant_id=%s AND store_id=%s "
        "AND kind='inventory') "
        "+ (SELECT count(*) FROM manager_demand_allocations a WHERE tenant_id=%s AND store_id=%s "
        "AND EXISTS(SELECT 1 FROM inventory_demand_specs s WHERE s.tenant_id=a.tenant_id "
        "AND s.demand_id=a.demand_id)) AS count",
        "inventory_items+inventory_snapshots+inventory_movements+inventory_reservations",
        "counts, movements, holds, demand allocations, manual supplier facts and receipt journals",
    ),
    "orders": (
        "SELECT (SELECT count(*) FROM orders WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM order_proposal_versions WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM order_proposal_exports WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM manual_order_attestations WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM order_arrival_events WHERE tenant_id=%s AND store_id=%s) AS count",
        "orders",
        "order proposals, immutable versions, exports, manual orders and arrivals",
    ),
    "forecasts": (
        "SELECT (SELECT count(*) FROM forecasts WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM forecast_evaluations WHERE tenant_id=%s AND store_id=%s) AS count",
        "forecasts+forecast_evaluations",
        "forecasts and observed error revisions",
    ),
    "campaigns": (
        "SELECT count(*) AS count FROM campaigns WHERE tenant_id=%s AND store_id=%s",
        "campaigns",
        "campaign rows",
    ),
    "reviews": (
        "SELECT (SELECT count(*) FROM reviews WHERE tenant_id=%s AND store_id=%s) "
        "+ (SELECT count(*) FROM review_replies WHERE tenant_id=%s AND store_id=%s) AS count",
        "reviews+review_replies",
        "review and reply rows",
    ),
    "operations": (
        "SELECT count(*) AS count FROM operation_sessions WHERE tenant_id=%s AND store_id=%s",
        "operation_sessions",
        "operation session rows",
    ),
    "operation_evidence": (
        "SELECT count(*) AS count FROM operation_item_evidence WHERE tenant_id=%s AND store_id=%s",
        "operation_item_evidence",
        "operation evidence rows and object references",
    ),
    "knowledge_original": (
        "SELECT count(*) AS count FROM okf_ingest_jobs WHERE tenant_id=%s AND store_id::text=%s",
        "okf_ingest_jobs",
        "source document/job rows; KP index is separate",
    ),
    "knowledge_derived": (
        "SELECT 0 AS count",
        "knowledge plane",
        "external derived corpus is not enumerated by the state database",
    ),
    "pos_connection": (
        "SELECT count(*) AS count FROM pos_connections WHERE tenant_id=%s AND store_id=%s",
        "pos_connections",
        "POS credentials remain references; secret material is external",
    ),
    "runtime_runs": (
        "SELECT count(*) AS count FROM graph_runs WHERE tenant_id=%s AND store_id=%s",
        "graph_runs",
        "store-bound runtime runs",
    ),
    "runtime_checkpoints": (
        "SELECT count(*) AS count FROM graph_checkpoints checkpoints "
        "JOIN graph_runs runs ON runs.tenant_id=checkpoints.tenant_id "
        "AND runs.run_id=checkpoints.run_id "
        "WHERE checkpoints.tenant_id=%s AND runs.store_id=%s",
        "graph_checkpoints",
        "checkpoint rows joined to store-bound runs",
    ),
    "telemetry": (
        "SELECT count(*) AS count FROM telemetry WHERE tenant_id=%s AND store_id=%s",
        "telemetry",
        "local telemetry rows; self-host Langfuse trace is separate",
    ),
    "redacted_summaries": (
        "SELECT count(*) AS count FROM redacted_summaries WHERE tenant_id=%s AND store_id=%s",
        "redacted_summaries",
        "redacted summary rows",
    ),
    # PLAN_68 R68-16. 이 건수는 반환 파일의 실제 행 수로 대체된다. 자리표시자는 tenant, store
    # 순서로 번갈아 놓아 아래의 공통 인자 규칙 하나로 처리한다.
    "manager_conversations": (
        "SELECT count(*) AS count FROM agent_conversations c WHERE c.tenant_id=%s "
        "AND EXISTS (SELECT 1 FROM agent_conversation_stores s WHERE s.tenant_id=c.tenant_id "
        "AND s.conversation_id=c.conversation_id AND s.store_id=%s) "
        "AND NOT EXISTS (SELECT 1 FROM agent_conversation_stores o WHERE o.tenant_id=%s "
        "AND o.conversation_id=c.conversation_id AND o.store_id<>%s)",
        "agent_conversations+contents+messages+message-derived records",
        "requester's private single-store conversations; multi-store conversations and other "
        "users' private conversations are not part of a one-store return",
    ),
    "manager_intents": (
        "SELECT count(*) AS count FROM agent_accepted_intent_snapshots "
        "WHERE tenant_id=%s AND store_id=%s",
        "manager_intents+workflows/revisions/layouts/commands/activations/runs/steps/trials",
        "manager proposals, accepted work, recurring responsibilities, goals, store workflows and trials",
    ),
    "manager_cases": (
        "SELECT count(*) AS count FROM manager_cases WHERE tenant_id=%s AND store_id=%s",
        "manager_cases+case notes+operational outputs+human confirmations",
        "manager cases and the requester's private notes, questions and outputs",
    ),
    "manager_memory": (
        "SELECT count(*) AS count FROM agent_store WHERE tenant_id=%s "
        "AND namespace[1]='manager_memory' AND namespace[2]=%s",
        "agent_store(manager_memory)+pending_writes(manager_memory proposals)",
        "owner-approved store memory and its pending approval proposals",
    ),
    "agent_workspace": (
        "SELECT count(*) AS count FROM agent_store WHERE tenant_id=%s "
        "AND EXISTS (SELECT 1 FROM (SELECT %s::text AS store_id) requested WHERE "
        + agent_workspace_scope_sql("requested.store_id")
        + ") AND "
        + WORKSPACE_OWNER_SCOPE_SQL,
        "agent_store(store+Task interaction)",
        "agent working documents and the store's Task interaction settings",
    ),
}


_PURGE_QUERY_BY_KIND: dict[str, tuple[str, str, str | None]] = {
    "notification_reminder_attempts": (
        "SELECT attempt_ref::text AS resource_ref FROM notification_reminder_attempts WHERE tenant_id=%s AND store_id=%s",
        "notification_reminder_attempts",
        "store_id",
    ),
    "grant_application_sources": (
        "SELECT id::text AS resource_ref FROM grant_application_sources WHERE tenant_id=%s AND store_id=%s",
        "grant_application_sources",
        "store_id",
    ),
    "standard_source_withdrawals": (
        "SELECT id::text AS resource_ref FROM standard_source_withdrawals "
        "WHERE tenant_id=%s AND store_id=%s",
        "standard_source_withdrawals",
        "store_id",
    ),
    "store_profile": (
        "SELECT id::text AS resource_ref FROM stores WHERE tenant_id=%s AND id=%s",
        "stores",
        "store_id",
    ),
    "staff": (
        "SELECT id::text AS resource_ref FROM tenant_memberships WHERE tenant_id=%s AND store_id=%s",
        "tenant_memberships",
        "store_id",
    ),
    "attendance": (
        "SELECT id::text AS resource_ref FROM attendance_records WHERE tenant_id=%s AND store_id=%s",
        "attendance_records",
        "store_id",
    ),
    "sales": (
        "SELECT id::text AS resource_ref FROM sales WHERE tenant_id=%s AND store_id=%s",
        "sales",
        "store_id",
    ),
    "sales_file_import_batches": (
        "SELECT id::text AS resource_ref FROM sales_file_import_batches "
        "WHERE tenant_id=%s AND store_id=%s",
        "sales_file_import_batches",
        "store_id",
    ),
    "settlement_ledger_entries": (
        "SELECT id::text AS resource_ref FROM settlement_ledger_entries "
        "WHERE tenant_id=%s AND store_id=%s",
        "settlement_ledger_entries",
        "store_id",
    ),
    "schedule_participant_objections": (
        "SELECT objection_id::text AS resource_ref FROM schedule_participant_objections "
        "WHERE tenant_id=%s AND store_id=%s",
        "schedule_participant_objections",
        "store_id",
    ),
    "schedule_objection_responses": (
        "SELECT response_id::text AS resource_ref FROM schedule_objection_responses "
        "WHERE tenant_id=%s AND store_id=%s",
        "schedule_objection_responses",
        "store_id",
    ),
    "store_staffing_demand_versions": (
        "SELECT version::text AS resource_ref FROM store_staffing_demand_versions "
        "WHERE tenant_id=%s AND store_id=%s",
        "store_staffing_demand_versions",
        "store_id",
    ),
    "attendance_manual_entries": (
        "SELECT attendance_id::text AS resource_ref FROM attendance_manual_entries "
        "WHERE tenant_id=%s AND store_id=%s",
        "attendance_manual_entries",
        "store_id",
    ),
    "inventory": (
        "SELECT id::text AS resource_ref FROM inventory_items WHERE tenant_id=%s AND store_id=%s UNION ALL SELECT id::text FROM inventory_snapshots WHERE tenant_id=%s AND store_id=%s",
        "inventory_items+inventory_snapshots",
        "store_id",
    ),
    "orders": (
        "SELECT id::text AS resource_ref FROM orders WHERE tenant_id=%s AND store_id=%s",
        "orders",
        "store_id",
    ),
    "forecasts": (
        "SELECT id::text AS resource_ref FROM forecasts WHERE tenant_id=%s AND store_id=%s",
        "forecasts",
        "store_id",
    ),
    "campaigns": (
        "SELECT id::text AS resource_ref FROM campaigns WHERE tenant_id=%s AND store_id=%s",
        "campaigns",
        "store_id",
    ),
    "reviews": (
        "SELECT id::text AS resource_ref FROM reviews WHERE tenant_id=%s AND store_id=%s UNION ALL SELECT id::text FROM review_replies WHERE tenant_id=%s AND store_id=%s",
        "reviews+review_replies",
        "store_id",
    ),
    "operations": (
        "SELECT session_id::text AS resource_ref FROM operation_sessions WHERE tenant_id=%s AND store_id=%s",
        "operation_sessions",
        "store_id",
    ),
    "operation_evidence": (
        "SELECT evidence_id::text AS resource_ref FROM operation_item_evidence WHERE tenant_id=%s AND store_id=%s",
        "operation_item_evidence",
        "store_id",
    ),
    "knowledge_original": (
        "SELECT doc_id AS resource_ref FROM okf_ingest_jobs WHERE tenant_id=%s AND store_id::text=%s",
        "okf_ingest_jobs",
        "store_id",
    ),
    "pos_connection": (
        "SELECT id::text AS resource_ref FROM pos_connections WHERE tenant_id=%s AND store_id=%s",
        "pos_connections",
        "store_id",
    ),
    "runtime_run": (
        "SELECT run_id::text AS resource_ref FROM graph_runs WHERE tenant_id=%s AND store_id=%s",
        "graph_runs",
        "store_id",
    ),
    "runtime_checkpoint": (
        "SELECT checkpoints.id::text AS resource_ref FROM graph_checkpoints checkpoints JOIN graph_runs runs ON runs.tenant_id=checkpoints.tenant_id AND runs.run_id=checkpoints.run_id WHERE checkpoints.tenant_id=%s AND runs.store_id=%s",
        "graph_checkpoints",
        "store_id",
    ),
    "telemetry": (
        "SELECT id::text AS resource_ref FROM telemetry WHERE tenant_id=%s AND store_id=%s",
        "telemetry",
        "store_id",
    ),
    "redacted_summary": (
        "SELECT id::text AS resource_ref FROM redacted_summaries WHERE tenant_id=%s AND store_id=%s",
        "redacted_summaries",
        "store_id",
    ),
}

_PURGE_SOURCE_LAYER: dict[str, str] = {
    "grant_application_sources": "original",
    "knowledge_original": "original",
    "knowledge_derived": "derived",
    "knowledge_index": "index",
    "runtime_checkpoint": "checkpoint",
    "trace": "trace",
    "backup": "backup",
}

# Explicit SQL identifiers, never supplied by the HTTP caller. All other
# sources need their own retention/worker contract; audit records stay intact.
_LOCAL_PURGE_TABLES = {
    "grant_application_sources": "grant_application_sources",
    "standard_source_withdrawals": "standard_source_withdrawals",
    "sales": "sales",
    "sales_file_import_batches": "sales_file_import_batches",
    "settlement_ledger_entries": "settlement_ledger_entries",
    "forecasts": "forecasts",
    "telemetry": "telemetry",
    "redacted_summary": "redacted_summaries",
}
_KNOWLEDGE_KINDS = frozenset({"knowledge_original", "knowledge_derived", "knowledge_index"})

# 파기는 별도 보존 결정과 객체 삭제 영수증이 갖춰질 때까지 기본 보존 검토로 남긴다.
_TAX_RECORD_IDENTITIES = {
    "tax_handoff_originals": "original_ref",
    "tax_handoff_original_storage_attempts": "attempt_ref",
    "tax_handoff_document_sources": "document_ref",
    "tax_handoff_recipients": "recipient_ref",
    "tax_handoff_recipient_revocations": "recipient_ref",
    "tax_handoff_evidence_policies": "policy_ref",
    "tax_handoff_evidence_links": "link_ref",
    "tax_handoff_evidence_link_changes": "change_ref",
    "tax_handoff_packets": "packet_ref",
    "tax_handoff_packet_approvals": "approval_ref",
    "tax_handoff_owner_reports": "report_ref",
}
for _tax_table, _tax_identity in _TAX_RECORD_IDENTITIES.items():
    _MANIFEST_QUERIES[_tax_table] = (
        f"SELECT count(*) AS count FROM {_tax_table} WHERE tenant_id=%s AND store_id=%s",
        _tax_table,
        "immutable tax handoff records; packet returns include the verified original ZIP bytes",
    )
    _PURGE_QUERY_BY_KIND[_tax_table] = (
        f"SELECT {_tax_identity}::text AS resource_ref FROM {_tax_table} WHERE tenant_id=%s AND store_id=%s",
        _tax_table,
        "store_id",
    )


class PostgresGovernanceService:
    """Tenant-scoped GOV-01~03 adapter.

    ``conn_factory`` handles the app-role control/read path. Destructive
    execution requires a separate service factory and independently checks the
    operator's current tenant membership and exact manifest approval.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        service_conn_factory: ConnFactory | None = None,
        *,
        storage: StoragePort | None = None,
    ) -> None:
        self._connect = conn_factory
        self._service_connect = service_conn_factory
        self._storage = storage

    # ── GOV-01 consent terms/history ──────────────────────────────────────
    def create_consent_term(
        self,
        identity: ProductIdentity,
        *,
        purpose: str,
        channel: str,
        version: str,
        content_digest: str,
        source_ref: str,
        approval_ref: str,
        approved_at: datetime,
        approval_state: Literal["approved", "retired"] = "approved",
    ) -> dict[str, Any]:
        if approval_state not in {"approved", "retired"}:
            raise InvalidValue("unsupported consent term approval state")
        purpose, channel, version = (value.strip() for value in (purpose, channel, version))
        if not purpose or not channel or not version:
            raise InvalidValue("consent purpose, channel, and version are required")
        digest = validate_digest(content_digest, field="content_digest")
        source_ref = validate_reference(source_ref, field="source_ref")
        approval_ref = validate_reference(approval_ref, field="approval_ref")
        approved_at = _aware(approved_at, "approved_at")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM consent_term_revisions WHERE tenant_id=%s AND purpose=%s "
                    "AND channel=%s AND version=%s",
                    (identity.tenant_id, purpose, channel, version),
                )
                existing = _row(cur.fetchone())
                if existing is not None:
                    if (
                        existing["content_digest"] != digest
                        or existing["source_ref"] != source_ref
                        or existing["approval_ref"] != approval_ref
                    ):
                        raise GovernanceConflict(
                            "consent term version is immutable; issue a new version"
                        )
                    return _term_item(existing)
                cur.execute(
                    "INSERT INTO consent_term_revisions("
                    "id,tenant_id,purpose,channel,version,content_digest,source_ref,approval_ref,"
                    "approval_state,approved_by,approved_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "RETURNING *",
                    (
                        str(uuid4()),
                        identity.tenant_id,
                        purpose,
                        channel,
                        version,
                        digest,
                        source_ref,
                        approval_ref,
                        approval_state,
                        identity.actor_id,
                        approved_at,
                    ),
                )
                inserted = cur.fetchone()
                assert inserted is not None
                return _term_item(inserted)

    def list_consent_terms(
        self,
        identity: ProductIdentity,
        *,
        purpose: str | None = None,
        channel: str | None = None,
    ) -> list[dict[str, Any]]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                clauses = ["tenant_id=%s"]
                params: list[Any] = [identity.tenant_id]
                if purpose is not None:
                    clauses.append("purpose=%s")
                    params.append(purpose.strip())
                if channel is not None:
                    clauses.append("channel=%s")
                    params.append(channel.strip())
                cur.execute(
                    "SELECT * FROM consent_term_revisions WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY purpose,channel,version",
                    params,
                )
                return [_term_item(row) for row in cur.fetchall()]

    def append_consent_event(
        self,
        identity: ProductIdentity,
        *,
        subject_id: str,
        purpose: str,
        channel: str,
        terms_version: str,
        event_type: ConsentEventType,
        idempotency_key: str,
        content_digest: str | None = None,
        expected_event_id: str | None = None,
    ) -> dict[str, Any]:
        from src.infrastructure.governance.consent import PostgresConsentStore

        return PostgresConsentStore(self._connect).append_event(
            identity,
            subject_id=subject_id,
            purpose=purpose,
            channel=channel,
            terms_version=terms_version,
            event_type=event_type,
            idempotency_key=idempotency_key,
            content_digest=content_digest,
            expected_event_id=expected_event_id,
        )

    @staticmethod
    def _require_member(cur: Any, identity: ProductIdentity) -> None:
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' LIMIT 1",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("active tenant membership is required")

    def list_consent_events(
        self, identity: ProductIdentity, *, subject_id: str | None = None
    ) -> list[dict[str, Any]]:
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if identity.role in _ADMIN_ROLES:
                    _require_admin(cur, identity)
                else:
                    self._require_member(cur, identity)
                    if subject_id not in {None, identity.actor_id}:
                        raise PermissionDenied("consent history is self-scoped")
                    subject_id = identity.actor_id
                if subject_id is None:
                    cur.execute(
                        "SELECT * FROM consent_event_history WHERE tenant_id=%s "
                        "ORDER BY occurred_at,event_id",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM consent_event_history WHERE tenant_id=%s AND subject_id=%s "
                        "ORDER BY occurred_at,event_id",
                        (identity.tenant_id, subject_id),
                    )
                return [_consent_event_item(row) for row in cur.fetchall()]

    def current_consent(
        self,
        identity: ProductIdentity,
        *,
        subject_id: str,
        purpose: str,
        channel: str,
    ) -> dict[str, Any] | None:
        if identity.role not in _ADMIN_ROLES and subject_id != identity.actor_id:
            raise PermissionDenied("consent projection is self-scoped")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if identity.role in _ADMIN_ROLES:
                    _require_admin(cur, identity)
                else:
                    self._require_member(cur, identity)
                cur.execute(
                    "SELECT * FROM consent_current_projection WHERE tenant_id=%s AND subject_id=%s "
                    "AND purpose=%s AND channel=%s",
                    (identity.tenant_id, subject_id, purpose, channel),
                )
                return _projection_item(cur.fetchone())

    # ── GOV-02 offboarding manifest ───────────────────────────────────────
    def request_store_offboarding(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        effective_at: datetime,
        return_cutoff_at: datetime,
        return_kinds: Sequence[str],
        authority_ref: str,
    ) -> dict[str, Any]:
        store_id = _canonical_uuid(store_id, "store_id")
        effective_at, return_cutoff_at = (
            _aware(effective_at, "effective_at"),
            _aware(return_cutoff_at, "return_cutoff_at"),
        )
        if return_cutoff_at > effective_at:
            raise InvalidValue("return_cutoff_at must not follow effective_at")
        authority_ref = validate_reference(authority_ref, field="authority_ref")
        kinds = normalize_kinds(return_kinds, allowed=ALLOWED_MANIFEST_KINDS)
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                _require_store_scope(cur, identity, store_id, store_lock="update")
                return self._create_offboarding_request(
                    cur,
                    identity,
                    request_id=str(uuid4()),
                    store_id=store_id,
                    effective_at=effective_at,
                    return_cutoff_at=return_cutoff_at,
                    kinds=kinds,
                    authority_ref=authority_ref,
                )

    def _create_offboarding_request(
        self,
        cur: Any,
        identity: ProductIdentity,
        *,
        request_id: str,
        store_id: str,
        effective_at: datetime,
        return_cutoff_at: datetime,
        kinds: Sequence[str],
        authority_ref: str,
    ) -> dict[str, Any]:
        bind_manager_reader_for(cur, identity, store_id, kinds)
        rows: list[dict[str, Any]] = []
        from src.infrastructure.governance.return_artifact import (
            RETURN_SOURCES,
            capture_resource,
            selection_digest,
        )

        for kind in sorted(ALLOWED_MANIFEST_KINDS):
            query, source_table, explanation = _MANIFEST_QUERIES[kind]
            # 모든 건수 질의의 자리표시자는 tenant, store 순서로 번갈아 놓인다.
            params: tuple[Any, ...] = (identity.tenant_id, store_id) * (query.count("%s") // 2)
            cur.execute(query, params)
            count_row = cur.fetchone()
            row_count = int((count_row or {}).get("count", 0))
            included = kind in kinds
            selected_digest = None
            if included and kind in RETURN_SOURCES:
                resource = capture_resource(
                    cur, identity.tenant_id, store_id, return_cutoff_at, kind
                )
                row_count = len(resource["rows"])
                selected_digest = selection_digest(kind, resource["rows"])
                explanation += "; source-time cutoff; current values at observation"
            elif included and kind == "knowledge_original":
                cur.execute(
                    'SELECT track_id::text AS "trackId" FROM okf_ingest_jobs WHERE tenant_id=%s '
                    "AND store_id=%s AND created_at<=%s ORDER BY track_id LIMIT 10001",
                    (identity.tenant_id, store_id, return_cutoff_at),
                )
                selected_rows = [
                    {"sourceTable": "okf_ingest_jobs", **row} for row in cur.fetchall()
                ]
                if len(selected_rows) > 10000:
                    raise InvalidValue("original return exceeds the bounded row limit")
                row_count = len(selected_rows)
                selected_digest = selection_digest(kind, selected_rows)
            reason = explanation if included else "not in the explicitly approved return scope"
            rows.append(
                {
                    "resourceKind": kind,
                    "resourceTable": source_table,
                    "rowCount": row_count,
                    "included": included,
                    "reason": reason,
                    "selectionDigest": selected_digest,
                }
            )
        manifest_digest = _digest_json(
            {
                "tenantId": identity.tenant_id,
                "storeId": store_id,
                "effectiveAt": effective_at.isoformat(),
                "returnCutoffAt": return_cutoff_at.isoformat(),
                "items": rows,
            }
        )
        cur.execute(
            "INSERT INTO store_offboarding_requests("
            "request_id,tenant_id,store_id,requested_by,authority_ref,effective_at,return_cutoff_at,"
            "return_scope,excluded_scope,manifest_digest,status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'requested')",
            (
                request_id,
                identity.tenant_id,
                store_id,
                identity.actor_id,
                authority_ref,
                effective_at,
                return_cutoff_at,
                Jsonb(list(kinds)),
                Jsonb([item for item in rows if not item["included"]]),
                manifest_digest,
            ),
        )
        for item in rows:
            cur.execute(
                "INSERT INTO store_offboarding_manifest_items("
                "item_id,request_id,tenant_id,store_id,resource_kind,resource_table,row_count,included,reason,selection_digest) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    str(uuid4()),
                    request_id,
                    identity.tenant_id,
                    store_id,
                    item["resourceKind"],
                    item["resourceTable"],
                    item["rowCount"],
                    item["included"],
                    item["reason"],
                    item["selectionDigest"],
                ),
            )
        self._append_offboarding_event(
            cur, identity, request_id, store_id, "requested", f"{request_id}:requested"
        )
        return self._read_offboarding(cur, request_id)

    def replace_store_return_scope(
        self, identity: ProductIdentity, request_id: str
    ) -> dict[str, Any]:
        request_id = _canonical_uuid(request_id, "request_id")
        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM store_offboarding_requests WHERE tenant_id=%s "
                    "AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                prior = cur.fetchone()
                if prior is None:
                    raise GovernanceNotFound("offboarding request not found")
                store_id = str(prior["store_id"])
                _require_store_scope(cur, identity, store_id, store_lock="update")
                if "replaced_by_request_id" not in prior:
                    raise GovernanceReturnReplacementUnavailable(
                        "return replacement schema is unavailable"
                    )
                if prior["replaced_by_request_id"] is not None:
                    return self._read_offboarding(cur, str(prior["replaced_by_request_id"]))
                require_transition(str(prior["status"]), {"effective", "exported"}, "replacement")
                replacement_id = str(uuid4())
                cur.execute(
                    "UPDATE store_offboarding_requests SET replaced_by_request_id=%s,"
                    "updated_at=now() WHERE tenant_id=%s AND request_id=%s",
                    (replacement_id, identity.tenant_id, request_id),
                )
                item = self._create_offboarding_request(
                    cur,
                    identity,
                    request_id=replacement_id,
                    store_id=store_id,
                    effective_at=prior["effective_at"],
                    return_cutoff_at=prior["return_cutoff_at"],
                    kinds=normalize_kinds(prior["return_scope"], allowed=ALLOWED_MANIFEST_KINDS),
                    authority_ref=prior["authority_ref"],
                )
                self._append_offboarding_event(
                    cur,
                    identity,
                    request_id,
                    store_id,
                    "return_scope_replaced",
                    f"{request_id}:return_scope_replaced",
                    {"replacementRequestId": replacement_id},
                )
                return item

    @staticmethod
    def _append_offboarding_event(
        cur: Any,
        identity: ProductIdentity,
        request_id: str,
        store_id: str,
        event_type: str,
        idempotency_key: str,
        detail: Mapping[str, Any] | None = None,
    ) -> None:
        cur.execute(
            "INSERT INTO store_offboarding_events("
            "event_id,request_id,tenant_id,store_id,event_type,actor_id,detail,idempotency_key) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (tenant_id,idempotency_key) DO NOTHING",
            (
                str(uuid4()),
                request_id,
                identity.tenant_id,
                store_id,
                event_type,
                identity.actor_id,
                Jsonb(dict(detail or {})),
                idempotency_key,
            ),
        )

    @staticmethod
    def _read_offboarding(cur: Any, request_id: str) -> dict[str, Any]:
        cur.execute("SELECT * FROM store_offboarding_requests WHERE request_id=%s", (request_id,))
        request = cur.fetchone()
        if request is None:
            raise GovernanceNotFound("offboarding request not found")
        cur.execute(
            "SELECT resource_kind,resource_table,row_count,included,reason,observed_at "
            "FROM store_offboarding_manifest_items WHERE request_id=%s ORDER BY resource_kind",
            (request_id,),
        )
        items = [
            {
                "resourceKind": row["resource_kind"],
                "resourceTable": row["resource_table"],
                "rowCount": int(row["row_count"]),
                "included": bool(row["included"]),
                "reason": row["reason"],
                "observedAt": row["observed_at"],
            }
            for row in cur.fetchall()
        ]
        from src.infrastructure.governance.return_artifact import artifact_metadata

        cur.execute(
            "SELECT * FROM store_return_artifacts WHERE tenant_id=%s AND request_id=%s "
            "ORDER BY version DESC LIMIT 1",
            (request["tenant_id"], request_id),
        )
        artifact = cur.fetchone()
        return {
            "requestId": str(request["request_id"]),
            "tenantId": str(request["tenant_id"]),
            "storeId": str(request["store_id"]),
            "status": request["status"],
            "effectiveAt": request["effective_at"],
            "returnCutoffAt": request["return_cutoff_at"],
            "returnScope": request["return_scope"],
            "excludedScope": request["excluded_scope"],
            "manifestDigest": request["manifest_digest"],
            "returnArtifactRef": request["return_artifact_ref"],
            "replacedByRequestId": (
                str(request["replaced_by_request_id"])
                if request.get("replaced_by_request_id")
                else None
            ),
            "items": items,
            "latestArtifact": artifact_metadata(artifact) if artifact else None,
        }

    def _transition_offboarding(
        self,
        identity: ProductIdentity,
        request_id: str,
        *,
        expected: set[str],
        target: str,
        event_type: str,
        detail: Mapping[str, Any] | None = None,
        return_artifact_ref: str | None = None,
    ) -> dict[str, Any]:
        request_id = _canonical_uuid(request_id, "request_id")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM store_offboarding_requests WHERE tenant_id=%s AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("offboarding request not found")
                _require_store_scope(cur, identity, str(request["store_id"]), store_lock="update")
                if request.get("replaced_by_request_id") is not None:
                    raise GovernanceConflict("offboarding return request was replaced")
                require_transition(str(request["status"]), expected, target)
                if target == "effective" and _now() < request["effective_at"]:
                    raise IllegalTransition("offboarding effective_at has not arrived")
                if target == "exported":
                    return_artifact_ref = validate_reference(
                        return_artifact_ref or "", field="return_artifact_ref"
                    )
                    from src.infrastructure.governance.return_artifact import (
                        verify_return_reference,
                    )

                    bind_manager_reader_for(
                        cur, identity, str(request["store_id"]), request["return_scope"]
                    )
                    artifact = verify_return_reference(
                        cur, request, return_artifact_ref, storage=self._storage
                    )
                    detail = {
                        **dict(detail or {}),
                        "artifactRef": return_artifact_ref,
                        "contentSha256": artifact["contentSha256"],
                        "version": artifact["version"],
                    }
                cur.execute(
                    "UPDATE store_offboarding_requests SET status=%s,return_artifact_ref=COALESCE(%s,return_artifact_ref),updated_at=now() "
                    "WHERE tenant_id=%s AND request_id=%s",
                    (target, return_artifact_ref, identity.tenant_id, request_id),
                )
                self._append_offboarding_event(
                    cur,
                    identity,
                    request_id,
                    str(request["store_id"]),
                    event_type,
                    f"{request_id}:{event_type}:{return_artifact_ref or ''}",
                    detail,
                )
                if target == "approved" and "replaced_by_request_id" in request:
                    cur.execute(
                        "SELECT request_id FROM store_offboarding_requests "
                        "WHERE tenant_id=%s AND store_id=%s AND replaced_by_request_id=%s "
                        "AND status IN ('effective','exported')",
                        (identity.tenant_id, request["store_id"], request_id),
                    )
                    prior = cur.fetchone()
                    if prior is not None:
                        cur.execute(
                            "UPDATE store_offboarding_requests SET status='effective',updated_at=now() "
                            "WHERE tenant_id=%s AND request_id=%s",
                            (identity.tenant_id, request_id),
                        )
                        self._append_offboarding_event(
                            cur,
                            identity,
                            request_id,
                            str(request["store_id"]),
                            "effective",
                            f"{request_id}:effective",
                            {"retainedOffboardingRequestId": str(prior["request_id"])},
                        )
                return self._read_offboarding(cur, request_id)

    def approve_store_offboarding(
        self, identity: ProductIdentity, request_id: str
    ) -> dict[str, Any]:
        return self._transition_offboarding(
            identity, request_id, expected={"requested"}, target="approved", event_type="approved"
        )

    def activate_store_offboarding(
        self, identity: ProductIdentity, request_id: str
    ) -> dict[str, Any]:
        return self._transition_offboarding(
            identity, request_id, expected={"approved"}, target="effective", event_type="effective"
        )

    def mark_offboarding_exported(
        self, identity: ProductIdentity, request_id: str, *, artifact_ref: str
    ) -> dict[str, Any]:
        return self._transition_offboarding(
            identity,
            request_id,
            expected={"effective", "exported"},
            target="exported",
            event_type="exported",
            return_artifact_ref=artifact_ref,
        )

    def get_store_offboarding(self, identity: ProductIdentity, request_id: str) -> dict[str, Any]:
        request_id = _canonical_uuid(request_id, "request_id")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                item = self._read_offboarding(cur, request_id)
                _require_store_scope(cur, identity, item["storeId"])
                return item

    def prepare_return_artifact(
        self,
        identity: ProductIdentity,
        request_id: str,
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        from src.infrastructure.governance.return_artifact import prepare_return_artifact

        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM store_offboarding_requests WHERE tenant_id=%s "
                    "AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, _canonical_uuid(request_id, "request_id")),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("offboarding request not found")
                _require_store_scope(cur, identity, str(request["store_id"]))
                if request.get("replaced_by_request_id") is not None:
                    raise GovernanceConflict("offboarding return request was replaced")
                if request["status"] not in {"effective", "exported"}:
                    raise GovernanceConflict("return preparation requires effective offboarding")
                bind_manager_reader_for(
                    cur, identity, str(request["store_id"]), request["return_scope"]
                )
                return prepare_return_artifact(
                    cur, request, identity.actor_id, idempotency_key, storage=self._storage
                )

    def download_return_artifact(
        self,
        identity: ProductIdentity,
        request_id: str,
        artifact_id: str,
    ) -> bytes:
        from src.infrastructure.governance.return_artifact import download_return_artifact

        with self._connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM store_offboarding_requests WHERE tenant_id=%s AND request_id=%s",
                    (identity.tenant_id, _canonical_uuid(request_id, "request_id")),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("offboarding request not found")
                _require_store_scope(cur, identity, str(request["store_id"]))
                if request.get("replaced_by_request_id") is not None:
                    raise GovernanceConflict("offboarding return request was replaced")
                if request["status"] not in {"effective", "exported"}:
                    raise GovernanceConflict("return download requires effective offboarding")
                bind_manager_reader_for(
                    cur, identity, str(request["store_id"]), request["return_scope"]
                )
                return download_return_artifact(
                    cur, request, _canonical_uuid(artifact_id, "artifact_id"), storage=self._storage
                )

    def list_store_offboardings(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        store_id = _canonical_uuid(store_id, "store_id")
        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                _require_store_scope(cur, identity, store_id)
                cur.execute(
                    "SELECT request_id::text FROM store_offboarding_requests WHERE tenant_id=%s "
                    "AND store_id=%s ORDER BY requested_at DESC LIMIT 100",
                    (identity.tenant_id, store_id),
                )
                ids = [row["request_id"] for row in cur.fetchall()]
                return [self._read_offboarding(cur, request_id) for request_id in ids]

    # ── GOV-03 purge plan/outcomes/reconciliation ──────────────────────────
    def plan_purge(
        self,
        identity: ProductIdentity,
        *,
        scope_kind: Literal["store", "tenant"],
        store_id: str | None,
        legal_hold_state: Literal["clear", "held", "unknown"],
        legal_hold_ref: str | None,
        resource_kinds: Sequence[str],
        authority_ref: str,
    ) -> dict[str, Any]:
        if scope_kind not in {"store", "tenant"}:
            raise InvalidValue("unsupported purge scope")
        if legal_hold_state not in {"clear", "held", "unknown"}:
            raise InvalidValue("legal hold decision must be explicit")
        if legal_hold_state == "held" and not (legal_hold_ref or "").strip():
            raise InvalidValue("held purge requires a legal_hold_ref")
        if scope_kind == "store":
            if not store_id:
                raise InvalidValue("store purge requires store_id")
            store_id = _canonical_uuid(store_id, "store_id")
        elif store_id is not None:
            raise InvalidValue("tenant purge cannot carry store_id")
        legal_hold_ref = (
            validate_reference(legal_hold_ref, field="legal_hold_ref") if legal_hold_ref else None
        )
        authority_ref = validate_reference(authority_ref, field="authority_ref")
        kinds = normalize_kinds(resource_kinds, allowed=ALLOWED_PURGE_KINDS)
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                if store_id is not None:
                    _require_store_scope(cur, identity, store_id, store_lock="share")
                _require_purge_scope(
                    cur,
                    identity,
                    {
                        "tenant_id": identity.tenant_id,
                        "scope_kind": scope_kind,
                        "store_id": store_id,
                    },
                )
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"purge-admission:{identity.tenant_id}",),
                )
                request_id = str(uuid4())
                item_specs: list[dict[str, Any]] = []
                manager_refs = self._enumerate_manager_refs(
                    identity, [kind for kind in kinds if kind in MANAGER_PURGE_KINDS], store_id
                )
                for kind in kinds:
                    if kind in MANAGER_PURGE_KINDS:
                        # 비공개 행은 요청자의 RLS로는 모두 보이지 않으므로 서비스 연결이 센 목록을 쓴다.
                        refs = manager_refs[kind]
                        item_specs.extend(
                            {
                                "resourceKind": kind,
                                "resourceRef": ref,
                                "sourceLayer": _PURGE_SOURCE_LAYER.get(kind, "derived"),
                            }
                            for ref in refs or [f"empty:{kind}"]
                        )
                        continue
                    query_spec = _PURGE_QUERY_BY_KIND.get(
                        "knowledge_original" if kind in _KNOWLEDGE_KINDS else kind
                    )
                    if query_spec is None:
                        # External sources require an explicit worker outcome;
                        # no successful deletion is fabricated here.
                        item_specs.append(
                            {
                                "resourceKind": kind,
                                "resourceRef": f"external:{kind}",
                                "sourceLayer": _PURGE_SOURCE_LAYER.get(kind, "derived"),
                            }
                        )
                        continue
                    query, _resource_table, _scope_column = query_spec
                    if scope_kind == "tenant":
                        # Queries with store_id are only used for store scope;
                        # tenant scope enumerates known rows through a bounded
                        # replacement query derived from the table name.
                        query = self._tenant_query_for_kind(
                            "knowledge_original" if kind in _KNOWLEDGE_KINDS else kind
                        )
                        params: tuple[Any, ...] = (identity.tenant_id,)
                        if kind in {"inventory", "reviews"}:
                            params = (identity.tenant_id, identity.tenant_id)
                    elif kind in {"inventory", "reviews"}:
                        params = (identity.tenant_id, store_id, identity.tenant_id, store_id)
                    else:
                        params = (identity.tenant_id, store_id)
                    cur.execute(query, params)
                    resource_rows = cur.fetchall()
                    if not resource_rows:
                        item_specs.append(
                            {
                                "resourceKind": kind,
                                "resourceRef": f"empty:{kind}",
                                "sourceLayer": _PURGE_SOURCE_LAYER.get(kind, "derived"),
                            }
                        )
                    else:
                        item_specs.extend(
                            {
                                "resourceKind": kind,
                                "resourceRef": str(row["resource_ref"]),
                                "sourceLayer": _PURGE_SOURCE_LAYER.get(kind, "derived"),
                            }
                            for row in resource_rows
                        )
                payload = {
                    "tenantId": identity.tenant_id,
                    "scopeKind": scope_kind,
                    "storeId": store_id,
                    "legalHoldState": legal_hold_state,
                    "items": item_specs,
                }
                manifest_digest = _digest_json(payload)
                cur.execute(
                    "INSERT INTO governance_purge_requests("
                    "request_id,tenant_id,scope_kind,store_id,requested_by,authority_ref,legal_hold_state,legal_hold_ref,manifest_digest,status) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'planned')",
                    (
                        request_id,
                        identity.tenant_id,
                        scope_kind,
                        store_id,
                        identity.actor_id,
                        authority_ref,
                        legal_hold_state,
                        legal_hold_ref,
                        manifest_digest,
                    ),
                )
                for item in item_specs:
                    status = "held" if legal_hold_state in {"held", "unknown"} else "pending"
                    cur.execute(
                        "INSERT INTO governance_purge_items("
                        "item_id,request_id,tenant_id,scope_kind,store_id,resource_kind,resource_ref,source_layer,status) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            request_id,
                            identity.tenant_id,
                            scope_kind,
                            store_id,
                            item["resourceKind"],
                            item["resourceRef"],
                            item["sourceLayer"],
                            status,
                        ),
                    )
                return self._read_purge(cur, request_id)

    def _enumerate_manager_refs(
        self, identity: ProductIdentity, kinds: Sequence[str], store_id: str | None
    ) -> dict[str, list[str]]:
        """매니저 자료의 파기 대상 식별자를 서비스 연결로 센다. 내용은 읽지 않고 식별자만 읽는다."""

        if not kinds:
            return {}
        if self._service_connect is None:
            raise GovernanceExecutionUnavailable(
                "manager record enumeration requires the service connection"
            )
        with self._service_connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return {
                    kind: enumerate_refs(cur, kind, tenant_id=identity.tenant_id, store_id=store_id)
                    for kind in kinds
                }

    @staticmethod
    def _tenant_query_for_kind(kind: str) -> str:
        if kind in _TAX_RECORD_IDENTITIES:
            return f"SELECT {_TAX_RECORD_IDENTITIES[kind]}::text AS resource_ref FROM {kind} WHERE tenant_id=%s"
        table_queries = {
            "grant_application_sources": "SELECT id::text AS resource_ref FROM grant_application_sources WHERE tenant_id=%s",
            "standard_source_withdrawals": "SELECT id::text AS resource_ref FROM standard_source_withdrawals WHERE tenant_id=%s",
            "store_profile": "SELECT id::text AS resource_ref FROM stores WHERE tenant_id=%s",
            "staff": "SELECT id::text AS resource_ref FROM tenant_memberships WHERE tenant_id=%s",
            "attendance": "SELECT id::text AS resource_ref FROM attendance_records WHERE tenant_id=%s",
            "sales": "SELECT id::text AS resource_ref FROM sales WHERE tenant_id=%s",
            "sales_file_import_batches": "SELECT id::text AS resource_ref FROM sales_file_import_batches WHERE tenant_id=%s",
            "settlement_ledger_entries": "SELECT id::text AS resource_ref FROM settlement_ledger_entries WHERE tenant_id=%s",
            "schedule_participant_objections": "SELECT objection_id::text AS resource_ref FROM schedule_participant_objections WHERE tenant_id=%s",
            "schedule_objection_responses": "SELECT response_id::text AS resource_ref FROM schedule_objection_responses WHERE tenant_id=%s",
            "store_staffing_demand_versions": "SELECT version::text AS resource_ref FROM store_staffing_demand_versions WHERE tenant_id=%s",
            "attendance_manual_entries": "SELECT attendance_id::text AS resource_ref FROM attendance_manual_entries WHERE tenant_id=%s",
            "inventory": "SELECT id::text AS resource_ref FROM inventory_items WHERE tenant_id=%s UNION ALL SELECT id::text FROM inventory_snapshots WHERE tenant_id=%s",
            "orders": "SELECT id::text AS resource_ref FROM orders WHERE tenant_id=%s",
            "forecasts": "SELECT id::text AS resource_ref FROM forecasts WHERE tenant_id=%s",
            "campaigns": "SELECT id::text AS resource_ref FROM campaigns WHERE tenant_id=%s",
            "reviews": "SELECT id::text AS resource_ref FROM reviews WHERE tenant_id=%s UNION ALL SELECT id::text FROM review_replies WHERE tenant_id=%s",
            "operations": "SELECT session_id::text AS resource_ref FROM operation_sessions WHERE tenant_id=%s",
            "operation_evidence": "SELECT evidence_id::text AS resource_ref FROM operation_item_evidence WHERE tenant_id=%s",
            "knowledge_original": "SELECT doc_id AS resource_ref FROM okf_ingest_jobs WHERE tenant_id=%s",
            "pos_connection": "SELECT id::text AS resource_ref FROM pos_connections WHERE tenant_id=%s",
            "runtime_run": "SELECT run_id::text AS resource_ref FROM graph_runs WHERE tenant_id=%s",
            "runtime_checkpoint": "SELECT checkpoints.id::text AS resource_ref FROM graph_checkpoints checkpoints WHERE checkpoints.tenant_id=%s",
            "telemetry": "SELECT id::text AS resource_ref FROM telemetry WHERE tenant_id=%s",
            "redacted_summary": "SELECT id::text AS resource_ref FROM redacted_summaries WHERE tenant_id=%s",
        }
        try:
            return table_queries[kind]
        except KeyError:
            raise InvalidValue(f"tenant purge source is not enumerable: {kind}") from None

    @staticmethod
    def _read_purge(cur: Any, request_id: str) -> dict[str, Any]:
        cur.execute("SELECT * FROM governance_purge_requests WHERE request_id=%s", (request_id,))
        request = cur.fetchone()
        if request is None:
            raise GovernanceNotFound("purge request not found")
        assert request is not None
        cur.execute(
            "SELECT item_id,resource_kind,resource_ref,source_layer,status,attempts,last_error,completed_at "
            "FROM governance_purge_items WHERE request_id=%s ORDER BY resource_kind,resource_ref",
            (request_id,),
        )
        items = [
            {
                "itemId": str(row["item_id"]),
                "resourceKind": row["resource_kind"],
                "resourceRef": row["resource_ref"],
                "sourceLayer": row["source_layer"],
                "status": row["status"],
                "attempts": int(row["attempts"]),
                "lastError": row["last_error"],
                "completedAt": row["completed_at"],
            }
            for row in cur.fetchall()
        ]
        counts = counts_for_statuses(item["status"] for item in items)
        cur.execute(
            "SELECT admission.admission_id,admission.store_id,admission.doc_id,"
            "admission.admitted_at,admission.lease_expires_at,count(*) OVER() AS total "
            "FROM okf_purge_admissions admission "
            "LEFT JOIN governance_purge_requests parent "
            "ON parent.tenant_id=admission.tenant_id "
            "AND parent.request_id=admission.governance_request_id "
            "WHERE admission.tenant_id=%s "
            "AND (%s::uuid IS NULL OR parent.scope_kind='tenant' "
            "OR CASE WHEN admission.governance_request_id IS NULL "
            "THEN admission.store_id ELSE parent.store_id END=%s) "
            "AND NOT EXISTS(SELECT 1 FROM okf_purge_admission_receipts receipt "
            "WHERE receipt.admission_id=admission.admission_id) "
            "ORDER BY admission.admitted_at,admission.admission_id LIMIT 100",
            (request["tenant_id"], request["store_id"], request["store_id"]),
        )
        admitted = list(cur.fetchall())
        in_flight = [
            {
                "admissionId": str(row["admission_id"]),
                "storeId": str(row["store_id"]) if row["store_id"] else None,
                "resourceRef": row["doc_id"],
                "admittedAt": row["admitted_at"],
                "leaseExpiresAt": row["lease_expires_at"],
                "state": "admitted_outcome_unconfirmed",
            }
            for row in admitted
        ]
        cur.execute(
            "SELECT item_id,attempt_no,outcome,verifier,evidence,observed_at "
            "FROM governance_purge_effects WHERE request_id=%s ORDER BY observed_at,attempt_no",
            (request_id,),
        )
        effects = [
            {
                "itemId": str(row["item_id"]),
                "attemptNo": row["attempt_no"],
                "outcome": row["outcome"],
                "verifier": row["verifier"],
                "evidence": row["evidence"],
                "observedAt": row["observed_at"],
            }
            for row in cur.fetchall()
        ]
        return {
            "requestId": str(request["request_id"]),
            "tenantId": str(request["tenant_id"]),
            "scopeKind": request["scope_kind"],
            "storeId": str(request["store_id"]) if request["store_id"] else None,
            "legalHoldState": request["legal_hold_state"],
            "legalHoldRef": request["legal_hold_ref"],
            "manifestDigest": request["manifest_digest"],
            "approvalRef": request.get("approval_ref"),
            "approvedAt": request.get("approved_at"),
            "status": request["status"],
            "items": items,
            "effects": effects,
            "inFlightEffects": in_flight,
            "inFlightEffectCount": int(admitted[0]["total"]) if admitted else 0,
            "inFlightEffectsTruncated": bool(admitted and admitted[0]["total"] > len(admitted)),
            "holdAppliesTo": "not_yet_admitted"
            if request["legal_hold_state"] != "clear"
            else "not_applicable",
            "counts": {
                "completed": counts.completed,
                "held": counts.held,
                "failed": counts.failed,
                "pending": counts.pending,
                "total": counts.total,
            },
        }

    def approve_purge(
        self, identity: ProductIdentity, request_id: str, *, manifest_digest: str, approval_ref: str
    ) -> dict[str, Any]:
        """Approve the exact enumerated manifest before any worker can act."""
        request_id = _canonical_uuid(request_id, "request_id")
        manifest_digest = validate_digest(manifest_digest)
        approval_ref = validate_reference(approval_ref, field="approval_ref")
        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM governance_purge_requests WHERE tenant_id=%s AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("purge request not found")
                _require_purge_scope(cur, identity, request)
                if request["legal_hold_state"] != "clear" or not request["legal_hold_ref"]:
                    raise IllegalTransition(
                        "purge approval requires a referenced clear legal-hold decision"
                    )
                if request["manifest_digest"] != manifest_digest:
                    raise GovernanceConflict("purge manifest changed")
                if request["approved_at"]:
                    if request["approval_ref"] != approval_ref:
                        raise GovernanceConflict("purge approval reference is immutable")
                    return self._read_purge(cur, request_id)
                require_transition(request["status"], {"planned"}, "approved")
                cur.execute(
                    "UPDATE governance_purge_requests SET status='approved',approved_by=%s,approval_ref=%s,approved_at=now(),updated_at=now() WHERE tenant_id=%s AND request_id=%s",
                    (identity.actor_id, approval_ref, identity.tenant_id, request_id),
                )
                return self._read_purge(cur, request_id)

    @staticmethod
    def _require_executable(request: Mapping[str, Any]) -> None:
        if not request["approved_at"] or request["status"] == "cancelled":
            raise IllegalTransition("purge manifest must be explicitly approved")
        if request["legal_hold_state"] != "clear" or not request["legal_hold_ref"]:
            raise IllegalTransition("purge requires a referenced clear legal-hold decision")

    def execute_purge(
        self, identity: ProductIdentity, request_id: str, *, batch_size: int = 50
    ) -> dict[str, Any]:
        """Delete only approved local IDs; queue OKF work and verify its receipt.

        Per-item savepoints keep a failed DELETE from claiming success or losing
        the remaining batch. External trace/object/backup effects stay pending.
        """
        request_id = _canonical_uuid(request_id, "request_id")
        if type(batch_size) is not int or not 1 <= batch_size <= 100:
            raise InvalidValue("purge batch_size must be between 1 and 100")
        if self._service_connect is None:
            raise GovernanceExecutionUnavailable("purge service connection is not configured")
        with self._service_connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"purge-admission:{identity.tenant_id}",),
                )
                cur.execute(
                    "SELECT * FROM governance_purge_requests WHERE tenant_id=%s AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("purge request not found")
                _require_purge_scope(cur, identity, request)
                self._require_executable(request)
                cur.execute(
                    "SELECT * FROM governance_purge_items WHERE tenant_id=%s AND request_id=%s AND status IN ('pending','failed') ORDER BY attempts,resource_kind,resource_ref LIMIT %s FOR UPDATE",
                    (identity.tenant_id, request_id, batch_size),
                )
                for item in cur.fetchall():
                    try:
                        with conn.transaction():
                            outcome, verifier, evidence = self._execute_item(cur, request, item)
                    except Error as exc:
                        outcome, verifier, evidence = (
                            "failed",
                            "postgres",
                            {"reason": type(exc).__name__, "sqlstate": exc.sqlstate},
                        )
                    self._persist_effect(cur, request, item, outcome, verifier, evidence)
                cur.execute(
                    "UPDATE governance_purge_requests SET status='running',updated_at=now() WHERE tenant_id=%s AND request_id=%s",
                    (identity.tenant_id, request_id),
                )
                return self._read_purge(cur, request_id)

    def _execute_item(
        self, cur: Any, request: Mapping[str, Any], item: Mapping[str, Any]
    ) -> tuple[str, str, dict[str, Any]]:
        kind, ref = str(item["resource_kind"]), str(item["resource_ref"])
        tenant, store = request["tenant_id"], request["store_id"]
        # Reading an already-completed worker effect is allowed after a new hold:
        # a later restriction must not erase knowledge of an earlier admitted call.
        if kind in {"knowledge_derived", "knowledge_index"} and not ref.startswith("empty:"):
            cur.execute(
                "SELECT receipt.track_id FROM okf_purge_receipts receipt "
                "WHERE receipt.tenant_id=%s AND receipt.doc_id=%s "
                "AND (%s::uuid IS NULL OR receipt.store_id=%s) AND receipt.completed_at>=%s "
                "AND NOT EXISTS(SELECT 1 FROM okf_ingest_jobs job WHERE job.tenant_id=receipt.tenant_id "
                "AND job.doc_id=receipt.doc_id) ORDER BY receipt.completed_at DESC LIMIT 1",
                (tenant, ref, store, store, request["approved_at"]),
            )
            receipt = cur.fetchone()
            if receipt:
                return (
                    "completed",
                    "okf_worker_receipt",
                    {"trackId": str(receipt["track_id"]), "remainingJobs": 0},
                )
        cur.execute(
            "SELECT request_id FROM governance_purge_requests WHERE tenant_id=%s "
            "AND legal_hold_state<>'clear' AND status<>'cancelled' "
            "AND (scope_kind='tenant' OR %s::uuid IS NULL OR store_id=%s) LIMIT 1",
            (tenant, store, store),
        )
        if cur.fetchone() is not None:
            return "held", "legal_hold", {"reason": "overlapping_scope_has_legal_hold"}
        if kind in MANAGER_PURGE_KINDS:
            return execute_manager_item(cur, request, item)
        table = _LOCAL_PURGE_TABLES.get(kind)
        if table:
            condition: sql.Composable = sql.SQL("tenant_id=%s")
            params: list[Any] = [tenant]
            if store:
                condition += sql.SQL(" AND store_id=%s")
                params.append(store)
            if ref.startswith("empty:"):
                cur.execute(
                    sql.SQL("SELECT count(*) AS n FROM {} WHERE ").format(sql.Identifier(table))
                    + condition,
                    params,
                )
                absent = cur.fetchone()["n"] == 0
                return (
                    "completed" if absent else "failed",
                    "postgres_absence",
                    {"table": table, "remaining": 0 if absent else "manifest_changed"},
                )
            condition += sql.SQL(" AND id=%s")
            params.append(ref)
            cur.execute(
                sql.SQL("DELETE FROM {} WHERE ").format(sql.Identifier(table)) + condition, params
            )
            deleted = cur.rowcount
            cur.execute(
                sql.SQL("SELECT 1 FROM {} WHERE ").format(sql.Identifier(table)) + condition, params
            )
            if cur.fetchone() is not None:
                raise GovernanceConflict("purge DELETE did not remove the approved row")
            return (
                "completed",
                "postgres_delete",
                {"table": table, "deleted": deleted, "remaining": 0},
            )
        if kind in _KNOWLEDGE_KINDS and not ref.startswith("empty:"):
            # All document layers are inseparable in the existing OKF worker.
            # Require their inclusion before submitting that destructive effect.
            cur.execute(
                "SELECT resource_kind FROM governance_purge_items WHERE request_id=%s AND resource_ref=%s",
                (request["request_id"], ref),
            )
            approved_kinds = {row["resource_kind"] for row in cur.fetchall()}
            if not _KNOWLEDGE_KINDS <= approved_kinds:
                return (
                    "held",
                    "document_scope",
                    {"reason": "approve_all_document_layers_before_okf_purge"},
                )
            cur.execute(
                "SELECT * FROM okf_ingest_jobs WHERE tenant_id=%s AND doc_id=%s AND (%s::uuid IS NULL OR store_id::text=%s::text) FOR UPDATE",
                (tenant, ref, store, store),
            )
            jobs = cur.fetchall()
            if jobs:
                for job in jobs:
                    if job["status"] not in {"purge_pending", "purging"}:
                        if job["lease_owner"] or job["lease_expires_at"]:
                            return "pending", "okf_queue", {"reason": "active_ingest_lease"}
                        cur.execute(
                            "UPDATE okf_ingest_jobs SET status='purge_pending',error=NULL,updated_at=now(),governance_purge_request_id=%s WHERE tenant_id=%s AND track_id=%s",
                            (request["request_id"], tenant, job["track_id"]),
                        )
                return "pending", "okf_queue", {"reason": "awaiting_okf_worker_receipt"}
            cur.execute(
                "SELECT track_id FROM okf_purge_receipts WHERE tenant_id=%s AND doc_id=%s AND (%s::uuid IS NULL OR store_id=%s) AND completed_at>=%s ORDER BY completed_at DESC LIMIT 1",
                (tenant, ref, store, store, request["approved_at"]),
            )
            receipt = cur.fetchone()
            if receipt and kind != "knowledge_original":
                return (
                    "completed",
                    "okf_worker_receipt",
                    {"trackId": str(receipt["track_id"]), "remainingJobs": 0},
                )
            return (
                "pending",
                "okf_worker_receipt",
                {
                    "reason": "original_object_delete_unverified"
                    if receipt
                    else "missing_okf_worker_receipt"
                },
            )
        if kind in {"trace", "backup"} or kind in _KNOWLEDGE_KINDS:
            return "pending", "external_verifier", {"reason": "external_layer_unverified"}
        return (
            "held",
            "retention_review",
            {"reason": "requires_resource_specific_retention_and_executor"},
        )

    @staticmethod
    def _persist_effect(
        cur: Any,
        request: Mapping[str, Any],
        item: Mapping[str, Any],
        outcome: str,
        verifier: str,
        evidence: dict[str, Any],
    ) -> None:
        attempt = int(item["attempts"]) + 1
        cur.execute(
            "INSERT INTO governance_purge_effects(effect_id,tenant_id,request_id,item_id,attempt_no,outcome,verifier,evidence) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                request["tenant_id"],
                request["request_id"],
                item["item_id"],
                attempt,
                outcome,
                verifier,
                Jsonb(evidence),
            ),
        )
        cur.execute(
            "UPDATE governance_purge_items SET status=%s,attempts=%s,last_error=%s,completed_at=CASE WHEN %s='completed' THEN now() ELSE NULL END,updated_at=now() WHERE tenant_id=%s AND item_id=%s",
            (
                outcome,
                attempt,
                evidence.get("reason"),
                outcome,
                request["tenant_id"],
                item["item_id"],
            ),
        )
        if outcome == "completed" and not str(item["resource_ref"]).startswith("empty:"):
            cur.execute(
                "INSERT INTO governance_purge_tombstones(tombstone_id,tenant_id,scope_kind,store_id,resource_kind,resource_ref,request_id) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (
                    str(uuid4()),
                    request["tenant_id"],
                    item["scope_kind"],
                    item["store_id"],
                    item["resource_kind"],
                    item["resource_ref"],
                    request["request_id"],
                ),
            )

    def get_purge(self, identity: ProductIdentity, request_id: str) -> dict[str, Any]:
        request_id = _canonical_uuid(request_id, "request_id")
        with self._connect() as conn, conn.transaction():
            _scope(identity).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM governance_purge_requests WHERE tenant_id=%s AND request_id=%s FOR SHARE",
                    (identity.tenant_id, request_id),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("purge request not found")
                _require_purge_scope(cur, identity, request)
                return self._read_purge(cur, request_id)

    def record_purge_outcome(
        self,
        identity: ProductIdentity,
        request_id: str,
        item_id: str,
        *,
        status: Literal["completed", "held", "failed", "skipped"],
        error: str | None = None,
    ) -> dict[str, Any]:
        request_id, item_id = (
            _canonical_uuid(request_id, "request_id"),
            _canonical_uuid(item_id, "item_id"),
        )
        if status not in {"completed", "held", "failed", "skipped"}:
            raise InvalidValue("unsupported purge item outcome")
        if status in {"completed", "skipped"}:
            raise InvalidValue(
                "purge success is determined by the server executor, not caller status"
            )
        if error is not None and len(error.strip()) > 500:
            raise InvalidValue("purge error is too long")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT request_id,tenant_id,scope_kind,store_id,resource_kind,resource_ref,status "
                    "FROM governance_purge_items WHERE tenant_id=%s AND request_id=%s AND item_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id, item_id),
                )
                item = cur.fetchone()
                if item is None:
                    raise GovernanceNotFound("purge item not found")
                _require_purge_scope(cur, identity, item)
                if item["status"] in {"completed", "skipped"}:
                    raise GovernanceConflict("completed purge item is immutable")
                if status == "held" and item["resource_kind"] not in ALLOWED_PURGE_KINDS:
                    raise InvalidValue("unsupported purge item resource")
                cur.execute(
                    "UPDATE governance_purge_items SET status=%s,attempts=attempts+1,last_error=%s, "
                    "completed_at=NULL,updated_at=now() "
                    "WHERE tenant_id=%s AND request_id=%s AND item_id=%s",
                    (
                        status,
                        error.strip() if error else None,
                        identity.tenant_id,
                        request_id,
                        item_id,
                    ),
                )
                return self._read_purge(cur, request_id)

    def reconcile_purge(self, identity: ProductIdentity, request_id: str) -> dict[str, Any]:
        request_id = _canonical_uuid(request_id, "request_id")
        if self._service_connect is None:
            raise GovernanceExecutionUnavailable("purge verification connection is not configured")
        scope = _scope(identity)
        with self._service_connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM governance_purge_requests "
                    "WHERE tenant_id=%s AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("purge request not found")
                _require_purge_scope(cur, identity, request)
                # Receipt existence is necessary but not sufficient after a
                # restore. Check the currently served source again, without
                # deleting anything during this read/reconciliation command.
                cur.execute(
                    "SELECT * FROM governance_purge_items WHERE tenant_id=%s AND request_id=%s AND status IN ('completed','skipped') FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                for item in cur.fetchall():
                    cur.execute(
                        "SELECT 1 FROM governance_purge_effects WHERE item_id=%s AND attempt_no=%s AND outcome='completed'",
                        (item["item_id"], item["attempts"]),
                    )
                    verified = cur.fetchone() is not None
                    table = _LOCAL_PURGE_TABLES.get(item["resource_kind"])
                    if table:
                        condition: sql.Composable = sql.SQL("tenant_id=%s")
                        params: list[Any] = [identity.tenant_id]
                        if item["store_id"]:
                            condition += sql.SQL(" AND store_id=%s")
                            params.append(item["store_id"])
                        if not item["resource_ref"].startswith("empty:"):
                            condition += sql.SQL(" AND id=%s")
                            params.append(item["resource_ref"])
                        cur.execute(
                            sql.SQL("SELECT 1 FROM {} WHERE ").format(sql.Identifier(table))
                            + condition
                            + sql.SQL(" LIMIT 1"),
                            params,
                        )
                        verified = verified and cur.fetchone() is None
                    elif item["resource_kind"] in _KNOWLEDGE_KINDS:
                        cur.execute(
                            "SELECT 1 FROM okf_ingest_jobs WHERE tenant_id=%s AND doc_id=%s",
                            (identity.tenant_id, item["resource_ref"]),
                        )
                        verified = verified and cur.fetchone() is None
                    elif item["resource_kind"] in MANAGER_PURGE_KINDS:
                        verified = verified and is_absent(cur, item)
                    else:
                        verified = False
                    if not verified:
                        cur.execute(
                            "UPDATE governance_purge_items SET status='pending',completed_at=NULL,last_error='effect_requires_reverification',updated_at=now() WHERE item_id=%s",
                            (item["item_id"],),
                        )
                cur.execute(
                    "SELECT status FROM governance_purge_items WHERE tenant_id=%s AND request_id=%s",
                    (identity.tenant_id, request_id),
                )
                statuses = [str(row["status"]) for row in cur.fetchall()]
                counts = counts_for_statuses(statuses)
                cur.execute(
                    "SELECT COALESCE(max(attempt_no),0)+1 AS next_attempt "
                    "FROM governance_purge_reconciliations WHERE tenant_id=%s AND request_id=%s",
                    (identity.tenant_id, request_id),
                )
                attempt_row = cur.fetchone()
                assert attempt_row is not None
                attempt_no = int(attempt_row["next_attempt"])
                cur.execute(
                    "INSERT INTO governance_purge_reconciliations("
                    "reconciliation_id,request_id,tenant_id,attempt_no,completed_count,held_count,failed_count,pending_count,total_count,status,manifest_digest) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        str(uuid4()),
                        request_id,
                        identity.tenant_id,
                        attempt_no,
                        counts.completed,
                        counts.held,
                        counts.failed,
                        counts.pending,
                        counts.total,
                        counts.status,
                        request["manifest_digest"],
                    ),
                )
                cur.execute(
                    "UPDATE governance_purge_requests SET status=%s,updated_at=now() "
                    "WHERE tenant_id=%s AND request_id=%s",
                    (counts.status, identity.tenant_id, request_id),
                )
                return self._read_purge(cur, request_id) | {
                    "reconciliation": {
                        "attemptNo": attempt_no,
                        "status": counts.status,
                        "completed": counts.completed,
                        "held": counts.held,
                        "failed": counts.failed,
                        "pending": counts.pending,
                        "total": counts.total,
                    }
                }

    def retry_purge(self, identity: ProductIdentity, request_id: str) -> dict[str, Any]:
        request_id = _canonical_uuid(request_id, "request_id")
        scope = _scope(identity)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                _require_admin(cur, identity)
                cur.execute(
                    "SELECT * FROM governance_purge_requests "
                    "WHERE tenant_id=%s AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, request_id),
                )
                request = cur.fetchone()
                if request is None:
                    raise GovernanceNotFound("purge request not found")
                _require_purge_scope(cur, identity, request)
                self._require_executable(request)
                if request["legal_hold_state"] != "clear":
                    raise IllegalTransition(
                        "purge retry requires an explicit clear legal-hold decision"
                    )
                if request["status"] not in {"partial", "failed", "running", "planned"}:
                    raise IllegalTransition("purge request is not retryable")
                cur.execute(
                    "UPDATE governance_purge_items SET status='pending',last_error=NULL,updated_at=now() "
                    "WHERE tenant_id=%s AND request_id=%s AND status='failed'",
                    (identity.tenant_id, request_id),
                )
                cur.execute(
                    "UPDATE governance_purge_requests SET status='running',updated_at=now() "
                    "WHERE tenant_id=%s AND request_id=%s",
                    (identity.tenant_id, request_id),
                )
                return self._read_purge(cur, request_id)

    def is_purged(
        self,
        tenant_id: str,
        *,
        scope_kind: Literal["store", "tenant"],
        store_id: str | None,
        resource_kind: str,
        resource_ref: str,
    ) -> bool:
        tenant_id = _canonical_uuid(tenant_id, "tenant_id")
        if scope_kind == "store" and store_id is None:
            raise InvalidValue("store tombstone lookup requires store_id")
        with (self._service_connect or self._connect)() as conn, conn.transaction():
            # The default local factory may still be the app role.  Set a
            # tenant GUC even for the explicit service query so FORCE RLS does
            # not turn an existing tombstone into a false negative.
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM governance_purge_tombstones t WHERE tenant_id=%s AND scope_kind=%s "
                    "AND store_id IS NOT DISTINCT FROM %s AND resource_kind=%s AND resource_ref=%s "
                    "AND EXISTS(SELECT 1 FROM governance_purge_items i "
                    "JOIN governance_purge_effects e ON e.item_id=i.item_id "
                    "WHERE i.tenant_id=t.tenant_id AND i.scope_kind=t.scope_kind "
                    "AND i.store_id IS NOT DISTINCT FROM t.store_id "
                    "AND i.resource_kind=t.resource_kind AND i.resource_ref=t.resource_ref "
                    "AND e.outcome='completed')",
                    (tenant_id, scope_kind, store_id, resource_kind, resource_ref),
                )
                return cur.fetchone() is not None


__all__ = [
    "GovernanceConflict",
    "GovernanceExecutionUnavailable",
    "GovernanceNotFound",
    "PostgresGovernanceService",
]
