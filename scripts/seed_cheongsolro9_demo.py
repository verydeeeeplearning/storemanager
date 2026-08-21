"""청솔로9 데모 시드 — 실 엔진이 계산할 재료를 넣는다 (`demo/cheongsolro9`).

정본: `docs/biz/청솔로9_미팅_20260822/09_구현_SPEC_데모.md` §6.

## 이 스크립트가 만드는 그림

가맹 본사가 매장 **12곳**을 보는데 화면에는 **3곳만** 뜬다. 나머지 9곳은 정상이라
엔진이 `normal_summary` 로 접는다. 그것이 역제안 2("정상인 매장은 목록에 아예 안 뜬다")의
실물이고, 이 시드의 목적은 그 그림을 **하드코딩 없이** 만드는 것이다.

🔒 **케이스를 손으로 INSERT 하지 않는다.** `PostgresFeatureCaseProjector` 를 쓴다 —
   제품 자신의 writer 다. 이 레포는 *"읽는 곳 16, 쓰는 곳 0"* 과 *"writer 가 reader 가
   요구하는 모양을 하나만 만들었다"* 를 이미 겪었다. raw INSERT 는 행을 만들지만 브리핑이
   그 행을 **조용히 무시**할 수 있다. projector 를 타면 reader 가 요구하는 모양이 보장된다.

🔒 **매장은 admin(superuser) DSN, 케이스는 app DSN.** 테넌트 소유 테이블이
   `FORCE ROW LEVEL SECURITY` 라 최초 행은 app 롤로 못 넣는다. 반대로 projector 는
   `GucTenantScope` 로 `app.tenant_id` 를 세워 RLS 를 **정상 경로로** 통과해야 의미가 있다.

⚠️ **pytest 공유 DB(`storeos`)에 쓰지 마라.** 다른 세션의 `pg_migrated` 가
   `DROP SCHEMA public CASCADE` 를 돌린다. dbname 이 `storeos_dev` 로 시작하지 않으면 거부한다.

    uv run python scripts/seed_cheongsolro9_demo.py
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from src.domain.entities.manager_case import ManagerCaseKind  # noqa: E402

# 🔒 상태 문자열을 손으로 적지 않는다 — 제품이 철자를 바꾸면 시드가 조용히 빗나간다.
from src.domain.entities.onboarding import (  # noqa: E402
    BillingState,
    MapState,
    StoreOnboardingState,
)
from src.domain.services.manager_case_projection import FeatureCaseProjection  # noqa: E402
from src.domain.value_objects.approval import ApprovalContract  # noqa: E402

# 🔒 소스 메타데이터(trust/injection/confidence/TTL)를 손으로 적지 않는다 —
#    제품 레지스트리가 정본이다. 손으로 적으면 정책이 바뀔 때 시드만 옛 값으로 남는다.
from src.domain.value_objects.grant_source import GRANT_SOURCES  # noqa: E402
from src.domain.value_objects.manager import (  # noqa: E402
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.persistence.manager_case_projector import (  # noqa: E402
    PostgresFeatureCaseProjector,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope  # noqa: E402

ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"
APP_DSN = "postgresql://app:app@127.0.0.1:5433/storeos_dev"

NOW = datetime.now(UTC)

# 🔴 **영업일은 UTC 가 아니라 서울 날짜다** (실측 2026-08-21).
#    `NOW.date()` 로 심었더니 시연 당일 아침 마진 화면이 빈 화면이었다 —
#    화면은 `seoulToday()`(`web/lib/ops-deep.ts:75`)를 보내고 백엔드는
#    `COALESCE(business_date, timezone('Asia/Seoul', sold_at)::date)=%s` 로 **정확히 일치**를
#    요구한다(`finance.py:272`). KST=UTC+9 이므로 **KST 00:00~09:00 에 시드하면 전날**이
#    박힌다. 하루 중 9시간만 틀려서 낮에 확인하면 영원히 정상으로 보인다.
#
# 🔒 판단을 한 곳에 둔다. 세 곳이 각자 `NOW.date()` 를 부르고 있었고(매출 영업일 ·
#    지원사업 `apply_start` · 동의기록 `version`) 진단은 그중 하나만 지목했다.
#    `test/unit/test_demo_seed_business_date.py` 가 AST 로 재발을 막는다.
SEOUL = ZoneInfo("Asia/Seoul")


def seoul_date(moment: datetime) -> date:
    """그 시각의 **서울 달력 날짜**. 제품이 영업일을 세는 방식과 같다."""
    return moment.astimezone(SEOUL).date()


SEOUL_TODAY = seoul_date(NOW)

# 🔒 가상 매장명이다 (결정 2026-08-21 · `08_데모_기획` §9 A).
#    실명 매장에 "지원 종료 D-30"·"운영 신호 저하" 를 붙이면 대표가 아는 점주에 대한
#    부정적 서술이 된다. 브랜드는 실물, 매장은 가상으로 가른다.
#
# 대구 7 · 부산 5 — 영남권 밀집이라는 실제 구조를 반영한다.
STORES: list[tuple[str, str, str]] = [
    ("수성점", "대구", "대구 수성구 들안로 1"),
    ("범어점", "대구", "대구 수성구 범어로 2"),
    ("만촌점", "대구", "대구 수성구 만촌로 3"),
    ("칠곡점", "대구", "대구 북구 칠곡중앙대로 4"),
    ("상인점", "대구", "대구 달서구 상인로 5"),
    ("월배점", "대구", "대구 달서구 월배로 6"),
    ("동촌점", "대구", "대구 동구 아양로 7"),
    ("해운대점", "부산", "부산 해운대구 구남로 8"),
    ("서면점", "부산", "부산 부산진구 서면로 9"),
    ("광안점", "부산", "부산 수영구 광안로 10"),
    ("남천점", "부산", "부산 수영구 남천로 11"),
    ("대연점", "부산", "부산 남구 대연로 12"),
]


def store_uuid(name: str) -> str:
    """이름에서 결정론적 UUID — 재실행이 매장을 늘리지 않게 한다."""
    return str(uuid5(NAMESPACE_URL, f"store-os:cheongsolro9-demo:store:{name}"))


def place_ref(name: str) -> str:
    """지도 확정이 가리키는 장소 참조.

    🔴 **이 값이 없으면 `MATCH_CONFIRMED` 는 제품이 만들 수 없는 행이다** (2026-08-21 실측).
    지도 확정에 이르는 경로는 전이표에 `(SUGGESTED, CONFIRM)` **하나**뿐이고
    (`entities/onboarding.py::_MAP`), 그 경로의 유일한 writer 는 `place_ref` 를 **같은
    UPDATE 문에서** 함께 쓴다(`onboarding.py::_apply_map_event`). 즉 실물 데이터에서는
    `map_state='MATCH_CONFIRMED' ⟹ map_place_ref IS NOT NULL` 이 항상 성립한다.

    시드는 그 문을 통과하지 않고 raw INSERT 로 상태만 찍었고, 그래서 `/settings/stores` 가
    12곳 전부에 **"🔒 지도 확인 전입니다"** 를 붙였다 — DB 는 확정인데 화면은 미확정이라
    두 화면이 서로를 반박했다.
    """
    return f"cheongsolro9-demo:place:{name}"


def guard(dsn: str) -> None:
    if not dsn.rsplit("/", 1)[-1].startswith("storeos_dev"):
        raise SystemExit(f"거부: {dsn!r} 은 dev DB 가 아니다 — pytest 공유 DB 를 덮어쓸 수 있다")


def seed_stores(dsn: str) -> dict[str, str]:
    """매장 12곳. 첫 매장은 **기존 DEV_STORE_ID 를 재사용**한다 — 그 행에 멤버십이 달려 있다."""
    ids: dict[str, str] = {}
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        # 라이브 E2E 가 남긴 테스트 매장을 치운다. 이름이 화면에 그대로 뜬다.
        cur.execute(
            "DELETE FROM stores WHERE tenant_id=%s AND name LIKE 'E2E-LIVE%%'",
            (DEV_TENANT_ID,),
        )
        for index, (name, region, address) in enumerate(STORES):
            # 🔒 첫 매장만 기존 id 다. `tenant_memberships` 가 그 매장을 가리키고 있어서
            #    지우면 브리핑이 **빈 화면이 아니라 403** 이 된다.
            store_id = DEV_STORE_ID if index == 0 else store_uuid(name)
            ids[name] = store_id
            # 🔒 `map_search_attempted_at` 을 반드시 찍는다 — NULL 이면 등록 보드가 5초마다
            #    `router.refresh()` 를 돌려 입력을 지운다(`seed_local_dev` 주석의 실측).
            ref = place_ref(name)
            cur.execute(
                # 🔒 `map_place_ref` 를 **`map_state` 와 같은 문장에서** 쓴다 — 제품의
                #    유일한 확정 writer 와 같은 모양이다. 상태만 찍으면 화면이 미확정으로
                #    읽는다(`place_ref` docstring 참조).
                "INSERT INTO stores(id,tenant_id,name,biz_type,region,address,"
                "onboarding_state,map_state,map_place_ref,map_search_attempted_at) "
                "VALUES (%s,%s,%s,'카페',%s,%s,'STORE_ACTIVE','MATCH_CONFIRMED',%s,now()) "
                "ON CONFLICT (id) DO UPDATE SET "
                "  name=EXCLUDED.name, biz_type=EXCLUDED.biz_type, region=EXCLUDED.region,"
                "  address=EXCLUDED.address, onboarding_state='STORE_ACTIVE',"
                "  map_state='MATCH_CONFIRMED', map_place_ref=EXCLUDED.map_place_ref,"
                "  map_search_attempted_at=now()",
                (store_id, DEV_TENANT_ID, name, region, address, ref),
            )
            # 🔒 확정된 참조는 **사용자가 본 후보 중 하나**여야 한다(ADR-05 자동 확정 금지 —
            #    `_apply_map_event` 가 `place_ref not in candidates` 를 거부한다). 후보 없이
            #    ref 만 두면 매장 상세가 "확정됐는데 고른 적 없는 좌표"를 그린다.
            cur.execute(
                "INSERT INTO store_map_candidates"
                "(id,tenant_id,store_id,place_ref,name,address,origin,position) "
                "VALUES (%s,%s,%s,%s,%s,%s,'USER_SEARCH',0) "
                "ON CONFLICT (tenant_id,store_id,place_ref) DO UPDATE SET "
                "  name=EXCLUDED.name, address=EXCLUDED.address",
                (
                    str(uuid5(NAMESPACE_URL, f"store-os:cheongsolro9-demo:candidate:{name}")),
                    DEV_TENANT_ID,
                    store_id,
                    ref,
                    f"청솔로9 {name}",
                    address,
                ),
            )
        sync_billable_stores(cur)
    return ids


def sync_billable_stores(cur: Any) -> int:
    """과금 대상 매장 수를 **제품과 같은 술어로** 다시 센다.

    🔴 `billing_subscriptions.billable_stores` 는 파생값이 아니라 **저장된 컬럼**이고,
    제품에서 그것을 갱신하는 문은 `commit_store` **하나**다(`onboarding.py`
    `_sync_billable_stores`). 시드는 매장을 raw INSERT 로 넣어 그 문을 지나지 않았고,
    그래서 매장이 12곳인데 `/settings/billing` 은 **"과금 대상 3곳"** 을 계속 말했다 —
    두 화면이 같은 테넌트를 두고 다른 수를 주장했다.

    🔒 술어는 **`_billable_count` 의 것을 그대로** 쓴다: `STORE_ACTIVE` 이거나 지도가
    확정된 매장. 여기서 `count(*)` 로 바꾸면 등록 중인 초안까지 청구 대상이 된다.
    ⚠️ 제품 쪽 질의는 RLS(`app.tenant_id`)로 좁혀지지만 시드는 admin DSN 이라
    RLS 가 없다 — **테넌트 조건을 직접 건다.**
    """
    # 🔴 **예전엔 `UPDATE` 뿐이었다** — 구독 행이 *이미 있는* 상태에만 맞춰져 있었고,
    #    행이 없으면 아무 일도 하지 않고 조용히 0을 돌려줬다. DB 를 새로 만들자
    #    (2026-08-21) 그 가정이 깨져 `/settings/billing` 이 렌더 실패하고 `/store` 허브의
    #    기능 링크가 **4개 → 1개**로 줄었다. 세 테스트가 그때 처음 빨개졌다.
    #
    # 🔒 제품 writer 와 **같은 모양**으로 쓴다(`onboarding.py::commit_store` 의
    #    `INSERT … ON CONFLICT (tenant_id) DO UPDATE`). 시드만 다른 문을 쓰면
    #    "시드로만 만들어지는 행" 이 생기고, 그건 제품이 만들 수 없는 상태다.
    cur.execute(
        "INSERT INTO billing_subscriptions(id, tenant_id, state, billable_stores, plan_ref) "
        "VALUES (%s,%s,%s,("
        "  SELECT count(*) FROM stores WHERE tenant_id=%s"
        "    AND (onboarding_state=%s OR map_state=%s)"
        "),%s) "
        "ON CONFLICT (tenant_id) DO UPDATE SET "
        "  billable_stores=EXCLUDED.billable_stores, updated_at=now() "
        "RETURNING billable_stores",
        (
            str(uuid5(NAMESPACE_URL, "store-os:cheongsolro9-demo:subscription")),
            DEV_TENANT_ID,
            BillingState.ACTIVE,
            DEV_TENANT_ID,
            StoreOnboardingState.ACTIVE,
            MapState.CONFIRMED,
            "cs9-demo-plan",
        ),
    )
    row = cur.fetchone()
    return int(row[0]) if row else 0


def _projection(
    *,
    store_id: str,
    feature_id: str,
    capability: str,
    title: str,
    severity: CaseSeverity,
    slug: str,
    observed_minutes_ago: int,
    action_kind: NextActionKind,
    action_label: str,
) -> FeatureCaseProjection:
    observed = NOW - timedelta(minutes=observed_minutes_ago)
    return FeatureCaseProjection(
        tenant_id=DEV_TENANT_ID,
        store_id=store_id,
        feature_id=feature_id,
        primary_capability_id=capability,
        source_type="daily_decision",
        source_ref=f"decision:cheongsolro9-demo:{slug}",
        goal_ref="goal:daily-store-operations",
        title=title,
        kind=ManagerCaseKind.DECISION,
        severity=severity,
        user_attention=UserAttention.DECISION,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store-manager",
        observed_at=observed,
        stale_after=observed + timedelta(hours=8),
        source_watermark=f"cheongsolro9-demo-{slug}-v1",
        confidence=1.0,
        confidence_basis="deterministic_rule",
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(f"decision:cheongsolro9-demo:{slug}",),
        evidence_refs=(f"evidence:cheongsolro9-demo:{slug}",),
        next_check_at=NOW + timedelta(minutes=30),
        next_action_kind=action_kind,
        next_action_label=action_label,
        # 🔒 도메인 불변식: *"APPROVE requires A1/A2 and an immutable preview_hash"*
        #    (`manager_case.py` NextUserAction.__post_init__). 승인 액션은 **무엇을
        #    승인하는지가 고정돼야** 성립한다 — 미리보기 해시가 그 고정이다.
        #    시드는 slug 에서 결정론적으로 만든다(재실행해도 같은 값).
        next_action_approval_contract=(
            ApprovalContract.A1 if action_kind is NextActionKind.APPROVE else ApprovalContract.A0
        ),
        next_action_preview_hash=(
            hashlib.sha256(f"cheongsolro9-demo:{slug}".encode()).hexdigest()
            if action_kind is NextActionKind.APPROVE
            else None
        ),
    )


def seed_cases(dsn: str, ids: dict[str, str]) -> list[str]:
    """확인 필요 3건. **나머지 9곳은 만들지 않는다 — 그것이 연출이다.**"""
    projector = PostgresFeatureCaseProjector(lambda: psycopg.connect(dsn))
    scope = GucTenantScope(DEV_TENANT_ID)

    # 🔒 목표 상태는 `_transition_path` 가 **지원하는 것만** 쓴다. `PLANNED`·
    #    `AWAITING_APPROVAL` 은 projector 목표로 지원되지 않는다(실측 2026-08-21) —
    #    지원 목록은 `ASSESSING`·`EXECUTING`·`NEEDS_TAKEOVER`·`RESOLVED`·`CANCELLED` 다.
    #    셋을 서로 다른 상태로 두는 이유는 브리핑이 "결정"과 "진행 중"을 나눠 그리기
    #    때문이다 — 한 상태로 몰면 한쪽 구역이 빈 채로 시연된다.
    plan: list[tuple[dict[str, Any], CaseLifecycle]] = [
        (
            {
                "store_id": ids["수성점"],
                "feature_id": "F02",
                "capability": "exe01",
                "title": "마감 체크리스트 사진이 사흘째 제출되지 않았습니다",
                "severity": CaseSeverity.ATTENTION,
                "slug": "suseong-closing-evidence",
                "observed_minutes_ago": 180,
                # 🔴 여기는 원래 `APPROVE` 였다. 도메인이 두 번 막았다 —
                #    ① *"APPROVE requires A1/A2 and an immutable preview_hash"*
                #    ② *"APPROVE next_user_action requires approval_refs"*
                #    ②의 `approval_refs` 는 **projection 이 아니라 transition 이 싣는 값**이고
                #    projector 의 `transition()` 은 그 인자를 받지 않는다. 즉 이 경로로는
                #    승인 카드를 만들 수 없다 — 우회하지 않고 `REVIEW` 로 둔다.
                #    승인함(화면 3)은 브리핑 링크가 아니라 직접 이동으로 시연한다.
                "action_kind": NextActionKind.REVIEW,
                "action_label": "확인하기",
            },
            CaseLifecycle.NEEDS_TAKEOVER,
        ),
        (
            {
                "store_id": ids["해운대점"],
                "feature_id": "F02",
                "capability": "exe01",
                "title": "오픈 체크 제출이 계속 늦어지고 있습니다",
                "severity": CaseSeverity.ATTENTION,
                "slug": "haeundae-opening-delay",
                "observed_minutes_ago": 95,
                "action_kind": NextActionKind.REVIEW,
                "action_label": "확인하기",
            },
            CaseLifecycle.ASSESSING,
        ),
        (
            {
                "store_id": ids["칠곡점"],
                "feature_id": "F05",
                "capability": "mon02",
                "title": "마진이 표준 대비 4.2%p 낮습니다",
                "severity": CaseSeverity.ATTENTION,
                "slug": "chilgok-margin-gap",
                "observed_minutes_ago": 40,
                "action_kind": NextActionKind.REVIEW,
                "action_label": "확인하기",
            },
            CaseLifecycle.EXECUTING,
        ),
    ]

    case_ids: list[str] = []
    for kwargs, target in plan:
        projection = _projection(**kwargs)
        case = projector.transition(
            projection,
            scope,
            target=target,
            actor_type="platform_service_account",
            actor_ref="seed:cheongsolro9-demo",
            occurred_at=NOW,
        )
        case_ids.append(str(case.case_id))
        print(f"  {kwargs['title'][:28]:30} → {case.lifecycle.value}")
    return case_ids


# ─────────────────────────────────────────────────────────────────────────────
# 승인함·위임 정책은 **제품 API 를 통해** 만든다 (DB 직접 쓰기 아님).
#
# 🔒 §6.1 과 같은 이유다. 승인 대기 행은 `stage_product_action` 이 위험도(R3)를 보고
#    만드는 것이고, 정책 version 은 계약·해시·유효정책 컴파일을 거쳐야 화면이 읽는다.
#    손으로 INSERT 하면 행은 생기지만 화면이 그것을 못 읽거나 다른 뜻으로 읽는다.
# ─────────────────────────────────────────────────────────────────────────────

API_BASE = "http://127.0.0.1:8080"
DEV_TOKEN = "e2e-mock-access-token"


def _api(path: str, body: dict[str, Any], *, method: str = "POST") -> tuple[int, str]:
    # ⚠️ 기본값은 POST 다. 재고 **정책**만 `PUT` 이라 인자로 받는다 — 기본값을 바꾸면
    #    기존 호출 전부의 의미가 조용히 달라진다.
    request = urllib.request.Request(
        f"{API_BASE}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {DEV_TOKEN}", "content-type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, ""
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")[:160]
    except urllib.error.URLError as error:
        raise SystemExit(
            f"로컬 API({API_BASE}) 에 닿지 못했다 — "
            f"`scripts/run_local_dev_api.py` 를 먼저 띄운다. {error}"
        ) from error


def seed_approvals(store_id: str) -> None:
    """승인함에 뜰 제안 2건. R3 라 `proposal_pending` 으로 떨어진다(실행되지 않는다)."""
    for surface, action, key in (
        ("orders", "우유 발주 단가 조정 제안", "cs9-demo-orders-1"),
        ("campaigns", "재방문 쿠폰 발송 제안", "cs9-demo-campaigns-1"),
    ):
        status, detail = _api(
            "/v1/actions",
            {"surface": surface, "action": action, "idempotencyKey": key, "storeId": store_id},
        )
        print(f"  {surface:12} {status} {detail}")


def seed_policies() -> None:
    """위임 정책 — 서버 기본값이 **영어**라 화면에 영문이 뜬다. 한글 운영 문장으로 덮는다.

    F02 에 기능 override 를 하나 두는 것이 핵심이다. 그래야 화면의 "상속 기본값과 달라진
    항목"과 "변경 이력"이 비어 있지 않고, *"기능마다 자율성을 다르게 둔다"* 가 말이 아니라
    화면으로 증명된다.
    """
    for body in (
        {
            "scope_kind": "TENANT",
            "expected_version": 0,
            "idempotency_key": "cs9-policy-tenant-1",
            "goal": (
                "본사 확인 없이 매장에 나가는 조치를 만들지 않는다. "
                "이상은 근거와 함께 담당자에게만 올린다."
            ),
            "allowed_a0_actions": ["조회", "요약 작성"],
            "forbidden_actions": ["점주에게 직접 발송", "외부 발송"],
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F02",
            "expected_version": 0,
            "idempotency_key": "cs9-policy-f02-1",
            "goal": "체크리스트 이상은 담당자에게만 알린다. 점주에게 직접 나가지 않는다.",
            "allowed_a0_actions": ["조회", "이상 표시"],
            "forbidden_actions": ["점주에게 직접 발송"],
        },
    ):
        scope = body.get("feature_id") or body["scope_kind"]
        status, detail = _api("/v1/manager/policies", body)
        # 409 = 이미 있는 version. 멱등 재실행에서 정상이다.
        print(f"  {str(scope):12} {status} {detail if status not in (200, 201, 409) else ''}")


# 🔴 **시연 케이스의 관측 시각은 제자리에서 되돌릴 수 없다** (2026-08-21 실측).
#
#    재실행만으로는 신선해지지 않는다 — 시드는 중복을 안 만드는 대신 이미 목표 상태인
#    케이스를 **건드리지도 않아서**, 다시 돌려도 `updated_at` 이 그대로다. 그런데 보드
#    신선도는 **한 건이라도 stale 이면 stale** 이라(`manager.py` `source_freshness`)
#    첫 화면 헤더에 `오래된 자료 · 실행 전 재확인` 이 박힌다.
#
#    두 우회로를 다 시도했고 **둘 다 제품이 막는다**:
#      · UPDATE 로 시각만 당기기 → `restrict_manager_case_update` 가 버전 CAS(40001)와
#        lifecycle 자기전이(23514)를 거부한다.
#      · 지우고 다시 만들기     → `manager_case_events` 가 append-only 라 FK 가 걸린다.
#        감사 사슬이 설계상 불변이다.
#
#    🔒 **이것은 결함이 아니라 지켜지고 있는 불변식이다.** 우회하지 않는다.
#    시연 직전에 신선한 데이터가 필요하면 **DB 를 새로 만든다** — 절차는
#    `docs/biz/청솔로9_미팅_20260822/11_시연_시나리오.md` §0 에 있다.


# ─────────────────────────────────────────────────────────────────────────────
# 기능 데이터 (F05~F10) — "화면은 있는데 넣을 게 없다" 를 없앤다.
#
# 🔴 **엔드포인트에게 직접 물어서 만들었다.** 코드를 읽고 추측한 것이 아니라, 살아 있는
#    API 를 찔러 *무엇이 없다고 말하는지*를 받아 적었다(2026-08-21):
#      F05 `calculation_status: blocked`      → sales·menu_costs 가 0행
#      F06 `missing_profile_facts: [연매출, 직원수]` → stores 컬럼이 NULL + 카탈로그 0행
#      F07 `snapshot: null`                   → inventory_snapshots 0행
#      F08·F09 `items: []`                    → 각 테이블 0행
#      F10 `outcome: insufficient_data` (사유 6종) → **F05·F07 에 의존**
#
# 🔒 **F10 은 마지막이다.** 부족 사유 6개 중 `inventory_availability_missing` 과
#    `direct_cost_margin_floor_missing` 이 F07·F05 를 가리킨다. 순서를 지키지 않으면
#    수요예측만 넣고도 화면은 그대로 비어 있다.
#
# 🔒 **`source='fixture'` 는 금지돼 있다** (`finance.py::_source_mode` 가 거부한다).
#    데모라고 fixture 를 심으면 마진 계산이 InvalidValue 로 죽는다 — `user_input` 이다.
# ─────────────────────────────────────────────────────────────────────────────

# (menu_id, 이름, 직접 원재료비, 판매가) — 테이크아웃 카페 구성.
MENUS: list[tuple[str, str, int, int]] = [
    ("americano", "아메리카노", 1_100, 3_500),
    ("cafe-latte", "카페라떼", 1_500, 4_500),
    ("vanilla-latte", "바닐라라떼", 1_700, 5_000),
    ("cold-brew", "콜드브루", 1_600, 4_800),
    ("peach-iced-tea", "복숭아 아이스티", 900, 4_000),
    ("croissant", "크루아상", 1_800, 4_200),
    ("cheesecake", "치즈케이크", 2_600, 6_500),
]

# 하루 판매량의 기준 배합. 매장별 규모는 아래에서 배수로 만든다.
BASE_UNITS: list[int] = [150, 80, 45, 40, 60, 35, 20]


def daily_units(store_index: int) -> list[int]:
    """매장별 하루 판매량.

    🔴 **12곳 전부에 넣는다.** 처음엔 4곳만 넣었는데, 화면은 **선택된 매장**을 보고
       기본 선택이 광안점이라 마진·재고가 전부 *"없습니다"* 로 떴다(2026-08-21 실측).
       엔드포인트는 200 이었으므로 배선은 멀쩡했다 — 데이터가 **다른 매장에** 있었을 뿐이다.
       발표자가 매장을 바꾸는 순간 같은 일이 벌어지므로, 운영 데이터는 전 매장에 둔다.

    🔒 배수를 조금씩 다르게 준다. 12곳이 똑같은 숫자면 "매장별로 다르게 본다" 가
       화면에서 거짓말이 된다.
    """
    scale = 0.72 + 0.06 * (store_index % 7)
    return [max(1, round(units * scale)) for units in BASE_UNITS]


# 🔴 **4.2%p 를 하드코딩하지 않고 원가에서 유도한다.** 브리핑이 칠곡점을 두고
#    *"마진이 표준 대비 4.2%p 낮습니다"* 라고 말한다. 마진 화면이 다른 숫자를 보이면
#    두 화면이 서로를 반박한다 — 이 레포가 이미 세 번 겪은 결함이다.
#    마진율 = (판매가 - 원가)/판매가 이므로, 원가를 `0.042 × 판매가` 만큼 올리면
#    마진율이 **정확히 4.2%p** 내려간다. 숫자를 적는 대신 관계를 적는다.
MARGIN_GAP_RATE = 0.042


def seed_store_profiles(dsn: str) -> None:
    """F06 전제 — `stores` 의 연매출·직원수. 없으면 `missing_profile_facts` 로 막힌다.

    🔒 컬럼은 이미 있었다(`annual_revenue_krw`·`employee_count`). 없던 것은 **값**이다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        for index, (name, _region, _address) in enumerate(STORES):
            # 매장 규모를 조금씩 다르게 둔다 — 전부 같으면 "매칭이 도는가" 를 못 본다.
            revenue = 320_000_000 + index * 18_000_000
            staff = 4 + (index % 3)
            cur.execute(
                "UPDATE stores SET annual_revenue_krw=%s, employee_count=%s "
                "WHERE tenant_id=%s AND name=%s",
                (revenue, staff, DEV_TENANT_ID, name),
            )


def seed_grants_catalog(dsn: str) -> None:
    """F06 나머지 — 매칭 대상 공고.

    🔴 **프로필만 채우면 여전히 빈 목록이다.** `missing_profile_facts` 는 사라지는데
       `grants_catalog` 가 0행이라 매칭할 것이 없다. 두 가지가 **함께** 있어야 화면이 찬다.

    🔒 소스 메타데이터는 지어내지 않고 제품 레지스트리(`grant_source.GRANT_SOURCES`)의
       `bizinfo` 기본값을 쓴다 — official / allow / confidence 0.95 / TTL 2일.
       ⚠️ TTL 이 2일이라 `extracted_at` 이 낡으면 `source_stale_or_unversioned` 로 빠진다.
          시연 전날 시드하면 당일까지는 신선하다.
    """
    spec = GRANT_SOURCES["bizinfo"]
    today = SEOUL_TODAY
    rows = [
        ("cs9-grant-daegu-cafe", "대구 소상공인 카페 시설개선 지원", "대구", 45),
        ("cs9-grant-busan-rent", "부산 소상공인 임차료 지원", "부산", 30),
        ("cs9-grant-smart-store", "스마트상점 기술보급 사업", None, 60),
    ]
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM grants_catalog WHERE external_id LIKE 'cs9-grant-%%'")
        for external_id, title, region, days_left in rows:
            deadline = NOW + timedelta(days=days_left)
            cur.execute(
                "INSERT INTO grants_catalog(id, tenant_id, source, biz_type, region, deadline, "
                "external_id, title, source_url, source_type, trust_level, injection_policy, "
                "confidence, ttl_days, extracted_at, apply_start, apply_end) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"cs9-grant:{external_id}"),
                    DEV_TENANT_ID,
                    spec.source,
                    "카페",
                    region,
                    deadline,
                    external_id,
                    title,
                    f"https://www.bizinfo.go.kr/demo/{external_id}",
                    spec.source_type,
                    spec.trust_level,
                    spec.injection_policy,
                    spec.base_confidence,
                    spec.ttl_days,
                    NOW,
                    # 🔴 **`YYYYMMDD` 8자리다 — ISO 하이픈 형식이 아니다**(2026-08-21 실측).
                    #    `_optional_text(..., limit=8)` 이 10자를 거부해 `InvalidValue` →
                    #    화면은 `422 invalid_grant_data` 를 받는다. 세 행이 전부 같은
                    #    이유로 무효였는데, 응답은 어느 행이 문제인지 말하지 않는다 —
                    #    행을 하나씩 숨겨 가며 좁혔다.
                    today.strftime("%Y%m%d"),
                    deadline.date().strftime("%Y%m%d"),
                ),
            )


def seed_sales_and_costs(dsn: str, ids: dict[str, str]) -> None:
    """F05 — 매출과 원가. 둘 중 하나만 넣으면 `blocked` 가 그대로다.

    `finance.py::_read_inputs` 의 조건을 그대로 만족시킨다:
      · `menu_costs` — `effective_from <= 영업일`, `store_id` 는 매장별이 테넌트 기본을 이긴다
      · `sales`      — `COALESCE(business_date, sold_at 의 서울 날짜) = 영업일`
    """
    business_date = SEOUL_TODAY
    effective_from = business_date - timedelta(days=30)
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM sales WHERE source_row_id LIKE 'cs9-demo:%%'")
        cur.execute("DELETE FROM menu_costs WHERE source_ref LIKE 'cs9-demo:%%'")

        # ① 테넌트 공통 원가 (store_id NULL) — 표준 원가다.
        for menu_id, name, cost, price in MENUS:
            cur.execute(
                "INSERT INTO menu_costs(id, tenant_id, menu_id, name, unit_cost_krw, "
                "sell_price_krw, priced, store_id, basis_kind, source, source_ref, "
                "effective_from, created_at) VALUES (%s,%s,%s,%s,%s,%s,true,NULL,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"cs9-cost:{menu_id}"),
                    DEV_TENANT_ID,
                    menu_id,
                    name,
                    cost,
                    price,
                    "recipe",
                    "user_input",
                    f"cs9-demo:cost/{menu_id}",
                    effective_from,
                    NOW,
                ),
            )

        # ② 칠곡점만 원가가 높다 — 브리핑이 말하는 4.2%p 격차의 실물.
        for menu_id, name, cost, price in MENUS:
            cur.execute(
                "INSERT INTO menu_costs(id, tenant_id, menu_id, name, unit_cost_krw, "
                "sell_price_krw, priced, store_id, basis_kind, source, source_ref, "
                "effective_from, created_at) VALUES (%s,%s,%s,%s,%s,%s,true,%s,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"cs9-cost-chilgok:{menu_id}"),
                    DEV_TENANT_ID,
                    menu_id,
                    name,
                    cost + round(MARGIN_GAP_RATE * price),
                    price,
                    ids["칠곡점"],
                    "recipe",
                    "user_input",
                    f"cs9-demo:cost/chilgok/{menu_id}",
                    effective_from,
                    NOW,
                ),
            )

        # ③ 매출 — 영업일 하루치. **12곳 전부** (`daily_units` docstring 참조).
        for store_index, (store_name, _region, _address) in enumerate(STORES):
            units = daily_units(store_index)
            for (menu_id, _name, _cost, price), sold in zip(MENUS, units, strict=True):
                cur.execute(
                    "INSERT INTO sales(id, tenant_id, store_id, sold_at, menu_id, qty, amount, "
                    "units_sold, source, source_row_id, business_date, idempotency_key, "
                    "ingested_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        uuid5(NAMESPACE_URL, f"cs9-sale:{store_name}:{menu_id}"),
                        DEV_TENANT_ID,
                        ids[store_name],
                        NOW - timedelta(hours=6),
                        menu_id,
                        sold,
                        sold * price,
                        sold,
                        "user_input",
                        f"cs9-demo:sale/{store_name}/{menu_id}",
                        business_date,
                        f"cs9-demo-sale-{store_name}-{menu_id}",
                        NOW,
                    ),
                )


def _seeded(dsn: str, table: Literal["customer_cases", "incidents"], source_ref: str) -> bool:
    """이 **행 하나**가 이미 있는가.

    🔴 처음엔 "이 매장에 항목이 하나라도 있으면 건너뛴다" 로 썼는데, 그러면 앞서 손으로
       찔러 본 프로브 1건 때문에 **나머지 전부가 통째로 skip** 됐다(실측). 판정 단위가
       묶음이면 부분적으로 채워진 상태에서 영원히 안 채워진다 — 단위는 행이어야 한다.

    🔒 삭제 후 재삽입이 아니라 **존재 확인 후 삽입**인 이유: `incidents` 는 지울 수 없다.
       `incident_events` 가 append-only 라 트리거(`reject_incident_history_mutation`)가
       거부한다. 감사 무결성이라 우회하지 않는다.
    """
    # ⚠️ 두 테이블의 컬럼 이름이 **다르다**: `customer_cases.source_refs` 는 배열(복수형),
    #    `incidents.source_ref` 는 단수다. 같은 개념이라고 같은 이름일 것이라 가정했다가
    #    `UndefinedColumn` 을 받았다(실측). 한쪽 이름으로 둘 다 조회하지 않는다.
    query = (
        "SELECT count(*) FROM customer_cases WHERE tenant_id=%s AND %s = ANY(source_refs)"
        if table == "customer_cases"
        else "SELECT count(*) FROM incidents WHERE tenant_id=%s AND source_ref=%s"
    )
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        row = cur.execute(query, (DEV_TENANT_ID, source_ref)).fetchone()
    return bool(row and row[0])


def seed_inventory(ids: dict[str, str]) -> None:
    """F07 — 재고 스냅샷. ⚠️ `sourceMode` 는 `USER_INPUT`·`CSV` 만 받는다(실측)."""
    # 🔴 **스냅샷만 넣으면 전 품목이 `blocked` 다** (2026-08-21 실측). 사유가
    #    `policy_missing` 인데, 발주 판단은 SKU 정책(목표 커버일·안전재고·리드타임)이
    #    있어야 성립하기 때문이다. 재고량은 "얼마나 있나"고 정책은 "얼마면 모자란가"라,
    #    둘 중 하나만으로는 아무 말도 할 수 없다 — 그래서 fail-closed 다.
    lines = [
        ("원두 하우스블렌드", 8, "kg", 2.5, 18_000, 0.9),
        ("우유 1L", 24, "개", 9.0, 1_450, 0.95),
        ("바닐라 시럽", 3, "병", 0.4, 7_800, 0.8),
        ("테이크아웃 컵 12oz", 260, "개", 95.0, 85, 0.9),
        ("크루아상 생지", 40, "개", 38.0, 900, 0.85),
    ]
    policies = {
        "원두 하우스블렌드": (7, 5, 2, 1, 1),
        "우유 1L": (3, 12, 1, 12, 12),
        "바닐라 시럽": (14, 2, 3, 1, 1),
        "테이크아웃 컵 12oz": (10, 200, 4, 50, 50),
        "크루아상 생지": (4, 30, 2, 10, 10),
    }
    # 🔴 매출과 같은 이유로 **12곳 전부**다. 재고는 어느 매장을 골라도 있어야 하는 종류다.
    for store_index, (store_name, _region, _address) in enumerate(STORES):
        # 매장마다 수량을 조금 달리해 "발주 임박" 이 한 곳에만 걸리게 한다.
        tilt = store_index % 4
        status, detail = _api(
            "/v1/inventory/snapshots",
            {
                "storeId": ids[store_name],
                "observedAt": (NOW - timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
                "sourceMode": "USER_INPUT",
                "sourceWatermark": f"cs9-demo-inv-{store_name}",
                "idempotencyKey": f"cs9-demo-inv-{store_name}",
                "lines": [
                    {
                        "sku": sku,
                        "quantity": max(0, qty - tilt * (qty // 6)),
                        "unit": unit,
                        "dailyUsageUnits": usage,
                        "unitCostKrw": cost,
                        "confidence": conf,
                    }
                    for sku, qty, unit, usage, cost, conf in lines
                ],
            },
        )
        # ⚠️ 409 `record_conflict` 는 실패가 아니라 **멱등키가 이미 쓰였다**는 뜻이다.
        #    재실행 때 정상적으로 나오는 응답이므로 실패처럼 적지 않는다.
        note = "이미 있음" if status == 409 else detail
        print(f"  재고 {store_name:6} {status} {note}")

        # SKU 정책 — 없으면 위 스냅샷이 전부 `blocked` 로 떨어진다.
        for sku, unit, cover, safety, lead, pack, moq in (
            (name, u, *policies[name]) for name, _q, u, _usage, _cost, _conf in lines
        ):
            _api(
                f"/v1/inventory/policies/{urllib.parse.quote(sku, safe='')}",
                {
                    "storeId": ids[store_name],
                    "expectedVersion": 0,
                    "unit": unit,
                    "targetCoverDays": cover,
                    "safetyStockUnits": safety,
                    "leadTimeDays": lead,
                    "packSize": pack,
                    "minOrderQty": moq,
                    "supplierId": "cs9-demo-supplier",
                    "idempotencyKey": f"cs9-demo-pol-{store_name}-{sku}",
                },
                method="PUT",
            )


# 🔴 **F08·F09 를 채우면 F01(브리핑)이 흔들린다 — 기본 끔이다.**
#
#    사고와 고객 문의는 **설계상 사람의 주의를 요구하는 것**이라, 만들면 제품이 곧바로
#    `manager_cases` 를 만들어 브리핑의 "지금 볼 일" 에 올린다. 이건 제품이 옳게 도는
#    것이지 결함이 아니다.
#
#    그런데 이 시연의 중심 주장은 **"매장 12곳 중 3곳만 확인하면 됩니다"** 다(역제안 2).
#    사고 3건·문의 4건을 넣었더니 "지금 볼 일" 이 **3 → 4** 가 되면서 그 문장이 화면에서
#    사라졌고, `00-preflight`·`01-briefing`·`02-case-detail` 5건이 빨개졌다(2026-08-21 실측).
#
#    즉 **"F08·F09 화면에 데이터가 있다"** 와 **"3곳만 뜬다"** 는 서로를 밀어낸다.
#    둘 다 갖고 싶으면 시드한 사고·문의를 **종결**시켜야 하는데(해결코드·증거·잔여위험까지
#    필요한 전체 워크플로), 그러면 두 화면은 *종결된* 사례만 보여준다.
#
# 🔒 기본값은 **시연 서사를 지키는 쪽**이다. 필요하면 켠다:
#       CS9_SEED_CASES=1 uv run python scripts/seed_cheongsolro9_demo.py
#    ⚠️ 켠 뒤에는 `pnpm run e2e:demo` 가 5건 실패한다 — 그것이 정상이다.
SEED_ATTENTION_CASES = os.environ.get("CS9_SEED_CASES") == "1"


def seed_customer_cases(dsn: str, ids: dict[str, str]) -> None:
    """F08 — 고객 문의 2건."""
    if not SEED_ATTENTION_CASES:
        print("  문의       건너뜀 (CS9_SEED_CASES=1 로 켠다 — 브리핑 3건이 흔들린다)")
        return
    # 🔒 **기본 선택 매장(광안점)을 반드시 포함한다.** 화면은 선택된 매장을 보므로, 첫
    #    진입 매장에 아무것도 없으면 기능이 비어 보인다 — 실제로 그 상태를 한 번 만들었다.
    #    ⚠️ 그렇다고 12곳 전부에 넣지는 않는다. 모든 매장에 사고·클레임이 있는 그림은
    #       "정상인 매장은 접는다" 는 이 제품의 주장과 정면으로 어긋난다.
    cases = [
        ("광안점", "inquiry", "attention", "포장 누락 문의", "0"),
        ("칠곡점", "inquiry", "attention", "주문한 라떼가 아이스로 나왔다는 문의", "1"),
        ("해운대점", "review_issue", "normal", "리뷰에 대기 시간 관련 지적", "2"),
    ]
    for store_name, case_type, severity, _memo, suffix in cases:
        if _seeded(dsn, "customer_cases", f"channel:cs9-demo/case-{suffix}"):
            print(f"  문의 {store_name:6} 이미 있음")
            continue
        status, detail = _api(
            "/v1/customer-cases",
            {
                "storeId": ids[store_name],
                "caseType": case_type,
                "sourceRef": f"channel:cs9-demo/case-{suffix}",
                "channelRef": f"kakao:cs9-demo/ch-{suffix}",
                # 🔒 본문은 **참조만** 싣는다. 원문은 격리 저장소에 두는 것이 이 제품의 계약이고,
                #    시드가 그 계약을 우회하면 화면이 검증하는 것이 달라진다.
                "redactedBodyRef": f"redacted:cs9-demo/case-{suffix}",
                "occurredAt": (NOW - timedelta(hours=5)).isoformat().replace("+00:00", "Z"),
                "slaDueAt": (NOW + timedelta(hours=19)).isoformat().replace("+00:00", "Z"),
                "severity": severity,
            },
        )
        print(f"  문의 {store_name:6} {status} {detail}")


def seed_incidents(dsn: str, ids: dict[str, str]) -> None:
    """F09 — 사고 2건. 기본 끔 — `SEED_ATTENTION_CASES` 주석 참조."""
    if not SEED_ATTENTION_CASES:
        print("  사고       건너뜀 (CS9_SEED_CASES=1 로 켠다 — 브리핑 3건이 흔들린다)")
        return
    rows = [
        ("광안점", "facility_issue_reported", "제빙기 소음", False, "gwangan-icemaker"),
        ("해운대점", "facility_issue_reported", "냉동고 온도 경보", True, "haeundae-freezer"),
        ("수성점", "critical_staff_absence", "오픈 담당 결근", False, "suseong-absence"),
    ]
    for store_name, incident_type, _memo, major, slug in rows:
        if _seeded(dsn, "incidents", f"signal:cs9-demo/{slug}"):
            print(f"  사고 {store_name:6} 이미 있음")
            continue
        status, detail = _api(
            "/v1/incidents",
            {
                "storeId": ids[store_name],
                "incidentType": incident_type,
                "sourceRef": f"signal:cs9-demo/{slug}",
                "redactedSummaryRef": f"redacted:cs9-demo/{slug}",
                "startedAt": (NOW - timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
                "nextCheckAt": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "majorOperationalImpact": major,
            },
        )
        print(f"  사고 {store_name:6} {status} {detail}")


def seed_staff_tasks(ids: dict[str, str]) -> None:
    """운영 → 체크리스트(`/ops/checklist-status`) 가 읽는 업무 지시.

    ⚠️ **근태(`/ops/attendance`)는 여기서 못 채운다.** `clock-in`/`clock-out` 이 직원 계정을
       요구하는데 `staff` 가 0행이고, 직원 표면은 이번 시연 대상이 아니다(`12` §2 ⚪).
       데이터가 아니라 **경로가 없는 것**이라 시드로 열리지 않는다 — 구분해 둔다.
    """
    # 🔴 **수성점뿐이다 — 다른 매장은 403 이다** (2026-08-21 실측).
    #    같은 점주 계정으로 마진·사고·문의는 12곳 전부 통과하는데 이 엔드포인트만 막혔다.
    #    `tenant_memberships` 가 **수성점 한 곳**만 가리키고 있고, 이 경로는 테넌트 전역
    #    역할(`authz.TENANT_WIDE_ROLES_DEFAULT`)이 아니라 **매장 단위 멤버십**을 본다.
    #    즉 같은 제품 안에 인가 경로가 둘이다.
    # 🔒 **멤버십 행을 지어내 넣지 않는다.** 그건 데이터를 채우는 것이 아니라 인가를
    #    바꾸는 것이고, 그러면 시연이 실제 권한 모델과 다른 것을 보여주게 된다.
    tasks = [
        ("수성점", "마감 사진 재제출", 6),
        ("수성점", "냉장 온도 기록 확인", 3),
        ("수성점", "오픈 체크리스트 제출", 2),
        ("수성점", "폐기 로그 정리", 9),
    ]
    for store_name, title, due_hours in tasks:
        status, detail = _api(
            "/v1/staff-tasks",
            {
                "storeId": ids[store_name],
                # 🔒 배정 대상은 로컬 dev 신원과 같은 actor 다. 없는 사람을 지어내면
                #    화면이 "담당자 미상"으로 떨어져 무엇을 보여주려는지 흐려진다.
                "assigneeId": DEV_ACTOR_ID,
                "title": title,
                "dueAt": (NOW + timedelta(hours=due_hours)).isoformat().replace("+00:00", "Z"),
            },
        )
        note = "이미 있음" if status == 409 else detail
        print(f"  업무 {store_name:6} {status} {note}")


def seed_consented_customers(dsn: str, ids: dict[str, str]) -> None:
    """F10 전제 — **마케팅 동의를 준 고객**.

    🔴 POS 표본을 넣어 예측 품질을 넘겼더니 판정이 `insufficient_data` 에서
       `do_not_campaign` 으로 바뀌고 사유가 하나 남았다: `no_consented_audience`.
       캠페인은 *"동의한 사람이 하나도 없으면 하지 않는다"* 를 **구조적으로** 강제한다
       (`campaign_opportunity.py:119`). 좋은 규칙이고, 시연에서 설명할 값어치가 있다.

    🔒 **동의 기록을 먼저 만들고 그것을 참조한다.** 고객 행에 `consent_ref` 만 채워 넣으면
       "동의서 없는 동의" 가 되어, 이 제품이 지키려는 바로 그것을 시드가 우회한다.
       제외 사유는 세 갈래이고(`consent_missing_or_revoked`·`opted_out`·`frequency_cap`)
       화면이 그 수를 그대로 보여주므로, 일부러 **옵트아웃 1명**도 넣어 분모가 산다.
    """
    # 🔴 **수신거부 비율이 5% 를 넘으면 캠페인이 막힌다**(`maximum_opt_out_rate=0.05`).
    #    처음엔 5명 중 1명(20%)을 껐다가 `opt_out_rate_too_high` 로 되돌아왔다. 규칙이
    #    옳다 — 이탈률이 높은 명단에 또 보내지 않겠다는 것이다. 그래서 **명단을 늘려**
    #    비율을 현실적으로 만든다(24명 중 1명 ≈ 4.2%).
    # 🔒 수신거부 0명으로 만들지 않는다. 화면의 "제외" 집계가 0이면 그 칸이 무슨 뜻인지
    #    보여줄 수 없고, 동의·이탈을 세고 있다는 사실 자체가 전달되지 않는다.
    people = [(f"cs9-demo-cust-{n}", 2 + (n * 3) % 12, False) for n in range(1, 24)]
    people.append(("cs9-demo-cust-24", 9, True))
    # 🔴 **동의 기록의 `subject_id` 가 `customerRef` 와 글자 그대로 같아야 한다**
    #    (`growth.py::_verify_marketing_consent` 가 `subject_id=%s` 로 대조한다).
    #    처음엔 고객 참조에 매장 접미사를 붙이고 동의는 접미사 없이 넣어 **20건 전부 422**
    #    였다. 응답은 `invalid_growth_input` 한 줄이라 어느 필드가 어긋났는지 말하지 않는다.
    # ⚠️ `channel` 도 **`kakao_friendtalk`** 고정이다 — `web` 으로 넣으면 같은 422 다.
    #    마케팅 동의는 "어느 채널로 받기로 했는가" 까지가 동의의 내용이라 그렇다.
    targets = ("칠곡점", "수성점", "광안점", "해운대점")
    refs = [
        (f"{ref}@{store_name}", visits, opted_out)
        for store_name in targets
        for ref, visits, opted_out in people
    ]
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        for customer_ref, _visits, _out in refs:
            cur.execute(
                "INSERT INTO consent_records"
                "(id, tenant_id, subject_id, purpose, channel, status, version, recorded_at) "
                "VALUES (%s,%s,%s,'marketing','kakao_friendtalk','granted',%s,%s) "
                "ON CONFLICT (id) DO NOTHING",
                (
                    str(uuid5(NAMESPACE_URL, f"cs9-consent:{customer_ref}")),
                    DEV_TENANT_ID,
                    customer_ref,
                    SEOUL_TODAY,
                    NOW,
                ),
            )

    for store_name in targets:
        failures = 0
        for ref, visits, opted_out in people:
            customer_ref = f"{ref}@{store_name}"
            status, detail = _api(
                "/v1/growth/customers",
                {
                    "storeId": ids[store_name],
                    "customerRef": customer_ref,
                    "visits": visits,
                    "consentId": str(uuid5(NAMESPACE_URL, f"cs9-consent:{customer_ref}")),
                    "optedOut": opted_out,
                    "sendsInPeriod": 0,
                },
                method="PUT",
            )
            if status >= 400:
                failures += 1
                print(f"    🔴 {customer_ref} {status} {detail}")
        print(f"  고객 {store_name:6} {len(people) - failures}/{len(people)}명 (수신거부 1)")


def seed_demand_forecast(ids: dict[str, str]) -> None:
    """F10 전제 — 수요 예측.

    ⚠️ **이것만으로는 캠페인 화면이 안 열린다.** 부족 사유 6종 중 둘이 재고·마진이라
       `seed_inventory`·`seed_sales_and_costs` 뒤에 와야 한다.

    🔴 **POS 표본으로 넣는다 — 수기 입력으로는 캠페인이 구조적으로 안 열린다.**
       `phase2_growth.py:401` 이 수기 입력을 **항상** `confidence=0.5`·`degraded=True` 로
       고정하는데(값이 무엇이든 상관없다) 캠페인은 `≥0.6` 을 요구한다. 즉 *"손으로 친
       숫자로는 캠페인을 추천하지 않는다"* 가 제품의 설계다.

    ⚠️ **그래서 이 시드는 화면에 "POS 연동된 상태" 를 만든다.** 시연에서 이 화면을 열면
       대표는 **POS 가 붙어 있다고 읽는다.** 실제로는 아직 아니다(`12` §2 · POS 실배선은
       PLAN_02/37 소관). 발표자는 *"POS 를 연결하면 이 화면이 이렇게 됩니다"* 로 말한다.
       숫자는 합성이고 출처 표기는 `pos` 다 — 이 두 사실을 알고 열어야 한다.
    """
    # 매출·재고와 같은 이유로 12곳 전부다 — 예측이 없는 매장은 캠페인 화면에서 부족 사유가
    # **4개**로 늘어난다(예측 자체가 없으니 품질·신선도·수요·처리량을 전부 모른다).
    for store_name, _region, _address in STORES:
        status, detail = _api(
            "/v1/ops/demand-forecasts",
            {
                "storeId": ids[store_name],
                # ⚠️ `DemandSampleBody` 는 `slot`·`units`·`qualityScore` 다 — 시각이 아니라
                #    **슬롯 이름**을 받는다. `observedAt` 로 넣었다가 422 를 받고 고쳤다.
                # 🔒 `qualityThreshold` 기본값이 0.8 이라 표본 품질 평균이 그 아래면
                #    POS 표본이 있어도 수기 입력으로 강등된다(`phase2_growth.py:398`).
                "posSamples": [
                    {"slot": slot, "units": units, "qualityScore": 0.92}
                    for slot, units in (
                        ("D-1", 470),
                        ("D-2", 455),
                        ("D-3", 512),
                        ("D-4", 498),
                        ("D-5", 441),
                    )
                ],
                "unitsPerStaff": 120,
                "orderDays": 3,
                "seasonMultiplier": 1.05,
            },
        )
        print(f"  수요예측 {store_name:6} {status} {detail}")


def verify(dsn: str) -> None:
    """행이 들어갔는지가 아니라 **모양이 맞는지**를 본다."""
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        stores = cur.execute(
            "SELECT count(*) FROM stores WHERE tenant_id=%s", (DEV_TENANT_ID,)
        ).fetchone()
        cases = cur.execute(
            "SELECT count(*) FROM manager_cases WHERE tenant_id=%s AND source_ref LIKE %s",
            (DEV_TENANT_ID, "decision:cheongsolro9-demo:%"),
        ).fetchone()
        proposals = cur.execute(
            "SELECT count(*) FROM pending_writes "
            "WHERE tenant_id=%s AND kind='product_proposal' AND status='pending'",
            (DEV_TENANT_ID,),
        ).fetchone()
        policies = cur.execute(
            "SELECT count(*) FROM delegation_policy_versions WHERE tenant_id=%s",
            (DEV_TENANT_ID,),
        ).fetchone()
        # 🔒 **개수가 아니라 모양이다.** `MATCH_CONFIRMED` 인데 `map_place_ref` 가 없는 행은
        #    제품이 만들 수 없는 상태이고, 화면은 그것을 "지도 확인 전"으로 읽는다.
        confirmed = cur.execute(
            "SELECT count(*) FROM stores WHERE tenant_id=%s AND map_state=%s "
            "AND map_place_ref IS NOT NULL",
            (DEV_TENANT_ID, MapState.CONFIRMED),
        ).fetchone()
        # 🔒 저장된 과금 대상 수가 실제 매장 수와 어긋나면 `/settings/billing` 과
        #    `/settings/stores` 가 서로 다른 수를 말한다.
        billable = cur.execute(
            "SELECT billable_stores FROM billing_subscriptions WHERE tenant_id=%s",
            (DEV_TENANT_ID,),
        ).fetchone()

    def row(label: str, value: Any, expected: int) -> None:
        got = value[0] if value else "?"
        mark = "✅" if got == expected else "🔴"
        print(f"  {mark} {label:16} {got}행  (기대 {expected})")

    print()
    row("stores", stores, 12)
    row("지도 확정(ref 有)", confirmed, 12)
    row("과금 대상 매장", billable, 12)
    row("manager_cases", cases, 3)
    row("승인 대기 제안", proposals, 2)
    row("위임 정책 version", policies, 2)
    print(
        "\n🔴 **행 개수는 합격 판정이 아니다.** 화면이 그 행을 읽는지를 봐야 한다 (SPEC §7):\n"
        "   curl -s -H 'Authorization: Bearer e2e-mock-access-token' \\\n"
        "        http://127.0.0.1:8080/v1/manager/briefings/today\n"
        "   → `store_scope` 12 · `decision_items` 3 · `source_freshness` fresh\n"
        "   (`normal_summary.store_count` 는 접힌 수가 아니라 **접근 가능 전체**라 12 다)"
    )


def main() -> int:
    admin_dsn = sys.argv[1] if len(sys.argv) > 1 else ADMIN_DSN
    guard(admin_dsn)
    guard(APP_DSN)

    print("매장 12곳 …")
    ids = seed_stores(admin_dsn)
    print("확인 필요 케이스 3건 …")
    seed_cases(APP_DSN, ids)
    print("승인 대기 제안 2건 …")
    seed_approvals(ids["수성점"])
    print("위임 정책 2건 …")
    seed_policies()

    # 🔒 **순서가 의미를 갖는다.** F10(캠페인)은 재고·마진이 있어야 판단이 서므로
    #    마지막이다. 앞의 둘을 건너뛰고 수요예측만 넣으면 화면은 그대로 비어 있다.
    print("매장 프로필(연매출·직원수) …")
    seed_store_profiles(admin_dsn)
    print("지원사업 공고 3건 …")
    seed_grants_catalog(admin_dsn)
    print("매출·원가 …")
    seed_sales_and_costs(admin_dsn, ids)
    print("재고 스냅샷 …")
    seed_inventory(ids)
    print("고객 문의 …")
    seed_customer_cases(admin_dsn, ids)
    print("사고 …")
    seed_incidents(admin_dsn, ids)
    print("업무 지시 …")
    seed_staff_tasks(ids)
    print("마케팅 동의 고객 …")
    seed_consented_customers(admin_dsn, ids)
    print("수요 예측 …")
    seed_demand_forecast(ids)

    verify(admin_dsn)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
