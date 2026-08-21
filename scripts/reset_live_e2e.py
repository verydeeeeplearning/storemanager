"""실 백엔드 E2E 의 출발 상태를 만든다 — 라이브 스위트 전용 (PLAN_53 Phase 7).

## 🔒 뒤에서 치우지 않고 **앞에서 지운다**

teardown 으로 정리하면 크래시한 실행은 정리를 하지 않고, 다음 실행은 남은 쓰레기 위에서
시작한다. 그때 스위트는 *"내가 만든 매장"* 과 *"지난번이 남긴 매장"* 을 구별하지 못한다 —
그러면 초록이 상태에 대한 진술이 아니라 **운에 대한 진술**이 된다.
그래서 이 스크립트는 globalSetup 에서 **시작 전에** 돌고, 종료 시에는 아무것도 하지 않는다.

## 지우는 것 / 남기는 것

| 지운다 | 남긴다 |
|---|---|
| `stores` 중 이름이 접두사로 시작하는 것 | 시드 매장(`성수점`)·테넌트·멤버십·동의 |
| `billing_subscriptions` 의 dev 테넌트 행 | 다른 테넌트의 모든 것 |
| F05 관찰 근거와 그것이 만든 카드 | 수기 입력(`sales`·`menu_costs`) |

`billing_subscriptions` 를 지우는 이유: 결제 상태는 **테넌트 단위이고 한 번 ACTIVE 면
계속 ACTIVE** 다(`UNIQUE (tenant_id)`). 지우지 않으면 *"미결제라 확정이 잠긴다"* 를
검증하는 테스트가 **두 번째 실행부터 영원히 통과할 수 없다** — 그리고 그 실패는
"기능이 깨졌다" 처럼 보인다.

## 🔒 접두사는 인자로 받고, 없으면 거부한다

접두사를 이 파일에 박아 두면 TS 쪽과 두 출처가 되고, 한쪽만 바뀌면 **아무것도 지우지
않으면서 조용히 성공**한다(지울 게 없는 것과 못 찾는 것이 같은 모양이다).
그래서 호출자가 넘기고, 여기서는 **빈 값·너무 짧은 값을 거부**한다 — 오타 하나가
시드 매장까지 지우는 일이 없어야 한다.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.run_local_dev_api import DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402

ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"

#: 접두사 최소 길이. 짧은 접두사는 시드 매장까지 삼킬 수 있다.
MIN_PREFIX_LEN = 6


class UnsafeReset(SystemExit):
    """지우는 범위가 확실하지 않다 — 아무것도 하지 않고 멈춘다."""


def guard_dsn(dsn: str) -> None:
    """pytest 공유 DB(`storeos`)를 건드리지 않는다 — `seed_local_dev` 와 같은 규칙."""
    if not dsn.rsplit("/", 1)[-1].startswith("storeos_dev"):
        raise UnsafeReset(f"거부: {dsn!r} 은 dev DB 가 아니다 — pytest 공유 DB 를 덮어쓸 수 있다")


def guard_prefix(prefix: str) -> str:
    cleaned = prefix.strip()
    if len(cleaned) < MIN_PREFIX_LEN:
        raise UnsafeReset(
            f"거부: 접두사 {prefix!r} 이 너무 짧다(최소 {MIN_PREFIX_LEN}자) — "
            "넓은 접두사는 시드 매장까지 지운다"
        )
    if "%" in cleaned or "_" in cleaned:
        # LIKE 와일드카드가 섞이면 지우는 범위가 접두사가 아니게 된다.
        raise UnsafeReset(f"거부: 접두사 {prefix!r} 에 LIKE 와일드카드(%, _)가 있다")
    return cleaned


#: 지우려면 잠깐 내려야 하는 append-only 트리거 — (표, 트리거 이름).
#: ⚠️ 이름을 손으로 적는다. 이름이 바뀌면 `ALTER TABLE` 이 즉시 에러를 내므로 조용히
#:    빗나가지 않는다(그 편이, 못 지운 채 성공하는 것보다 낫다).
_APPEND_ONLY = (
    ("manager_case_events", "manager_case_event_append_only"),
    ("manager_case_links", "manager_case_link_append_only"),
    ("margin_exceptions", "margin_observation_append_only"),
    ("margin_snapshots", "margin_observation_append_only"),
)


def _reset_margin_evidence(cur: Any) -> int:
    """F05 관찰 기록과 그것이 만든 알림함 카드를 지운다 (PLAN_54 C2 Phase 7).

    🔒 **`>= 1` 단언으로는 완주를 증명하지 못한다.** 지난 실행이 남긴 스냅샷 하나가
       있으면, 이번 실행의 버튼이 아무 일도 하지 않아도 그 단언은 통과한다. 출발
       상태를 비우는 것이 그 모호함을 없애는 유일한 방법이다.

    ⚠️ **제품 규칙을 일부러 한 번 벗어난다.** 이 표들은 append-only 라 트리거가 DELETE 를
       무조건 거부한다 — 그 거부에는 `session_user <> 'app'` 같은 관리자 예외가 없다
       (INSERT 검증 트리거에는 있다). 그래서 지우려면 트리거를 잠깐 내려야 한다.
       그것이 이 스크립트가 **테스트 전용이고 dev DB 로 못박혀 있는** 이유다.

    🔒 매출·원가 입력(`sales`·`menu_costs`)은 **지우지 않는다.** 수기 입력은 멱등이라
       재실행이 같은 결과를 내고, 지우면 시드가 만든 다른 화면까지 흔든다.
    """
    f05_cases = (
        "SELECT case_id FROM manager_cases WHERE tenant_id=%s AND feature_id='F05'",
        (DEV_TENANT_ID,),
    )
    removed = 0
    for table, trigger in _APPEND_ONLY:
        cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
    try:
        for table in ("manager_case_events", "manager_case_links"):
            cur.execute(
                f"DELETE FROM {table} WHERE tenant_id=%s AND case_id IN ({f05_cases[0]})",
                (DEV_TENANT_ID, *f05_cases[1]),
            )
        for sql in (
            "DELETE FROM manager_cases WHERE tenant_id=%s AND feature_id='F05'",
            "DELETE FROM margin_exceptions WHERE tenant_id=%s",
            "DELETE FROM margin_snapshots WHERE tenant_id=%s",
        ):
            cur.execute(sql, (DEV_TENANT_ID,))
            removed += cur.rowcount
    finally:
        # 🔒 `finally` 다. 중간에 실패해도 append-only 보호가 내려간 채로 남으면 안 된다.
        for table, trigger in _APPEND_ONLY:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
    return removed


def reset(dsn: str, prefix: str) -> tuple[int, int, int, int]:
    """(지운 매장 수, 지운 구독 수, 지도검색 스탬프 교정 수, 지운 F05 관찰 근거 수)."""
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        # 🔒 매장보다 **먼저** 지운다 — 관찰 기록은 `stores` 를 참조하므로 순서가 뒤집히면
        #    FK 위반으로 리셋 자체가 죽는다(그리고 그 실패는 "기능이 깨졌다"처럼 보인다).
        evidence = _reset_margin_evidence(cur)
        # 🔴 **매장의 자식 행을 먼저 지운다.** 마진 완주(C2 Phase 7)가 이 스위트가 만든
        #    매장에 `sales`·`menu_costs` 를 남기는데, 그것들이 `stores` 를 참조하므로
        #    그대로 두면 아래 삭제가 FK 위반으로 죽는다 — 그리고 그 실패는 리셋이 아니라
        #    **제품이 깨진 것처럼** 보인다(2026-08-22 실측).
        # 🔒 시드 매장의 입력은 건드리지 않는다. 같은 `id <> %s` 조건으로 제외한다.
        doomed = "SELECT id FROM stores WHERE tenant_id=%s AND name LIKE %s AND id <> %s"
        for table in ("sales", "menu_costs"):
            cur.execute(
                f"DELETE FROM {table} WHERE tenant_id=%s AND store_id IN ({doomed})",
                (DEV_TENANT_ID, DEV_TENANT_ID, f"{prefix}%", DEV_STORE_ID),
            )
        # 🔒 시드 매장은 이름이 아니라 **id 로** 제외한다. 누군가 시드 매장 이름을
        #    접두사와 겹치게 바꿔도 지워지지 않는다.
        cur.execute(
            "DELETE FROM stores WHERE tenant_id=%s AND name LIKE %s AND id <> %s",
            (DEV_TENANT_ID, f"{prefix}%", DEV_STORE_ID),
        )
        stores = cur.rowcount
        cur.execute("DELETE FROM billing_subscriptions WHERE tenant_id=%s", (DEV_TENANT_ID,))
        subscriptions = cur.rowcount

        # 🔒 **시드 매장이 "영원히 검색 중" 으로 남지 않게 한다.**
        #    `map_search_attempted_at` 이 NULL 이면 등록 보드가 5초마다 `router.refresh()`
        #    를 돌리고, 그 새로고침이 **사용자가 타이핑하던 상호·주소를 지운다.**
        #    (실측 2026-08-20 — 이 스위트가 첫 실행에서 60초 동안 등록 버튼을 못 눌렀다.)
        #
        #    `seed_local_dev.py` 는 이제 스탬프를 찍지만, **이미 시드된 DB** 는 그대로다.
        #    다시 시드해도 `ON CONFLICT (id) DO NOTHING` 이라 고쳐지지 않으므로 여기서
        #    교정한다. 값을 만들어 내는 것이 아니라, raw INSERT 가 건너뛴 사실
        #    ("검색을 시도했다")을 뒤늦게 적는 것이다.
        cur.execute(
            "UPDATE stores SET map_search_attempted_at=now() "
            "WHERE tenant_id=%s AND map_search_attempted_at IS NULL",
            (DEV_TENANT_ID,),
        )
        stamped = cur.rowcount
    return stores, subscriptions, stamped, evidence


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "사용: uv run python scripts/reset_live_e2e.py <매장이름접두사> [admin-dsn]",
            file=sys.stderr,
        )
        return 2
    prefix = guard_prefix(argv[1])
    dsn = argv[2] if len(argv) > 2 else ADMIN_DSN
    guard_dsn(dsn)

    stores, subscriptions, stamped, evidence = reset(dsn, prefix)
    print(
        f"라이브 E2E 리셋 — 매장 {stores}건 · 구독 {subscriptions}건 삭제 "
        f"· F05 관찰 근거 {evidence}건 삭제 "
        f"· 지도검색 스탬프 교정 {stamped}건 (접두사 {prefix!r})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
