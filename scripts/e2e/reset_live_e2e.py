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

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.dev.run_local_dev_api import (  # noqa: E402
    DEV_ACTOR_ID,
    DEV_INVITEE_ACTOR_ID,
    DEV_STAFF_B_ACTOR_ID,
    DEV_STAFF_B_STORE_ID,
    DEV_STORE_ID,
    DEV_TENANT_ID,
    LOCAL_DEV_DATABASES,
    refresh_runtime_routes,
)
from scripts.e2e import hq04_staff_b_probe as hq04_fixture  # noqa: E402
from scripts.e2e.hq02_distribution_probe import STORE_B_NAME  # noqa: E402

# 🔴 라이브 E2E 는 **자기 DB** 를 쓴다 — 데모(`storeos_dev`)와 섞이면 서로를 지운다.
ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_live"

#: 접두사 최소 길이. 짧은 접두사는 시드 매장까지 삼킬 수 있다.
MIN_PREFIX_LEN = 6


class UnsafeReset(SystemExit):
    """지우는 범위가 확실하지 않다 — 아무것도 하지 않고 멈춘다."""


def guard_dsn(dsn: str) -> None:
    """pytest 공유 DB(`storeos`)를 건드리지 않는다 — `seed_local_dev` 와 같은 규칙."""
    try:
        database = psycopg.conninfo.conninfo_to_dict(dsn).get("dbname")
    except psycopg.ProgrammingError:
        raise UnsafeReset("거부: 올바른 PostgreSQL 연결 정보가 아니다") from None
    if database not in LOCAL_DEV_DATABASES:
        raise UnsafeReset("거부: dev DB 가 아니다 — pytest 공유 DB 를 덮어쓸 수 있다")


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
            *_MARGIN_OBSERVATION_DELETES,
        ):
            cur.execute(sql, (DEV_TENANT_ID,))
            removed += cur.rowcount
    finally:
        # 🔒 `finally` 다. 중간에 실패해도 append-only 보호가 내려간 채로 남으면 안 된다.
        for table, trigger in _APPEND_ONLY:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
    return removed


#: F05 관찰 기록 — 이 둘만 지우면 *"오늘 이미 기록했다"* 가 풀린다.
#: 🔒 `manager_cases` 는 여기 없다. 그것을 함께 지우면 **시연 시드의 마진 카드**까지
#:    사라진다(테넌트 단위 삭제라 시드 것과 리허설 것을 구별하지 못한다).
_MARGIN_OBSERVATION_DELETES = (
    "DELETE FROM margin_exceptions WHERE tenant_id=%s",
    "DELETE FROM margin_snapshots WHERE tenant_id=%s",
)


#: 리허설이 마진 화면에서 만드는 메뉴의 접두사. 🔒 **정본은 `relay.spec.ts` 다** —
#:    거기서 `REHEARSAL-${Date.now()}` 로 만든다(이름이 매번 달라 누적된다).
REHEARSAL_MENU_PREFIX = "REHEARSAL-"

#: spec 이 마진 폼으로 심는 메뉴 코드의 접두사 — **전부**.
#:
#: 🔴 **2026-08-26: 이 목록이 하나뿐이라 순위가 뒤집혀 있었다.** 위 리허설 접두사는
#:    2026-08-25 에 등재됐는데, 같은 폼에 심는 두 번째 생산자
#:    (`capture/screens.spec.ts` 의 `DEMO-LATTE` — 원가 5,200 · 판매가 4,500)는 이름이
#:    *"리허설"* 이 아니라 이 목록에 못 들어왔다. 캡처를 돌릴 때마다 `menu_costs` 가
#:    쌓여(실측 26행) 수성점이 **62.5%** 로 내려앉았고, 시나리오가 *"제일 걸린다"* 고
#:    말하는 칠곡점(63.1%)보다 **낮아졌다** — 시연의 이야기가 데이터와 어긋난 상태였다.
#:
#: 🔒 목록이 자기 크기를 모르는 것이 병이었으므로, 이제 **생산자에서 역추적하는 센서**가
#:    이 값을 지킨다(`test/unit/test_demo_menu_cleanup.py`). 세 번째 spec 이 생기면
#:    거기서 빨개진다 — 이 주석을 읽어 주기를 기대하지 않는다.
SPEC_MENU_PREFIXES: tuple[str, ...] = (REHEARSAL_MENU_PREFIX, "DEMO-LATTE")

#: 그 메뉴가 남기는 행. ⚠️ 셋을 함께 지운다 — 하나만 지우면 마진표에서 사라지는 대신
#:    *"원가 없음"* 이나 *"판매 기록 없음"* 으로 **모양만 바뀐다.**
_REHEARSAL_MENU_DELETES: tuple[str, ...] = (
    "DELETE FROM sales WHERE menu_id LIKE %s",
    "DELETE FROM menu_variable_costs WHERE menu_id LIKE %s",
    "DELETE FROM menu_costs WHERE menu_id LIKE %s",
)


def reset_rehearsal_menus(cur: Any) -> int:
    """spec 이 마진 폼으로 심은 적자 메뉴를 걷는다 (PLAN_56 Phase 3 · PLAN_58 A0).

    🔴 **시연 화면에 실제로 떠 있었다** — 수성점 마진표 12줄 중 5줄이 `리허설 적자메뉴`
       였다(2026-08-25 실측). 이름에 타임스탬프가 들어가 실행마다 하나씩 쌓인다.

    🔴 **그리고 한 번 더 있었다** — 캡처 spec 의 `DEMO-LATTE` 26행이 수성점 마진을
       62.5% 로 끌어내려 시연 순위를 뒤집고 있었다(2026-08-26 실측). 그때는 증상이
       *"빈 화면"* 이 아니라 **"그럴듯한 다른 숫자"** 였다.

    🔒 접두사로만 지운다. 시드 메뉴(`americano` 등)는 이름이 겹치지 않는다.
    """
    removed = 0
    for prefix in SPEC_MENU_PREFIXES:
        for statement in _REHEARSAL_MENU_DELETES:
            cur.execute(statement, (prefix + "%",))
            removed += cur.rowcount
    return removed


def reset_margin_observations(cur: Any) -> int:
    """F05 관찰 기록만 지운다 — **카드는 건드리지 않고**.

    🔴 리허설 R1 은 하루 한 번만 새 근거를 만든다. 두 번째 실행은
       *"이미 8월 25일 14:28 에 기록한 근거입니다"* 로 죽고, 지금까지의 처방은
       **DB 를 통째로 다시 만드는 것**이었다(`docs/agents/e2e-control.md` §B 재생성 절차).

    ⚠️ 이 두 표는 append-only 라 트리거가 DELETE 를 **관리자에게도** 거부한다.
       잠깐 내리고 `finally` 로 반드시 되켠다.

    🔒 `_reset_margin_evidence`(라이브)와 **같은 SQL 목록**을 쓴다. 사본을 만들면
       다음에 한쪽만 고쳐지고 둘 다 맞아 보인다.
    """
    removed = 0
    guarded = [pair for pair in _APPEND_ONLY if pair[0].startswith("margin_")]
    for table, trigger in guarded:
        cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
    try:
        for sql in _MARGIN_OBSERVATION_DELETES:
            cur.execute(sql, (DEV_TENANT_ID,))
            removed += cur.rowcount
    finally:
        for table, trigger in guarded:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
    return removed


#: F07 재고·발주 증빙 표 — 전부 `f07_append_only` 트리거로 UPDATE/DELETE 가 막혀 있다
#: (`0056_f07_inventory_proposals.sql`). `_APPEND_ONLY`(F05)와 같은 이유로, 관리자 DSN
#: 으로 트리거를 잠깐 내려야 지울 수 있다 — `app` 롤에는 애초에 UPDATE/DELETE 권한이
#: 없다(REVOKE). `orders` 는 이 목록에 없다 — 평범한 표라 트리거 문제는 없지만, 지우는
#: **순서**는 이 표들과 얽혀 있다(아래 `_reset_inventory_evidence` 참조).
_F07_APPEND_ONLY = (
    "inventory_policies",
    "inventory_snapshots",
    "order_proposal_versions",
    "order_proposal_exports",
    "manual_order_attestations",
    "order_arrival_events",
)


def _reset_inventory_evidence(cur: Any, prefix: str) -> int:
    """F07 재고 정책·스냅샷·발주 제안·증빙과, 이 스위트의 매장이 남긴 알림함 카드를
    지운다 (PLAN_54 C7/M3 잔여, 2026-08-24 추가).

    🔴 **처음엔 `orders` 하나만 놓치는 줄 알았다.** `09`(재고→발주안→CSV)가 남긴
       `orders` 행이 다음 실행의 `DELETE FROM stores` 를 FK 위반으로 죽였는데, 고칠
       때마다 바로 다음 겹에서 **같은 모양으로 또 죽었다**(2026-08-24 실측 —
       `orders_...` → `order_proposal_versions_...` → `inventory_items_...` 순으로
       3 겹). 이 스위트가 만드는 매장을 참조하는 표가 `information_schema` 로 재 보니
       60여 개였고, 그중 지금 실제로 행이 있는 것(=지금 막는 것)만 넷이었다 — 나머지는
       아직 아무 spec 도 채운 적이 없어 무해하다. `store_map_candidates`·
       `store_onboarding_events` 는 이미 `ON DELETE CASCADE` 라 손댈 필요가 없다
       (같은 조회로 확인).

    🔒 **자식 → 부모 순서가 정답이다.** `order_proposal_exports`·
       `manual_order_attestations`·`order_arrival_events` 는 `order_proposal_versions`
       를 참조하고, 그것은 다시 `orders` 를 참조한다(`orders(tenant_id,id,store_id)`).
       `manager_case_events`·`manager_case_links` 는 `manager_cases` 를 참조한다 —
       `_reset_margin_evidence` 가 이미 F05 건은 지웠으므로 여기서 남는 것은 다른
       feature(F07 등)의 카드뿐이다. `inventory_items`·`inventory_policies`·
       `inventory_snapshots` 는 독립적으로 `stores` 만 참조한다.
    """
    doomed = "SELECT id FROM stores WHERE tenant_id=%s AND name LIKE %s AND id <> %s"
    doomed_args = (DEV_TENANT_ID, f"{prefix}%", DEV_STORE_ID)
    removed = 0
    for table in _F07_APPEND_ONLY:
        cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER f07_append_only")
    # 🔒 `manager_case_events`·`manager_case_links` 는 `_APPEND_ONLY`(F05 쪽)와 같은
    #    트리거를 쓴다 — 이름의 단일 출처를 유지하려고 그 튜플의 앞 두 항목을 그대로 쓴다.
    for table, trigger in _APPEND_ONLY[:2]:
        cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
    try:
        for table in (
            "order_proposal_exports",
            "manual_order_attestations",
            "order_arrival_events",
            "order_proposal_versions",
            "inventory_policies",
            "inventory_snapshots",
            "inventory_items",
            "orders",
        ):
            cur.execute(
                f"DELETE FROM {table} WHERE tenant_id=%s AND store_id IN ({doomed})",
                (DEV_TENANT_ID, *doomed_args),
            )
            removed += cur.rowcount
        doomed_cases = (
            f"SELECT case_id FROM manager_cases WHERE tenant_id=%s AND store_id IN ({doomed})"
        )
        for table in ("manager_case_events", "manager_case_links"):
            cur.execute(
                f"DELETE FROM {table} WHERE tenant_id=%s AND case_id IN ({doomed_cases})",
                (DEV_TENANT_ID, DEV_TENANT_ID, *doomed_args),
            )
            removed += cur.rowcount
        cur.execute(
            f"DELETE FROM manager_cases WHERE tenant_id=%s AND store_id IN ({doomed})",
            (DEV_TENANT_ID, *doomed_args),
        )
        removed += cur.rowcount
    finally:
        # 🔒 `finally` 다 — `_reset_margin_evidence` 와 같은 이유.
        for table in _F07_APPEND_ONLY:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER f07_append_only")
        for table, trigger in _APPEND_ONLY[:2]:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
    return removed


FOREIGN_DATA_OVERRIDE_ENV = "LIVE_E2E_ALLOW_FOREIGN_DATA"


#: F02 점검·업무 지시를 **자식 → 부모** 순으로 지운다 (PLAN_54 C5 Phase 7).
#:
#: 🔴 이 목록이 없던 동안 `07` 은 **한 번만** 초록이었다. 두 번째 실행에서 같은
#:    (매장·종류·영업일) 세션이 이미 있어 `operation_session_conflict` 409 가 났고,
#:    `beforeAll` 이 죽어 뒤 2건은 "실패" 가 아니라 **"실행된 적 없음"** 이 됐다.
#:    첫 초록은 코드가 아니라 **빈 DB 에 대한 진술**이었다.
#:
#: 🔒 순서를 바꾸면 FK 로 죽고, 그 실패는 리셋이 아니라 **제품이 깨진 것처럼** 보인다.
#:    `operation_sessions`·`operation_templates`·`staff_tasks` 는 `stores` 를 참조하므로
#:    **매장 삭제보다 앞**이어야 한다(`sales`·`menu_costs` 와 같은 이유).
#:
#: ⚠️ **여덟 중 일곱이 DELETE 를 거부한다.** F02 는 증빙·감사·템플릿 이력이 전부
#:    append-only 이고, 세션과 항목에는 별도의 `*_no_delete` 트리거가 있다. 지우려면
#:    `_APPEND_ONLY` 와 같은 방식으로 잠깐 내려야 한다 — 그것이 이 스크립트가 **테스트
#:    전용이고 dev DB 로 못박혀 있는** 이유다. `staff_tasks` 만 트리거가 없다.
_OPERATION_TABLES: tuple[tuple[str, str | None], ...] = (
    # HQ switch links reference both publication and old/new sessions.
    ("operation_session_replacements", "session_replacement_immutable"),
    # HQ receipt/review/draft and notification rows precede their declaration FK.
    ("hq_work_plan_publications", "hq_publication_immutable"),
    ("hq_work_plan_reviews", "hq_review_immutable"),
    ("hq_work_plan_drafts", None),
    ("declaration_acknowledgements", "declaration_acknowledgements_immutable"),
    # reset() commits each DELETE separately; the normal deferred target-set
    # guard must be restored after the local-only child/header cleanup too.
    ("declaration_distribution_targets", "distribution_target_changes_atomic"),
    ("declaration_distributions", "distribution_header_immutable"),
    ("operation_item_evidence", "operation_item_evidence_append_only"),
    ("operation_notification_previews", "operation_notification_previews_append_only"),
    ("operation_session_audit_events", "operation_session_audit_append_only"),
    ("operation_session_items", "operation_session_items_no_delete"),
    ("operation_sessions", "operation_sessions_no_delete"),
    ("work_plan_gates", "work_plan_gates_immutable"),
    ("operation_template_items", "operation_template_items_append_only"),
    ("operation_templates", "operation_templates_append_only"),
    ("staff_tasks", None),
)


def _reset_operations(cur: Any) -> int:
    """점검·업무 지시 흔적을 테넌트 단위로 지운다.

    ⚠️ **매장 단위로 좁히지 않는다.** `07` 이 쓰는 것은 시드 매장이고 그 매장은 삭제
       대상이 아니라, 접두사로 좁히면 정작 지워야 할 행이 남는다. 이 DB 는 라이브
       스위트 전용이므로(`storeos_live`) 테넌트 단위가 맞다 —
       `margin_exceptions`·`margin_snapshots` 가 같은 이유로 이미 그렇다.
    """

    removed = 0
    guarded = [(table, trigger) for table, trigger in _OPERATION_TABLES if trigger]
    for table, trigger in guarded:
        cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
    try:
        for table, _ in _OPERATION_TABLES:
            cur.execute(f"DELETE FROM {table} WHERE tenant_id=%s", (DEV_TENANT_ID,))
            removed += cur.rowcount
    finally:
        # 🔒 `finally` 다. 중간에 실패해도 append-only 보호가 내려간 채로 남으면 안 된다.
        for table, trigger in guarded:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
    return removed


#: F03 근무표 흔적 — (표, 내려야 할 트리거). **자식 → 부모 순서다**(FK).
#:
#: 🔴 **주기는 주 단위로 유일하다**(`UNIQUE (tenant_id, store_id, week_start)`). 그리고
#:    작성 화면이 고르게 해 주는 주는 앞으로 4주뿐이다. 지우지 않으면 이 스위트는 **네 번
#:    돌고 나서** 고를 주가 없어 멈추는데, 그 증상은 "고를 수 있는 주가 없습니다" 라는
#:    정상 문구라서 **제품 결함처럼 보이지 않고 그냥 통과하지 않는다.**
#:
#: ⚠️ **여덟 개는 append-only 다.** F03 은 근무표 이력이 곧 노동 근거라 지울 수 없게
#:    막혀 있다 — `_OPERATION_TABLES` 와 같은 방식으로 잠깐 내린다.
#:
#: 🔴 **`work_sessions`·`attendance_records` 는 2026-08-24 추가** — 트리거 보호가 없는데도
#:    이 목록 밖이라 지워지지 않고 있었다. M5② 출퇴근 테스트가 실 Postgres 에 남기는
#:    행이라, 이 둘을 빼면 "출발 상태에는 근무표가 하나도 없다" 가 **이전 실행이 만든
#:    `attendance_records` 1건 때문에** 재실행마다 빨개진다 — 그 실패는 코드 결함이 아니라
#:    이 스크립트가 자기 스위트가 만든 흔적을 못 지운 것이다(2026-08-24 실측).
_SCHEDULE_TABLES: tuple[tuple[str, str | None], ...] = (
    ("schedule_confirmations", "schedule_confirmations_append_only"),
    ("schedule_approval_runtime_links", "schedule_approval_runtime_links_append_only"),
    ("schedule_approval_preparations", "schedule_approval_preparations_append_only"),
    ("schedule_vacancy_artifacts", "schedule_vacancy_artifacts_append_only"),
    ("schedule_vacancies", "schedule_vacancies_append_only"),
    ("schedule_availability_versions", "schedule_availability_versions_append_only"),
    ("schedule_draft_versions", "schedule_draft_versions_append_only"),
    ("schedule_cycles", "schedule_cycle_cas_only"),
    ("work_sessions", None),
    ("attendance_records", None),
)


def _columns(cur: Any, table: str) -> set[str]:
    """그 표의 컬럼 이름들 — **DB 에게 묻는다.**

    🔴 처음엔 `_CYCLE_SCOPED_TABLES` 라는 손으로 적은 집합을 뒀다. 그것은
       *"두 곳을 함께 고쳐라"* 를 요구하는 목록이고, 이 레포는 그런 목록이
       **스스로를 셀 수 없다**는 것을 이미 겪었다(`[[sync-list-cannot-count-itself]]`).
       컬럼이 하나 추가되면 목록은 조용히 낡고, 그 표에서만 보존이 안 먹는다 —
       부분 삭제는 빈 화면보다 진단이 어렵다.
    🥇 질의 한 번이면 드리프트가 **구조적으로 불가능**해진다.
    """
    cur.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s",
        (table,),
    )
    return {str(row[0]) for row in cur.fetchall()}


def reset_schedules(
    cur: Any,
    *,
    keep_cycles: Sequence[str] = (),
    keep_staff: Sequence[str] = (),
) -> int:
    """근무표 주기·초안·가용시간·확정 준비·근태를 테넌트 단위로 지운다 (PLAN_54 C6 Phase 7).

    🔒 **`graph_runs` 는 건드리지 않는다.** 확정 요청이 만드는 run 행은 남지만, 이 스위트의
       판정은 전부 `schedule_approval_runtime_links` 를 지나므로 남은 run 은 어떤 단언도
       흔들지 못한다. 반대로 `graph_runs` 를 지우려면 이벤트·체크포인트·정책 스냅샷까지
       따라가야 하고, 그 경로에는 **감사 불변식**이 걸려 있다 — 테스트 편의로 내릴 종류의
       보호가 아니다.

    ## 🔴 `keep_*` 가 왜 생겼나 (PLAN_56 Phase 7, 2026-08-25)

    호출부에 *"시연 시드는 근무표를 만들지 않는다(실측: `schedule_` 0건)"* 라고 적혀
    있었고, 그 사실 위에서 테넌트 전체를 지웠다. **그 사실이 그날 거짓이 됐다** — 시드가
    주간 근무표(배정 20건·위반 1건·공석 1자리)와 근태 5건을 만들기 시작했다.

    그대로 뒀다면 데모 스위트의 `reset` 프로젝트가 **매 실행 앞에서 시연 근무표를 지우고**,
    그 뒤 spec 은 빈 보드를 보며 빨개졌을 것이다. 더 나쁜 쪽은 사람이 손으로 리허설을
    돌린 뒤 시연에 들어가는 경우다 — 화면이 비어 있는 것을 **그때** 보게 된다.

    🔒 보존 대상을 **표마다 DB 에게 물어** 고른다(`_columns`) — 손으로 적은 목록은
       컬럼이 바뀔 때 조용히 낡고, 그 표에서만 보존이 안 먹는다.

    ⚠️ 라이브 스위트(`storeos_live`)는 기본값 그대로 전부 지운다. 그 DB 에는 시연 시드가
       없고, 있으면 안 된다(`test_the_live_suite_and_the_demo_do_not_share_a_database`).
    """

    removed = 0
    cycles = list(keep_cycles)
    staff = list(keep_staff)
    guarded = [(table, trigger) for table, trigger in _SCHEDULE_TABLES if trigger]
    for table, trigger in guarded:
        cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
    try:
        for table, _ in _SCHEDULE_TABLES:
            where = "tenant_id=%s"
            params: list[Any] = [DEV_TENANT_ID]
            # 🔒 표마다 **연결 컬럼이 다르다.** 하나로 뭉뚱그리면 어떤 표에서는 조건이
            #    조용히 무시되고 거기서만 시드가 지워진다 — 부분 삭제는 빈 화면보다
            #    진단이 어렵다(`schedule_cycles` 만 남고 초안이 사라지면 보드는
            #    "초안 없음" 이라고 **정상적으로** 말한다).
            columns = _columns(cur, table) if (cycles or staff) else set()
            if cycles and table == "schedule_cycles":
                where += " AND id <> ALL(%s::uuid[])"
                params.append(cycles)
            elif cycles and "cycle_id" in columns:
                where += " AND (cycle_id IS NULL OR cycle_id <> ALL(%s::uuid[]))"
                params.append(cycles)
            elif staff and "staff_id" in columns:
                where += " AND (staff_id IS NULL OR staff_id <> ALL(%s::text[]))"
                params.append(staff)
            cur.execute(f"DELETE FROM {table} WHERE {where}", tuple(params))
            removed += cur.rowcount
    finally:
        # 🔒 `finally` 다. 중간에 실패해도 append-only 보호가 내려간 채 남으면 안 된다.
        for table, trigger in guarded:
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
    return removed


def reset_relay_tasks(cur: Any, *, keep_titles: Sequence[str]) -> int:
    """릴레이가 만든 **업무 지시**를 지운다 (PLAN_56 Phase 8).

    🔴 데모 리셋은 업무 지시를 일부러 남긴다 — 그쪽은 시드가 만드는 시연 자산이라
       지우면 화면이 비고, **그 빈 화면은 오류가 아니라 정상처럼 보인다.** 그런데
       릴레이도 하나를 만들고, 그것이 실행마다 쌓인다. 캡처를 두 번 돌리자 같은 제목이
       두 줄이 되어 `strict mode violation` 으로 죽었다 — 원인이 증상을 안 닮는다.

    🥇 그래서 **허용 목록의 차집합**을 지운다(`[[register-gaps-as-sensors]]`).
       제목을 여기 적지 않고 시드에게 받는다 — 시드가 제목을 바꾸면 함께 움직인다.

    🔒 `keep_titles` 가 비면 **아무것도 하지 않는다.** 빈 목록의 차집합은 전부이고,
       그러면 이 함수가 시연 자산을 통째로 지운다.
    """
    if not keep_titles:
        return 0
    cur.execute(
        "DELETE FROM staff_tasks WHERE tenant_id=%s AND title <> ALL(%s::text[])",
        (DEV_TENANT_ID, list(keep_titles)),
    )
    return int(cur.rowcount)


def guard_foreign_stores(count: int, *, allow: bool) -> None:
    """🔴 **이 DB 를 다른 세션의 데모가 쓰고 있으면 멈춘다** (실측 2026-08-22, 두 번).

    라이브 리셋은 `billing_subscriptions` 와 F05 관찰 근거를 **테넌트 단위로** 지운다.
    매장 단위로 좁힐 수 없다 — 구독은 테넌트 것이고, 스위트 01 이 "미결제" 를 전제한다.
    즉 라이브 스위트와 데모는 이 DB 를 **구조적으로 공유할 수 없다.**

    나는 이 사실을 문서로 알고도 두 번 지웠다. **아는 것은 가드가 아니다.**
    """

    if count <= 0 or allow:
        return
    raise SystemExit(
        "\n".join(
            (
                f"거부: 이 DB 에 이 스위트가 만들지 않은 매장이 {count}건 있다 "
                "— 다른 세션의 데모일 가능성이 높다.",
                "  라이브 리셋은 구독·F05 근거를 테넌트 단위로 지우므로 그 데이터를 파괴한다.",
                "  · 권장: 라이브 스위트를 별도 DB 로 돌린다(두 번째 인자로 DSN 을 준다).",
                f"  · 정말 지우려면: {FOREIGN_DATA_OVERRIDE_ENV}=1",
            )
        )
    )


def _hq04_staff_b_cleanup_ready(cur: Any, prefix: str) -> bool:
    """Refuse identity collisions; repeat this preflight in the deletion transaction."""
    prefix = guard_prefix(prefix)
    if DEV_STAFF_B_STORE_ID == DEV_STORE_ID:
        raise UnsafeReset("거부: HQ04 staff B cleanup cannot target the seed store")
    cur.execute(
        "SELECT tenant_id::text,name FROM stores WHERE id=%s FOR UPDATE", (DEV_STAFF_B_STORE_ID,)
    )
    store = cur.fetchone()
    if store is None or not (store[1] or "").startswith(prefix):
        return False
    if store != (DEV_TENANT_ID, STORE_B_NAME) or not store[1].startswith("E2E-LIVE-"):
        raise UnsafeReset("거부: HQ04 staff B store identity collision")
    cur.execute(
        "SELECT tenant_id::text,store_id::text,role FROM users WHERE id=%s FOR UPDATE",
        (DEV_STAFF_B_ACTOR_ID,),
    )
    user = cur.fetchone()
    cur.execute(
        "SELECT id::text,tenant_id::text,user_id,store_id::text,role,status "
        "FROM tenant_memberships WHERE user_id=%s OR id=%s ORDER BY id FOR UPDATE",
        (DEV_STAFF_B_ACTOR_ID, hq04_fixture.MEMBERSHIP_ID),
    )
    memberships = cur.fetchall()
    cur.execute(
        "SELECT id::text,tenant_id::text,staff_id,name,role "
        "FROM staff WHERE staff_id=%s OR id=%s ORDER BY id FOR UPDATE",
        (DEV_STAFF_B_ACTOR_ID, hq04_fixture.STAFF_ROW_ID),
    )
    staff = cur.fetchall()
    if user is None and not memberships and not staff:
        return False
    expected_member = (
        hq04_fixture.MEMBERSHIP_ID,
        DEV_TENANT_ID,
        DEV_STAFF_B_ACTOR_ID,
        DEV_STAFF_B_STORE_ID,
        "staff",
    )
    if (
        user != (DEV_TENANT_ID, DEV_STAFF_B_STORE_ID, "staff")
        or len(memberships) != 1
        or memberships[0][:5] != expected_member
        or memberships[0][5] not in {"active", "revoked"}
        or staff
        != [
            (
                hq04_fixture.STAFF_ROW_ID,
                DEV_TENANT_ID,
                DEV_STAFF_B_ACTOR_ID,
                hq04_fixture.STAFF_NAME,
                "staff",
            )
        ]
    ):
        raise UnsafeReset("거부: HQ04 staff B account identity collision or incomplete fixture")
    return True


def _reset_hq04_staff_b(cur: Any, prefix: str) -> int:
    """Delete only the fixed fixture, atomically even on reset's autocommit connection."""
    with cur.connection.transaction():
        if not _hq04_staff_b_cleanup_ready(cur, prefix):
            return 0
        statements = (
            (
                "DELETE FROM tenant_memberships WHERE id=%s AND tenant_id=%s AND user_id=%s "
                "AND store_id=%s AND role='staff' AND status IN ('active','revoked')",
                (
                    hq04_fixture.MEMBERSHIP_ID,
                    DEV_TENANT_ID,
                    DEV_STAFF_B_ACTOR_ID,
                    DEV_STAFF_B_STORE_ID,
                ),
            ),
            (
                "DELETE FROM staff WHERE id=%s AND tenant_id=%s AND staff_id=%s "
                "AND name=%s AND role='staff'",
                (
                    hq04_fixture.STAFF_ROW_ID,
                    DEV_TENANT_ID,
                    DEV_STAFF_B_ACTOR_ID,
                    hq04_fixture.STAFF_NAME,
                ),
            ),
            (
                "DELETE FROM users WHERE id=%s AND tenant_id=%s AND store_id=%s AND role='staff'",
                (DEV_STAFF_B_ACTOR_ID, DEV_TENANT_ID, DEV_STAFF_B_STORE_ID),
            ),
        )
        for statement, parameters in statements:
            cur.execute(statement, parameters)
            if cur.rowcount != 1:
                raise UnsafeReset("거부: HQ04 staff B fixture changed during cleanup")
    return 3


def _reset_return_evidence(cur: Any, prefix: str) -> None:
    """Remove only this browser suite's synthetic return requests, including replacements."""
    prefix = guard_prefix(prefix)
    with cur.connection.transaction():
        cur.execute(
            "SELECT request_id FROM store_offboarding_requests WHERE tenant_id=%s "
            "AND requested_by=%s AND authority_ref IN (%s,%s) AND store_id IN "
            "(SELECT id FROM stores WHERE tenant_id=%s AND (id=%s OR name LIKE %s)) "
            "FOR UPDATE",
            (
                DEV_TENANT_ID,
                DEV_ACTOR_ID,
                "synthetic://local-return-acceptance",
                "synthetic://return-before-policy-source",
                DEV_TENANT_ID,
                DEV_STORE_ID,
                f"{prefix}%",
            ),
        )
        request_ids = [row[0] for row in cur.fetchall()]
        if not request_ids:
            return
        # Append-only exceptions stay inside this guarded fixture transaction.
        for table in ("store_offboarding_events", "store_offboarding_manifest_items"):
            cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {table}_append_only")
        for table in (
            "store_return_artifacts",
            "store_offboarding_events",
            "store_offboarding_manifest_items",
            "store_offboarding_requests",
        ):
            cur.execute(
                f"DELETE FROM {table} WHERE tenant_id=%s AND request_id=ANY(%s::uuid[])",
                (DEV_TENANT_ID, request_ids),
            )
        for table in ("store_offboarding_events", "store_offboarding_manifest_items"):
            cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {table}_append_only")


def reset(dsn: str, prefix: str) -> tuple[int, int, int, int, int, int, int, int, int, int]:
    """(매장, 구독, 스탬프 교정, F05 근거, 초대 흔적, 시드매장 활성화, F02 흔적, F03 흔적,
    라우트 갱신, F07 흔적) 각 건수."""
    prefix = guard_prefix(prefix)
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        # 🔒 **아무것도 지우기 전에** 남의 데이터인지 먼저 본다. 뒤에 두면 이미 지운 뒤다.
        cur.execute(
            "SELECT count(*) FROM stores WHERE tenant_id=%s AND id <> %s AND name NOT LIKE %s",
            (DEV_TENANT_ID, DEV_STORE_ID, f"{prefix}%"),
        )
        counted = cur.fetchone()
        if counted is None:
            # count(*) 는 언제나 한 행을 준다. 없으면 조회 자체가 깨진 것이므로
            # 방어를 통과시키지 않고 지우기 전에 멈춘다.
            raise RuntimeError("남의 매장 수를 세지 못했다. 삭제를 중단한다")
        guard_foreign_stores(
            int(counted[0]),
            allow=os.environ.get(FOREIGN_DATA_OVERRIDE_ENV, "") == "1",
        )
        _hq04_staff_b_cleanup_ready(cur, prefix)
        _reset_return_evidence(cur, prefix)
        # 🔒 매장보다 **먼저** 지운다 — 관찰 기록은 `stores` 를 참조하므로 순서가 뒤집히면
        #    FK 위반으로 리셋 자체가 죽는다(그리고 그 실패는 "기능이 깨졌다"처럼 보인다).
        evidence = _reset_margin_evidence(cur)
        # 🔒 매장 삭제보다 **앞**이다 — 셋 다 `stores` 를 참조한다.
        operations = _reset_operations(cur)
        # 🔒 매장 삭제보다 **앞**이다 — 여덟 표 전부가 `stores` 를 참조한다.
        schedules = reset_schedules(cur)
        # 🔴 지우는 것이 아니라 **맞추는** 것이다 — 소스가 바뀌면 라우트가 낡는다.
        routes = refresh_runtime_routes(cur)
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
        # 🔴 F07(재고·발주) 증빙 사슬도 매장 삭제보다 **앞**이다 — `09` 가 남긴
        #    `orders`·`order_proposal_versions` 등이 그대로 있으면 아래 삭제가 FK 위반으로
        #    죽는다(2026-08-24 실측, `_reset_inventory_evidence` 참조).
        inventory_evidence = _reset_inventory_evidence(cur, prefix)
        _reset_hq04_staff_b(cur, prefix)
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

        # 🔴 **시드 매장을 "이미 등록된 매장" 으로 세운다** (실측 2026-08-22).
        #
        #    `04`(마진 완주)와 `05`(초대 완주)는 활성 매장을 전제한다. 그런데 그 상태를
        #    **이 스위트가 만든 적이 없다** — `seed_local_dev.py` 는 `STORE_DRAFT` 로 심고,
        #    `storeos_dev` 에서는 **데모 시드가** 그 매장을 ACTIVE 로 바꿔 놓았을 뿐이다.
        #    즉 `04` 는 자기 힘으로 초록이었던 것이 아니라 **다른 스위트의 데이터 덕분**이었고,
        #    DB 를 분리하자마자 둘 다 "전제 위반" 으로 터졌다.
        #
        # 🔒 이것이 상태를 지어내는 것이 아닌 이유: 이 매장은 시드가 raw INSERT 로 만든
        #    것이라 등록 흐름을 **탈 수가 없다**(등록은 새 매장을 만든다). 완주 검증은
        #    `02` 가 자기가 등록한 매장으로 따로 한다 — 여기서 세우는 것은 그 뒤 화면들이
        #    딛고 설 바닥이다.
        cur.execute(
            "UPDATE stores SET onboarding_state='STORE_ACTIVE', map_state='MATCH_CONFIRMED' "
            "WHERE tenant_id=%s AND id=%s AND onboarding_state <> 'STORE_ACTIVE'",
            (DEV_TENANT_ID, DEV_STORE_ID),
        )
        activated = cur.rowcount

        # 🔴 **초대받은 사람을 출발 상태로 되돌린다** (PLAN_54 C4 Phase 2).
        #    수락은 `users.tenant_id` 를 NOT NULL 단일값으로 박으므로, 남겨 두면 다음
        #    실행의 수락이 `already_in_another_tenant` 로 막힌다 — 그리고 그 실패는
        #    "초대 기능이 깨졌다" 처럼 보인다.
        # 🔒 순서는 자식 → 부모다. `staff` 를 먼저 지우려 하면 근무·근태가 참조 중일 때
        #    FK 로 죽고, 그 실패 역시 제품 결함처럼 보인다.
        invitee = 0
        for sql in (
            "DELETE FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s",
            "DELETE FROM staff WHERE tenant_id=%s AND staff_id=%s",
            "DELETE FROM users WHERE tenant_id=%s AND id=%s",
        ):
            cur.execute(sql, (DEV_TENANT_ID, DEV_INVITEE_ACTOR_ID))
            invitee += cur.rowcount
        # 🔒 이 스위트가 낸 초대만 지운다 — 발급자로 좁힌다. 테넌트 전체를 지우면
        #    같은 DB 를 쓰는 다른 세션의 초대까지 사라진다(실제로 그런 사고가 있었다).
        cur.execute(
            "DELETE FROM staff_invitations WHERE tenant_id=%s AND invited_by=%s",
            (DEV_TENANT_ID, DEV_ACTOR_ID),
        )
        invitee += cur.rowcount
    return (
        stores,
        subscriptions,
        stamped,
        evidence,
        invitee,
        activated,
        operations,
        schedules,
        routes,
        inventory_evidence,
    )


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "사용: uv run python scripts/e2e/reset_live_e2e.py <매장이름접두사> [admin-dsn]",
            file=sys.stderr,
        )
        return 2
    prefix = guard_prefix(argv[1])
    dsn = argv[2] if len(argv) > 2 else ADMIN_DSN
    guard_dsn(dsn)

    (
        stores,
        subscriptions,
        stamped,
        evidence,
        invitee,
        activated,
        operations,
        schedules,
        routes,
        inventory_evidence,
    ) = reset(dsn, prefix)
    print(
        f"라이브 E2E 리셋 — 매장 {stores}건 · 구독 {subscriptions}건 삭제 "
        f"· F05 관찰 근거 {evidence}건 삭제 "
        f"· 초대 흔적 {invitee}건 삭제 · 점검·업무 {operations}건 삭제 "
        f"· 근무표 {schedules}건 삭제 · 런타임 라우트 {routes}건 갱신 "
        f"· F07 재고·발주 증빙 {inventory_evidence}건 삭제 "
        f"· 시드매장 활성화 {activated}건 "
        f"· 지도검색 스탬프 교정 {stamped}건 (접두사 {prefix!r})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
