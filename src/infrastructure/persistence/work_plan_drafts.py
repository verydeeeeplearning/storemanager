"""HQ draft persistence; no effective declaration write occurs here.

Uses the app-role connection with live membership checks. The separate atomic
publisher must share ONE cursor for publication, distribution and session work.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid5

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.work_plan_draft import (
    ManualWorkPlanBody,
    WorkPlanDraft,
)
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.infrastructure.api.authz import active_membership_store_ids, require_store_exists
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_TEMPLATE_NAMESPACE = UUID("1d2d33bd-67f8-40c6-a77c-0293c998fd9c")
_SELECT = (
    "SELECT tenant_id::text,draft_id::text,template_id::text,store_id::text,"
    "operation_kind,base_version,revision,body,body_digest,created_by "
    "FROM hq_work_plan_drafts WHERE tenant_id=%s AND draft_id=%s"
)


class WorkPlanDraftConflict(RuntimeError):
    """The caller must reload and review the current draft/head."""


def _require_hq(cur: Any, identity: AuthoringIdentity) -> None:
    if identity.role not in {"owner", "hq_admin"}:
        raise PermissionDenied("headquarters authoring requires owner or hq_admin")
    # Existing helper locks active membership FOR SHARE, ordering revocation
    # against the write transaction; no cached role claim is sufficient.
    active_membership_store_ids(cur, identity)


def _require_draft_scope(identity: AuthoringIdentity, store_id: str | None) -> None:
    if identity.store_id is not None and store_id != str(UUID(identity.store_id)):
        raise PermissionDenied("draft is outside the verified store binding")


def _draft(row: dict[str, Any] | None) -> WorkPlanDraft:
    if row is None:
        raise KeyError("draft not found")
    body = ManualWorkPlanBody.from_payload(row["body"])
    if body.body_digest != row["body_digest"] or body.operation_kind != row["operation_kind"]:
        raise WorkPlanDraftConflict("stored body digest is inconsistent")
    return WorkPlanDraft(
        tenant_id=row["tenant_id"],
        draft_id=row["draft_id"],
        template_id=row["template_id"],
        store_id=row["store_id"],
        base_version=row["base_version"],
        revision=row["revision"],
        body=body,
        created_by=row["created_by"],
    )


class PostgresWorkPlanDrafts:
    def __init__(self, conn_factory: Callable[[], Connection]) -> None:
        self._connect = conn_factory

    @staticmethod
    def _scope(conn: Connection, identity: AuthoringIdentity) -> None:
        GucTenantScope(
            identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
        ).apply(conn)

    def create(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        store_id: str | None,
        body: ManualWorkPlanBody,
        expected_base_version: int,
    ) -> WorkPlanDraft:
        draft_id = str(UUID(draft_id))
        store_id = str(UUID(store_id)) if store_id is not None else None
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            # The publisher uses this same scope lock. It covers absent v1 rows
            _require_draft_scope(identity, store_id)
            # and avoids relying on SELECT FOR UPDATE of a nonexistent head.
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,6601))",
                (f"{str(UUID(identity.tenant_id))}:{store_id or 'brand'}:{body.operation_kind}",),
            )
            if store_id is not None:
                require_store_exists(cur, identity, store_id)
            cur.execute(_SELECT + " FOR UPDATE", (identity.tenant_id, draft_id))
            row = cur.fetchone()
            if row is not None:
                existing = _draft(row)
                if (
                    existing.body != body
                    or existing.store_id != store_id
                    or existing.base_version != expected_base_version
                ):
                    raise WorkPlanDraftConflict("draft ID already has different input")
                return existing
            cur.execute(
                "SELECT template_id::text,version FROM operation_templates "
                "WHERE tenant_id=%s AND store_id IS NOT DISTINCT FROM %s::uuid "
                "AND operation_kind=%s ORDER BY version DESC LIMIT 1",
                (identity.tenant_id, store_id, body.operation_kind),
            )
            head = cur.fetchone()
            head_version = head["version"] if head is not None else 0
            if head_version != expected_base_version:
                raise WorkPlanDraftConflict("published head changed")
            template_id = (
                head["template_id"]
                if head is not None
                else str(
                    uuid5(
                        _TEMPLATE_NAMESPACE,
                        f"{str(UUID(identity.tenant_id))}:{store_id or 'brand'}:"
                        f"{body.operation_kind}",
                    )
                )
            )
            candidate = WorkPlanDraft(
                tenant_id=identity.tenant_id,
                draft_id=draft_id,
                template_id=template_id,
                store_id=store_id,
                base_version=expected_base_version,
                revision=1,
                body=body,
                created_by=identity.actor_id,
            )
            cur.execute(
                "INSERT INTO hq_work_plan_drafts(tenant_id,draft_id,template_id,store_id,"
                "operation_kind,base_version,revision,body,body_digest,created_by,updated_by) "
                "VALUES (%s,%s,%s,%s,%s,%s,1,%s,%s,%s,%s)",
                (
                    candidate.tenant_id,
                    draft_id,
                    template_id,
                    store_id,
                    body.operation_kind,
                    expected_base_version,
                    Jsonb(body.payload()),
                    body.body_digest,
                    identity.actor_id,
                    identity.actor_id,
                ),
            )
            return candidate

    def get(self, identity: AuthoringIdentity, *, draft_id: str) -> WorkPlanDraft:
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            cur.execute(_SELECT, (identity.tenant_id, str(UUID(draft_id))))
            draft = _draft(cur.fetchone())
            _require_draft_scope(identity, draft.store_id)
            return draft

    def edit(
        self,
        identity: AuthoringIdentity,
        *,
        draft_id: str,
        expected_revision: int,
        body: ManualWorkPlanBody,
    ) -> WorkPlanDraft:
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._scope(conn, identity)
            _require_hq(cur, identity)
            cur.execute(_SELECT + " FOR UPDATE", (identity.tenant_id, str(UUID(draft_id))))
            current = _draft(cur.fetchone())
            _require_draft_scope(identity, current.store_id)
            cur.execute(
                "SELECT 1 FROM hq_work_plan_publications WHERE tenant_id=%s AND draft_id=%s",
                (identity.tenant_id, draft_id),
            )
            if cur.fetchone() is not None:
                raise WorkPlanDraftConflict("published draft is immutable; create a revision draft")
            if current.revision == expected_revision + 1 and current.body == body:
                return current  # exact CAS retry after a lost save response
            if (
                current.revision != expected_revision
                or current.body.operation_kind != body.operation_kind
            ):
                raise WorkPlanDraftConflict("draft changed, or operation kind requires a new draft")
            cur.execute(
                "UPDATE hq_work_plan_drafts SET body=%s,body_digest=%s,revision=revision+1,"
                "updated_by=%s,updated_at=now() WHERE tenant_id=%s AND draft_id=%s",
                (
                    Jsonb(body.payload()),
                    body.body_digest,
                    identity.actor_id,
                    identity.tenant_id,
                    draft_id,
                ),
            )
            cur.execute(_SELECT, (identity.tenant_id, draft_id))
            return _draft(cur.fetchone())
