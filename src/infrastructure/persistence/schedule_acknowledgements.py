"""Self-only published-schedule receipts, guarded through commit and never written by GET."""

from __future__ import annotations

import hmac
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.errors import LockNotAvailable
from psycopg.rows import dict_row

from src.domain.entities.schedule_acknowledgement import (
    PublishedParticipantSchedule,
    PublishedParticipantShift,
    RecipientAcknowledgement,
    ScheduleAcknowledgementCommand,
    ScheduleAcknowledgementConflict,
    ScheduleAcknowledgementReceipt,
    ScheduleAcknowledgementStatus,
    ScheduleObjection,
    ScheduleObjectionCommand,
    ScheduleObjectionResponse,
    ScheduleObjectionResponseCommand,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.domain.value_objects.approval import canonical_payload_hash
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_MANAGER_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class PostgresScheduleAcknowledgements:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._connect = conn_factory

    @staticmethod
    def _access(cur: Any, identity: AuthoringIdentity, store_id: str, *, hold: bool = False) -> str:
        if identity.role != "staff" or identity.store_id != store_id:
            raise PermissionDenied("schedule acknowledgement requires the verified staff store")
        query = (
            "SELECT m.id FROM tenant_memberships m JOIN staff s "
            "ON s.tenant_id=m.tenant_id AND s.staff_id=m.user_id "
            "WHERE m.tenant_id=%s AND m.store_id=%s AND m.user_id=%s "
            "AND m.role='staff' AND m.status='active' AND s.employment_status='employed' "
            "ORDER BY m.id"
        )
        if hold:
            query += " FOR SHARE OF m,s NOWAIT"
        try:
            cur.execute(query, (identity.tenant_id, store_id, identity.actor_id))
        except LockNotAvailable as exc:
            raise ScheduleAcknowledgementConflict("employee authority is changing") from exc
        rows = cur.fetchall()
        if not rows:
            raise PermissionDenied("current employee membership is required")
        return str(rows[0]["id"])

    @staticmethod
    def _receipt(row: Mapping[str, Any]) -> ScheduleAcknowledgementReceipt:
        return ScheduleAcknowledgementReceipt(
            receipt_id=str(row["receipt_id"]),
            confirmation_id=str(row["confirmation_id"]),
            cycle_id=str(row["cycle_id"]),
            store_id=str(row["store_id"]),
            draft_version=int(row["draft_version"]),
            content_sha256=str(row["content_sha256"]),
            acknowledged_at=row["acknowledged_at"],
        )

    @staticmethod
    def _publication_query() -> str:
        return (
            "SELECT c.*,cycle.week_start,cycle.confirmed_version,p.recipient_ids,"
            "p.aggregate_steps,d.assignments FROM schedule_confirmations c "
            "JOIN schedule_cycles cycle ON cycle.tenant_id=c.tenant_id AND cycle.id=c.cycle_id "
            "JOIN schedule_approval_preparations p ON p.tenant_id=c.tenant_id "
            "AND p.store_id=c.store_id AND p.id=c.preparation_id "
            "JOIN schedule_draft_versions d ON d.tenant_id=c.tenant_id "
            "AND d.store_id=c.store_id AND d.id=c.draft_id AND d.cycle_id=c.cycle_id "
            "AND d.version=c.draft_version "
            "WHERE c.tenant_id=%s AND c.store_id=%s AND %s=ANY(p.recipient_ids) "
        )

    @staticmethod
    def _view(
        cur: Any, identity: AuthoringIdentity, publication: Mapping[str, Any]
    ) -> tuple[str, tuple[PublishedParticipantShift, ...]]:
        if not isinstance(publication["assignments"], list):
            raise ScheduleAcknowledgementConflict("published assignments are unavailable")
        own = [a for a in publication["assignments"] if a.get("staff_id") == identity.actor_id]
        schema = publication["aggregate_steps"][0]["tool_schema_hash"]
        if schema not in {
            "schema:schedule-shift-version-commit:v1",
            "schema:schedule-shift-version-commit:v2",
        }:
            raise ScheduleAcknowledgementConflict("published schema is unsupported")
        content = []
        shifts = []
        for assignment in sorted(own, key=lambda a: a["assignment_id"]):
            assignment_id = assignment["assignment_id"]
            physical_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"store-os:f03-shift:{identity.tenant_id}:{publication['cycle_id']}:"
                    f"{publication['draft_version']}:{assignment_id}",
                )
            )
            try:
                cur.execute(
                    "SELECT * FROM shifts WHERE tenant_id=%s AND store_id=%s AND id=%s "
                    "FOR SHARE NOWAIT",
                    (identity.tenant_id, publication["store_id"], physical_id),
                )
            except LockNotAvailable as exc:
                raise ScheduleAcknowledgementConflict(
                    "published participant shifts are changing"
                ) from exc
            row = cur.fetchone()
            expected_ref = (
                f"f03:{publication['cycle_id']}:v{publication['draft_version']}:{assignment_id}"
                if schema.endswith(":v2")
                else assignment_id
            )
            if (
                row is None
                or row["status"] != "committed"
                or row["shift_id"] != expected_ref
                or row["staff_id"] != identity.actor_id
                or row["start_at"] != datetime.fromisoformat(assignment["start_at"])
                or row["end_at"] != datetime.fromisoformat(assignment["end_at"])
                or int(row["break_minutes"] or 0) != int(assignment.get("break_minutes") or 0)
                or row["role"] != assignment.get("role")
                or (
                    row["schedule_confirmation_id"] is not None
                    and str(row["schedule_confirmation_id"]) != str(publication["id"])
                )
                or (
                    row["schedule_assignment_id"] is not None
                    and row["schedule_assignment_id"] != assignment_id
                )
            ):
                raise ScheduleAcknowledgementConflict("published participant shifts changed")
            shifts.append(
                PublishedParticipantShift(
                    assignment_id=assignment_id,
                    start_at=row["start_at"],
                    end_at=row["end_at"],
                    break_minutes=int(row["break_minutes"] or 0),
                    role=row["role"],
                )
            )
            content.append(
                {
                    k: assignment.get(k)
                    for k in (
                        "assignment_id",
                        "start_at",
                        "end_at",
                        "break_minutes",
                        "role",
                    )
                }
            )
        digest = canonical_payload_hash(
            {
                "confirmation_id": str(publication["id"]),
                "cycle_id": str(publication["cycle_id"]),
                "store_id": str(publication["store_id"]),
                "actor_id": identity.actor_id,
                "draft_version": int(publication["draft_version"]),
                "own_assignments": content,
                "aggregate_payload_hash": publication["aggregate_payload_hash"],
            }
        )
        return digest, tuple(shifts)

    def current_for_participant(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> tuple[PublishedParticipantSchedule, ...]:
        if not 0 <= (date_to - date_from).days < 42:
            raise InvalidValue("schedule acknowledgement read range must be at most 42 days")
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id, hold=True)
                cur.execute(
                    self._publication_query() + "AND cycle.confirmed_version=c.draft_version "
                    "AND cycle.week_start<=%s AND cycle.week_start+6>=%s "
                    "ORDER BY cycle.week_start,c.id FOR SHARE OF cycle",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        date_to,
                        date_from,
                    ),
                )
                publications = cur.fetchall()
                targets = []
                for publication in publications:
                    digest, shifts = self._view(cur, identity, publication)
                    cur.execute(
                        "SELECT * FROM schedule_participant_acknowledgements "
                        "WHERE tenant_id=%s AND confirmation_id=%s AND actor_id=%s",
                        (identity.tenant_id, publication["id"], identity.actor_id),
                    )
                    receipt = cur.fetchone()
                    if receipt is not None and receipt["content_sha256"] != digest:
                        raise ScheduleAcknowledgementConflict("receipt content no longer matches")
                    targets.append(
                        PublishedParticipantSchedule(
                            confirmation_id=str(publication["id"]),
                            cycle_id=str(publication["cycle_id"]),
                            store_id=store_id,
                            week_start=publication["week_start"].isoformat(),
                            draft_version=int(publication["draft_version"]),
                            content_sha256=digest,
                            own_shifts=shifts,
                            acknowledgement=self._receipt(receipt) if receipt is not None else None,
                        )
                    )
                return tuple(targets)

    def status_for_manager(
        self, identity: AuthoringIdentity, *, cycle_id: str
    ) -> ScheduleAcknowledgementStatus | None:
        """Receipts of the current published version of one cycle, for its store's manager.

        Returns None when the cycle has no published version yet. Receipts of older
        versions belong to other confirmations and are never counted here.
        """
        if identity.role not in _MANAGER_ROLES:
            raise PermissionDenied("acknowledgement status requires a schedule manager role")
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id FROM schedule_cycles WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, cycle_id),
                )
                cycle = cur.fetchone()
                if cycle is None:
                    raise InvalidValue("schedule cycle does not exist")
                require_store_in_scope(cur, identity, str(cycle["store_id"]))
                cur.execute(
                    "SELECT c.id,c.cycle_id,c.store_id,c.draft_version,cycle.week_start,"
                    "p.recipient_ids FROM schedule_confirmations c "
                    "JOIN schedule_cycles cycle ON cycle.tenant_id=c.tenant_id "
                    "AND cycle.id=c.cycle_id "
                    "JOIN schedule_approval_preparations p ON p.tenant_id=c.tenant_id "
                    "AND p.store_id=c.store_id AND p.id=c.preparation_id "
                    "WHERE c.tenant_id=%s AND c.cycle_id=%s "
                    "AND cycle.confirmed_version=c.draft_version",
                    (identity.tenant_id, cycle_id),
                )
                current = cur.fetchone()
                if current is None:
                    return None
                cur.execute(
                    "SELECT actor_id,acknowledged_at FROM schedule_participant_acknowledgements "
                    "WHERE tenant_id=%s AND confirmation_id=%s",
                    (identity.tenant_id, current["id"]),
                )
                receipts = {str(row["actor_id"]): row["acknowledged_at"] for row in cur.fetchall()}
                recipients = tuple(
                    RecipientAcknowledgement(
                        staff_id=str(staff_id), acknowledged_at=receipts.get(str(staff_id))
                    )
                    for staff_id in sorted(str(item) for item in current["recipient_ids"])
                )
                return ScheduleAcknowledgementStatus(
                    confirmation_id=str(current["id"]),
                    cycle_id=str(current["cycle_id"]),
                    store_id=str(current["store_id"]),
                    week_start=current["week_start"].isoformat(),
                    draft_version=int(current["draft_version"]),
                    recipients=recipients,
                )

    _OBJECTION_SELECT = (
        "SELECT o.*,(o.draft_version=cycle.confirmed_version) AS is_current,"
        "r.response_id,r.outcome,r.note,r.created_at AS response_created_at "
        "FROM schedule_participant_objections o "
        "JOIN schedule_cycles cycle ON cycle.tenant_id=o.tenant_id AND cycle.id=o.cycle_id "
        "LEFT JOIN schedule_objection_responses r ON r.tenant_id=o.tenant_id "
        "AND r.objection_id=o.objection_id "
    )

    @staticmethod
    def _objection(row: Mapping[str, Any]) -> ScheduleObjection:
        response = None
        if row.get("response_id") is not None:
            response = ScheduleObjectionResponse(
                response_id=str(row["response_id"]),
                objection_id=str(row["objection_id"]),
                outcome=str(row["outcome"]),
                note=str(row["note"]),
                created_at=row["response_created_at"],
            )
        return ScheduleObjection(
            objection_id=str(row["objection_id"]),
            confirmation_id=str(row["confirmation_id"]),
            cycle_id=str(row["cycle_id"]),
            store_id=str(row["store_id"]),
            draft_version=int(row["draft_version"]),
            staff_id=str(row["actor_id"]),
            assignment_id=row["assignment_id"],
            reason=str(row["reason"]),
            created_at=row["created_at"],
            current=bool(row["is_current"]),
            response=response,
        )

    def object_to_schedule(
        self, identity: AuthoringIdentity, command: ScheduleObjectionCommand
    ) -> tuple[ScheduleObjection, bool]:
        """Record one employee objection. The bool tells whether a new row was written."""
        store_id = identity.store_id or ""
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    self._OBJECTION_SELECT
                    + "WHERE o.tenant_id=%s AND o.actor_id=%s AND o.idempotency_key=%s",
                    (identity.tenant_id, identity.actor_id, command.idempotency_key),
                )
                prior = cur.fetchone()
                if prior is not None:
                    if (
                        str(prior["confirmation_id"]) != command.confirmation_id
                        or prior["draft_version"] != command.expected_draft_version
                        or prior["reason"] != command.reason
                        or prior["assignment_id"] != command.assignment_id
                    ):
                        raise ScheduleAcknowledgementConflict("objection replay changed")
                    self._access(cur, identity, store_id, hold=True)
                    return self._objection(prior), False
                cur.execute(
                    self._publication_query()
                    + "AND c.id=%s AND cycle.confirmed_version=c.draft_version FOR UPDATE OF cycle",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        command.confirmation_id,
                    ),
                )
                publication = cur.fetchone()
                if (
                    publication is None
                    or publication["draft_version"] != command.expected_draft_version
                ):
                    raise ScheduleAcknowledgementConflict("current published version changed")
                digest, shifts = self._view(cur, identity, publication)
                if not hmac.compare_digest(digest, command.expected_content_sha256):
                    raise ScheduleAcknowledgementConflict("participant content changed")
                own_assignments = {shift.assignment_id for shift in shifts}
                if (
                    command.assignment_id is not None
                    and command.assignment_id not in own_assignments
                ):
                    raise InvalidValue("the objection must name one of the employee's own shifts")
                membership_id = self._access(cur, identity, store_id)
                objection_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:schedule-objection:{identity.tenant_id}:"
                        f"{identity.actor_id}:{command.idempotency_key}",
                    )
                )
                cur.execute(
                    "INSERT INTO schedule_participant_objections "
                    "(tenant_id,objection_id,store_id,cycle_id,confirmation_id,draft_version,"
                    "actor_id,membership_id,assignment_id,reason,idempotency_key) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        identity.tenant_id,
                        objection_id,
                        store_id,
                        publication["cycle_id"],
                        command.confirmation_id,
                        command.expected_draft_version,
                        identity.actor_id,
                        membership_id,
                        command.assignment_id,
                        command.reason,
                        command.idempotency_key,
                    ),
                )
                cur.execute(
                    self._OBJECTION_SELECT + "WHERE o.tenant_id=%s AND o.objection_id=%s",
                    (identity.tenant_id, objection_id),
                )
                row = cur.fetchone()
                assert row is not None
                self._access(cur, identity, store_id, hold=True)
                return self._objection(row), True

    def objections_for_participant(
        self, identity: AuthoringIdentity, *, store_id: str
    ) -> tuple[ScheduleObjection, ...]:
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    self._OBJECTION_SELECT
                    + "WHERE o.tenant_id=%s AND o.store_id=%s AND o.actor_id=%s "
                    "ORDER BY o.created_at DESC,o.objection_id LIMIT 200",
                    (identity.tenant_id, store_id, identity.actor_id),
                )
                return tuple(self._objection(row) for row in cur.fetchall())

    def objections_for_manager(
        self, identity: AuthoringIdentity, *, cycle_id: str
    ) -> tuple[ScheduleObjection, ...]:
        if identity.role not in _MANAGER_ROLES:
            raise PermissionDenied("objections are read by a schedule manager role")
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id FROM schedule_cycles WHERE tenant_id=%s AND id=%s",
                    (identity.tenant_id, cycle_id),
                )
                cycle = cur.fetchone()
                if cycle is None:
                    raise InvalidValue("schedule cycle does not exist")
                require_store_in_scope(cur, identity, str(cycle["store_id"]))
                cur.execute(
                    self._OBJECTION_SELECT + "WHERE o.tenant_id=%s AND o.cycle_id=%s "
                    "ORDER BY o.created_at DESC,o.objection_id LIMIT 500",
                    (identity.tenant_id, cycle_id),
                )
                return tuple(self._objection(row) for row in cur.fetchall())

    def respond_to_objection(
        self, identity: AuthoringIdentity, command: ScheduleObjectionResponseCommand
    ) -> tuple[ScheduleObjectionResponse, bool]:
        if identity.role not in _MANAGER_ROLES:
            raise PermissionDenied("objections are answered by a schedule manager role")
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id FROM schedule_participant_objections "
                    "WHERE tenant_id=%s AND objection_id=%s",
                    (identity.tenant_id, command.objection_id),
                )
                objection = cur.fetchone()
                if objection is None:
                    raise InvalidValue("objection does not exist")
                require_store_in_scope(cur, identity, str(objection["store_id"]))
                cur.execute(
                    "SELECT * FROM schedule_objection_responses WHERE tenant_id=%s "
                    "AND responder_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, identity.actor_id, command.idempotency_key),
                )
                prior = cur.fetchone()
                if prior is not None:
                    if (
                        str(prior["objection_id"]) != command.objection_id
                        or prior["outcome"] != command.outcome
                        or prior["note"] != command.note
                    ):
                        raise ScheduleAcknowledgementConflict("objection response replay changed")
                    return self._response(prior), False
                cur.execute(
                    "SELECT 1 FROM schedule_objection_responses "
                    "WHERE tenant_id=%s AND objection_id=%s",
                    (identity.tenant_id, command.objection_id),
                )
                if cur.fetchone() is not None:
                    raise ScheduleAcknowledgementConflict("the objection is already answered")
                response_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:schedule-objection-response:{identity.tenant_id}:"
                        f"{command.objection_id}",
                    )
                )
                cur.execute(
                    "INSERT INTO schedule_objection_responses "
                    "(tenant_id,response_id,store_id,objection_id,responder_id,outcome,note,"
                    "idempotency_key) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        identity.tenant_id,
                        response_id,
                        objection["store_id"],
                        command.objection_id,
                        identity.actor_id,
                        command.outcome,
                        command.note,
                        command.idempotency_key,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return self._response(row), True

    @staticmethod
    def _response(row: Mapping[str, Any]) -> ScheduleObjectionResponse:
        return ScheduleObjectionResponse(
            response_id=str(row["response_id"]),
            objection_id=str(row["objection_id"]),
            outcome=str(row["outcome"]),
            note=str(row["note"]),
            created_at=row["created_at"],
        )

    def acknowledge(
        self, identity: AuthoringIdentity, command: ScheduleAcknowledgementCommand
    ) -> ScheduleAcknowledgementReceipt:
        store_id = identity.store_id or ""
        scope = GucTenantScope(identity.tenant_id, identity.actor_id, identity.role)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM schedule_participant_acknowledgements WHERE tenant_id=%s "
                    "AND actor_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, identity.actor_id, command.idempotency_key),
                )
                prior = cur.fetchone()
                if prior is not None:
                    if (
                        str(prior["store_id"]) != store_id
                        or str(prior["confirmation_id"]) != command.confirmation_id
                        or prior["draft_version"] != command.expected_draft_version
                        or not hmac.compare_digest(
                            prior["content_sha256"], command.expected_content_sha256
                        )
                    ):
                        raise ScheduleAcknowledgementConflict("acknowledgement replay changed")
                    self._access(cur, identity, store_id, hold=True)
                    return self._receipt(prior)
                cur.execute(
                    self._publication_query()
                    + "AND c.id=%s AND cycle.confirmed_version=c.draft_version FOR UPDATE OF cycle",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        command.confirmation_id,
                    ),
                )
                publication = cur.fetchone()
                if (
                    publication is None
                    or publication["draft_version"] != command.expected_draft_version
                ):
                    raise ScheduleAcknowledgementConflict("current published version changed")
                digest, _ = self._view(cur, identity, publication)
                if not hmac.compare_digest(digest, command.expected_content_sha256):
                    raise ScheduleAcknowledgementConflict("participant content changed")
                membership_id = self._access(cur, identity, store_id)
                receipt_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"store-os:schedule-ack:{identity.tenant_id}:{command.confirmation_id}:{identity.actor_id}",
                    )
                )
                cur.execute(
                    "INSERT INTO schedule_participant_acknowledgements "
                    "(tenant_id,receipt_id,store_id,cycle_id,confirmation_id,draft_version,actor_id,"
                    "membership_id,content_sha256,idempotency_key) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT DO NOTHING RETURNING *",
                    (
                        identity.tenant_id,
                        receipt_id,
                        store_id,
                        publication["cycle_id"],
                        command.confirmation_id,
                        command.expected_draft_version,
                        identity.actor_id,
                        membership_id,
                        digest,
                        command.idempotency_key,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        "SELECT * FROM schedule_participant_acknowledgements "
                        "WHERE tenant_id=%s AND actor_id=%s AND idempotency_key=%s",
                        (
                            identity.tenant_id,
                            identity.actor_id,
                            command.idempotency_key,
                        ),
                    )
                    row = cur.fetchone()
                    if (
                        row is None
                        or str(row["confirmation_id"]) != command.confirmation_id
                        or row["content_sha256"] != digest
                    ):
                        raise ScheduleAcknowledgementConflict("acknowledgement command conflicts")
                # Final locked recheck covers revoke/transfer/employment changes
                # between initial authorization, INSERT and response-loss retry.
                self._access(cur, identity, store_id, hold=True)
                return self._receipt(row)
