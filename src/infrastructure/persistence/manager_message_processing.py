"""Fenced private message processing; model calls never run inside these transactions."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row

from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ConversationMessage,
    DueManagerMessage,
    ManagerConversation,
    MessageProcessingReceipt,
    MessageProcessingStatus,
    _require_claim,
    claim_message_processing,
    complete_message_processing,
    fail_message_processing,
    renew_message_processing,
    require_conversation_access,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerMessageProcessingPort
from src.infrastructure.persistence.conversation_repository import (
    PostgresManagerConversationRepository,
    _now,
    _processing,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now


class PostgresManagerMessageProcessingRepository(
    PostgresManagerConversationRepository, ManagerMessageProcessingPort
):
    """Reuse the intake's RLS, current access and conversation-before-job lock order.

    Ordinary processing always uses the private owner's current app-role scope.
    Metadata retirement uses a separate, narrowly privileged connection. It cannot
    read private content or choose a reason, and is not a client-facing operation.
    """

    def __init__(
        self,
        conn_factory: Callable[[], Any],
        *,
        maintenance_conn_factory: Callable[[], Any],
    ) -> None:
        super().__init__(conn_factory)
        self._maintenance_connect = maintenance_conn_factory

    def _locked_processing(
        self, cur: Any, message_id: str, access: ConversationAccess, now: datetime
    ) -> tuple[ManagerConversation, MessageProcessingReceipt]:
        _now(now)
        cur.execute(
            "SELECT message.conversation_id,message.role,content.expires_at AS source_expires_at "
            "FROM agent_conversation_messages message JOIN agent_conversation_contents content "
            "ON content.tenant_id=message.tenant_id AND content.content_id=message.content_id "
            "WHERE message.tenant_id=%s AND message.message_id=%s",
            (access.tenant_id, message_id),
        )
        message = cur.fetchone()
        if message is None:
            raise PermissionDenied("message is not accessible")
        item = self._load(
            cur, str(message["conversation_id"]), access, now=db_now(cur), lock=True, write=True
        )
        if message["role"] != "user":
            raise InvalidValue("only accepted user messages can be processed")
        cur.execute(
            "SELECT * FROM agent_message_processing "
            "WHERE tenant_id=%s AND message_id=%s FOR UPDATE",
            (access.tenant_id, message_id),
        )
        row = cur.fetchone()
        if row is None:
            raise InvalidValue("accepted user message is missing processing receipt")
        checked_at = db_now(cur)
        require_conversation_access(item, access, now=checked_at, for_write=True)
        if message["source_expires_at"] <= checked_at:
            raise PermissionDenied("accepted private message source retention expired")
        return item, _processing(row)

    def processing_receipt(
        self, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> MessageProcessingReceipt | None:
        """Worker reads use DB retention; archived terminal history stays readable."""
        _now(now)
        with self._session(access) as cur:
            cur.execute(
                "SELECT conversation_id,role FROM agent_conversation_messages "
                "WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            message = cur.fetchone()
            if message is None:
                raise PermissionDenied("message is not accessible")
            item = self._load(cur, str(message["conversation_id"]), access, now=db_now(cur))
            if message["role"] == "assistant":
                require_conversation_access(item, access, now=db_now(cur))
                return None
            cur.execute(
                "SELECT * FROM agent_message_processing WHERE tenant_id=%s AND message_id=%s",
                (access.tenant_id, message_id),
            )
            row = cur.fetchone()
            if row is None:
                raise InvalidValue("accepted user message is missing processing receipt")
            require_conversation_access(item, access, now=db_now(cur))
            return _processing(row)

    @staticmethod
    def _persist_processing(
        cur: Any, receipt: MessageProcessingReceipt
    ) -> MessageProcessingReceipt:
        cur.execute(
            "UPDATE agent_message_processing SET status=%s,available_at="
            "CASE WHEN %s='pending' THEN GREATEST(%s,"
            "statement_timestamp()+interval '1 microsecond') ELSE %s END,"
            "claim_generation=%s,attempts=%s,lease_owner=%s,lease_until=%s,"
            "result_message_id=%s,error_code=%s WHERE tenant_id=%s AND message_id=%s RETURNING *",
            (
                receipt.status.value,
                receipt.status.value,
                receipt.available_at,
                receipt.available_at,
                receipt.claim_generation,
                receipt.attempts,
                receipt.lease_owner,
                receipt.lease_until,
                receipt.result_message_id,
                receipt.error_code,
                receipt.tenant_id,
                receipt.message_id,
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise PermissionDenied("processing access changed")
        # A short retry may already be due after locking/network latency. Keep
        # it claimable without violating the DB guard's strictly future retry
        # transition, and return the exact persisted availability timestamp.
        return _processing(row)

    def claim(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        now: datetime,
        lease_seconds: int,
        max_attempts: int,
    ) -> MessageProcessingReceipt | None:
        _now(now)
        with self._session(access) as cur:
            now = db_now(cur)
            _, receipt = self._locked_processing(cur, message_id, access, now)
            now = db_now(cur)
            # Due/reclaim and lease duration share the SQL guard's clock.
            # A fast caller clock cannot claim a future retry or expired lease.
            if receipt.status in {
                MessageProcessingStatus.COMPLETED,
                MessageProcessingStatus.FAILED,
            }:
                return None
            if receipt.status is MessageProcessingStatus.PENDING and now < receipt.available_at:
                return None
            if receipt.lease_until is not None and now < receipt.lease_until:
                return None
            claimed = claim_message_processing(
                receipt,
                owner=owner,
                now=now,
                lease_seconds=lease_seconds,
                max_attempts=max_attempts,
            )
            claimed = self._persist_processing(cur, claimed)
            return claimed if claimed.status is MessageProcessingStatus.PROCESSING else None

    def claim_or_renew(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
        lease_seconds: int,
        max_attempts: int,
    ) -> MessageProcessingReceipt | None:
        """Choose claim or renewal atomically against the observed generation."""
        _now(now)
        if type(expected_generation) is not int or expected_generation < 0:
            raise InvalidValue("expected_generation must be a nonnegative integer")
        with self._session(access) as cur:
            _, receipt = self._locked_processing(cur, message_id, access, now)
            checked_at = db_now(cur)
            if receipt.claim_generation != expected_generation or receipt.status in {
                MessageProcessingStatus.COMPLETED,
                MessageProcessingStatus.FAILED,
            }:
                return None
            if receipt.lease_until is not None and checked_at < receipt.lease_until:
                if receipt.lease_owner != owner:
                    return None
                acquired = renew_message_processing(
                    receipt,
                    owner=owner,
                    generation=expected_generation,
                    now=checked_at,
                    lease_seconds=lease_seconds,
                )
            else:
                if (
                    receipt.status is MessageProcessingStatus.PENDING
                    and checked_at < receipt.available_at
                ):
                    return None
                acquired = claim_message_processing(
                    receipt,
                    owner=owner,
                    now=checked_at,
                    lease_seconds=lease_seconds,
                    max_attempts=max_attempts,
                )
            acquired = self._persist_processing(cur, acquired)
            return acquired if acquired.status is MessageProcessingStatus.PROCESSING else None

    def complete(
        self,
        message_id: str,
        access: ConversationAccess,
        result: ConversationMessage,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
    ) -> MessageProcessingReceipt:
        _now(now)
        with self._session(access) as cur:
            return self.complete_in_transaction(
                cur,
                message_id,
                access,
                result,
                owner=owner,
                expected_generation=expected_generation,
                now=now,
            )

    def renew(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
        lease_seconds: int,
    ) -> MessageProcessingReceipt:
        _now(now)
        with self._session(access) as cur:
            _, receipt = self._locked_processing(cur, message_id, access, now)
            checked_at = db_now(cur)
            renewed = renew_message_processing(
                receipt,
                owner=owner,
                generation=expected_generation,
                now=checked_at,
                lease_seconds=lease_seconds,
            )
            return self._persist_processing(cur, renewed)

    def complete_in_transaction(
        self,
        cur: Any,
        message_id: str,
        access: ConversationAccess,
        result: ConversationMessage,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
    ) -> MessageProcessingReceipt:
        """Caller retains its conversation/claim locks and commit ownership."""
        _now(now)
        item, receipt = self._locked_processing(cur, message_id, access, now)
        checked_at, content = self._publication_horizon(
            cur,
            item,
            receipt,
            access,
            result,
            owner=owner,
            expected_generation=expected_generation,
        )
        completed = complete_message_processing(
            receipt,
            owner=owner,
            generation=expected_generation,
            now=checked_at,
            result_message_id=result.message_id,
        )
        if (
            result.tenant_id != item.tenant_id
            or result.conversation_id != item.conversation_id
            or result.role != "assistant"
            or result.sequence != item.last_sequence + 1
            or result.created_at > checked_at
            or result.created_at < item.created_at
            or checked_at < item.updated_at
        ):
            raise InvalidValue("result must extend its current private conversation")
        cur.execute(
            "INSERT INTO agent_conversation_messages(tenant_id,conversation_id,message_id,"
            "client_message_id,sequence,role,content_id,content_sha256,created_at) "
            "VALUES (%s,%s,%s,%s,%s,'assistant',%s,%s,%s)",
            (
                item.tenant_id,
                item.conversation_id,
                result.message_id,
                result.client_message_id,
                result.sequence,
                content["content_id"],
                content["content_sha256"],
                result.created_at,
            ),
        )
        cur.execute(
            "UPDATE agent_conversations SET version=version+1,last_sequence=%s,updated_at=%s "
            "WHERE tenant_id=%s AND conversation_id=%s AND version=%s",
            (result.sequence, checked_at, item.tenant_id, item.conversation_id, item.version),
        )
        if cur.rowcount != 1:
            raise PermissionDenied("conversation access changed")
        completed = self._persist_processing(cur, completed)
        self._publication_horizon(
            cur,
            item,
            receipt,
            access,
            result,
            owner=owner,
            expected_generation=expected_generation,
        )
        return completed

    def _publication_horizon(
        self,
        cur: Any,
        item: ManagerConversation,
        original_claim: MessageProcessingReceipt,
        access: ConversationAccess,
        result: ConversationMessage,
        *,
        owner: str,
        expected_generation: int,
        expires_at: tuple[datetime, ...] = (),
    ) -> tuple[datetime, dict[str, Any]]:
        """Check the locked original live claim, even after this Tx completes it.

        This is a new-publication admission horizon, never a terminal replay guard.
        Content stays SELECT-only; the caller retains its receipt/conversation locks.
        """
        cur.execute(
            "SELECT content.expires_at FROM agent_conversation_messages message "
            "JOIN agent_conversation_contents content ON content.tenant_id=message.tenant_id "
            "AND content.content_id=message.content_id "
            "WHERE message.tenant_id=%s AND message.message_id=%s",
            (access.tenant_id, original_claim.message_id),
        )
        source = cur.fetchone()
        if source is None:
            raise PermissionDenied("private publication source is unavailable")
        content = self._content(cur, result.content.body_ref, access, db_now(cur))
        checked_at = db_now(cur)
        _require_claim(original_claim, owner, expected_generation, checked_at)
        require_conversation_access(item, access, now=checked_at, for_write=True)
        if any(
            checked_at >= expiry
            for expiry in (source["expires_at"], content["expires_at"], *expires_at)
        ):
            raise PermissionDenied("private publication retention expired")
        if (
            str(content["conversation_id"]) != item.conversation_id
            or content["content_sha256"] != result.content.content_sha256
            or content["retention_policy_ref"] != result.content.retention_policy_ref
            or content["created_at"] != result.content.prepared_at
        ):
            raise InvalidValue("result content differs from its private stored preparation")
        return checked_at, content

    def fail(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
        error_code: str,
        max_attempts: int,
        retry_at: datetime | None = None,
    ) -> MessageProcessingReceipt:
        _now(now)
        if retry_at is not None:
            _now(retry_at)
            if retry_at <= now:
                raise InvalidValue("retry_at must follow the failed attempt")
        if error_code in {"access_revoked", "retention_expired", "attempt_limit"}:
            raise InvalidValue("reserved failure reasons require their verified lifecycle path")
        with self._session(access) as cur:
            _, receipt = self._locked_processing(cur, message_id, access, now)
            checked_at = db_now(cur)
            failed = fail_message_processing(
                receipt,
                owner=owner,
                generation=expected_generation,
                now=checked_at,
                error_code=error_code,
                max_attempts=max_attempts,
                retry_at=retry_at,
                retry_requested_at=now,
            )
            return self._persist_processing(cur, failed)

    @contextmanager
    def _maintenance_cursor(self) -> Iterator[Any]:
        with self._maintenance_connect() as conn, conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
                )
                role = cur.fetchone()
                if (
                    role is None
                    or role["rolname"] != "manager_message_maintenance"
                    or role["rolsuper"]
                    or role["rolbypassrls"]
                ):
                    raise PermissionDenied("message maintenance requires its maintenance role")
                yield cur

    def due_messages(self, *, tenant_id: str, limit: int) -> tuple[DueManagerMessage, ...]:
        try:
            UUID(tenant_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("discovery scope must use a UUID tenant") from exc
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("discovery limit must be between 1 and 100")
        with self._maintenance_cursor() as cur:
            cur.execute("SELECT * FROM app.due_manager_messages(%s,%s)", (tenant_id, limit))
            return tuple(
                DueManagerMessage(
                    tenant_id=tenant_id,
                    message_id=str(row["message_id"]),
                    owner_actor_id=str(row["owner_actor_id"]),
                    owner_role=row["owner_role"],
                )
                for row in cur.fetchall()
            )

    def retire_unprocessable(
        self, *, tenant_id: str, message_id: str, now: datetime
    ) -> MessageProcessingReceipt | None:
        _now(now)
        try:
            UUID(tenant_id)
            UUID(message_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("retirement scope must use UUID identifiers") from exc
        with self._maintenance_cursor() as cur:
            # The database verifies membership/scope/expiry using its own clock.
            # Caller-supplied now cannot manufacture a retirement condition.
            cur.execute("SELECT * FROM app.retire_manager_message(%s,%s)", (tenant_id, message_id))
            row = cur.fetchone()
            return _processing(row) if row is not None else None
