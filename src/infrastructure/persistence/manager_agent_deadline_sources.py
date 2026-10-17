"""Same-transaction D03 source receipt: one original alert key, no invented consent."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from src.application.use_cases.notify_deadline import DeadlineAlert
from src.domain.entities.source_event_receipt import GRANT_DEADLINE_SOURCE, source_payload_hash
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.source_event_receipts import insert_source_receipt
from src.infrastructure.persistence.wakeup_claim_repository import db_now


def deadline_receipt_payload(row: Any) -> dict[str, object]:
    return {
        "grant_id": str(row["grant_id"]),
        "alert_date": row["alert_date"].isoformat(),
        "deadline": row["deadline"].isoformat(),
        "days_left": row["days_left"],
        "eligibility": row["eligibility"],
    }


class PostgresManagerAgentDeadlineSources:
    """Inject into the plain alert writer only when the autonomous manager is enabled."""

    def __init__(self, *, retention_policy_ref: str, retention_seconds: int) -> None:
        if (
            not retention_policy_ref.strip()
            or type(retention_seconds) is not int
            or not 3600 <= retention_seconds <= 31_536_000
        ):
            raise InvalidValue("deadline operational source requires bounded retention")
        self._retention_policy_ref, self._retention_seconds = (
            retention_policy_ref,
            retention_seconds,
        )

    def publish_in_transaction(self, cur: Any, tenant_id: str, alert: DeadlineAlert) -> str:
        source_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:deadline-source:{tenant_id}:"
                f"{alert.store_id}:{alert.grant_id}:{alert.alert_date.isoformat()}",
            )
        )
        row = {
            "grant_id": alert.grant_id,
            "alert_date": alert.alert_date,
            "deadline": alert.apply_end,
            "days_left": alert.days_left,
            "eligibility": alert.eligibility,
        }
        payload = deadline_receipt_payload(row)
        now = db_now(cur)
        cur.execute(
            "INSERT INTO agent_manager_deadline_sources(tenant_id,source_id,store_id,grant_id,"
            "alert_date,deadline,days_left,eligibility,payload_hash,created_at,"
            "expires_at,retention_policy_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING "
            "RETURNING source_id",
            (
                tenant_id,
                source_id,
                alert.store_id,
                alert.grant_id,
                alert.alert_date,
                alert.apply_end,
                alert.days_left,
                alert.eligibility,
                source_payload_hash(payload),
                now,
                now + timedelta(seconds=self._retention_seconds),
                self._retention_policy_ref,
            ),
        )
        if cur.fetchone() is not None:
            insert_source_receipt(
                cur,
                tenant_id=tenant_id,
                store_id=alert.store_id,
                source=GRANT_DEADLINE_SOURCE,
                source_row_id=source_id,
                business_date=alert.alert_date,
                actor_ref="grant-deadline-sweep",
                payload=payload,
            )
        return source_id
