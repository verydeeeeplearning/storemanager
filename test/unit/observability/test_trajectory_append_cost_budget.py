"""`append_many` 를 만들지 않은 근거를 고정한다 (PLAN_51 §10.9 · 측정 2026-08-17).

## 검토가 세운 전제가 측정에서 틀렸다

아키텍처 검토(대안 4)는 이렇게 적었다:

> `append_many(envelopes)`를 두어 run당 락 1회·insert N회로 만든다.
> `graph_runs FOR UPDATE`가 이벤트마다 잡히는 것이 병목의 뿌리다.

**락을 run 당 1회로 만들 수 없다.** `trajectory_sequence` 는
`BEFORE INSERT ... FOR EACH ROW` 트리거이고 그 함수가 `graph_runs ... FOR UPDATE` 를
직접 잡는다(`0030_runtime_trajectory_eval_canary.sql`). 즉 **행마다 잡는 주체가 DB** 이므로
클라이언트에서 배치로 묶어도 그대로다. 게다가 그 락은 **그 run 자신의 행**이라 run 간
경합이 아니다 — 한 run 안의 발화는 어차피 순차다.

## 실측 (로컬 PG16, 이벤트 9개 = 최장 baseline 경로)

| 구성 | run 1건당 |
|---|---|
| 이벤트마다 새 커넥션 | 189.7 ms |
| 이벤트마다 + **풀**(Phase 2 완료분) | 31.6 ms |
| `append_many` 배치 + 동일 트리거 | 9.5 ms |

즉 **풀이 이미 절감의 대부분을 가져갔다**(189.7 → 31.6). `append_many` 의 추가 절감은
**run 당 약 22 ms** 이고, 모델 호출이 1~3초인 경로에서 1~2% 미만이다. 병목이 아니다.

## 만들지 않은 이유 — 두 번째 쓰기 경로가 더 비싸다

이 레포는 *"한 값을 만드는 경로가 둘인데 한쪽만 탄다"* 로 이미 물린 적이 있다
(`[[upsert-tests-half-the-code]]`). 그리고 검토 자신이 **`agent.run` 은 배치에서 제외**하라고
한다 — *"착수 흔적은 그래프가 움직이기 전에 남긴다"* 가 크래시 대비 불변식이기 때문이다.
즉 배치는 전부를 덮지 못하고 경로가 둘로 갈리는 것이 **설계상 확정**된다. 22 ms 를 위해
그 위험을 사는 것은 균형이 맞지 않는다.

## 🔑 재결정 조건을 여기 박는다

계산을 바꾸는 값이 둘이고, 둘 다 바뀌면 이 테스트가 빨개진다
(`[[register-gaps-as-sensors]]` — 미룬 결정은 문서가 아니라 테스트에 적는다):

1. **run 당 이벤트 수** — 지금 최대 9다. 30 쯤으로 늘면 절감이 선형으로 커진다
2. **트리거의 단위** — `FOR EACH ROW` 가 `FOR EACH STATEMENT` 로 바뀌면 배치가 비로소
   per-row 작업까지 없앤다. 그때는 `append_many` 가 진짜로 값을 한다
"""

from __future__ import annotations

import re
from pathlib import Path

from src.infrastructure.observability.runtime_trace import ACTIVE_TRACE_BASELINE

#: 이 수를 넘기면 `append_many` 절감이 선형으로 커진다 → 재결정.
MAX_EVENTS_PER_RUN = 9

_MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "infrastructure"
    / "persistence"
    / "migrations"
    / "0030_runtime_trajectory_eval_canary.sql"
)


def test_the_longest_run_still_fits_the_event_budget() -> None:
    """run 당 이벤트 수가 늘면 배치의 값이 달라진다 — 그때 다시 판단하라."""
    longest = max(len(path) for path in ACTIVE_TRACE_BASELINE.values())

    assert longest == MAX_EVENTS_PER_RUN, (
        f"최장 경로가 {longest} 이벤트다(예상 {MAX_EVENTS_PER_RUN}). "
        "run 당 이벤트가 늘었다면 `append_many` 절감을 다시 측정하라 — 이 파일 docstring 참조"
    )
    assert ACTIVE_TRACE_BASELINE, "양성 대조: baseline 이 비었다"


def test_the_sequence_trigger_is_still_per_row() -> None:
    """🔑 검토의 전제가 틀렸던 지점 — 락을 잡는 주체는 **DB의 행 트리거**다.

    `FOR EACH STATEMENT` 로 바뀌면 배치가 per-row 작업까지 없애므로 계산이 뒤집힌다.
    """
    sql = _MIGRATION.read_text(encoding="utf-8")

    trigger = re.search(
        r"CREATE TRIGGER trajectory_sequence\s+(.+?)EXECUTE FUNCTION",
        sql,
        re.DOTALL,
    )
    assert trigger is not None, "`trajectory_sequence` 트리거를 찾지 못했다"
    assert "FOR EACH ROW" in trigger.group(1), (
        "트리거가 더는 행 단위가 아니다 — `append_many` 의 값을 다시 측정하라"
    )
    assert "FOR UPDATE" in sql, "트리거 함수가 더는 부모 행 락을 잡지 않는다 — 재측정"
