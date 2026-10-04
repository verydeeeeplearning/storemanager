"""PLAN68 K07 원천 수신 영수증 기록: finance 저장 트랜잭션 안에서 영수증 1행을 남긴다.

판정 필드는 저장 시점과 inbox 처리 시점이 같은 함수로 정규화한다. 따라서 inbox 는 현재 원천
행에서 같은 hash 를 다시 계산해, 영수증과 원천이 어긋났는지 확인할 수 있다.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any
from uuid import uuid4

from src.domain.entities.source_event_receipt import (
    is_supported_receipt_source,
    source_payload_hash,
)
from src.domain.errors import InvalidValue


def menu_cost_receipt_payload(
    *,
    menu_id: str,
    name: str,
    unit_cost_krw: int,
    sell_price_krw: int | None,
    effective_from: date,
) -> dict[str, object]:
    return {
        "menu_id": str(menu_id),
        "name": str(name),
        "unit_cost_krw": int(unit_cost_krw),
        "sell_price_krw": None if sell_price_krw is None else int(sell_price_krw),
        "effective_from": effective_from.isoformat(),
    }


def sales_receipt_payload(
    *, menu_id: str, units_sold: int, business_date: date
) -> dict[str, object]:
    return {
        "menu_id": str(menu_id),
        "units_sold": int(units_sold),
        "business_date": business_date.isoformat(),
    }


def insert_source_receipt(
    cur: Any,
    *,
    tenant_id: str,
    store_id: str,
    source: str,
    source_row_id: str,
    business_date: date,
    actor_ref: str,
    payload: Mapping[str, object],
) -> str:
    """호출자 트랜잭션에 영수증을 추가한다. 독립 commit 은 하지 않는다.

    🔒 시각은 DB statement 시각이다. 앱 시계가 고정된 시험이나 시계가 어긋난 서버에서도
       inbox 의 due 판정(clock_timestamp)과 같은 기준을 쓴다.
    """

    if not is_supported_receipt_source(source):
        raise InvalidValue("this source does not publish manager receipts")
    receipt_id = str(uuid4())
    cur.execute(
        "INSERT INTO agent_source_event_receipts("
        "tenant_id,receipt_id,store_id,source,source_row_id,business_date,actor_ref,"
        "payload_hash,status,claim_generation,attempts,available_at,created_at,updated_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',0,0,"
        "statement_timestamp(),statement_timestamp(),statement_timestamp())",
        (
            tenant_id,
            receipt_id,
            store_id,
            source,
            source_row_id,
            business_date,
            actor_ref,
            source_payload_hash(payload),
        ),
    )
    return receipt_id
