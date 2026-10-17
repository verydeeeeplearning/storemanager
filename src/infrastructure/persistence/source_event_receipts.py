"""PLAN68 K07 원천 수신 영수증 기록: finance·직원 회신 저장 트랜잭션 안에서 영수증 1행을 남긴다.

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


def vacancy_reply_receipt_payload(
    *, vacancy_id: str, artifact_kind: str, payload: Mapping[str, object]
) -> dict[str, object]:
    """원천 회신의 판정 필드만 정규화한다. 개인 사유·직원 식별·순위는 포함하지 않는다."""

    result: dict[str, object] = {"vacancy_id": str(vacancy_id), "artifact_kind": artifact_kind}
    if artifact_kind == "candidate_response":
        response = payload.get("response")
        if not isinstance(response, str) or response not in {
            "available",
            "partially_available",
            "unavailable",
            "question",
        }:
            raise InvalidValue("staff source response is unsupported")
        result["response"] = response
        if response == "partially_available":
            windows = payload.get("available_windows")
            if not isinstance(windows, list) or not windows:
                raise InvalidValue("partial staff source requires available windows")
            normalized = []
            for window in windows:
                if not isinstance(window, Mapping) or set(window) != {"start_at", "end_at"}:
                    raise InvalidValue("staff source window schema is unsupported")
                if not all(isinstance(window[key], str) for key in ("start_at", "end_at")):
                    raise InvalidValue("staff source window timestamps must be strings")
                normalized.append({"start_at": window["start_at"], "end_at": window["end_at"]})
            result["available_windows"] = normalized
    elif artifact_kind == "withdrawal":
        response_id = payload.get("withdrawn_response_id")
        if not isinstance(response_id, str) or not response_id:
            raise InvalidValue("staff source withdrawal requires its response")
        result["withdrawn_response_id"] = response_id
    elif artifact_kind == "employee_objection":
        if payload.get("review_required") is not True:
            raise InvalidValue("staff source objection must require review")
        result["review_required"] = True
    else:
        raise InvalidValue("staff source artifact is unsupported")
    return result


def confirmation_receipt_payload(row: Mapping[str, Any]) -> dict[str, object]:
    """One actual positive proof, without conditions, text or client authority."""
    if (
        row.get("confirmed") is not True
        or type(row.get("case_version")) is not int
        or row["case_version"] < 1
        or row.get("actor_role") not in {"owner", "hq_admin", "store_manager"}
    ):
        raise InvalidValue("only an exact positive human confirmation publishes a receipt")
    return {
        "attestation_id": str(row["attestation_id"]),
        "accepted_snapshot_id": str(row["accepted_snapshot_id"]),
        "case_id": str(row["case_id"]),
        "case_version": row["case_version"],
        "store_id": str(row["store_id"]),
        "actor_id": str(row["actor_id"]),
        "actor_role": row["actor_role"],
        "confirmed": True,
        "contract_hash": row["contract_hash"],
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
