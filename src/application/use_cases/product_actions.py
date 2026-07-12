"""웹·모바일 product surface action을 외부 실행 전 staging으로 정규화한다."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import Row

ProductRole = Literal["owner", "hq_admin", "store_manager", "staff", "auditor"]
ProductActionStatus = Literal["accepted", "proposal_pending", "approved", "rejected"]


@dataclass(frozen=True)
class ProductIdentity:
    tenant_id: str
    actor_id: str
    role: ProductRole
    store_id: str | None = None


@dataclass(frozen=True)
class ProductAction:
    surface: str
    action: str
    idempotency_key: str


@dataclass(frozen=True)
class StagedProductAction:
    surface: str
    action: str
    risk_tier: Literal["R0", "R1", "R2", "R3", "R4"]
    status: ProductActionStatus
    record: Row


_STAFF_SURFACES = frozenset({"consent", "staff", "inquiries"})
_OWNER_SURFACES = frozenset(
    {
        "owner",
        "approvals",
        "onboarding",
        "schedule",
        "labor",
        "margin",
        "grants",
        "reviews",
        "social",
        "campaigns",
        "monitoring",
        "forecast",
        "location",
        "orders",
        "franchise",
        "tax",
        "reports",
    }
)
_HQ_SURFACES = frozenset({"hq", "ops"})
_RISK_BY_SURFACE: dict[str, Literal["R0", "R1", "R2", "R3", "R4"]] = {
    "consent": "R1",
    "staff": "R1",
    "inquiries": "R1",
    "owner": "R1",
    "hq": "R1",
    "margin": "R1",
    "monitoring": "R1",
    "forecast": "R1",
    "location": "R1",
    "grants": "R2",
    "schedule": "R2",
    "labor": "R2",
    "reviews": "R2",
    "social": "R2",
    "franchise": "R2",
    "tax": "R2",
    "reports": "R2",
    "onboarding": "R2",
    "approvals": "R3",
    "campaigns": "R3",
    "orders": "R3",
    "ops": "R3",
}
_FORBIDDEN_EXTERNAL_EFFECTS = ("자동 제출", "세금 신고", "지원금 제출", "계약 체결")


def _authorize(identity: ProductIdentity, surface: str) -> None:
    allowed: set[str] = set()
    if identity.role == "staff":
        allowed.update(_STAFF_SURFACES)
    if identity.role in {"owner", "store_manager", "hq_admin"}:
        allowed.update(_STAFF_SURFACES)
        allowed.update(_OWNER_SURFACES)
    if identity.role == "hq_admin":
        allowed.update(_HQ_SURFACES)
    if surface not in allowed:
        raise PermissionDenied(f"role={identity.role!r} cannot access surface={surface!r}")


def stage_product_action(
    *,
    identity: ProductIdentity,
    action: ProductAction,
    persist: Callable[[Row], Row],
) -> StagedProductAction:
    if not identity.tenant_id or not identity.actor_id:
        raise InvalidValue("verified tenant_id and actor_id are required")
    if action.surface not in _RISK_BY_SURFACE or not action.action.strip():
        raise InvalidValue("unknown product surface or empty action")
    if not action.idempotency_key.strip() or len(action.idempotency_key) > 200:
        raise InvalidValue("bounded idempotency_key is required")
    if any(term in action.action for term in _FORBIDDEN_EXTERNAL_EFFECTS):
        raise PermissionDenied("법률·신고·제출·계약 외부효과는 product action으로 실행할 수 없다")
    _authorize(identity, action.surface)
    risk = _RISK_BY_SURFACE[action.surface]
    # Product surfaces never execute a tool or side effect. R2+ proposals require a reviewer;
    # low-risk proposals are accepted as non-effectful records and stay out of the Inbox.
    status: ProductActionStatus = (
        "proposal_pending" if risk in {"R2", "R3", "R4"} else "accepted"
    )
    record = persist(
        {
            "tenant_id": identity.tenant_id,
            "actor_id": identity.actor_id,
            "store_id": identity.store_id,
            "surface": action.surface,
            "action": action.action,
            "idempotency_key": action.idempotency_key,
            "risk_tier": risk,
            "status": status,
        }
    )
    if record.get("status") in {"approved", "rejected"}:
        status = record["status"]
    return StagedProductAction(action.surface, action.action, risk, status, record)
