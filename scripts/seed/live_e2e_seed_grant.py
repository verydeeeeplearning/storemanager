"""매장 하나를 지원사업 공고에 매칭되게 만든다 (PLAN_54 C9 Phase 7 · M3 live E2E).

## 왜 `07`/`09` 처럼 제품 API 로 심을 수 없나

`grants_catalog` 는 **사람이 만드는 화면이 없다** — 운영에서는 Cloud Run Job(PLAN_34
A.12)이 기업마당 API 를 긁어 채우는 전역 카탈로그(`tenant_id IS NULL`)다. 로컬
`storeos_live` 는 그 Job 이 돌지 않으므로 이 표가 항상 빈 채로 남는다(`seed_local_dev.py`
도 이 표를 건드리지 않는다). `test_grant_dossier_completion.py` 의 `grant_client` 픽스처가
쓰는 것과 같은 모양으로, 매장의 `biz_type`/`region`/`annual_revenue_krw`/`employee_count`
를 채우고 그와 맞는 카탈로그 행 하나를 직접 심는다.

🔒 **카탈로그 행은 전역이라 한 번만 있으면 된다.** `external_id` 에 UNIQUE 제약이 있으므로
(`0005_mon03.sql`) `ON CONFLICT DO NOTHING` 으로 반복 실행해도 중복이 안 생긴다 — 매장
쪽 UPDATE 만 매 호출 반복.

    uv run python scripts/seed/live_e2e_seed_grant.py <store-id> [dsn]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.e2e.reset_live_e2e import ADMIN_DSN, guard_dsn  # noqa: E402

#: `test_grant_dossier_completion.py` 의 `grant_client` 픽스처와 같은 값 — 이미 실
#: 매칭·준비실 완주를 증명한 조합이라 새로 추측하지 않는다.
_BIZ_TYPE = "음식점"
_REGION = "서울"
_ANNUAL_REVENUE_KRW = 50_000_000
_EMPLOYEE_COUNT = 4
#: 🔒 하이픈 마감일로 심는다 — 실 기업마당이 쓰는 모양이다(C9 Phase 1 실측).
_APPLY_END = "2027-09-30"
_EXTERNAL_ID = "e2e-live-c9-match"


def seed_grant_match(cur: Any, store_id: str) -> None:
    cur.execute(
        "UPDATE stores SET biz_type=%s, region=%s, annual_revenue_krw=%s, "
        "employee_count=%s WHERE id=%s",
        (_BIZ_TYPE, _REGION, _ANNUAL_REVENUE_KRW, _EMPLOYEE_COUNT, store_id),
    )
    if cur.rowcount != 1:
        raise SystemExit(f"거부: store_id={store_id!r} 가 stores 에 없다")
    cur.execute(
        "INSERT INTO grants_catalog(id,tenant_id,external_id,title,source,source_url,"
        "source_type,trust_level,injection_policy,confidence,ttl_days,extracted_at,"
        "biz_type,region,apply_end,requirement_axes_extracted) VALUES "
        "(gen_random_uuid(),NULL,%s,"
        "'라이브 E2E 매칭용 지원사업','bizinfo','https://www.bizinfo.go.kr/e2e',"
        "'official_api','official','allow',0.95,30,now(),%s,%s,%s,"
        "jsonb_build_array('biz_type','region','annual_revenue_krw','employee_count')) "
        "ON CONFLICT (external_id) DO NOTHING",
        (_EXTERNAL_ID, _BIZ_TYPE, _REGION, _APPLY_END),
    )


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "사용: uv run python scripts/seed/live_e2e_seed_grant.py <store-id> [dsn]",
            file=sys.stderr,
        )
        return 2
    store_id = argv[1]
    dsn = argv[2] if len(argv) > 2 else ADMIN_DSN
    guard_dsn(dsn)
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        seed_grant_match(cur, store_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
