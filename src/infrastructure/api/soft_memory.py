"""Authenticated production surface for governed, subject-owned soft memory."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Callable
from typing import Any, Literal, NoReturn
from uuid import NAMESPACE_URL, UUID, uuid5

import jwt
from fastapi import APIRouter, HTTPException, Request
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.soft_memory import (
    SOFT_MEMORY_AGENT_NAME,
    MemoryCandidate,
    MemoryMutation,
    MemoryNamespace,
)
from src.infrastructure.api import auth
from src.infrastructure.memory.postgres_store import (
    MemoryConflict,
    PostgresSoftMemoryStore,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection[Any]]

_SERVER_AGENT_ALLOWLIST = frozenset({SOFT_MEMORY_AGENT_NAME})
_log = logging.getLogger(__name__)


class MemoryProposalBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    kind: Literal["communication", "format", "style"]
    key: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=200)
    consent_ref: str = Field(alias="consentRef", min_length=1, max_length=300)
    provenance_ref: str = Field(alias="provenanceRef", min_length=1, max_length=300)
    source_digest: str = Field(alias="sourceDigest", min_length=64, max_length=64)
    confidence: float = Field(ge=0, le=1)
    ttl_days: int = Field(alias="ttlDays", ge=1, le=365)


class MemoryApprovalBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    approval_id: UUID = Field(alias="approvalId")
    expected_version: int = Field(alias="expectedVersion", ge=1)
    expected_preview_hash: str = Field(alias="expectedPreviewHash", min_length=64, max_length=64)


class MemoryDeleteBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason: str = Field(min_length=1, max_length=500)


class MemoryConsentWithdrawalBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    consent_ref: str = Field(alias="consentRef", min_length=1, max_length=300)


def _canonical_uuid(value: str, field: str) -> str:
    try:
        return str(UUID(value))
    except (TypeError, ValueError) as exc:
        raise InvalidValue(f"{field} must be a UUID") from exc


def _ref_uuid(value: str, prefix: str) -> str:
    try:
        actual_prefix, raw_id = value.split(":", 1)
    except ValueError as exc:
        raise InvalidValue(f"{prefix}_ref must be an opaque UUID reference") from exc
    if actual_prefix != prefix:
        raise InvalidValue(f"{prefix}_ref must identify a {prefix} record")
    return _canonical_uuid(raw_id, f"{prefix}_ref")


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _mutation_item(value: MemoryMutation) -> dict[str, object]:
    return {
        "memory_id": value.memory_id,
        "status": value.status,
        "version": value.version,
        "conflicts_with": value.conflicts_with,
    }


class PostgresSoftMemoryService:
    """Subject-scoped API service over the existing approval/outbox state machine."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._store = PostgresSoftMemoryStore(conn_factory)

    def _namespace(self, identity: ProductIdentity) -> MemoryNamespace:
        tenant_id = _canonical_uuid(identity.tenant_id, "tenant_id")
        user_id = _canonical_uuid(identity.actor_id, "actor_id")
        store_id = (
            _canonical_uuid(identity.store_id, "store_id")
            if identity.store_id is not None
            else None
        )
        if SOFT_MEMORY_AGENT_NAME not in _SERVER_AGENT_ALLOWLIST:
            raise RuntimeError("soft-memory agent allowlist is invalid")
        namespace = MemoryNamespace(tenant_id, user_id, SOFT_MEMORY_AGENT_NAME)
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id, user_id, identity.role).apply(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM tenant_memberships membership JOIN users subject "
                    "ON subject.tenant_id=membership.tenant_id "
                    "AND subject.id::text=membership.user_id "
                    "WHERE membership.tenant_id=%s AND membership.user_id=%s "
                    "AND membership.role=%s AND membership.status='active' "
                    "AND membership.store_id IS NOT DISTINCT FROM %s::uuid "
                    "AND subject.id=%s AND subject.role=%s "
                    "AND subject.store_id IS NOT DISTINCT FROM %s::uuid "
                    "FOR SHARE OF membership,subject",
                    (
                        tenant_id,
                        user_id,
                        identity.role,
                        store_id,
                        user_id,
                        identity.role,
                        store_id,
                    ),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("active subject membership is required")
        return namespace

    def propose(self, identity: ProductIdentity, body: MemoryProposalBody) -> dict[str, object]:
        return self.propose_candidate(
            identity,
            MemoryCandidate(
                kind=body.kind,
                key=body.key,
                value=body.value,
                consent_ref=body.consent_ref,
                legal_basis="consent",
                provenance_ref=body.provenance_ref,
                source_digest=body.source_digest,
                confidence=body.confidence,
                ttl_days=body.ttl_days,
            ),
        )

    def propose_candidate(
        self,
        identity: ProductIdentity,
        candidate: MemoryCandidate,
    ) -> dict[str, object]:
        """Shared governed entry point for API and active-runtime candidates."""

        namespace = self._namespace(identity)
        mutation = self._store.propose(namespace, candidate, actor_role=identity.role)
        approval_id: str | None = None
        approval_status: str | None = None
        preview_hash: str | None = None
        if mutation.status == "proposed":
            approval_id, approval_status, preview_hash = self._stage_approval(
                namespace, mutation, actor_role=identity.role
            )
        return _mutation_item(mutation) | {
            "approval_id": approval_id,
            "approval_status": approval_status,
            "approval_preview_hash": preview_hash,
        }

    def _stage_approval(
        self,
        namespace: MemoryNamespace,
        mutation: MemoryMutation,
        *,
        actor_role: str,
    ) -> tuple[str, str, str]:
        memory_id = _canonical_uuid(mutation.memory_id, "memory_id")
        run_id = str(
            uuid5(NAMESPACE_URL, f"store-os:soft-memory-run:{namespace.tenant_id}:{memory_id}")
        )
        approval_id = str(
            uuid5(NAMESPACE_URL, f"store-os:soft-memory-approval:{namespace.tenant_id}:{memory_id}")
        )
        tool_call_id = str(
            uuid5(
                NAMESPACE_URL, f"store-os:soft-memory-tool-call:{namespace.tenant_id}:{memory_id}"
            )
        )
        requester_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:soft-memory-agent:{namespace.tenant_id}:{namespace.agent_name}",
            )
        )
        if requester_id == namespace.user_id:
            raise MemoryConflict("memory proposer and subject must be separate principals")
        idempotency_key = f"soft-memory:{memory_id}"
        payload_ref = f"memory:{memory_id}:activate:v{mutation.version}"
        outbox_idempotency_key = f"soft-memory-activate:{memory_id}"
        with self._connect() as conn, conn.transaction():
            GucTenantScope(
                namespace.tenant_id, namespace.user_id, actor_role
            ).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT memory_kind,memory_key,value_digest,provenance_ref,consent_ref,"
                    "status,version FROM agent_soft_memories WHERE tenant_id=%s AND user_id=%s "
                    "AND agent_name=%s AND id=%s",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        memory_id,
                    ),
                )
                memory = cur.fetchone()
                if (
                    memory is None
                    or memory["status"] != "proposed"
                    or memory["version"] != mutation.version
                ):
                    raise MemoryConflict("memory proposal changed before approval staging")
                preview = json.dumps(
                    {
                        "agent_name": namespace.agent_name,
                        "consent_ref": memory["consent_ref"],
                        "kind": memory["memory_kind"],
                        "key": memory["memory_key"],
                        "memory_id": memory_id,
                        "provenance_ref": memory["provenance_ref"],
                        "value_digest": memory["value_digest"],
                        "version": memory["version"],
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                preview_hash = _sha256(preview)
                preview_ref = f"memory-preview:{memory_id}:{preview_hash}"
                payload_hash = _sha256(payload_ref)
                cur.execute(
                    "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) "
                    "VALUES (%s,%s,0,'waiting_approval') ON CONFLICT (run_id) DO NOTHING",
                    (run_id, namespace.tenant_id),
                )
                cur.execute(
                    "SELECT tenant_id::text,status FROM graph_runs WHERE run_id=%s FOR SHARE",
                    (run_id,),
                )
                run = cur.fetchone()
                if (
                    run is None
                    or run["tenant_id"] != namespace.tenant_id
                    or run["status"] != "waiting_approval"
                ):
                    raise MemoryConflict("memory approval run binding conflict")
                cur.execute(
                    "INSERT INTO approval_requests("
                    "id,tenant_id,run_id,tool_call_id,requester_actor_id,required_role,"
                    "action_risk_tier,target_kind,target_id,action_hash,preview_hash,"
                    "preview_ref,payload_ref,payload_hash,outbox_job_type,"
                    "outbox_idempotency_key,idempotency_key,status) VALUES "
                    "(%s,%s,%s,%s,%s,'subject','R2','soft_memory',%s,%s,%s,%s,%s,%s,"
                    "'soft_memory_activate',%s,%s,'pending') "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING RETURNING *",
                    (
                        approval_id,
                        namespace.tenant_id,
                        run_id,
                        tool_call_id,
                        requester_id,
                        memory_id,
                        memory["value_digest"],
                        preview_hash,
                        preview_ref,
                        payload_ref,
                        payload_hash,
                        outbox_idempotency_key,
                        idempotency_key,
                    ),
                )
                approval = cur.fetchone()
                if approval is None:
                    cur.execute(
                        "SELECT * FROM approval_requests WHERE tenant_id=%s "
                        "AND idempotency_key=%s FOR SHARE",
                        (namespace.tenant_id, idempotency_key),
                    )
                    approval = cur.fetchone()
                if approval is None or any(
                    (
                        str(approval["id"]) != approval_id,
                        str(approval["run_id"]) != run_id,
                        str(approval["tool_call_id"]) != tool_call_id,
                        str(approval["requester_actor_id"]) != requester_id,
                        approval["required_role"] != "subject",
                        approval["target_kind"] != "soft_memory",
                        approval["target_id"] != memory_id,
                        approval["action_hash"] != memory["value_digest"],
                        approval["preview_hash"] != preview_hash,
                        approval["preview_ref"] != preview_ref,
                        approval["payload_ref"] != payload_ref,
                        approval["payload_hash"] != payload_hash,
                        approval["outbox_job_type"] != "soft_memory_activate",
                        approval["outbox_idempotency_key"] != outbox_idempotency_key,
                    )
                ):
                    raise MemoryConflict("memory approval idempotency binding conflict")
                if approval["status"] not in {"pending", "approved"}:
                    raise MemoryConflict("memory approval is no longer usable")
                return approval_id, str(approval["status"]), preview_hash

    def approve(
        self,
        identity: ProductIdentity,
        memory_id: str,
        *,
        approval_id: str,
        expected_version: int,
        expected_preview_hash: str,
    ) -> MemoryMutation:
        namespace = self._namespace(identity)
        memory_id = _canonical_uuid(memory_id, "memory_id")
        approval_id = _canonical_uuid(approval_id, "approval_id")
        if len(expected_preview_hash) != 64 or any(
            char not in "0123456789abcdef" for char in expected_preview_hash
        ):
            raise InvalidValue("expected_preview_hash must be lowercase sha256")
        approval_ref = self._approve_subject(
            namespace,
            memory_id,
            approval_id=approval_id,
            expected_version=expected_version,
            expected_preview_hash=expected_preview_hash,
            actor_role=identity.role,
        )
        try:
            mutation = self._store.approve(
                namespace,
                memory_id,
                expected_version=expected_version,
                approver_id=namespace.user_id,
                approval_ref=approval_ref,
                actor_role=identity.role,
            )
        except MemoryConflict:
            replay = self._active_replay(
                namespace,
                memory_id,
                approval_id=approval_id,
                expected_version=expected_version,
                actor_role=identity.role,
            )
            if replay is None:
                raise
            mutation = replay
        self._finish_activation(namespace, approval_id, actor_role=identity.role)
        return mutation

    def _approve_subject(
        self,
        namespace: MemoryNamespace,
        memory_id: str,
        *,
        approval_id: str,
        expected_version: int,
        expected_preview_hash: str,
        actor_role: str,
    ) -> str:
        expected_approval_id = str(
            uuid5(NAMESPACE_URL, f"store-os:soft-memory-approval:{namespace.tenant_id}:{memory_id}")
        )
        if approval_id != expected_approval_id:
            raise MemoryConflict("approval does not belong to this memory proposal")
        expected_run_id = str(
            uuid5(NAMESPACE_URL, f"store-os:soft-memory-run:{namespace.tenant_id}:{memory_id}")
        )
        expected_tool_call_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:soft-memory-tool-call:{namespace.tenant_id}:{memory_id}",
            )
        )
        expected_requester_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:soft-memory-agent:{namespace.tenant_id}:{namespace.agent_name}",
            )
        )
        expected_payload_ref = f"memory:{memory_id}:activate:v{expected_version}"
        expected_outbox_key = f"soft-memory-activate:{memory_id}"
        with self._connect() as conn, conn.transaction():
            GucTenantScope(
                namespace.tenant_id, namespace.user_id, actor_role
            ).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,version,value_digest,approval_request_id,approved_by "
                    "FROM agent_soft_memories WHERE tenant_id=%s AND user_id=%s "
                    "AND agent_name=%s AND id=%s",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        memory_id,
                    ),
                )
                memory = cur.fetchone()
                if memory is None or memory["status"] not in {"proposed", "active"}:
                    raise MemoryConflict("memory candidate is not approvable")
                if memory["status"] == "proposed" and memory["version"] != expected_version:
                    raise MemoryConflict("memory approval version conflict")
                if memory["status"] == "active" and (
                    memory["version"] != expected_version + 1
                    or str(memory["approval_request_id"]) != approval_id
                    or str(memory["approved_by"]) != namespace.user_id
                ):
                    raise MemoryConflict("active memory does not match this approval replay")
                cur.execute(
                    "SELECT * FROM approval_requests WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (namespace.tenant_id, approval_id),
                )
                approval = cur.fetchone()
                if approval is None or any(
                    (
                        str(approval["run_id"]) != expected_run_id,
                        str(approval["tool_call_id"]) != expected_tool_call_id,
                        str(approval["requester_actor_id"]) != expected_requester_id,
                        approval["required_role"] != "subject",
                        approval["target_kind"] != "soft_memory",
                        approval["target_id"] != memory_id,
                        approval["action_hash"] != memory["value_digest"],
                        approval["preview_ref"]
                        != f"memory-preview:{memory_id}:{expected_preview_hash}",
                        approval["payload_ref"] != expected_payload_ref,
                        approval["payload_hash"] != _sha256(expected_payload_ref),
                        approval["outbox_job_type"] != "soft_memory_activate",
                        approval["outbox_idempotency_key"] != expected_outbox_key,
                        approval["idempotency_key"] != f"soft-memory:{memory_id}",
                        str(approval["requester_actor_id"]) == namespace.user_id,
                    )
                ):
                    raise MemoryConflict("memory approval binding is invalid")
                if not hmac.compare_digest(approval["preview_hash"], expected_preview_hash):
                    raise MemoryConflict("memory approval preview changed")
                if approval["status"] == "pending":
                    cur.execute(
                        "UPDATE approval_requests SET status='approved',decided_at=now(),"
                        "decided_by=%s WHERE tenant_id=%s AND id=%s AND status='pending'",
                        (namespace.user_id, namespace.tenant_id, approval_id),
                    )
                    if cur.rowcount != 1:
                        raise MemoryConflict("memory approval lost its CAS race")
                elif (
                    approval["status"] != "approved"
                    or str(approval["decided_by"]) != namespace.user_id
                ):
                    raise MemoryConflict("memory approval is no longer pending for this subject")
                cur.execute(
                    "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,"
                    "job_type,payload_ref,status) VALUES "
                    "(gen_random_uuid(),%s,%s,%s,%s,%s,'pending') "
                    "ON CONFLICT (approval_request_id) DO NOTHING RETURNING *",
                    (
                        namespace.tenant_id,
                        approval_id,
                        approval["outbox_idempotency_key"],
                        approval["outbox_job_type"],
                        approval["payload_ref"],
                    ),
                )
                outbox = cur.fetchone()
                if outbox is None:
                    cur.execute(
                        "SELECT * FROM outbox WHERE tenant_id=%s AND approval_request_id=%s "
                        "FOR UPDATE",
                        (namespace.tenant_id, approval_id),
                    )
                    outbox = cur.fetchone()
                if outbox is None or (
                    outbox["idempotency_key"],
                    outbox["job_type"],
                    outbox["payload_ref"],
                ) != (
                    approval["outbox_idempotency_key"],
                    approval["outbox_job_type"],
                    approval["payload_ref"],
                ):
                    raise MemoryConflict("memory activation outbox binding conflict")
        return f"approval:{approval_id}"

    def _active_replay(
        self,
        namespace: MemoryNamespace,
        memory_id: str,
        *,
        approval_id: str,
        expected_version: int,
        actor_role: str,
    ) -> MemoryMutation | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(
                namespace.tenant_id, namespace.user_id, actor_role
            ).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status,version,approval_request_id,approved_by,conflicts_with "
                    "FROM agent_soft_memories WHERE tenant_id=%s AND user_id=%s "
                    "AND agent_name=%s AND id=%s",
                    (
                        namespace.tenant_id,
                        namespace.user_id,
                        namespace.agent_name,
                        memory_id,
                    ),
                )
                row = cur.fetchone()
        if row is None or (
            row["status"] != "active"
            or row["version"] != expected_version + 1
            or str(row["approval_request_id"]) != approval_id
            or str(row["approved_by"]) != namespace.user_id
        ):
            return None
        return MemoryMutation(
            memory_id,
            "active",
            row["version"],
            str(row["conflicts_with"]) if row["conflicts_with"] else None,
        )

    def _finish_activation(
        self, namespace: MemoryNamespace, approval_id: str, *, actor_role: str
    ) -> None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(
                namespace.tenant_id, namespace.user_id, actor_role
            ).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT a.run_id,a.payload_ref,a.outbox_job_type,a.outbox_idempotency_key,"
                    "o.status,o.payload_ref AS sent_payload,o.job_type,o.idempotency_key "
                    "FROM approval_requests a JOIN outbox o ON o.approval_request_id=a.id "
                    "WHERE a.tenant_id=%s AND a.id=%s AND a.status='approved' FOR UPDATE OF o",
                    (namespace.tenant_id, approval_id),
                )
                row = cur.fetchone()
                if row is None or (
                    row["payload_ref"],
                    row["outbox_job_type"],
                    row["outbox_idempotency_key"],
                ) != (row["sent_payload"], row["job_type"], row["idempotency_key"]):
                    raise MemoryConflict("approved memory activation carrier is invalid")
                if row["status"] == "pending":
                    cur.execute(
                        "UPDATE outbox SET status='dispatched',attempts=attempts+1 "
                        "WHERE tenant_id=%s AND approval_request_id=%s AND status='pending'",
                        (namespace.tenant_id, approval_id),
                    )
                    if cur.rowcount != 1:
                        raise MemoryConflict("memory activation carrier lost its CAS race")
                elif row["status"] != "dispatched":
                    raise MemoryConflict("memory activation carrier is not dispatchable")
                cur.execute(
                    "UPDATE graph_runs SET status='completed',run_version=run_version+1,"
                    "lease_owner=NULL,lease_expires_at=NULL,updated_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s AND status<>'completed'",
                    (namespace.tenant_id, row["run_id"]),
                )

    def export_self(self, identity: ProductIdentity) -> tuple[dict[str, Any], ...]:
        namespace = self._namespace(identity)
        return tuple(
            dict(item) | {"id": str(item["id"])}
            for item in self._store.export_user(namespace, actor_role=identity.role)
        )

    def delete(
        self,
        identity: ProductIdentity,
        memory_id: str,
        *,
        expected_version: int,
        reason: str,
    ) -> MemoryMutation:
        namespace = self._namespace(identity)
        return self._store.delete(
            namespace,
            _canonical_uuid(memory_id, "memory_id"),
            expected_version=expected_version,
            actor_id=namespace.user_id,
            reason=reason,
            actor_role=identity.role,
        )

    def withdraw_consent(self, identity: ProductIdentity, consent_ref: str) -> int:
        namespace = self._namespace(identity)
        consent_id = _ref_uuid(consent_ref, "consent")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(
                namespace.tenant_id, namespace.user_id, identity.role
            ).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status FROM consent_records WHERE tenant_id=%s AND id=%s "
                    "AND subject_id=%s AND purpose='agent_soft_memory' AND channel='agent' "
                    "FOR UPDATE",
                    (namespace.tenant_id, consent_id, namespace.user_id),
                )
                consent = cur.fetchone()
                if consent is None or consent["status"] not in {"granted", "revoked"}:
                    raise MemoryConflict("memory consent is missing or not withdrawable")
                if consent["status"] == "granted":
                    cur.execute(
                        "UPDATE consent_records SET status='revoked',recorded_at=now() "
                        "WHERE tenant_id=%s AND id=%s AND status='granted'",
                        (namespace.tenant_id, consent_id),
                    )
        return self._store.withdraw_consent(
            namespace,
            consent_ref=f"consent:{consent_id}",
            actor_id=namespace.user_id,
            actor_role=identity.role,
        )


def create_soft_memory_router(
    *, identity_resolver: auth.IdentityResolver | None, service: PostgresSoftMemoryService | None
) -> APIRouter:
    router = APIRouter(prefix="/v1/agent-memory")

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None or service is None:
            raise HTTPException(status_code=503, detail="soft memory is not configured")
        try:
            return auth.resolve_product_identity(request, identity_resolver)
        except auth.MissingBearerToken as exc:
            raise HTTPException(status_code=401, detail="bearer token required") from exc
        except auth.UnverifiedProductIdentity as exc:
            raise HTTPException(status_code=401, detail="verified identity required") from exc
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="invalid token") from exc
        except Exception as exc:
            _log.exception("soft-memory identity verification unavailable")
            raise HTTPException(
                status_code=503, detail="identity verification unavailable"
            ) from exc

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid memory input") from exc
        if isinstance(exc, MemoryConflict):
            raise HTTPException(status_code=409, detail="memory conflict") from exc
        raise exc

    @router.post("/proposals", status_code=201)
    def propose(body: MemoryProposalBody, request: Request) -> dict[str, object]:
        try:
            caller = identity(request)
            item = service.propose(caller, body)  # type: ignore[union-attr]
        except Exception as exc:
            translate(exc)
        return {"status": "created", "item": item}

    @router.post("/{memory_id}/approve")
    def approve(memory_id: UUID, body: MemoryApprovalBody, request: Request) -> dict[str, object]:
        try:
            caller = identity(request)
            item = service.approve(  # type: ignore[union-attr]
                caller,
                str(memory_id),
                approval_id=str(body.approval_id),
                expected_version=body.expected_version,
                expected_preview_hash=body.expected_preview_hash,
            )
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "item": _mutation_item(item)}

    @router.get("/export")
    def export_self(request: Request) -> dict[str, object]:
        try:
            caller = identity(request)
            items = service.export_self(caller)  # type: ignore[union-attr]
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "items": items}

    @router.delete("/{memory_id}")
    def delete(memory_id: UUID, body: MemoryDeleteBody, request: Request) -> dict[str, object]:
        try:
            caller = identity(request)
            item = service.delete(  # type: ignore[union-attr]
                caller,
                str(memory_id),
                expected_version=body.expected_version,
                reason=body.reason,
            )
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "item": _mutation_item(item)}

    @router.post("/consent/withdraw")
    def withdraw_consent(body: MemoryConsentWithdrawalBody, request: Request) -> dict[str, object]:
        try:
            caller = identity(request)
            count = service.withdraw_consent(caller, body.consent_ref)  # type: ignore[union-attr]
        except Exception as exc:
            translate(exc)
        return {"status": "ok", "tombstoned": count}

    return router
