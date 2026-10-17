"""접수된 목표 snapshot과 기각 기록을 읽는 공유 디코더. native 경로가 소유한다.

native 모듈 10개 이상이 `decode_accepted_snapshot`을 쓴다. 옛 단계 접수 저장소는 이 함수를
다시 내보낼 뿐이며, 이 모듈은 옛 단계 모듈을 import하지 않는다(harness 센서가 확인한다).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.domain.entities.manager_intent_acceptance import (
    ManagerAcceptedIntentSnapshot,
    ManagerAgentAcceptedIntentSnapshot,
    ManagerIntentDismissal,
)
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.infrastructure.persistence.manager_intent_codecs import decode_intent_payload


def decode_accepted_snapshot(raw: dict[str, Any]) -> ManagerAcceptedIntentSnapshot:
    p = dict(raw)
    p["scope"] = ManagerWorkScope(**p["scope"])
    p["reviewed_payload"] = decode_intent_payload(p["reviewed_payload"])
    for field in ("accepted_at", "expires_at"):
        p[field] = datetime.fromisoformat(p[field])
    if "goal_id" in p or (
        p.get("initial_decision_id") is None
        and p["reviewed_payload"].policy.policy_ref == "manager-internal-v1"
    ):
        return ManagerAgentAcceptedIntentSnapshot(**p)
    return ManagerAcceptedIntentSnapshot(**p)


def decode_intent_dismissal(row: dict[str, Any]) -> ManagerIntentDismissal:
    return ManagerIntentDismissal(
        dismissal_id=str(row["dismissal_id"]),
        tenant_id=str(row["tenant_id"]),
        actor_id=str(row["owner_actor_id"]),
        intent_id=str(row["intent_id"]),
        draft_version=row["draft_version"],
        idempotency_key=row["idempotency_key"],
        request_hash=row["request_hash"],
        dismissed_at=row["dismissed_at"],
    )
