"""One consent event writer shared by product and governance HTTP surfaces."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from psycopg import Connection
from psycopg.errors import CheckViolation, SerializationFailure
from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.governance import ConsentEventType
from src.infrastructure.persistence.tenant_scope import GucTenantScope


class ConsentConflict(IllegalTransition):
    """The displayed consent changed or a command key was reused differently."""


class ConsentNotFound(LookupError):
    """The subject's consent record does not exist."""


def lock_consent_subject(
    cur: Any, tenant_id: str, subject_id: str, purpose: str, channel: str
) -> None:
    """Hold the writer's purpose lock until the caller's transaction ends.

    Use a separate statement before reading the current view so READ COMMITTED
    takes a fresh snapshot after waiting for a concurrent grant/revocation.
    """
    cur.execute(
        "SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,0))",
        (f"{tenant_id}:{subject_id}:{purpose}:{channel}",),
    )


def lock_consent_reference(cur: Any, tenant_id: str, record_id: str) -> None:
    cur.execute(
        "SELECT subject_id,purpose,channel FROM consent_records WHERE tenant_id=%s AND id=%s",
        (tenant_id, record_id),
    )
    row = cur.fetchone()
    if row is not None:
        lock_consent_subject(cur, tenant_id, row["subject_id"], row["purpose"], row["channel"])


def event_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "eventId": str(row["event_id"]),
        "tenantId": str(row["tenant_id"]),
        "subjectId": row["subject_id"],
        "purpose": row["purpose"],
        "channel": row["channel"],
        "termsVersion": row["terms_version"],
        "eventType": row["event_type"],
        "actorId": row["actor_id"],
        "occurredAt": row["occurred_at"],
        "idempotencyKey": row["idempotency_key"],
        "contentDigest": row["content_digest"],
        "sourceRef": row["source_ref"],
        "approvalRef": row["approval_ref"],
        "eventSequence": row["event_sequence"],
    }


class PostgresConsentStore:
    def __init__(self, conn_factory: Callable[[], Connection]) -> None:
        self._connect = conn_factory

    @staticmethod
    def _member(cur: Any, identity: ProductIdentity) -> None:
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("active tenant membership is required")

    @staticmethod
    def _scope(identity: ProductIdentity, conn: Connection) -> None:
        GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)

    def list_terms(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.transaction():
            self._scope(identity, conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._member(cur, identity)
                cur.execute(
                    "SELECT DISTINCT ON (purpose,channel) purpose,channel,version,content_digest,"
                    "source_ref,approval_ref,approval_state,approved_at "
                    "FROM consent_term_revisions "
                    "WHERE tenant_id=%s AND approved_at <= clock_timestamp() "
                    "ORDER BY purpose,channel,approved_at DESC,created_at DESC,id DESC",
                    (identity.tenant_id,),
                )
                return [dict(row) for row in cur.fetchall()]

    def history(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.transaction():
            self._scope(identity, conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._member(cur, identity)
                cur.execute(
                    "SELECT * FROM consent_event_history WHERE tenant_id=%s AND subject_id=%s "
                    "ORDER BY event_sequence NULLS FIRST,occurred_at,event_id",
                    (identity.tenant_id, identity.actor_id),
                )
                return [event_item(dict(row)) for row in cur.fetchall()]

    def append_event(
        self,
        identity: ProductIdentity,
        *,
        subject_id: str,
        purpose: str,
        channel: str,
        terms_version: str,
        event_type: ConsentEventType,
        idempotency_key: str,
        content_digest: str | None,
        expected_event_id: str | None,
        legacy_record_id: str | None = None,
    ) -> dict[str, Any]:
        if subject_id != identity.actor_id:
            raise PermissionDenied("consent events are self-managed")
        if not all(
            value.strip()
            for value in (
                subject_id,
                purpose,
                channel,
                terms_version,
                idempotency_key,
            )
        ):
            raise InvalidValue("consent event fields must be nonblank")
        with self._connect() as conn, conn.transaction():
            self._scope(identity, conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._member(cur, identity)
                # Key lock prevents concurrent identical requests from racing INSERT.
                # Subject lock is also acquired in the DB trigger before assigning sequence.
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"consent-key:{identity.tenant_id}:{idempotency_key}",),
                )
                cur.execute(
                    "SELECT * FROM consent_event_history WHERE tenant_id=%s AND idempotency_key=%s",
                    (identity.tenant_id, idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    expected = {
                        "subject_id": subject_id,
                        "purpose": purpose,
                        "channel": channel,
                        "terms_version": terms_version,
                        "event_type": event_type,
                        "actor_id": identity.actor_id,
                        "content_digest": content_digest,
                        "expected_event_id": expected_event_id,
                        "legacy_record_id": legacy_record_id,
                    }
                    if any(
                        (str(existing[key]) if existing[key] is not None else None) != value
                        for key, value in expected.items()
                    ):
                        raise ConsentConflict("consent command key reused with different input")
                    return event_item(dict(existing))
                try:
                    cur.execute(
                        "INSERT INTO consent_event_history(event_id,tenant_id,subject_id,purpose,"
                        "channel,terms_version,event_type,actor_id,idempotency_key,content_digest,"
                        "expected_event_id,legacy_record_id) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                        "RETURNING *",
                        (
                            uuid4(),
                            identity.tenant_id,
                            subject_id,
                            purpose,
                            channel,
                            terms_version,
                            event_type,
                            identity.actor_id,
                            idempotency_key,
                            content_digest,
                            expected_event_id,
                            legacy_record_id,
                        ),
                    )
                except SerializationFailure as exc:
                    raise ConsentConflict("consent state changed; reload before deciding") from exc
                except CheckViolation as exc:
                    raise InvalidValue(
                        "current approved terms and matching digest are required"
                    ) from exc
                row = cur.fetchone()
                assert row is not None
                return event_item(dict(row))

    def revoke_record(
        self,
        identity: ProductIdentity,
        consent_id: str,
        *,
        idempotency_key: str,
        expected_event_id: str | None,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.transaction():
            self._scope(identity, conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._member(cur, identity)
                cur.execute(
                    "SELECT record.*,event.content_digest FROM consent_records record "
                    "LEFT JOIN consent_event_history event ON event.tenant_id=record.tenant_id "
                    "AND event.event_id=record.current_event_id "
                    "WHERE record.tenant_id=%s AND record.id=%s",
                    (identity.tenant_id, consent_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise ConsentNotFound("consent record does not exist")
                if row["subject_id"] != identity.actor_id:
                    raise PermissionDenied("consent is self-managed")
                terms_version = row["version"]
                # Preserve the caller's original digest on retries after regrant/version changes.
                if expected_event_id is not None:
                    cur.execute(
                        "SELECT content_digest,terms_version FROM consent_event_history "
                        "WHERE tenant_id=%s "
                        "AND event_id=%s AND subject_id=%s AND purpose=%s AND channel=%s",
                        (
                            identity.tenant_id,
                            expected_event_id,
                            identity.actor_id,
                            row["purpose"],
                            row["channel"],
                        ),
                    )
                    event = cur.fetchone()
                    if event is None:
                        raise ConsentConflict("unknown displayed consent event")
                    digest = event["content_digest"]
                    terms_version = event["terms_version"]
                else:
                    digest = None
                legacy_record_id = consent_id if expected_event_id is None else None
        return self.append_event(
            identity,
            subject_id=identity.actor_id,
            purpose=row["purpose"],
            channel=row["channel"],
            terms_version=terms_version,
            event_type="revoked",
            idempotency_key=idempotency_key,
            content_digest=digest,
            expected_event_id=expected_event_id,
            legacy_record_id=legacy_record_id,
        )

    def product_item(self, identity: ProductIdentity, event: dict[str, Any]) -> dict[str, Any]:
        # Return the command's snapshot, even if a later event already won the projection.
        with self._connect() as conn, conn.transaction():
            self._scope(identity, conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id FROM consent_records WHERE tenant_id=%s AND subject_id=%s "
                    "AND purpose=%s AND channel=%s AND version=%s",
                    (
                        identity.tenant_id,
                        identity.actor_id,
                        event["purpose"],
                        event["channel"],
                        event["termsVersion"],
                    ),
                )
                row = cur.fetchone()
            assert row is not None
            return {
                "id": str(row["id"]),
                "subject_id": event["subjectId"],
                "purpose": event["purpose"],
                "channel": event["channel"],
                "version": event["termsVersion"],
                "status": event["eventType"],
                "recorded_at": event["occurredAt"],
                "event_id": event["eventId"],
                "content_digest": event["contentDigest"],
                "source_ref": event["sourceRef"],
                "approval_ref": event["approvalRef"],
                "event_sequence": event["eventSequence"],
            }
