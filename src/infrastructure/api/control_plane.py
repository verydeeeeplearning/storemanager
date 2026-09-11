"""PLAN_08 internal control-plane API over tenant-scoped PostgreSQL tables."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Annotated, Any, Literal, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import is_tenant_wide, require_store_in_scope
from src.infrastructure.api.operations import TASK_UPDATE_ROLES
from src.infrastructure.governance.consent import (
    ConsentConflict,
    ConsentNotFound,
    PostgresConsentStore,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.control_plane")
ConnFactory = Callable[[], Connection]
_TENANT_ADMIN_ROLES = frozenset({"owner", "hq_admin"})
# 🔒 **명부를 볼 수 있는 역할 = 초대할 수 있는 역할**(`invitations._ISSUER_ROLES`).
#    매니저는 자기 매장에 직원을 부를 수 있으므로 거기 누가 있는지 알아야 한다 —
#    중복 초대를 막는 것이 그 화면의 일이다. 직원·감사자에게 동료 명부는 그들의
#    일이 아니다. 두 목록이 갈라져야 한다면 그것은 의도된 결정이어야 한다.
_ROSTER_READER_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class ControlPlaneNotFound(Exception):
    """A tenant-scoped control-plane record does not exist."""


class MemberLifecycleConflict(Exception):
    """A membership lifecycle request conflicts with its current grant or scope."""


class EndMembershipBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500, strict=True)

    @field_validator("reason")
    @classmethod
    def _nonblank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a membership termination reason is required")
        return value.strip()


class ChangeMemberRoleBody(EndMembershipBody):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_role: ProductRole = Field(alias="expectedRole")
    role: ProductRole


class TenantPolicyBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    monthly_model_budget_krw: int = Field(alias="monthlyModelBudgetKrw", ge=0)
    max_runs_per_day: int = Field(alias="maxRunsPerDay", ge=0)
    hitl_approval_timeout_ms: int = Field(
        default=DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
        alias="hitlApprovalTimeoutMs",
        ge=MIN_HITL_APPROVAL_TIMEOUT_MS,
        le=MAX_HITL_APPROVAL_TIMEOUT_MS,
    )
    allowed_models: list[str] = Field(alias="allowedModels", min_length=1, max_length=100)
    allowed_tools: list[str] = Field(alias="allowedTools", max_length=100)
    connector_secret_refs: dict[str, str] = Field(alias="connectorSecretRefs", max_length=100)

    @field_validator("allowed_models", "allowed_tools")
    @classmethod
    def _unique_nonempty_names(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value]
        if any(not item for item in normalized) or len(set(normalized)) != len(normalized):
            raise ValueError("policy names must be nonempty and unique")
        return normalized

    @field_validator("connector_secret_refs")
    @classmethod
    def _credential_refs_only(cls, value: dict[str, str]) -> dict[str, str]:
        normalized = {key.strip(): ref.strip() for key, ref in value.items()}
        if any(not key or not ref.startswith("cred://") for key, ref in normalized.items()):
            raise ValueError("connectorSecretRefs must contain only cred:// references")
        return normalized


class ConsentBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    subject_id: str = Field(alias="subjectId", min_length=1, max_length=200)
    purpose: str = Field(min_length=1, max_length=200)
    channel: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=100)
    status: Literal["granted", "objected"]
    content_digest: str = Field(alias="contentDigest", pattern="^[0-9a-f]{64}$")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    expected_event_id: UUID | None = Field(alias="expectedEventId")


class ConsentRevokeBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    expected_event_id: UUID | None = Field(alias="expectedEventId")


def _policy_item(row: dict[str, Any] | None, tenant_id: str) -> dict[str, Any]:
    source = row or {}
    return {
        "tenant_id": tenant_id,
        "monthly_model_budget_krw": int(source.get("monthly_model_budget_krw", 0)),
        "max_runs_per_day": int(source.get("max_runs_per_day", 0)),
        "hitl_approval_timeout_ms": int(
            source.get("hitl_approval_timeout_ms", DEFAULT_HITL_APPROVAL_TIMEOUT_MS)
        ),
        "allowed_models": list(source.get("allowed_models") or []),
        "allowed_tools": list(source.get("allowed_tools") or []),
        "connector_secret_refs": dict(source.get("connector_secret_refs") or {}),
        "updated_at": source.get("updated_at"),
    }


def _consent_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "subject_id": row["subject_id"],
        "purpose": row["purpose"],
        "channel": row["channel"],
        "version": row["version"],
        "status": row["status"],
        "recorded_at": row["recorded_at"],
        "event_id": str(row["current_event_id"]) if row.get("current_event_id") else None,
        "content_digest": row.get("content_digest"),
        "source_ref": row.get("source_ref"),
        "approval_ref": row.get("approval_ref"),
        "event_sequence": row.get("event_sequence"),
    }


def _quota_status_item(
    *,
    usage_date: object,
    max_runs_per_day: int,
    runs_started_today: int,
    monthly_model_budget_krw: int,
) -> dict[str, Any]:
    """Expose only ledger-backed daily quota facts; no cost ledger is fabricated."""
    return {
        "usage_date": usage_date,
        "max_runs_per_day": max_runs_per_day,
        "runs_started_today": runs_started_today,
        "remaining_runs_today": (
            None if max_runs_per_day == 0 else max(max_runs_per_day - runs_started_today, 0)
        ),
        "daily_run_cap_enforced": max_runs_per_day > 0,
        "monthly_model_budget_krw": monthly_model_budget_krw,
        "monthly_model_budget_observation": {
            "status": "unavailable",
            "used_krw": None,
            "remaining_krw": None,
        },
    }


class PostgresControlPlaneService:
    """Use app-role + transaction-local tenant scope for every control-plane call."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _active_memberships(cur: Any, identity: ProductIdentity) -> list[dict[str, Any]]:
        cur.execute(
            "SELECT id, brand_id, store_id, role, status, created_at "
            "FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        rows = [dict(row) for row in cur.fetchall()]
        if not rows:
            raise PermissionDenied("active tenant membership is required")
        return rows

    @staticmethod
    def _require_tenant_admin(identity: ProductIdentity) -> None:
        if identity.role not in _TENANT_ADMIN_ROLES:
            raise PermissionDenied("tenant admin role is required")

    def get_policy(self, identity: ProductIdentity) -> dict[str, Any]:
        self._require_tenant_admin(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute(
                    "SELECT * FROM tenant_policies WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                row = cur.fetchone()
                return _policy_item(dict(row) if row else None, identity.tenant_id)

    def update_policy(
        self,
        identity: ProductIdentity,
        *,
        monthly_model_budget_krw: int,
        max_runs_per_day: int,
        hitl_approval_timeout_ms: int,
        allowed_models: list[str],
        allowed_tools: list[str],
        connector_secret_refs: dict[str, str],
    ) -> dict[str, Any]:
        self._require_tenant_admin(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute(
                    "INSERT INTO tenant_policies(tenant_id, monthly_model_budget_krw, "
                    "max_runs_per_day, hitl_approval_timeout_ms, allowed_models, allowed_tools, "
                    "connector_secret_refs) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id) DO UPDATE SET "
                    "monthly_model_budget_krw=EXCLUDED.monthly_model_budget_krw, "
                    "max_runs_per_day=EXCLUDED.max_runs_per_day, "
                    "hitl_approval_timeout_ms=EXCLUDED.hitl_approval_timeout_ms, "
                    "allowed_models=EXCLUDED.allowed_models, allowed_tools=EXCLUDED.allowed_tools, "
                    "connector_secret_refs=EXCLUDED.connector_secret_refs, updated_at=now() "
                    "RETURNING *",
                    (
                        identity.tenant_id,
                        monthly_model_budget_krw,
                        max_runs_per_day,
                        hitl_approval_timeout_ms,
                        Jsonb(allowed_models),
                        Jsonb(allowed_tools),
                        Jsonb(connector_secret_refs),
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _policy_item(dict(row), identity.tenant_id)

    def quota_status(self, identity: ProductIdentity) -> dict[str, Any]:
        """Return durable daily run usage; monthly cost needs an authoritative ledger."""
        self._require_tenant_admin(identity)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                cur.execute("SELECT timezone('Asia/Seoul', now())::date AS usage_date")
                date_row = cur.fetchone()
                assert date_row is not None
                usage_date = date_row["usage_date"]
                cur.execute(
                    "SELECT monthly_model_budget_krw, max_runs_per_day FROM tenant_policies "
                    "WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                policy = cur.fetchone()
                cur.execute(
                    "SELECT runs_started FROM tenant_daily_run_usage "
                    "WHERE tenant_id=%s AND usage_date=%s",
                    (identity.tenant_id, usage_date),
                )
                usage = cur.fetchone()
                return _quota_status_item(
                    usage_date=usage_date,
                    max_runs_per_day=int(policy["max_runs_per_day"]) if policy else 0,
                    runs_started_today=int(usage["runs_started"]) if usage else 0,
                    monthly_model_budget_krw=(
                        int(policy["monthly_model_budget_krw"]) if policy else 0
                    ),
                )

    def list_consents(
        self, identity: ProductIdentity, *, subject_id: str | None
    ) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                if identity.role not in _TENANT_ADMIN_ROLES:
                    if subject_id not in {None, identity.actor_id}:
                        raise PermissionDenied("consent records are self-scoped")
                    subject_id = identity.actor_id
                cur.execute(
                    "SELECT DISTINCT ON (record.subject_id,record.purpose,record.channel) "
                    "record.*,COALESCE(record.current_event_id,projection.event_id) "
                    "AS current_event_id,"
                    "event.content_digest,event.source_ref,event.approval_ref,"
                    "event.event_sequence "
                    "FROM consent_records record LEFT JOIN consent_event_history event "
                    "ON event.tenant_id=record.tenant_id "
                    "AND event.event_id=record.current_event_id "
                    "LEFT JOIN consent_current_projection projection "
                    "ON projection.tenant_id=record.tenant_id "
                    "AND projection.subject_id=record.subject_id "
                    "AND projection.purpose=record.purpose "
                    "AND projection.channel=record.channel "
                    "WHERE record.tenant_id=%s AND (%s::text IS NULL OR record.subject_id=%s) "
                    "ORDER BY record.subject_id,record.purpose,record.channel,"
                    "event.event_sequence DESC NULLS LAST,record.recorded_at DESC,record.id DESC",
                    (identity.tenant_id, subject_id, subject_id),
                )
                return [_consent_item(dict(row)) for row in cur.fetchall()]

    def record_consent(
        self,
        identity: ProductIdentity,
        *,
        subject_id: str,
        purpose: str,
        channel: str,
        version: str,
        status: Literal["granted", "objected"],
        content_digest: str,
        idempotency_key: str,
        expected_event_id: str | None,
    ) -> dict[str, Any]:
        store = PostgresConsentStore(self._connect)
        event = store.append_event(
            identity,
            subject_id=subject_id,
            purpose=purpose,
            channel=channel,
            terms_version=version,
            event_type=status,
            content_digest=content_digest,
            idempotency_key=idempotency_key,
            expected_event_id=expected_event_id,
        )
        return store.product_item(identity, event)

    def revoke_consent(
        self,
        identity: ProductIdentity,
        consent_id: str,
        *,
        idempotency_key: str,
        expected_event_id: str | None,
    ) -> dict[str, Any]:
        store = PostgresConsentStore(self._connect)
        event = store.revoke_record(
            identity,
            consent_id,
            idempotency_key=idempotency_key,
            expected_event_id=expected_event_id,
        )
        return store.product_item(identity, event)

    def consent_terms(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        return PostgresConsentStore(self._connect).list_terms(identity)

    def consent_history(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        return PostgresConsentStore(self._connect).history(identity)

    def list_stores(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._active_memberships(cur, identity)
                if is_tenant_wide(identity):
                    cur.execute(
                        "SELECT id, name, biz_type, region FROM stores "
                        "WHERE tenant_id=%s ORDER BY id",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT DISTINCT stores.id, stores.name, stores.biz_type, stores.region "
                        "FROM stores JOIN tenant_memberships membership "
                        "ON membership.tenant_id=stores.tenant_id "
                        "AND membership.store_id=stores.id "
                        "WHERE membership.tenant_id=%s AND membership.user_id=%s "
                        "AND membership.role=%s AND membership.status='active' ORDER BY stores.id",
                        (identity.tenant_id, identity.actor_id, identity.role),
                    )
                return [
                    {
                        "id": str(row["id"]),
                        "name": row["name"],
                        "biz_type": row["biz_type"],
                        "region": row["region"],
                    }
                    for row in cur.fetchall()
                ]

    def list_memberships(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                rows = self._active_memberships(cur, identity)
                return [
                    {
                        "id": str(row["id"]),
                        "brand_id": row["brand_id"],
                        "store_id": str(row["store_id"]) if row["store_id"] else None,
                        "role": row["role"],
                        "status": row["status"],
                        "created_at": row["created_at"],
                    }
                    for row in rows
                ]

    def list_members(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        """테넌트 구성원 명부 — **합류한 사람 전체**.

        🔴 `list_memberships` 와 헷갈리면 안 된다. 그것은 `user_id=본인 AND role=본인역할`
        로 걸러 **호출자 자신의 인가 근거**를 돌려주는 것이고(`StaffAccount` 가 "내 역할과
        소속" 으로 쓴다), 이것은 명부다. 하나로 합치면 점주의 "내 계정" 화면에 남의 이름이
        뜬다 — 그래서 엔드포인트를 나눈다.

        🔒 **`staff` 를 LEFT JOIN 한다.** `staff` 행은 **초대 수락**이 만들고, 점주는 그
        경로로 들어오지 않는다(가입이 만드는 것은 멤버십 한 행뿐이다). INNER JOIN 이면
        점주가 자기 명부에서 사라지는데, 그것은 오류가 아니라 *"목록에 내가 없다"* 라는
        조용한 이상이라 화면만 보고는 원인을 찾을 수 없다.

        🔒 **인증 `actor_id` 를 싣지 않는다.** 화면이 필요로 하는 것은 *"이게 나인가"* 뿐이고
        그 판정(`is_self`)은 여기서 끝낸다.
        """

        if identity.role not in _ROSTER_READER_ROLES:
            raise PermissionDenied("reading the member roster requires an owner or manager role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                mine = self._active_memberships(cur, identity)
                # 🔒 매니저는 **자기 매장만** 본다. 볼 수 있는 범위를 초대할 수 있는 범위에
                #    맞춘다 — 다른 매장 직원·점주 계정까지 보이는 것은 무엇으로도 정당화되지
                #    않는 확대다.
                scoped = not is_tenant_wide(identity)
                store_ids = sorted(
                    {str(row["store_id"]) for row in mine if row["store_id"] is not None}
                )
                cur.execute(
                    "SELECT membership.id, membership.role, membership.status, "
                    "membership.store_id, membership.created_at, person.name AS name, "
                    "store.name AS store_name, (membership.user_id=%s) AS is_self "
                    "FROM tenant_memberships membership "
                    "LEFT JOIN staff person ON person.tenant_id=membership.tenant_id "
                    "AND person.staff_id=membership.user_id "
                    "LEFT JOIN stores store ON store.tenant_id=membership.tenant_id "
                    "AND store.id=membership.store_id "
                    "WHERE membership.tenant_id=%s "
                    # 🔒 **호출자는 항상 자기를 본다.** 매장 범위로 좁힐 때 본인 행이 빠질
                    #    수 있는데(매장 없는 멤버십), 그러면 화면에 "구성원 0명" 이 뜬다 —
                    #    명부에 최소한 본인은 있어야 그 문구가 이상 신호로 쓰인다.
                    "AND (%s IS FALSE OR membership.store_id::text = ANY(%s) "
                    "OR membership.user_id=%s) "
                    "ORDER BY membership.created_at, membership.id",
                    (
                        identity.actor_id,
                        identity.tenant_id,
                        scoped,
                        store_ids,
                        identity.actor_id,
                    ),
                )
                return [
                    {
                        "id": str(row["id"]),
                        "name": row["name"],
                        "role": row["role"],
                        "status": row["status"],
                        "store_id": str(row["store_id"]) if row["store_id"] else None,
                        "store_name": row["store_name"],
                        "joined_at": row["created_at"],
                        "is_self": bool(row["is_self"]),
                    }
                    for row in cur.fetchall()
                ]

    def end_membership(
        self, identity: ProductIdentity, membership_id: str, *, reason: str
    ) -> dict[str, Any]:
        """End one authority grant, including duplicate rows, without deleting the person.

        Owner/HQ grants are tenant-wide even if legacy rows carry a store_id. Other
        roles retain their independent store grants. Invitations use the same tenant
        lock so an old link cannot race this revocation back into active membership.
        """
        reason = EndMembershipBody(reason=reason).reason
        if identity.role not in _ROSTER_READER_ROLES:
            raise PermissionDenied("ending membership requires an owner or manager role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # Lock before membership FOR SHARE: two admins must not deadlock by
                # first holding read locks on each other's rows. Shared with invitations.
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"membership-lifecycle:{identity.tenant_id}",),
                )
                self._active_memberships(cur, identity)
                cur.execute(
                    "SELECT id, user_id, role, status, store_id FROM tenant_memberships "
                    "WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, membership_id),
                )
                target = cur.fetchone()
                if target is None:
                    raise ControlPlaneNotFound("membership not found")
                role = str(target["role"])
                store_id = str(target["store_id"]) if target["store_id"] is not None else None
                if identity.role == "hq_admin" and role == "owner":
                    raise PermissionDenied("HQ administrators cannot end an owner grant")
                if identity.role == "store_manager":
                    if role != "staff" or store_id is None:
                        raise PermissionDenied("store managers may only end store staff grants")
                    require_store_in_scope(cur, identity, store_id)
                elif store_id is not None:
                    require_store_in_scope(cur, identity, store_id)
                tenant_wide = role in _TENANT_ADMIN_ROLES
                grant = (identity.tenant_id, target["user_id"], role, tenant_wide, store_id)
                cur.execute(
                    "SELECT id, status, store_id FROM tenant_memberships WHERE tenant_id=%s "
                    "AND user_id=%s AND role=%s AND (%s OR store_id IS NOT DISTINCT FROM %s) "
                    "FOR UPDATE",
                    grant,
                )
                changing = [dict(row) for row in cur.fetchall() if row["status"] != "inactive"]
                result = {
                    "status": "ok",
                    "item": {
                        "id": membership_id,
                        "role": role,
                        "store_id": store_id,
                        "status": "inactive",
                    },
                    "changed": bool(changing),
                    "affected_memberships": len(changing),
                }
                if not changing:
                    return result
                if tenant_wide:
                    cur.execute(
                        "SELECT count(DISTINCT user_id) FILTER (WHERE role='owner') AS owners, "
                        "count(DISTINCT user_id) FILTER "
                        "(WHERE role IN ('owner','hq_admin')) AS admins "
                        "FROM tenant_memberships WHERE tenant_id=%s AND status='active' "
                        "AND NOT (user_id=%s AND role=%s "
                        "AND (%s OR store_id IS NOT DISTINCT FROM %s))",
                        grant,
                    )
                    remaining = cur.fetchone()
                    if remaining is None or (role == "owner" and remaining["owners"] == 0):
                        raise MemberLifecycleConflict("last_tenant_owner")
                    if remaining["admins"] == 0:
                        raise MemberLifecycleConflict("last_tenant_admin")
                changed_ids = [str(row["id"]) for row in changing]
                cur.execute(
                    "UPDATE tenant_memberships SET status='inactive' WHERE tenant_id=%s "
                    "AND id=ANY(%s::uuid[])",
                    (identity.tenant_id, changed_ids),
                )
                try:
                    actor_uuid = str(UUID(identity.actor_id))
                except ValueError:
                    actor_uuid = None
                for previous in changing:
                    event = {
                        "event": "membership.ended",
                        "membership_id": str(previous["id"]),
                        "actor_id": identity.actor_id,
                        "actor_role": identity.role,
                        "subject_id": str(target["user_id"]),
                        "role": role,
                        "store_id": str(previous["store_id"]) if previous["store_id"] else None,
                        "previous_status": previous["status"],
                        "status": "inactive",
                        "reason": reason,
                    }
                    cur.execute(
                        "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
                        "VALUES (%s,%s,%s,'membership.ended',%s,clock_timestamp(),%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            actor_uuid,
                            str(previous["id"]),
                            json.dumps(event, ensure_ascii=False, sort_keys=True),
                        ),
                    )
                return result

    def change_member_role(
        self,
        identity: ProductIdentity,
        membership_id: str,
        *,
        expected_role: ProductRole,
        role: ProductRole,
        reason: str,
    ) -> dict[str, Any]:
        """Replace one grant's role without changing its store or reactivating it.

        Tenant/store conversions need explicit grant replacement semantics. Provider
        claim refresh is separate: stale role claims lose their old DB authority now.
        """
        body = ChangeMemberRoleBody(expectedRole=expected_role, role=role, reason=reason)
        if identity.role not in _ROSTER_READER_ROLES:
            raise PermissionDenied("changing membership requires an owner or manager role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"membership-lifecycle:{identity.tenant_id}",),
                )
                self._active_memberships(cur, identity)
                cur.execute(
                    "SELECT id, user_id, role, status, store_id FROM tenant_memberships "
                    "WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, membership_id),
                )
                target = cur.fetchone()
                if target is None:
                    raise ControlPlaneNotFound("membership not found")
                previous_role = str(target["role"])
                store_id = str(target["store_id"]) if target["store_id"] is not None else None
                involved_roles = {previous_role, expected_role, role}
                if identity.role == "hq_admin" and "owner" in involved_roles:
                    raise PermissionDenied("HQ administrators cannot change an owner grant")
                if identity.role == "store_manager":
                    if involved_roles != {"staff"} or store_id is None:
                        raise PermissionDenied(
                            "store managers may only maintain store staff grants"
                        )
                    require_store_in_scope(cur, identity, store_id)
                elif store_id is not None:
                    require_store_in_scope(cur, identity, store_id)
                if target["status"] != "active":
                    raise MemberLifecycleConflict("membership_not_active")
                tenant_wide = role in _TENANT_ADMIN_ROLES
                if (expected_role in _TENANT_ADMIN_ROLES) != tenant_wide or (
                    not tenant_wide and store_id is None
                ):
                    raise MemberLifecycleConflict("membership_scope_change_requires_explicit_grant")
                result = {
                    "status": "ok",
                    "item": {
                        "id": membership_id,
                        "role": role,
                        "store_id": store_id,
                        "status": "active",
                    },
                    "changed": False,
                    "affected_memberships": 0,
                }
                if previous_role == role:
                    return result
                if previous_role != expected_role:
                    raise MemberLifecycleConflict("membership_role_conflict")
                grant = (
                    identity.tenant_id,
                    target["user_id"],
                    previous_role,
                    tenant_wide,
                    store_id,
                )
                cur.execute(
                    "SELECT id, status, store_id FROM tenant_memberships WHERE tenant_id=%s "
                    "AND user_id=%s AND role=%s AND (%s OR store_id IS NOT DISTINCT FROM %s) "
                    "ORDER BY id FOR UPDATE",
                    grant,
                )
                changing = [dict(row) for row in cur.fetchall() if row["status"] != "inactive"]
                # An independent target-role grant is not silently merged or overwritten.
                cur.execute(
                    "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                    "AND role=%s AND status<>'inactive' "
                    "AND (%s OR store_id IS NOT DISTINCT FROM %s) FOR UPDATE",
                    (identity.tenant_id, target["user_id"], role, tenant_wide, store_id),
                )
                if cur.fetchone() is not None:
                    raise MemberLifecycleConflict("membership_role_already_granted")
                if previous_role == "owner":
                    cur.execute(
                        "SELECT count(DISTINCT user_id) AS owners FROM tenant_memberships "
                        "WHERE tenant_id=%s AND role='owner' AND status='active' AND user_id<>%s",
                        (identity.tenant_id, target["user_id"]),
                    )
                    remaining = cur.fetchone()
                    if remaining is None or remaining["owners"] == 0:
                        raise MemberLifecycleConflict("last_tenant_owner")
                # Both tenant-wide destination roles remain administrators; a scope
                # conversion that could remove the last admin was rejected above.
                changed_ids = sorted(str(row["id"]) for row in changing)
                cur.execute(
                    "UPDATE tenant_memberships SET role=%s WHERE tenant_id=%s "
                    "AND id=ANY(%s::uuid[])",
                    (role, identity.tenant_id, changed_ids),
                )
                # ``users`` is the single current-claim projection consumed by
                # the user-scope login refresh. Update it only when it still
                # points at this exact grant; another active store grant must
                # not be silently selected by an unrelated role change.
                cur.execute(
                    "UPDATE users SET role=%s, store_id=%s WHERE id::text=%s "
                    "AND tenant_id=%s AND role=%s AND store_id IS NOT DISTINCT FROM %s",
                    (
                        role,
                        store_id,
                        str(target["user_id"]),
                        identity.tenant_id,
                        previous_role,
                        store_id,
                    ),
                )
                claim_projection_updated = cur.rowcount == 1
                try:
                    actor_uuid = str(UUID(identity.actor_id))
                except ValueError:
                    actor_uuid = None
                for previous in sorted(changing, key=lambda row: str(row["id"])):
                    event = {
                        "event": "membership.role_changed",
                        "membership_id": str(previous["id"]),
                        "affected_membership_ids": changed_ids,
                        "actor_id": identity.actor_id,
                        "actor_role": identity.role,
                        "subject_id": str(target["user_id"]),
                        "previous_role": previous_role,
                        "role": role,
                        "scope": "tenant" if tenant_wide else "store",
                        "store_id": str(previous["store_id"]) if previous["store_id"] else None,
                        "previous_status": previous["status"],
                        "status": previous["status"],
                        "reason": body.reason,
                        "claim_projection_updated": claim_projection_updated,
                    }
                    cur.execute(
                        "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
                        "VALUES (%s,%s,%s,'membership.role_changed',%s,clock_timestamp(),%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            actor_uuid,
                            str(previous["id"]),
                            json.dumps(event, ensure_ascii=False, sort_keys=True),
                        ),
                    )
                result.update(changed=True, affected_memberships=len(changing))
                return result

    def list_assignable_members(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[dict[str, Any]]:
        """**이 매장에서 업무를 받을 수 있는 사람** (PLAN_54 C5 Phase 6).

        🔴 명부(`list_members`)와 목적이 다르다. 명부는 *"누가 합류했나"* 를 보여 주고
        인증 `actor_id` 를 **일부러 싣지 않는다.** 그런데 업무 지시(`staff_tasks`)는 바로
        그 값을 `assignee_id` 로 요구하고, 그것을 알려 주는 문이 하나도 없었다.

        🔒 **명부를 넓히지 않고 문을 따로 낸다.** 넓히면 id 가 필요 없는 소비자에게까지
        id 가 간다. 대신 이 문은 명부보다 **좁다** — 매장 하나, 활성 멤버십만.

        🔒 **돌려준 사람은 전원 실제로 지시를 받을 수 있어야 한다.** 어긋나면 화면은 고를
        수 있는데 저장이 403 이고, 폼을 다 채운 뒤에야 나오므로 원인이 안 보인다.
        `test_assignable_members_pg.py` 가 돌려준 **전원**을 실제 지시에 꽂아 고정한다.

        ⚠️ **반대 방향은 주장하지 않는다 — 일부러 좁다.** `_require_active_store_member` 는
        매장의 active 멤버라면 **감사자도** 받아 준다. 그러나 `update_staff_task` 의
        `TASK_UPDATE_ROLES` 에 감사자가 없어서, 감사자에게 준 업무는 **본인이 영원히
        끝낼 수 없다.** 만들 수는 있는데 끝낼 수 없는 일을 고르게 두지 않는다.
        """

        if identity.role not in _ROSTER_READER_ROLES:
            raise PermissionDenied("assigning work requires an owner or manager role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # 🔒 손으로 스코프를 조립하지 않는다 — 처음에 그렇게 썼더니 매장 **실재**
                #    확인이 빠져서, 남의 테넌트 매장 id 를 넣으면 403 이 아니라
                #    `200 {"items": []}` 가 나왔다. 빈 목록은 오류가 아니라 무신호라
                #    화면에는 *"지시할 사람이 없습니다"* 로 보인다.
                require_store_in_scope(cur, identity, store_id)
                cur.execute(
                    "SELECT membership.user_id AS assignee_id, membership.role, "
                    # 🔒 점주는 이름이 없다(초대 수락 경로로 들어오지 않는다). 그 자리에
                    #    역할 배지를 쓰면 선택지에 "ADMIN · 본사" 가 사람 이름처럼 뜬다.
                    #    자기 자신은 화면이 **"나"** 라고 부를 수 있어야 한다 — 명부가
                    #    이미 같은 이유로 같은 판정을 싣는다.
                    "(membership.user_id=%s) AS is_self, "
                    # 🔒 이름은 **초대 수락**이 만든 `staff` 행에서 온다. 점주는 그 경로로
                    #    들어오지 않아 행이 없다 — LEFT JOIN 이라야 자기 자신에게 지시할
                    #    수 있다(INNER 면 점주가 조용히 목록에서 빠진다).
                    "person.name AS name "
                    "FROM tenant_memberships membership "
                    "LEFT JOIN staff person ON person.tenant_id=membership.tenant_id "
                    "AND person.staff_id=membership.user_id "
                    "WHERE membership.tenant_id=%s AND membership.store_id=%s "
                    "AND membership.status='active' "
                    "AND membership.role = ANY(%s) "
                    "ORDER BY membership.created_at, membership.user_id",
                    (identity.actor_id, identity.tenant_id, store_id, sorted(TASK_UPDATE_ROLES)),
                )
                return [
                    {
                        "assignee_id": row["assignee_id"],
                        "name": row["name"],
                        "role": row["role"],
                        "is_self": bool(row["is_self"]),
                    }
                    for row in cur.fetchall()
                ]


def create_control_plane_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresControlPlaneService | None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/control")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request,
            identity_resolver,
            _log,
            "control-plane identity verification unavailable",
        )

    def _configured() -> PostgresControlPlaneService:
        if service is None:
            raise HTTPException(status_code=503, detail="control_plane_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, (MemberLifecycleConflict, ConsentConflict)):
            raise HTTPException(status_code=409, detail=str(exc)) from None
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_control_input") from exc
        if isinstance(exc, (ControlPlaneNotFound, ConsentNotFound)):
            raise HTTPException(status_code=404, detail="control_record_not_found") from exc
        raise exc

    @router.get("/tenant-policy")
    def get_tenant_policy(request: Request) -> dict[str, object]:
        try:
            policy = _configured().get_policy(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "policy": policy}

    @router.put("/tenant-policy")
    def update_tenant_policy(body: TenantPolicyBody, request: Request) -> dict[str, object]:
        try:
            policy = _configured().update_policy(
                _identity(request),
                monthly_model_budget_krw=body.monthly_model_budget_krw,
                max_runs_per_day=body.max_runs_per_day,
                hitl_approval_timeout_ms=body.hitl_approval_timeout_ms,
                allowed_models=body.allowed_models,
                allowed_tools=body.allowed_tools,
                connector_secret_refs=body.connector_secret_refs,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "policy": policy}

    @router.get("/quota-status")
    def quota_status(request: Request) -> dict[str, object]:
        try:
            quota = _configured().quota_status(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "quota": quota}

    @router.get("/consents")
    def list_consents(
        request: Request,
        subject_id: str | None = Query(default=None, alias="subjectId", max_length=200),
    ) -> dict[str, object]:
        try:
            items = _configured().list_consents(_identity(request), subject_id=subject_id)
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/consents/terms")
    def consent_terms(request: Request) -> dict[str, object]:
        try:
            items = _configured().consent_terms(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/consents/history")
    def consent_history(request: Request) -> dict[str, object]:
        try:
            items = _configured().consent_history(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/consents", status_code=201)
    def record_consent(body: ConsentBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().record_consent(
                _identity(request),
                subject_id=body.subject_id,
                purpose=body.purpose,
                channel=body.channel,
                version=body.version,
                status=body.status,
                content_digest=body.content_digest,
                idempotency_key=body.idempotency_key,
                expected_event_id=str(body.expected_event_id) if body.expected_event_id else None,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.post("/consents/{consent_id}/revoke")
    def revoke_consent(
        consent_id: UUID, body: ConsentRevokeBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().revoke_consent(
                _identity(request),
                str(consent_id),
                idempotency_key=body.idempotency_key,
                expected_event_id=str(body.expected_event_id) if body.expected_event_id else None,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "item": item}

    @router.get("/stores")
    def list_stores(request: Request) -> dict[str, object]:
        try:
            items = _configured().list_stores(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/memberships")
    def list_memberships(request: Request) -> dict[str, object]:
        """**내 인가 근거** — 명부가 아니다. 테넌트 명부는 `/members` 가 준다."""

        try:
            items = _configured().list_memberships(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/members")
    def list_members(request: Request) -> dict[str, object]:
        """**구성원 명부** — 합류한 사람 전체(점주·본사는 전 매장, 매니저는 자기 매장)."""

        try:
            items = _configured().list_members(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/members/{membership_id}/end")
    def end_membership(
        membership_id: UUID, body: EndMembershipBody, request: Request
    ) -> dict[str, Any]:
        try:
            return _configured().end_membership(
                _identity(request), str(membership_id), reason=body.reason
            )
        except Exception as exc:
            _translate(exc)

    @router.post("/members/{membership_id}/role")
    def change_member_role(
        membership_id: UUID, body: ChangeMemberRoleBody, request: Request
    ) -> dict[str, Any]:
        try:
            return _configured().change_member_role(
                _identity(request),
                str(membership_id),
                expected_role=body.expected_role,
                role=body.role,
                reason=body.reason,
            )
        except Exception as exc:
            _translate(exc)

    @router.get("/assignable-members")
    def list_assignable_members(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, object]:
        """**업무를 받을 수 있는 사람** — 명부와 달리 인증 id 를 싣는다(그게 이 문의 목적).

        🔒 `/members` 와 헷갈리면 안 된다. 그쪽은 *"누가 합류했나"* 이고 인증 id 가 없다.
           이쪽은 `staff_tasks.assignee_id` 에 그대로 넣을 값을 준다 — 대신 매장 하나로
           좁고, 지시를 낼 수 있는 역할만 읽는다.
        """

        try:
            items = _configured().list_assignable_members(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
