"""매니저의 매장 기본 문맥: 현재 권한으로 실제 원천을 읽고 필요한 정보만 제공합니다."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, cast

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity, ProductRole
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.domain.services.korea_time import kst_date
from src.domain.services.observability import REDACTED_SPAN
from src.domain.services.safe_model_data import sanitize_model_text
from src.domain.value_objects.identifiers import StoreId
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.persistence.tenant_scope import GucTenantScope


def _text(value: Any) -> str:
    try:
        return mask_identity_in_model_text(sanitize_model_text(str(value or ""), max_bytes=512))
    except ValueError:
        return REDACTED_SPAN


def _staff_name(value: Any, alias: str) -> str:
    text = _text(value).strip()
    if not text or text == REDACTED_SPAN:
        return alias
    return text[0] + "*" * max(len(text) - 1, 1)


def _hours(row: Mapping[str, Any] | None) -> list[str]:
    if row is None:
        return []
    content = row["value"].get("content")
    if not isinstance(content, str):
        return []
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return []
    attributes = payload.get("attributes", {}) if isinstance(payload, dict) else {}
    if not isinstance(attributes, dict):
        return []
    raw = attributes.get("영업시간") or attributes.get("opening_hours")
    if not isinstance(raw, str) or not raw.strip():
        return []
    text = _text(raw)
    return [text] if text != REDACTED_SPAN else []


class PostgresManagerAgentProfile:
    def __init__(self, conn_factory: Callable[[], Any], *, access: ConversationAccess) -> None:
        self._connect, self._access = conn_factory, access

    def load(self, store_id: StoreId) -> Mapping[str, Any]:
        access = self._access
        if (
            access.role not in {"owner", "hq_admin", "store_manager"}
            or store_id.value not in access.authorized_store_ids
        ):
            raise PermissionDenied("manager profile requires current verified store authority")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, access, store_id.value)
                identity = ProductIdentity(
                    access.tenant_id,
                    access.actor_id,
                    cast(ProductRole, access.role),
                    store_id.value,
                )
                costs, _ = PostgresFinanceService._read_inputs(
                    cur, identity, store_id.value, kst_date(datetime.now(UTC))
                )
                cur.execute(
                    "SELECT s.id::text,s.name,s.role FROM staff s "
                    "WHERE s.tenant_id=%s AND s.employment_status='employed' "
                    "AND EXISTS(SELECT 1 FROM tenant_memberships m WHERE m.tenant_id=s.tenant_id "
                    "AND m.user_id=s.staff_id AND m.store_id=%s AND m.role='staff' "
                    "AND m.status='active') ORDER BY s.id",
                    (access.tenant_id, store_id.value),
                )
                staff = [
                    {
                        "alias": f"직원 {index}",
                        "display_name": _staff_name(row["name"], f"직원 {index}"),
                        "role": _text(row["role"]),
                    }
                    for index, row in enumerate(cur.fetchall(), 1)
                ]
                cur.execute(
                    "SELECT 'pos' AS kind,provider,status FROM pos_connections "
                    "WHERE tenant_id=%s AND store_id=%s AND status='active' UNION ALL "
                    "SELECT 'reviews' AS kind,platform AS provider,status FROM review_connections "
                    "WHERE tenant_id=%s AND store_id=%s AND status='active' AND consent_granted "
                    "ORDER BY kind,provider",
                    (access.tenant_id, store_id.value, access.tenant_id, store_id.value),
                )
                sources = [
                    {
                        "kind": _text(row["kind"]),
                        "provider": _text(row["provider"]),
                        "status": _text(row["status"]),
                    }
                    for row in cur.fetchall()
                ]
                cur.execute(
                    "SELECT value FROM agent_store WHERE tenant_id=%s AND namespace=%s "
                    "AND key='/profile/store.json'",
                    (access.tenant_id, ["store", store_id.value]),
                )
                hours = _hours(cur.fetchone())
        menu = [{"menu_key": _text(row["menu_id"]), "name": _text(row["name"])} for row in costs]
        prices = [
            {"menu_key": _text(row["menu_id"]), "sell_price_krw": row["sell_price_krw"]}
            for row in costs
            if row["priced"] and row["sell_price_krw"] is not None
        ]
        values = {
            "menu": menu,
            "prices": prices,
            "opening_hours": hours,
            "staff": staff,
            "sources": sources,
        }
        return {
            **values,
            "availability": {
                key: "available" if value else "unknown" for key, value in values.items()
            },
            "provenance": {
                "menu": "menu_costs",
                "prices": "menu_costs",
                "opening_hours": "agent_store:/profile/store.json" if hours else None,
                "staff": "staff+tenant_memberships",
                "sources": "pos_connections+review_connections",
            },
        }
