"""시연 스위트의 **출발 상태**를 되돌린다 — 버려진 실행만 (PLAN_56 Phase 4).

## 🔴 무엇이 문제였나

시연 스위트를 **두 번째로 돌리면 브리핑 2건이 빨개진다**(실측 2026-08-25). 원인은 코드가
아니라 **스위트가 자기 실행 중에 만든 상태**다:

* 제품 표면을 열면 로컬 run 생산자가 `graph_runs` 를 만든다(PLAN_54 C3 Phase 5).
* Playwright 는 스위트가 끝나면 자기가 띄운 API 를 죽인다.
* 그때 **진행 중이던 run 은 `created` 로 영원히 남는다** — 로컬에는 그것을 이어받아
  끝낼 tick runner 가 없다.

그 한 줄이 다음 실행의 브리핑에서 `자동 처리 중 1` 이 되고, 초록 띠가
`매장 12곳 중 3곳` → `4곳` 으로 바뀐다. 시연 문서(`11_시연_시나리오` §S1)가 적어 둔
출발 상태는 `지금 볼 일 3 · 자동 처리 중 0 · 관리 매장 12` 다. 시연 문서는 2026-09-15 에
삭제했으며, 원문은 커밋 `4a171237` 에 있다.

## 🔒 지우지 않고 **취소로 닫는다**

`graph_runs` 를 지우려면 `NO ACTION` FK 가 걸린 표 넷을 함께 지워야 하고, 그 연쇄는
시연 시드가 만든 증거까지 건드릴 위험이 있다. 버려진 실행의 정직한 종착지는
`completed` 도 `failed` 도 아니라 **`cancelled`** 다 — 실제로 취소됐기 때문이다
(하네스가 서버를 죽였다).

## 🔒 앞에서 돌린다 (teardown 아님)

크래시한 실행은 뒤처리를 하지 않는다. 뒤에서 치우면 다음 실행의 초록이
**상태가 아니라 운에 대한 진술**이 된다 — `scripts/e2e/reset_live_e2e.py` 와 같은 이유다.

## ⚠️ 이미 끝난 실행은 건드리지 않는다

`completed` 는 시연에서 *"에이전트가 이만큼 일했다"* 를 말하는 증거다. 진행 중인 것만
닫는다 — 그래야 이 스크립트가 **출발 상태 복구**이지 기록 삭제가 아니다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.dev.run_local_dev_api import DEV_TENANT_ID, refresh_runtime_routes  # noqa: E402
from scripts.e2e.reset_live_e2e import (  # noqa: E402
    reset_margin_observations,
    reset_rehearsal_menus,
    reset_relay_tasks,
    reset_schedules,
)
from scripts.seed.seed_franchise_demo import (  # noqa: E402
    DEMO_STAFF_IDS,
    SEED_CYCLE_PREFIX,
    SEED_TASK_TITLES,
    purge_foreign_cases,
)
from src.domain.value_objects.run_state import TERMINAL_STATES, RunStatus  # noqa: E402

# 🔒 Windows 콘솔 기본 코덱(cp949)은 `—` 도 못 찍는다. 그러면 스크립트가 **일을 다 하고
#    출력에서 죽어** 호출자에게는 실패로 보인다(`reset_live_e2e.py` 가 같은 줄을 둔다).
sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

#: 시연 테넌트. 🔒 인자가 아니라 상수인 이유: 이 스크립트는 **한 테넌트만** 건드린다.
#: 인자로 받으면 오타 하나가 남의 테넌트를 닫는다.
_DEMO_TENANT_ID = "11111111-1111-1111-1111-111111111111"

#: 아직 끝나지 않은 상태 — **도메인에서 파생한다**.
#:
#: 🔴 예전에는 넷을 손으로 적어 뒀는데(`created`·`running`·`waiting_approval`·`leased`)
#:    대조해 보니 **`leased` 는 `RunStatus` 에 없는 값**이었고(그 항목은 영원히 0건을
#:    닫는다) 진짜 열린 상태 다섯 — `context_loading`·`planning`·`dispatching`·
#:    `resuming`·`cancelling` — 이 빠져 있었다(실측 2026-08-25).
#:
#: ⚠️ **어느 상태에서 버려질지는 타이밍이 정한다.** 하네스가 서버를 죽인 순간 run 이
#:    `created` 였으면 닫혔지만 한 tick 만 더 갔으면 `context_loading` 이고, 그것은
#:    영원히 열린 채 남아 다음 시연의 브리핑에 *"자동 처리 중 1"* 로 뜬다. 게다가
#:    15분이 지나면 그 한 줄이 브리핑 전체를 `source_freshness: stale` 로 뒤집는다.
#:
#: 🔒 **전이표를 우회한다 — 그게 이 스크립트의 일이다.** 도메인 전이표는
#:    `context_loading → cancelled` 를 허용하지 않지만(`cancelling` 을 거쳐야 한다),
#:    여기서 상태를 옮길 **행위자가 이미 없다**. 서버가 죽어서 생긴 줄이므로 사람이
#:    종착지를 적어 주는 것이 정직하다. DB 는 전이를 강제하지 않는다(실측: `graph_runs`
#:    의 CHECK·트리거 어디에도 전이표가 없다 — 그것은 도메인이 소유한다).
_OPEN_STATUSES: tuple[str, ...] = tuple(
    sorted({status.value for status in RunStatus} - {status.value for status in TERMINAL_STATES})
)


def _dsn() -> str:
    dsn = os.environ.get("STOREOS_SERVICE_DSN") or os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit(
            "STOREOS_SERVICE_DSN 또는 DATABASE_URL 이 필요하다 — "
            "시연 DB(storeos_dev)를 가리켜야 한다."
        )
    return dsn


def cancel_abandoned_runs(dsn: str) -> int:
    """버려진 실행을 취소로 닫고, **그 실행이 남긴 승인 요청도 함께 닫는다**.

    ## 🔴 run 만 닫으면 승인 행이 쌓인다 (2026-08-26, PLAN_58 Phase 7)

    집행이 켜지기 전에는 에이전트가 승인 행을 만들지 않아 이 문제가 없었다. 지금은
    `exe01` run 하나가 `approval_requests` 한 줄을 만든다 — run 만 취소하면 그 줄은
    `pending` 인 채 영원히 남는다.

    ⚠️ **화면에는 안 보인다.** 검토함 질의가 `run.status='waiting_approval'` 을 조인
       조건으로 걸기 때문에, 취소된 run 의 승인은 조용히 사라진다. 그래서 이 누수는
       화면을 아무리 봐도 발견되지 않고 표에서만 자란다 — 그리고 *"승인 요청 몇 건"* 을
       세는 검사가 실행 횟수를 세게 된다(실측: 2회 시드 후 2행, 기대 1행).

    🔒 지우지 않고 **취소로 닫는다.** `approval_requests` 는 인가 결정의 기록이라
       삭제하면 "승인한 적 없음" 과 "기록이 지워짐" 이 구별되지 않는다.

    🔴 **그리고 승인을 기다리는 run 은 버려진 것이 아니다.** 아래 두 문장이 서로를
       무효로 만들고 있었다 — 승인 행은 살리고 그 run 은 취소해, 매 실행마다 고아
       pending 승인이 한 줄씩 생겼다. 살릴 조건은 *지금 사람이 누를 수 있는가* 다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        # 🔒 **`waiting_approval` 이 아닌 모든 run 의 pending 승인**을 닫는다.
        #
        #    ⚠️ 처음엔 `_OPEN_STATUSES` 로만 걸렀는데, 그러면 **이미 취소된 run 의 고아
        #       승인**이 남는다(실측: 리셋 뒤에도 `pending` 1행). 그 행은 화면에 안 보이므로
        #       (조인 조건이 `run.status='waiting_approval'`) 아무도 발견하지 못한 채
        #       표에서만 자라고, *"승인 요청 몇 건"* 검사가 실행 횟수를 세게 된다.
        #
        # 🔒 조건을 **여집합**으로 적는다 — 닫을 상태를 손으로 열거하면 상태가 하나 늘 때
        #    조용히 낡는다([[sync-list-cannot-count-itself]]). 살릴 상태는 정확히 하나다:
        #    사람이 지금 승인할 수 있는 `waiting_approval`.
        cur.execute(
            """
            UPDATE approval_requests approval
               SET status = 'cancelled'
             WHERE approval.tenant_id = %s
               AND approval.status = 'pending'
               AND NOT EXISTS (
                     SELECT 1 FROM graph_runs run
                      WHERE run.tenant_id = approval.tenant_id
                        AND run.run_id = approval.run_id
                        AND run.status = 'waiting_approval'
                   )
            """,
            (_DEMO_TENANT_ID,),
        )
        closed_approvals = cur.rowcount
        # 🔴 **사람이 승인할 수 있는 run 은 버려진 것이 아니다** (2026-08-26).
        #
        #    바로 위 문장은 `waiting_approval` run 의 승인 행을 **살려 두는데**, 그 다음
        #    이 문장이 그 run 을 취소해 버렸다. 두 문장이 서로를 무효로 만든 것이다 —
        #    결과는 매 실행마다 **고아 pending 승인 한 줄**이고, 그 줄은 화면에 안 보인다
        #    (검토함 조인이 `run.status='waiting_approval'`). 시연 DB 에서 실제로 그
        #    상태를 봤다([[sync-list-cannot-count-itself]] 의 짝이 어긋난 형태).
        #
        # 🔒 살릴 조건을 **행동으로** 적는다: *지금 사람이 누를 수 있는가*. 시드가 만든
        #    것인지로 가르지 않는다 — 그러면 리셋이 시드의 내부 사정을 알아야 하고,
        #    시드가 키를 바꾸면 조용히 낡는다.
        #
        # ⚠️ 승인 행이 **없는** `waiting_approval` 은 계속 취소한다. 그것은 다리가
        #    끊긴 채 멈춘 run 이고(PLAN_58 Phase 7 이전 상태), 브리핑에서 실제로
        #    `자동 처리 중 1` 로 뜬다 — 즉 이 리셋이 원래 잡으려던 바로 그 잔여물이다.
        cur.execute(
            """
            UPDATE graph_runs run
               SET status = 'cancelled',
                   termination_reason = 'cancelled',
                   run_version = run_version + 1,
                   updated_at = now()
             WHERE run.tenant_id = %s
               AND run.status = ANY(%s)
               AND NOT (
                     run.status = 'waiting_approval'
                     AND EXISTS (
                           SELECT 1 FROM approval_requests pending
                            WHERE pending.tenant_id = run.tenant_id
                              AND pending.run_id = run.run_id
                              AND pending.status = 'pending'
                         )
                   )
            """,
            (_DEMO_TENANT_ID, list(_OPEN_STATUSES)),
        )
        if closed_approvals:
            print(f"  딸린 승인 요청 {closed_approvals}건도 함께 닫았다")
        return cur.rowcount


def refresh_routes(dsn: str) -> int:
    """라우트의 `executable_digest` 를 지금 트리에 맞추고, 고친 행 수를 돌려준다.

    ## 🔴 백엔드 소스를 한 줄 고치면 리허설이 제품 결함처럼 죽는다

    `model_versions` 의 핀은 **시드 시점**의 트리 해시이고 manifest 는 **지금** 계산된다.
    둘이 갈리면 run 을 만드는 모든 제품 동작이 막히고, 화면에는
    *"집행 연결이 열리지 않았습니다 — 실행 연결 없음"* 으로만 보인다(실측 2026-08-25 —
    라우트 5행 전부 어긋나 있었다). 원인이 증상을 전혀 닮지 않는다.

    ⚠️ **다시 시드해도 낫지 않는다** — `seed_local_dev.py` 의 INSERT 는
       `WHERE NOT EXISTS` 라 이미 있는 행을 건드리지 않는다.

    🔒 계산은 `run_local_dev_api.refresh_runtime_routes` 하나가 소유한다.
       라이브 리셋도 같은 함수를 부른다 — 사본을 만들면 한쪽만 고쳐지고 둘 다 맞아 보인다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        return refresh_runtime_routes(cur)


def clear_suite_writes(dsn: str) -> tuple[int, int]:
    """스위트가 **자기 실행 중에 만든 것**을 걷는다.

    ## 🔴 리허설이 자기 다음 실행을 막고 있었다

    R1 은 하루 한 번만 새 근거를 만든다. 그래서 두 번째 실행은
    *"오늘 이 매장에는 이미 기록이 있다"* 로 죽고, 처방은 **DB 통째 재생성**이었다.
    시연 전날 두 번 돌려 보는 것이 큰 일이 된다는 뜻이다.

    🔒 **시드가 만든 3건은 건드리지 않는다.** 케이스는 `source_ref` 접두사로 가르며,
       그 판단은 시드가 쓰는 것과 **같은 함수**(`purge_foreign_cases`)가 한다 —
       사본을 만들면 접두사가 바뀔 때 한쪽만 따라간다.

    ⚠️ 관찰 기록(`margin_snapshots`·`margin_exceptions`)은 시드가 만들지 않는다
       (실측: 시드 스크립트에 그 이름이 0건, 리셋 직전 DB 에 각 1행 — 리허설 것이다).
       근무표(`schedule_*`·`work_sessions`·`attendance_records`)도 마찬가지다.
       그래서 테넌트 단위로 지워도 시연 데이터가 상하지 않는다.

    ⚠️ **점검·업무 지시는 지우지 않는다.** 그쪽은 시드가 만든다(수성점 업무 4건) —
       함께 지우면 시연 화면이 비고, 그 빈 화면은 오류가 아니라 **정상처럼 보인다.**

    🔴 **리허설 메뉴는 시연 화면에 떠 있었다** (2026-08-25 실측). R1 이 만드는
       `REHEARSAL-<타임스탬프>` 는 이름이 매번 달라 누적되고, 수성점 마진표 12줄 중
       **5줄이 `리허설 적자메뉴`** 였다. 시드 검사는 자기 접두사만 세므로 못 본다 —
       센서를 조용하게 만드는 것과 데이터를 치우는 것은 다른 일이다.
    """
    cases = purge_foreign_cases(dsn)
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        rows = reset_margin_observations(cur)
        # 🔴 **주기는 주 단위로 유일하다.** 작성 화면이 고르게 해 주는 주는 앞으로
        #    4주뿐이라, 지우지 않으면 리허설은 네 번 돌고 나서 고를 주가 없어 멈춘다 —
        #    증상은 "옵션을 못 찾음" 이라 **제품 결함처럼 보이지 않는다**(실측 R5b).
        #
        # 🔴 **여기 있던 "시연 시드는 근무표를 만들지 않는다" 는 2026-08-25 에 거짓이
        #    됐다** (PLAN_56 Phase 7). 시드가 주간 근무표(배정 20건·위반 1건·공석)와
        #    근태 5건을 만들기 시작했다. 그대로 뒀다면 이 리셋이 **매 데모 실행 앞에서**
        #    그것을 지우고, spec 은 빈 보드를 보며 빨개졌을 것이다. 더 나쁜 쪽은 사람이
        #    리허설을 돌린 뒤 시연에 들어가는 경우다 — 비어 있는 것을 그때 본다.
        # 🔒 그래서 **시드가 만든 것만 남긴다.** 판별은 시드가 붙이는 멱등키 접두사와
        #    시드 직원 목록이다(리허설이 만드는 주기·직원은 다른 값이라 그대로 지워진다).
        seeded_cycles = [
            str(row[0])
            for row in cur.execute(
                "SELECT id FROM schedule_cycles WHERE tenant_id=%s AND idempotency_key LIKE %s",
                (DEV_TENANT_ID, f"{SEED_CYCLE_PREFIX}%"),
            ).fetchall()
        ]
        rows += reset_schedules(cur, keep_cycles=seeded_cycles, keep_staff=DEMO_STAFF_IDS)
        rows += reset_rehearsal_menus(cur)
        # ⚠️ 업무 지시는 **시드 것만** 남긴다 — 릴레이가 만든 한 건이 실행마다
        #    쌓이면 같은 제목이 둘이 되어 `strict mode violation` 으로 죽는다.
        rows += reset_relay_tasks(cur, keep_titles=SEED_TASK_TITLES)
    return cases, rows


def main() -> int:
    dsn = _dsn()
    # 🔒 **어느 DB 인지 찍는다.** 리셋이 엉뚱한 DB 에서 0건을 닫고 조용히 성공하는 것이
    #    가장 알아채기 어려운 실패다(0건과 못 찾은 것이 같은 모양이다).
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        named = cur.fetchone()
        if named is None:
            raise RuntimeError("현재 DB 이름을 읽지 못했다. 어느 DB 인지 모른 채 리셋하지 않는다")
        database = named[0]
    closed = cancel_abandoned_runs(dsn)
    routes = refresh_routes(dsn)
    cases, rows = clear_suite_writes(dsn)
    print(
        f"시연 E2E 리셋 — {database}: 버려진 실행 {closed}건 취소"
        f" · 실행 아티팩트 핀 {routes}행 갱신"
        f" · 스위트가 만든 케이스 {cases}건 · 관찰·근무표 {rows}행 정리."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
