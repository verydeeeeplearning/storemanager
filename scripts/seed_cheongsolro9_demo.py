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
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.run_local_dev_api import DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from src.domain.entities.manager_case import ManagerCaseKind  # noqa: E402

# 🔒 상태 문자열을 손으로 적지 않는다 — 제품이 철자를 바꾸면 시드가 조용히 빗나간다.
from src.domain.entities.onboarding import MapState, StoreOnboardingState  # noqa: E402
from src.domain.services.manager_case_projection import FeatureCaseProjection  # noqa: E402
from src.domain.value_objects.approval import ApprovalContract  # noqa: E402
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
    cur.execute(
        "UPDATE billing_subscriptions SET billable_stores=("
        "  SELECT count(*) FROM stores WHERE tenant_id=%s"
        "    AND (onboarding_state=%s OR map_state=%s)"
        "), updated_at=now() WHERE tenant_id=%s RETURNING billable_stores",
        (
            DEV_TENANT_ID,
            StoreOnboardingState.ACTIVE,
            MapState.CONFIRMED,
            DEV_TENANT_ID,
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


def _api(path: str, body: dict[str, Any]) -> tuple[int, str]:
    request = urllib.request.Request(
        f"{API_BASE}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {DEV_TOKEN}", "content-type": "application/json"},
        method="POST",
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
    verify(admin_dsn)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
