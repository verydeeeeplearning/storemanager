"""PLAN_07 local automation registry and event-to-review-inbox boundary.

This module deliberately does not host schedules, subscribe to an external event
bus, or invoke a capability driver.  It owns only the durable registry and an
authenticated event endpoint that writes a review item.  The pure Phase 2
automation rules remain the source of trigger validation and triage routing.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import asdict
from typing import Any, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.phase2_foundations import (
    fire_automation,
    route_automation_result,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.phase2_foundations import AutomationInboxItem
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ActionRiskTier,
    Automation,
    PolicySnapshotRef,
    RuntimeIdentity,
    TriggerKind,
    TriggerSpec,
)
from src.domain.services.automation import validate_automation
from src.domain.services.capability_catalog import require_capability, risk_tier_exceeds
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import is_tenant_wide
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.executable_digest import current_executable_digest

_log = logging.getLogger("storeos.api.automation")

ConnFactory = Callable[[], Connection]
_ADMIN_ROLES = frozenset({"owner", "hq_admin"})
"""자동화 레지스트리를 다룰 수 있는 역할.

🔒 이 집합이 **테넌트 전역 자동화 생성 권한도 함께** 정한다(`_require_store_scope` 주석
참조). 결정(태환, 2026-08-17 D-I): *"Account Owner 는 컨트롤 가능, 매장단위 매니저는 불가."*
`store_manager` 가 여기 없으므로 그 결정이 성립한다 — 고정 테스트는
`test_automation_registry_api_pg.py` 의 `manager-a → 403` 이다.
"""
_REGISTRY_VERSION = "automation-registry-v1"


class AutomationRegistryNotFound(Exception):
    """No automation is visible in the caller's tenant/store scope."""


class AutomationRegistryConflict(Exception):
    """An event idempotency key was reused with different review content."""


def _validate_catalog_binding(capability: str, risk_tier: ActionRiskTier) -> None:
    definition = require_capability(capability)
    if risk_tier_exceeds(risk_tier, definition.max_risk_tier):
        raise InvalidValue("automation risk exceeds the canonical capability ceiling")


def _required_text(value: str, field: str) -> str:
    if not value.strip():
        raise InvalidValue(f"{field} is required")
    return value


def _json_object(value: object, field: str) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise InvalidValue(f"{field} must be a JSON object") from exc
    if not isinstance(value, dict):
        raise InvalidValue(f"{field} must be a JSON object")
    return dict(value)


def _runtime_from_json(value: object) -> RuntimeIdentity:
    source = _json_object(value, "identity_snapshot")

    def required(field: str) -> str:
        value = source.get(field)
        if not isinstance(value, str) or not value:
            raise InvalidValue(f"automation identity {field} is required")
        return value

    def optional(field: str) -> str | None:
        value = source.get(field)
        if value is not None and not isinstance(value, str):
            raise InvalidValue(f"automation identity {field} must be text or null")
        return value

    auth_type = required("auth_type")
    if auth_type not in {"on_behalf_of", "platform_service_account"}:
        raise InvalidValue("automation identity auth_type is invalid")
    return RuntimeIdentity(
        tenant_id=required("tenant_id"),
        store_id=optional("store_id"),
        actor_id=required("actor_id"),
        actor_role=required("actor_role"),
        session_id=required("session_id"),
        thread_id=required("thread_id"),
        run_id=required("run_id"),
        trace_id=required("trace_id"),
        event_id=required("event_id"),
        idempotency_key=required("idempotency_key"),
        graph_version=required("graph_version"),
        executable_digest=required("executable_digest"),
        prompt_version=required("prompt_version"),
        agent_version=required("agent_version"),
        model_name=optional("model_name"),
        tool_registry_version=required("tool_registry_version"),
        model_policy_version=required("model_policy_version"),
        policy_version=required("policy_version"),
        okf_commit_sha=required("okf_commit_sha"),
        ruleset_version=required("ruleset_version"),
        auth_type=cast(Literal["on_behalf_of", "platform_service_account"], auth_type),
        caller_actor_id=optional("caller_actor_id"),
    )


def _policy_from_json(value: object) -> PolicySnapshotRef:
    source = _json_object(value, "policy_snapshot")
    text_fields = (
        "tenant_id",
        "snapshot_hash",
        "policy_version",
        "tool_registry_version",
        "model_policy_version",
        "tool_policy_version",
        "budget_policy_version",
        "approval_policy_version",
        "data_classification_policy_ref",
        "redaction_policy_ref",
        "trace_policy_ref",
        "delegation_policy_ref",
        "delegation_policy_hash",
        "compiled_authorization_digest",
    )
    if any(not isinstance(source.get(field), str) or not source[field] for field in text_fields):
        raise InvalidValue("automation policy snapshot is incomplete")
    version = source.get("delegation_policy_version")
    epoch = source.get("revocation_epoch")
    if type(version) is not int or version < 1 or type(epoch) is not int or epoch < 0:
        raise InvalidValue("automation delegation snapshot is invalid")
    try:
        return PolicySnapshotRef(
            **{field: source[field] for field in text_fields},
            delegation_policy_version=version,
            revocation_epoch=epoch,
        )
    except ValueError as exc:
        raise InvalidValue("automation delegation snapshot is invalid") from exc


def _automation_from_row(row: dict[str, Any]) -> Automation:
    try:
        trigger_kind = TriggerKind(row["trigger_kind"])
        risk_tier = ActionRiskTier(row["max_action_risk_tier"])
    except ValueError as exc:
        raise InvalidValue("automation registry contains an unsupported enum") from exc
    capability = str(row["capability"])
    _validate_catalog_binding(capability, risk_tier)
    return Automation(
        automation_id=str(row["id"]),
        identity=_runtime_from_json(row["identity_snapshot"]),
        trigger=TriggerSpec(
            trigger_id=str(row["id"]),
            kind=trigger_kind,
            capability=capability,
            cron_expr=row["cron_expr"],
            event_name=row["event_name"],
            goal_ref=None,
            policy_snapshot_ref=_policy_from_json(row["policy_snapshot"]),
        ),
        max_action_risk_tier=risk_tier,
        enabled=bool(row["enabled"]),
    )


def _automation_item(row: dict[str, Any]) -> dict[str, Any]:
    try:
        risk_tier = ActionRiskTier(row["max_action_risk_tier"])
    except ValueError as exc:
        raise InvalidValue("automation registry contains an unsupported risk tier") from exc
    _validate_catalog_binding(str(row["capability"]), risk_tier)
    return {
        "id": str(row["id"]),
        "store_id": str(row["store_id"]) if row["store_id"] is not None else None,
        "capability": row["capability"],
        "trigger_kind": row["trigger_kind"],
        "cron_expr": row["cron_expr"],
        "event_name": row["event_name"],
        "max_action_risk_tier": row["max_action_risk_tier"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _review_run_id(idempotency_key: str) -> str:
    """Create a stable review record key without creating a runtime graph run."""

    digest = hashlib.sha256(idempotency_key.encode()).hexdigest()
    return f"automation-review:{digest}"


def _frozen_snapshots(
    identity: ProductIdentity,
    *,
    automation_id: str,
    store_id: str | None,
    trigger_kind: TriggerKind,
) -> tuple[RuntimeIdentity, PolicySnapshotRef]:
    """Freeze local registry metadata; it is not a capability-runtime invocation."""

    base = f"automation-registry:{automation_id}"
    snapshot_hash = hashlib.sha256(
        f"{identity.tenant_id}:{automation_id}:{_REGISTRY_VERSION}".encode()
    ).hexdigest()
    runtime = RuntimeIdentity(
        tenant_id=identity.tenant_id,
        store_id=store_id,
        actor_id=identity.actor_id,
        actor_role=identity.role,
        session_id=f"{base}:session",
        thread_id=f"{base}:thread",
        run_id=f"{base}:run",
        trace_id=f"{base}:trace",
        event_id=f"{base}:event",
        idempotency_key=f"{base}:registry",
        graph_version=_REGISTRY_VERSION,
        executable_digest=current_executable_digest(),
        prompt_version=_REGISTRY_VERSION,
        agent_version=_REGISTRY_VERSION,
        model_name=None,
        tool_registry_version=_REGISTRY_VERSION,
        model_policy_version=_REGISTRY_VERSION,
        policy_version=_REGISTRY_VERSION,
        okf_commit_sha=_REGISTRY_VERSION,
        ruleset_version=_REGISTRY_VERSION,
        auth_type=(
            "platform_service_account" if trigger_kind is TriggerKind.SCHEDULE else "on_behalf_of"
        ),
        caller_actor_id=identity.actor_id,
    )
    policy = PolicySnapshotRef(
        tenant_id=identity.tenant_id,
        snapshot_hash=snapshot_hash,
        policy_version=_REGISTRY_VERSION,
        tool_registry_version=_REGISTRY_VERSION,
        model_policy_version=_REGISTRY_VERSION,
        tool_policy_version=_REGISTRY_VERSION,
        budget_policy_version=_REGISTRY_VERSION,
        approval_policy_version=_REGISTRY_VERSION,
        data_classification_policy_ref=f"policy:{_REGISTRY_VERSION}:classification",
        redaction_policy_ref=f"policy:{_REGISTRY_VERSION}:redaction",
        trace_policy_ref=f"policy:{_REGISTRY_VERSION}:trace",
        delegation_policy_ref=f"delegation-policy:automation-registry:{automation_id}",
        delegation_policy_version=1,
        delegation_policy_hash=hashlib.sha256(f"{base}:delegation:v1".encode()).hexdigest(),
        compiled_authorization_digest="sha256:"
        + hashlib.sha256(f"{base}:no-action-authority:v1".encode()).hexdigest(),
        revocation_epoch=0,
    )
    return runtime, policy


class PostgresAutomationService:
    """Tenant/store-scoped registry with a review-only event trigger path."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    @staticmethod
    def _active_admin_stores(cur: Any, identity: ProductIdentity) -> frozenset[str]:
        if identity.role not in _ADMIN_ROLES:
            raise PermissionDenied("tenant admin role is required")
        cur.execute(
            "SELECT store_id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        memberships = cur.fetchall()
        if not memberships:
            raise PermissionDenied("active tenant admin membership is required")
        return frozenset(str(row["store_id"]) for row in memberships if row["store_id"] is not None)

    @staticmethod
    def _require_store_scope(
        cur: Any,
        identity: ProductIdentity,
        allowed_stores: frozenset[str],
        store_id: str | None,
    ) -> None:
        if store_id is None:
            # 테넌트 전역 자동화 — 매장 범위 검사를 건너뛴다.
            #
            # 🔒 **여기에 역할 검사가 없는 것은 의도적이다.** 이 지점에 닿으려면 이미
            #    `_active_admin_stores` 의 `_ADMIN_ROLES`(owner·hq_admin)를 통과해야 하므로
            #    남은 역할이 둘뿐이고, 2026-08-17 결정 D-I 로 **점주가 허용되면서 여기서
            #    거부할 대상이 사라졌다**(그 전에는 `!= hq_admin` 이 점주를 막았다).
            #    한때 `_TENANT_AUTOMATION_ROLES` 라는 별도 상수를 두었으나 `_ADMIN_ROLES` 와
            #    값이 같아 **한 번도 raise 할 수 없는 죽은 분기**였고, 그것을 지키려던 테스트는
            #    뮤테이션에서 빨개지지 않아 **공허**했다 — 그래서 지웠다.
            #
            # ⚠️ **`_ADMIN_ROLES` 를 넓히면 이 자리에 검사를 되살려야 한다.** 지금은 "관리
            #    역할" 과 "전역 자동화 생성 권한" 이 한 스위치에 묶여 있다. 매장단위 역할이
            #    `_ADMIN_ROLES` 에 들어오는 순간 전역 자동화까지 조용히 열린다.
            return
        if not is_tenant_wide(identity) and store_id not in allowed_stores:
            raise PermissionDenied("store is outside the active membership scope")
        cur.execute(
            "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
            (identity.tenant_id, store_id),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("store is outside the tenant scope")

    @staticmethod
    def _find_visible(
        cur: Any,
        identity: ProductIdentity,
        allowed_stores: frozenset[str],
        automation_id: str,
        *,
        lock: bool = False,
    ) -> dict[str, Any]:
        suffix = " FOR UPDATE" if lock else ""
        if is_tenant_wide(identity):
            cur.execute(
                "SELECT * FROM automation_registry WHERE tenant_id=%s AND id=%s" + suffix,
                (identity.tenant_id, automation_id),
            )
        else:
            cur.execute(
                "SELECT * FROM automation_registry WHERE tenant_id=%s AND id=%s "
                "AND store_id = ANY(%s::uuid[])" + suffix,
                (identity.tenant_id, automation_id, list(allowed_stores)),
            )
        row = cur.fetchone()
        if row is None:
            raise AutomationRegistryNotFound("automation does not exist")
        return dict(row)

    @staticmethod
    def _validate_shape(
        *,
        trigger_kind: TriggerKind,
        cron_expr: str | None,
        event_name: str | None,
    ) -> None:
        if trigger_kind is TriggerKind.SCHEDULE:
            if cron_expr is None or not cron_expr.strip() or event_name is not None:
                raise InvalidValue("schedule automation requires only cron_expr")
            return
        if trigger_kind is TriggerKind.EVENT:
            if event_name is None or not event_name.strip() or cron_expr is not None:
                raise InvalidValue("event automation requires only event_name")
            return
        raise InvalidValue("goal automation is not supported")

    @staticmethod
    def _persist_inbox(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str | None,
        trigger_event_id: str,
        item: AutomationInboxItem,
    ) -> bool:
        cur.execute(
            "INSERT INTO automation_inbox("
            "id, tenant_id, store_id, automation_id, run_id, trigger_kind, "
            "trigger_event_id, triage_route, summary_ref) "
            "VALUES (%s,%s,%s,%s,%s,'event',%s,%s,%s) "
            "ON CONFLICT DO NOTHING RETURNING *",
            (
                str(uuid4()),
                tenant_id,
                store_id,
                item.automation_id,
                item.run_id,
                trigger_event_id,
                item.route,
                item.summary_ref,
            ),
        )
        stored = cur.fetchone()
        if stored is not None:
            return True
        cur.execute(
            "SELECT * FROM automation_inbox WHERE tenant_id=%s AND automation_id=%s "
            "AND (trigger_event_id=%s OR run_id=%s) FOR SHARE",
            (tenant_id, item.automation_id, trigger_event_id, item.run_id),
        )
        stored = cur.fetchone()
        if stored is None:
            raise AutomationRegistryConflict("event idempotency record was not readable")
        stored_store = str(stored["store_id"]) if stored["store_id"] is not None else None
        if (
            stored_store != store_id
            or stored["trigger_kind"] != TriggerKind.EVENT.value
            or stored["trigger_event_id"] != trigger_event_id
            or stored["triage_route"] != item.route
            or stored["summary_ref"] != item.summary_ref
        ):
            raise AutomationRegistryConflict(
                "automation event idempotency key was reused with different content"
            )
        return False

    def create(
        self,
        identity: ProductIdentity,
        *,
        capability: str,
        trigger_kind: Literal["schedule", "event"],
        cron_expr: str | None,
        event_name: str | None,
        max_action_risk_tier: Literal["R0", "R1", "R2", "R3", "R4"],
        store_id: str | None,
    ) -> dict[str, Any]:
        _required_text(capability, "capability")
        try:
            kind = TriggerKind(trigger_kind)
            risk_tier = ActionRiskTier(max_action_risk_tier)
        except ValueError as exc:
            raise InvalidValue("unsupported automation enum") from exc
        _validate_catalog_binding(capability, risk_tier)
        self._validate_shape(
            trigger_kind=kind,
            cron_expr=cron_expr,
            event_name=event_name,
        )
        automation_id = str(uuid4())
        runtime, policy = _frozen_snapshots(
            identity,
            automation_id=automation_id,
            store_id=store_id,
            trigger_kind=kind,
        )
        automation = Automation(
            automation_id=automation_id,
            identity=runtime,
            trigger=TriggerSpec(
                trigger_id=automation_id,
                kind=kind,
                capability=capability,
                cron_expr=cron_expr,
                event_name=event_name,
                goal_ref=None,
                policy_snapshot_ref=policy,
            ),
            max_action_risk_tier=risk_tier,
        )
        validate_automation(automation)
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                allowed_stores = self._active_admin_stores(cur, identity)
                self._require_store_scope(cur, identity, allowed_stores, store_id)
                cur.execute(
                    "INSERT INTO automation_registry("
                    "id, tenant_id, store_id, capability, trigger_kind, cron_expr, event_name, "
                    "max_action_risk_tier, identity_snapshot, policy_snapshot, "
                    "created_by, updated_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                    (
                        automation_id,
                        identity.tenant_id,
                        store_id,
                        capability,
                        kind.value,
                        cron_expr,
                        event_name,
                        risk_tier.value,
                        Jsonb(asdict(runtime)),
                        Jsonb(asdict(policy)),
                        identity.actor_id,
                        identity.actor_id,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return _automation_item(dict(row))

    def list(self, identity: ProductIdentity) -> list[dict[str, Any]]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                allowed_stores = self._active_admin_stores(cur, identity)
                if is_tenant_wide(identity):
                    cur.execute(
                        "SELECT * FROM automation_registry WHERE tenant_id=%s "
                        "ORDER BY created_at DESC, id DESC",
                        (identity.tenant_id,),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM automation_registry WHERE tenant_id=%s "
                        "AND store_id = ANY(%s::uuid[]) ORDER BY created_at DESC, id DESC",
                        (identity.tenant_id, list(allowed_stores)),
                    )
                return [_automation_item(dict(row)) for row in cur.fetchall()]

    def set_enabled(
        self, identity: ProductIdentity, *, automation_id: str, enabled: bool
    ) -> dict[str, Any]:
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                allowed_stores = self._active_admin_stores(cur, identity)
                self._find_visible(cur, identity, allowed_stores, automation_id, lock=True)
                cur.execute(
                    "UPDATE automation_registry SET enabled=%s, updated_by=%s, updated_at=now() "
                    "WHERE tenant_id=%s AND id=%s RETURNING *",
                    (enabled, identity.actor_id, identity.tenant_id, automation_id),
                )
                row = cur.fetchone()
                assert row is not None
                return _automation_item(dict(row))

    def trigger_event(
        self,
        identity: ProductIdentity,
        *,
        automation_id: str,
        event_id: str,
        summary_ref: str,
    ) -> tuple[str, bool]:
        _required_text(event_id, "event_id")
        _required_text(summary_ref, "summary_ref")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                allowed_stores = self._active_admin_stores(cur, identity)
                row = self._find_visible(cur, identity, allowed_stores, automation_id, lock=True)
                automation = _automation_from_row(row)
                request = fire_automation(
                    tenant_id=identity.tenant_id,
                    automation=automation,
                    trigger_kind=TriggerKind.EVENT,
                    trigger_event_id=event_id,
                    event_name=automation.trigger.event_name,
                    # A deterministic review key satisfies the pure contract without
                    # enqueuing a LangGraph run or dispatching any side effect.
                    create_run=lambda _automation, idempotency_key: _review_run_id(idempotency_key),
                )

                def persist_if_absent(item: AutomationInboxItem) -> bool:
                    return self._persist_inbox(
                        cur,
                        tenant_id=identity.tenant_id,
                        store_id=(str(row["store_id"]) if row["store_id"] is not None else None),
                        trigger_event_id=event_id,
                        item=item,
                    )

                # This local boundary has no trusted judge or executor.  A false
                # judge result guarantees review/approval rather than auto execution.
                routed = route_automation_result(
                    tenant_id=identity.tenant_id,
                    automation=automation,
                    run_id=request.run_id,
                    summary_ref=summary_ref,
                    judge_passed=False,
                    persist_if_absent=persist_if_absent,
                )
                if routed.route == "auto_execute":
                    raise PermissionDenied("automation execution is not enabled")
                return routed.route, routed.duplicate


class _ApiBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class AutomationCreateBody(_ApiBody):
    capability: str = Field(min_length=1, max_length=200)
    trigger_kind: Literal["schedule", "event"] = Field(alias="triggerKind")
    cron_expr: str | None = Field(default=None, alias="cronExpr", max_length=200)
    event_name: str | None = Field(default=None, alias="eventName", max_length=200)
    max_action_risk_tier: Literal["R0", "R1", "R2", "R3", "R4"] = Field(alias="maxActionRiskTier")
    store_id: UUID | None = Field(default=None, alias="storeId")


class AutomationEventBody(_ApiBody):
    event_id: str = Field(alias="eventId", min_length=1, max_length=300)
    summary_ref: str = Field(alias="summaryRef", min_length=1, max_length=500)


def create_automation_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresAutomationService | None,
) -> APIRouter:
    """Expose registry CRUD and only the review-only event trigger endpoint."""

    router = APIRouter(prefix="/v1/automations")

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "automation identity verification unavailable"
        )

    def _configured() -> PostgresAutomationService:
        if service is None:
            raise HTTPException(status_code=503, detail="automation_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_automation_input") from exc
        if isinstance(exc, AutomationRegistryNotFound):
            raise HTTPException(status_code=404, detail="automation_not_found") from exc
        if isinstance(exc, AutomationRegistryConflict):
            raise HTTPException(status_code=409, detail="automation_idempotency_conflict") from exc
        raise exc

    @router.post("", status_code=201)
    def create(body: AutomationCreateBody, request: Request) -> dict[str, object]:
        try:
            item = _configured().create(
                _identity(request),
                capability=body.capability,
                trigger_kind=body.trigger_kind,
                cron_expr=body.cron_expr,
                event_name=body.event_name,
                max_action_risk_tier=body.max_action_risk_tier,
                store_id=str(body.store_id) if body.store_id is not None else None,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("")
    def list_automations(request: Request) -> dict[str, object]:
        try:
            items = _configured().list(_identity(request))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/{automation_id}/enable")
    def enable(automation_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().set_enabled(
                _identity(request), automation_id=str(automation_id), enabled=True
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "enabled", "item": item}

    @router.post("/{automation_id}/disable")
    def disable(automation_id: UUID, request: Request) -> dict[str, object]:
        try:
            item = _configured().set_enabled(
                _identity(request), automation_id=str(automation_id), enabled=False
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "disabled", "item": item}

    @router.post("/{automation_id}/events")
    def trigger_event(
        automation_id: UUID,
        body: AutomationEventBody,
        request: Request,
        response: Response,
    ) -> dict[str, object]:
        try:
            route, duplicate = _configured().trigger_event(
                _identity(request),
                automation_id=str(automation_id),
                event_id=body.event_id,
                summary_ref=body.summary_ref,
            )
        except Exception as exc:
            _translate(exc)
        response.status_code = 200 if duplicate else 202
        return {
            "status": "duplicate" if duplicate else "queued",
            "route": route,
            "duplicate": duplicate,
            "external_effect": False,
            "execution_performed": False,
        }

    return router
