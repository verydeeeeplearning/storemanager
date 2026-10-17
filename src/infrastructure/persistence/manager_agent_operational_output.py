"""Private retained operational results; no message receipt or completion claim is invented."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row

from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.persistence.demand_ledger import DemandLedgerSql, LedgerWriter
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerAgentOperationalOutput:
    def __init__(
        self, conn_factory: Callable[[], Any], *, sources: PostgresManagerAgentOperationalSources
    ) -> None:
        self._connect, self._sources = conn_factory, sources

    @contextmanager
    def _session(self, context: RunContext) -> Iterator[tuple[Any, Any]]:
        access = self._sources.resolve_access(context)
        case_id = context.identity.authority_context.get("manager_case_id")
        if not isinstance(case_id, str):
            raise InvalidValue("operational result requires the server-bound Case")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            source = self._sources.validate_in_transaction(
                cur, access, context, case_id=case_id, lock=True
            )
            run = PostgresManagerAgentMessages._run(
                cur, context.identity.run_id, access.tenant_id, lock=True
            )
            PostgresManagerAgentMessages._require_lease(cur, run, context)
            source.require_current(access, now=db_now(cur))
            yield cur, source

    def assert_run_lease(self, context: RunContext) -> None:
        with self._session(context):
            pass

    def prior_output(self, context: RunContext) -> str | None:
        with self._session(context) as (cur, source):
            return self._prior_output(cur, source, context)

    @staticmethod
    def _prior_output(cur: Any, source: Any, context: RunContext) -> str | None:
        cur.execute(
            "SELECT output_id,expires_at FROM agent_manager_operational_outputs "
            "WHERE tenant_id=%s AND run_id=%s AND case_id=%s AND case_version=%s "
            "AND expires_at>clock_timestamp() ORDER BY created_at DESC,output_id DESC LIMIT 1",
            (
                context.identity.tenant_id,
                context.identity.run_id,
                source.current_case.case_id,
                source.current_case.version,
            ),
        )
        row = cur.fetchone()
        if row is None or row["expires_at"] <= db_now(cur):
            return None
        return f"manager-operational-output:{row['output_id']}"

    def finished_waiting_output(self, context: RunContext) -> str | None:
        with self._session(context) as (cur, source):
            case = source.current_case
            goal = source.inventory_objective
            # shortcut: only typed inventory has a wait verifier; add verifiers per domain.
            if (
                case.feature_id != "F07"
                or case.store_id is None
                or case.effect_capability is not EffectCapability.INTERNAL_WRITE
                or case.lifecycle is not CaseLifecycle.MONITORING
                or goal is None
                or case.next_check_at is None
                or case.next_check_at <= db_now(cur)
            ):
                return None
            demand = DemandLedgerSql.read(
                cur,
                LedgerWriter(case.tenant_id, case.store_id, source.wakeup.acting_for_actor_id),
                goal["demand_id"],
                lock=True,
            )
            if (
                demand is None
                or demand.quantity != Decimal(goal["target_received_quantity"])
                or demand.fulfilled
            ):
                return None
            verified = cur.execute(
                "SELECT 1 FROM agent_wakeup_commitments p "
                "JOIN agent_manager_case_tool_receipts t ON t.tenant_id=p.tenant_id "
                "AND t.case_id=p.subject_id "
                "AND p.source_ref='manager-agent-tool:'||t.receipt_id::text "
                "WHERE p.tenant_id=%s AND p.store_id=%s AND p.subject_id=%s "
                "AND p.purpose='case_agent_followup' AND p.status='active' "
                "AND p.due_at=%s AND t.run_id=%s AND t.action='schedule_check' "
                "AND EXISTS(SELECT 1 FROM agent_manager_case_tool_receipts r "
                "WHERE r.tenant_id=t.tenant_id AND r.case_id=t.case_id "
                "AND r.run_id=t.run_id AND r.action='record_result') LIMIT 1",
                (
                    case.tenant_id,
                    case.store_id,
                    case.case_id,
                    case.next_check_at,
                    context.identity.run_id,
                ),
            ).fetchone()
            return self._prior_output(cur, source, context) if verified else None

    def publish_final(self, context: RunContext, text: str, tool_call_id: str) -> str:
        if not isinstance(tool_call_id, str) or not tool_call_id.strip() or len(tool_call_id) > 200:
            raise InvalidValue("operational output requires its injected call identity")
        if not isinstance(text, str) or not text.strip() or len(text.encode()) > 8000:
            raise InvalidValue("operational output text must be bounded")
        request_hash = hashlib.sha256(text.encode()).hexdigest()
        body = normalize_summary_body(mask_identity_in_model_text(text))
        with self._session(context) as (cur, source):
            tenant, run_id = context.identity.tenant_id, context.identity.run_id
            cur.execute(
                "SELECT * FROM agent_manager_operational_outputs WHERE tenant_id=%s "
                "AND run_id=%s AND tool_call_id=%s",
                (tenant, run_id, tool_call_id),
            )
            old = cur.fetchone()
            if old:
                if (
                    old["request_hash"] != request_hash
                    or old["case_version"] != source.current_case.version
                    or old["expires_at"] <= db_now(cur)
                ):
                    raise ManagerContractConflict("operational output replay changed or expired")
                return f"manager-operational-output:{old['output_id']}"
            token = str(
                uuid5(NAMESPACE_URL, f"manager-operational-output:{tenant}:{run_id}:{tool_call_id}")
            )
            now, expiry = db_now(cur), source.operational_expires_at
            if expiry <= now:
                raise InvalidValue("operational output retention is unavailable")
            cur.execute(
                "INSERT INTO agent_manager_operational_outputs(tenant_id,output_id,run_id,"
                "tool_call_id,"
                "case_id,case_version,store_id,owner_actor_id,owner_role,request_hash,body,content_sha256,"
                "created_at,expires_at,retention_policy_ref,producer_run_version,"
                "producer_lease_owner) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    tenant,
                    token,
                    run_id,
                    tool_call_id,
                    source.current_case.case_id,
                    source.current_case.version,
                    source.wakeup.store_id,
                    source.wakeup.acting_for_actor_id,
                    source.wakeup.acting_for_role,
                    request_hash,
                    body,
                    hashlib.sha256(body.encode()).hexdigest(),
                    now,
                    expiry,
                    source.retention_policy_ref,
                    context.run_version,
                    context.lease_owner,
                ),
            )
            return f"manager-operational-output:{token}"

    def purge_expired(self, *, tenant_id: str, limit: int = 250) -> int:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise InvalidValue("operational output purge must be bounded")
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(tenant_id).apply(conn)
            cur.execute(
                "SELECT app.purge_manager_operational_outputs(%s,%s) AS count", (tenant_id, limit)
            )
            removed = int(cur.fetchone()["count"])
            cur.execute(
                "SELECT app.purge_manager_agent_case_notes(%s,%s) AS count", (tenant_id, limit)
            )
            return removed + int(cur.fetchone()["count"])


if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerAgentOperationalOutputPort

    def _output_port_proof(
        value: PostgresManagerAgentOperationalOutput,
    ) -> ManagerAgentOperationalOutputPort:
        return value
