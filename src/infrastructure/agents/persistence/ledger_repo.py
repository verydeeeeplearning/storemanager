"""원장 어댑터 — append-only.

설계서 3.1: 원장은 에이전트가 못 쓴다(permissions deny). ReviewGate만 쓴다.
이 클래스는 미들웨어 경로에서만 인스턴스화되며, 스토어를 직접 쓴다 —
에이전트의 파일시스템 툴을 거치지 않으므로 permissions에 걸리지 않는다.

키는 `/{case_id}/{decided_at}-{uuid}.json`이다. 케이스별로 묶이면 "이 사안에
무슨 처분이 있었나"를 한 번에 읽을 수 있고, uuid 접미사가 같은 순간의 충돌을 막는다.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator, Mapping
from datetime import date, datetime
from typing import Any

from langgraph.store.base import BaseStore

from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.enums import Verdict
from src.domain.agents.value_objects.ids import CaseId, StoreId

LEDGER_NAMESPACE_ROOT = "ledger"

KIND_DISPOSITION = "disposition"
KIND_DELIVERY = "delivery"


def _namespace(store_id: StoreId) -> tuple[str, ...]:
    return (LEDGER_NAMESPACE_ROOT, store_id.value)


def serialize(entry: LedgerEntry) -> dict[str, Any]:
    """원장 레코드의 저장 형식.

    Phase 9 오프라인 Reviewer가 이 형식을 읽는다. 처분만이 아니라 후보 전체를
    남기는 이유는, 기각된 후보가 학습 입력이기 때문이다.

    `kind`로 배송 레코드와 구분한다 — 둘은 같은 네임스페이스를 공유하므로,
    집계가 서로를 오인하지 않으려면 판별자가 필요하다.
    """
    candidate = entry.candidate
    disposition = entry.disposition
    return {
        "kind": KIND_DISPOSITION,
        "store_id": entry.store_id.value,
        "case_id": entry.case_id.value,
        "decided_at": entry.decided_at.isoformat(),
        "disposition": {
            "verdict": disposition.verdict.value,
            "reason": disposition.reason.value,
            "merged_into": disposition.merged_into.value if disposition.merged_into else None,
            "next_review_at": (
                disposition.next_review_at.isoformat() if disposition.next_review_at else None
            ),
        },
        "candidate": {
            "judgment_type": candidate.judgment_type.value,
            "criterion_source": candidate.criterion_source.value,
            "claim": candidate.claim,
            "impact_score": candidate.impact_score,
            "deadline": candidate.deadline.isoformat() if candidate.deadline else None,
            "proposed_action": candidate.proposed_action,
            "evidence": [
                {
                    "source_uri": item.source_uri,
                    "anchor": item.anchor,
                    "quote": item.quote,
                    "observed_at": item.observed_at.isoformat() if item.observed_at else None,
                }
                for item in candidate.evidence
            ],
        },
    }


def serialize_delivery(record: DeliveryRecord) -> dict[str, Any]:
    """배송 레코드의 저장 형식. 처분 레코드와 `kind`로 구분된다."""
    return {
        "kind": KIND_DELIVERY,
        "store_id": record.store_id.value,
        "case_id": record.case_id.value,
        "channel": record.channel,
        "status": record.status.value,
        "attempted_at": record.attempted_at.isoformat(),
        "detail": record.detail,
        "delivery_stage": record.delivery_stage.value
        if record.delivery_stage is not None
        else None,
        "receipt_ref": record.receipt_ref,
        "retry_at": record.retry_at.isoformat() if record.retry_at is not None else None,
    }


class StoreLedger:
    """`LedgerPort` 구현. 처분과 배송을 같은 네임스페이스에 append-only로 남긴다."""

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def record(self, entry: LedgerEntry) -> None:
        key = f"/{entry.case_id.value}/{entry.decided_at.isoformat()}-{uuid.uuid4().hex[:8]}.json"
        self._put(entry.store_id, key, serialize(entry))

    def record_delivery(self, record: DeliveryRecord) -> None:
        key = (
            f"/{record.case_id.value}/delivery-"
            f"{record.attempted_at.isoformat()}-{uuid.uuid4().hex[:8]}.json"
        )
        self._put(record.store_id, key, serialize_delivery(record))

    def _put(self, store_id: StoreId, key: str, payload: dict[str, Any]) -> None:
        self._store.put(
            _namespace(store_id),
            key,
            {"content": json.dumps(payload, ensure_ascii=False), "encoding": "utf-8"},
        )


def _read_records(store: BaseStore, store_id: StoreId, kind: str) -> Iterator[Mapping[str, Any]]:
    for item in store.search(_namespace(store_id)):
        content = item.value.get("content", "")
        if not content:
            continue
        record = json.loads(content)
        # kind가 없는 레코드는 처분으로 본다(배송 레코드가 도입되기 전 형식과 호환).
        if isinstance(record, dict) and record.get("kind", KIND_DISPOSITION) == kind:
            yield record


def read_entries(store: BaseStore, store_id: StoreId) -> Iterator[Mapping[str, Any]]:
    """처분 레코드만 직렬화 형식 그대로 훑는다.

    배송 레코드는 제외한다 — 예산·중복 집계가 배송을 처분으로 오인하면 안 된다.
    도메인 엔티티로 되돌리지 않는 이유: 집계는 필드 몇 개만 보면 되고, 전체 복원은
    Phase 9 오프라인 Reviewer가 필요할 때 한다.
    """
    return _read_records(store, store_id, KIND_DISPOSITION)


class StoreSignalBudget:
    """`SignalBudgetPort` 구현. 그날 실제로 나간 알림 수를 원장에서 센다.

    별도 카운터를 두지 않는 이유: 카운터와 원장이 어긋나면 어느 쪽이 진실인지
    알 수 없다. 원장이 유일한 진실이다.
    """

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def count_emitted(self, store_id: StoreId, on: date) -> int:
        return sum(
            1
            for record in read_entries(self._store, store_id)
            if _verdict_of(record) is Verdict.PASS and _decided_on(record) == on
        )


class StoreCaseSimilarity:
    """`CaseSimilarityPort` 구현.

    Phase 4는 정규화된 claim 일치로 본다. 의미 유사도는 과하고, 여기서 틀리면
    서로 다른 사안이 합쳐져 알림이 사라진다 — 보수적으로 시작한다.

    이미 닫힌(기각된) 케이스와는 합치지 않는다. 기각된 사안이 다시 올라오면
    그것은 새 판단 기회다.
    """

    OPEN_VERDICTS = frozenset({Verdict.PASS, Verdict.HOLD, Verdict.DEMOTE, Verdict.MERGE})

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def find_recent_similar(self, store_id: StoreId, candidate: Any) -> CaseId | None:
        target = _normalize_claim(candidate.claim)
        for record in read_entries(self._store, store_id):
            if _verdict_of(record) not in self.OPEN_VERDICTS:
                continue
            claim = str(record.get("candidate", {}).get("claim", ""))
            if _normalize_claim(claim) == target:
                return CaseId(str(record["case_id"]))
        return None


def _normalize_claim(claim: str) -> str:
    return " ".join(claim.split()).casefold()


def _verdict_of(record: Mapping[str, Any]) -> Verdict | None:
    raw = record.get("disposition", {}).get("verdict")
    try:
        return Verdict(raw)
    except ValueError:
        return None


def _decided_on(record: Mapping[str, Any]) -> date | None:
    raw = record.get("decided_at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw)).date()
    except ValueError:
        return None
