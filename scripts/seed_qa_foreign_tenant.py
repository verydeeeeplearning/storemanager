"""QA 라운드용 **타 테넌트**(테넌트 B)를 심는다 — IDOR 시나리오의 "타인" 쪽.

교차테넌트 검사는 상대가 있어야 성립한다. 없는 리소스에 접근해 404 를 받는 것과, **실재하는
타인의 리소스**에 접근해 403/404 를 받는 것은 전혀 다른 검사다. 전자는 인가를 전혀 재지
않는다 — 존재하지 않으니 어차피 못 준다.

🔒 `storeos_qa` 외의 DB 는 거부한다. `storeos` 는 pytest 공유 DB 이고, `storeos_dev`·
   `storeos_live` 는 각각 데모 시드와 등록 flow 하네스가 소유한다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa"

# e2e/qa/harness.ts 의 QA_TENANT_B · QA_STORE_B 와 같은 값이어야 한다.
# 🔴 `2…` 대역이 아니다 — 시드가 만드는 매장 ID 가 `22222222-2222-4222-…` 라서,
#    같은 대역을 쓰면 "타인의 것이 샜다" 와 "내 매장 ID 다" 가 구별되지 않는다.
TENANT_B = "33333333-3333-4333-8333-333333333333"
STORE_B = "33333333-3333-4333-8333-3333333333b1"


def _guard(dsn: str) -> None:
    name = dsn.rsplit("/", 1)[-1]
    if name != "storeos_qa":
        raise SystemExit(f"거부: {name!r} — 이 스크립트는 storeos_qa 에만 쓴다")


def main() -> int:
    dsn = sys.argv[1] if len(sys.argv) > 1 else ADMIN_DSN
    _guard(dsn)

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            """
            INSERT INTO tenants (id, name, plan, status)
            VALUES (%s, 'QA 타 테넌트(접근 금지)', 'basic', 'active')
            ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name
            """,
            (TENANT_B,),
        )
        conn.execute(
            """
            INSERT INTO stores (id, tenant_id, name, biz_type, region, onboarding_state)
            VALUES (%s, %s, 'QA 타 매장(접근 금지)', 'cafe', '서울', 'STORE_ACTIVE')
            ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name
            """,
            (STORE_B, TENANT_B),
        )

        # 🥇 심었다는 주장이 아니라 **되읽은 사실**을 출력한다. INSERT 가 성공했다는 것과
        #    행이 있다는 것은 다르다(`true-return-value-is-not-delivery`).
        row = conn.execute(
            """
            SELECT t.id, t.name, s.id, s.name
            FROM tenants t JOIN stores s ON s.tenant_id = t.id
            WHERE t.id = %s
            """,
            (TENANT_B,),
        ).fetchone()

    if row is None:
        raise SystemExit("실패: 테넌트 B 를 되읽지 못했다")

    print(f"테넌트 B  {row[0]}  {row[1]}")
    print(f"매장 B    {row[2]}  {row[3]}")
    print("\n이 리소스들은 테넌트 A 자격으로 절대 읽히거나 바뀌어서는 안 된다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
