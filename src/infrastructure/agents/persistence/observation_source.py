"""제품 표에서 에이전트 관측 사실을 읽는다 (PLAN_58 Phase 5).

`ObservationProjector` 는 사실을 받아 쓰기만 한다. **어디서 읽는지**가 여기다 —
둘을 갈라 두면 투영 규칙은 `InMemoryStore` 로 테스트하고, 읽기는 실 Postgres 로
따로 검증할 수 있다.

## 🔒 판정 시각은 `received_at` 이다 — `captured_at` 이 아니다

`captured_at` 은 **클라이언트가 말한 촬영 시각**이고 `received_at` 은 서버가 찍는다.
제품 코드가 이미 그 이유를 적어 뒀다(`operations.py`: *"클라이언트가 촬영 시각을 정하면
마감 판정이 무의미해진다"*). 그러니 지각·기한 판단의 기준은 `received_at` 이어야 한다.

⚠️ 시연 시드는 `captured_at` 에 09·10·13·14·17시를 주입하고 `received_at` 은 실제 시드
   실행 시각으로 남긴다(실측 2026-08-26: 다섯 건이 전부 00:48). 그래서 인용문에는 둘을
   **함께** 싣는다 — 하나만 실으면 화면(촬영 시각으로 정렬)과 에이전트(수신 시각으로
   판정)가 서로 다른 시간을 말하면서 둘 다 옳게 된다.

## 🔴 스코프를 들고 다닌다 — RLS 는 **조용히 0행**을 준다

이 모듈의 첫 판본은 `conn_factory` 만 받고 `tenant_id` 를 WHERE 절에만 썼다. 그러면
`app` 롤로 열었을 때 RLS 가 전부 걸러 **매장 0 · 점검 0 · 공고 0** 이 돌아온다(실측
2026-08-26). 예외가 아니라 빈 결과라서, 시드는 조용히 성공하고 에이전트는 여전히
아무 말도 하지 않는다 — 원인이 증상을 전혀 닮지 않는다.

🔒 그래서 `scope` 를 받아 **연결마다 적용**한다. WHERE 절의 `tenant_id` 는 남겨 둔다 —
   superuser 로 열면 RLS 가 우회되므로, 그때 마지막으로 남는 벽이 그 절이다.

## 🔒 `manual_checks.status` 는 점주 판정이 아니다

판정은 별도 append-only 표(`manual_check_judgments`)에 쌓이고 원본 행은 `received` 로
남는다. `status` 만 읽으면 **미이행·재확인이 통째로 사라진다** — 그리고 그것이 정확히
에이전트가 재제출을 요청해야 할 대상이다([[upsert-tests-half-the-code]]).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Final

from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence.observation_projection import (
    ManualCheckFact,
    NoticeFact,
    StoreFact,
)

__all__ = ["read_manual_check_facts", "read_notice_facts", "read_store_facts"]

ConnFactory = Callable[[], Any]

#: 판정이 없는 제출. 🔒 `manual_check_judgments` 에 행이 없다는 뜻이지 통과가 아니다.
_UNJUDGED: Final = "received"


@contextmanager
def _scoped(conn_factory: ConnFactory, scope: Any) -> Iterator[Any]:
    """테넌트 GUC 를 세운 커서.

    🔒 `apply` 를 **질의 앞**에 둔다. 뒤에 두면 "스코프가 있다" 로 읽히지만 첫 질의는
       이미 스코프 없이 지나간 뒤다([[prose-rule-is-not-a-guard]] 와 같은 형태).
    """
    with conn_factory() as conn:
        scope.apply(conn)
        with conn.cursor() as cur:
            yield cur


def read_store_facts(conn_factory: ConnFactory, *, scope: Any) -> list[StoreFact]:
    """판정 대상 후보 매장.

    ⚠️ 기준이 없는 매장도 싣는다. 지시문이 *"기준을 못 찾으면 요청하지 말고 그대로
    두십시오"* 라고 못박고 있으므로, 프로필만 있고 기준이 없는 매장은 **설계된
    fail-closed 상태**다 — 빼 버리면 그 경로가 시연에서 한 번도 발화하지 않는다.
    """
    with _scoped(conn_factory, scope) as cur:
        cur.execute(
            "SELECT id, name, biz_type, region, employee_count, onboarding_state "
            "FROM stores WHERE tenant_id=%s ORDER BY name",
            (scope.tenant_id,),
        )
        rows = cur.fetchall()

    facts: list[StoreFact] = []
    for store_id, name, biz_type, region, employees, onboarding in rows:
        attributes = {"지역": region or "미상"}
        if employees is not None:
            attributes["상시 근로자"] = f"{employees}명"
        facts.append(
            StoreFact(
                store_id=StoreId(str(store_id)),
                name=name,
                business_types=(biz_type,) if biz_type else (),
                attributes=attributes,
                # 🔒 등록이 끝나지 않은 매장은 판정 대상이 아니다. 여기서 걸러야
                #    "아직 열지도 않은 매장이 점검을 안 했다" 는 알림이 나가지 않는다.
                active=onboarding == "STORE_ACTIVE",
            )
        )
    return facts


def read_manual_check_facts(conn_factory: ConnFactory, *, scope: Any) -> list[ManualCheckFact]:
    """제출된 점검과 **그 판정**.

    🔒 `LEFT JOIN` 이다 — 판정 전 제출도 사실이다. `INNER JOIN` 으로 쓰면 아직 점주가
       보지 않은 제출이 통째로 사라지고, 에이전트는 그것을 *미제출* 로 읽는다.
    """
    with _scoped(conn_factory, scope) as cur:
        cur.execute(
            "SELECT mc.store_id, mc.manual_id, mc.received_at, mc.captured_at, "
            "       COALESCE(j.judgment, mc.status) "
            "FROM manual_checks mc "
            "LEFT JOIN manual_check_judgments j "
            "       ON j.manual_check_id = mc.id AND j.tenant_id = mc.tenant_id "
            "WHERE mc.tenant_id=%s "
            "ORDER BY mc.store_id, mc.captured_at",
            (scope.tenant_id,),
        )
        rows = cur.fetchall()

    return [
        ManualCheckFact(
            store_id=StoreId(str(store_id)),
            manual_id=manual_id,
            received_at=received_at,
            captured_at=captured_at,
            status=str(status or _UNJUDGED),
        )
        for store_id, manual_id, received_at, captured_at, status in rows
    ]


def read_notice_facts(conn_factory: ConnFactory, *, scope: Any) -> list[NoticeFact]:
    """수집된 지원사업 공고.

    ⚠️ `external_notice` 만 `BEST_EFFORT` 다 — 비어도 *"해당 공고 없음"* 을 뜻하지
       않는다. 그 애매함은 `StoreObservations` 의 수집-멈춤 표시가 담당하므로 여기서
       다시 설명하지 않는다.
    """
    with _scoped(conn_factory, scope) as cur:
        cur.execute(
            "SELECT external_id, title, region, deadline, source_url, extracted_at "
            "FROM grants_catalog WHERE tenant_id=%s ORDER BY deadline",
            (scope.tenant_id,),
        )
        rows = cur.fetchall()

    facts: list[NoticeFact] = []
    for external_id, title, region, deadline, source_url, extracted_at in rows:
        where = f"{region} 지역" if region else "지역 제한 없음"
        facts.append(
            NoticeFact(
                notice_id=str(external_id),
                title=title,
                summary=f"{where}. 마감 {deadline:%Y-%m-%d}.",
                source_uri=source_url,
                observed_at=extracted_at,
            )
        )
    return facts
