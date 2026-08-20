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

    uv run python scripts/live_e2e_probe.py <매장이름접두사>
    {"stores": [{"name": "...", "onboarding_state": "STORE_ACTIVE", ...}],
     "billing": "PAYMENT_ACTIVE", "billable_stores": 1}
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.reset_live_e2e import ADMIN_DSN, guard_dsn, guard_prefix  # noqa: E402
from scripts.run_local_dev_api import DEV_TENANT_ID  # noqa: E402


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
    return {
        "stores": stores,
        # 🔒 구독 행이 **없는 것**과 `PAYMENT_PENDING` 은 다른 상태다. 뭉치면
        #    "결제를 시작한 적 없음"과 "시작했는데 안 끝남"을 구별할 수 없다.
        "billing": billing[0] if billing else None,
        "billable_stores": billing[1] if billing else None,
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("사용: uv run python scripts/live_e2e_probe.py <매장이름접두사>", file=sys.stderr)
        return 2
    prefix = guard_prefix(argv[1])
    dsn = argv[2] if len(argv) > 2 else ADMIN_DSN
    guard_dsn(dsn)
    print(json.dumps(probe(dsn, prefix), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
