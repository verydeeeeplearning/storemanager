"""원천 사건 영수증 inbox(claim·상태 기록·원천 행 대조). native 경로가 소유한다.

native 소비 경로(`PostgresSourceReceiptInbox`)와 원천 대조(`source_mismatch_in_transaction`)를
쓰는 모듈이 많다. 이 모듈은 지워진 옛 단계 모듈을 import하지 않는다(harness 센서가 확인한다).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from src.domain.entities.source_event_receipt import (
    GRANT_DEADLINE_SOURCE,
    MANAGER_COMPLETION_CONFIRMATION_SOURCE,
    MENU_COSTS_SOURCE,
    SALES_SOURCE,
    SCHEDULE_VACANCY_SOURCE,
    SourceEventReceipt,
    SourceReceiptStatus,
    claim_receipt,
    complete_receipt,
    defer_receipt,
    quarantine_receipt,
    source_payload_hash,
)
from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict
from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction
from src.infrastructure.persistence.source_event_receipts import (
    confirmation_receipt_payload,
    menu_cost_receipt_payload,
    sales_receipt_payload,
    vacancy_reply_receipt_payload,
)
from src.infrastructure.persistence.wakeup_claim_repository import db_now

ConnFactory = Callable[[], Any]

_RECEIPT_COLUMNS = (
    "tenant_id,receipt_id,store_id,source,source_row_id,business_date,actor_ref,payload_hash,"
    "status,claim_generation,attempts,lease_owner,lease_until,available_at,outcome,error_code,"
    "created_at"
)


def decode_source_receipt(row: dict[str, Any]) -> SourceEventReceipt:
    return SourceEventReceipt(
        tenant_id=str(row["tenant_id"]),
        receipt_id=str(row["receipt_id"]),
        store_id=str(row["store_id"]),
        source=row["source"],
        source_row_id=str(row["source_row_id"]),
        business_date=row["business_date"],
        actor_ref=row["actor_ref"],
        payload_hash=row["payload_hash"],
        status=SourceReceiptStatus(row["status"]),
        claim_generation=row["claim_generation"],
        attempts=row["attempts"],
        lease_owner=row["lease_owner"],
        lease_until=row["lease_until"],
        available_at=row["available_at"],
        outcome=row["outcome"],
        error_code=row["error_code"],
        created_at=row["created_at"],
    )


def write_source_receipt(
    cur: Any, receipt: SourceEventReceipt, current: SourceEventReceipt
) -> None:
    """도메인이 만든 다음 상태를 기록한다. 읽은 뒤 다른 worker 가 바꿨으면 충돌이다."""

    cur.execute(
        "UPDATE agent_source_event_receipts SET status=%s,claim_generation=%s,attempts=%s,"
        "lease_owner=%s,lease_until=%s,available_at=%s,outcome=%s,error_code=%s,"
        "updated_at=greatest(updated_at,clock_timestamp()) "
        "WHERE tenant_id=%s AND receipt_id=%s AND status=%s AND claim_generation=%s",
        (
            receipt.status.value,
            receipt.claim_generation,
            receipt.attempts,
            receipt.lease_owner,
            receipt.lease_until,
            receipt.available_at,
            receipt.outcome,
            receipt.error_code,
            receipt.tenant_id,
            receipt.receipt_id,
            current.status.value,
            current.claim_generation,
        ),
    )
    if cur.rowcount != 1:
        raise ManagerCaseConflict("the source receipt changed concurrently")


def source_mismatch_in_transaction(
    cur: Any, receipt: SourceEventReceipt, *, finalize_run_id: str | None = None
) -> str | None:
    if receipt.source == MENU_COSTS_SOURCE:
        cur.execute(
            "SELECT store_id::text AS store_id,menu_id,name,unit_cost_krw,sell_price_krw,"
            "effective_from FROM menu_costs WHERE tenant_id=%s AND id=%s",
            (receipt.tenant_id, receipt.source_row_id),
        )
        row = cur.fetchone()
        if row is None:
            return "source_row_missing"
        payload = menu_cost_receipt_payload(
            menu_id=row["menu_id"],
            name=row["name"],
            unit_cost_krw=row["unit_cost_krw"],
            sell_price_krw=row["sell_price_krw"],
            effective_from=row["effective_from"],
        )
        day = row["effective_from"]
    elif receipt.source == SALES_SOURCE:
        cur.execute(
            "SELECT store_id::text AS store_id,menu_id,units_sold,business_date "
            "FROM sales WHERE tenant_id=%s AND id=%s",
            (receipt.tenant_id, receipt.source_row_id),
        )
        row = cur.fetchone()
        if row is None:
            return "source_row_missing"
        payload = sales_receipt_payload(
            menu_id=row["menu_id"],
            units_sold=row["units_sold"],
            business_date=row["business_date"],
        )
        day = row["business_date"]
    elif receipt.source == SCHEDULE_VACANCY_SOURCE:
        cur.execute(
            "SELECT a.store_id::text AS store_id,a.vacancy_id::text AS vacancy_id,"
            "a.artifact_kind,a.payload,a.actor_id,a.actor_role,a.subject_staff_id,"
            "v.store_id::text AS vacancy_store_id,"
            "v.shift_start_at "
            "FROM schedule_vacancy_artifacts a JOIN schedule_vacancies v "
            "ON v.tenant_id=a.tenant_id AND v.id=a.vacancy_id "
            "WHERE a.tenant_id=%s AND a.id=%s",
            (receipt.tenant_id, receipt.source_row_id),
        )
        row = cur.fetchone()
        if row is None:
            return "source_row_missing"
        if row["store_id"] != row["vacancy_store_id"]:
            return "source_scope_mismatch"
        if (
            row["actor_role"] != "staff"
            or row["actor_id"] != row["subject_staff_id"]
            or row["subject_staff_id"] != receipt.actor_ref
        ):
            return "source_actor_mismatch"
        try:
            payload = vacancy_reply_receipt_payload(
                vacancy_id=row["vacancy_id"],
                artifact_kind=row["artifact_kind"],
                payload=row["payload"],
            )
        except (InvalidValue, TypeError, ValueError):
            return "source_payload_invalid"
        day = row["shift_start_at"].astimezone(KST).date()
    elif receipt.source == MANAGER_COMPLETION_CONFIRMATION_SOURCE:
        cur.execute(
            "SELECT proof.*,proof.store_id::text AS store_id "
            "FROM app.manager_completion_confirmation_source(%s,%s,%s) proof",
            (receipt.tenant_id, receipt.source_row_id, finalize_run_id),
        )
        row = cur.fetchone()
        if row is None:
            return "source_row_missing"
        if receipt.actor_ref != str(row["actor_id"]):
            return "source_actor_mismatch"
        payload, day = confirmation_receipt_payload(row), row["business_date"]
    elif receipt.source == GRANT_DEADLINE_SOURCE:
        from src.infrastructure.persistence.manager_agent_deadline_sources import (
            deadline_receipt_payload,
        )

        cur.execute(
            "SELECT d.*,d.store_id::text AS store_id FROM agent_manager_deadline_sources d "
            "JOIN grant_deadline_alerts a ON a.tenant_id=d.tenant_id AND a.store_id=d.store_id "
            "AND a.grant_id=d.grant_id AND a.alert_date=d.alert_date "
            "WHERE d.tenant_id=%s AND d.source_id=%s AND d.expires_at>clock_timestamp()",
            (receipt.tenant_id, receipt.source_row_id),
        )
        row = cur.fetchone()
        if row is None:
            return "source_row_missing"
        if receipt.actor_ref != "grant-deadline-sweep":
            return "source_actor_mismatch"
        payload, day = deadline_receipt_payload(row), row["alert_date"]
    else:
        return "unsupported_source"
    if row["store_id"] != receipt.store_id or day != receipt.business_date:
        return "source_scope_mismatch"
    if source_payload_hash(payload) != receipt.payload_hash:
        return "payload_hash_mismatch"
    return None


class PostgresSourceReceiptInbox:
    """`SourceReceiptInboxPort`: 영수증 claim 과 상태 기록, 원천 행 대조."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[SourceEventReceipt]:
        """due 인 영수증을 오래된 순서로 잠그고 claim 한다. 잠긴 행은 건너뛴다."""

        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        with tenant_transaction(self._connect, tenant_id) as cur:
            now = db_now(cur)
            cur.execute(
                f"SELECT {_RECEIPT_COLUMNS} FROM agent_source_event_receipts "
                "WHERE tenant_id=%s AND ((status='pending' AND available_at<=%s) "
                "OR (status='processing' AND lease_until<=%s)) "
                "ORDER BY available_at,receipt_id LIMIT %s FOR UPDATE SKIP LOCKED",
                (tenant_id, now, now, limit),
            )
            claimed: list[SourceEventReceipt] = []
            for current in [decode_source_receipt(row) for row in cur.fetchall()]:
                receipt = claim_receipt(
                    current,
                    owner=owner,
                    now=now,
                    lease_seconds=lease_seconds,
                    max_attempts=max_attempts,
                )
                write_source_receipt(cur, receipt, current)
                claimed.append(receipt)
            return claimed

    def source_mismatch(self, receipt: SourceEventReceipt) -> str | None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            return source_mismatch_in_transaction(cur, receipt)

    def complete(self, receipt: SourceEventReceipt, *, owner: str, outcome: str) -> None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            current = self._lock(cur, receipt)
            done = complete_receipt(
                current,
                owner=owner,
                generation=receipt.claim_generation,
                now=db_now(cur),
                outcome=outcome,
            )
            write_source_receipt(cur, done, current)

    def defer(
        self, receipt: SourceEventReceipt, *, owner: str, retry_seconds: int, reason_code: str
    ) -> None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            current = self._lock(cur, receipt)
            waiting = defer_receipt(
                current,
                owner=owner,
                generation=receipt.claim_generation,
                now=db_now(cur),
                retry_after=timedelta(seconds=retry_seconds),
                reason_code=reason_code,
            )
            write_source_receipt(cur, waiting, current)

    def quarantine(self, receipt: SourceEventReceipt, *, error_code: str) -> None:
        with tenant_transaction(self._connect, receipt.tenant_id) as cur:
            current = self._lock(cur, receipt)
            if current.claim_generation != receipt.claim_generation:
                raise ManagerCaseConflict("another worker took the source receipt")
            write_source_receipt(cur, quarantine_receipt(current, error_code=error_code), current)

    @staticmethod
    def _lock(cur: Any, receipt: SourceEventReceipt) -> SourceEventReceipt:
        cur.execute(
            f"SELECT {_RECEIPT_COLUMNS} FROM agent_source_event_receipts "
            "WHERE tenant_id=%s AND receipt_id=%s FOR UPDATE",
            (receipt.tenant_id, receipt.receipt_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerCaseConflict("the source receipt is not visible")
        return decode_source_receipt(row)
