"""Current store entitlement checks inside an already authorized request transaction."""

from typing import Any

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.domain.services.feature_gate import GateDecision, evaluate_store_feature_access


def store_feature_decision(
    cur: Any, identity: ProductIdentity, store_id: str, *, feature: str
) -> GateDecision:
    """Reuse the request cursor/RLS and leave RBAC to the calling surface.

    Billing is SELECT-only for the app role. This reads current committed eligibility;
    cancellation/charge serialization belongs to BIL-02. No paid-through date or plan
    tier is inferred from display-only billing fields.
    """
    cur.execute(
        "SELECT s.onboarding_state, b.state AS billing_state FROM stores s "
        "LEFT JOIN billing_subscriptions b ON b.tenant_id=s.tenant_id "
        "WHERE s.tenant_id=%s AND s.id=%s",
        (identity.tenant_id, store_id),
    )
    row = cur.fetchone()
    if row is None:
        return GateDecision(False, "store_not_in_tenant")
    return evaluate_store_feature_access(
        feature=feature,
        store_onboarding_state=row["onboarding_state"],
        billing_state=row["billing_state"] or "",
    )


def require_store_feature(
    cur: Any, identity: ProductIdentity, store_id: str, *, feature: str
) -> None:
    """Reject an explicit target; incidental comparisons may filter by the same decision."""
    decision = store_feature_decision(cur, identity, store_id, feature=feature)
    if not decision.allowed:
        raise PermissionDenied(decision.reason)
