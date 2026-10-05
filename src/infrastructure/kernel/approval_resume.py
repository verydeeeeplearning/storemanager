"""RUN-02: acknowledge a durable approval result under its canonical binding and live lease."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.errors import InvalidValue
from src.domain.value_objects.approval_saga import (
    aggregate_payload_hash,
    canonicalize_aggregate_steps,
)
from src.domain.value_objects.run_state import TERMINAL_STATES
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import (
    PostgresResumeNonceConsumer,
    PostgresRunStateStore,
)


@dataclass(frozen=True)
class ApprovalResumeBinding:
    tenant_id: str
    run_id: str
    approval_request_id: str
    decision: str
    fingerprint: str
    outbox_id: str | None


class PostgresApprovalResumeAcknowledger:
    """prepare reads; acknowledge validates the same binding and consumes inside one fence.

    This adapter never grants approval or enqueues a job. The human decision already
    created its outbox. AgentGraphDriver calls acknowledge only after a successful
    durable terminal graph checkpoint. A deterministic F03 preparation has no model
    node to resume: its immutable approved preparation/outbox are the durable result.
    That branch uses this same binding/lease/nonce fence before queue settlement.
    Neither branch executes an effect here; the aggregate worker authorizes it later.
    """

    def __init__(self, conn_factory: Callable[[], Connection]) -> None:
        self._connect = conn_factory
        self._consume = PostgresResumeNonceConsumer(PostgresRunStateStore(conn_factory))

    def prepare(self, claimed: ClaimedRun, scope: Any) -> ApprovalResumeBinding | None:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self._binding(cur, claimed, scope)

    def acknowledge(self, claimed: ClaimedRun, scope: Any, binding: ApprovalResumeBinding) -> None:
        if binding.decision != "yes":
            raise InvalidValue("approval acknowledgement requires an approved decision")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                current = self._binding(cur, claimed, scope, write=True)
                if current != binding:
                    raise InvalidValue("approval resume binding changed")
                # The borrowed connection retains approval/run locks through nonce commit.
                self._consume(claimed.run_id, binding.approval_request_id, scope, connection=conn)

    @staticmethod
    def _binding(
        cur: Any, claimed: ClaimedRun, scope: Any, *, write: bool = False
    ) -> ApprovalResumeBinding | None:
        tenant = str(scope.tenant_id)
        canonical_key = f"approve:{claimed.run_id}"
        # Match the processor's approval -> run lock order to avoid decision/ack deadlock.
        cur.execute(
            "SELECT * FROM approval_requests WHERE tenant_id=%s AND run_id=%s "
            "AND idempotency_key=%s FOR SHARE",
            (tenant, claimed.run_id, canonical_key),
        )
        approval = cur.fetchone()
        lock = "UPDATE" if write else "SHARE"
        cur.execute(
            "SELECT tenant_id,run_id,store_id,status,run_version,lease_owner,stop_requested_at,"
            "(lease_expires_at > clock_timestamp()) AS lease_valid FROM graph_runs "
            f"WHERE tenant_id=%s AND run_id=%s FOR {lock}",
            (tenant, claimed.run_id),
        )
        run = cur.fetchone()
        if run is None or (
            str(run["tenant_id"]) != tenant
            or str(run["run_id"]) != claimed.run_id
            or run["run_version"] != claimed.run_version
            or not claimed.lease_owner
            or run["lease_owner"] != claimed.lease_owner
            or not run["lease_valid"]
            or run["stop_requested_at"] is not None
            or run["status"] != claimed.status
            or run["status"] in {status.value for status in TERMINAL_STATES}
        ):
            raise InvalidValue("approval resume lease fence conflict")
        if approval is None:
            if claimed.status == "resuming":
                raise InvalidValue("approval resume canonical request missing")
            return None
        if (
            str(approval["tenant_id"]) != tenant
            or str(approval["run_id"]) != claimed.run_id
            or approval["idempotency_key"] != canonical_key
            or approval["store_id"] != run["store_id"]
        ):
            raise InvalidValue("approval resume canonical binding conflict")
        if approval["status"] == "pending":
            return None
        if approval["status"] not in {"approved", "rejected"}:
            raise InvalidValue("approval resume decision unavailable")
        if not approval["decided_at"] or not approval["decided_by"]:
            raise InvalidValue("approval resume decision evidence missing")
        for name in (
            "preview_ref",
            "preview_hash",
            "action_hash",
            "payload_ref",
            "payload_hash",
            "outbox_job_type",
            "outbox_idempotency_key",
        ):
            if not isinstance(approval[name], str) or not approval[name]:
                raise InvalidValue("approval resume frozen binding missing")
        if approval["aggregate_payload_hash"] is None:
            expected_hash = hashlib.sha256(approval["payload_ref"].encode()).hexdigest()
        else:
            steps = canonicalize_aggregate_steps(
                run_id=claimed.run_id,
                approval_risk_tier=approval["action_risk_tier"],
                execute_before=approval["execute_before"],
                steps=approval["aggregate_steps"],
            )
            expected_hash = aggregate_payload_hash(steps)
            if (
                approval["aggregate_payload_hash"] != expected_hash
                or approval["payload_ref"] != f"aggregate-saga:sha256:{expected_hash}"
                or approval["outbox_job_type"] != "aggregate_saga"
            ):
                raise InvalidValue("approval resume aggregate binding conflict")
        if approval["payload_hash"] != expected_hash:
            raise InvalidValue("approval resume payload hash conflict")
        cur.execute(
            "SELECT * FROM outbox WHERE tenant_id=%s AND approval_request_id=%s FOR SHARE",
            (tenant, approval["id"]),
        )
        outbox = cur.fetchone()
        decision = "yes" if approval["status"] == "approved" else "no"
        if decision == "yes":
            if outbox is None or (
                str(outbox["tenant_id"]),
                str(outbox["approval_request_id"]),
                outbox["payload_ref"],
                outbox["job_type"],
                outbox["idempotency_key"],
                outbox["aggregate_payload_hash"],
                outbox["execute_before"],
            ) != (
                tenant,
                str(approval["id"]),
                approval["payload_ref"],
                approval["outbox_job_type"],
                approval["outbox_idempotency_key"],
                approval["aggregate_payload_hash"],
                approval["execute_before"],
            ):
                raise InvalidValue("approval resume outbox binding conflict")
        elif outbox is not None:
            raise InvalidValue("rejected approval cannot own an outbox job")
        # Capture all frozen approval evidence; same-id mutation between prepare/ack fails.
        fingerprint = hashlib.sha256(
            json.dumps(approval, sort_keys=True, default=str, separators=(",", ":")).encode()
        ).hexdigest()
        return ApprovalResumeBinding(
            tenant,
            claimed.run_id,
            str(approval["id"]),
            decision,
            fingerprint,
            str(outbox["id"]) if outbox else None,
        )
