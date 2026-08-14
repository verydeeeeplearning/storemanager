"""ObservationPort 구현 — LangGraph Store 위에서 읽는다.

키 규약은 CompositeBackend와 같다. 에이전트가 `/store/criteria/a.json`에 쓰면
스토어에는 네임스페이스 `("store", <store_id>)`의 키 `/criteria/a.json`으로 남는다.
여기서는 그 규약을 그대로 따라 읽는다.

조회는 그래프 실행 컨텍스트 밖에서도 돌아야 하므로(배치·오프라인 Reviewer),
CompositeBackend가 아니라 스토어를 직접 쓴다. CompositeBackend는 namespace를
그래프 런타임에서만 풀 수 있다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Final

from langgraph.store.base import BaseStore

from src.application.agents.services.catalog import JUDGMENT_CATALOG
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.errors import (
    MalformedObservationError,
    MissingEvidenceAnchorError,
    TenantScopeViolationError,
)
from src.domain.agents.interfaces.observation import ObservationQuery
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence import paths

#: 카탈로그 키 → 논리 경로 접두사. 카탈로그와 1:1로 유지한다.
CATALOG_PATHS: Final[Mapping[str, str]] = {
    "store_profile": paths.PROFILE_PREFIX,
    "criteria": paths.CRITERIA_PREFIX,
    "owner_operations": paths.OPERATIONS_PREFIX,
    "case_history": paths.LEDGER_PREFIX,
    "external_notice": paths.NOTICES_PREFIX,
}


def catalog_path_prefix(catalog_key: str) -> str:
    """카탈로그 키의 논리 경로 접두사.

    Raises:
        KeyError: 경로가 선언되지 않은 키일 때. 조용히 빈 결과를 내지 않는다.
    """
    try:
        return CATALOG_PATHS[catalog_key]
    except KeyError as exc:
        msg = (
            f"카탈로그 키 {catalog_key!r}에 경로가 선언되지 않았습니다. "
            f"CATALOG_PATHS에 추가하세요. 선언된 키: {sorted(CATALOG_PATHS)}"
        )
        raise KeyError(msg) from exc


def _namespace_for(route_prefix: str, store_id: StoreId) -> tuple[str, ...]:
    if route_prefix == paths.SHARED_PREFIX:
        return ("shared",)
    return (route_prefix.strip("/"), store_id.value)


class StoreObservations:
    """한 매장 스코프에 고정된 관측 조회기."""

    def __init__(self, *, store: BaseStore, store_id: StoreId) -> None:
        self._store = store
        self._store_id = store_id

    def fetch(self, query: ObservationQuery) -> Sequence[Evidence]:
        if query.store_id != self._store_id:
            msg = (
                f"질의 매장({query.store_id.value})이 조회기 스코프"
                f"({self._store_id.value})와 다릅니다. 매장별 조회기를 따로 만드세요."
            )
            raise TenantScopeViolationError(msg)

        full_prefix = catalog_path_prefix(query.catalog_key)
        route_prefix, key_prefix = paths.split_route(full_prefix)
        namespace = _namespace_for(route_prefix, self._store_id)

        evidence: list[Evidence] = []
        for item in self._store.search(namespace):
            if not item.key.startswith(key_prefix):
                continue
            evidence.extend(self._to_evidence(item.key, item.value))
        return evidence

    def _to_evidence(self, key: str, file_data: Mapping[str, Any]) -> list[Evidence]:
        content = file_data.get("content", "")
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            msg = f"관측 문서를 JSON으로 읽을 수 없습니다: {key} ({exc})"
            raise MalformedObservationError(msg) from exc

        records = payload if isinstance(payload, list) else [payload]
        fallback = _parse_moment(file_data.get("modified_at"), key=key)
        return [self._record_to_evidence(key, record, fallback) for record in records]

    @staticmethod
    def _record_to_evidence(
        key: str, record: Any, fallback_observed_at: datetime | None
    ) -> Evidence:
        if not isinstance(record, dict):
            msg = f"관측 레코드가 객체가 아닙니다: {key} ({type(record).__name__})"
            raise MalformedObservationError(msg)

        observed_at = _parse_moment(record.get("observed_at"), key=key) or fallback_observed_at
        try:
            return Evidence(
                source_uri=str(record.get("source_uri", "")),
                anchor=str(record.get("anchor", "")),
                quote=str(record.get("quote", "")),
                observed_at=observed_at,
            )
        except MissingEvidenceAnchorError as exc:
            msg = f"관측 레코드에 출처 앵커가 없습니다: {key} ({exc})"
            raise MalformedObservationError(msg) from exc


def _parse_moment(raw: Any, *, key: str) -> datetime | None:
    if raw in (None, ""):
        return None
    try:
        moment = datetime.fromisoformat(str(raw))
    except ValueError as exc:
        msg = f"관측 시각을 해석할 수 없습니다: {key} ({raw!r})"
        raise MalformedObservationError(msg) from exc
    if moment.tzinfo is None:
        msg = f"관측 시각에 timezone이 없습니다: {key} ({raw!r})"
        raise MalformedObservationError(msg)
    return moment


def catalog_keys_without_paths() -> frozenset[str]:
    """경로가 선언되지 않은 카탈로그 키. 조립 시점 점검용."""
    return frozenset(JUDGMENT_CATALOG) - frozenset(CATALOG_PATHS)
