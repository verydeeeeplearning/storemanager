"""소스 감시축의 **조립 이음매** 실 관통 — 실 기업마당 API → 실 PG → 헬스 판정 해제.

    BIZINFO_CRTFC_KEY=... uv run pytest test/integration/test_source_watch_live.py

## 왜 이 파일이 필요한가 (중복이 아니다)

감시축은 층별로 이미 촘촘히 덮여 있다:

- `test/unit/agents/test_watch_runners.py` — `detect_all`의 소스 격리·실패 보존
- `test/unit/agents/test_bizinfo_watch_source.py` — 카탈로그 → `WatchedItem` 변환
- `test/integration/agents/test_watch_repo_pg.py` — 저장소 왕복 + 🔒 app role 쓰기 거절

덮이지 **않은** 것은 그 층들을 묶는 `composition.run_source_watch` 자체다. 전수 조사
(2026-08-15)에서 composition root 진입점 71개 중 호출자·테스트가 **둘 다 0건**인 것은
세 개였고, 그중 소유 PLAN이 "완료"라고 표시한 것은 이것 하나였다.

즉 6.2a는 부품을 전부 검증하고 **조립을 검증하지 않은 채** 완료로 표시됐다. 이 레포에서
네 번째 재발이다(`InMemoryStore` → `notifier_seam` → `AlwaysGrounded` → 여기).

## 무엇만 잰다

1. **조립이 실제로 돈다** — 실 크레덴셜·실 드라이버·실 PG로 한 주기가 끝난다.
   특히 `_to_item`의 `apply_end` 파싱은 **상류 실 데이터**로만 증명된다. 형식이 다르면
   `DriverError`를 던지도록 일부러 만들어 뒀으므로(`bizinfo_source.py` §왜 예외를 던지나),
   이 테스트가 초록인 것이 곧 "YYYYMMDD 가정이 아직 참"이라는 뜻이다.
2. **두 축이 만난다** — 쓰는 쪽(service role 배치)이 돌면 읽는 쪽(app role tick)이
   그 소스를 더 이상 정지로 보고하지 않는다. 이 교차는 다른 어떤 테스트도 하지 않는다.

## 배선(스케줄러)은 여기서 다루지 않는다

`run_source_watch`를 주기적으로 부르는 것은 Cloud Run Job이고 **PLAN_34 A.12**가 소유한다.
자매 진입점 `ingest_bizinfo_grants`·`ingest_law`도 같은 상태다 — src 호출자 0건이 정상이고,
셋 다 배치 진입점이다. 도달성 등재의 정본은 `test/harness/test_donor_reachability.py`의
`_SOURCE_HEALTH_AXIS` 하나다. 여기에 두 번째 원장을 만들지 않는다.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import pytest

pytestmark = pytest.mark.integration

_KEY = os.environ.get("BIZINFO_CRTFC_KEY")

_SOURCE = "bizinfo"
"""`composition._WATCHED_SOURCE_IDS`의 유일한 원소. 늘어나면 이 테스트도 함께 넓힌다."""


@pytest.mark.skipif(not _KEY, reason="BIZINFO_CRTFC_KEY 미설정 — 라이브 수집 skip")
def test_source_watch_assembly_makes_the_source_fresh(
    admin_conn_factory: Callable[[], Any],
    app_conn_factory: Callable[[], Any],
) -> None:
    """조립 한 주기가 끝나면 읽는 축이 이 소스를 정지로 보고하지 않는다."""
    from src.infrastructure.composition import run_source_health_check, run_source_watch

    # 🔒 먼저 fail-closed를 확인한다. 수집이 한 번도 없으면 `slo_violated(None)`이 True라
    #    소스는 정지로 보고된다 — "결과 없음"과 "수집 멈춤"을 가르는 것이 이 축의 존재 이유다.
    #    이 단언이 없으면 아래 `== ()`가 "원래부터 비어 있었다"와 구별되지 않는다.
    assert run_source_health_check(conn_factory=app_conn_factory) == (_SOURCE,), (
        "수집 전인데 소스가 정지로 보고되지 않습니다 — 헬스 축이 fail-open입니다."
    )

    outcomes = run_source_watch(service_conn_factory=admin_conn_factory, rows=10, max_pages=1)

    assert len(outcomes) == 1, f"감시 대상이 1개가 아닙니다: {outcomes}"
    outcome = outcomes[0]
    # 실패 사유를 단언 메시지에 싣는다. `detect_all`이 예외를 문자열로 담기 때문에
    # 이것을 꺼내 보지 않으면 "왜 실패했는지 모르는 빨간 테스트"가 된다.
    assert outcome.error is None, f"감시가 실패했습니다: {outcome.error}"
    assert outcome.source_id == _SOURCE
    # 빈 DB에서 시작했으므로 실 공고가 최소 1건은 신규로 잡힌다.
    assert outcome.detected >= 1, "실 공고를 하나도 감지하지 못했습니다(상류 응답을 확인하세요)."

    # 🔑 이음매: 쓰는 축(service role)이 돌자 읽는 축(app role)의 판정이 바뀐다.
    assert run_source_health_check(conn_factory=app_conn_factory) == (), (
        "수집이 성공했는데도 소스가 여전히 정지로 보고됩니다 — "
        "쓰는 축과 읽는 축이 같은 행을 보고 있지 않습니다."
    )
