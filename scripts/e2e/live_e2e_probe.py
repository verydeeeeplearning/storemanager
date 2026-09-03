"""라이브 E2E 가 실 DB 에 무엇을 남겼는지 되읽는다 (PLAN_53 Phase 7).

## 왜 화면만으로 끝내지 않나

화면이 매장을 보여 주면 "DB 에 들어갔다"를 **추론**할 수는 있다 — fixture 가 꺼져 있고
BFF 가 `cache: 'no-store'` 이니 그 값은 어딘가 실재해야 한다. 하지만 추론은 추론이고,
`onboarding_state` 가 실제로 `STORE_ACTIVE` 인지는 **화면 문구가 아니라 컬럼**이 답한다.
화면은 "등록 완료" 라고 적는 조건이 따로 있고, 그 조건이 컬럼과 어긋나는 것이 정확히
우리가 잡고 싶은 종류의 결함이다.

## 출력

JSON 한 줄. 없으면 `null` 이 아니라 **빈 목록**이다 — "못 찾음"과 "0건"을 호출자가
구별할 수 있어야 하므로, 조회 자체가 실패하면 종료코드로 알린다.

    uv run python scripts/e2e/live_e2e_probe.py <매장이름접두사>
    {"stores": [{"name": "...", "onboarding_state": "STORE_ACTIVE", ...}],
     "margin": {"<store-id>": {"menu_costs": 1, "sales": 1, "snapshots": 1,
                               "exceptions": 1, "cases": 1}},
     "billing": "PAYMENT_ACTIVE", "billable_stores": 1}
"""

from __future__ import annotations

import json
import sys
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
    DEV_STORE_ID,
    DEV_TENANT_ID,
)
from scripts.e2e.reset_live_e2e import ADMIN_DSN, guard_dsn, guard_prefix  # noqa: E402

#: 마진 완주가 실제로 무엇을 남겼는지 (PLAN_54 C2 Phase 7). 표 → 그 표를 채우는 걸음.
_MARGIN_COUNTS = (
    # 수기 입력 — "직접 입력" 폼이 상류까지 갔는가.
    ("menu_costs", "SELECT store_id::text, count(*) FROM menu_costs WHERE tenant_id=%s GROUP BY 1"),
    ("sales", "SELECT store_id::text, count(*) FROM sales WHERE tenant_id=%s GROUP BY 1"),
    # 관찰 기록 — "근거로 남기기" 가 불변 근거를 만들었는가.
    (
        "snapshots",
        "SELECT store_id::text, count(*) FROM margin_snapshots WHERE tenant_id=%s GROUP BY 1",
    ),
    (
        "exceptions",
        "SELECT store_id::text, count(*) FROM margin_exceptions WHERE tenant_id=%s GROUP BY 1",
    ),
    # 알림함 — 그 근거가 점주가 볼 카드가 됐는가.
    (
        "cases",
        "SELECT store_id::text, count(*) FROM manager_cases "
        "WHERE tenant_id=%s AND feature_id='F05' GROUP BY 1",
    ),
)


def _margin_by_store(cur: object) -> dict[str, dict[str, int]]:
    """매장 id → {표: 행 수}. 🔒 값이 0 인 매장도 **키는 만든다** — "0건" 과 "매장을 못 찾음"
    을 호출자가 구별할 수 있어야 한다."""

    out: dict[str, dict[str, int]] = {}
    for label, sql in _MARGIN_COUNTS:
        cur.execute(sql, (DEV_TENANT_ID,))  # type: ignore[attr-defined]
        for store_id, count in cur.fetchall():  # type: ignore[attr-defined]
            # ⚠️ `menu_costs` 는 `store_id IS NULL`(테넌트 공통 원가)이 가능하다. 그것은
            #    매장이 아니므로 매장별 표에 넣지 않는다 — 넣으면 JSON 키가 `"null"` 인
            #    가짜 매장이 생기고, 호출자가 그것을 매장 id 로 착각할 수 있다.
            if store_id is None:
                continue
            out.setdefault(store_id, dict.fromkeys([name for name, _ in _MARGIN_COUNTS], 0))
            out[store_id][label] = count
    return out


def probe(dsn: str, prefix: str) -> dict[str, object]:
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id::text, name, address, map_state, onboarding_state FROM stores "
            "WHERE tenant_id=%s AND name LIKE %s ORDER BY name",
            (DEV_TENANT_ID, f"{prefix}%"),
        )
        stores = [
            {
                "id": row[0],
                "name": row[1],
                "address": row[2],
                "map_state": row[3],
                "onboarding_state": row[4],
            }
            for row in cur.fetchall()
        ]
        cur.execute(
            "SELECT state, billable_stores FROM billing_subscriptions WHERE tenant_id=%s",
            (DEV_TENANT_ID,),
        )
        billing = cur.fetchone()
        margin = _margin_by_store(cur)
        cur.execute(
            "SELECT store_id::text, case_id::text FROM manager_cases "
            "WHERE tenant_id=%s AND feature_id='F05' ORDER BY created_at, case_id",
            (DEV_TENANT_ID,),
        )
        case_ids: dict[str, list[str]] = {}
        for store_id, case_id in cur.fetchall():
            case_ids.setdefault(store_id, []).append(case_id)
        cur.execute(
            "SELECT id::text, name, address, map_state, onboarding_state FROM stores WHERE id=%s",
            (DEV_STORE_ID,),
        )
        seed_row = cur.fetchone()
        invitee = _invitee(cur)
        operations = _operations(cur)
        schedules = _schedules(cur)
        inventory = _inventory(cur)
        campaigns = _campaigns(cur)
        grants = _grants(cur)
    return {
        "stores": stores,
        # 🔒 시드 매장은 **접두사 목록 밖**이다. 그런데 dev 행위자의 멤버십이 이 매장에
        #    매여 있어서(`seed_local_dev.py` 가 매장 범위 행을 만든다) 관찰 기록처럼
        #    멤버십 모양을 보는 경로는 여기서만 통과한다 — 그래서 따로 돌려준다.
        "seed_store": (
            {
                "id": seed_row[0],
                "name": seed_row[1],
                "address": seed_row[2],
                "map_state": seed_row[3],
                "onboarding_state": seed_row[4],
            }
            if seed_row
            else None
        ),
        # 🔒 개수만으로는 **카드가 열리는지** 모른다. 행이 있어도 상세가 404 면 점주에게는
        #    없는 것과 같다 — 그래서 id 를 함께 준다(`존재 검사 ≠ 정확성 검사`).
        "margin_case_ids": case_ids,
        # 🔒 **매장별로 준다.** 테넌트 합계만 주면 "이 매장에서 눌렀다" 를 증명하지 못한다 —
        #    다른 매장이 남긴 한 건이 단언을 통과시킨다.
        "margin": margin,
        # 🔒 구독 행이 **없는 것**과 `PAYMENT_PENDING` 은 다른 상태다. 뭉치면
        #    "결제를 시작한 적 없음"과 "시작했는데 안 끝남"을 구별할 수 없다.
        "billing": billing[0] if billing else None,
        "billable_stores": billing[1] if billing else None,
        # 🔒 **판정은 화면이 아니라 컬럼으로 한다** (PLAN_54 C4 Phase 2). "초대 수락 완료"
        #    라고 적힌 화면과 실제로 생긴 행은 다를 수 있고, 그 어긋남이 바로 잡으려는
        #    결함이다. 세 표를 각각 센다 — 하나만 생기는 부분 실패가 있기 때문이다
        #    (`_accept` 는 users → staff → membership 순으로 만든다).
        "invitee": invitee,
        # 🔒 **점검과 업무 지시는 매장별로 센다** (PLAN_54 C5 Phase 7). 테넌트 합계만 주면
        #    다점포 단언이 통과해 버린다 — 다른 매장이 남긴 한 건이 "이 매장에서 했다"를
        #    증명한 것처럼 보인다. `margin` 이 같은 이유로 이미 매장별이다.
        "operations": operations,
        # 🔒 **근무표도 매장별이다** (PLAN_54 C6 Phase 7). 그리고 마지막 칸(`approvals`)은
        #    끊긴 자리를 재는 잣대다 — 준비와 run 은 생기는데 승인 행은 생기지 않는다.
        "schedules": schedules,
        # 🔒 재고·발주도 매장별이다 (PLAN_54 C8 Phase 7 · M2 Exit ③).
        "inventory": inventory,
        # 🔒 캠페인 사슬도 매장별이다 (PLAN_54 C7 live E2E). `segments` 는
        #    `customer_segments.store_id` 가 nullable 이라 전역 세그먼트는 잡히지 않는다 —
        #    이 스위트가 만드는 것은 항상 매장 범위이므로 괜찮다.
        "campaigns": campaigns,
        # 🔒 F06 준비실도 매장별이다 (PLAN_54 C9 live E2E). 상태별로 나뉜다 —
        #    `{"matched_candidate": 1}` 은 아직 안 지운 것, `{"cancelled": 1}` 은 완주다.
        "grants": grants,
    }


def _operations(cur: Any) -> dict[str, dict[str, dict[str, int]]]:
    """F02 점검 세션·항목 판정·업무 지시를 **매장별로** 센다 (PLAN_54 C5 Phase 7).

    🔴 화면이 아니라 여기가 판정이다. 세션 화면이 *"완료"* 를 그려도 `operation_items` 의
    `status` 가 그대로면 그것이 잡으려는 결함이다.
    """

    def by_store(sql: str) -> dict[str, dict[str, int]]:
        cur.execute(sql, (DEV_TENANT_ID,))
        out: dict[str, dict[str, int]] = {}
        for store_id, key, count in cur.fetchall():
            out.setdefault(store_id, {})[str(key)] = int(count)
        return out

    return {
        "sessions": by_store(
            "SELECT store_id::text, lifecycle, count(*) FROM operation_sessions "
            "WHERE tenant_id=%s GROUP BY 1, 2"
        ),
        # ⚠️ 표 이름과 컬럼을 **짐작하지 않았다.** `operation_items` 로 쓸 뻔했는데 실제는
        #    `operation_session_items` 이고, 세션 PK 도 `id` 가 아니라 `session_id` 다.
        #    이 파일은 매장별 집계라 틀린 이름이면 프로브가 죽어 바로 드러나지만,
        #    조인 키를 틀리면 **0건이 조용히 돌아온다** — 그러면 단언이 공허해진다.
        "items": by_store(
            "SELECT store_id::text, status, count(*) FROM operation_session_items "
            "WHERE tenant_id=%s GROUP BY 1, 2"
        ),
        "tasks": by_store(
            "SELECT store_id::text, status, count(*) FROM staff_tasks "
            "WHERE tenant_id=%s GROUP BY 1, 2"
        ),
    }


def _schedules(cur: Any) -> dict[str, dict[str, int]]:
    """F03 근무표 사슬 + F04 근태가 **어디까지 갔는지** 매장별로 센다 (PLAN_54 C6 Phase 7,
    `shifts`·`attendance_records` 는 M5 Exit ② 실측을 위해 2026-08-24 추가).

    🔴 `approvals`(그리고 그 뒤 `shifts`)가 이 스위트의 핵심이다. 앞의 다섯은 점주가
       화면에서 한 일이 실 Postgres 에 닿았다는 증거이고, 그 뒤 둘은 **다음 걸음들이
       실제로 일어났는가** 다:

           준비 + run 큐  →  ❓  →  approval_requests 행(검토함)  →  승인  →  shifts 행

       `test/harness/test_prepared_decision_consumer.py`·`test_product_workflow_gateway_pg.py`
       가 첫 화살표(❓)의 배선 자체는 2026-08-24 에 되살렸다고 적고 있다 — 단 그것을
       실제로 굴리는 것(`/tick` 호출)은 그 시점까지 이 live E2E 스위트가 한 번도 해 본
       적이 없었다. `08` 의 어느 테스트가 실제로 그것을 확인했는지는 그 파일 자체를 봐라.

    ⚠️ `graph_runs` 에는 `store_id` 가 없다. 매장별로 세려면 반드시 링크 표를 지나야 한다 —
       테넌트 합계로 세면 다른 매장·다른 capability 의 run 이 섞인다.
    """

    keys = (
        "cycles",
        "drafts",
        "availability",
        "preparations",
        "runs",
        "approvals",
        "shifts",
        "attendance_records",
    )
    out: dict[str, dict[str, int]] = {}

    def count(label: str, sql: str) -> None:
        cur.execute(sql, (DEV_TENANT_ID,))
        for store_id, value in cur.fetchall():
            if store_id is None:
                continue
            out.setdefault(store_id, dict.fromkeys(keys, 0))[label] = int(value)

    count(
        "cycles",
        "SELECT store_id::text, count(*) FROM schedule_cycles WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "drafts",
        "SELECT store_id::text, count(*) FROM schedule_draft_versions "
        "WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "availability",
        "SELECT store_id::text, count(*) FROM schedule_availability_versions "
        "WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "preparations",
        "SELECT store_id::text, count(*) FROM schedule_approval_preparations "
        "WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "runs",
        "SELECT store_id::text, count(*) FROM schedule_approval_runtime_links "
        "WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "approvals",
        "SELECT link.store_id::text, count(item.id) FROM schedule_approval_runtime_links link "
        "LEFT JOIN approval_requests item ON item.tenant_id=link.tenant_id "
        "AND item.run_id=link.run_id WHERE link.tenant_id=%s GROUP BY 1",
    )
    count(
        "shifts",
        "SELECT store_id::text, count(*) FROM shifts WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "attendance_records",
        "SELECT store_id::text, count(*) FROM attendance_records WHERE tenant_id=%s GROUP BY 1",
    )
    return out


def _inventory(cur: Any) -> dict[str, dict[str, int]]:
    """F07 재고·발주 사슬이 어디까지 갔는지 매장별로 센다 (PLAN_54 C8 Phase 7 · M2 Exit ③).

    🔒 `orders` 의 `status='recommended'` 는 **제안일 뿐**이다(`proposal_only`) — 실제
       주문이 아니므로 이 카운트가 늘어도 아무 곳에도 발주되지 않는다.
    """

    keys = ("inventory_items", "order_recommendations")
    out: dict[str, dict[str, int]] = {}

    def count(label: str, sql: str) -> None:
        cur.execute(sql, (DEV_TENANT_ID,))
        for store_id, value in cur.fetchall():
            if store_id is None:
                continue
            out.setdefault(store_id, dict.fromkeys(keys, 0))[label] = int(value)

    count(
        "inventory_items",
        "SELECT store_id::text, count(*) FROM inventory_items WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "order_recommendations",
        "SELECT store_id::text, count(*) FROM orders "
        "WHERE tenant_id=%s AND status='recommended' GROUP BY 1",
    )
    return out


def _grants(cur: Any) -> dict[str, dict[str, int]]:
    """F06 지원사업 준비실이 어디까지 갔는지 매장별로 센다 (PLAN_54 C9 live E2E).

    🔒 `state` 별로 나눠 센다 — `cancelled` 하나로 뭉치면 "준비실이 생겼다" 와
       "중단까지 됐다" 를 구별할 수 없다.
    """
    out: dict[str, dict[str, int]] = {}
    cur.execute(
        "SELECT store_id::text, state, count(*) FROM grant_dossier_cases "
        "WHERE tenant_id=%s GROUP BY 1, 2",
        (DEV_TENANT_ID,),
    )
    for store_id, state, count in cur.fetchall():
        out.setdefault(store_id, {})[str(state)] = int(count)
    return out


def _campaigns(cur: Any) -> dict[str, dict[str, int]]:
    """F10 캠페인 사슬(세그먼트→캠페인 초안→발송안)이 어디까지 갔는지 매장별로 센다
    (PLAN_54 C7 live E2E). `CampaignPlanForm` 은 이 셋을 한 번의 제출로 순서대로 만든다 —
    `plans` 가 1 이상이면 앞의 두 걸음도 이미 성공했다는 뜻이다(참조 무결성 FK 때문에
    발송안은 존재하는 캠페인·세그먼트 없이는 만들어지지 않는다).
    """

    keys = ("segments", "campaigns", "plans")
    out: dict[str, dict[str, int]] = {}

    def count(label: str, sql: str) -> None:
        cur.execute(sql, (DEV_TENANT_ID,))
        for store_id, value in cur.fetchall():
            if store_id is None:
                continue
            out.setdefault(store_id, dict.fromkeys(keys, 0))[label] = int(value)

    count(
        "segments",
        "SELECT store_id::text, count(*) FROM customer_segments WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "campaigns",
        "SELECT store_id::text, count(*) FROM campaigns WHERE tenant_id=%s GROUP BY 1",
    )
    count(
        "plans",
        "SELECT store_id::text, count(*) FROM campaign_plan_versions WHERE tenant_id=%s GROUP BY 1",
    )
    return out


def _invitee(cur: Any) -> dict[str, object]:
    """초대받은 사람이 **실제로 존재하게 되었는가.**

    ⚠️ `staff` 는 `staff_id` 로 센다 — 인증 actor 와 같은 값이어야 하고, 다르면 행은
       둘 다 생기는데 `schedules._self_access` 의 JOIN 이 비어 직원은 403 을 본다.
    """

    cur.execute("SELECT count(*) FROM users WHERE id=%s", (DEV_INVITEE_ACTOR_ID,))
    users = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM staff WHERE tenant_id=%s AND staff_id=%s",
        (DEV_TENANT_ID, DEV_INVITEE_ACTOR_ID),
    )
    staff = int(cur.fetchone()[0])
    cur.execute(
        "SELECT count(*) FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s",
        (DEV_TENANT_ID, DEV_INVITEE_ACTOR_ID),
    )
    memberships = int(cur.fetchone()[0])
    cur.execute(
        "SELECT accepted_at IS NOT NULL AS accepted, count(*) FROM staff_invitations "
        "WHERE tenant_id=%s AND invited_by=%s GROUP BY 1",
        (DEV_TENANT_ID, DEV_ACTOR_ID),
    )
    invitations = {"pending": 0, "accepted": 0}
    for accepted, count in cur.fetchall():
        invitations["accepted" if accepted else "pending"] = int(count)
    return {
        "users": users,
        "staff": staff,
        "memberships": memberships,
        "invitations": invitations,
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("사용: uv run python scripts/e2e/live_e2e_probe.py <매장이름접두사>", file=sys.stderr)
        return 2
    prefix = guard_prefix(argv[1])
    dsn = argv[2] if len(argv) > 2 else ADMIN_DSN
    guard_dsn(dsn)
    print(json.dumps(probe(dsn, prefix), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
