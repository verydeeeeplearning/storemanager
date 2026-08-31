"""이 항목의 근거로 **쓸 수 있는 것 전부** (PLAN_61 Phase 6.11).

🔴 **서버가 만드는 집합이다.** 모델은 여기 있는 것만 근거로 댈 수 있고, 밖의 것을 대면
`verify_groundings` 가 판정 전체를 버린다 — 근거를 요구하면 모델은 근거를 *만들기*
때문이다.

## 🔒 세 가지가 이 어댑터에서만 결정된다

    ① 철회의 효력   `confirmed` 근거는 **최근 사건이 `confirm` 일 때만** 인정한다
    ② 관측의 최신성 `observed` 는 **가장 새것 하나만** 인정한다
    ③ 문서의 부재   `document` 근거는 아직 **인정할 수 없다**(아래)

①은 `work_item_groundings` 가 append-only 라 생긴다 — 철회해도 확인 행은 남으므로,
읽는 쪽이 이력을 보지 않으면 **철회가 아무 효력이 없다.** 그리고 그 실패는 조용하다:
화면은 *"철회됨"* 을 그리는데 판정은 계속 M2 로 돈다.

②도 같은 이유다. 분포가 바뀌면 새 행이 쌓이므로 옛 범위가 함께 남고, 둘 다 인정하면
모델이 **유리한 쪽을 고를 수 있다** — 지어내지 않고도 넓은 범위를 쓰는 길이 열린다.

## ⚠️ `document` 근거는 fail-closed 다

`AdmittedGrounds.documents` 는 `doc_id -> 쪽 수` 이고 그 쪽 수의 출처가 이 레포에 아직
없다(문서 승급은 Phase 8). 쪽 수를 모르면 쪽 범위 검사를 할 수 없으므로 **조용히 통과
시키지 않고 거절**한다. 지금은 그 종류를 쓰는 production 코드가 0건이라 이 분기는 돌지
않는다 — 돌기 시작하면 그때가 Phase 8 이다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.entities.grounding import Grounding, GroundingKind, ObservedMetric
from src.domain.errors import InvalidValue
from src.domain.services.grounding_scope import AdmittedGrounds
from src.domain.services.revision_impact import DocumentSpan, ItemGrounding

ConnFactory = Callable[[], Connection]

_DECLARATION_REF = re.compile(r"^template:([0-9a-fA-F-]{36})@(\d+)$")

_SQL_GROUNDINGS = """
SELECT kind, observed_lo, observed_hi, observed_n, observed_window_days, observed_metric,
       default_source, confirmed_by, confirmed_at, created_at
FROM work_item_groundings
WHERE tenant_id = %(tenant)s
  AND template_id = %(template)s
  AND template_version = %(version)s
  AND item_id = %(item)s
ORDER BY created_at DESC, grounding_id DESC
"""

#: 🔒 *"이 항목의 가장 최근 사건"* — 그것이 `confirm` 이 아니면 확인 근거를 인정하지 않는다.
#:
#: 🔴 **`decline` 을 세지 않는다**(0104). 거절은 *"이번엔 안 한다"* 이지 철회가 아닌데,
#: 그것이 그냥 최신 사건이 되면 카드를 한 번 넘긴 것이 **확인해 둔 기준을 강등**시킨다.
#: 그 실패는 조용하다 — 화면은 *"확인됨"* 을 그리고 판정만 M1 로 떨어진다.
_SQL_LATEST_EVENT = """
SELECT event
FROM standard_confirmations
WHERE tenant_id = %(tenant)s
  AND template_id = %(template)s
  AND template_version = %(version)s
  AND item_id = %(item)s
  AND event IN ('confirm','withdraw')
ORDER BY decided_at DESC, created_at DESC
LIMIT 1
"""


#: 🔒 위 규칙의 **집합판** — 선언 한 벌의 항목 전부에 대해 한 번에 묻는다 (9.4).
#:
#: ⚠️ 규칙이 두 벌이 되면 안 된다. `DISTINCT ON` + 같은 정렬 + 같은 `event IN` 이
#: `_SQL_LATEST_EVENT` 와 **같은 답**을 주는지 `test_confirmed_items_pg.py` 가 대조한다
#: ([[sync-list-cannot-count-itself]]).
_SQL_CONFIRMED_ITEMS = """
SELECT DISTINCT ON (item_id) item_id, event
FROM standard_confirmations
WHERE tenant_id = %(tenant)s
  AND template_id = %(template)s
  AND template_version = %(version)s
  AND event IN ('confirm','withdraw')
ORDER BY item_id, decided_at DESC, created_at DESC
"""


#: 🔴 **개정된 문서로 좁혀서 묻는다** (7.3). 테넌트 전체 근거를 훑어 오면 개정 한 건에
#: 표 전체를 읽게 되고, 그 비용은 코퍼스가 자랄수록 조용히 커진다.
_SQL_DOCUMENT_SPANS = """
SELECT template_id::text AS template_id, template_version, item_id,
       doc_id, page_idx, excerpt_hash
FROM work_item_groundings
WHERE tenant_id = %(tenant)s
  AND kind = 'document'
  AND doc_id = ANY(%(docs)s)
ORDER BY template_id, template_version, item_id, page_idx
"""


def _split(declaration_ref: str) -> tuple[str, int]:
    match = _DECLARATION_REF.fullmatch(declaration_ref)
    if match is None:
        # 🔒 형식이 아니면 **거절한다** — 버전을 1로 가정하면 사람이 승인한 것과 다른
        #    판이 근거를 대게 된다.
        raise InvalidValue(
            f"declaration_ref 형식이 아니다: {declaration_ref!r} (기대: 'template:<uuid>@<n>')"
        )
    return match.group(1), int(match.group(2))


class PostgresGroundingRepository:
    """`GroundingRepositoryPort` 구현.

    ⚠️ service-role 로 읽는다(판정은 `/tick` 안이라 사람 행위자가 없다). 그러니 RLS 가
    지켜 주지 않고 **질의가 직접** `tenant_id` 를 걸러야 한다.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    # ── DocumentGroundingReaderPort ────────────────────────────────────────

    def spans_for_documents(
        self, *, tenant_id: str, doc_ids: Sequence[str]
    ) -> tuple[ItemGrounding, ...]:
        """이 문서들을 인용한 항목 전부. 🔒 없으면 빈 튜플 — 정상 상태다."""
        if not doc_ids:
            return ()
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_DOCUMENT_SPANS, {"tenant": tenant_id, "docs": list(doc_ids)})
            rows = cur.fetchall()
        return tuple(
            ItemGrounding(
                template_id=row["template_id"],
                template_version=int(row["template_version"]),
                item_id=row["item_id"],
                span=DocumentSpan(
                    doc_id=row["doc_id"],
                    page_idx=int(row["page_idx"]),
                    excerpt_hash=row["excerpt_hash"],
                ),
            )
            for row in rows
        )

    def confirmed_items(self, *, declaration_ref: str, tenant_id: str) -> frozenset[str]:
        """지금 **확인 상태**인 항목들 (PLAN_61 Phase 9.4).

        🔴 이 값이 성숙도를 M2 로 올리고, M2 는 **차단 권한**이다(`blocking_gates`).
        그러니 규칙을 여기서 새로 짓지 않는다 — `_SQL_LATEST_EVENT` 와 같은 규칙의
        집합판이다(`decline` 은 세지 않는다: 카드를 한 번 넘긴 것이 확인을 강등시키면 안 된다).

        ⚠️ 빈 집합은 **정상 상태**다 — 기준이 0인 매장이 첫날 켜진다.
        """
        template_id, version = _split(declaration_ref)
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                _SQL_CONFIRMED_ITEMS,
                {"tenant": tenant_id, "template": template_id, "version": version},
            )
            rows = cur.fetchall()
        return frozenset(row["item_id"] for row in rows if row["event"] == "confirm")

    def admitted_for(
        self, *, tenant_id: str, declaration_ref: str, item_id: str
    ) -> AdmittedGrounds:
        template_id, version = _split(declaration_ref)
        params = {
            "tenant": tenant_id,
            "template": template_id,
            "version": version,
            "item": item_id,
        }
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_GROUNDINGS, params)
            rows = cur.fetchall()
            cur.execute(_SQL_LATEST_EVENT, params)
            latest = cur.fetchone()

        # 🔴 사건이 **하나도 없으면** 확인이 아니다 — `None` 을 "아직 철회 안 됨" 으로
        #    읽으면 아무도 안 누른 기준이 M2 가 된다.
        confirmed_is_live = latest is not None and latest["event"] == "confirm"
        defaults: set[str] = set()
        observations: list[Grounding] = []
        confirmations: list[Grounding] = []

        for row in rows:
            kind = GroundingKind(row["kind"])
            if kind is GroundingKind.DEFAULT:
                defaults.add(str(row["default_source"]))
            elif kind is GroundingKind.OBSERVED:
                # 🔒 정렬이 `created_at DESC` 이므로 **첫 행이 지금 값**이다. 뒤는 이력이다.
                if not observations:
                    observations.append(_observed(row))
            elif kind is GroundingKind.CONFIRMED:
                if confirmed_is_live and not confirmations:
                    confirmations.append(_confirmed(row))
            else:
                raise InvalidValue(
                    "문서 근거는 아직 인정할 수 없다 — 쪽 수의 출처가 없다(Phase 8). "
                    "쪽을 모르면 쪽 범위 검사를 못 하므로 조용히 통과시키지 않는다."
                )

        return AdmittedGrounds(
            documents={},
            observations=tuple(observations),
            default_sources=frozenset(defaults),
            confirmations=tuple(confirmations),
        )


def _observed(row: dict[str, Any]) -> Grounding:
    return Grounding(
        kind=GroundingKind.OBSERVED,
        # ⚠️ `numeric` 은 `Decimal` 로 온다. 도메인은 float 로 세므로 여기서 바꾼다 —
        #    안 바꾸면 `verify_grounding` 의 값 비교가 조용히 어긋난다.
        observed_lo=float(row["observed_lo"]),
        observed_hi=float(row["observed_hi"]),
        observed_n=int(row["observed_n"]),
        observed_window_days=int(row["observed_window_days"]),
        observed_metric=ObservedMetric(row["observed_metric"]),
    )


def _confirmed(row: dict[str, Any]) -> Grounding:
    return Grounding(
        kind=GroundingKind.CONFIRMED,
        confirmed_by=str(row["confirmed_by"]),
        confirmed_at=row["confirmed_at"],
    )
