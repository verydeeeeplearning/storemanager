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
from collections.abc import Callable, Mapping, Sequence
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


COLLECTION_STALL_URI: Final = "storeos://watch/collection-stall"
"""수집 멈춤 표시의 출처 URI. **외부 URL처럼 보이면 안 된다** — 에이전트가 공고로
인용할 수 있기 때문이다. `storeos://`는 이것이 내부 관측 사실임을 이름으로 말한다."""

_ANNOTATED_CATALOG_KEY: Final = "external_notice"
"""신선도 표시가 붙는 유일한 카탈로그 키.

나머지는 `QueryMode.EXHAUSTIVE`라 비면 **진짜로 없는** 것이다(DB 전수 조회). 거기에
"확인 불가"를 얹으면 확실한 답을 불확실하게 만든다. `external_notice`만 BEST_EFFORT라
빈 결과가 두 가지 의미를 갖는다 — 그 애매함이 있는 곳에만 이유를 놓는다.
"""

FreshnessProbe = Callable[[], tuple[str, ...]]
"""SLO를 위반한(=수집이 멈춘) 소스 id들. `run_source_health_check`의 좁은 시그니처."""


class StoreObservations:
    """한 매장 스코프에 고정된 관측 조회기."""

    def __init__(
        self, *, store: BaseStore, store_id: StoreId, stale_sources: FreshnessProbe
    ) -> None:
        """`stale_sources`에 기본값을 두지 않는다.

        기본값을 주면 아무도 꽂지 않고, 수집이 멈춰도 경고가 영원히 뜨지 않는다 —
        `AlwaysGrounded`·`ConsoleNotifier`와 같은 부류의 조용한 낙하다(PLAN_46 Phase 1).
        필수로 두면 새 조립 지점이 생길 때마다 "여기 신선도는 누가 보나"를 묻게 된다.
        """
        self._store = store
        self._store_id = store_id
        self._stale_sources = stale_sources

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
        if query.catalog_key == _ANNOTATED_CATALOG_KEY:
            evidence.extend(self._collection_stalls())
        for item in self._store.search(namespace):
            if not item.key.startswith(key_prefix):
                continue
            evidence.extend(self._to_evidence(item.key, item.value))
        return evidence

    def _collection_stalls(self) -> list[Evidence]:
        """수집이 멈춘 소스마다 근거 한 조각. 위반이 없으면 빈 목록(조용하다).

        조회 자체가 실패하면 **멈춘 것으로 취급한다**. 여기서 조용히 넘어가면 헬스 DB가
        죽은 날 에이전트가 가장 자신 있게 "없음"을 단정한다 — 정확히 반대로 움직여야 한다.
        """
        try:
            stalled: tuple[str, ...] = tuple(self._stale_sources())
        except Exception:  # 판정을 죽이지는 않는다 — 불확실성만 얹는다
            return [self._stall_evidence("<확인 불가>", unknown=True)]
        return [self._stall_evidence(source_id) for source_id in stalled]

    @staticmethod
    def _stall_evidence(source_id: str, *, unknown: bool = False) -> Evidence:
        # ⚠️ "마지막 성공 수집이 SLO를 넘겼습니다"라고 쓰지 않는다. `slo_violated`는
        # **한 번도 성공한 적이 없을 때도** True다(`last_success is None` → True). 그 경우
        # 존재하지도 않는 "마지막 성공"을 암시하게 되고, 읽는 사람은 "망가진 피드"를
        # 찾으러 간다 — 실제 원인은 "수집기가 아직 배포되지 않았다"인데도.
        # 두 경우 모두에서 참인 문장을 쓴다: 신선한 결과가 **없다**.
        reason = (
            "소스 신선도를 조회하지 못했습니다"
            if unknown
            else "신선한 수집 결과가 없습니다(미수집이거나 SLO 경과)"
        )
        return Evidence(
            source_uri=COLLECTION_STALL_URI,
            anchor=source_id,
            quote=(
                f"[수집 상태] {source_id}: {reason}. "
                "이 목록이 비어 있어도 '해당 공고 없음'을 뜻하지 않습니다 — "
                "수집이 멈춘 동안의 공고는 애초에 들어오지 않았습니다."
            ),
            # `observed_at=None` = "신선도를 확인할 수 없다"(Evidence 계약). 의도적이다.
            observed_at=None,
        )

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
