"""HQ02 app-role distribution inbox and immutable attributed receipts.

Notification targets do not constrain brand inheritance. Confirming receipt of a
pinned declaration does not complete work, confirm a standard, or switch a run.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid5

from psycopg import Connection, Cursor
from psycopg.rows import dict_row

from src.domain.entities.work_plan import WorkPlan
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.infrastructure.api.authz import active_membership_store_ids, require_store_in_scope
from src.infrastructure.persistence.declaration_distributions import (
    PostgresDeclarationDistributions,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.work_plan_repository import PostgresWorkPlanRepository

_HQ_ROLES = frozenset({"owner", "hq_admin"})
_ACK_ROLES = _HQ_ROLES | {"store_manager", "staff"}
_READ_ROLES = _ACK_ROLES | {"auditor"}
_RECEIPT_NAMESPACE = UUID("6cad7198-1adc-41a3-a08c-ebbe7c213ffe")
_HEADER = (
    "SELECT d.distribution_id::text,d.template_id::text,d.template_version,"
    "d.effective_from,d.distributed_at,d.distributed_by,p.content_sha256,"
    "p.operation_kind,p.store_id::text AS declaration_store_id "
    "FROM declaration_distributions d JOIN operation_templates p "
    "ON p.tenant_id=d.tenant_id AND p.template_id=d.template_id AND p.version=d.template_version "
    "WHERE d.tenant_id=%s "
)
_RECEIPT = (
    "SELECT receipt_id::text,distribution_id::text,store_id::text,actor_id,actor_role,"
    "membership_id::text,membership_store_id::text,confirmed_at,content_sha256 "
    "FROM declaration_acknowledgements WHERE tenant_id=%s AND distribution_id=%s AND store_id=%s "
)


class DeclarationInboxConflict(RuntimeError):
    """The pinned declaration or acknowledgement identity is inconsistent."""


def _page_cursor(cursor: str | None, limit: int) -> tuple[datetime | None, str | None]:
    if not 1 <= limit <= 100:
        raise InvalidValue("limit must be between 1 and 100")
    if cursor is None:
        return None, None
    try:
        if len(cursor) > 2048:
            raise ValueError("cursor too large")
        value = json.loads(base64.b64decode(cursor, altchars=b"-_", validate=True))
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not all(isinstance(part, str) for part in value)
        ):
            raise ValueError("invalid cursor shape")
        at = datetime.fromisoformat(value[0])
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("cursor time must be aware")
        return at.astimezone(UTC), str(UUID(value[1]))
    except (ValueError, TypeError, OverflowError) as exc:
        raise InvalidValue("invalid pagination cursor") from exc


def _next_cursor(rows: list[dict[str, Any]], limit: int, time_key: str, id_key: str) -> str | None:
    if len(rows) <= limit:
        return None
    row = rows[limit - 1]
    value = [row[time_key].astimezone(UTC).isoformat(), row[id_key]]
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()


def _receipt(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "receiptId": row["receipt_id"],
        "distributionId": row["distribution_id"],
        "storeId": row["store_id"],
        "actorId": row["actor_id"],
        "actorRole": row["actor_role"],
        "membershipId": row["membership_id"],
        "membershipStoreId": row["membership_store_id"],
        "confirmedAt": row["confirmed_at"],
        "contentSha256": row["content_sha256"],
        "scope": "distribution_receipt",
    }


def _header(row: dict[str, Any], observed_at: datetime) -> dict[str, Any]:
    return {
        "distributionId": row["distribution_id"],
        "templateId": row["template_id"],
        "templateVersion": row["template_version"],
        "contentSha256": row["content_sha256"],
        "operationKind": row["operation_kind"],
        "applicationScope": "all_tenant_stores" if row["declaration_store_id"] is None else "store",
        "declarationStoreId": row["declaration_store_id"],
        "effectiveFrom": row["effective_from"],
        "distributedAt": row["distributed_at"],
        "distributedBy": row["distributed_by"],
        "effectivity": "effective" if row["effective_from"] <= observed_at else "scheduled",
        "acknowledgementScope": "distribution_receipt",
    }


def _snapshot(plan: WorkPlan) -> dict[str, Any]:
    return {
        "declarationRef": f"template:{plan.template_id}@{plan.version}",
        "contentSha256": plan.content_sha256,
        "operationKind": plan.operation_kind,
        "timezone": plan.timezone,
        "calendarRule": plan.calendar_rule,
        "recurrence": plan.recurrence.value if plan.recurrence is not None else None,
        "recurrenceExpr": plan.recurrence_expr,
        "triggerKind": plan.trigger_kind.value,
        "anchor": plan.anchor.value,
        "leadDays": list(plan.lead_days),
        "gates": [
            {"gateId": g.gate_id, "condition": g.condition, "onViolation": g.on_violation}
            for g in plan.gates
        ],
        "items": [
            {
                "itemId": i.item_id,
                "label": i.label,
                "requiredRole": i.required_role,
                "dueOffsetMinutes": i.due_offset_minutes,
                "severityOnMiss": i.severity_on_miss,
                "evidenceRule": {
                    "allowedKinds": [k.value for k in i.evidence_rule.allowed_kinds],
                    "minimumCount": i.evidence_rule.minimum_count,
                    "acknowledgmentRequired": i.evidence_rule.acknowledgment_required,
                },
                "privacyClass": i.privacy_class,
                "dependsOn": list(i.depends_on),
                "standardText": i.standard_text,
                "provisional": i.provisional,
                "defaultSource": i.default_source,
            }
            for i in plan.items
        ],
    }


class PostgresDeclarationInboxService:
    def __init__(self, conn_factory: Callable[[], Connection]) -> None:
        self._connect = conn_factory
        self._distributions = PostgresDeclarationDistributions(conn_factory)

    @contextmanager
    def _transaction(self, identity: AuthoringIdentity) -> Iterator[Cursor[dict[str, Any]]]:
        with self._connect() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            GucTenantScope(
                identity.tenant_id, actor_id=identity.actor_id, actor_role=identity.role
            ).apply(conn)
            yield cur

    @staticmethod
    def _authorize(
        cur: Any, identity: AuthoringIdentity, store_id: str | None, *, write: bool = False
    ) -> None:
        if identity.role not in (_ACK_ROLES if write else _READ_ROLES):
            raise PermissionDenied("role cannot access distribution receipts")
        if store_id is None:
            if identity.role not in _HQ_ROLES:
                raise PermissionDenied("headquarters role is required")
            active_membership_store_ids(cur, identity)
        else:
            # A verified store claim may narrow an identity; it never replaces
            # the live member row check, which locks against revocation/moves.
            claim = getattr(identity, "store_id", None)
            if identity.role not in _HQ_ROLES and claim is not None and claim != store_id:
                raise PermissionDenied("store differs from verified identity scope")
            require_store_in_scope(cur, identity, store_id)

    @staticmethod
    def _one(cur: Any, tenant_id: str, distribution_id: str) -> dict[str, Any]:
        cur.execute(_HEADER + "AND d.distribution_id=%s", (tenant_id, distribution_id))
        row = cur.fetchone()
        if row is None:
            raise KeyError("distribution not found")
        return dict(row)

    @staticmethod
    def _require_target(
        cur: Any, tenant_id: str, distribution_id: str, store_id: str, *, lock: bool = False
    ) -> None:
        cur.execute(
            "SELECT store_id FROM declaration_distribution_targets "
            "WHERE tenant_id=%s AND distribution_id=%s AND store_id=%s"
            + (" FOR UPDATE" if lock else ""),
            (tenant_id, distribution_id, store_id),
        )
        if cur.fetchone() is None:
            raise KeyError("distribution is not in this store's notification inbox")

    @staticmethod
    def _targets(
        cur: Any, identity: AuthoringIdentity, distribution_ids: list[str], store_id: str | None
    ) -> dict[str, list[dict[str, Any]]]:
        if not distribution_ids:
            return {}
        # Counts and first/my receipt are bounded in SQL. A thousand-member
        # store does not materialize a thousand historical events for each row.
        cur.execute(
            "SELECT t.distribution_id::text,t.store_id::text,t.reached_at,"
            "(SELECT count(*) FROM declaration_acknowledgements a WHERE a.tenant_id=t.tenant_id "
            "AND a.distribution_id=t.distribution_id AND a.store_id=t.store_id) AS "
            "confirmation_count,"
            "(SELECT row_to_json(a) FROM declaration_acknowledgements a WHERE "
            "a.tenant_id=t.tenant_id "
            "AND a.distribution_id=t.distribution_id AND a.store_id=t.store_id ORDER BY "
            "a.confirmed_at,a.receipt_id LIMIT 1) AS first_receipt,"
            "(SELECT row_to_json(a) FROM declaration_acknowledgements a WHERE "
            "a.tenant_id=t.tenant_id "
            "AND a.distribution_id=t.distribution_id AND a.store_id=t.store_id AND "
            "a.actor_id=%s) AS my_receipt "
            "FROM declaration_distribution_targets t WHERE t.tenant_id=%s "
            "AND t.distribution_id::text=ANY(%s) AND (%s::uuid IS NULL OR t.store_id=%s::uuid) "
            "ORDER BY t.distribution_id,t.store_id",
            (identity.actor_id, identity.tenant_id, distribution_ids, store_id, store_id),
        )
        targets: dict[str, list[dict[str, Any]]] = {}
        for row in cur.fetchall():
            first, mine = row["first_receipt"], row["my_receipt"]
            targets.setdefault(row["distribution_id"], []).append(
                {
                    "storeId": row["store_id"],
                    "receiptState": "confirmed"
                    if first
                    else ("legacy_unattributed" if row["reached_at"] else "unconfirmed"),
                    "firstConfirmation": _receipt(first) if first else None,
                    "myConfirmation": _receipt(mine) if mine else None,
                    "confirmationCount": row["confirmation_count"],
                    "legacyReachedAt": row["reached_at"] if not first else None,
                    "canAcknowledge": identity.role in _ACK_ROLES and mine is None,
                }
            )
        return targets

    @staticmethod
    def _rows(
        cur: Any, identity: AuthoringIdentity, store_id: str | None, limit: int, cursor: str | None
    ) -> list[dict[str, Any]]:
        at, identifier = _page_cursor(cursor, limit)
        cur.execute(
            _HEADER
            + "AND (%s::uuid IS NULL OR EXISTS (SELECT 1 FROM declaration_distribution_targets t "
            "WHERE t.tenant_id=d.tenant_id AND t.distribution_id=d.distribution_id AND "
            "t.store_id=%s::uuid)) "
            "AND (%s::timestamptz IS NULL OR "
            "(d.distributed_at,d.distribution_id)<(%s::timestamptz,%s::uuid)) "
            "ORDER BY d.distributed_at DESC,d.distribution_id DESC LIMIT %s",
            (identity.tenant_id, store_id, store_id, at, at, identifier, limit + 1),
        )
        return list(cur.fetchall())

    def list_distributions(
        self, identity: AuthoringIdentity, *, limit: int = 50, cursor: str | None = None
    ) -> dict[str, Any]:
        with self._transaction(identity) as cur:
            self._authorize(cur, identity, None)
            rows = self._rows(cur, identity, None, limit, cursor)
            cur.execute(
                "SELECT t.distribution_id::text,count(*) AS recipient_count,"
                "count(*) FILTER (WHERE a.store_id IS NOT NULL) AS confirmed_count,"
                "count(*) FILTER (WHERE a.store_id IS NULL AND t.reached_at IS NOT NULL) "
                "AS legacy_count FROM declaration_distribution_targets t LEFT JOIN "
                "(SELECT DISTINCT tenant_id,distribution_id,store_id "
                "FROM declaration_acknowledgements WHERE tenant_id=%s "
                "AND distribution_id::text=ANY(%s)) a "
                "USING(tenant_id,distribution_id,store_id) "
                "WHERE t.tenant_id=%s AND t.distribution_id::text=ANY(%s) "
                "GROUP BY t.distribution_id",
                (
                    identity.tenant_id,
                    [r["distribution_id"] for r in rows[:limit]],
                    identity.tenant_id,
                    [r["distribution_id"] for r in rows[:limit]],
                ),
            )
            counts = {row["distribution_id"]: row for row in cur.fetchall()}
            observed_at = datetime.now(UTC)
            items = []
            for row in rows[:limit]:
                count = counts.get(row["distribution_id"], {})
                recipients = int(count.get("recipient_count", 0))
                confirmed = int(count.get("confirmed_count", 0))
                items.append(
                    {
                        **_header(row, observed_at),
                        "recipientStoreCount": recipients,
                        "confirmedStoreCount": confirmed,
                        "unconfirmedStoreCount": recipients - confirmed,
                        "legacyUnattributedCount": int(count.get("legacy_count", 0)),
                    }
                )
        return {
            "items": items,
            "observedAt": observed_at,
            "nextCursor": _next_cursor(rows, limit, "distributed_at", "distribution_id"),
        }

    def store_inbox(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        with self._transaction(identity) as cur:
            self._authorize(cur, identity, store_id)
            rows = self._rows(cur, identity, store_id, limit, cursor)
            targets = self._targets(
                cur, identity, [r["distribution_id"] for r in rows[:limit]], store_id
            )
            observed_at = datetime.now(UTC)
            items = [
                {
                    "distribution": _header(row, observed_at),
                    "receipt": targets[row["distribution_id"]][0],
                }
                for row in rows[:limit]
            ]
        return {
            "storeId": store_id,
            "items": items,
            "observedAt": observed_at,
            "nextCursor": _next_cursor(rows, limit, "distributed_at", "distribution_id"),
        }

    def detail(
        self, identity: AuthoringIdentity, *, distribution_id: str, store_id: str | None = None
    ) -> dict[str, Any]:
        with self._transaction(identity) as cur:
            self._authorize(cur, identity, store_id)
            row = self._one(cur, identity.tenant_id, distribution_id)
            if store_id is not None:
                self._require_target(cur, identity.tenant_id, distribution_id, store_id)
            plan = self._pinned(cur, identity.tenant_id, row)
            targets = self._targets(cur, identity, [distribution_id], store_id).get(
                distribution_id, []
            )
            observed_at = datetime.now(UTC)
        return {
            "distribution": _header(row, observed_at),
            "targets": targets,
            "observedAt": observed_at,
            "declaration": _snapshot(plan),
        }

    @staticmethod
    def _pinned(cur: Any, tenant_id: str, row: dict[str, Any]) -> WorkPlan:
        plan = PostgresWorkPlanRepository.find_pinned_in_transaction(
            cur,
            tenant_id=tenant_id,
            declaration_ref=f"template:{row['template_id']}@{row['template_version']}",
        )
        if (
            plan is None
            or plan.content_sha256 != row["content_sha256"]
            or plan.effective_from != row["effective_from"]
        ):
            raise DeclarationInboxConflict("stored declaration does not match pinned distribution")
        return plan

    def acknowledge(
        self,
        identity: AuthoringIdentity,
        *,
        distribution_id: str,
        store_id: str,
        expected_content_sha256: str,
    ) -> dict[str, Any]:
        with self._transaction(identity) as cur:
            self._authorize(cur, identity, store_id, write=True)
            row = self._one(cur, identity.tenant_id, distribution_id)
            self._require_target(cur, identity.tenant_id, distribution_id, store_id, lock=True)
            plan = self._pinned(cur, identity.tenant_id, row)
            if expected_content_sha256 != plan.content_sha256:
                raise DeclarationInboxConflict("receipt must name the displayed declaration digest")
            # Authorization is checked even on replay. The prior event retains
            # its original role/membership/time after the actor changes role.
            cur.execute(
                _RECEIPT + "AND actor_id=%s",
                (identity.tenant_id, distribution_id, store_id, identity.actor_id),
            )
            previous = cur.fetchone()
            if previous is not None:
                return _receipt(previous)
            cur.execute(
                "SELECT id::text,store_id::text FROM tenant_memberships "
                "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
                "AND (role IN ('owner','hq_admin') OR store_id=%s) "
                "ORDER BY (store_id=%s) DESC NULLS LAST,id LIMIT 1 FOR SHARE",
                (identity.tenant_id, identity.actor_id, identity.role, store_id, store_id),
            )
            membership = cur.fetchone()
            if membership is None:
                raise PermissionDenied("current receipt authority disappeared")
            receipt_id = str(
                uuid5(
                    _RECEIPT_NAMESPACE,
                    json.dumps(
                        [identity.tenant_id, distribution_id, store_id, identity.actor_id],
                        separators=(",", ":"),
                    ),
                )
            )
            cur.execute(
                "INSERT INTO "
                "declaration_acknowledgements(tenant_id,receipt_id,distribution_id,store_id,"
                "actor_id,actor_role,membership_id,membership_store_id,content_sha256) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "RETURNING confirmed_at",
                (
                    identity.tenant_id,
                    receipt_id,
                    distribution_id,
                    store_id,
                    identity.actor_id,
                    identity.role,
                    membership["id"],
                    membership["store_id"],
                    expected_content_sha256,
                ),
            )
            inserted = cur.fetchone()
            assert inserted is not None
            self._distributions.mark_reached(
                tenant_id=identity.tenant_id,
                distribution_id=distribution_id,
                store_id=store_id,
                at=inserted["confirmed_at"],
                cursor=cur,
            )
            cur.execute(
                _RECEIPT + "AND receipt_id=%s",
                (identity.tenant_id, distribution_id, store_id, receipt_id),
            )
            receipt = cur.fetchone()
            assert receipt is not None
            return _receipt(receipt)

    def acknowledgements(
        self,
        identity: AuthoringIdentity,
        *,
        distribution_id: str,
        store_id: str,
        limit: int = 50,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        at, identifier = _page_cursor(cursor, limit)
        with self._transaction(identity) as cur:
            self._authorize(cur, identity, store_id)
            self._one(cur, identity.tenant_id, distribution_id)
            self._require_target(cur, identity.tenant_id, distribution_id, store_id)
            cur.execute(
                _RECEIPT + "AND (%s::timestamptz IS NULL OR "
                "(confirmed_at,receipt_id)<(%s::timestamptz,%s::uuid)) "
                "ORDER BY confirmed_at DESC,receipt_id DESC LIMIT %s",
                (identity.tenant_id, distribution_id, store_id, at, at, identifier, limit + 1),
            )
            rows = list(cur.fetchall())
        return {
            "distributionId": distribution_id,
            "storeId": store_id,
            "items": [_receipt(r) for r in rows[:limit]],
            "nextCursor": _next_cursor(rows, limit, "confirmed_at", "receipt_id"),
        }
