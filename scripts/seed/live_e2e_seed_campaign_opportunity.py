"""매장 하나를 캠페인 기회(F10 `recommend_campaign`)와 매칭되게 만든다.

PLAN_54 C7 live E2E (M3 잔여) — `test_campaign_opportunity_api_pg.py`의 `client` 픽스처가
심는 것과 **같은 값 조합**을 실 `storeos_live`에 심는다. 이미 그 조합으로
`GET /v1/growth/campaign-opportunities`가 `outcome='recommend_campaign'`을 돌려주는 것이
증명돼 있으므로(같은 세션에서 새로 추측하지 않는다), 여기서도 그대로 재사용한다.

🔒 **`business_date`는 서울 "오늘"로 심는다.** `/store/campaigns` 화면이 여는 조회는
   서울 기준 오늘 날짜를 쓴다(이 레포 전역 규칙 — `SEOUL_TODAY`) — 다른 날짜로 심으면
   화면은 "기회 없음"으로 보이고 그 실패는 결함처럼 읽히지 않는다.

🔴 **처음엔 값을 그대로 베꼈는데도 `do_not_campaign` 이 나왔다**(2026-08-24 실측).
   원인이 둘이었다:

   1. `inventory_snapshots` 는 "그 시점의 전체 재고" 를 의미해서 **가장 최근 한 건이
      전부를 이긴다** — `09`(재고→발주안) 가 이 스위트에서 반복 실행되며 시드 매장에
      남긴 `원두-seed`(수량 10) 스냅샷이 내가 심은 `beans`(수량 100) 보다 더 최근이면
      그게 이긴다. pytest 픽스처는 격리된 트랜잭션이라 "1시간 전" 으로 심어도 안전했지만,
      여기는 다른 spec 이 같은 시드 매장에 쓴다 — 그래서 전부 **지금(`now()`)** 으로
      심고, `source_watermark` 에 타임스탬프를 넣어 매 실행이 항상 새 행이 되게 한다.
   2. **동의 고객을 아예 심지 않았다.** pytest 픽스처는 `consent_records`·
      `customer_profiles` 를 함께 심는데 그 부분을 놓쳤다 — `facts.consented_audience_count`
      가 0 이라 "연락에 동의한 고객이 없습니다" 로 막혔다. 아래서 픽스처와 같은 모양
      (marketing/kakao_friendtalk/granted, 매장당 2명)으로 함께 심는다.

    uv run python scripts/seed/live_e2e_seed_campaign_opportunity.py <store-id> [dsn]
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

_REPO_ROOT = Path.cwd()
sys.path.insert(0, str(_REPO_ROOT))

from scripts.e2e.reset_live_e2e import ADMIN_DSN, guard_dsn  # noqa: E402

_SEOUL = ZoneInfo("Asia/Seoul")
_MENU_ID = "coffee"


def _stable_id(*parts: str) -> str:
    """매장별로 고정된 UUID — 재실행돼도 같은 고객·동의 행을 가리킨다."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, ":".join(("e2e-live-campaign", *parts))))


def seed_campaign_opportunity(cur: Any, store_id: str) -> None:
    now = datetime.now(UTC)
    business_date = datetime.now(_SEOUL).date()
    watermark = now.isoformat()

    cur.execute("SELECT tenant_id FROM stores WHERE id=%s", (store_id,))
    row = cur.fetchone()
    if row is None:
        raise SystemExit(f"거부: store_id={store_id!r} 가 stores 에 없다")
    tenant_id = row[0]

    cur.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (gen_random_uuid(),%s,%s,%s,%s,2000,10000,true,'recipe','user_input',"
        "'recipe:coffee',%s,%s)",
        (tenant_id, store_id, _MENU_ID, _MENU_ID, business_date, now),
    )
    cur.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "source_row_id,business_date,raw_payload_ref,ingested_at) "
        "VALUES (gen_random_uuid(),%s,%s,%s,%s,10,100000,10,'pos',%s,%s,"
        "'payload://e2e-live-campaign',%s)",
        (
            tenant_id,
            store_id,
            now,
            _MENU_ID,
            f"e2e-live-campaign-{store_id}-{watermark}",
            business_date,
            now,
        ),
    )
    cur.execute(
        "INSERT INTO forecasts("
        "id,tenant_id,store_id,type,horizon,value,quality_score,data_source,created_at,payload) "
        "VALUES (gen_random_uuid(),%s,%s,'demand','1d',20,0.9,'pos',%s,%s)",
        (
            tenant_id,
            store_id,
            now,
            Jsonb(
                {
                    "active": True,
                    "source": "pos",
                    "peak_units": 50,
                    "expected_units": 20,
                    "staffing_headcount": 5,
                    "order_units": 140,
                    "seasonal_units": 20,
                    "confidence": 0.9,
                    "degraded": False,
                    "reason": "",
                }
            ),
        ),
    )
    cur.execute(
        "INSERT INTO inventory_policies("
        "id,tenant_id,store_id,sku,version,unit,target_cover_days,safety_stock_units,"
        "lead_time_days,pack_size,min_order_qty,supplier_id,freshness_max_hours,"
        "idempotency_key,created_by,created_at) "
        "VALUES (gen_random_uuid(),%s,%s,'beans',1,'kg',3,1,2,1,1,'manual',24,%s,'seed',%s) "
        "ON CONFLICT DO NOTHING",
        (tenant_id, store_id, f"e2e-live-campaign-policy-{store_id}", now),
    )
    # 🔴 `source_watermark` 에 타임스탬프를 넣는다 — 고정 값이면 두 번째 실행이
    #    `(tenant_id,store_id,source_watermark)` UNIQUE 에 걸려 새 스냅샷을 못 심고,
    #    그러면 "가장 최근" 경쟁에서 다른 spec 의 옛 스냅샷을 못 이긴다.
    cur.execute(
        "INSERT INTO inventory_snapshots("
        "id,tenant_id,store_id,observed_at,source_mode,source_watermark,lines,"
        "idempotency_key,created_by,created_at) "
        "VALUES (gen_random_uuid(),%s,%s,%s,'USER_INPUT',%s,%s,%s,'seed',%s)",
        (
            tenant_id,
            store_id,
            now,
            f"e2e-live-campaign-opening-{store_id}-{watermark}",
            Jsonb(
                [
                    {
                        "sku": "beans",
                        "quantity": 100,
                        "unit": "kg",
                        "daily_usage_units": 2,
                        "unit_cost_krw": 1000,
                        "confidence": 0.9,
                    }
                ]
            ),
            f"e2e-live-campaign-snapshot-{store_id}-{watermark}",
            now,
        ),
    )

    # 🔒 연락에 동의한 고객 2명 — `test_campaign_opportunity_api_pg.py` 의 `client`
    #    픽스처와 같은 모양(marketing/kakao_friendtalk/granted). 고정 UUID 라 재실행돼도
    #    같은 두 행을 가리키고, `ON CONFLICT DO NOTHING` 이라 안전하다.
    for index in (1, 2):
        consent_id = _stable_id("consent", store_id, str(index))
        profile_id = _stable_id("profile", store_id, str(index))
        subject = f"e2e-live-campaign-customer-{index}-{store_id}"
        cur.execute(
            "INSERT INTO consent_records("
            "id,tenant_id,subject_id,purpose,channel,status,version,recorded_at) "
            "VALUES (%s,%s,%s,'marketing','kakao_friendtalk','granted','v1',%s) "
            "ON CONFLICT (tenant_id,subject_id,purpose,channel,version) DO NOTHING",
            (consent_id, tenant_id, subject, now),
        )
        cur.execute(
            "INSERT INTO customer_profiles("
            "id,tenant_id,store_id,customer_ref,visits,consent_record_id,"
            "opted_out,sends_in_period,created_at,updated_at) "
            "VALUES (%s,%s,%s,%s,5,%s,false,0,%s,%s) "
            "ON CONFLICT (tenant_id,store_id,customer_ref) DO NOTHING",
            (profile_id, tenant_id, store_id, subject, consent_id, now, now),
        )


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "사용: uv run python scripts/seed/live_e2e_seed_campaign_opportunity.py"
            " <store-id> [dsn]",
            file=sys.stderr,
        )
        return 2
    store_id = argv[1]
    dsn = argv[2] if len(argv) > 2 else ADMIN_DSN
    guard_dsn(dsn)
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        seed_campaign_opportunity(cur, store_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
