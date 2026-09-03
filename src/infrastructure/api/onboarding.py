"""온보딩·결제·entitlements HTTP 표면 (PLAN_47 1.4 · `23` §2.1·2.3·2.5 · [D10]).

## 🔒 유사 매장은 409 가 아니라 200 + `similar[]` 다 [D3]

`23` §2.3.1 이 못박았다: *"409를 쓰지 않는다. 유사 매장은 오류가 아니다 — 분점·양수도가
정상 경로이므로 차단하면 정상 고객을 막는다."* 서버는 후보를 **알려주고**, 사용자가
"별도 매장"을 고르면(`confirmedDistinct=true`) 그대로 만든다.

스키마도 같은 결정을 이미 하고 있다 — `ix_stores_similar` 는 **NON-UNIQUE** 다(`0074`).
여기서 409를 쓰면 코드가 스키마의 결정을 뒤집는다.

## 🔒 `dday_at` 은 서버가 계산해 절대시각으로만 내려준다

`23` §2.1: *"서버 설정값으로 외부화하고 응답에 절대시각으로만 내려준다(**클라이언트 계산
금지**)."* 클라이언트가 세면 기기 시계를 바꿔 유예를 늘릴 수 있다.

## 🔒 결제 쓰기는 app 롤로 하지 않는다

`0074` 는 `billing_subscriptions` 에 **app 롤 SELECT 만** 부여했다 — 에이전트 경로가
스스로 `PAYMENT_ACTIVE` 를 쓸 수 있으면 D-day 게이트가 무의미해지기 때문이다. 그래서 이
서비스는 conn factory 를 **둘** 받는다. 하나로 합치면 스키마가 친 경계가 코드에서 풀린다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, time
from typing import Any, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import (
    ProvisionalWorkspace,
    UserScopeIdentity,
)
from src.domain.entities.onboarding import (
    BillingEvent,
    BillingState,
    EntitlementState,
    MapEvent,
    MapState,
    StoreEvent,
    StoreOnboardingState,
    transition_billing,
    transition_map,
    transition_store,
)
from src.domain.errors import (
    CrossTenantAccess,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
)
from src.domain.interfaces.ports.onboarding import (
    AuthDirectoryPort,
    MapCandidate,
    MapSearchPort,
    PaymentGatewayPort,
)
from src.domain.services.feature_gate import AccountRole, entitlements_for
from src.domain.services.grace_period import GracePolicy, days_remaining, dday
from src.domain.services.korea_time import KST
from src.domain.services.staff_identity import hash_phone
from src.infrastructure.api.auth import (
    IdentityResolver,
    UserScopeResolver,
    resolve_http_product_identity,
    resolve_http_user_scope_identity,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.onboarding")

ConnFactory = Callable[[], Any]

_ADMIN_ROLES = frozenset({"owner", "hq_admin"})
"""`32` §3 ADMIN — 업장 등록·결제는 여기만 한다."""


def _account_role(identity: ProductIdentity) -> AccountRole:
    """제품 role → `32` §3 계정 역할.

    🔒 모르는 role 은 OPERATOR 로 떨어뜨린다(더 좁은 쪽). ADMIN 으로 떨어뜨리면 새 role
    이 생길 때마다 조용히 전 기능이 열린다.
    """
    return AccountRole.ADMIN if identity.role in _ADMIN_ROLES else AccountRole.OPERATOR


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")


class StoreCreateBody(_Model):
    name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=500)
    biz_type: str | None = Field(default=None, alias="bizType", max_length=100)
    confirmed_distinct: bool = Field(default=False, alias="confirmedDistinct")


class MapSearchBody(_Model):
    query: str = Field(min_length=1, max_length=200)


class MapConfirmBody(_Model):
    """🔒 좌표가 아니라 **후보 참조**를 받는다 — 제시된 적 없는 위치를 확정할 수 없다."""

    place_ref: str = Field(alias="placeRef", min_length=1, max_length=200)


class SimilarStoreDTO(_Model):
    id: str
    name: str
    address: str | None
    reason: str


class MapCandidateDTO(_Model):
    """🔒 **제시이지 확정이 아니다** (`24` §4 ADR-05). 확정은 사용자 액션으로만 일어난다."""

    place_ref: str = Field(alias="placeRef")
    name: str
    address: str | None
    origin: str
    """판단 근거 — 자동 주소검색 / 자동 상호검색 / 사용자 직접 검색 (`31` §2.2)."""


class StoreHistoryEntryDTO(_Model):
    """매장이 지나온 자리 하나 (PLAN_54 C4 Phase 7).

    🔒 **`fromState` 를 함께 싣는다.** 도착지만 있으면 건너뛴 전이를 볼 수 없고, 이력의
       용도가 바로 그것(어디서 어디로 갔는가)이다.
    """

    event_type: str = Field(alias="eventType")
    from_state: str | None = Field(default=None, alias="fromState")
    to_state: str = Field(alias="toState")
    occurred_at: datetime = Field(alias="occurredAt")


class StoreDTO(_Model):
    id: str
    name: str
    address: str | None
    map_state: MapState = Field(alias="mapState")
    onboarding_state: StoreOnboardingState = Field(alias="onboardingState")
    map_place_ref: str | None = Field(default=None, alias="mapPlaceRef")
    candidates: tuple[MapCandidateDTO, ...] = ()
    map_search_attempted: bool = Field(default=False, alias="mapSearchAttempted")
    """🔒 자동 검색이 **끝났는지**. 거짓이면 화면은 스켈레톤을 유지하고 폴링한다.

    `MATCH_PENDING` 만으로는 "아직 안 돌았다"와 "돌았는데 못 찾았다"가 구분되지 않는다 —
    구분 없이 폴링하면 실패한 검색을 영원히 기다린다.
    """


class StoreCreateDTO(_Model):
    """🔒 `similar` 가 있어도 **200 이고 `store` 는 이미 만들어져 있다**.

    "만들지 않고 물어본다"가 아니라 "만들고 알려준다"인 이유: 분점이 정상 경로라
    되묻는 왕복이 대다수에게 불필요한 마찰이 된다. 사용자는 알림을 보고 지우면 된다.
    """

    store: StoreDTO
    similar: tuple[SimilarStoreDTO, ...] = ()


class StoreListDTO(_Model):
    items: tuple[StoreDTO, ...]


class StoreHistoryDTO(_Model):
    """매장 id → 지나온 자리들.

    🔒 **매장별 요청으로 쪼개지 않는다.** 업장 관리 화면은 매장 목록 하나이고, 12개 매장이면
       12요청이 된다. 화면 하나가 쓰는 데이터는 한 번에 준다.
    """

    items: dict[str, tuple[StoreHistoryEntryDTO, ...]]


class BillingDTO(_Model):
    state: BillingState
    billable_stores: int = Field(alias="billableStores")


class OnboardingStatusDTO(_Model):
    workspace_state: str = Field(alias="workspaceState")
    dday_at: datetime = Field(alias="ddayAt")
    days_remaining: int = Field(alias="daysRemaining")
    billing: BillingDTO
    stores: tuple[StoreDTO, ...]


class EntitlementDTO(_Model):
    feature: str
    state: EntitlementState


class EntitlementMatrixDTO(_Model):
    store_id: str = Field(alias="storeId")
    items: tuple[EntitlementDTO, ...]


class SubscriptionCreateBody(_Model):
    payment_method_token: str = Field(alias="paymentMethodToken", min_length=1, max_length=500)
    plan_ref: str = Field(alias="planRef", min_length=1, max_length=100)


class BillingSubscriptionNotFound(Exception):
    """해지할 구독이 없다.

    🔒 성공으로 접으면 화면은 "해지됨" 을 보여 주고 실제로는 아무 일도 일어나지 않는다.
    """


class BillingAlreadyCancelled(Exception):
    """이미 해지된 구독을 다시 해지하려 했다.

    🔒 성공도 실패도 아닌 **별도 신호**다. 500 이면 사용자는 해지가 안 된 줄 알고,
       200 이면 언제 끊겼는지 알 수 없다.
    """


class SubscriptionDTO(_Model):
    state: BillingState
    billable_stores: int = Field(alias="billableStores")
    decline_reason: str | None = Field(default=None, alias="declineReason")


class PaymentMethodBody(_Model):
    """🔒 **PG 토큰만 받는다** (`23` §2.5). 카드 원문은 서버에 오지 않는다."""

    payment_method_token: str = Field(alias="paymentMethodToken", min_length=1, max_length=500)


class PaymentMethodDTO(_Model):
    """🔒 `state` 를 함께 돌려주되, 이 경로는 **절대 ACTIVE 로 만들지 않는다**.

    결제수단을 등록한 것과 구독이 서는 것은 다른 사건이다. 여기서 활성화하면 카드만
    꽂아도 유료 기능이 열리고, D-day 게이트(D1)가 무의미해진다.
    """

    state: BillingState
    has_payment_method: bool = Field(alias="hasPaymentMethod")
    decline_reason: str | None = Field(default=None, alias="declineReason")


class CurrentSubscriptionDTO(_Model):
    state: BillingState
    billable_stores: int = Field(alias="billableStores")
    plan_ref: str | None = Field(default=None, alias="planRef")
    has_payment_method: bool = Field(alias="hasPaymentMethod")
    next_billing_at: datetime | None = Field(default=None, alias="nextBillingAt")
    """🔒 PG 가 알려준 값만 싣는다 — 모르면 `null` 이다. 서버가 계산하지 않는다."""
    payment_vendor: str = Field(alias="paymentVendor")
    """화면이 어느 결제창 SDK 를 열지 고른다 — `toss` · dev 의 `mock` (토스 연동 2026-09-04)."""
    payment_customer_key: str = Field(alias="paymentCustomerKey")
    """🔒 서버가 파생한 customer key. 결제창은 이 값으로 인증값을 만들고 서버는 같은 값으로
    빌링키를 발급받는다 — 클라이언트가 고르면 남의 테넌트 이름으로 등록하는 길이 생긴다.
    비밀은 아니다(`PaymentSetup` docstring)."""


class StaffPhoneBody(_Model):
    staff_id: str = Field(alias="staffId", min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=40)


class StaffPhoneDTO(_Model):
    """🔒 해시를 **응답에 싣지 않는다** — 같은 사람인지 묻는 데 필요한 것은 사번뿐이다."""

    same_person_candidates: tuple[str, ...] = Field(alias="samePersonCandidates")


class ProvisionalWorkspaceDTO(_Model):
    """🔒 요청 바디가 **없다.** `tenant_id` 를 클라이언트가 고를 수 있으면 남의 테넌트를
    지목할 수 있다 — 서버가 만든 UUID 만이 유일한 출처다."""

    tenant_id: str = Field(alias="tenantId")
    workspace_state: str = Field(alias="workspaceState")
    requires_token_refresh: bool = Field(alias="requiresTokenRefresh")


def _normalize(address: str) -> str:
    """유사 조회 키 — 공백·구분자를 지운다. `0074` `address_normalized` 와 짝이다."""
    return "".join(character for character in address if not character.isspace()).lower()


class PostgresOnboardingService:
    """온보딩 read/write. 🔒 conn factory 가 **둘**인 이유는 모듈 docstring 참조."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        billing_conn_factory: ConnFactory,
        payment_gateway: PaymentGatewayPort,
        map_search: MapSearchPort,
        grace_policy: GracePolicy,
        phone_pepper: str,
    ) -> None:
        self._conn = conn_factory
        self._billing_conn = billing_conn_factory
        self._payments = payment_gateway
        self._map = map_search
        self._grace = grace_policy
        self._pepper = phone_pepper

    # -- 조회 ---------------------------------------------------------------

    @contextmanager
    def _scoped(self, factory: ConnFactory, identity: ProductIdentity) -> Iterator[Any]:
        """tenant GUC 를 걸고 커서를 연다.

        🔒 **정본(`GucTenantScope`)을 경유한다.** 손으로
        `set_config('app.tenant_id', …, false)` 를 쓰면 **세션 범위**라, 커넥션 풀이
        도입되는 순간 다음 요청이 앞 사용자의 테넌트를 물려받는다. 정본이
        `is_local=true`(트랜잭션 로컬)인 이유가 정확히 그것이다.

        이 파일은 API 계층에서 **유일하게** 세션 범위를 쓰던 이상치였다 — 나머지 20여
        라우터가 전부 이 정본을 쓴다. 같은 판정을 두 곳에서 따로 구현하면 한쪽만 고쳐진다.
        """
        scope = GucTenantScope(identity.tenant_id)
        with factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                yield cur

    def _stores(self, cur: Any) -> tuple[StoreDTO, ...]:
        cur.execute(
            # 🔒 별칭을 SQL 에서 준다 — 파이썬 쪽에서 한 번 더 옮기면 매핑이 두 곳이 된다.
            'SELECT id::text AS id, name, address, map_state AS "mapState", '
            'onboarding_state AS "onboardingState", map_place_ref AS "mapPlaceRef", '
            '(map_search_attempted_at IS NOT NULL) AS "mapSearchAttempted" '
            "FROM stores ORDER BY name"
        )
        rows = cur.fetchall()
        # 후보는 한 번에 읽는다 — 매장마다 질의하면 목록 화면이 N+1 이 된다.
        cur.execute(
            'SELECT store_id::text AS store_id, place_ref AS "placeRef", name, address, origin '
            "FROM store_map_candidates ORDER BY store_id, position"
        )
        by_store: dict[str, list[MapCandidateDTO]] = {}
        for candidate in cur.fetchall():
            store_id = candidate.pop("store_id")
            by_store.setdefault(store_id, []).append(MapCandidateDTO(**candidate))
        return tuple(StoreDTO(**row, candidates=tuple(by_store.get(row["id"], ()))) for row in rows)

    def _candidate_place_refs(self, cur: Any, store_id: str) -> set[str]:
        cur.execute("SELECT place_ref FROM store_map_candidates WHERE store_id=%s", (store_id,))
        return {row["place_ref"] for row in cur.fetchall()}

    def _replace_candidates(
        self,
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        candidates: tuple[MapCandidate, ...],
        origin: str,
    ) -> None:
        """후보 목록을 통째로 갈아 끼운다.

        🔒 **누적하지 않는다.** 사용자가 다시 검색했다는 것은 앞 목록이 틀렸다는 뜻이다.
        누적하면 화면에 틀린 후보가 계속 남고, 그중 하나를 고르면 그게 확정된다.
        """
        cur.execute("DELETE FROM store_map_candidates WHERE store_id=%s", (store_id,))
        for position, candidate in enumerate(candidates):
            cur.execute(
                "INSERT INTO store_map_candidates"
                "(id, tenant_id, store_id, place_ref, name, address, latitude, longitude, "
                "origin, position) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    str(uuid4()),
                    tenant_id,
                    store_id,
                    candidate.place_ref,
                    candidate.name,
                    candidate.address,
                    candidate.latitude,
                    candidate.longitude,
                    origin,
                    position,
                ),
            )

    def _billing(self, identity: ProductIdentity) -> BillingDTO:
        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT state, billable_stores FROM billing_subscriptions WHERE tenant_id=%s",
                (identity.tenant_id,),
            )
            row = cur.fetchone()
        # 구독 행이 없으면 **미결제**다. 없음을 열림으로 읽으면 게이트가 무의미해진다.
        if row is None:
            return BillingDTO(state=BillingState.PENDING, billableStores=0)
        return BillingDTO(state=row["state"], billableStores=row["billable_stores"])

    def _signed_up_at(self, identity: ProductIdentity) -> datetime:
        with self._scoped(self._conn, identity) as cur:
            cur.execute("SELECT created_at FROM tenants WHERE id=%s", (identity.tenant_id,))
            row = cur.fetchone()
        if row is None or row["created_at"] is None:
            raise PermissionDenied("tenant is not visible in this scope")
        moment: datetime = row["created_at"]
        # 🔒 naive 면 grace_period 가 거부한다 — 여기서 UTC 로 못박아 그 계약을 만족시킨다.
        return moment if moment.tzinfo else moment.replace(tzinfo=UTC)

    def status(self, identity: ProductIdentity, *, now: datetime) -> OnboardingStatusDTO:
        signed_up = self._signed_up_at(identity)
        billing = self._billing(identity)
        with self._scoped(self._conn, identity) as cur:
            stores = self._stores(cur)

        remaining = days_remaining(now, signed_up, self._grace)
        # `23` [L4] lazy 평가 — 클라이언트 시계를 믿지 않는다.
        if billing.state is BillingState.ACTIVE:
            workspace = "ONBOARDING_ACTIVE"
        elif remaining <= 0:
            workspace = "PAYMENT_REQUIRED"
        else:
            workspace = "WORKSPACE_TRIAL"

        return OnboardingStatusDTO(
            workspaceState=workspace,
            # 🔒 절대시각으로만 내려준다 — 클라이언트가 세면 기기 시계로 유예가 늘어난다.
            ddayAt=datetime.combine(dday(signed_up, self._grace), time.min, tzinfo=KST),
            daysRemaining=remaining,
            billing=billing,
            stores=stores,
        )

    def list_stores(self, identity: ProductIdentity) -> StoreListDTO:
        with self._scoped(self._conn, identity) as cur:
            return StoreListDTO(items=self._stores(cur))

    def entitlements(self, identity: ProductIdentity, *, store_id: str) -> EntitlementMatrixDTO:
        billing = self._billing(identity)
        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT tenant_id::text AS tenant_id, onboarding_state FROM stores WHERE id=%s",
                (store_id,),
            )
            row = cur.fetchone()
        # RLS 가 이미 남의 매장을 감췄다. 없음을 "열림"으로 읽지 않고 경계 위반으로 본다.
        if row is None:
            raise CrossTenantAccess("store is not visible in this tenant")

        matrix = entitlements_for(
            tenant_id=identity.tenant_id,
            store_tenant_id=row["tenant_id"],
            store_onboarding_state=row["onboarding_state"],
            billing_state=billing.state,
            role=_account_role(identity),
        )
        return EntitlementMatrixDTO(
            storeId=store_id,
            items=tuple(EntitlementDTO(feature=item.feature, state=item.state) for item in matrix),
        )

    # -- 쓰기 ---------------------------------------------------------------

    def create_store(self, identity: ProductIdentity, body: StoreCreateBody) -> StoreCreateDTO:
        if _account_role(identity) is not AccountRole.ADMIN:
            raise PermissionDenied("only an account admin registers stores")

        normalized = _normalize(body.address)
        store_id = str(uuid4())
        with self._scoped(self._conn, identity) as cur:
            similar = self._similar(cur, normalized)
            cur.execute(
                "INSERT INTO stores(id, tenant_id, name, address, address_normalized, "
                "map_state, onboarding_state) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (
                    store_id,
                    identity.tenant_id,
                    body.name,
                    body.address,
                    normalized,
                    MapState.PENDING,
                    StoreOnboardingState.DRAFT,
                ),
            )
            self._record_event(
                cur,
                identity=identity,
                store_id=store_id,
                event_type="registration",
                from_state=None,
                to_state=StoreOnboardingState.DRAFT,
            )

        # 🔒 지도 검색은 **응답을 막지 않는다** (`31` §2.2). 여기서 부르면 지도 API 지연이
        #    곧 가입 화면의 지연이 된다. 예약은 라우터가 한다 — 서비스가 프레임워크의
        #    스케줄러를 알면 계층이 뒤집힌다.
        with self._scoped(self._conn, identity) as cur:
            store = self._store_by_id(cur, store_id)
        # 🔒 `confirmed_distinct` 면 후보를 **되풀이하지 않는다** — 이미 답한 질문이다.
        return StoreCreateDTO(store=store, similar=() if body.confirmed_distinct else similar)

    def run_map_suggestion(self, identity: ProductIdentity, *, store_id: str) -> None:
        """`31` §2.1 M0 — 자동 지도 제시. **응답 밖에서** 실행된다(`31` §2.2).

        🔒 **실패해도 등록을 되돌리지 않는다.** 지도는 등록의 전제가 아니라 다음 단계다.
        예외를 올리면 지도 API 장애가 곧 **가입 중단**이 된다. 실패하면 매장은
        `MATCH_PENDING` 으로 남고 사용자가 `map-search` 로 직접 찾을 수 있다.

        🔒 **시도 스탬프는 무슨 일이 있어도 찍는다.** 안 찍으면 실패가 곧 무한 폴링이
        되고, 화면은 오지 않을 결과를 계속 기다린다.

        🔒 **입력을 DB 에서 다시 읽는다.** 호출자가 상호·주소를 들고 오지 않으므로
        재시도가 그대로 성립한다. 그리고 이미 확정된 매장은 도메인 전이표가 막는다
        (`(CONFIRMED, SUGGEST)` 는 표에 없다) — 늦게 도착한 배경 작업이 사용자의 확정을
        덮어쓰지 못한다.
        """
        try:
            with self._scoped(self._conn, identity) as cur:
                cur.execute("SELECT name, address FROM stores WHERE id=%s", (store_id,))
                row = cur.fetchone()
            if row is None:
                raise CrossTenantAccess("store is not visible in this tenant")

            found = self._map.search(query=row["address"])
            origin = "AUTO_ADDRESS"
            if not found:
                found = self._map.search(query=row["name"])
                origin = "AUTO_NAME"
            if found:
                self._apply_map_event(
                    identity,
                    store_id=store_id,
                    event=MapEvent.SUGGEST,
                    candidates=found,
                    origin=origin,
                    place_ref=None,
                )
        except Exception:
            _log.warning("automatic map suggestion failed for store %s", store_id, exc_info=True)
        finally:
            self._stamp_map_search_attempt(identity, store_id=store_id)

    def _stamp_map_search_attempt(self, identity: ProductIdentity, *, store_id: str) -> None:
        """시도 종료 기록. 🔒 **덮어쓰지 않는다** — 첫 시도 시각이 폴링 종료의 근거다."""
        try:
            with self._scoped(self._conn, identity) as cur:
                cur.execute(
                    "UPDATE stores SET map_search_attempted_at=now() "
                    "WHERE id=%s AND map_search_attempted_at IS NULL",
                    (store_id,),
                )
        except Exception:
            # 스탬프 실패는 폴링이 길어질 뿐 데이터를 해치지 않는다 — 등록을 깨지 않는다.
            _log.warning("could not stamp map search attempt for %s", store_id, exc_info=True)

    def _similar(self, cur: Any, normalized: str) -> tuple[SimilarStoreDTO, ...]:
        """같은 tenant 안의 유사 매장. 범위가 tenant 인 것은 RLS 의 귀결이다(`23` §2.3.1).

        계정을 가로지르는 중복은 여기서 보이지 않는다 — 그건 직원 전화 해시가 담당한다 [D4].
        """
        cur.execute(
            "SELECT id::text AS id, name, address FROM stores "
            "WHERE address_normalized = %s ORDER BY name LIMIT 10",
            (normalized,),
        )
        return tuple(
            SimilarStoreDTO(
                id=row["id"], name=row["name"], address=row["address"], reason="same_address"
            )
            for row in cur.fetchall()
        )

    def _apply_map_event(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        event: MapEvent,
        candidates: tuple[MapCandidate, ...] | None,
        origin: str,
        place_ref: str | None,
    ) -> StoreDTO:
        """지도 상태 전이 한 곳. 🔒 라우터마다 `if state == …` 를 적지 않는다(`24` §4)."""
        if _account_role(identity) is not AccountRole.ADMIN:
            raise PermissionDenied("only an account admin edits store location")

        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT name, address, map_state, onboarding_state FROM stores WHERE id=%s "
                "FOR UPDATE",
                (store_id,),
            )
            row = cur.fetchone()
            # RLS 가 이미 남의 매장을 감췄다. 없음을 "열림"으로 읽지 않는다.
            if row is None:
                raise CrossTenantAccess("store is not visible in this tenant")

            target = transition_map(MapState(row["map_state"]), event)

            if candidates is not None:
                self._replace_candidates(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    candidates=candidates,
                    origin=origin,
                )
            if place_ref is not None:
                # 🔒 **사용자가 본 후보 중에서만** 확정할 수 있다. 임의 좌표를 받으면
                #    제시된 적 없는 위치가 매장에 박히고, 그건 ADR-05(자동 확정 금지)를
                #    사용자 입력으로 우회하는 것과 같다.
                if place_ref not in self._candidate_place_refs(cur, store_id):
                    raise InvalidValue("place_ref is not among the presented candidates")
                cur.execute(
                    "UPDATE stores SET map_state=%s, map_place_ref=%s WHERE id=%s",
                    (target, place_ref, store_id),
                )
            else:
                cur.execute("UPDATE stores SET map_state=%s WHERE id=%s", (target, store_id))

            self._record_event(
                cur,
                identity=identity,
                store_id=store_id,
                event_type="map",
                from_state=row["map_state"],
                to_state=target,
            )
            return self._store_by_id(cur, store_id)

    @staticmethod
    def _record_event(
        cur: Any,
        *,
        identity: ProductIdentity,
        store_id: str,
        event_type: str,
        from_state: str | None,
        to_state: str,
    ) -> None:
        """지나온 자리를 남긴다 (PLAN_54 C4 Phase 7).

        🔒 **호출자의 커서를 받는다 — 새로 열지 않는다.** 상태 변경과 **같은 트랜잭션**
        이어야 한다. 커밋 뒤에 쓰면 그 사이에 죽었을 때 *"상태는 바뀌었는데 이력이 없는"*
        매장이 남고, 그 순간부터 이력은 조용히 거짓 증거가 된다. 거부된 전이가 이력을
        남기지 않는 것도 같은 이유로 공짜다 — 예외가 트랜잭션을 되돌린다.
        """

        cur.execute(
            "INSERT INTO store_onboarding_events"
            "(event_id, tenant_id, store_id, event_type, from_state, to_state, actor_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                identity.tenant_id,
                store_id,
                event_type,
                from_state,
                to_state,
                identity.actor_id,
            ),
        )

    def list_store_history(
        self, identity: ProductIdentity
    ) -> dict[str, tuple[StoreHistoryEntryDTO, ...]]:
        """테넌트에서 보이는 매장들의 이력 — **매장 id 로 묶어서** 한 번에.

        🔒 매장마다 한 번씩 부르게 하면 12개 매장 화면이 12요청이 된다. 화면 하나가 쓰는
           데이터는 한 번에 준다.
        """

        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT store_id::text AS store_id, event_type, from_state, to_state, "
                "occurred_at FROM store_onboarding_events ORDER BY occurred_at, event_id"
            )
            grouped: dict[str, list[StoreHistoryEntryDTO]] = {}
            for row in cur.fetchall():
                grouped.setdefault(row["store_id"], []).append(
                    StoreHistoryEntryDTO(
                        eventType=row["event_type"],
                        fromState=row["from_state"],
                        toState=row["to_state"],
                        occurredAt=row["occurred_at"],
                    )
                )
        return {store_id: tuple(entries) for store_id, entries in grouped.items()}

    def _store_by_id(self, cur: Any, store_id: str) -> StoreDTO:
        cur.execute(
            'SELECT id::text AS id, name, address, map_state AS "mapState", '
            'onboarding_state AS "onboardingState", map_place_ref AS "mapPlaceRef", '
            '(map_search_attempted_at IS NOT NULL) AS "mapSearchAttempted" '
            "FROM stores WHERE id=%s",
            (store_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise CrossTenantAccess("store is not visible in this tenant")
        cur.execute(
            'SELECT place_ref AS "placeRef", name, address, origin FROM store_map_candidates '
            "WHERE store_id=%s ORDER BY position",
            (store_id,),
        )
        return StoreDTO(**row, candidates=tuple(MapCandidateDTO(**c) for c in cur.fetchall()))

    def search_map(self, identity: ProductIdentity, *, store_id: str, query: str) -> StoreDTO:
        """지도 오버레이 직접 검색 — 결과를 **후보로 승격**한다 (`31` §3 규칙 7).

        🔒 확정이 아니다. 사용자가 고른 결과도 후보로 올라와 확인 단계(D8)로 **복귀**한다.
        """
        found = self._map.search(query=query)
        return self._apply_map_event(
            identity,
            store_id=store_id,
            event=MapEvent.SUGGEST,
            candidates=found,
            origin="USER_SEARCH",
            place_ref=None,
        )

    def confirm_map(self, identity: ProductIdentity, *, store_id: str, place_ref: str) -> StoreDTO:
        """사용자 확정. 🔒 `MATCH_SUGGESTED` 에서만 가능하다 — 본 적 없는 후보는 못 고른다."""
        return self._apply_map_event(
            identity,
            store_id=store_id,
            event=MapEvent.CONFIRM,
            candidates=None,
            origin="USER_SEARCH",
            place_ref=place_ref,
        )

    def commit_store(self, identity: ProductIdentity, *, store_id: str) -> StoreDTO:
        """등록 확정. 🔒 **결제 활성 전제** [D1] — 여기가 유일한 확정 문이다."""
        if _account_role(identity) is not AccountRole.ADMIN:
            raise PermissionDenied("only an account admin commits a store")
        if self._billing(identity).state is not BillingState.ACTIVE:
            raise IllegalTransition("payment_required")

        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT name, address, map_state, onboarding_state FROM stores WHERE id=%s "
                "FOR UPDATE",
                (store_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise CrossTenantAccess("store is not visible in this tenant")
            if row["map_state"] != MapState.CONFIRMED:
                # 지도 확정 전 커밋은 사용자가 고른 적 없는 좌표를 확정하는 것이다.
                raise IllegalTransition("map_not_confirmed")

            target = transition_store(
                StoreOnboardingState(row["onboarding_state"]), StoreEvent.CONFIRM
            )
            cur.execute("UPDATE stores SET onboarding_state=%s WHERE id=%s", (target, store_id))
            self._record_event(
                cur,
                identity=identity,
                store_id=store_id,
                event_type="registration",
                from_state=row["onboarding_state"],
                to_state=target,
            )
            billable = self._billable_count(cur)
            committed = self._store_by_id(cur, store_id)

        # 🔒 **추가 매장 등록은 구독 변경을 동반한다** (`42` §4). 여기서 갱신하지 않으면
        #    두 번째 매장부터는 과금 대상 수가 영원히 늘지 않는다 — 무료로 쓰이는 매장이
        #    생기고, 그 사실은 청구서에서만 드러난다(그것도 안 늘어난 채로).
        self._sync_billable_stores(identity, billable)
        return committed

    def _billable_count(self, cur: Any) -> int:
        """과금 대상 매장 수 (`23` §2.5 *"확정된 매장 수"*).

        🔒 **`count(*)` 이 아니다.** 전부 세면 아직 등록 중인 초안까지 청구된다 —
        주소만 적어보고 그만둔 매장에 요금이 붙는다.

        🔒 확정의 기준은 둘이다: 이미 등록이 끝난 매장(`STORE_ACTIVE`)과, 사용자가 지도
        위치까지 고른 매장(`MATCH_CONFIRMED`). 결제는 commit **앞**에 오므로(`31` §2.1)
        결제 시점에 ACTIVE 인 매장은 아직 없다 — 지도 확정이 "이 매장을 등록하겠다"는
        사용자의 확정 표시다.
        """
        cur.execute(
            "SELECT count(*) AS total FROM stores WHERE onboarding_state=%s OR map_state=%s",
            (StoreOnboardingState.ACTIVE, MapState.CONFIRMED),
        )
        return int(cur.fetchone()["total"])

    def _sync_billable_stores(self, identity: ProductIdentity, billable: int) -> None:
        """🔒 **`state` 를 건드리지 않는다.** 과금 대상 수를 고치는 일이 구독을 활성화하거나
        해지하면 안 된다 — 매장 하나 추가가 결제 게이트를 통과하는 문이 된다."""
        with self._billing_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE billing_subscriptions SET billable_stores=%s, updated_at=now() "
                "WHERE tenant_id=%s",
                (billable, identity.tenant_id),
            )

    def create_subscription(
        self, identity: ProductIdentity, body: SubscriptionCreateBody
    ) -> SubscriptionDTO:
        if _account_role(identity) is not AccountRole.ADMIN:
            raise PermissionDenied("only an account admin registers payment")

        registration = self._payments.register(
            tenant_id=identity.tenant_id,
            payment_method_token=body.payment_method_token,
            plan_ref=body.plan_ref,
        )
        # 과금 단위 = 매장. 청구 주체 = tenant (`23` §2.5).
        with self._scoped(self._conn, identity) as cur:
            billable = self._billable_count(cur)

        # 🔒 `opens_the_gate` 는 성공 **+ 토큰**을 요구한다. 토큰 없이 활성화하면 다음
        #    청구가 불가능한 유료 구독이 선다.
        state = BillingState.ACTIVE if registration.opens_the_gate else BillingState.DECLINED
        with self._billing_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO billing_subscriptions"
                "(id, tenant_id, state, billable_stores, pg_customer_ref, plan_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id) DO UPDATE SET state=EXCLUDED.state, "
                "billable_stores=EXCLUDED.billable_stores, "
                "pg_customer_ref=COALESCE(EXCLUDED.pg_customer_ref, "
                "billing_subscriptions.pg_customer_ref), "
                "plan_ref=EXCLUDED.plan_ref, updated_at=now()",
                (
                    str(uuid4()),
                    identity.tenant_id,
                    state,
                    billable,
                    registration.customer_ref,
                    body.plan_ref,
                ),
            )
        return SubscriptionDTO(
            state=state,
            billableStores=billable,
            declineReason=registration.decline_reason,
        )

    def current_subscription(self, identity: ProductIdentity) -> CurrentSubscriptionDTO:
        """`23` §2.5 — 현재 구독·플랜·다음 청구일. 🔒 읽기 전용이다.

        결제창을 열기 전에 필요한 것(벤더·customer key)도 여기 싣는다 — 별도 라우트를 열면
        허용목록·베이스라인·생성 타입 등록부를 하나 더 지나야 하고, 결제 패널은 어차피 이
        응답을 읽는다. `setup` 은 벤더를 부르지 않으므로 읽기 전용이라는 약속이 지켜진다.
        """
        setup = self._payments.setup(tenant_id=identity.tenant_id)
        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT state, billable_stores, plan_ref, pg_customer_ref, next_billing_at "
                "FROM billing_subscriptions WHERE tenant_id=%s",
                (identity.tenant_id,),
            )
            row = cur.fetchone()
        # 구독 행이 없으면 **미결제**다. 없음을 열림으로 읽으면 게이트가 무의미해진다.
        if row is None:
            return CurrentSubscriptionDTO(
                state=BillingState.PENDING,
                billableStores=0,
                hasPaymentMethod=False,
                paymentVendor=setup.vendor,
                paymentCustomerKey=setup.customer_key,
            )
        return CurrentSubscriptionDTO(
            state=row["state"],
            billableStores=row["billable_stores"],
            planRef=row["plan_ref"],
            hasPaymentMethod=bool(row["pg_customer_ref"]),
            nextBillingAt=row["next_billing_at"],
            paymentVendor=setup.vendor,
            paymentCustomerKey=setup.customer_key,
        )

    def cancel_subscription(self, identity: ProductIdentity) -> SubscriptionDTO:
        """구독 해지 (PLAN_54 C4 Phase 5).

        🔴 **이 경로가 없어서 `CANCELLED` 는 어떤 방법으로도 만들어지지 않았다.**
           상태기계는 네 상태에서의 `CANCEL` 을 이미 갖고 있었는데(`_BILLING`),
           `transition_billing` 의 infrastructure 호출자가 **0건**이었다.

        🔒 **전이 판정은 도메인이 한다.** 여기서 `state='CANCELLED'` 를 손으로 쓰면
           상태기계가 장식이 되고, 허용되지 않는 전이(예: 이미 해지됨)가 조용히 통과한다.

        🔒 **지우지 않는다** — [P3] 잠금이지 삭제가 아니다. 화면이 *"기록은 그대로 보관돼
           있고 다시 등록하면 이어서 쓸 수 있습니다"* 라고 약속하므로, 구독 행·과금 대상
           수·PG 고객 참조를 그대로 둔다. 지우면 재개가 신규 가입이 된다.
        """

        # 🔒 정산은 **테넌트 단위**다 — 직원이 끊으면 전 매장이 잠긴다.
        if identity.role not in {"owner", "hq_admin"}:
            raise PermissionDenied("구독 해지는 owner 또는 hq_admin 만 할 수 있습니다")

        with self._billing_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT state, billable_stores FROM billing_subscriptions "
                "WHERE tenant_id=%s FOR UPDATE",
                (identity.tenant_id,),
            )
            row = cur.fetchone()
            if row is None:
                # 구독이 없는데 성공하면 화면은 "해지됨" 을 보여 주고 실제로는 아무 일도 없다.
                raise BillingSubscriptionNotFound("해지할 구독이 없습니다")
            current = BillingState(row[0])
            if current is BillingState.CANCELLED:
                # ⚠️ 두 번 누르는 것은 흔하다. 조용히 성공으로 접으면 "방금 해지됐다" 와
                #    "이미 해지돼 있었다" 가 같은 화면이 되고, 언제 끊겼는지 알 수 없다.
                raise BillingAlreadyCancelled("이미 해지된 구독입니다")
            nxt = transition_billing(current, BillingEvent.CANCEL)
            cur.execute(
                "UPDATE billing_subscriptions SET state=%s, updated_at=now() WHERE tenant_id=%s",
                (nxt, identity.tenant_id),
            )
            return SubscriptionDTO(state=nxt, billableStores=int(row[1]))

    def register_payment_method(
        self, identity: ProductIdentity, body: PaymentMethodBody
    ) -> PaymentMethodDTO:
        """결제수단 등록·교체 (`23` §2.5).

        🔒 **활성화하지 않는다.** 카드를 꽂는 것과 구독이 서는 것은 다른 사건이다 —
        여기서 `PAYMENT_ACTIVE` 로 올리면 카드만 등록해도 유료 기능이 열리고 D-day
        게이트(D1)가 무의미해진다. 활성화는 `POST /v1/billing/subscriptions` 하나뿐이다.

        🔒 **기존 상태를 되돌리지도 않는다.** 이미 ACTIVE 인 사용자가 카드를 바꾸면
        구독은 그대로 ACTIVE 다 — 카드 교체가 서비스 중단이 되면 안 된다.
        """
        if _account_role(identity) is not AccountRole.ADMIN:
            raise PermissionDenied("only an account admin registers payment")

        # 🔒 `register` 에 빈 `plan_ref` 를 넘기지 않는다 — 그건 "플랜 없음"이 아니라
        #    **누락된 필드**이고 PG 는 그것을 거절로 판정한다. 계약을 넓혀 전용 연산을 쓴다.
        registration = self._payments.register_method(
            tenant_id=identity.tenant_id,
            payment_method_token=body.payment_method_token,
        )
        if not registration.customer_ref:
            with self._scoped(self._conn, identity) as cur:
                cur.execute(
                    "SELECT state FROM billing_subscriptions WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                row = cur.fetchone()
            return PaymentMethodDTO(
                state=row["state"] if row else BillingState.PENDING,
                hasPaymentMethod=False,
                declineReason=registration.decline_reason,
            )

        with self._billing_conn() as conn, conn.cursor() as cur:
            # 🔒 `state` 는 `EXCLUDED` 로 덮지 않는다 — 기존 상태를 그대로 둔다.
            cur.execute(
                "INSERT INTO billing_subscriptions(id, tenant_id, state, pg_customer_ref) "
                "VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id) DO UPDATE SET "
                "pg_customer_ref=EXCLUDED.pg_customer_ref, updated_at=now() "
                "RETURNING state",
                (
                    str(uuid4()),
                    identity.tenant_id,
                    BillingState.PENDING,
                    registration.customer_ref,
                ),
            )
            state = cur.fetchone()[0]
        return PaymentMethodDTO(state=state, hasPaymentMethod=True)

    def record_staff_phone(self, identity: ProductIdentity, body: StaffPhoneBody) -> StaffPhoneDTO:
        """[D4] 전화 해시를 적고 **같은 사람 후보를 알려준다.** 막지 않는다."""
        if _account_role(identity) is not AccountRole.ADMIN:
            raise PermissionDenied("only an account admin edits staff records")

        digest = hash_phone(body.phone, pepper=self._pepper)
        with self._scoped(self._conn, identity) as cur:
            cur.execute("UPDATE staff SET phone_hash=%s WHERE staff_id=%s", (digest, body.staff_id))
            if cur.rowcount == 0:
                raise CrossTenantAccess("staff is not visible in this tenant")
            cur.execute(
                "SELECT staff_id FROM staff WHERE phone_hash=%s AND staff_id<>%s ORDER BY staff_id",
                (digest, body.staff_id),
            )
            others = tuple(row["staff_id"] for row in cur.fetchall())
        return StaffPhoneDTO(samePersonCandidates=others)


class AlreadyProvisioned(Exception):
    """다른 요청이 같은 사용자를 먼저 프로비저닝했다 — 우리 트랜잭션은 되돌려야 한다."""


_PROVISIONED_ROLE = "owner"
"""가입해서 자기 워크스페이스를 만든 사람은 그 계정의 ADMIN 이다 (`32` §3).

🔒 여기를 `staff` 로 두면 가입자가 자기 매장을 등록하지 못한다(`create_store` 는 ADMIN
전용). 반대로 `hq_admin` 을 주면 아직 존재하지도 않는 본사 권한을 선분양하는 것이 된다.
"""


class PostgresWorkspaceProvisioningService:
    """가입 직후 TRIAL 워크스페이스 생성 (`23` §2.1 · [L3] · PLAN_49 M1.1).

    🔒 **서비스 롤 커넥션이 필요하다.** `tenants` 는 `FORCE ROW LEVEL SECURITY` 이고
    정책이 `id = app.tenant_id` 라, app 롤로는 "아직 없는 테넌트"를 만들 수도, "이 사용자가
    어느 테넌트인지" 물을 수도 없다 — GUC 에 넣을 값이 바로 그 답이기 때문이다.

    🔒 **멱등하다.** OAuth 콜백이 두 번 뛰거나 사용자가 새로고침하면 그대로 다시 온다.
    두 번째 호출이 두 번째 테넌트를 만들면 한 사람이 워크스페이스 둘을 갖고, 과금이
    매장 단위라 **결제 화면에서야 발견된다.**
    """

    def __init__(self, conn_factory: ConnFactory, *, auth_directory: AuthDirectoryPort) -> None:
        self._conn = conn_factory
        self._directory = auth_directory

    def _existing_tenant(self, actor_id: str) -> str | None:
        with self._conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT tenant_id::text AS tenant_id FROM users WHERE id=%s", (actor_id,))
            row = cur.fetchone()
        return None if row is None else str(row["tenant_id"])

    @staticmethod
    def _grant_membership(cur: Any, *, actor_id: str, tenant_id: str) -> None:
        """워크스페이스 주인에게 **테넌트 전역 멤버십**을 준다.

        🔴 이 행을 만드는 코드가 레포에 **없었다**(2026-08-17 발견). `src/` 는
        `tenant_memberships` 를 16곳에서 읽는데 쓰는 곳이 0곳이었고, 유일한 writer 가
        배포 이미지에 없는 `scripts/seed/seed_local_dev.py` 였다. 그래서 실제로 가입한 사용자는
        인가 근거가 없는 채로 남고, 그 행을 읽는 경로가 전부 **403** 이 됐다 — 설정·동의·
        구성원·근태·스케줄·브리핑. 소비자 쪽 테스트들이 이 행을 손으로 심고 시작해서
        양쪽 다 초록인 채 **이음매만 무검증**이었다.

        🔒 **`store_id` 는 NULL 이다.** 가입 시점에는 매장이 하나도 없다.
        `authz.active_membership_store_ids` 가 NULL 행을 *"멤버십 존재로는 인정하되 store
        목록에서는 제외"* 하도록 이미 설계돼 있으므로, 이 행은 문을 열어 주되 아직 없는
        매장에 대한 접근을 넓히지 않는다.

        🔒 **`ON CONFLICT` 를 쓰지 않는다.** `UNIQUE (tenant_id, user_id, brand_id, store_id)`
        는 여기서 무력하다 — PostgreSQL 은 NULL 을 서로 다른 값으로 보므로 `brand_id`·
        `store_id` 가 둘 다 NULL 인 행은 제약을 통과해 몇 개든 쌓인다. 중복 방어는 제약이
        아니라 이 `WHERE NOT EXISTS` 가 한다.
        """
        cur.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "SELECT %s, %s, %s, NULL, %s, 'active' WHERE NOT EXISTS ("
            "  SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s AND role=%s"
            ")",
            (
                str(uuid4()),
                tenant_id,
                actor_id,
                _PROVISIONED_ROLE,
                tenant_id,
                actor_id,
                _PROVISIONED_ROLE,
            ),
        )

    def _create(self, actor_id: str, subject: str) -> str:
        tenant_id = str(uuid4())
        with self._conn() as conn, conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO tenants(id, plan, status) VALUES (%s,%s,%s)",
                    (tenant_id, "TRIAL", "WORKSPACE_TRIAL"),
                )
                cur.execute(
                    "INSERT INTO users(id, tenant_id, role) VALUES (%s,%s,%s) "
                    "ON CONFLICT (id) DO NOTHING",
                    (actor_id, tenant_id, _PROVISIONED_ROLE),
                )
                if cur.rowcount == 0:
                    # 동시 요청이 먼저 꽂았다. 방금 만든 테넌트는 **주인이 없다** —
                    # 커밋하면 아무도 못 보는 고아 행이 남는다. 통째로 되돌린다.
                    raise AlreadyProvisioned(actor_id)
                self._grant_membership(cur, actor_id=actor_id, tenant_id=tenant_id)
            # 🔒 트랜잭션 **안에서** 부른다. 커밋 뒤에 부르고 실패하면 테넌트는 존재하는데
            #    토큰은 영원히 그것을 모르는 계정이 남고, 사용자에게는 401 로만 보인다.
            #    대가는 외부 왕복 동안 트랜잭션이 열려 있다는 것 — 가입 1회성이라 받는다.
            # 🔒 공급자 계정 id 를 넘긴다 — `users.id` 와 같은 값이 아닐 수 있다
            #    (`UserScopeIdentity` docstring · PLAN_63 Phase B).
            self._directory.assign_tenant(
                subject=subject, tenant_id=tenant_id, role=_PROVISIONED_ROLE
            )
        return tenant_id

    def _backfill_membership(self, actor_id: str, tenant_id: str) -> None:
        """이미 워크스페이스가 있는 사용자의 멤버십을 보장한다.

        🔒 생성 경로에만 넣으면 **결함이 있던 동안 가입한 사람은 영영 403** 이다. 그들은
        `_create` 를 다시 타지 않으므로(테넌트가 이미 있다) 여기가 유일한 재진입점이다.
        """
        with self._conn() as conn, conn.transaction(), conn.cursor() as cur:
            self._grant_membership(cur, actor_id=actor_id, tenant_id=tenant_id)

    def provision(self, user: UserScopeIdentity) -> ProvisionalWorkspace:
        existing = self._existing_tenant(user.actor_id)
        if existing is None:
            try:
                return ProvisionalWorkspace(tenant_id=self._create(user.actor_id, user.subject))
            except AlreadyProvisioned:
                existing = self._existing_tenant(user.actor_id)
                if existing is None:
                    raise
        self._backfill_membership(user.actor_id, existing)
        # 🔒 기존 테넌트여도 `requires_token_refresh` 는 True 다. 이 경로는 사용자의
        #    현재 토큰이 tenant 를 담고 있는지 **알지 못한다**(app_metadata 를 읽지 않으므로).
        #    불필요한 갱신은 무해하고, 빠뜨린 갱신은 401 루프다.
        return ProvisionalWorkspace(tenant_id=existing)


def create_onboarding_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresOnboardingService | None,
    user_scope_resolver: UserScopeResolver | None = None,
    provisioning: PostgresWorkspaceProvisioningService | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "onboarding identity verification unavailable"
        )

    def user_scope(request: Request) -> UserScopeIdentity:
        """🔒 **`workspaces/provisional` 전용이다.** 다른 라우트가 이걸 쓰면 tenant scope
        없이 도는 표면이 생긴다 — `test/unit/api/test_user_scope_call_sites.py` 가 막는다.
        """
        if user_scope_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_user_scope_identity(
            request, user_scope_resolver, _log, "onboarding user-scope verification unavailable"
        )

    def configured() -> PostgresOnboardingService:
        if service is None:
            raise HTTPException(status_code=503, detail="onboarding_not_configured")
        return service

    def provisioner() -> PostgresWorkspaceProvisioningService:
        if provisioning is None:
            raise HTTPException(status_code=503, detail="provisioning_not_configured")
        return provisioning

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, (PermissionDenied, CrossTenantAccess)):
            # 🔒 404 와 403 을 가르지 않는다 — 가르면 "그 매장이 존재한다"가 샌다.
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, IllegalTransition):
            raise HTTPException(status_code=409, detail=str(exc) or "illegal_transition") from exc
        if isinstance(exc, InvalidValue):
            raise HTTPException(status_code=422, detail="invalid_onboarding_input") from exc
        raise exc

    @router.post(
        "/v1/onboarding/workspaces/provisional",
        response_model=ProvisionalWorkspaceDTO,
        # 🔒 201 이 아니라 200 이다 — 멱등이라 두 번째 호출은 아무것도 만들지 않는다.
        status_code=status.HTTP_200_OK,
    )
    def provisional_workspace_route(request: Request) -> ProvisionalWorkspaceDTO:
        try:
            workspace = provisioner().provision(user_scope(request))
        except Exception as exc:
            translate(exc)
        return ProvisionalWorkspaceDTO(
            tenantId=workspace.tenant_id,
            workspaceState=workspace.workspace_state,
            requiresTokenRefresh=workspace.requires_token_refresh,
        )

    @router.get("/v1/onboarding/status", response_model=OnboardingStatusDTO)
    def status_route(request: Request) -> OnboardingStatusDTO:
        try:
            return configured().status(identity(request), now=clock())
        except Exception as exc:
            translate(exc)

    @router.get("/v1/onboarding/stores", response_model=StoreListDTO)
    def list_stores_route(request: Request) -> StoreListDTO:
        try:
            return configured().list_stores(identity(request))
        except Exception as exc:
            translate(exc)

    # 🔒 `{store_id}` 앞이 아니라 **정적 경로**다. `/stores/history` 를 `{store_id}` 라우트
    #    뒤에 두면 FastAPI 가 "history" 를 store_id 로 읽어 422 를 준다.
    @router.get("/v1/onboarding/stores/history", response_model=StoreHistoryDTO)
    def store_history_route(request: Request) -> StoreHistoryDTO:
        try:
            return StoreHistoryDTO(items=configured().list_store_history(identity(request)))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/onboarding/stores",
        response_model=StoreCreateDTO,
        # 🔒 200 이다. 유사 매장은 오류가 아니므로 409 를 쓰지 않는다 (`23` §2.3.1).
        status_code=status.HTTP_200_OK,
    )
    def create_store_route(
        request: Request, body: StoreCreateBody, background: BackgroundTasks
    ) -> StoreCreateDTO:
        """🔒 지도 검색 예약은 **여기**서 한다 (`31` §2.2).

        서비스가 `BackgroundTasks` 를 알면 application 이 프레임워크를 향해 의존한다.
        라우터는 이미 프레임워크 계층이므로 스케줄링은 여기가 제자리다.

        ⚠️ 최선 노력이다 — 프로세스가 죽으면 그 예약은 사라지고 매장은
        `MATCH_PENDING` 에 남는다. 그래도 **안전한 실패**다: 사용자는 언제든
        `map-search` 로 직접 찾을 수 있고, 화면은 폴링 상한 뒤 그 경로를 권한다.
        """
        actor = identity(request)
        try:
            created = configured().create_store(actor, body)
        except Exception as exc:
            translate(exc)
        background.add_task(configured().run_map_suggestion, actor, store_id=created.store.id)
        return created

    @router.post("/v1/onboarding/stores/{store_id}/map-search", response_model=StoreDTO)
    def map_search_route(request: Request, store_id: UUID, body: MapSearchBody) -> StoreDTO:
        """지도 오버레이 직접 검색 — 결과는 **후보로 승격**되고 확인 단계로 돌아온다."""
        try:
            return configured().search_map(
                identity(request), store_id=str(store_id), query=body.query
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/onboarding/stores/{store_id}/map-confirm", response_model=StoreDTO)
    def map_confirm_route(request: Request, store_id: UUID, body: MapConfirmBody) -> StoreDTO:
        try:
            return configured().confirm_map(
                identity(request), store_id=str(store_id), place_ref=body.place_ref
            )
        except Exception as exc:
            translate(exc)

    @router.post("/v1/onboarding/stores/{store_id}/commit", response_model=StoreDTO)
    def commit_store_route(request: Request, store_id: UUID) -> StoreDTO:
        try:
            return configured().commit_store(identity(request), store_id=str(store_id))
        except Exception as exc:
            translate(exc)

    @router.get("/v1/me/entitlements", response_model=EntitlementMatrixDTO)
    def entitlements_route(request: Request, storeId: UUID) -> EntitlementMatrixDTO:  # noqa: N803
        try:
            return configured().entitlements(identity(request), store_id=str(storeId))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/billing/subscriptions",
        response_model=SubscriptionDTO,
        status_code=status.HTTP_200_OK,
    )
    def create_subscription_route(
        request: Request, body: SubscriptionCreateBody
    ) -> SubscriptionDTO:
        try:
            return configured().create_subscription(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/billing/subscriptions/cancel",
        response_model=SubscriptionDTO,
        status_code=status.HTTP_200_OK,
    )
    def cancel_subscription_route(request: Request) -> SubscriptionDTO:
        """🔒 본문이 없다 — 해지 대상은 **호출자의 테넌트**이지 요청이 고르는 값이 아니다."""
        try:
            return configured().cancel_subscription(identity(request))
        except Exception as exc:
            translate(exc)

    @router.get("/v1/billing/subscriptions/current", response_model=CurrentSubscriptionDTO)
    def current_subscription_route(request: Request) -> CurrentSubscriptionDTO:
        try:
            return configured().current_subscription(identity(request))
        except Exception as exc:
            translate(exc)

    @router.post(
        "/v1/billing/payment-methods",
        response_model=PaymentMethodDTO,
        status_code=status.HTTP_200_OK,
    )
    def payment_method_route(request: Request, body: PaymentMethodBody) -> PaymentMethodDTO:
        """🔒 등록만 한다 — 활성화는 `POST /v1/billing/subscriptions` 하나뿐이다 [D1]."""
        try:
            return configured().register_payment_method(identity(request), body)
        except Exception as exc:
            translate(exc)

    @router.post("/v1/onboarding/staff-phone", response_model=StaffPhoneDTO)
    def staff_phone_route(request: Request, body: StaffPhoneBody) -> StaffPhoneDTO:
        try:
            return configured().record_staff_phone(identity(request), body)
        except Exception as exc:
            translate(exc)

    return router
