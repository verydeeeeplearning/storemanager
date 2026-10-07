"""가맹 본사 시연 시드. 실 엔진이 계산할 재료를 넣는다.

원래 요구사항은 고객사 미팅 기록의 `09_구현_SPEC_데모.md` §6 이다.
고객사 미팅 기록은 2026-09-15 에 삭제했고, 원문은 커밋 `4a171237` 의 `docs/biz/` 에 있다.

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

    uv run python scripts/seed/seed_franchise_demo.py

## 고객사 맞춤

지도 후보에 보이는 브랜드 이름은 `DEMO_BRAND_NAME` 으로 바꾼다.
기본값은 '데모 브랜드' 다. 식별자 네임스페이스 `franchise-demo` 는 이름과
무관하게 고정한다. 따라서 이름을 바꿔 재시드해도 행이 두 벌로 늘지 않는다.
반면 2026-09-15 이전의 옛 네임스페이스로 시드한 DB 는 `seed_stores` 가
거부하므로, `storeos_dev` 를 다시 만든 뒤 시드해야 한다.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast, get_args
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from src.application.use_cases.product_actions import (  # noqa: E402
    ProductIdentity,
    ProductRole,
)
from src.domain.agents.value_objects.ids import StoreId  # noqa: E402
from src.domain.entities.manager_case import ManagerCaseKind  # noqa: E402

# 🔒 상태 문자열을 손으로 적지 않는다 — 제품이 철자를 바꾸면 시드가 조용히 빗나간다.
from src.domain.entities.onboarding import (  # noqa: E402
    BillingState,
    MapState,
    StoreOnboardingState,
)
from src.domain.services.delegation_policy import (  # noqa: E402
    DelegationScope,
    create_delegation_policy_version,
)
from src.domain.services.manager_case_projection import FeatureCaseProjection  # noqa: E402
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION  # noqa: E402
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

# 🔒 종착지 목록은 도메인이 소유한다(손으로 적으면 새 상태가 조용히 빠진다).
from src.domain.value_objects.run_state import TERMINAL_STATES  # noqa: E402
from src.infrastructure.agents.persistence.observation_projection import (  # noqa: E402
    CriterionFact,
    ObservationProjector,
)
from src.infrastructure.agents.persistence.observation_source import (  # noqa: E402
    read_manual_check_facts,
    read_notice_facts,
    read_store_facts,
)
from src.infrastructure.agents.store_seam import PostgresTenantStore  # noqa: E402
from src.infrastructure.api.operations import (  # noqa: E402
    AUTO_ASSIGN_FEATURE_ID,
    PostgresOperationsService,
)
from src.infrastructure.persistence.delegation_policy_repository import (  # noqa: E402
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_case_projector import (  # noqa: E402
    PostgresFeatureCaseProjector,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope  # noqa: E402
from src.infrastructure.storage.local_file_storage import LocalFileStorage  # noqa: E402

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

#: 지도 후보에 표시하는 브랜드 이름이다. 고객사 시연 때 `DEMO_BRAND_NAME` 으로 설정한다.
#: 🔒 식별자는 이 값에서 유도하지 않는다.
#:    따라서 이름을 바꿔 재시드해도 매장이 늘지 않는다.
DEMO_BRAND_NAME = os.environ.get("DEMO_BRAND_NAME") or "데모 브랜드"

# 🔒 가상 매장명이다(결정 2026-08-21).
#    실제 매장 이름에 "지원 종료 D-30"·"운영 신호 저하" 를 표시하면,
#    고객사 대표가 아는 점주에 대한 부정적 서술이 된다.
#    따라서 브랜드 이름은 `DEMO_BRAND_NAME` 으로 설정하고, 매장 이름은 가상 값을 사용한다.
#    결정을 적은 시연 기획 문서는 2026-09-15 에 삭제했으며, 원문은 커밋 `4a171237` 에 있다.
#
#    대구 7개, 부산 5개다. 매장이 한 권역에 집중된 가맹 본사를 가정한 배치다.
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
    return str(uuid5(NAMESPACE_URL, f"store-os:franchise-demo:store:{name}"))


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
    return f"franchise-demo:place:{name}"


def guard(dsn: str) -> None:
    if not dsn.rsplit("/", 1)[-1].startswith("storeos_dev"):
        raise SystemExit(f"거부: {dsn!r} 은 dev DB 가 아니다 — pytest 공유 DB 를 덮어쓸 수 있다")


def refuse_stores_from_an_old_namespace(cur: Any) -> None:
    """옛 식별자 네임스페이스로 시드한 매장이 남아 있으면 시드를 멈춘다.

    🔴 **식별자 네임스페이스가 2026-09-15 에 바뀌었다.** 그 전에 시드한 DB 에는
       같은 이름의 매장이 옛 id 로 남아 있다. 그대로 upsert 하면 그 매장이 새 id 로
       한 번 더 생기고, 매출·원가·동의처럼 접두사로 구분하는 행도 두 벌이 된다.
       화면은 그 상태를 오류가 아니라 늘어난 숫자로 보여주므로 사람이 알아채기 어렵다.

    🔒 이름은 같고 id 가 다른 매장만 센다. 따라서 새 DB 와 새 네임스페이스로 이미
       시드한 DB 는 그대로 통과한다.
    """
    expected = {
        name: DEV_STORE_ID if index == 0 else store_uuid(name)
        for index, (name, _region, _address) in enumerate(STORES)
    }
    rows = cur.execute(
        "SELECT name, id::text FROM stores WHERE tenant_id=%s AND name = ANY(%s)",
        (DEV_TENANT_ID, list(expected)),
    ).fetchall()
    stale = sorted(name for name, store_id in rows if store_id != expected[name])
    if stale:
        raise SystemExit(
            f"거부: 옛 식별자 네임스페이스로 시드한 매장이 남아 있다({', '.join(stale)}). "
            "`storeos_dev` 를 다시 만든 뒤 시드한다(절차: docs/agents/e2e-control.md §B)."
        )


def seed_stores(dsn: str) -> dict[str, str]:
    """매장 12곳. 첫 매장은 **기존 DEV_STORE_ID 를 재사용**한다 — 그 행에 멤버십이 달려 있다."""
    ids: dict[str, str] = {}
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        # 라이브 E2E 가 남긴 테스트 매장을 치운다. 이름이 화면에 그대로 뜬다.
        cur.execute(
            "DELETE FROM stores WHERE tenant_id=%s AND name LIKE 'E2E-LIVE%%'",
            (DEV_TENANT_ID,),
        )
        refuse_stores_from_an_old_namespace(cur)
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
                    str(uuid5(NAMESPACE_URL, f"store-os:franchise-demo:candidate:{name}")),
                    DEV_TENANT_ID,
                    store_id,
                    ref,
                    f"{DEMO_BRAND_NAME} {name}",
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
            str(uuid5(NAMESPACE_URL, "store-os:franchise-demo:subscription")),
            DEV_TENANT_ID,
            BillingState.ACTIVE,
            DEV_TENANT_ID,
            StoreOnboardingState.ACTIVE,
            MapState.CONFIRMED,
            "franchise-demo-plan",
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
    due_hours_ahead: float | None = None,
) -> FeatureCaseProjection:
    observed = NOW - timedelta(minutes=observed_minutes_ago)
    return FeatureCaseProjection(
        tenant_id=DEV_TENANT_ID,
        store_id=store_id,
        feature_id=feature_id,
        primary_capability_id=capability,
        source_type="daily_decision",
        source_ref=f"{DEMO_CASE_SOURCE_PREFIX}{slug}",
        goal_ref="goal:daily-store-operations",
        title=title,
        kind=ManagerCaseKind.DECISION,
        severity=severity,
        user_attention=UserAttention.DECISION,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store-manager",
        observed_at=observed,
        stale_after=observed + timedelta(hours=8),
        source_watermark=f"franchise-demo-{slug}-v1",
        confidence=1.0,
        confidence_basis="deterministic_rule",
        data_source_mode=DataSourceMode.LIVE,
        effect_capability=EffectCapability.PROPOSAL_ONLY,
        canonical_refs=(f"decision:franchise-demo:{slug}",),
        evidence_refs=(f"evidence:franchise-demo:{slug}",),
        next_check_at=NOW + timedelta(minutes=30),
        # 🔴 **기한이 한 번도 심기지 않았다** — 컬럼도 계약도 있는데 3건 전부 `None`
        #    이었다(실측 2026-08-25). 그래서 알림함이 *"오늘 안에 정해야 하는 일"* 을
        #    셀 수 없었다.
        # 🔒 절대 시각이 아니라 **`NOW` 기준 오프셋**이다. `오늘 18시` 를 박으면
        #    서울 자정~오전 9시에 시드할 때 하루가 밀린다(`[[timezone-boundary-defects]]`).
        due_at=(None if due_hours_ahead is None else NOW + timedelta(hours=due_hours_ahead)),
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
            hashlib.sha256(f"franchise-demo:{slug}".encode()).hexdigest()
            if action_kind is NextActionKind.APPROVE
            else None
        ),
    )


DEMO_CASE_SOURCE_PREFIX = "decision:franchise-demo:"

#: 케이스를 지우려면 잠깐 내려야 하는 append-only 트리거 — (표, 트리거 이름).
#: ⚠️ 이름을 손으로 적는다. 바뀌면 `ALTER TABLE` 이 즉시 에러를 내므로 조용히 빗나가지
#:    않는다 — 못 지운 채 성공하는 것보다 낫다. (`scripts/e2e/reset_live_e2e.py` 와 같은 표.)
_CASE_AUDIT_APPEND_ONLY = (
    ("manager_case_events", "manager_case_event_append_only"),
    ("manager_case_links", "manager_case_link_append_only"),
)


def purge_foreign_cases(dsn: str) -> int:
    """시드가 만들지 않은 케이스를 지운다 — **재생성이 재생성이려면 필요하다**.

    🔴 **리허설이 남긴 케이스가 시연 대본을 조용히 바꿨다**(실측 2026-08-25).
       `pnpm run e2e:rehearsal` 이 만든 캠페인 건(`campaign-opportunity:…`)이 칠곡점
       것이라, 브리핑 상단 3줄에 끼어들며 **수성점 건을 밀어냈다.** 시드를 다시 돌려도
       사라지지 않는다 — 시드는 자기 3건을 upsert 할 뿐 남의 행을 건드리지 않았다.

    🔒 **`verify()` 는 이것을 못 봤다.** 그 검사는 `source_ref LIKE 'decision:…'` 로
       세므로 답이 언제나 3 이다 — **세는 대상이 화면이 읽는 대상과 다르다.** 그래서
       아래 `manager_cases_total` 검사를 함께 넣었다(화면과 같은 것을 센다).

    ⚠️ FK 가 `NO ACTION` 이라 자식(`manager_case_events`·`manager_case_links`)을 먼저
       지운다. 범위는 **데모 테넌트 + 시드 접두사가 아닌 것**뿐이다.

    ⚠️ **감사 표는 append-only 라 DELETE 가 트리거로 거부된다** — 그 거부에는 관리자
       예외가 없다(`manager case audit is append-only`, 실측). 그래서 잠깐 내렸다가
       **`finally` 로 반드시 되켠다**. 같은 관용구가 `scripts/e2e/reset_live_e2e.py` 에 있고,
       이 스크립트가 **dev DB 로 못박혀 있는**(`guard`) 이유가 바로 이것이다.

    🔴 **옛 식별자 네임스페이스로 시드한 DB 에서는 지우지 않는다** (리뷰 2026-09-15).
       옛 네임스페이스 DB 의 시드 케이스 3건은 옛 접두사를 가지므로 아래 삭제 조건에 해당한다.
       시드 경로는 `seed_stores` 가 먼저 거부하지만, 시연 리셋(`reset_demo_runs.py`)은 삭제
       함수를 바로 호출한다. 따라서 삭제 전에 매장 id 로 옛 시드를 확인하고 중단한다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        refuse_stores_from_an_old_namespace(cur)
    return _delete_cases(dsn, "source_ref NOT LIKE %s", (DEMO_CASE_SOURCE_PREFIX + "%",))


def purge_seeded_cases(dsn: str) -> int:
    """시드가 만든 케이스를 지운다 — **다시 만들기 위해서**.

    🔴 시드는 자기 3건을 upsert 할 뿐이라 **이미 있는 케이스를 건드리지 않는다.**
       그래서 `due_at` 같은 새 필드를 심어도 재실행으로는 반영되지 않았다(실측
       2026-08-25: 재시드 후에도 3건 전부 `None`). "시드가 데이터를 만든다" 가 실제로는
       *처음 한 번만* 이었다.

    🔒 **관측 시각도 이때 함께 신선해진다.** 종전에는 재실행해도 `updated_at` 이
       그대로라 브리핑 헤더에 `오래된 자료 · 실행 전 재확인` 이 박혔고, 그 해결책이
       *"DB 를 새로 만든다"* 였다. 지우고 다시 만들면 그 우회가 필요 없다.

    ⚠️ 케이스 id 가 바뀐다. 케이스 id 를 외워 두는 산출물(리허설 캡처 등)은 함께
       다시 만들어야 한다.
    """
    return _delete_cases(dsn, "source_ref LIKE %s", (DEMO_CASE_SOURCE_PREFIX + "%",))


def _delete_cases(dsn: str, where: str, params: tuple[Any, ...]) -> int:
    """케이스와 그 감사 기록을 지운다.

    ⚠️ FK 가 `NO ACTION` 이라 자식(`manager_case_events`·`manager_case_links`)을 먼저
       지운다. 범위는 항상 **데모 테넌트** 안이다.

    ⚠️ **감사 표는 append-only 라 DELETE 가 트리거로 거부된다** — 그 거부에는 관리자
       예외가 없다(`manager case audit is append-only`, 실측). 그래서 잠깐 내렸다가
       **`finally` 로 반드시 되켠다**. 같은 관용구가 `scripts/e2e/reset_live_e2e.py` 에 있고,
       이 스크립트가 **dev DB 로 못박혀 있는**(`guard`) 이유가 바로 이것이다.
    """
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            f"SELECT case_id FROM manager_cases WHERE tenant_id=%s AND {where}",
            (DEV_TENANT_ID, *params),
        )
        targets = [row[0] for row in cur.fetchall()]
        if not targets:
            return 0
        for table, trigger in _CASE_AUDIT_APPEND_ONLY:
            cur.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
        try:
            for table, _ in _CASE_AUDIT_APPEND_ONLY:
                cur.execute(
                    f"DELETE FROM {table} WHERE tenant_id=%s AND case_id = ANY(%s)",
                    (DEV_TENANT_ID, targets),
                )
            cur.execute(
                "DELETE FROM manager_cases WHERE tenant_id=%s AND case_id = ANY(%s)",
                (DEV_TENANT_ID, targets),
            )
        finally:
            for table, trigger in _CASE_AUDIT_APPEND_ONLY:
                cur.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")
        conn.commit()
        # 🔒 **보호가 돌아왔는지 되읽는다.** 내려간 채로 남으면 이 DB 의 다음 실행이
        #    전부 append-only 없이 돌고, 그것은 조용하다.
        cur.execute(
            "SELECT tgname FROM pg_trigger WHERE tgname = ANY(%s) AND tgenabled = 'D'",
            ([t for _, t in _CASE_AUDIT_APPEND_ONLY],),
        )
        still_down = [row[0] for row in cur.fetchall()]
        if still_down:
            raise RuntimeError(f"append-only 트리거가 내려간 채로 남았다: {still_down}")
    return len(targets)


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
                # 🔒 세 건이 기한 세 상태를 각각 보여준다 — **지남 · 임박 · 여유**.
                #    전부 같은 상태면 화면이 그 구분을 하는지 시연에서 알 수 없다.
                #
                # 🔴 **오프셋은 시드 유효 창을 정한다.** 처음엔 −2h · +5h · +30h 로
                #    심었는데, 그러면 시드 5시간 뒤에 `+5h` 가 지남으로 넘어가고
                #    6시간 뒤에 `+30h` 가 임박으로 내려온다 — 데모 스위트의 초록이
                #    코드가 아니라 **시드를 언제 돌렸는지**에 대한 진술이 된다.
                #    −2 / +20 / +72 는 **20시간** 동안 세 상태를 유지한다.
                "due_hours_ahead": -2,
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
                "due_hours_ahead": 20,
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
                "due_hours_ahead": 72,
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
            actor_ref="seed:franchise-demo",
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

#: 🔴 **포트를 박아 두면 8080 이 남의 것일 때 이 시드를 돌릴 방법이 없다** (실측
#:    2026-08-31: 이 기계에서는 무관한 컨테이너가 8080 을 잡고 있었고, 그 `/healthz` 가
#:    `{"status":"ok"}` 를 돌려줘서 **닿았다고 착각하기까지 쉬웠다**).
#: 🔒 `run_local_dev_api.py` 는 이미 `LOCAL_DEV_API_PORT` 를 읽고 playwright 설정 넷이
#:    전부 그것을 넘긴다 — 이 스크립트만 따라가지 않고 있었다. 같은 이름을 쓴다.
API_BASE = f"http://127.0.0.1:{os.environ.get('LOCAL_DEV_API_PORT', '8080')}"
DEV_TOKEN = "e2e-mock-access-token"

#: 🔴 **API 오류를 print 로만 흘리면 아무도 못 본다** (실측 2026-08-24).
#:    503(기능 플래그 꺼짐)·401 은 진행 줄과 똑같이 생겼고, `verify()` 는 API 로 심는
#:    아홉 중 둘만 센다. 그래서 여기 모아 두고 `main()` 이 exit code 로 싣는다.
#:    `test/unit/test_demo_seed_failure_is_loud.py` 가 이 배선을 고정한다.
API_FAILURES: list[str] = []

#: 🔒 **409 는 실패가 아니다.** 시드는 다시 돌릴 수 있어야 하고, 재실행이 늘 빨가면
#:    빨간 것이 정상이 되어 이 신호 전체가 죽는다.
_IDEMPOTENT_CONFLICT = 409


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
            # 🔴 **성공 본문을 버리지 않는다** (PLAN_56 Phase 7). 예전에는 `""` 를
            #    돌려줬는데, 그러면 만들어진 것의 **id 를 알 수 없다** — 근무 주기를
            #    만들고 그 주기에 초안을 걸 수가 없었다. 실패만 자세히 적고 성공은
            #    비워 두는 것이 자연스러워 보였지만, 성공의 산물이 다음 단계의 입력이다.
            return _record(path, response.status, response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as error:
        return _record(path, error.code, _read_error(error))
    except urllib.error.URLError as error:
        # 🔒 연결 자체가 안 되면 **즉시** 멈춘다. 계속 시도해 봐야 전부 같은 실패이고,
        #    실패 아홉 줄은 원인 한 줄보다 읽기 어렵다.
        raise SystemExit(
            f"로컬 API({API_BASE}) 에 닿지 못했다 — "
            f"`scripts/dev/run_local_dev_api.py` 를 먼저 띄운다. {error}"
        ) from error


def _read_error(error: urllib.error.HTTPError) -> str:
    """본문이 없는 오류도 있다(테스트가 만든 것·204 등) — 없으면 빈 문자열이다."""
    try:
        return error.read().decode("utf-8", "replace")[:160]
    except (AttributeError, ValueError):
        return ""


def _note(status: int, detail: str) -> str:
    """로그 한 줄용 요약.

    🔒 **성공 본문을 화면에 쏟지 않는다.** `_api` 가 성공 본문을 돌려주게 되면서
       (Phase 7 — 만든 것의 id 가 다음 단계의 입력이라) 기존 로그가 JSON 통짜를
       뱉기 시작했다. 시드 로그는 사람이 읽는다.
    """
    if status == _IDEMPOTENT_CONFLICT:
        return "이미 있음"
    return "" if 200 <= status < 300 else detail[:160]


def _record(path: str, status: int, detail: str) -> tuple[int, str]:
    """상태를 돌려주되, 실패면 **버리지 않고 적는다**."""
    if not (200 <= status < 300 or status == _IDEMPOTENT_CONFLICT):
        API_FAILURES.append(f"{path} → {status} {detail}".rstrip())
    return status, detail


def seed_approvals(dsn: str, store_id: str) -> None:
    """승인함에 뜰 제안 2건. R3 라 `proposal_pending` 으로 떨어진다(실행되지 않는다).

    🔴 **먼저 지운다** (실측 2026-08-25). `/v1/actions` 는 `idempotencyKey` 로 멱등해서,
       시연 리허설에서 제안을 한 번 승인해 두면 재시드가 **200 을 돌려주면서 상태를
       되돌리지 않는다.** 다음 실행의 승인함은 조용히 한 건 짧아진다 — 화면에는 오류가
       없고 그냥 카드가 하나 적다.

    🔒 지우고 **API 로 다시 만든다**. 손으로 `status='pending'` 으로 UPDATE 하면 행은
       돌아오지만 그것은 `stage_product_action` 이 위험도를 보고 만든 행이 아니다
       (이 파일 §승인함 머리말과 같은 이유).

    ⚠️ 지워도 안전한 근거: `pending_writes` 를 참조하는 FK 가 없고, R3 승인은 하위 효과를
       만들지 않는다 — 실측으로 `approval_requests`·`orders`·`outbox` 모두 0행이었다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM pending_writes WHERE tenant_id=%s AND idempotency_key LIKE %s",
            (DEV_TENANT_ID, "franchise-demo-%"),
        )
    # 🔴 **제안이 실을 수 있는 자유 문장은 이것 하나뿐이다** (PLAN_56 Phase 5).
    #    `stage_product_action` 이 만드는 `pending_writes.diff` 는 `action` 만 담는다 —
    #    근거를 넣을 별도 칸이 없다. 그래서 `제목 — 근거` 로 한 줄에 싣고 화면이 가른다
    #    (`web/lib/approval-decision-context.splitPreview`).
    #
    # 🔒 **제목은 그대로 둔다.** 시연 문서와 데모 스위트가 그 문구로 항목을 찾는다
    #    (`DEMO_PROPOSALS`) — 앞을 바꾸면 그쪽이 조용히 못 찾는다.
    #
    # ⚠️ `_FORBIDDEN_EXTERNAL_EFFECTS`(자동 제출·세금 신고·지원금 제출·계약 체결)를
    #    문장에 넣으면 `/v1/actions` 가 403 으로 거부한다.
    for surface, action, key in (
        (
            "orders",
            "우유 발주 단가 조정 제안 — 3개월 평균 대비 12% 올랐습니다. "
            "그대로 두면 이번 달 재료비가 18만원 늘어납니다.",
            "franchise-demo-orders-1",
        ),
        (
            "campaigns",
            "재방문 쿠폰 발송 제안 — 60일 넘게 안 오신 단골 24명이 대상입니다. "
            "지난 회차에는 5명이 다시 오셨습니다.",
            "franchise-demo-campaigns-1",
        ),
    ):
        status, detail = _api(
            "/v1/actions",
            {"surface": surface, "action": action, "idempotencyKey": key, "storeId": store_id},
        )
        print(f"  {surface:12} {status} {_note(status, detail)}")


# 🔒 **아래 본문의 `thresholds`·`a1_bundle_limits`·`digest_schedule`·`escalation_chain`
#    키는 화면 어휘와 짝이다.** `web/lib/feature-vocab.ts` 에 없는 키를 쓰면 시연 화면에
#    영문 키가 그대로 뜬다 — `test/harness/test_policy_vocabulary_parity.py` 가 두 파일을
#    맞물려 고정한다.
#
# ⚠️ 그 센서는 이 본문을 **AST 로 직접 훑는다.** 여기에 키 목록을 상수로 또 적지 않는다 —
#    적는 순간 세 번째 정본이 생기고, 목록이 본문과 어긋나면 센서가 어긋난 목록을
#    통과시킨다(`sync-list-cannot-count-itself`).
def seed_policies() -> None:
    """위임 정책 — 서버 기본값이 **영어**라 화면에 영문이 뜬다. 한글 운영 문장으로 덮는다.

    🔴 **정책이 두 개뿐이고 한도가 전부 비어 있었다** (실측 2026-08-25). 그래서
       *"기능마다 자율성을 다르게 둔다"* 를 말로만 하고 화면은 두 줄만 달랐다. 대표가
       묻는 것은 *"어디까지 맘대로 하나"* 이고 그 답은 **숫자**다 — 발주 30만원까지,
       마진 3%p 떨어지면, 대상 200명까지.

    🔒 **v1 을 고쳐 쓰지 않고 v2 를 얹는다.** 이미 시드된 DB 에서 같은 키로 다시
       쓰면 409 로 조용히 무시되고(멱등), 내용만 바꾸면 이력이 사라진다. v2 를 얹으면
       *새 DB* 에서는 v1→v2 가 차례로 만들어지고 *기존 DB* 에서는 v2 만 더해진다 —
       그리고 그 결과로 화면의 **변경 이력이 두 줄**이 되어 "덮어쓰지 않고 쌓인다" 가
       말이 아니라 화면으로 증명된다.
    """
    for body in (
        {
            "scope_kind": "TENANT",
            "expected_version": 0,
            "idempotency_key": "franchise-policy-tenant-1",
            "goal": (
                "본사 확인 없이 매장에 나가는 조치를 만들지 않는다. "
                "이상은 근거와 함께 담당자에게만 올린다."
            ),
            "allowed_a0_actions": ["조회", "요약 작성"],
            "forbidden_actions": ["점주에게 직접 발송", "외부 발송"],
        },
        {
            "scope_kind": "TENANT",
            "expected_version": 1,
            "idempotency_key": "franchise-policy-tenant-2",
            "goal": (
                "본사 확인 없이 매장에 나가는 조치를 만들지 않는다. "
                "이상은 근거와 함께 담당자에게 올리고, 매일 오전에 한 번 묶어 보고한다."
            ),
            "allowed_a0_actions": ["조회", "요약 작성"],
            "forbidden_actions": ["점주에게 직접 발송", "외부 발송", "결제 정보 열람"],
            "escalation_chain": ["manager", "owner"],
            "digest_schedule": ["daily_09"],
            "retention_days": 365,
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F02",
            "expected_version": 0,
            "idempotency_key": "franchise-policy-f02-1",
            "goal": "체크리스트 이상은 담당자에게만 알린다. 점주에게 직접 나가지 않는다.",
            "allowed_a0_actions": ["조회", "이상 표시"],
            "forbidden_actions": ["점주에게 직접 발송"],
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F02",
            "expected_version": 1,
            "idempotency_key": "franchise-policy-f02-2",
            "goal": "체크리스트 이상은 담당자에게 바로 알린다. 점주에게 직접 나가지 않는다.",
            "allowed_a0_actions": ["조회", "이상 표시"],
            "forbidden_actions": ["점주에게 직접 발송"],
            "thresholds": {"checklist_miss_count": 2},
            "digest_schedule": ["immediate"],
            "escalation_chain": ["manager", "owner"],
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F05",
            "expected_version": 0,
            "idempotency_key": "franchise-policy-f05-1",
            "goal": "마진이 표준보다 낮으면 근거를 모아 올린다. 가격은 사람이 정한다.",
            "allowed_a0_actions": ["조회", "요약 작성"],
            "forbidden_actions": ["판매가 변경", "원가 수정", "점주에게 직접 발송"],
            "thresholds": {"margin_drop_pp": 3, "menu_review_count": 5},
            "digest_schedule": ["daily_09"],
            "escalation_chain": ["manager", "owner"],
            "retention_days": 365,
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F07",
            "expected_version": 0,
            "idempotency_key": "franchise-policy-f07-1",
            "goal": "품절이 예상되면 발주안까지 만들어 둔다. 보내는 것은 사람이 누른다.",
            "allowed_a0_actions": ["조회", "발주안 작성"],
            "forbidden_actions": ["발주 확정", "외부 발송"],
            "thresholds": {"stockout_hours": 12},
            "a1_bundle_limits": {"order_amount_krw": 300000, "order_line_count": 5},
            "digest_schedule": ["daily_09"],
            "escalation_chain": ["manager", "owner"],
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F08",
            "expected_version": 0,
            "idempotency_key": "franchise-policy-f08-1",
            "goal": "문의는 분류해서 담당자에게 넘긴다. 고객에게 직접 답하지 않는다.",
            "allowed_a0_actions": ["조회", "분류", "답변 초안 작성"],
            "forbidden_actions": ["고객에게 직접 답장", "환불 결정"],
            "thresholds": {"response_hours": 4},
            "digest_schedule": ["immediate"],
            "escalation_chain": ["manager", "owner"],
            "retention_days": 180,
        },
        {
            "scope_kind": "FEATURE",
            "feature_id": "F10",
            "expected_version": 0,
            "idempotency_key": "franchise-policy-f10-1",
            "goal": "캠페인은 대상과 문구를 준비만 한다. 발송은 점주가 누른다.",
            "allowed_a0_actions": ["조회", "대상 추리기", "문구 초안 작성"],
            "forbidden_actions": ["고객에게 직접 발송", "쿠폰 발행", "외부 발송"],
            "thresholds": {"audience_size": 200},
            "digest_schedule": ["daily_09"],
            "escalation_chain": ["manager", "owner"],
            "retention_days": 180,
        },
    ):
        scope = body.get("feature_id") or body["scope_kind"]
        version = cast(int, body["expected_version"]) + 1
        status, detail = _api("/v1/manager/policies", body)
        # 409 = 이미 있는 version. 멱등 재실행에서 정상이다.
        note = _note(status, detail)
        print(f"  {str(scope):12} v{version} {status} {note}")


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
#    고객사 미팅 기록 `11_시연_시나리오.md` §0 에 있었다(2026-09-15 삭제, 커밋 `4a171237`).
#    마이그레이션과 시드 명령은 `docs/agents/e2e-control.md` §B 에 있다.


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


#: 추이 창의 길이 — **화면이 보내는 기본값과 같은 수여야 한다**
#: (`web/lib/feature-server.ts` 의 `loadMarginTrend(storeId, businessDate, days = 7)`).
#: 이보다 짧게 심으면 앞쪽 칸이 `자료 없음` 으로 남고, 그것이 시연에서는 기능 설명이
#: 아니라 **미완성**으로 읽힌다.
TREND_DAYS = 7

#: 며칠 전이냐에 따른 판매량 배수. 인덱스 = `오늘로부터 며칠 전`.
#:
#: 🔒 **오늘(0)은 `1.0` 으로 고정한다.** 브리핑의 4.2%p·공헌이익 입력·`verify()` 가
#:    전부 오늘 값에 매여 있어서, 여기를 건드리면 화면 셋이 서로를 반박한다.
#: 🥇 나머지는 **눈에 보이는 만큼** 흔든다(0.78~1.15). 7일이 거의 같으면 추이 패널이
#:    평평한 띠가 되어, 자료가 없는 것과 **똑같이 아무 말도 하지 않는다**.
#: ⚠️ 오늘을 최고점으로 두지 않았다 — 최고점이면 *"오늘 잘 팔렸는데 마진이 낮다"* 가
#:    아니라 *"오늘이 특별한 날"* 로 읽힌다. 이야기의 주어는 **마진**이다.
TREND_SHAPE: list[float] = [1.00, 0.91, 0.78, 1.15, 1.08, 0.93, 0.86]


# 🔴 **4.2%p 를 하드코딩하지 않고 원가에서 유도한다.** 브리핑이 칠곡점을 두고
#    *"마진이 표준 대비 4.2%p 낮습니다"* 라고 말한다. 마진 화면이 다른 숫자를 보이면
#    두 화면이 서로를 반박한다 — 이 레포가 이미 세 번 겪은 결함이다.
#    마진율 = (판매가 - 원가)/판매가 이므로, 원가를 `0.042 × 판매가` 만큼 올리면
#    마진율이 **정확히 4.2%p** 내려간다. 숫자를 적는 대신 관계를 적는다.
MARGIN_GAP_RATE = 0.042


# ─────────────────────────────────────────────────────────────────────────────
# 공헌이익 · 손익분기 입력 (PLAN_56 Phase 3 · 피드백 P3)
#
# 🔴 **재료비만 뺀 마진은 실제보다 높다.** 커피 한 잔에는 컵·뚜껑·홀더·빨대가 같이
#    나가는데 F05 는 그것을 세지 않았다. 화면에 원가 분해와 공헌이익을 그리려면
#    **그 값이 DB 에 있어야** 한다 — 화면만 만들면 빈 칸이 는다.
# ─────────────────────────────────────────────────────────────────────────────

# (menu_id, 포장비, 부자재비, 기타) — 한 잔/한 개당. 테이크아웃 카페의 실제 구성.
#
# 🔒 **전 메뉴에 넣는다.** 하나를 비워 두면 화면이 *"변동비를 적은 메뉴 6/7개 기준"* 을
#    맞게 말하는데, 시연에서는 그것이 기능 설명이 아니라 **미완성으로 읽힌다.**
#    빈 칸의 동작은 테스트가 지킨다(`test_margin_contribution_pg.py`).
MENU_VARIABLE_COSTS: dict[str, tuple[int, int, int]] = {
    "americano": (180, 60, 20),  # 컵·뚜껑 / 홀더·빨대 / 영수증·물티슈
    "cafe-latte": (180, 70, 20),
    "vanilla-latte": (180, 110, 20),  # 시럽 펌프가 더 든다
    "cold-brew": (190, 80, 20),
    "peach-iced-tea": (190, 90, 20),
    "croissant": (120, 40, 20),  # 봉투·유산지
    "cheesecake": (260, 90, 30),  # 케이크 상자·포크·받침
}

#: 한 달 영업일. 🔒 **짐작이 아니라 신고값이다** — 안 적으면 화면이 일 목표를 안 그린다.
#:    주 1회 정기휴무를 가정한 26일.
OPERATING_DAYS_PER_MONTH = 26

#: 월 고정비를 **매출의 몫**으로 둔다 (임대료+인건비+공과금).
#:
#: 🔴 금액을 손으로 박지 않는다 — 메뉴·판매량을 바꾸면 손익분기가 조용히 엉뚱한 자리로
#:    간다. `MARGIN_GAP_RATE` 가 4.2%p 를 원가 관계로 적은 것과 같은 규칙이다.
#: 🔒 칠곡점만 높게 둔다. 그 매장은 원가도 높아 **오늘 손익분기를 못 넘는다** — 12곳이
#:    전부 넘으면 이 화면이 무엇을 잡아 주는지가 시연에서 안 보인다.
FIXED_COST_SHARE = 0.45
#: ⚠️ 0.55 로 둔 첫 판은 칠곡점이 손익분기를 **47,566원 차로 넘었다** — 화면은
#:    *"오늘은 넘었습니다"* 라 말하고, 그러면 이 구획이 무엇을 잡아 주는지가 시연에서
#:    안 보인다. 0.60 은 임대료가 비싼 자리의 실제 몫이고, 그때 BEP 가 오늘 매출을
#:    **약 10만원 차로 웃돈다**.
FIXED_COST_SHARE_CHILGOK = 0.60


def seed_contribution_inputs(dsn: str, ids: dict[str, str]) -> None:
    """F05 심화 — 메뉴별 변동비(테넌트 공통) + 매장별 월 고정비.

    🔒 변동비는 `store_id NULL` **한 벌**이면 12곳 전부가 읽는다(`menu_costs` 의 테넌트
       공통 행과 같은 규칙 — 매장 지정 행이 있으면 그쪽이 이긴다).
    """
    business_date = SEOUL_TODAY
    effective_from = business_date - timedelta(days=30)
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM menu_variable_costs WHERE source_ref LIKE 'franchise-demo:%%'")
        cur.execute("DELETE FROM store_fixed_costs WHERE source_ref LIKE 'franchise-demo:%%'")

        for menu_id, _name, _cost, price in MENUS:
            packaging, supplies, other = MENU_VARIABLE_COSTS[menu_id]
            # 🔒 상류가 거부하는 값을 심지 않는다 — 합이 판매가를 넘으면 자릿수 실수다.
            assert packaging + supplies + other < price, menu_id
            cur.execute(
                "INSERT INTO menu_variable_costs(id, tenant_id, store_id, menu_id, "
                "packaging_krw, supplies_krw, other_krw, source, source_ref, "
                "effective_from, created_at) VALUES (%s,%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"franchise-variable:{menu_id}"),
                    DEV_TENANT_ID,
                    menu_id,
                    packaging,
                    supplies,
                    other,
                    "user_input",
                    f"franchise-demo:variable/{menu_id}",
                    effective_from,
                    NOW,
                ),
            )

        for store_index, (store_name, _region, _address) in enumerate(STORES):
            units = daily_units(store_index)
            daily_sales = sum(
                price * sold
                for (_menu_id, _name, _cost, price), sold in zip(MENUS, units, strict=True)
            )
            share = FIXED_COST_SHARE_CHILGOK if store_name == "칠곡점" else FIXED_COST_SHARE
            monthly = round(daily_sales * OPERATING_DAYS_PER_MONTH * share / 10_000) * 10_000
            cur.execute(
                "INSERT INTO store_fixed_costs(id, tenant_id, store_id, "
                "monthly_fixed_cost_krw, operating_days_per_month, source_ref, "
                "effective_from, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"franchise-fixed:{store_name}"),
                    DEV_TENANT_ID,
                    ids[store_name],
                    monthly,
                    OPERATING_DAYS_PER_MONTH,
                    f"franchise-demo:fixed/{store_name}",
                    effective_from,
                    NOW,
                ),
            )
            print(f"  고정비 {store_name:6} 월 {monthly:,}원 · 영업 {OPERATING_DAYS_PER_MONTH}일")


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
    #: 🔴 **실재하는 기업마당 공고다** (2026-08-27 교체, 사용자 지시).
    #:
    #: 종전에는 지어낸 3건에 `bizinfo.go.kr/demo/{external_id}` 를 붙였다. 도메인이
    #: **진짜**라 「공고 원문 보기」는 정상 동작해 기업마당까지 갔고, 거기서 **404** 를
    #: 받았다(실측). 시연에서 *"기업마당 공고를 가져와 자격을 판정한다"* 고 말한 직후에
    #: 뜨는 404 라, 링크 하나가 아니라 **그 주장 전체**를 무너뜨린다.
    #:
    #: 🔒 제목·지역·마감을 **공고 원문 그대로** 옮긴다. 링크가 살아난 만큼 화면과 원문이
    #:    어긋나는 것이 더 잘 보이므로, 여기서 지어내면 고치기 전보다 나빠진다.
    #: 🥇 각 `pblancId` 는 상세 페이지가 200 이고 본문에 그 공고 고유 문구가 있는 것까지
    #:    확인하고 골랐다 — 200 만으로는 "그 공고인가" 를 답하지 못한다.
    #: ⚠️ **마감이 실제 날짜라 지나면 목록에서 사라진다**(`excluded_expired_count` 로 빠진다).
    #:    시연이 아래 날짜 뒤라면 살아 있는 공고로 다시 골라야 한다.
    #: ⚠️ 오늘 기업마당 목록에 **부산 공고가 0건**이라 부산 매장(5곳)을 고르면 3건 모두
    #:    `조건에 맞지 않음` 이다. 지어내지 않기로 한 대가이고, 판정 자체는 정직하다.
    rows = [
        # 대구 매장(7곳)과 지역이 맞는다 → `걸리는 조건 없음`.
        (
            "PBLN_000000000125848",
            "[대구] 2026년 대구식품산업 인재양성 및 마케팅지원사업"
            " 국내 식품 박람회 공동부스 참가업체 모집 공고",
            "대구",
            date(2026, 9, 10),
        ),
        (
            "PBLN_000000000125837",
            "[대구] 2026년 지역현안 해결형 R&D 과제기획 및 지원사업 신규과제 공고",
            "대구",
            date(2026, 9, 11),
        ),
        # 업종은 맞는데 지역이 다르다 → `조건에 맞지 않음 · 지역`. 시연의 대조군이다.
        (
            "PBLN_000000000125845",
            "[충남] 공주시 2026년 착한가격업소 소규모 시설개선 지원사업 공고",
            "충남",
            date(2026, 9, 11),
        ),
    ]
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM grants_catalog WHERE external_id = ANY(%s)",
            ([row[0] for row in rows],),
        )
        for external_id, title, region, apply_end_date in rows:
            # 공고의 접수 마감일 끝(서울 기준). 상대 일수를 쓰면 화면의 마감일이 원문과
            # 어긋나므로, 여기서만은 고정 날짜가 맞다.
            deadline = datetime.combine(apply_end_date, time.max, tzinfo=SEOUL)
            cur.execute(
                "INSERT INTO grants_catalog(id, tenant_id, source, biz_type, region, deadline, "
                "external_id, title, source_url, source_type, trust_level, injection_policy, "
                "confidence, ttl_days, extracted_at, apply_start, apply_end) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"franchise-grant:{external_id}"),
                    DEV_TENANT_ID,
                    spec.source,
                    "카페",
                    region,
                    deadline,
                    external_id,
                    title,
                    # 🔴 기업마당 **실제 상세 경로**다. 종전의 `/demo/{id}` 는 기업마당에
                    #    없는 경로라 404 였다(도메인만 진짜였다).
                    "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do"
                    f"?pblancId={external_id}",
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
                    # 🔒 접수 시작일은 화면에 나오지 않는다(마감만 그린다). 공고 원문의
                    #    시작일을 그대로 쓰면 **아직 열리지 않은 공고**(예: 09-09 시작)가
                    #    생겨 매칭 동작이 달라지므로, 여기만 오늘로 둔다.
                    today.strftime("%Y%m%d"),
                    apply_end_date.strftime("%Y%m%d"),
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
        cur.execute("DELETE FROM sales WHERE source_row_id LIKE 'franchise-demo:%%'")
        cur.execute("DELETE FROM menu_costs WHERE source_ref LIKE 'franchise-demo:%%'")

        # ① 테넌트 공통 원가 (store_id NULL) — 표준 원가다.
        for menu_id, name, cost, price in MENUS:
            cur.execute(
                "INSERT INTO menu_costs(id, tenant_id, menu_id, name, unit_cost_krw, "
                "sell_price_krw, priced, store_id, basis_kind, source, source_ref, "
                "effective_from, created_at) VALUES (%s,%s,%s,%s,%s,%s,true,NULL,%s,%s,%s,%s,%s)",
                (
                    uuid5(NAMESPACE_URL, f"franchise-cost:{menu_id}"),
                    DEV_TENANT_ID,
                    menu_id,
                    name,
                    cost,
                    price,
                    "recipe",
                    "user_input",
                    f"franchise-demo:cost/{menu_id}",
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
                    uuid5(NAMESPACE_URL, f"franchise-cost-chilgok:{menu_id}"),
                    DEV_TENANT_ID,
                    menu_id,
                    name,
                    cost + round(MARGIN_GAP_RATE * price),
                    price,
                    ids["칠곡점"],
                    "recipe",
                    "user_input",
                    f"franchise-demo:cost/chilgok/{menu_id}",
                    effective_from,
                    NOW,
                ),
            )

        # ③ 매출 — **최근 7영업일**. 12곳 전부 (`daily_units` docstring 참조).
        #
        # 🔴 오래 **하루치**만 심었고, 그래서 `최근 추이` 패널이 7칸 중 6칸을
        #    `자료 없음` 으로 그렸다(실측 2026-08-25 — 캡처를 눈으로 보고 찾았다).
        #    패널은 옳게 동작하고 있었다: 없는 날을 0원 막대로 그리지 않는 것이 그
        #    패널의 설계다(휴무일과 "매출 0원인 날" 은 다른 사실이다). 없던 것은
        #    **자료**였고, 화면도 스위트도 그것에 대해 아무 말도 하지 않았다.
        # 🔒 `verify()` 의 오늘 매출 검사는 `business_date=오늘` 로 좁혀 세므로
        #    지난 날짜가 늘어도 그 숫자는 그대로다 — 확인하고 늘렸다.
        for offset, shape in enumerate(TREND_SHAPE):
            day = business_date - timedelta(days=offset)
            # 🔒 `business_date` 를 명시하므로 `sold_at` 이 영업일 판정을 바꾸지 않는다.
            #    그래도 **서울 낮 시각**으로 둔다 — 목록에서 시각을 보는 사람이 있고,
            #    UTC 자정 근처 값은 하루가 밀린 것처럼 읽힌다.
            sold_at = datetime.combine(day, time(15, 0), SEOUL)
            for store_index, (store_name, _region, _address) in enumerate(STORES):
                units = daily_units(store_index)
                for (menu_id, _name, _cost, price), base in zip(MENUS, units, strict=True):
                    # 🔒 오늘(offset 0)은 `shape=1.00` 이라 **반올림해도 원래 값 그대로**다.
                    sold = max(1, round(base * shape))
                    cur.execute(
                        "INSERT INTO sales(id, tenant_id, store_id, sold_at, menu_id, qty, "
                        "amount, units_sold, source, source_row_id, business_date, "
                        "idempotency_key, ingested_at) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            # ⚠️ 셋 다 **날짜를 포함해야 한다.** 안 그러면 7일이 같은 키로
                            #    충돌해 마지막 하루만 남고, 증상은 "추이가 여전히 비었다" 다.
                            uuid5(NAMESPACE_URL, f"franchise-sale:{store_name}:{menu_id}:{day}"),
                            DEV_TENANT_ID,
                            ids[store_name],
                            sold_at,
                            menu_id,
                            sold,
                            sold * price,
                            sold,
                            "user_input",
                            f"franchise-demo:sale/{store_name}/{menu_id}/{day}",
                            day,
                            f"franchise-demo-sale-{store_name}-{menu_id}-{day}",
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
                # 🔴 **멱등키에 날짜가 없으면 시드가 자기 재고를 영영 갱신하지 못한다**
                #    (2026-08-27 실측). 처음 심은 스냅샷이 계속 재사용돼 `observed_at` 이
                #    사흘 전에 멈췄고, 정책의 `freshness_max_hours=24` 를 넘겨 **전 품목이
                #    `판단 불가`** 로 떨어졌다. 화면은 *"재고 기록이 오래돼 지금 값으로 보기
                #    어렵습니다"* 라고 **정확히** 말했으므로 제품 결함처럼 보이지도 않는다.
                # 🔒 날짜를 물리면 하루 안에서는 여전히 멱등이고(재실행이 안전하다), 날이
                #    바뀌면 새로 심는다 — 시연 자산의 다른 것들과 같은 규칙이다.
                "sourceWatermark": f"franchise-demo-inv-{store_name}-{SEOUL_TODAY.isoformat()}",
                "idempotencyKey": f"franchise-demo-inv-{store_name}-{SEOUL_TODAY.isoformat()}",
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
        note = _note(status, detail)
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
                    "supplierId": "franchise-demo-supplier",
                    "idempotencyKey": f"franchise-demo-pol-{store_name}-{sku}",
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
#       DEMO_SEED_CASES=1 uv run python scripts/seed/seed_franchise_demo.py
#    ⚠️ 켠 뒤에는 `pnpm run e2e:demo` 가 5건 실패한다 — 그것이 정상이다.
SEED_ATTENTION_CASES = os.environ.get("DEMO_SEED_CASES") == "1"


def seed_customer_cases(dsn: str, ids: dict[str, str]) -> None:
    """F08 — 고객 문의 2건."""
    if not SEED_ATTENTION_CASES:
        print("  문의       건너뜀 (DEMO_SEED_CASES=1 로 켠다 — 브리핑 3건이 흔들린다)")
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
        if _seeded(dsn, "customer_cases", f"channel:franchise-demo/case-{suffix}"):
            print(f"  문의 {store_name:6} 이미 있음")
            continue
        status, detail = _api(
            "/v1/customer-cases",
            {
                "storeId": ids[store_name],
                "caseType": case_type,
                "sourceRef": f"channel:franchise-demo/case-{suffix}",
                "channelRef": f"kakao:franchise-demo/ch-{suffix}",
                # 🔒 본문은 **참조만** 싣는다. 원문은 격리 저장소에 두는 것이 이 제품의 계약이고,
                #    시드가 그 계약을 우회하면 화면이 검증하는 것이 달라진다.
                "redactedBodyRef": f"redacted:franchise-demo/case-{suffix}",
                "occurredAt": (NOW - timedelta(hours=5)).isoformat().replace("+00:00", "Z"),
                "slaDueAt": (NOW + timedelta(hours=19)).isoformat().replace("+00:00", "Z"),
                "severity": severity,
            },
        )
        print(f"  문의 {store_name:6} {status} {_note(status, detail)}")


def seed_incidents(dsn: str, ids: dict[str, str]) -> None:
    """F09 — 사고 2건. 기본 끔 — `SEED_ATTENTION_CASES` 주석 참조."""
    if not SEED_ATTENTION_CASES:
        print("  사고       건너뜀 (DEMO_SEED_CASES=1 로 켠다 — 브리핑 3건이 흔들린다)")
        return
    rows = [
        ("광안점", "facility_issue_reported", "제빙기 소음", False, "gwangan-icemaker"),
        ("해운대점", "facility_issue_reported", "냉동고 온도 경보", True, "haeundae-freezer"),
        ("수성점", "critical_staff_absence", "오픈 담당 결근", False, "suseong-absence"),
    ]
    for store_name, incident_type, _memo, major, slug in rows:
        if _seeded(dsn, "incidents", f"signal:franchise-demo/{slug}"):
            print(f"  사고 {store_name:6} 이미 있음")
            continue
        status, detail = _api(
            "/v1/incidents",
            {
                "storeId": ids[store_name],
                "incidentType": incident_type,
                "sourceRef": f"signal:franchise-demo/{slug}",
                "redactedSummaryRef": f"redacted:franchise-demo/{slug}",
                "startedAt": (NOW - timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
                "nextCheckAt": (NOW + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "majorOperationalImpact": major,
            },
        )
        print(f"  사고 {store_name:6} {status} {_note(status, detail)}")


#: 시드가 만드는 업무 지시. 🔒 **리셋이 이 목록의 차집합을 지운다** — 여기 없는 제목은
#:    릴레이가 만든 것이라 다음 실행에 누적된다(실측: 캡처를 두 번 돌리자 같은 제목이
#:    두 줄이 되어 strict mode 로 죽었다). 제목을 바꾸면 리셋이 함께 따라온다.
#: (매장, 제목, **서울 기준 마감 시각(시)**, 상태)
#:
#: 🔴 **`지금 + N시간` 이었다.** 저녁에 시드하면 두 건의 마감이 KST 자정을 넘어가
#:    *다음 날* 업무가 되고, 점검 현황이 `전체 2건` 으로 줄었다(실측 2026-08-25 19:40).
#:    낮에 시드하면 4건이라 **하루 중 언제 심었는지에 따라 화면이 달라졌다**
#:    ([[timezone-boundary-defects]] 의 시드판).
#: 🔒 그래서 **서울 영업일 안의 고정 시각**으로 박는다. 시드한 시각과 무관해진다.
#:
#: 🥇 상태를 섞는 이유는 연출이다 — 전부 `todo` 면 이행률이 0% 라 *"아무 일도 없는 가게"*
#:    로 보이고, 전부 `done` 이면 이 화면이 무엇을 잡아 주는지가 안 보인다.
#: ⚠️ `마감 사진 재제출` 은 **반드시 미완료**여야 한다 — 브리핑이 *"마감 체크리스트 사진이
#:    사흘째 제출되지 않았습니다"* 라고 말하므로, 완료로 두면 두 화면이 서로를 반박한다.
#: ⚠️ 마지막 칸은 **담당 직원의 slug** 다(`DEMO_STAFF`). 예전에는 넷 다 점주 자신에게
#:    배정했는데, 그러면 점검 현황의 `담당` 열이 전부 같은 사람이고 *"점주가 자기에게
#:    시킨 일"* 이 된다 — 이 화면이 보여주려는 것은 **매장에 나간 지시**다.
SEED_TASKS: list[tuple[str, str, int, str, str]] = [
    ("수성점", "오픈 체크리스트 제출", 11, "done", "suseong-02"),
    ("수성점", "냉장 온도 기록 확인", 14, "done", "suseong-03"),
    ("수성점", "폐기 로그 정리", 18, "in_progress", "suseong-05"),
    # 🔴 **낮 시연 내내 `기한이 지난 업무` 가 비어 있었다** (캡처를 눈으로 열고 발견,
    #    2026-08-26). 예전엔 이 업무가 22:00 기한이었고 앞의 둘은 `done` 이라, 기한이
    #    지난 업무가 하나도 없는 시간대가 **11:00~18:00 전체**였다 — 즉 회의 시간대다.
    #    빈 구획은 오류처럼 보이지 않으므로 아무 센서도 말하지 않았다
    #    ([[demo-data-is-mine-to-author]] · [[clock-dependent-defects]]).
    # 🥇 09:00 으로 옮기면 **영업시간 내내** 기한 초과다. 그리고 이야기가 더 맞는다 —
    #    브리핑 케이스가 *"마감 체크리스트 사진이 사흘째 제출되지 않았습니다"* 라고
    #    말하고 있으므로, 아침에 재제출을 지시했는데 아직 안 됐다는 것이 그 케이스의
    #    **연속**이다.
    # ⚠️ 봉투는 업무를 **영업일로 자른다**(`operations.py:1763`
    #    `(due_at AT TIME ZONE 'Asia/Seoul')::date=%s`). 그래서 *어제* 기한으로 두면
    #    화면에 아예 안 나온다 — "어제 것을 남긴다" 로는 이 구획을 채울 수 없다.
    ("수성점", "마감 사진 재제출", 9, "todo", "suseong-04"),
]

#: 자동배정이 만드는 업무의 제목 (PLAN_57 Phase 5).
#:
#: 🔒 **모듈 상수여야 한다.** 함수 안 리터럴로 두면 `SEED_TASK_TITLES` 가 그것을 모르고,
#:    데모 리셋이 *"스위트가 만든 것"* 으로 보고 **매 실행 앞에서 지운다** — 실제로 그렇게
#:    지워졌다. 증상은 화면에서 그 구획이 사라지는 것이고, 빈 구획은 오류가 아니라
#:    정상처럼 보인다([[sync-list-cannot-count-itself]]).
AUTO_ASSIGNED_TASK_TITLE = "저녁 교대 전 냉장고 온도 확인"

#: 시드가 **손으로** 지시한 업무들. 이 목록만 `seed_staff_tasks` 가 소유한다.
SEED_MANUAL_TASK_TITLES: list[str] = [row[1] for row in SEED_TASKS]

#: 시드가 만드는 업무 **전부** — 데모 리셋이 남겨야 하는 것의 정본.
#:
#: 🔒 리셋은 이 목록에 없는 업무를 *"스위트가 만든 것"* 으로 보고 지운다. 그러니 시드가
#:    새 업무를 만들면 **여기에 반드시 실려야** 한다 — 파생으로 두어 손 동기화를 없앤다.
SEED_TASK_TITLES: list[str] = [*SEED_MANUAL_TASK_TITLES, AUTO_ASSIGNED_TASK_TITLE]


def seed_staff_tasks(dsn: str, ids: dict[str, str]) -> None:
    """운영 → 체크리스트(`/ops/checklist-status`) 가 읽는 업무 지시.

    ## 🔴 멱등이 아니었다 — 실행마다 4건이 **쌓였다** (실측 2026-08-25)

    시드를 돌릴 때마다 같은 제목 4건을 새로 POST 했고, 리셋은 **시드 제목을 일부러
    남기므로**(릴레이 것만 지운다) 아무도 치우지 않았다. DB 에 제목마다 **19행**이
    쌓여 있었다 — 시연 화면 둘이 그것을 그대로 보여줬다:

    · `/ops/tasks` 가 같은 카드 76장 (그림 높이 6,600px)
    · `/ops/checklist-status` 가 `기한 지난 업무 23건` · `업무 이행률 0%`

    ⚠️ **둘 다 "제품이 엉망" 처럼 보인다.** 원인은 제품이 아니라 시드였다.

    🔒 그래서 **자기 것을 지우고 다시 넣는다** — `seed_sales_and_costs` 와 같은 방식이다.
       릴레이 것은 안 건드린다(그쪽은 `reset_relay_tasks` 가 차집합으로 지운다). 둘이
       합쳐 *"시드 제목은 시드가, 나머지는 리셋이"* 로 책임이 갈린다.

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
    # 🔒 **자기 것만** 지운다. 제목이 정본이므로 `SEED_MANUAL_TASK_TITLES` 를 그대로 쓴다 —
    #    여기서 목록을 다시 적으면 시드와 리셋과 이 삭제가 **셋으로 갈린다**.
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM staff_tasks WHERE tenant_id=%s AND title = ANY(%s::text[])",
            (DEV_TENANT_ID, SEED_MANUAL_TASK_TITLES),
        )
        if cur.rowcount:
            print(f"  기존 시드 업무 {cur.rowcount}행 정리")

    for store_name, title, due_hour, want, staff_slug in SEED_TASKS:
        due_at = datetime.combine(SEOUL_TODAY, time(due_hour, 0), SEOUL).astimezone(UTC)
        created, detail = _api(
            "/v1/staff-tasks",
            {
                "storeId": ids[store_name],
                # 🔒 **실재하는 직원**에게 배정한다. `seed_staff` 가 `tenant_memberships`
                #    까지 만들어 두므로 `_require_active_store_member` 를 통과한다.
                # 🔴 예전에는 점주 자신(`DEV_ACTOR_ID`)이었다. 그러면 점검 현황의 `담당`
                #    열이 이름을 못 찾아(`assignable-members` 에 점주는 없다) `확인 필요`
                #    로 떨어지고, 화면이 *"점주가 자기에게 시킨 일"* 을 보여준다.
                "assigneeId": staff_actor_id(staff_slug),
                "title": title,
                "dueAt": due_at.isoformat().replace("+00:00", "Z"),
            },
        )
        note = _note(created, detail)
        if want != "todo" and created == 201:
            # 🔒 **제품 경로로 옮긴다.** SQL 로 status 를 꽂으면 상태 기계를 우회하게 되고,
            #    그러면 시연이 실제로는 도달 불가능한 상태를 보여줄 수 있다.
            task_id = str((json.loads(detail).get("item") or {}).get("id") or "")
            if task_id:
                moved, moved_detail = _api(
                    f"/v1/staff-tasks/{task_id}", {"status": want}, method="PATCH"
                )
                note = f"{note} → {want} {_note(moved, moved_detail)}"
        print(f"  업무 {store_name:6} {created} {note}")


# ── 직원·근무표 (PLAN_56 Phase 7) ────────────────────────────────────────────
#
# 🔴 **`staff` 가 0행이었다.** 그래서 근무표 화면은 초안조차 만들 수 없었고
#    (`_validate_assignments` 가 `unregistered schedule staff` 로 막는다), 근태 화면도
#    비어 있었다(`submit_attendance` 가 활성 매장 구성원을 요구한다). 예전 주석은
#    그것을 *"경로가 없다"* 로 적었는데, 실제로는 **선행 데이터가 없었던 것**이다.
#
# 🔒 **초대 수락이 만드는 세 행을 그대로 만든다** — `users` · `staff` ·
#    `tenant_memberships` (`invitations.py:_ensure_user`/`_insert_staff`/
#    `_grant_membership`). 하나라도 빠지면 증상이 다르다:
#      · `staff` 없음        → 초안 생성이 `unregistered schedule staff` 로 거부
#      · 멤버십 없음          → `schedule staff outside active store membership` 로 403
#      · `users` 없음         → 직원 로그인이 테넌트를 못 찾는다
#    🔒 `staff.staff_id` 는 **인증 actor_id 와 같아야 한다**(`_self_access` 가 그 값으로
#       JOIN 한다). 사번을 따로 지어내면 행은 다 생기는데 조인이 비고 직원은 403 을 본다.
#
# ⚠️ 이것은 인가를 **바꾸는** 것이 아니다. 직원은 실제로 그 매장의 구성원이고, 제품의
#    초대 흐름이 만드는 것과 같은 행을 같은 모양으로 만든다. (점주에게 없는 멤버십을
#    지어내지 않는다는 `seed_staff_tasks` 의 규칙은 그대로 유효하다.)

#: 🔒 시연 직원·근무표는 **수성점 한 곳**이다. 이름을 상수로 두는 이유는 `verify()` 와
#:    시드 본문이 같은 매장을 가리켜야 하기 때문이다 — 둘이 갈리면 검증이 다른
#:    매장을 세면서 초록이 된다.
#:
#: 🔴 **`store_uuid("수성점")` 이 아니다** (실측 2026-08-25). 첫 매장만 기존
#:    `DEV_STORE_ID` 를 재사용하므로(`seed_stores`, index==0) 이름에서 유도한
#:    uuid 는 **다른 값**이다. 그 오답으로 검증 3개가 0행을 세면서 빨개졌는데,
#:    화면은 멀쩡했다 — 결함은 데이터가 아니라 **탐침**에 있었다
#:    (`[[grep-shaped-conclusions]]`: 없다고 나오면 먼저 세는 방법을 의심한다).
#: 🔒 **리셋이 시드 주기를 알아보는 표지.** 데모 리셋은 리허설이 만든 근무표를 지우면서
#:    시드가 만든 것은 남겨야 하는데, 둘을 가르는 것이 이 접두사다
#:    (`scripts/reset_demo_runs.clear_suite_writes`). 값을 바꾸면 리셋이 시연 근무표를
#:    **지우기 시작한다** — 그 실패는 빈 보드로만 보인다.
SEED_CYCLE_PREFIX = "demo-cycle:"

DEMO_STORE_ID = DEV_STORE_ID


def staff_actor_id(slug: str) -> str:
    """직원 슬러그 → **UUID**.

    🔴 `users.id` 가 `uuid` 라 `staff-suseong-01` 같은 사람이 읽는 id 를 넣으면
       `invalid input syntax for type uuid` 로 죽는다(실측). 그리고 `staff.staff_id` 는
       `text` 라 **거기만** 사람이 읽는 값을 넣고 싶어지는데, 그러면 `_self_access` 의
       `staff.staff_id = membership.user_id` JOIN 이 비어 직원이 403 을 본다
       (`invitations._insert_staff` 의 주석이 정확히 이것을 경고한다).
    🔒 그래서 **한 값**을 쓴다 — 결정적 uuid5 라 다시 돌려도 같은 사람이다.
    """
    return str(uuid5(NAMESPACE_URL, f"storeos:demo:staff:{slug}"))


#: (슬러그, 이름, 역할, 시급, 미성년)
#: 🔒 시급은 **개인 임금 정보**다 — 응답에는 실리지 않고 합계로만 나간다(§0.5.2).
DEMO_STAFF: list[tuple[str, str, str, int, bool]] = [
    ("suseong-01", "이서연", "store_manager", 13_500, False),
    ("suseong-02", "박준호", "staff", 12_000, False),
    ("suseong-03", "최민지", "staff", 11_800, False),
    ("suseong-04", "김도윤", "staff", 11_500, True),
    ("suseong-05", "정하늘", "staff", 12_500, False),
]

#: 주간 배정 — (직원, 요일 offset(월=0), 시작시(KST), 종료시(KST), 휴게분, 역할)
#:
#: 🥇 **위반을 손으로 적지 않는다.** 초안을 만들면 제품의 규칙 엔진
#:    (`check_labor_constraints`)이 이 배정에서 위반을 **직접 계산**한다. 그래서 시연에
#:    뜨는 *"연속근무 7일 > 6일 · 근로기준법 제55조"* 는 시드가 지어낸 문장이 아니라
#:    엔진이 낸 판정이다. 손으로 넣으면 규칙이 바뀌어도 시연만 옛말을 하게 된다.
#:
#: 의도한 그림(엔진이 실제로 내는지는 `verify()` 가 되읽어 확인한다):
#:   · 박준호 — 월~일 7일 연속 → **제55조 위반 1건** (확정 불가의 실제 이유)
#:   · 정하늘 — 화·목·토 17:00–23:00 → **야간**(22:00~06:00 겹침) 배지
#:   · 김도윤 — 미성년, 토·일 낮 근무 → 위반 없음(연소자 보호가 지켜지는 모습)
#:   · 일요일 홀 1자리 **공석**
#: 🔒 검증이 **시연 직원만** 세도록 id 목록을 한 곳에 둔다 — 다른 스위트가 남긴 직원이
#:    섞이면 검사가 양쪽으로 거짓말한다.
DEMO_STAFF_IDS: list[str] = [staff_actor_id(slug) for slug, *_rest in DEMO_STAFF]

DEMO_SHIFTS: list[tuple[str, int, int, int, int, str]] = [
    *[("suseong-01", d, 9, 18, 60, "매니저") for d in range(5)],
    *[("suseong-02", d, 15, 21, 30, "바리스타") for d in range(7)],
    *[("suseong-03", d, 9, 15, 30, "바리스타") for d in (0, 2, 4)],
    *[("suseong-04", d, 10, 16, 30, "홀") for d in (5, 6)],
    *[("suseong-05", d, 17, 23, 30, "마감") for d in (1, 3, 5)],
]


def week_start_kst() -> date:
    """이번 주 **서울 기준** 월요일.

    🔴 `NOW.date()` 로 계산하면 KST 00:00~09:00 에 시드할 때 **지난 주**가 박힌다 —
       하루 중 9시간만 틀려서 낮에 확인하면 영원히 정상으로 보인다. 이 레포가 시간대
       경계 결함을 여덟 자리에서 겪은 이유가 정확히 이 모양이다.
    🔒 `schedule_cycles.week_start` 에는 `extract(isodow)=1` CHECK 가 걸려 있어
       월요일이 아니면 DB 가 거절한다 — 마지막 방어선이 하나 더 있다.
    """
    today = seoul_date(NOW)
    return today - timedelta(days=today.weekday())


def _kst_iso(day: date, hour: int) -> str:
    """서울 벽시계 → UTC ISO. 🔒 API 계약이 UTC 라 여기서 한 번만 변환한다."""
    return (
        datetime.combine(day, datetime.min.time(), SEOUL)
        .replace(hour=hour)
        .astimezone(UTC)
        .isoformat()
        .replace("+00:00", "Z")
    )


def seed_staff(dsn: str, store_id: str) -> None:
    """직원 5명 — 초대 수락과 **같은 세 행**을 같은 모양으로 만든다."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        for slug, name, role, wage, is_minor in DEMO_STAFF:
            staff_id = staff_actor_id(slug)
            conn.execute(
                "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (id) DO UPDATE SET store_id=EXCLUDED.store_id, role=EXCLUDED.role",
                (staff_id, DEV_TENANT_ID, store_id, role),
            )
            conn.execute(
                "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status,"
                "self_consent_ref,is_minor,hire_date,hourly_wage_krw) "
                "VALUES (%s,%s,%s,%s,%s,'active',%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id,staff_id) DO UPDATE SET name=EXCLUDED.name,"
                "role=EXCLUDED.role, is_minor=EXCLUDED.is_minor, hire_date=EXCLUDED.hire_date,"
                "hourly_wage_krw=EXCLUDED.hourly_wage_krw",
                (
                    str(uuid5(NAMESPACE_URL, f"demo:staff:{staff_id}")),
                    DEV_TENANT_ID,
                    staff_id,
                    name,
                    role,
                    f"consent:demo:{staff_id}",
                    is_minor,
                    # 🔒 입사일이 없으면 `run_labor_eligibility` 가 *"계속근로기간 산정
                    #    불가"* 로 전원 fail-closed 한다 — 안전한 실패라 오류로 안 보인다.
                    seoul_date(NOW) - timedelta(days=400),
                    wage,
                ),
            )
            # 🔒 `ON CONFLICT` 를 못 쓴다 — UNIQUE 에 `brand_id` 가 있고 NULL 은 서로
            #    다른 값이라 제약이 무력하다(`invitations._grant_membership` 과 같은 이유).
            conn.execute(
                "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                "SELECT %s,%s,%s,%s,%s,'active' WHERE NOT EXISTS ("
                "  SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                "  AND store_id=%s AND role=%s)",
                (
                    str(uuid5(NAMESPACE_URL, f"demo:membership:{staff_id}")),
                    DEV_TENANT_ID,
                    staff_id,
                    store_id,
                    role,
                    DEV_TENANT_ID,
                    staff_id,
                    store_id,
                    role,
                ),
            )
    print(f"  직원 {len(DEMO_STAFF)}명 (users·staff·memberships 각 3행)")


def seed_schedule(store_id: str) -> None:
    """근무 주기 + 초안 — **제품 API 로** 만든다.

    🥇 시드가 `schedule_draft_versions` 에 직접 INSERT 하면 위반·차단 목록을 손으로
       적어야 하고, 그러면 시연은 규칙 엔진이 아니라 **내가 쓴 문장**을 보여주게 된다.
       API 를 타면 `_hard_violations` 가 실제로 돌아 조문까지 붙는다.
    """
    week_start = week_start_kst()
    status, detail = _api(
        "/v1/schedules/cycles",
        {
            "store_id": store_id,
            "week_start": week_start.isoformat(),
            "timezone": "Asia/Seoul",
            "idempotency_key": f"{SEED_CYCLE_PREFIX}{store_id}:{week_start}",
        },
    )
    cycle_id = ""
    if status in (200, 201):
        cycle_id = json.loads(detail).get("id", "") if detail.startswith("{") else ""
    if not cycle_id:
        # 🔒 이미 있으면 조회해서 이어 간다 — 두 번째 실행이 죽으면 시드가 못 쓰인다.
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn:
            row = conn.execute(
                "SELECT id::text,current_draft_version FROM schedule_cycles "
                "WHERE tenant_id=%s AND store_id=%s AND week_start=%s",
                (DEV_TENANT_ID, store_id, week_start),
            ).fetchone()
        if row is None:
            print(f"  🔴 근무 주기 실패 {status} {detail[:120]}")
            API_FAILURES.append(f"근무 주기 생성 실패({status})")
            return
        cycle_id, current_version = row[0], row[1]
    else:
        current_version = 0
    print(f"  주기 {week_start} · v{current_version}")

    assignments = [
        {
            "assignment_id": f"demo-{slug}-d{offset}",
            "staff_id": staff_actor_id(slug),
            "start_at": _kst_iso(week_start + timedelta(days=offset), start_hour),
            "end_at": _kst_iso(week_start + timedelta(days=offset), end_hour),
            "break_minutes": break_minutes,
            "role": role,
            # 🔒 점주가 직접 짠 근무표다 — 직원 제출 근거를 지어내지 않는다.
            #    ⚠️ 그래도 **근거는 있어야 한다**: 계약이 `missing` 이 아닌 모든 배정에
            #       근거 ref 를 요구한다(422 로 거절). 누가 언제분을 확인했는지가
            #       그 근거이므로 점주 id 와 주차를 담는다 — 빈 문자열로 넘기면
            #       "근거 있음" 이라고 말하면서 아무것도 가리키지 않게 된다.
            "availability_basis": "manager_attestation",
            "availability_ref": f"attestation:{DEV_ACTOR_ID}:{week_start}",
        }
        for slug, offset, start_hour, end_hour, break_minutes, role in DEMO_SHIFTS
    ]
    status, detail = _api(
        f"/v1/schedules/cycles/{cycle_id}/drafts",
        {
            "expected_version": current_version,
            "idempotency_key": f"demo-draft:{cycle_id}:v{current_version + 1}",
            "ruleset_version": "labor.kr.2026-01",
            "assignments": assignments,
            "uncovered_slots": [
                {
                    "start_at": _kst_iso(week_start + timedelta(days=6), 9),
                    "end_at": _kst_iso(week_start + timedelta(days=6), 14),
                    "role": "홀",
                    "shortfall": 1,
                }
            ],
        },
    )
    if status not in (200, 201):
        print(f"  🔴 초안 실패 {status} {detail[:200]}")
        return
    body = json.loads(detail)
    violations = body.get("hard_violations", [])
    print(f"  초안 v{body.get('version')} · 배정 {len(assignments)}건 · 위반 {len(violations)}건")
    for item in violations:
        print(f"    · {item['staff_id']} {item['code']} — {item['detail']}")


def seed_attendance(dsn: str, store_id: str) -> None:
    """지난 근무의 근태 — **정정 대기**가 생기도록 어긋난 기록을 섞는다.

    🔴 예전 주석은 *"근태는 시드로 못 채운다 — `staff` 가 0행이라"* 고 적었다. 그 진단은
       옳았지만 결론이 한 칸 미끄러졌다: 막고 있던 것은 **경로의 부재**가 아니라
       **선행 데이터의 부재**였다(`[[self-reported-progress-slips-one-step]]`).
       직원이 생기자 `POST /v1/attendance/sessions` 가 그대로 열렸다.

    🥇 상태(지각·조퇴·무단결근)를 손으로 적지 않는다 — 계획과 실제를 함께 보내면
       `attendance_classifier` 가 **판정**한다. 그것이 근태 화면의 실제 동작이다.

    🔴 **날짜가 바뀌면 이 시드가 쌓인다** (실측 2026-08-26). `sessionId` 는
       `demo-att:<직원>:<날짜>` 라서 **같은 날** 다시 돌리면 409 로 곱게 멈추지만,
       **다음 날** 돌리면 창이 하루 밀려 새 키가 되고 어제 것은 **그대로 남는다.**
       9행 → 15행이 되는 것을 실제로 봤고, 그러면 근태 화면이 시연 내용이 아니라
       **시드를 며칠 돌렸는지**를 보여 준다([[demo-data-is-mine-to-author]]).

    ⚠️ 증상이 원인을 안 닮는다 — 같은 날 두 번 돌리면 멀쩡하므로(409) *"멱등하다"* 로
       읽힌다. 하루를 넘겨야 드러난다.

    🔒 그래서 **자기 것을 먼저 지운다.** 접두사 `demo-att:` 가 소유 표지다 —
       직원이 앱에서 찍은 `clock:` 세션과 리허설이 만든 것은 건드리지 않는다.

    🔴 **한 번의 제출이 표 두 개에 쓴다** (`record_attendance.submit_work_session`:
       `work_sessions` + `attendance_records`). 처음에 `work_sessions` 만 지웠더니
       재생성이 **전부 409** 로 막혔다 — 남아 있던 `attendance_records` 의 유니크 제약이
       걸린 것이다. 결과는 최악의 조합이었다: **행은 지워졌는데 다시 만들 수는 없다.**
       화면에는 *"근태 기록 없음"* 으로만 보이고 그 문장은 오류처럼 생기지 않는다.
       ⇒ 지우는 쪽도 **쓰는 쪽과 같은 개수의 표**를 봐야 한다
         ([[sync-list-cannot-count-itself]]).

    ⚠️ `attendance_records` 에는 `session_id` 가 없다(키가 매장·날짜·직원이다). 그래서
       소유 표지를 **시연 직원 id 목록**으로 잡는다 — 직원이 앱에서 찍은 기록과
       리허설이 만든 기록은 그 목록 밖이라 살아남는다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM work_sessions WHERE tenant_id=%s AND store_id=%s "
            "AND session_id LIKE 'demo-att:%%'",
            (DEV_TENANT_ID, store_id),
        )
        cur.execute(
            "DELETE FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
            "AND staff_id = ANY(%s::text[])",
            (DEV_TENANT_ID, store_id, DEMO_STAFF_IDS),
        )
    yesterday = seoul_date(NOW) - timedelta(days=1)
    sessions = [
        # (직원, 날짜 offset, 계획 시작, 계획 끝, 실제 시작, 실제 끝, 조퇴 사유)
        # ⚠️ **조퇴는 사유가 없으면 분류기가 거절한다**(`attendance_classifier:67`,
        #    "추정 금지"). 그 거절은 422 로 오고 시드는 조용히 4건만 만든다 —
        #    좋은 규칙이라 우회하지 않고 사유를 적는다.
        ("suseong-01", 1, 9, 18, 9, 18, None),  # 정시
        ("suseong-02", 1, 15, 21, 16, 21, None),  # 1시간 지각
        ("suseong-03", 2, 9, 15, 9, 13, "병원 예약"),  # 조퇴
        ("suseong-05", 2, 17, 23, 17, 23, None),  # 정시(야간)
        ("suseong-02", 3, 15, 21, 15, 21, None),  # 정시
        # 🔴 **오늘 것이 없으면 운영 허브의 `정시 출퇴근` 이 영영 0 이다** (실측 2026-08-25).
        #    근태 화면은 *지난* 근무의 정정 대기를 보는 자리라 위 다섯이 전부 과거인데,
        #    운영 허브는 `attendance.work_date = 오늘` 만 읽는다(`operations.py:1449`).
        #    같은 표를 두 화면이 **다른 창으로** 보므로 둘 다 채워야 한다.
        # ⚠️ 빈 카드는 *"정상"* 이 아니라 **"모름"** 이다 — 0 이 좋은 숫자처럼 보인다.
        # 🔒 시각은 `SEED_TASKS` 와 같은 규칙 — **서울 영업일 안의 고정 시각**이다.
        #    `지금 - N시간` 으로 두면 심는 시각에 따라 화면이 달라진다.
        ("suseong-01", 0, 9, 18, 9, 18, None),  # 오늘 정시(매니저, DEMO_SHIFTS 와 같은 시간)
        ("suseong-03", 0, 9, 15, 9, 15, None),  # 오늘 정시(바리스타)
    ]
    made = 0
    kept = 0
    for slug, back, plan_in, plan_out, real_in, real_out, early_reason in sessions:
        staff_id = staff_actor_id(slug)
        day = yesterday - timedelta(days=back - 1)
        status, detail = _api(
            "/v1/attendance/sessions",
            {
                "sessionId": f"demo-att:{staff_id}:{day}",
                "staffId": staff_id,
                "storeId": store_id,
                "workDate": day.isoformat(),
                "plannedStart": _kst_iso(day, plan_in),
                "plannedEnd": _kst_iso(day, plan_out),
                "actualIn": _kst_iso(day, real_in),
                "actualOut": _kst_iso(day, real_out),
                "breakMinutes": 30,
                "earlyLeaveReason": early_reason,
                "source": "self_report",
            },
        )
        if status in (200, 201):
            made += 1
        elif status == 409:
            kept += 1
        else:
            print(f"  🔴 근태 {slug} {day} {status} {detail[:120]}")
    # ⚠️ **새로 만든 것과 이미 있던 것을 갈라 적는다.** 예전엔 만든 수만 찍어서, 두 번째
    #    실행이 `근태 0건` 으로 보였다 — 그 줄은 *"아무것도 없다"* 로 읽히는데 사실은
    #    5건이 멀쩡히 있었다.
    print(f"  근태 새로 {made}건 · 이미 있음 {kept}건")


#: 오늘(서울) 제출된 점검 사진 — (직원 slug, 점검 항목, 제출 시각(KST), 판정).
#:
#: 🔴 **이 표가 비어 있었다.** `manual_checks` 를 만드는 시드가 없어서 운영 허브의
#:    `체크 판정` 이 늘 *"제출된 체크가 없습니다"* 였고, 그 문장은 **오류가 아니라
#:    정상 갈래**라 어떤 센서도 말하지 않았다(`[[demo-data-is-mine-to-author]]`).
#:
#: 🥇 **판정 셋을 다 넣는다.** 화면은 통과·재확인·미이행을 서로 다른 색으로 그리는데,
#:    한 종류만 있으면 그 구분이 시연에서 한 번도 발화하지 않는다. 특히 `INVALID`는
#:    화면이 적어 둔 문장 — *"사진 판독이 모호한 항목은 자동으로 통과시키지 않고
#:    재확인으로 올립니다"* — 의 **실물**이다. 그 문장만 있고 사례가 없으면 주장이다.
#:
#: ⚠️ **마감 사진은 일부러 없다.** 브리핑 케이스가 *"마감 체크리스트 사진이 사흘째
#:    제출되지 않았습니다"* 라고 말하고 있으므로, 여기에 마감 사진을 넣으면 두 화면이
#:    서로 반대말을 한다.
#: (직원 슬러그, 점검 항목, 서울 시각, 점주 판정)
SEED_MANUAL_CHECKS: list[tuple[str, str, int, str]] = [
    ("suseong-03", "오픈 냉장고 온도", 9, "PASS"),
    ("suseong-03", "원두 보관 상태", 10, "PASS"),
    ("suseong-01", "홀 청소 상태", 13, "PASS"),
    ("suseong-01", "손 세정제 잔량", 14, "INVALID"),
    ("suseong-02", "폐기물 분리 상태", 17, "FAIL"),
]


#: 시연 사진이 떨어지는 자리. 🔒 키가 **내용 주소**(sha256)라 같은 바이트는 한 번만 쓴다.
DEMO_UPLOAD_DIR = Path(tempfile.gettempdir()) / "storeos-demo-uploads"


def _demo_png(seed: str) -> bytes:
    """진짜 PNG 바이트 1픽셀.

    🔒 흉내는 통하지 않는다 — 업로드 드라이버가 **매직바이트로** 타입을 판정하고
       확장자·content-type 과 3-way 로 대조한다. 그 검사를 우회하는 시드는 제품 경로를
       탄다고 말할 수 없다.
    ⚠️ `seed` 로 픽셀 값을 흔들어 항목마다 다른 sha 를 만든다 — 같은 바이트면 다섯 건이
       스토리지에서 한 파일로 합쳐져, *"사진이 하나뿐"* 처럼 보인다.
    """

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")
        )

    header = (1).to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    pixel = bytes([hashlib.sha256(seed.encode()).digest()[0]])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" + pixel))
        + chunk(b"IEND", b"")
    )


def _demo_operations(dsn: str, moment: datetime) -> PostgresOperationsService:
    """시연 데이터를 만드는 **제품 서비스**. 시각은 주입한다.

    🔒 시계를 주입하는 이유: 시연은 *오늘 09시·13시·17시에 올라온 사진* 을 보여 줘야 하는데,
       서버가 찍는 `captured_at` 은 지금 시각이다. 주입하지 않으면 다섯 건이 전부 같은
       분에 몰려 시간 흐름이 사라진다.
    """
    return PostgresOperationsService(
        lambda: psycopg.connect(dsn),
        storage=LocalFileStorage(DEMO_UPLOAD_DIR),
        now=lambda: moment,
    )


def _membership_role(dsn: str, actor_id: str) -> ProductRole:
    """이 사람의 **실제 역할**. 시드가 역할을 지어내지 않는다.

    🔴 처음엔 다섯 명 전부 `"staff"` 로 적었는데, `suseong-01` 은 **매니저**다
       (`4fd02191…` 의 멤버십 role 이 `store_manager`). 인가는 `role` 까지 대조하므로
       (`authz.active_membership_store_ids` 의 `AND role=%s`), 그 두 건이
       `active tenant membership is required` 로 죽었다 — 실패 문구가 *"멤버십이 없다"*
       라서 원인(역할 불일치)을 전혀 가리키지 않는다.

    🔒 조회해서 쓰면 명부가 바뀌어도 시드가 따라온다. 손으로 적은 목록은 조용히 낡는다
       ([[sync-list-cannot-count-itself]]).
    """
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT role FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND status='active' ORDER BY role LIMIT 1",
            (DEV_TENANT_ID, actor_id),
        )
        row = cur.fetchone()
    if row is None:
        raise SystemExit(f"시연 직원 {actor_id} 의 active 멤버십이 없다 — `seed_staff` 가 먼저다")
    role = str(row[0])
    if role not in get_args(ProductRole):
        # 🔒 명부의 role 열은 제품 역할보다 넓을 수 있다. 넓은 값을 그대로 넘기면
        #    인가가 `active tenant membership is required` 로 죽고, 그 문구는
        #    원인(역할 불일치)을 전혀 가리키지 않는다.
        raise SystemExit(f"시연 직원 {actor_id} 의 역할 {role} 은 제품 역할이 아니다")
    return cast(ProductRole, role)


def seed_manual_checks(dsn: str, store_id: str) -> None:
    """오늘 제출된 점검 사진 — **제품 경로로** 만든다 (PLAN_57 Phase 6).

    🔴 예전에는 `INSERT INTO manual_checks` 였다. 그때는 그것이 유일한 방법이었다 —
       쓰는 경로가 **아예 없었기 때문**이다(`web_upload`·`receive_manual_photo` 둘 다
       호출자 0건). 그래서 시연은 제품이 하지 못하는 일을 보여 주고 있었다.

    🥇 이제 직원이 실제로 밟는 경로를 그대로 탄다: 업로드 드라이버가 매직바이트를 검사하고,
       서버가 시각을 찍고, 점주 판정은 **별도 append-only 로그**로 쌓인다. 시드가 제품보다
       관대하면, 시연에서 통과한 것이 실제로는 막힌다
       ([[narrow-test-runs-hide-broken-doubles]]).

    🔒 **자기 것을 지우고 다시 넣는다**(멱등). 남겨 두면 실행할 때마다 쌓여, 시연이
       *오늘 몇 건 제출됐나* 가 아니라 **시드를 몇 번 돌렸나** 를 보여 준다.
    """
    items = [item for _slug, item, *_rest in SEED_MANUAL_CHECKS]
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        # ⚠️ 판정을 **먼저** 지운다 — 증빙을 가리키는 FK 가 있다.
        cur.execute(
            "DELETE FROM manual_check_judgments WHERE tenant_id=%s AND manual_check_id IN "
            "(SELECT id FROM manual_checks WHERE tenant_id=%s AND store_id=%s "
            " AND manual_id=ANY(%s))",
            (DEV_TENANT_ID, DEV_TENANT_ID, store_id, items),
        )
        cur.execute(
            "DELETE FROM manual_checks WHERE tenant_id=%s AND store_id=%s AND manual_id=ANY(%s)",
            (DEV_TENANT_ID, store_id, items),
        )
        swept = cur.rowcount

    owner = ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", None)
    made = 0
    judged = 0
    for slug, item, hour, judgment in SEED_MANUAL_CHECKS:
        moment = datetime.fromisoformat(_kst_iso(SEOUL_TODAY, hour).replace("Z", "+00:00"))
        service = _demo_operations(dsn, moment)
        staff_id = staff_actor_id(slug)
        submitted = service.submit_manual_check(
            # 🔒 제출자는 **세션**이 정한다(제품과 같다). 그래서 직원마다 identity 를 만든다 —
            #    점주 계정으로 다섯 건을 올리면 화면의 `제출` 열이 전부 점주가 된다.
            ProductIdentity(DEV_TENANT_ID, staff_id, _membership_role(dsn, staff_id), store_id),
            store_id=store_id,
            manual_id=item,
            filename=f"{slug}-{hour:02d}.png",
            content_type="image/png",
            data=_demo_png(f"{item}:{SEOUL_TODAY}"),
        )
        made += 1
        if judgment == "received":
            continue
        service.judge_manual_check(
            owner,
            check_id=str(submitted["id"]),
            judgment=judgment,
            # 🔒 행동의 이름으로 만든다 — 화면과 같은 규칙이라 다시 돌려도 두 줄이 되지 않는다.
            idempotency_key=f"demo-judge-{submitted['id']}-{judgment}",
        )
        judged += 1
    if swept:
        print(f"  기존 시드 점검 {swept}행 정리")
    print(f"  점검 사진 {made}건 · 판정 {judged}건 (통과 3 · 재확인 1 · 미이행 1)")


# ─────────────────────────────────────────────────────────────────────────────
# 에이전트 관측 저장소 — 제품 표를 **에이전트가 읽는 모양**으로 투영한다 (PLAN_58 Phase 5).
#
# 🔴 이것이 없는 동안 `agent_store` 는 **0행**이었다(실측 2026-08-26). 에이전트의 사실
#    입력은 제품 표가 아니라 이 저장소인데 쓰는 코드가 통째로 없었다. 그래서 도구마다
#    `absent` 가 돌아왔고, 지시문은 그때 *"기준을 못 찾으면 그대로 두십시오"* 를 택한다 —
#    **설계대로 동작한 결과가 빈 화면**이라 어떤 센서도 말하지 않았다.
# ─────────────────────────────────────────────────────────────────────────────

#: 점검 기준 — **내가 쓴다**([[demo-data-is-mine-to-author]]).
#:
#: 🔒 기준에는 **제품 writer 가 없다.** 비즈 문서가 이것을 *"개발 없이 값만 넣으면 되는 것"*
#:    (설정 항목)으로 분류해 뒀고, 그 설정 화면은 아직 없다. 그래서 지금은 시드가 정본이다.
#:    `test/unit/test_agent_criteria_have_no_product_writer.py` 가 그 공백을 등재한다 —
#:    설정 화면이 생기면 그 테스트가 빨개지고, 여기를 지우라고 말한다.
#:
#: 🥇 **통과하는 기준을 하나 넣는다.** 위반만 넣으면 에이전트가 "전부 위반" 이라고 말해도
#:    구별이 안 된다. 오픈 점검은 실제로 제출돼 있으므로(09:00·10:00) 대조군이 된다.
#: (기준 id, 제목, 요구사항)
DEMO_CRITERIA: list[tuple[str, str, str]] = [
    (
        "open-checklist",
        "오픈 점검",
        "오픈 체크리스트는 영업일마다 사진으로 제출한다. "
        "대상 항목은 '오픈 냉장고 온도'와 '원두 보관 상태'다.",
    ),
    (
        "closing-checklist",
        "마감 점검",
        "마감 체크리스트는 영업일마다 사진으로 제출한다. "
        "대상 항목은 '마감 시재 확인'과 '마감 문단속'이다. "
        "기록이 없으면 제출되지 않은 것으로 본다.",
    ),
    (
        "resubmit-on-fail",
        "미이행·재확인 재제출",
        "점주 판정이 '미이행' 또는 '재확인 필요'인 항목은 담당자가 같은 영업일 안에 다시 제출한다.",
    ),
]

#: 🔒 기준을 받는 매장. **12곳 전부가 아니다** — 그리고 그것이 의도다.
#:
#: ⚠️ 나머지 11곳은 `manual_checks` 가 **0행**이다(실측). 조회 카탈로그가 `EXHAUSTIVE` 라
#:    빈 결과는 곧 *"제출되지 않았다"* 이므로, 기준까지 주면 에이전트는 11곳 전부를
#:    위반으로 판정한다 — **데이터가 없는 것을 위반으로 바꾸는** 셈이다.
#:    기준을 주지 않으면 지시문이 *"기준을 못 찾으면 요청하지 말고 그대로 두십시오"* 로
#:    떨어진다. 그 fail-closed 경로가 여기서 실제로 발화한다.
CRITERIA_STORES: tuple[str, ...] = ("수성점",)


def seed_agent_observations(dsn: str, ids: dict[str, str]) -> None:
    """제품 표 → `agent_store`. **마지막에 돈다** — 앞의 시드가 만든 것을 읽기 때문이다.

    🔒 app DSN 을 쓴다. `PostgresTenantStore` 가 `GucTenantScope` 로 `app.tenant_id` 를
       세워 RLS 를 **정상 경로로** 통과하는지까지 확인하려는 것이다. superuser 로 넣으면
       RLS 를 우회해서, 정책이 깨져 있어도 시드는 조용히 성공한다.
    """

    def conn_factory() -> Any:
        return psycopg.connect(dsn)

    # 🔒 읽기와 쓰기가 **같은 스코프 객체**를 쓴다. 둘을 따로 만들면 한쪽만 고쳤을 때
    #    읽기는 0행인데 쓰기는 성공해, 빈 저장소가 조용히 만들어진다.
    scope = GucTenantScope(DEV_TENANT_ID)
    store = PostgresTenantStore(conn_factory, scope=scope)

    stores = read_store_facts(conn_factory, scope=scope)
    checks = read_manual_check_facts(conn_factory, scope=scope)
    notices = read_notice_facts(conn_factory, scope=scope)
    if not stores:
        # 🔴 RLS 는 **조용히 0행**을 준다 — 예외가 아니라 빈 결과다. 방금 12곳을 심었으므로
        #    여기가 0이면 스코프가 안 선 것이고, 그대로 두면 빈 저장소가 만들어진다.
        raise SystemExit("매장 0곳 — 테넌트 스코프가 서지 않았다(RLS). app DSN 과 GUC 확인")

    criteria = [
        CriterionFact(
            store_id=StoreId(ids[name]),
            criterion_id=criterion_id,
            title=title,
            requirement=requirement,
            # 🔒 출처를 `storeos://` 로 둔다 — 외부 URL 처럼 보이면 에이전트가 법령이나
            #    공고로 인용할 수 있다(`COLLECTION_STALL_URI` 와 같은 이유).
            source_uri=f"storeos://store/{ids[name]}/criteria/{criterion_id}",
            effective_at=NOW,
        )
        for name in CRITERIA_STORES
        for criterion_id, title, requirement in DEMO_CRITERIA
    ]

    summary = ObservationProjector(store).project(
        stores=stores, criteria=criteria, manual_checks=checks, notices=notices
    )
    print(
        f"  프로필 {summary['profile']} · 기준 {summary['criteria']} "
        f"· 운영기록 {summary['operations']} · 공고 {summary['notices']}"
    )
    if summary["criteria"] == 0:
        # 🔴 기준이 0이면 에이전트는 **아무 판정도 하지 않는다** — 그리고 그것은 오류가
        #    아니라 정상 갈래라 화면에도 로그에도 나타나지 않는다. 여기서 말해 준다.
        print("  🔴 기준 0건 — 에이전트는 조회만 하고 아무것도 하지 않는다")


# ─────────────────────────────────────────────────────────────────────────────
# 에이전트 자율 run 의 **주체와 등록부** (PLAN_58 Phase 6.10 · 7).
#
# 🔴 이것이 없으면 승인 행이 생겨도 **점주에게 안 보인다.**
#    제품 경로(`PostgresProductWorkflowGateway`)는 run 에 `actor_id=점주` 를 싣는다.
#    그 run 의 에이전트가 집행하면 `requester_actor_id=점주` 인 승인 행이 만들어지고,
#    검토함 질의가 `approval.requester_actor_id <> 조회자` 로 **그 행을 제외한다.**
#
# 🔒 그 제외는 결함이 아니라 **직무분리**다 — 자기가 낸 요청을 자기가 승인할 수 없다.
#    그래서 고칠 자리는 질의가 아니라 **요청자**다: 자율 run 은 사람이 아니라
#    서비스 주체가 소유한다.
# ─────────────────────────────────────────────────────────────────────────────

#: 시연 테넌트의 서비스 주체. 🔒 **사람이 아니어야 한다** —
#: `resolve_platform_service_principal_from_cursor` 가 `human_membership is False` 를
#: 요구한다(`tenant_memberships` 에 이 id 가 있으면 거부).
DEMO_SERVICE_PRINCIPAL_ID = str(uuid5(NAMESPACE_URL, "store-os:franchise-demo:service-principal"))

#: exe01 자동화 등록부 항목. 🔒 매장 단위다 — `allow_tenant_wide=False` 라 `store_id`
#: 가 없으면 run 생성이 거부된다.
DEMO_AUTOMATION_ID = str(uuid5(NAMESPACE_URL, "store-os:franchise-demo:automation:exe01"))


def seed_agent_automation(dsn: str, store_id: str) -> None:
    """서비스 주체 1 + 자동화 등록부 1. 둘 다 **멱등**이다.

    ⚠️ 서비스 주체는 `DELETE` 가 트리거로 막혀 있다(*"must be revoked, not deleted"*).
       그래서 지우고 다시 넣지 않고 **없을 때만** 넣는다. 감사행은 트리거가 쓴다.
    """
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO proactive_service_principals"
            "(tenant_id, principal_id, credential_version, revocation_epoch, active,"
            " change_reason_ref) "
            "VALUES (%s,%s,%s,0,true,%s) ON CONFLICT (tenant_id) DO NOTHING",
            (
                DEV_TENANT_ID,
                DEMO_SERVICE_PRINCIPAL_ID,
                "demo-v1",
                "franchise-demo:seed",
            ),
        )
        made_principal = cur.rowcount

        # 🔒 등록부의 두 스냅샷은 **비어 있으면 안 된다**(NOT NULL). run 생성이 정책을
        #    다시 컴파일하므로 여기 값은 출처 기록이고, 판정에 쓰이지 않는다.
        cur.execute(
            "INSERT INTO automation_registry"
            "(id, tenant_id, store_id, capability, trigger_kind, event_name,"
            " max_action_risk_tier, identity_snapshot, policy_snapshot, enabled,"
            " created_by, updated_by) "
            "VALUES (%s,%s,%s,'exe01','event',%s,'R3',%s,%s,true,%s,%s) "
            "ON CONFLICT (id) DO UPDATE SET enabled=true, updated_at=now()",
            (
                DEMO_AUTOMATION_ID,
                DEV_TENANT_ID,
                store_id,
                DEMO_AUTOMATION_EVENT,
                json.dumps({"source": "franchise-demo", "kind": "platform_service_account"}),
                json.dumps({"source": "franchise-demo", "max_action_risk_tier": "R3"}),
                "seed:franchise-demo",
                "seed:franchise-demo",
            ),
        )
    print(
        f"  서비스 주체 {'신규' if made_principal else '기존'} · "
        f"자동화 등록부 exe01({DEMO_AUTOMATION_EVENT})"
    )


#: 자동화를 깨우는 이벤트 이름. 🔒 등록부의 `event_name` 과 **정확히 같아야** 한다 —
#: 다르면 `create_automation_run` 이 `automation trigger does not match the event` 로 거부한다.
DEMO_AUTOMATION_EVENT = "manual_check.daily_review"


def _terminated_run_count(store_id: str) -> int | None:
    """이 매장 exe01 run 중 **종결된** 개수. 살아 있는 것이 있으면 `None`.

    🔒 살아 있음의 판정은 `TERMINAL_STATES` 의 **여집합**이다 — 종결 목록을 손으로 적으면
       상태가 하나 늘 때 조용히 낡는다([[sync-list-cannot-count-itself]]).
    """
    with psycopg.connect(ADMIN_DSN) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT status, count(*) FROM graph_runs "
            "WHERE tenant_id=%s AND store_id=%s AND capability='exe01' GROUP BY status",
            (DEV_TENANT_ID, store_id),
        )
        counts: dict[str, int] = dict(cur.fetchall())
    if any(status not in TERMINAL_STATES for status in counts):
        return None
    return sum(counts.values())


def _tick_once() -> None:
    """에이전트를 한 번 구동한다. **판정은 HTTP 상태가 아니라 결과로** 한다.

    ## 🔴 `/tick` 은 이 배포에서 **항상 500** 이다 — 그리고 그것은 내 결함이 아니다

    골든 평가가 매 tick 예외를 던진다. 원인은 하드코딩된 한 줄이다:

        raise RuntimeError("golden runtime requires an injected runtime factory")
        # PLAN_44 Phase 3: … PLAN_45 배선 전까지 주입된 factory만 지원한다.

    **PLAN_45 는 끝났다**(2026-08-14). 낡은 주석이 남긴 세 번째 미배선이다
    (`build_automation_event_worker` · 집행 매핑과 같은 자리).

    ⚠️ 게다가 `/tick` 응답은 `golden_eval_configured: true` 라고 말한다 — 조립이
       불가능한데 **구성됐다고 보고한다.** `golden_configured` 계산이 factory 유무를
       조건에 안 넣기 때문이다(`composition.py`).

    🔒 **그 500 을 시드 실패로 접지 않는다.** 접으면 시드가 영원히 빨갛고, 빨간 것이
       정상이 되어 이 신호 전체가 죽는다([[red-gate-hides-defects]]). 대신 **에이전트가
       실제로 일했는지**는 `verify()` 의 `에이전트 자율 run`·`에이전트 승인 요청` 이
       센다 — 그쪽이 진짜 게이트다.

    🔒 다만 **골든 평가 말고 다른 이유로 500 이면 실패로 올린다.** 둘을 구별하지 않으면
       진짜 tick 결함이 이 예외 처리 뒤에 숨는다.
    """
    status, detail = _tick_request()
    if status < 400:
        print(f"  {_note(status, detail)}")
        return
    other = _non_golden_tick_errors(detail)
    if other:
        API_FAILURES.append(f"/tick → {status} (골든 평가 외 오류: {other})")
        print(f"  🔴 /tick {status} — {other}")
        return
    print(
        f"  ⚠️ /tick {status} — 골든 평가 미배선(PLAN_45 잔여)이라 항상 이 상태다. "
        "에이전트 구동 자체는 아래 검증에서 센다."
    )


def _tick_request() -> tuple[int, str]:
    """`/tick` 을 부르고 **본문을 통째로** 돌려준다.

    🔴 `_api` 를 쓰면 안 된다. 그쪽의 `_read_error` 는 본문을 **160자로 자른다** —
       짧은 오류 메모에는 맞는 규칙이지만 `/tick` 의 본문은 오류 메모가 아니라
       **결과 문서**다(무엇이 돌았고 무엇이 실패했는지가 거기 있다). 잘리면 JSON 이
       깨져 *"본문을 읽을 수 없다"* 가 되고, 그러면 골든 평가와 진짜 결함을 **가를 수
       없다**(실측 2026-08-26: 그래서 한 번 오진했다).
    """
    request = urllib.request.Request(
        f"{API_BASE}/tick",
        data=b"{}",
        headers={"Authorization": f"Bearer {DEV_TOKEN}", "content-type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        # 🔒 자르지 않는다 — 자르는 순간 위 구별이 불가능해진다.
        return error.code, error.read().decode("utf-8", "replace")


def _non_golden_tick_errors(detail: str) -> list[str]:
    """tick 응답의 오류 중 **골든 평가가 아닌 것**만.

    🔒 문자열 검색이 아니라 응답 구조를 읽는다 — `errors` 항목은 `"golden:<tenant>"`
       처럼 접두사로 출처를 말한다. 접두사를 안 보고 세면 진짜 결함이 섞여도 못 가른다.
    """
    try:
        payload = json.loads(detail)
    except (json.JSONDecodeError, TypeError):
        # 본문을 못 읽으면 **알 수 없다** → 실패로 올린다. 조용히 넘기지 않는다.
        return ["응답 본문을 읽을 수 없다"]
    errors = payload.get("errors")
    if not isinstance(errors, list):
        return ["응답에 errors 목록이 없다"]
    return [str(e) for e in errors if not str(e).startswith("golden:")]


def trigger_agent_run(store_id: str) -> str | None:
    """등록부를 깨워 **에이전트 run 하나**를 만든다. 만든 run_id 또는 `None`.

    🔒 `create_automation_run` 을 직접 부르지 않고 **워커를 경유**한다 — 워커가
       이벤트 나이·주체 유효성·salt 를 함께 본다. 그 검사를 건너뛰면 시연만 통과하고
       운영에서 막힌다([[narrow-test-runs-hide-broken-doubles]]).

    ⚠️ 실패를 삼키지 않는다. 이 함수가 조용히 `None` 을 돌려주면 브리핑의
       *"자동 처리 중 0"* 이 **"에이전트가 볼 것이 없었다"** 로 오독된다.
    """
    from scripts.dev.run_local_dev_api import enable_local_run_producer, refresh_runtime_routes
    from src.application.automations.create_automation_run import AutomationTriggerEvent
    from src.infrastructure.composition import build_automation_event_worker

    # 🔴 **시드가 스스로 켠다.** 이것들이 없으면 `build_automation_event_worker()` 가
    #    `None` 이고, 시드는 API 서버를 통해 돌 때만 성공한다 — 즉 같은 명령이
    #    **어떻게 실행했는지에 따라** 되거나 안 된다.
    #    `run_local_dev_api` 와 같은 함수를 부른다(사본을 만들지 않는다).
    enable_local_run_producer()
    # ⚠️ manifest 만으로는 부족하다. 조립은 **env 에서** DSN 을 읽는데(`state_db_dsn`)
    #    이 스크립트는 위 상수(`APP_DSN`)를 쓴다. 둘이 만나지 않으면 워커가 조용히
    #    `None` 이다 — 증상은 "run 이 안 생긴다" 하나뿐이라 원인을 가리키지 않는다.
    # 🔒 이미 설정돼 있으면 손대지 않는다 — API 서버를 통해 돌리는 경로를 뺏지 않는다.
    os.environ.setdefault("DATABASE_URL", APP_DSN)
    os.environ.setdefault("STOREOS_SERVICE_DSN", ADMIN_DSN)

    # 🔴 **run 을 만들기 전에 라우트를 지금 트리에 맞춘다**
    #    ([[executable-digest-pin-breaks-local]]).
    #    `model_versions` 의 `executable_digest` 는 시드 시점 해시이고 manifest 는 현재
    #    소스에서 계산된다. 소스를 한 줄만 고쳐도 둘이 갈려 run 생성이
    #    `VersionUnavailable: runtime artifact is unavailable` 로 죽는다 —
    #    그리고 그 문구는 **제품 결함처럼 생겼다**(실측 2026-08-26, 여기서 한 번 겪었다).
    # 🔒 계산은 `run_local_dev_api.refresh_runtime_routes` 하나가 소유한다 — 사본을 만들면
    #    다음에 한쪽만 고쳐지고 둘 다 맞아 보인다.
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
        repinned = refresh_runtime_routes(cur)
    if repinned:
        print(f"  런타임 라우트 {repinned}건 재핀 (소스가 바뀌었다)")

    worker = build_automation_event_worker()
    if worker is None:
        API_FAILURES.append(
            "자동화 워커가 조립되지 않았다 — DSN · RUNTIME_CANARY_SALT_VERSION · "
            "아티팩트 manifest 셋 중 하나가 없다. `run_local_dev_api` 를 통해 돌려라."
        )
        return None

    # 🔒 `event_id` 를 **날짜에 결속**한다. 시드를 다시 돌려도 같은 날은 같은 run 이고
    #    (멱등 키가 event_id 를 포함한다), 다음 날은 새 run 이다.
    #
    # 🔴 그런데 날짜만으로는 **리셋 뒤에 되살아나지 않는다** (실측 2026-08-26).
    #    `reset_demo_runs.py` 는 run 을 **취소**하지 지우지 않으므로, 같은 날 다시 시드하면
    #    결정론 id 가 그 취소된 행을 가리켜 `status=cancelled` 를 돌려준다 — 시드는
    #    성공한 것처럼 보이고 시연에는 **살아 있는 run 이 없다.**
    #
    # 🔒 그래서 규칙을 둘로 나눈다:
    #    · 살아 있는 run 이 있으면 → 그대로 둔다(재시드가 "자동 처리 중" 을 부풀리지 않는다)
    #    · 전부 종결됐으면 → 시도 번호를 붙여 **새 run** 을 만든다
    attempt = _terminated_run_count(store_id)
    if attempt is None:
        print("  살아 있는 run 이 이미 있다 — 새로 만들지 않는다")
        return None
    suffix = "" if attempt == 0 else f":r{attempt}"
    event_id = f"franchise-demo:{DEMO_AUTOMATION_EVENT}:{SEOUL_TODAY.isoformat()}{suffix}"
    payload = json.dumps({"store_id": store_id, "date": SEOUL_TODAY.isoformat()}, sort_keys=True)
    try:
        created = worker.handle(
            AutomationTriggerEvent(
                tenant_id=DEV_TENANT_ID,
                automation_id=DEMO_AUTOMATION_ID,
                trigger_kind="event",
                event_id=event_id,
                event_name=DEMO_AUTOMATION_EVENT,
                # ⚠️ 워커가 `max_event_age` 로 낡은 이벤트를 거부한다. `NOW` 는 시드
                #    시작 시각이라 긴 시드에서는 이미 나이를 먹었다 — 지금 시각을 쓴다.
                occurred_at=datetime.now(UTC),
                observed_at=datetime.now(UTC),
                payload_ref=f"demo:manual-check-review:{SEOUL_TODAY.isoformat()}",
                # 🔒 접두사 `sha256:` 이 필요하다 — 맨 hex 는 거부된다
                #    (`create_automation_run._SHA256`). 알고리즘을 이름에 실어 두면
                #    나중에 다른 해시로 옮길 때 옛 값이 조용히 통과하지 않는다.
                payload_hash=f"sha256:{hashlib.sha256(payload.encode()).hexdigest()}",
            )
        )
    except Exception as exc:  # noqa: BLE001 - 원인을 그대로 실어 보고한다
        API_FAILURES.append(f"에이전트 run 생성 실패: {type(exc).__name__}: {exc}")
        return None
    print(f"  run {created.run_id[:8]}… status={created.status} assignment={created.assignment}")
    return created.run_id


def seed_auto_assigned_task(dsn: str, store_id: str) -> None:
    """자동배정 한 건 — **시연이 보여 주는 차별점의 실물** (PLAN_57 Phase 5·6).

    🔴 점검 현황의 `자동으로 배정된 업무` 구획은 **행이 있을 때만** 선다. 그러니 이 함수가
       없으면 시연에서 그 화면을 열 수 없다 — 그리고 그것이 옳다: 근거 없이 자동 처리를
       주장하지 않는 것이 Phase 1 의 결론이었다.

    🔒 **위임 정책을 먼저 심는다.** 정책이 없으면 자동배정은 `policy_absent` 로 거절하고,
       그 거절이 이 제품의 기본값이다. 시연은 *"점주가 위임했기 때문에 시스템이 골랐다"*
       를 보여 주는 것이지 *"시스템이 알아서 한다"* 가 아니다.

    ⚠️ 기한(18:00 서울)은 오늘 근무가 **덮는** 시각이어야 한다(`covers` 는 양끝 포함).
       23:59 로 두면 그 시각에 근무하는 사람이 없어 언제나 거절된다.

    🔴 **제목과 시각과 근거가 서로 반대말을 하고 있었다** (캡처를 눈으로 열어 발견,
       2026-08-26). 예전엔 *"마감 전 냉장고 온도 확인"* 을 17:00 에 걸었는데, 오늘
       근무 중 가장 늦게까지 남는 사람이 **18:00 퇴근**이라 화면이 이렇게 나왔다:

           저녁 교대 전 …   ← 지금 제목
           마감 전 …        ← 옛 제목 · 담당 이서연 · 고른 근거 `근무 09:00–18:00`

       *"마감 담당"* 인데 근거는 *"18시 퇴근"* 이다. 규칙은 옳게 돌았고
       (`propose_task_assignee` 는 기한을 덮는 사람 중 가장 늦게까지 남는 사람을 고른다)
       **시연 데이터가 틀렸다.** 18:00 은 `AUTO_ASSIGN_DUE_TIMES` 에도 들어 있는
       시각이라, 제품이 실제로 낼 수 있는 값이기도 하다.

    🥇 그리고 18:00 이면 낮 시연 동안 `기한이 지난 업무` 로 넘어가지 않는다 — 17:00 에
       두고 저녁에 캡처했더니 같은 업무가 **두 표에 동시에** 떴고, 그 두 표의 설명이
       서로 반대로 읽혔다(*"자동으로 처리하지 않습니다"* 와 *"시스템이 골랐습니다"*).
    """
    due_at = datetime.fromisoformat(_kst_iso(SEOUL_TODAY, 18).replace("Z", "+00:00"))
    title = AUTO_ASSIGNED_TASK_TITLE
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            "DELETE FROM staff_tasks WHERE tenant_id=%s AND store_id=%s AND title=%s",
            (DEV_TENANT_ID, store_id, title),
        )
        swept = cur.rowcount
        cur.execute(
            "SELECT count(*) FROM delegation_policy_versions WHERE tenant_id=%s "
            "AND scope_kind='STORE_FEATURE' AND store_id=%s AND feature_id=%s",
            (DEV_TENANT_ID, store_id, AUTO_ASSIGN_FEATURE_ID),
        )
        existing = cur.fetchone()
    if existing is not None and existing[0] == 0:
        policy = create_delegation_policy_version(
            policy_id=str(uuid5(NAMESPACE_URL, f"storeos:demo:policy:{store_id}:f02")),
            tenant_id=DEV_TENANT_ID,
            scope_kind=DelegationScope.STORE_FEATURE,
            store_id=store_id,
            feature_id=AUTO_ASSIGN_FEATURE_ID,
            version=1,
            goal="마감 점검은 근무 중인 사람에게 자동으로 배정한다.",
            thresholds={},
            digest_schedule=(),
            escalation_chain=("owner",),
            allowed_a0_actions=(AUTO_ASSIGN_ACTION,),
            a1_bundle_limits={},
            forbidden_actions=(),
            retention_days=None,
            effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            expires_at=None,
            created_by=DEV_ACTOR_ID,
            approved_by=DEV_ACTOR_ID,
            supersedes_version=None,
        )
        PostgresDelegationPolicyRepository(lambda: psycopg.connect(dsn)).create_version(
            policy,
            expected_version=0,
            idempotency_key=f"demo-delegation-{store_id}-f02",
            request_hash=hashlib.sha256(f"demo:{store_id}:f02".encode()).hexdigest(),
            scope=GucTenantScope(DEV_TENANT_ID),
        )
        print("  위임 정책 1장 (F02 마감 점검 · 자동배정 허용)")

    outcome = _demo_operations(dsn, due_at).auto_assign_staff_task(
        ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", None),
        store_id=store_id,
        title=title,
        due_at=due_at,
    )
    if swept:
        print(f"  기존 자동배정 {swept}행 정리")
    if outcome["status"] != "assigned":
        # 🔒 조용히 넘어가지 않는다 — 이 구획이 비면 시연에서 열 화면이 없어지는데,
        #    빈 화면은 오류가 아니라 정상 갈래처럼 보인다.
        API_FAILURES.append(f"자동배정 거절: {outcome['refusal']}")
        print(f"  🔴 자동배정 거절 — {outcome['refusal']}")
        return
    item = outcome["item"]
    assert isinstance(item, dict)
    print(f"  자동배정 1건 ({item['assignment_basis']})")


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
    people = [(f"franchise-demo-cust-{n}", 2 + (n * 3) % 12, False) for n in range(1, 24)]
    people.append(("franchise-demo-cust-24", 9, True))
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
                    str(uuid5(NAMESPACE_URL, f"franchise-consent:{customer_ref}")),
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
                    "consentId": str(uuid5(NAMESPACE_URL, f"franchise-consent:{customer_ref}")),
                    "optedOut": opted_out,
                    "sendsInPeriod": 0,
                },
                method="PUT",
            )
            if status >= 400:
                failures += 1
                print(f"    🔴 {customer_ref} {status} {_note(status, detail)}")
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
        print(f"  수요예측 {store_name:6} {status} {_note(status, detail)}")


#: 이미 끝난 실행의 상태. 여기 없는 값은 **아직 열려 있다**.
TERMINAL_RUN_STATUSES: tuple[str, ...] = tuple(sorted(s.value for s in TERMINAL_STATES))


class Check(NamedTuple):
    """되읽어 확인할 한 줄. `table` 은 **무엇을 세는지**를 센서가 물을 수 있게 한다."""

    label: str
    table: str
    expected: int
    sql: str
    params: tuple[Any, ...]


#: 🔒 **표로 둔다.** 함수 본문에 흩어 두면 *"무엇을 세고 있나"* 를 코드 밖에서 물을 수 없고,
#:    그러면 빠진 것이 빠진 줄 모른다 — `sales`·`menu_costs` 가 정확히 그 상태였다.
#: 🔒 기대값을 **손으로 적지 않는다.** 매장·메뉴를 늘리면 시드는 그만큼 심는데 기대값만
#:    옛 숫자로 남아, 늘린 날 빨개진다.
CHECKS: tuple[Check, ...] = (
    Check(
        "stores",
        "stores",
        len(STORES),
        "SELECT count(*) FROM stores WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    ),
    # 🔒 **개수가 아니라 모양이다.** `MATCH_CONFIRMED` 인데 `map_place_ref` 가 없는 행은
    #    제품이 만들 수 없는 상태이고, 화면은 그것을 "지도 확인 전"으로 읽는다.
    Check(
        "지도 확정(ref 有)",
        "stores",
        len(STORES),
        "SELECT count(*) FROM stores WHERE tenant_id=%s AND map_state=%s "
        "AND map_place_ref IS NOT NULL",
        (DEV_TENANT_ID, MapState.CONFIRMED),
    ),
    # 🔒 저장된 과금 대상 수가 실제 매장 수와 어긋나면 `/settings/billing` 과
    #    `/settings/stores` 가 서로 다른 수를 말한다.
    Check(
        "과금 대상 매장",
        "billing_subscriptions",
        len(STORES),
        "SELECT billable_stores FROM billing_subscriptions WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    ),
    Check(
        "manager_cases",
        "manager_cases",
        3,
        "SELECT count(*) FROM manager_cases WHERE tenant_id=%s AND source_ref LIKE %s",
        (DEV_TENANT_ID, DEMO_CASE_SOURCE_PREFIX + "%"),
    ),
    Check(
        # 🔴 **위 검사는 시드 접두사로만 세서 남의 행에 눈이 없다**(실측 2026-08-25).
        #    브리핑은 접두사를 보지 않으므로 리허설이 남긴 케이스가 끼면 화면이 바뀐다.
        #    화면과 **같은 것**을 세는 줄이 하나 필요하다.
        "manager_cases 총계",
        "manager_cases",
        3,
        "SELECT count(*) FROM manager_cases WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    ),
    Check(
        "승인 대기 제안",
        "pending_writes",
        2,
        "SELECT count(*) FROM pending_writes "
        "WHERE tenant_id=%s AND kind='product_proposal' AND status='pending'",
        (DEV_TENANT_ID,),
    ),
    Check(
        # 🔴 기대치를 **8** 로 올렸다 (PLAN_56 Phase 4). 테넌트 v1→v2 와 기능 전용
        #    정책 다섯(F02 는 v1→v2) — 한도·보고 주기·보관 기간이 실제로 들어간 판이다.
        # 🔵 **9 로 올렸다** (PLAN_57 Phase 6). 자동배정을 여는 STORE_FEATURE 정책 한 장이
        #    더 있다 — 그 정책이 없으면 자동배정은 `policy_absent` 로 거절하고, 점검
        #    현황의 `자동으로 배정된 업무` 구획이 통째로 사라진다.
        "위임 정책 version",
        "delegation_policy_versions",
        9,
        "SELECT count(*) FROM delegation_policy_versions WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    ),
    # 🔴 **여기 둘은 지금껏 아무것도 세지 않았다.** 그런데 마진 화면(F05)과 대화 표면이
    #    실제로 읽는 것이 이 둘이다. 비면 화면은 오류가 아니라 *"판매 기록이 아직
    #    없습니다"* 라는 정상 문구를 띄우므로 사람도 스위트도 조용하다.
    # ⚠️ `business_date` 를 **박아서** 센다 — 어제 것이 남아 있어도 오늘은 빈 것이
    #    맞는 판정이다. 그냥 `count(*)` 로 세면 전날 데이터가 오늘을 통과시킨다.
    Check(
        "오늘 매출(영업일)",
        "sales",
        len(STORES) * len(MENUS),
        # 🔴 **시드가 심은 것만 센다.** 리허설이 R1 에서 수성점에 매출 5행을
        #    더 넣는데(멱등하다 — 반복 실행해도 5행), 그것까지 세면 시드가
        #    **자기 일을 다 했는데도 빨개진다**(89 ≠ 84, 실측 2026-08-25).
        #    바로 아래 `menu_costs` 검사가 이미 같은 방식을 쓴다.
        "SELECT count(*) FROM sales WHERE tenant_id=%s AND business_date=%s "
        "AND source_row_id LIKE %s",
        (DEV_TENANT_ID, SEOUL_TODAY, "franchise-demo:%"),
    ),
    # 🔴 **시드가 멱등이 아니라 제목마다 19행이 쌓여 있었다** (실측 2026-08-25).
    #    `/ops/tasks` 가 같은 카드 76장을, 점검 현황이 `기한 지난 업무 23건` 을 그렸다 —
    #    둘 다 **제품이 엉망인 것처럼** 보였는데 원인은 시드였다.
    # 🔒 개수를 못박는다. 다시 쌓이기 시작하면 이 줄이 첫 실행에서 빨개진다.
    Check(
        "업무 지시(시드)",
        "staff_tasks",
        len(SEED_TASKS),
        "SELECT count(*) FROM staff_tasks WHERE tenant_id=%s AND title = ANY(%s::text[])",
        # ⚠️ 자동배정 업무는 **여기서 세지 않는다** — 따로 `오늘 자동배정` 이 센다.
        #    한 검사에 둘을 섞으면 하나가 0 이어도 합계가 맞아 조용히 통과한다.
        (DEV_TENANT_ID, SEED_MANUAL_TASK_TITLES),
    ),
    # 🔴 **`최근 추이` 가 7칸 중 6칸을 `자료 없음` 으로 그리고 있었다** (실측 2026-08-25).
    #    매출을 하루치만 심었기 때문이다. 화면도 스위트도 아무 말을 하지 않았다 —
    #    그 패널은 **없는 날을 0원 막대로 그리지 않는 것이 설계**라, 비어 있는 것이
    #    정상 동작과 구별되지 않는다.
    # 🔒 **날짜 수**를 센다. 행 수를 세면 매장·메뉴가 늘 때 같이 늘어 판정이 흐려지고,
    #    정작 *"며칠이 비었나"* 에는 답하지 못한다 — 그것이 이 결함의 모양이었다.
    Check(
        f"매출 영업일 수(최근 {TREND_DAYS}일)",
        "sales",
        TREND_DAYS,
        "SELECT count(DISTINCT business_date) FROM sales WHERE tenant_id=%s "
        "AND source_row_id LIKE %s AND business_date > %s AND business_date <= %s",
        (
            DEV_TENANT_ID,
            "franchise-demo:%",
            SEOUL_TODAY - timedelta(days=TREND_DAYS),
            SEOUL_TODAY,
        ),
    ),
    # 테넌트 표준 원가 + 칠곡점 override, 그래서 메뉴당 두 행이다.
    Check(
        "메뉴 원가",
        "menu_costs",
        len(MENUS) * 2,
        "SELECT count(*) FROM menu_costs WHERE tenant_id=%s AND source_ref LIKE %s",
        (DEV_TENANT_ID, "franchise-demo:%"),
    ),
    # 🔴 **화면이 읽는 것과 같은 것을 센다** (PLAN_56 Phase 3 항목 3.13).
    #
    #    행 개수를 접두사로만 세면 *"오늘 이 매장에서 그 행이 보이는가"* 에 답하지
    #    못한다 — 시드가 옛 날짜로 심었거나 매장 범위가 어긋나도 개수는 맞는다.
    #    그래서 상류(`finance.py::_read_contribution_inputs`)와 **같은 조건**으로 센다.
    Check(
        "변동비(오늘·수성점)",
        "menu_variable_costs",
        len(MENUS),
        "SELECT count(*) FROM (SELECT DISTINCT ON (menu_id) menu_id "
        "FROM menu_variable_costs WHERE tenant_id=%s "
        "AND (store_id=%s OR store_id IS NULL) AND effective_from<=%s "
        "ORDER BY menu_id, (store_id IS NOT NULL) DESC, effective_from DESC, "
        "created_at DESC, id DESC) AS visible",
        (DEV_TENANT_ID, store_uuid("수성점"), SEOUL_TODAY),
    ),
    Check(
        "월 고정비(오늘)",
        "store_fixed_costs",
        len(STORES),
        "SELECT count(*) FROM store_fixed_costs WHERE tenant_id=%s AND effective_from<=%s",
        (DEV_TENANT_ID, SEOUL_TODAY),
    ),
    # ── PLAN_56 Phase 7 ──────────────────────────────────────────────────────
    # 🔒 **세 행을 따로 센다.** `staff` 만 세면 멤버십이 빠졌을 때 통과하는데,
    #    그 경우 근무표 초안 생성이 403 으로 죽는다 — 증상이 원인을 안 닮는다.
    # ⚠️ **시연 직원만 센다.** 처음엔 `staff` 전체를 셌는데 리허설 스위트가 남긴
    #    `리허설 직원` 이 함께 잡혀 6행이 됐다. 남의 행이 섞이면 이 검사는 양쪽으로
    #    거짓말한다 — 없는 것을 있다고도, 있는 것을 틀렸다고도 한다.
    Check(
        "직원(staff)",
        "staff",
        len(DEMO_STAFF),
        "SELECT count(*) FROM staff WHERE tenant_id=%s AND staff_id=ANY(%s) "
        "AND hourly_wage_krw IS NOT NULL",
        (DEV_TENANT_ID, DEMO_STAFF_IDS),
    ),
    # 🔒 멤버십을 **따로** 센다. `staff` 만 세면 멤버십이 빠졌을 때도 통과하는데,
    #    그 경우 근무표 초안 생성이 403 으로 죽는다 — 증상이 원인을 안 닮는다.
    Check(
        "직원 매장 멤버십",
        "tenant_memberships",
        len(DEMO_STAFF),
        "SELECT count(*) FROM tenant_memberships WHERE tenant_id=%s AND store_id=%s "
        "AND status='active' AND user_id=ANY(%s)",
        (DEV_TENANT_ID, DEMO_STORE_ID, DEMO_STAFF_IDS),
    ),
    # 🥇 **위반 개수를 센다.** 배정 20건이 들어갔는지가 아니라 **규칙 엔진이 무엇을
    #    보았는지**가 시연의 내용이다. 1이 아니면 근무표가 의도한 그림이 아니다
    #    (0이면 확정 불가의 이유가 사라지고, 2 이상이면 대본과 어긋난다).
    #
    # 🔴 **이번 주로 좁힌다** (2026-08-31 실측). 예전엔 매장의 **모든** 주기를 더했는데,
    #    그러면 시드를 **다음 주에 다시 돌리는 순간 영원히 2가 된다** — 지난 주 주기의
    #    현재 초안이 그대로 남아 함께 세어지기 때문이다.
    # ⚠️ 그 잔여를 지워서 고칠 수는 **없다**: `schedule_draft_versions` 는 append-only 라
    #    superuser 로도 DELETE 가 트리거에 막힌다(*"schedule draft and vacancy proposals
    #    are append-only"*). 즉 이 검사는 **첫 주가 지나면 다시는 통과할 수 없었다.**
    # 🔒 주석이 말하는 의도(*"근무표가 의도한 그림"*)는 처음부터 **이번 주 초안**이었다 —
    #    질의를 그 의도에 맞춘다.
    Check(
        "근무표 법정 위반",
        "schedule_draft_versions",
        1,
        "SELECT coalesce(sum(jsonb_array_length(hard_violations)),0) "
        "FROM schedule_draft_versions d JOIN schedule_cycles c ON c.id=d.cycle_id "
        "AND c.current_draft_version=d.version WHERE d.tenant_id=%s AND d.store_id=%s "
        "AND c.week_start=%s",
        (DEV_TENANT_ID, DEMO_STORE_ID, week_start_kst()),
    ),
    Check(
        "근태 기록",
        "attendance",
        7,
        "SELECT count(*) FROM attendance_records WHERE tenant_id=%s AND store_id=%s",
        (DEV_TENANT_ID, DEMO_STORE_ID),
    ),
    # 🥇 **오늘 것을 따로 센다.** 위 합계만 세면 전부 과거여도 통과하는데, 운영 허브의
    #    `정시 출퇴근` 은 **오늘 work_date** 만 읽는다 — 합계가 맞는 채로 카드가 0 이 된다.
    Check(
        "오늘 정시 출퇴근",
        "attendance",
        2,
        "SELECT count(*) FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
        "AND work_date=%s AND status='on_time'",
        (DEV_TENANT_ID, DEMO_STORE_ID, SEOUL_TODAY),
    ),
    # 🔒 `captured_at` 의 **서울 날짜**로 센다 — 백엔드가 그렇게 조회한다
    #    (`operations.py`: `(captured_at AT TIME ZONE 'Asia/Seoul')::date=%s`).
    #    UTC 로 세면 KST 00~09시에 심은 것이 어제 것으로 잡혀 조용히 어긋난다.
    Check(
        "오늘 점검 사진",
        "manual_checks",
        len(SEED_MANUAL_CHECKS),
        "SELECT count(*) FROM manual_checks WHERE tenant_id=%s AND store_id=%s "
        "AND (captured_at AT TIME ZONE 'Asia/Seoul')::date=%s",
        (DEV_TENANT_ID, DEMO_STORE_ID, SEOUL_TODAY),
    ),
    # 🔴 **`agent_store` 가 비면 에이전트는 조회만 하고 아무것도 하지 않는다** (PLAN_58 Phase 5).
    #    그리고 그것은 오류가 아니라 **지시문이 정한 정상 갈래**다 — 예외도, 빈 목록 배지도,
    #    로그 한 줄도 나오지 않는다. 실제로 그 상태로 오래 있었다(실측 0행).
    # 🔒 **문서 수가 아니라 개념 수를 센다.** 매장 12곳 × (프로필 1 + 기준 1 + 운영 1) + 공고 1.
    #    구획 개수(=4)를 세면 매장이 늘어도 4라서 아무 말을 안 한다.
    Check(
        "관측 저장소",
        "agent_store",
        len(STORES) * 3 + 1,
        "SELECT count(*) FROM agent_store WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    ),
    # 🔒 **기준은 일부러 한 곳뿐이다.** 나머지 11곳은 `manual_checks` 가 0행이라, 기준까지
    #    주면 `EXHAUSTIVE` 조회가 *"데이터 없음"* 을 *"전부 미제출"* 로 바꾼다.
    #    이 줄은 그 의도를 고정한다 — 12로 늘리려면 점검 데이터부터 늘려야 한다.
    Check(
        "기준 보유 매장",
        "agent_store",
        len(CRITERIA_STORES),
        "SELECT count(*) FROM agent_store WHERE tenant_id=%s AND key LIKE '/criteria/%%' "
        "AND jsonb_array_length((value->>'content')::jsonb) > 0",
        (DEV_TENANT_ID,),
    ),
    # 🔴 **자동배정 구획은 행이 있을 때만 선다** (PLAN_57 Phase 5). 그러니 0 이면 시연에서
    #    열 화면이 없어지는데, 그 빈 화면은 오류가 아니라 정상 갈래처럼 보인다 —
    #    아무도 세지 않으면 시연 당일에야 알게 된다([[empty-table-hides-a-false-green]]).
    # 🔒 `assignment_basis` 까지 요구한다: 근거 없는 `auto` 는 화면에서 `근거 확인 필요`
    #    로 떨어지고, 그것은 자동배정을 **설명하지 못하는** 화면이다.
    Check(
        "오늘 자동배정",
        "staff_tasks",
        1,
        "SELECT count(*) FROM staff_tasks WHERE tenant_id=%s AND store_id=%s "
        "AND assignment_origin='auto' AND btrim(coalesce(assignment_basis,'')) <> '' "
        "AND (due_at AT TIME ZONE 'Asia/Seoul')::date=%s",
        (DEV_TENANT_ID, DEMO_STORE_ID, SEOUL_TODAY),
    ),
    # 🔴 **아래 마지막 줄이 `source_freshness: fresh` 를 약속한다 — 그러면 세야 한다.**
    #    시드를 돌리고 그 curl 을 실제로 쳐 보니 `stale` 이었다(실측 2026-08-25).
    #    범인은 시드가 만들지 않은 것 — 지난 스위트가 남긴 `graph_runs` 한 줄이다.
    #    그 줄은 브리핑에 *"자동 처리 중 1"* 로 뜨고, **15분이 지나면 브리핑 전체를
    #    `stale` 로 뒤집는다**(열린 run 의 신선도가 15분이라 `any(is_stale)` 이 참이 된다).
    #
    # 🔒 시드가 그 run 을 만들지는 않지만 **약속한 것은 시드**다. 고치는 방법은
    #    `scripts/e2e/reset_demo_runs.py` 를 돌리는 것이고, 그 이름이 아래 안내에 나온다 —
    #    빨간 줄이 다음 단계를 지목하지 않으면 사람이 헤맨다.
    #
    # ⚠️ 상태 목록을 여기 손으로 적지 않는다. 종착지를 도메인에서 파생해 그 **여집합**을
    #    센다(예전 리셋의 손목록에는 존재하지 않는 `leased` 가 있고 진짜 상태 5개가
    #    빠져 있었다 — `test_the_demo_reset_closes_every_state_a_run_can_be_abandoned_in`).
    #
    # 🔴 **기대값이 0 에서 1 로 바뀌었다** (2026-08-26, PLAN_58 Phase 6·7).
    #    예전에는 살아 있는 run 이 **지난 실행의 잔여**일 수밖에 없었다 — 집행 capability
    #    가 하나도 없어 시드가 run 을 만들지 않았기 때문이다. 지금은 시드가 `exe01`
    #    자율 run 을 하나 만들고, 그 run 은 점주가 검토함에서 승인할 때까지
    #    `waiting_approval` 로 **살아 있는 것이 정상**이다.
    #
    # 🔒 그래서 "0" 이 아니라 **"정확히 그 하나"** 를 센다. 개수만 세면 잔여 run 이
    #    섞여도 1 이 되어 옛 문제가 돌아온다.
    # ⚠️ **상태를 고정하지 않는다.** 시드가 만든 직후에는 `created` 이고, tick 이 한 번
    #    돌면 `waiting_approval` 이다(에이전트가 집행을 제안하고 승인을 기다린다).
    #    둘 다 정상이므로 여기서는 **살아 있다**만 센다 — 상태를 박으면 tick 을 돌렸는지에
    #    따라 같은 시드가 빨갛거나 초록이 된다.
    Check(
        "에이전트 자율 run",
        "graph_runs",
        1,
        "SELECT count(*) FROM graph_runs WHERE tenant_id=%s AND status <> ALL(%s) "
        "AND capability='exe01'",
        (DEV_TENANT_ID, list(TERMINAL_RUN_STATUSES)),
    ),
    # 🔒 그 하나 **말고는** 아무것도 살아 있으면 안 된다. 열린 run 의 신선도는 15분이라,
    #    잔여가 하나라도 있으면 15분 뒤 브리핑 전체가 `stale` 로 뒤집힌다.
    Check(
        "그 밖의 미종료 실행",
        "graph_runs",
        0,
        "SELECT count(*) FROM graph_runs WHERE tenant_id=%s AND status <> ALL(%s) "
        "AND capability <> 'exe01'",
        (DEV_TENANT_ID, list(TERMINAL_RUN_STATUSES)),
    ),
    # 🥇 **이 줄이 시연의 핵심 주장을 센다.** 행이 있어야 *"AI 가 스스로 찾아 제안했다"*
    #    가 참이 된다. 0 이면 화면에는 아무 오류도 없고 검토함이 조용히 두 줄일 뿐이다.
    # 🔒 `target_kind` 까지 본다 — 제품 제안(`product_proposal`) 갈래와 섞이면
    #    개수만으로는 에이전트가 낸 것인지 알 수 없다.
    # 🔒 **화면이 세는 방식으로 센다.** 검토함 질의는 `graph_runs` 를 조인해
    #    `run.status='waiting_approval'` 을 요구한다(`product_approvals.py`). 그래서 취소된
    #    run 에 딸린 승인 행은 표에 남아 있어도 **화면에는 없다** — 원시 행을 세면
    #    화면과 다른 숫자가 나오고, 그 차이가 결함처럼 보인다(실측 2026-08-26: 2 vs 1).
    Check(
        "에이전트 승인 요청",
        "approval_requests",
        1,
        "SELECT count(*) FROM approval_requests approval "
        "JOIN graph_runs run ON run.tenant_id=approval.tenant_id "
        "AND run.run_id=approval.run_id "
        "WHERE approval.tenant_id=%s AND approval.target_kind='agent_execute' "
        "AND approval.status='pending' AND run.status='waiting_approval'",
        (DEV_TENANT_ID,),
    ),
)


def verify(dsn: str) -> list[str]:
    """행이 들어갔는지가 아니라 **모양이 맞는지**를 본다. 어긋난 줄을 돌려준다."""
    problems: list[str] = []
    print()
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        for check in CHECKS:
            row = cur.execute(check.sql, check.params).fetchone()
            got = row[0] if row else None
            ok = got == check.expected
            print(f"  {'✅' if ok else '🔴'} {check.label:16} {got}행  (기대 {check.expected})")
            if not ok:
                problems.append(f"{check.label}: {got} (기대 {check.expected})")
    print(
        "\n🔴 **행 개수는 합격 판정이 아니다.** 화면이 그 행을 읽는지를 봐야 한다 (SPEC §7):\n"
        "   curl -s -H 'Authorization: Bearer e2e-mock-access-token' \\\n"
        "        http://127.0.0.1:8080/v1/manager/briefings/today\n"
        "   → `store_scope` 12 · `decision_items` 3 · `source_freshness` fresh\n"
        "   (`normal_summary.store_count` 는 접힌 수가 아니라 **접근 가능 전체**라 12 다)\n"
        "\n⚠️ `stale` 이거나 `자동 처리 중` 이 0이 아니면 시드가 아니라 **지난 실행의 잔여**다:\n"
        "   uv run python scripts/e2e/reset_demo_runs.py"
    )
    return problems


def main() -> int:
    admin_dsn = sys.argv[1] if len(sys.argv) > 1 else ADMIN_DSN
    guard(admin_dsn)
    guard(APP_DSN)

    print("매장 12곳 …")
    ids = seed_stores(admin_dsn)
    # 🔒 **씨를 뿌리기 전에 남의 것을 걷는다.** 리허설이 남긴 케이스가 있으면 브리핑
    #    상단 3줄이 밀려 시연 대본과 어긋난다(위 `purge_foreign_cases` 주석 참조).
    swept = purge_foreign_cases(admin_dsn)
    if swept:
        print(f"시드 밖 케이스 {swept}건 정리 (리허설 잔여)")
    # 🔴 **자기 것도 걷는다.** 남겨 두면 upsert 가 기존 행을 건드리지 않아 새 필드가
    #    반영되지 않고, 관측 시각도 낡은 채로 남아 브리핑이 `오래된 자료` 라고 말한다.
    remade = purge_seeded_cases(admin_dsn)
    if remade:
        print(f"시드 케이스 {remade}건 재생성 (기한·관측 시각 갱신)")
    print("확인 필요 케이스 3건 …")
    seed_cases(APP_DSN, ids)
    print("승인 대기 제안 2건 …")
    seed_approvals(admin_dsn, ids["수성점"])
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
    print("・변동비·월 고정비 …")
    seed_contribution_inputs(admin_dsn, ids)
    print("재고 스냅샷 …")
    seed_inventory(ids)
    print("고객 문의 …")
    seed_customer_cases(admin_dsn, ids)
    print("사고 …")
    seed_incidents(admin_dsn, ids)
    print("직원 5명 …")
    seed_staff(admin_dsn, ids["수성점"])
    # 🔒 **직원 다음이어야 한다.** 업무 지시는 실재하는 직원에게 배정되고
    #    (`_require_active_store_member`), 그 멤버십을 만드는 것이 `seed_staff` 다.
    #    순서가 뒤집히면 4건이 전부 403 이고, 화면에는 *"업무가 없습니다"* 만 뜬다.
    print("업무 지시 …")
    seed_staff_tasks(admin_dsn, ids)
    print("근무표 주기·초안 …")
    seed_schedule(ids["수성점"])
    print("근태 기록 …")
    seed_attendance(admin_dsn, ids["수성점"])
    # 🔒 직원 다음 — `submitted_by` 가 실재하는 직원이어야 화면이 이름표를 붙인다.
    print("점검 사진 …")
    seed_manual_checks(admin_dsn, ids["수성점"])
    # 🔒 근태 다음 — 자동배정은 **오늘 근무하는 사람**에서 고른다. 순서가 뒤집히면
    #    후보가 0명이라 `no_candidate` 로 거절되고, 시연에서 그 구획이 통째로 사라진다.
    print("자동배정 …")
    seed_auto_assigned_task(admin_dsn, ids["수성점"])
    print("마케팅 동의 고객 …")
    seed_consented_customers(admin_dsn, ids)
    print("수요 예측 …")
    seed_demand_forecast(ids)
    # 🔒 **맨 마지막이다.** 투영은 앞의 시드가 만든 표를 읽는다 — 순서가 앞서면 조용히
    #    빈 저장소를 만들고, 증상은 *"에이전트가 아무 말도 안 한다"* 하나뿐이라
    #    원인이 순서라는 것을 가리키지 않는다.
    print("에이전트 관측 저장소 투영 …")
    seed_agent_observations(APP_DSN, ids)
    # 🔒 **투영 다음이다.** run 이 만들어지면 에이전트가 바로 조회하므로, 사실이 먼저
    #    실려 있어야 한다. 순서가 뒤집히면 첫 run 이 `absent` 만 보고 조용히 끝난다.
    print("에이전트 자율 run 주체·등록부 …")
    seed_agent_automation(admin_dsn, ids["수성점"])
    print("에이전트 run 생성 …")
    if trigger_agent_run(ids["수성점"]):
        # 🥇 **여기서 한 번 돌린다.** run 만 만들어 두면 시연 시작 시 검토함이 비어 있고,
        #    누군가 tick 을 칠 때까지 *"AI 가 제안했다"* 가 화면에 없다. 시드의 일은
        #    **출발 상태를 만드는 것**이므로 그 한 걸음까지가 시드의 범위다.
        # ⚠️ 실 모델을 호출한다(수십 초). 실패해도 run 은 남아 다음 tick 이 이어받는다.
        print("에이전트 1회 구동(/tick) …")
        _tick_once()

    problems = [*API_FAILURES, *verify(admin_dsn)]
    if problems:
        # 🔴 **여기서 0 을 돌려주면 부른 쪽은 성공으로 읽는다.** 화면에 찍힌 🔴 는
        #    사람이 볼 때만 신호이고, 스크립트를 부른 것은 대개 사람이 아니다.
        print("\n🔴 시드가 완주하지 못했다 — 아래를 고치고 다시 돌린다:")
        for note in problems:
            print(f"   · {note}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
