"""온보딩·결제·entitlements HTTP 표면 (PLAN_47 1.4 · `23` §2.1·2.3·2.5 · [D10]).

## 🔒 유사 매장은 409 가 아니라 200 + `similar[]` 다 [D3]

`23` §2.3.1 이 못박았다: *"409를 쓰지 않는다. 유사 매장은 오류가 아니다 — 분점·양수도가
정상 경로이므로 차단하면 정상 고객을 막는다."* 서버는 후보를 **알려주고**, 사용자가
"별도 매장"을 고르면(`confirmedDistinct=true`) 그대로 만든다.

🔒 **후보가 있으면 먼저 묻고 만든다** (PLAN_75 · `31` §2 순서도). 예전에는 만들고 알렸는데,
'같은 매장' 답에도 초안이 남았고 그 초안을 지울 경로가 없었다. 과금 단위가 매장이라 그 초안은
청구 대상이 될 수 있다.

🔒 **차단하지 않는 대신 남긴다** (`32` §7 · PLAN_75 Phase 4). 매장을 만들 때마다 같은
트랜잭션에서 `audit_log` 에 등록자, 상호·주소·업종, 유사 후보 제시 여부, '별도 매장' 응답,
그때 본 후보를 1행 남긴다. 중복 청구 분쟁에서 고객이 무엇을 보고 골랐는지가 그 근거다.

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

import hashlib
import json
import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time
from typing import Any, NoReturn
from uuid import UUID, uuid4, uuid5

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
    PaymentOutcome,
    PaymentRegistration,
)
from src.domain.services.billing_policy import BillingStoreEvent, StoreEventKind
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
from src.infrastructure.billing.key_revocations import (
    BillingKeySchemaNotReady,
    require_key_revocation_schema,
)
from src.infrastructure.billing.policy import PostgresBillingPolicyStore
from src.infrastructure.billing.recurring import PostgresRecurringBillingService
from src.infrastructure.catalog.industry_defaults import JsonIndustryDefaults
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.onboarding")

ConnFactory = Callable[[], Any]


class MembershipClaimConflict(IllegalTransition):
    """Provider claim cannot be selected from the user's current DB grants."""


_ADMIN_ROLES = frozenset({"owner", "hq_admin"})
"""`32` §3 ADMIN — 업장 등록·결제는 여기만 한다."""

# BIL-02 operation vocabulary.  These are infrastructure values for the
# durable operation ledger; the entitlement state remains ``BillingState``.
_SUBSCRIPTION_REGISTER = "SUBSCRIPTION_REGISTER"
_METHOD_REGISTER = "METHOD_REGISTER"
_SUBSCRIPTION_CANCEL = "SUBSCRIPTION_CANCEL"
_OP_PENDING = "PENDING"
_OP_SUCCEEDED = "SUCCEEDED"
_OP_DECLINED = "DECLINED"
_OP_UNKNOWN = "UNKNOWN"
_OP_IDLE = "IDLE"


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
    """🔒 `similar` 가 있으면 **200 이고 `store` 는 null 이다** — 아직 만들지 않았다(PLAN_75).

    "만들고 알려준다"였을 때는 '같은 매장' 답에도 초안이 남았고, 초안을 지울 경로가 없었다.
    사용자가 '별도 매장'으로 답하면 `confirmedDistinct=true` 로 다시 보내고 그때 1개를 만든다.
    후보가 없으면 지금처럼 바로 만든다 — 대다수의 첫 매장은 왕복이 늘지 않는다.
    """

    store: StoreDTO | None = None
    similar: tuple[SimilarStoreDTO, ...] = ()


class StoreListDTO(_Model):
    items: tuple[StoreDTO, ...]


class IndustryOptionDTO(_Model):
    """등록 화면이 고를 수 있는 업종 하나 (P71-F052). `value` 가 `bizType` 으로 돌아온다."""

    value: str
    label: str


class IndustryOptionsDTO(_Model):
    items: tuple[IndustryOptionDTO, ...]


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
    billing_revision: int = Field(default=0, alias="billingRevision", ge=0)
    operation_kind: str | None = Field(default=None, alias="operationKind")
    operation_state: str = Field(default="IDLE", alias="operationState")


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


class BillingChargeDTO(_Model):
    """Customer-safe frozen collection facts; no provider credentials."""

    charge_id: str = Field(alias="chargeId")
    billing_period: str = Field(alias="billingPeriod")
    billing_revision: int = Field(alias="billingRevision", ge=0)
    status: str
    billable_stores: int = Field(alias="billableStores", ge=0)
    amount_minor: int | None = Field(default=None, alias="amountMinor", ge=0)
    currency: str | None = None
    adjustment_required: bool = Field(alias="adjustmentRequired")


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
    billing_revision: int = Field(default=0, alias="billingRevision", ge=0)
    operation_kind: str | None = Field(default=None, alias="operationKind")
    operation_state: str = Field(default="IDLE", alias="operationState")
    pending_charge_count: int = Field(default=0, alias="pendingChargeCount", ge=0)
    adjustment_required_count: int = Field(default=0, alias="adjustmentRequiredCount", ge=0)
    recent_charges: tuple[BillingChargeDTO, ...] = Field(default=(), alias="recentCharges")


def _row_value(row: Any, name: str, position: int) -> Any:
    """Read tuple rows from the service connection and mapping rows from tests."""
    if isinstance(row, Mapping):
        return row[name]
    return row[position]


_BILLING_OPERATION_NAMESPACE = UUID("f0b0f2f5-0d3b-4ee4-9d0f-6dfecb08a1be")


def _operation_id_for(
    tenant_id: str,
    *,
    kind: str,
    payment_method_token: str,
    plan_ref: str | None = None,
    billable_stores: int | None = None,
) -> UUID:
    """Derive a stable server-owned operation id without storing raw PG input."""
    token_digest = hashlib.sha256(payment_method_token.encode("utf-8")).hexdigest()
    subject = "\0".join(
        (
            tenant_id.strip(),
            kind,
            token_digest,
            plan_ref or "",
            str(billable_stores) if billable_stores is not None else "",
        )
    )
    return uuid5(_BILLING_OPERATION_NAMESPACE, subject)


@dataclass(frozen=True)
class _BillingRow:
    subscription_id: str
    state: BillingState
    billable_stores: int
    pg_customer_ref: str | None
    plan_ref: str | None
    revision: int
    operation_id: str | None
    operation_kind: str | None
    operation_state: str
    operation_error: str | None

    @classmethod
    def from_row(cls, row: Any) -> _BillingRow:
        raw_operation_id = _row_value(row, "operation_id", 6)
        return cls(
            subscription_id=str(_row_value(row, "subscription_id", 0)),
            state=BillingState(_row_value(row, "state", 1)),
            billable_stores=int(_row_value(row, "billable_stores", 2)),
            pg_customer_ref=_row_value(row, "pg_customer_ref", 3),
            plan_ref=_row_value(row, "plan_ref", 4),
            revision=int(_row_value(row, "revision", 5)),
            operation_id=str(raw_operation_id) if raw_operation_id is not None else None,
            operation_kind=_row_value(row, "operation_kind", 7),
            operation_state=str(_row_value(row, "operation_state", 8) or _OP_IDLE),
            operation_error=_row_value(row, "operation_error", 9),
        )


@dataclass(frozen=True)
class _OperationIntent:
    tenant_id: str
    subscription_id: str
    operation_id: str
    revision: int
    kind: str
    state_at_intent: BillingState
    customer_ref_at_intent: str | None
    billable_stores_at_intent: int
    plan_ref_at_intent: str | None
    requested_plan_ref: str | None
    deduplicated: bool = False
    terminal_status: str | None = None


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
        # 🔴 받은 업종을 **쓴다** (P71-F052). 선언만 있고 읽는 곳이 없어서, 화면이 보내도
        #    `stores.biz_type` 은 NULL 이었고 업종 기본 구성이 심기지 않았다. 공백뿐인 값은
        #    *고르지 않음* 으로 본다 - 빈 문자열이 저장되면 두 경우가 구별되지 않는다.
        biz_type = (body.biz_type or "").strip() or None
        with self._scoped(self._conn, identity) as cur:
            similar = self._similar(cur, normalized)
            if similar and not body.confirmed_distinct:
                # 🔒 묻기만 하고 만들지 않는다 — '같은 매장'이면 남길 것이 없어야 한다.
                return StoreCreateDTO(store=None, similar=similar)
            cur.execute(
                "INSERT INTO stores(id, tenant_id, name, address, address_normalized, "
                "biz_type, map_state, onboarding_state) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    store_id,
                    identity.tenant_id,
                    body.name,
                    body.address,
                    normalized,
                    biz_type,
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
            self._record_registration_audit(
                cur,
                identity=identity,
                store_id=store_id,
                body=body,
                biz_type=biz_type,
                similar=similar,
            )

        # 🔒 지도 검색은 **응답을 막지 않는다** (`31` §2.2). 여기서 부르면 지도 API 지연이
        #    곧 가입 화면의 지연이 된다. 예약은 라우터가 한다 — 서비스가 프레임워크의
        #    스케줄러를 알면 계층이 뒤집힌다.
        with self._scoped(self._conn, identity) as cur:
            store = self._store_by_id(cur, store_id)
        # 여기 오면 후보가 없었거나 이미 '별도 매장'으로 답했다 — 후보를 되풀이하지 않는다.
        return StoreCreateDTO(store=store, similar=())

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

    @staticmethod
    def _record_registration_audit(
        cur: Any,
        *,
        identity: ProductIdentity,
        store_id: str,
        body: StoreCreateBody,
        biz_type: str | None,
        similar: tuple[SimilarStoreDTO, ...],
    ) -> None:
        """매장 등록의 감사 기록 (`32` §7 · PLAN_75 Phase 4).

        🔒 **'별도 매장' 답과 그때 본 후보를 남긴다.** 유사 매장을 차단하지 않는 대신 남겨야
        중복 청구 분쟁에서 고객이 무엇을 보고 무엇을 골랐는지 재구성할 수 있다. `similar` 는
        만들기 직전에 같은 조건으로 다시 조회한 후보다 — 질문 응답과 이 요청 사이에 매장이
        바뀌지 않았다면 사용자가 본 후보와 같다.

        🔒 **호출자의 커서를 받는다.** 매장 INSERT 와 같은 트랜잭션이어야 "등록은 됐는데 감사
        기록이 없는" 매장이 남지 않는다. 묻기만 한 응답은 매장이 없으므로 여기 오지 않는다
        (사용자 결정 2026-10-31: 매장을 만들 때만 기록한다).
        """
        try:
            actor_uuid: str | None = str(UUID(identity.actor_id))
        except ValueError:
            # 열은 UUID 다. UUID 가 아닌 신원은 열을 비우고 본문의 actor_id 로 남긴다.
            actor_uuid = None
        diff = {
            "actor_id": identity.actor_id,
            "actor_role": identity.role,
            "name": body.name,
            "address": body.address,
            "biz_type": biz_type,
            "similar_presented": bool(similar),
            "confirmed_distinct": body.confirmed_distinct,
            "similar_candidates": [item.model_dump() for item in similar],
        }
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
            "VALUES (%s,%s,%s,'onboarding.store.registered',%s,clock_timestamp(),%s)",
            (
                str(uuid4()),
                identity.tenant_id,
                actor_uuid,
                f"store:{store_id}",
                json.dumps(diff, ensure_ascii=False, sort_keys=True),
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
            # 확정 이력(`store_onboarding_events.occurred_at`)과 같은 트랜잭션 시각이다.
            cur.execute("SELECT now() AS committed_at")
            committed_at = cur.fetchone()["committed_at"]

        # 🔒 **추가 매장 등록은 구독 변경을 동반한다** (`42` §4). 여기서 갱신하지 않으면
        #    두 번째 매장부터는 과금 대상 수가 영원히 늘지 않는다 — 무료로 쓰이는 매장이
        #    생기고, 그 사실은 청구서에서만 드러난다(그것도 안 늘어난 채로).
        self._sync_billable_stores(identity, billable)
        self._record_store_opened(identity, store_id=store_id, effective_at=committed_at)
        return committed

    def _record_store_opened(
        self, identity: ProductIdentity, *, store_id: str, effective_at: datetime
    ) -> None:
        """확정한 매장을 청구 정책의 매장 증감 이벤트(`opened`)로 남긴다 (P71-F057 B3).

        청구 주기 스냅샷은 이 이벤트로 활성 매장 구간을 계산한다. 이 기록이 없으면 확정한
        매장이 운영자 CLI(`record-store-event`)가 따로 입력될 때까지 청구 매장 수에 들어가지
        않는다. 이 기록은 사실(언제 열렸는가)만 남기며 가격·세금·일할 계산은 정하지 않는다.

        ⚠️ 매장 상태 변경과 다른 연결(서비스 롤)에서 쓰므로 한 트랜잭션이 아니다. 이 호출이
        실패하면 매장은 확정된 채 이벤트가 없다. 이벤트 참조는 매장마다 하나로 고정돼 있어서
        운영자 CLI로 같은 사실을 안전하게 다시 입력할 수 있다.
        """
        PostgresBillingPolicyStore(self._billing_conn).ensure_store_opened(
            tenant_id=identity.tenant_id,
            event=BillingStoreEvent(
                store_id,
                StoreEventKind.OPENED,
                effective_at,
                f"store-registration:{store_id}",
            ),
        )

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

    @staticmethod
    def _billing_row(cur: Any, tenant_id: str, *, for_update: bool = False) -> _BillingRow | None:
        query = (
            "SELECT id::text AS subscription_id, state, billable_stores, pg_customer_ref, "
            "plan_ref, revision, operation_id::text AS operation_id, operation_kind, "
            "operation_state, operation_error FROM billing_subscriptions WHERE tenant_id=%s"
        )
        if for_update:
            query += " FOR UPDATE"
        cur.execute(query, (tenant_id,))
        row = cur.fetchone()
        return None if row is None else _BillingRow.from_row(row)

    @staticmethod
    def _operation_row(cur: Any, tenant_id: str, operation_id: str) -> tuple[Any, ...] | None:
        cur.execute(
            "SELECT operation_kind, status, provider_ref, provider_reason, revision, "
            "subscription_id::text, requested_plan_ref "
            "FROM billing_subscription_operations WHERE tenant_id=%s AND operation_id=%s",
            (tenant_id, operation_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        if isinstance(row, Mapping):
            return tuple(
                row[name]
                for name in (
                    "operation_kind",
                    "status",
                    "provider_ref",
                    "provider_reason",
                    "revision",
                    "subscription_id",
                    "requested_plan_ref",
                )
            )
        return tuple(row)

    def _ensure_billing_row(self, cur: Any, tenant_id: str, billable_stores: int) -> _BillingRow:
        """Return the locked subscription row, creating the PENDING baseline once.

        The operation ledger points at this row, so the row is created before the
        operation intent is committed.  This keeps method registration and
        subscription registration on the same durable state surface.
        """
        current = self._billing_row(cur, tenant_id, for_update=True)
        if current is not None:
            return current
        cur.execute(
            "INSERT INTO billing_subscriptions"
            "(id, tenant_id, state, billable_stores, revision, operation_state) "
            "VALUES (%s,%s,%s,%s,0,%s) ON CONFLICT (tenant_id) DO NOTHING",
            (str(uuid4()), tenant_id, BillingState.PENDING, billable_stores, _OP_IDLE),
        )
        current = self._billing_row(cur, tenant_id, for_update=True)
        if current is None:  # pragma: no cover - a violated database invariant
            raise RuntimeError("billing subscription row disappeared during operation start")
        return current

    def _begin_billing_operation(
        self,
        identity: ProductIdentity,
        *,
        kind: str,
        billable_stores: int = 0,
        requested_plan_ref: str | None = None,
        operation_id: UUID | None = None,
        create_if_missing: bool = True,
    ) -> _OperationIntent:
        """Record an operation intent and revision before any provider call.

        The subscription pointer is a fence: a response may update it only when
        both its revision and operation id still match.  A newer operation marks
        the older pending operation UNKNOWN, preserving it for reconciliation.
        """
        requested_id = str(operation_id) if operation_id is not None else None
        with self._billing_conn() as conn, conn.transaction(), conn.cursor() as cur:
            if kind in {_SUBSCRIPTION_REGISTER, _METHOD_REGISTER}:
                require_key_revocation_schema(cur)
            current = self._billing_row(cur, identity.tenant_id, for_update=True)
            if current is None:
                if not create_if_missing:
                    raise BillingSubscriptionNotFound("해지할 구독이 없습니다")
                current = self._ensure_billing_row(cur, identity.tenant_id, billable_stores)

            # A client retry with the same operation id returns the durable
            # outcome and never calls the provider again.
            if requested_id is not None:
                existing = self._operation_row(cur, identity.tenant_id, requested_id)
                if existing is not None:
                    existing_kind, existing_status = str(existing[0]), str(existing[1])
                    if existing_kind != kind:
                        raise IllegalTransition("billing operation kind does not match")
                    return _OperationIntent(
                        tenant_id=identity.tenant_id,
                        subscription_id=str(existing[5]),
                        operation_id=requested_id,
                        revision=int(existing[4]),
                        kind=kind,
                        state_at_intent=current.state,
                        customer_ref_at_intent=current.pg_customer_ref,
                        billable_stores_at_intent=current.billable_stores,
                        plan_ref_at_intent=current.plan_ref,
                        requested_plan_ref=requested_plan_ref,
                        deduplicated=True,
                        terminal_status=existing_status,
                    )

            next_state: BillingState
            if kind == _SUBSCRIPTION_CANCEL:
                if current.state is BillingState.CANCELLED:
                    if not (
                        current.operation_state == _OP_PENDING
                        and current.operation_kind != _SUBSCRIPTION_CANCEL
                    ):
                        raise BillingAlreadyCancelled("이미 해지된 구독입니다")
                    # The subscription is already locked; this new operation
                    # fences a concurrent method registration and reconciles
                    # its possible late provider key.
                    next_state = current.state
                else:
                    next_state = transition_billing(current.state, BillingEvent.CANCEL)
            elif kind == _SUBSCRIPTION_REGISTER:
                # CANCELLED is terminal for the old contract.  An explicit
                # rejoin starts a new PENDING contract at a new revision.
                if current.state is BillingState.CANCELLED:
                    next_state = BillingState.PENDING
                elif current.state is BillingState.DECLINED:
                    next_state = transition_billing(current.state, BillingEvent.RETRY)
                else:
                    next_state = current.state
            elif kind == _METHOD_REGISTER:
                next_state = current.state
            else:  # pragma: no cover - operation kinds are private constants
                raise IllegalTransition("unknown billing operation kind")

            if current.operation_id and current.operation_state == _OP_PENDING:
                # A newer intent fences the old provider response.  Its late
                # success is stored on that operation and revoked exactly once.
                cur.execute(
                    "UPDATE billing_subscription_operations SET status=%s, "
                    "provider_reason=%s, completed_at=now() "
                    "WHERE tenant_id=%s AND operation_id=%s AND status=%s",
                    (
                        _OP_UNKNOWN,
                        "superseded",
                        identity.tenant_id,
                        current.operation_id,
                        _OP_PENDING,
                    ),
                )

            new_operation_id = requested_id or str(uuid4())
            revision = current.revision + 1
            cur.execute(
                "INSERT INTO billing_subscription_operations "
                "(operation_id,tenant_id,subscription_id,revision,operation_kind,status,"
                "requested_plan_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (
                    new_operation_id,
                    identity.tenant_id,
                    current.subscription_id,
                    revision,
                    kind,
                    _OP_PENDING,
                    requested_plan_ref,
                ),
            )
            cur.execute(
                "UPDATE billing_subscriptions SET state=%s, revision=%s, operation_id=%s, "
                "operation_kind=%s, operation_state=%s, operation_error=NULL, updated_at=now() "
                "WHERE tenant_id=%s AND id=%s AND revision=%s",
                (
                    next_state,
                    revision,
                    new_operation_id,
                    kind,
                    _OP_PENDING,
                    identity.tenant_id,
                    current.subscription_id,
                    current.revision,
                ),
            )
            if cur.rowcount != 1:  # pragma: no cover - row lock makes this unreachable
                raise RuntimeError("billing subscription revision changed during operation start")
            return _OperationIntent(
                tenant_id=identity.tenant_id,
                subscription_id=current.subscription_id,
                operation_id=new_operation_id,
                revision=revision,
                kind=kind,
                state_at_intent=next_state,
                customer_ref_at_intent=current.pg_customer_ref,
                billable_stores_at_intent=current.billable_stores,
                plan_ref_at_intent=current.plan_ref,
                requested_plan_ref=requested_plan_ref,
            )

    @staticmethod
    def _subscription_dto(row: _BillingRow) -> SubscriptionDTO:
        return SubscriptionDTO(
            state=row.state,
            billableStores=row.billable_stores,
            declineReason=row.operation_error if row.operation_state == _OP_DECLINED else None,
            billingRevision=row.revision,
            operationKind=row.operation_kind,
            operationState=row.operation_state,
        )

    @staticmethod
    def _payment_method_dto(row: _BillingRow) -> PaymentMethodDTO:
        return PaymentMethodDTO(
            state=row.state,
            hasPaymentMethod=bool(row.pg_customer_ref),
            declineReason=row.operation_error if row.operation_state == _OP_DECLINED else None,
        )

    def _read_billing_row(self, tenant_id: str) -> _BillingRow:
        with self._billing_conn() as conn, conn.cursor() as cur:
            row = self._billing_row(cur, tenant_id)
        if row is None:  # pragma: no cover - callers use this only after intent creation
            raise BillingSubscriptionNotFound("구독이 없습니다")
        return row

    def _revoke_provider_ref(self, tenant_id: str, provider_ref: str) -> None:
        try:
            self._payments.cancel(tenant_id=tenant_id, customer_ref=provider_ref)
        except Exception as exc:  # noqa: BLE001 - unknown provider result is reconciled
            _log.warning("billing late provider ref revoke failed (%s)", type(exc).__name__)

    def _revoke_replaced_key(self, intent: _OperationIntent) -> None:
        """Use the committed target, so a process restart cannot lose the old key."""
        from src.infrastructure.billing.key_revocations import PostgresBillingKeyRevocations

        PostgresBillingKeyRevocations(self._billing_conn, self._payments.cancel).retry(
            intent.tenant_id, intent.operation_id
        )

    def _complete_registration(
        self,
        intent: _OperationIntent,
        registration: PaymentRegistration,
        *,
        billable_stores: int,
        plan_ref: str | None,
    ) -> SubscriptionDTO | PaymentMethodDTO:
        has_provider_key = registration.opens_the_gate
        if has_provider_key:
            terminal = _OP_SUCCEEDED
        elif registration.outcome is PaymentOutcome.DECLINED:
            terminal = _OP_DECLINED
        else:
            # UNAVAILABLE (including a tokenless successful response) is not a
            # card failure.  Keep the entitlement state and mark reconciliation.
            terminal = _OP_UNKNOWN

        decline_reason = registration.decline_reason if terminal == _OP_DECLINED else None
        desired_state = intent.state_at_intent
        if intent.kind == _SUBSCRIPTION_REGISTER:
            if terminal == _OP_SUCCEEDED and desired_state in {
                BillingState.PENDING,
                BillingState.PAST_DUE,
            }:
                desired_state = transition_billing(desired_state, BillingEvent.PAYMENT_SUCCEEDED)
            elif terminal == _OP_DECLINED and desired_state is BillingState.PENDING:
                desired_state = transition_billing(desired_state, BillingEvent.PAYMENT_DECLINED)

        stale_success = False
        replaced_ref: str | None = None
        current: _BillingRow | None = None
        with self._billing_conn() as conn, conn.transaction(), conn.cursor() as cur:
            self._billing_row(cur, intent.tenant_id, for_update=True)
            operation_reason = decline_reason
            if has_provider_key:
                cur.execute(
                    "SELECT 1 FROM billing_subscription_operations WHERE tenant_id=%s "
                    "AND replaced_provider_ref=%s LIMIT 1",
                    (intent.tenant_id, registration.customer_ref),
                )
                if cur.fetchone() is not None:
                    has_provider_key = False
                    terminal = _OP_UNKNOWN
                    desired_state = intent.state_at_intent
                    operation_reason = "key_revocation_conflict"
            cur.execute(
                "UPDATE billing_subscription_operations SET status=%s, provider_ref=%s, "
                "provider_reason=%s, completed_at=now() "
                "WHERE tenant_id=%s AND operation_id=%s AND status=%s",
                (
                    terminal,
                    registration.customer_ref if has_provider_key else None,
                    operation_reason,
                    intent.tenant_id,
                    intent.operation_id,
                    _OP_PENDING,
                ),
            )
            operation_recorded = cur.rowcount == 1
            if not operation_recorded:
                # Duplicate callback/response: a terminal operation is already
                # authoritative.  A superseded UNKNOWN operation can receive a
                # late key once; the helper's CAS suppresses duplicate revoke.
                if has_provider_key:
                    cur.execute(
                        "SELECT status, provider_ref FROM billing_subscription_operations "
                        "WHERE tenant_id=%s AND operation_id=%s",
                        (intent.tenant_id, intent.operation_id),
                    )
                    old = cur.fetchone()
                    if old is not None and str(old[0]) == _OP_UNKNOWN and old[1] is None:
                        cur.execute(
                            "UPDATE billing_subscription_operations SET provider_ref=%s, "
                            "provider_reason=COALESCE(provider_reason,%s) "
                            "WHERE tenant_id=%s AND operation_id=%s AND provider_ref IS NULL",
                            (
                                registration.customer_ref,
                                "late_success",
                                intent.tenant_id,
                                intent.operation_id,
                            ),
                        )
                        stale_success = cur.rowcount == 1
                current = self._billing_row(cur, intent.tenant_id)
            else:
                if has_provider_key:
                    cur.execute(
                        "SELECT pg_customer_ref FROM billing_subscriptions "
                        "WHERE tenant_id=%s AND id=%s",
                        (intent.tenant_id, intent.subscription_id),
                    )
                    before = cur.fetchone()
                    previous_ref = str(before[0]) if before and before[0] else None
                else:
                    previous_ref = None
                if intent.kind == _SUBSCRIPTION_REGISTER:
                    cur.execute(
                        "UPDATE billing_subscriptions SET state=%s, billable_stores=%s, "
                        "pg_customer_ref=CASE WHEN %s THEN %s ELSE pg_customer_ref END, "
                        "plan_ref=CASE WHEN %s THEN %s ELSE plan_ref END, operation_state=%s, "
                        "operation_error=%s, updated_at=now() WHERE tenant_id=%s AND id=%s "
                        "AND revision=%s AND operation_id=%s AND operation_state=%s",
                        (
                            desired_state,
                            billable_stores
                            if terminal == _OP_SUCCEEDED
                            else intent.billable_stores_at_intent,
                            has_provider_key,
                            registration.customer_ref,
                            has_provider_key,
                            plan_ref,
                            terminal,
                            decline_reason,
                            intent.tenant_id,
                            intent.subscription_id,
                            intent.revision,
                            intent.operation_id,
                            _OP_PENDING,
                        ),
                    )
                else:
                    cur.execute(
                        "UPDATE billing_subscriptions SET pg_customer_ref=CASE WHEN %s THEN %s "
                        "ELSE pg_customer_ref END, operation_state=%s, operation_error=%s, "
                        "updated_at=now() WHERE tenant_id=%s AND id=%s AND revision=%s "
                        "AND operation_id=%s AND operation_state=%s",
                        (
                            has_provider_key,
                            registration.customer_ref,
                            terminal,
                            decline_reason,
                            intent.tenant_id,
                            intent.subscription_id,
                            intent.revision,
                            intent.operation_id,
                            _OP_PENDING,
                        ),
                    )
                if cur.rowcount != 1:
                    stale_success = has_provider_key
                elif previous_ref and previous_ref != registration.customer_ref:
                    # The replaced key stays live at the provider unless it is revoked.
                    replaced_ref = previous_ref
                    cur.execute(
                        "UPDATE billing_subscription_operations SET replaced_provider_ref=%s,"
                        "replaced_key_revoke_status='PENDING',replaced_key_retry_at=now() "
                        "WHERE tenant_id=%s AND operation_id=%s",
                        (replaced_ref, intent.tenant_id, intent.operation_id),
                    )
                current = self._billing_row(cur, intent.tenant_id)

        if stale_success and registration.customer_ref:
            # The provider ref was set in the completion transaction itself.
            # A duplicate response sees that non-NULL ref and cannot enter this
            # branch, so the revoke has one local caller as well as one durable
            # provider reference.
            self._revoke_provider_ref(intent.tenant_id, registration.customer_ref)
        if replaced_ref:
            self._revoke_replaced_key(intent)
        if current is None:  # pragma: no cover - database invariant
            current = self._read_billing_row(intent.tenant_id)
        if intent.kind == _METHOD_REGISTER:
            return self._payment_method_dto(current)
        return self._subscription_dto(current)

    def _complete_cancel(
        self, intent: _OperationIntent, provider_succeeded: bool
    ) -> SubscriptionDTO:
        terminal = _OP_SUCCEEDED if provider_succeeded else _OP_UNKNOWN
        with self._billing_conn() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE billing_subscription_operations SET status=%s, provider_reason=%s, "
                "completed_at=now() WHERE tenant_id=%s AND operation_id=%s AND status=%s",
                (
                    terminal,
                    None if provider_succeeded else "provider_unknown",
                    intent.tenant_id,
                    intent.operation_id,
                    _OP_PENDING,
                ),
            )
            if cur.rowcount:
                cur.execute(
                    "UPDATE billing_subscriptions SET operation_state=%s, operation_error=%s, "
                    "updated_at=now() WHERE tenant_id=%s AND id=%s AND revision=%s "
                    "AND operation_id=%s AND operation_state=%s",
                    (
                        terminal,
                        None if provider_succeeded else "provider_unknown",
                        intent.tenant_id,
                        intent.subscription_id,
                        intent.revision,
                        intent.operation_id,
                        _OP_PENDING,
                    ),
                )
            current = self._billing_row(cur, intent.tenant_id)
        if current is None:  # pragma: no cover - database invariant
            current = self._read_billing_row(intent.tenant_id)
        return self._subscription_dto(current)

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

        # The billable count is an input to the durable intent.  The external
        # provider is deliberately called only after that intent commits.
        with self._scoped(self._conn, identity) as cur:
            billable = self._billable_count(cur)
        intent = self._begin_billing_operation(
            identity,
            kind=_SUBSCRIPTION_REGISTER,
            billable_stores=billable,
            requested_plan_ref=body.plan_ref,
            operation_id=_operation_id_for(
                identity.tenant_id,
                kind=_SUBSCRIPTION_REGISTER,
                payment_method_token=body.payment_method_token,
                plan_ref=body.plan_ref,
                billable_stores=billable,
            ),
        )
        if intent.deduplicated:
            return self._subscription_dto(self._read_billing_row(identity.tenant_id))
        try:
            registration = self._payments.register(
                tenant_id=identity.tenant_id,
                payment_method_token=body.payment_method_token,
                plan_ref=body.plan_ref,
            )
        except Exception as exc:  # noqa: BLE001 - provider timeout is UNKNOWN
            _log.warning("billing subscription registration failed (%s)", type(exc).__name__)
            registration = PaymentRegistration(outcome=PaymentOutcome.UNAVAILABLE)
        result = self._complete_registration(
            intent,
            registration,
            billable_stores=billable,
            plan_ref=body.plan_ref,
        )
        return (
            result
            if isinstance(result, SubscriptionDTO)
            else self._subscription_dto(self._read_billing_row(identity.tenant_id))
        )

    def current_subscription(self, identity: ProductIdentity) -> CurrentSubscriptionDTO:
        """`23` §2.5 — 현재 구독·플랜·다음 청구일. 🔒 읽기 전용이다.

        결제창을 열기 전에 필요한 것(벤더·customer key)도 여기 싣는다 — 별도 라우트를 열면
        허용목록·베이스라인·생성 타입 등록부를 하나 더 지나야 하고, 결제 패널은 어차피 이
        응답을 읽는다. `setup` 은 벤더를 부르지 않으므로 읽기 전용이라는 약속이 지켜진다.
        """
        setup = self._payments.setup(tenant_id=identity.tenant_id)
        charges: tuple[BillingChargeDTO, ...] = ()
        pending_count = adjustment_count = 0
        with self._scoped(self._conn, identity) as cur:
            cur.execute(
                "SELECT state, billable_stores, plan_ref, pg_customer_ref, next_billing_at, "
                "revision, operation_kind, operation_state "
                "FROM billing_subscriptions WHERE tenant_id=%s",
                (identity.tenant_id,),
            )
            row = cur.fetchone()
            if row is not None and identity.role in _ADMIN_ROLES:
                # Count unresolved work independently of the bounded history.
                cur.execute(
                    "SELECT count(*) FILTER (WHERE status IN ('PENDING','UNKNOWN')) AS pending,"
                    "count(*) FILTER (WHERE adjustment_required OR "
                    "provider_reason='late_success_subscription_changed') AS adjustments "
                    "FROM billing_charges WHERE tenant_id=%s",
                    (identity.tenant_id,),
                )
                counts = cur.fetchone()
                pending_count, adjustment_count = int(counts["pending"]), int(counts["adjustments"])
                cur.execute(
                    "SELECT c.charge_id::text AS charge_id,c.billing_period,c.billing_revision,"
                    "c.status,c.billable_stores,a.amount_minor,a.currency,"
                    "(c.adjustment_required OR COALESCE(c.provider_reason="
                    "'late_success_subscription_changed',false)) AS adjustment_required "
                    "FROM billing_charges c LEFT JOIN billing_collection_authorizations a "
                    "USING(tenant_id,billing_period,billing_revision) "
                    "WHERE c.tenant_id=%s ORDER BY c.created_at DESC,c.charge_id DESC LIMIT 12",
                    (identity.tenant_id,),
                )
                charges = tuple(BillingChargeDTO(**charge) for charge in cur.fetchall())
        # 구독 행이 없으면 **미결제**다. 없음을 열림으로 읽으면 게이트가 무의미해진다.
        if row is None:
            return CurrentSubscriptionDTO(
                state=BillingState.PENDING,
                billableStores=0,
                hasPaymentMethod=False,
                paymentVendor=setup.vendor,
                paymentCustomerKey=setup.customer_key,
            )
        next_billing_at = row["next_billing_at"]
        if (
            next_billing_at is None
            and identity.role in _ADMIN_ROLES
            and str(row["state"]) == BillingState.ACTIVE.value
        ):
            next_billing_at = self._scheduled_collection_due_at(
                identity.tenant_id, int(row["revision"])
            )
        return CurrentSubscriptionDTO(
            state=row["state"],
            billableStores=row["billable_stores"],
            planRef=row["plan_ref"],
            hasPaymentMethod=bool(row["pg_customer_ref"]),
            nextBillingAt=next_billing_at,
            paymentVendor=setup.vendor,
            paymentCustomerKey=setup.customer_key,
            billingRevision=row["revision"],
            operationKind=row["operation_kind"],
            operationState=row["operation_state"],
            pendingChargeCount=pending_count,
            adjustmentRequiredCount=adjustment_count,
            recentCharges=charges,
        )

    def _scheduled_collection_due_at(self, tenant_id: str, revision: int) -> datetime | None:
        """다음 청구 예정일. 🔒 PM/FIN이 승인한 수금 승인의 만기에서만 나온다.

        아직 수금이 끝나지 않은 승인 중 지금 계약(구독 revision)으로 실제 전송될 수 있는
        가장 이른 만기를 돌려준다. 전송 직전 확인과 같은 판정
        (`_only_finished_method_replacements`)을 쓰므로, 카드만 바뀐 경우에는 날짜가 남고
        계약이 바뀐 경우에는 지워진다. 승인이 없으면 `None`이다. 날짜를 추정하거나 주기 규칙으로
        계산하지 않는다.
        """
        with self._billing_conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT a.billing_revision, a.due_at FROM billing_collection_authorizations a "
                "LEFT JOIN billing_charges c USING (tenant_id, billing_period, billing_revision) "
                "WHERE a.tenant_id=%s "
                "AND (c.charge_id IS NULL OR c.status IN ('PENDING','UNKNOWN')) "
                "ORDER BY a.due_at LIMIT 12",
                (tenant_id,),
            )
            for candidate in cur.fetchall():
                approved = int(candidate["billing_revision"])
                if approved == revision or (
                    PostgresRecurringBillingService._only_finished_method_replacements(
                        cur,
                        tenant_id=tenant_id,
                        approved_revision=approved,
                        current_revision=revision,
                    )
                ):
                    return candidate["due_at"]
        return None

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

        intent = self._begin_billing_operation(
            identity,
            kind=_SUBSCRIPTION_CANCEL,
            create_if_missing=False,
        )
        if intent.deduplicated:
            return self._subscription_dto(self._read_billing_row(identity.tenant_id))

        # The local CANCELLED transition is committed before the provider call;
        # this closes paid access even when the provider is slow or unavailable.
        if not intent.customer_ref_at_intent:
            return self._complete_cancel(intent, True)
        try:
            provider_succeeded = bool(
                self._payments.cancel(
                    tenant_id=identity.tenant_id,
                    customer_ref=intent.customer_ref_at_intent,
                )
            )
        except Exception as exc:  # noqa: BLE001 - provider timeout is UNKNOWN
            _log.warning("billing subscription cancellation failed (%s)", type(exc).__name__)
            provider_succeeded = False
        return self._complete_cancel(intent, provider_succeeded)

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

        # `register_method` is a separate operation: successful card replacement
        # never changes entitlement state, including after cancellation.
        intent = self._begin_billing_operation(
            identity,
            kind=_METHOD_REGISTER,
            operation_id=_operation_id_for(
                identity.tenant_id,
                kind=_METHOD_REGISTER,
                payment_method_token=body.payment_method_token,
            ),
        )
        if intent.deduplicated:
            return self._payment_method_dto(self._read_billing_row(identity.tenant_id))
        try:
            registration = self._payments.register_method(
                tenant_id=identity.tenant_id,
                payment_method_token=body.payment_method_token,
            )
        except Exception as exc:  # noqa: BLE001 - provider timeout is UNKNOWN
            _log.warning("billing payment-method registration failed (%s)", type(exc).__name__)
            registration = PaymentRegistration(outcome=PaymentOutcome.UNAVAILABLE)
        result = self._complete_registration(
            intent,
            registration,
            billable_stores=intent.billable_stores_at_intent,
            plan_ref=None,
        )
        return (
            result
            if isinstance(result, PaymentMethodDTO)
            else self._payment_method_dto(self._read_billing_row(identity.tenant_id))
        )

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

    서비스 연결의 workspace_provisioner 권한으로 가입자의 기존 소속을 찾습니다.
    새 tenant는 서버에서 정하고 같은 트랜잭션에 범위를 적용합니다. app 연결은 거절합니다.

    🔒 **멱등하다.** OAuth 콜백이 두 번 뛰거나 사용자가 새로고침하면 그대로 다시 온다.
    두 번째 호출이 두 번째 테넌트를 만들면 한 사람이 워크스페이스 둘을 갖고, 과금이
    매장 단위라 **결제 화면에서야 발견된다.**
    """

    def __init__(self, conn_factory: ConnFactory, *, auth_directory: AuthDirectoryPort) -> None:
        self._conn = conn_factory
        self._directory = auth_directory

    def _existing_tenant(self, actor_id: str) -> str | None:
        with self._conn() as conn, conn.cursor(row_factory=dict_row) as cur:
            dedicated = self._require_service(conn)
            if dedicated:
                cur.execute("SELECT app.workspace_actor_tenant(%s)::text AS tenant_id", (actor_id,))
            else:
                cur.execute(
                    "SELECT tenant_id::text AS tenant_id FROM users WHERE id=%s", (actor_id,)
                )
            row = cur.fetchone()
        return None if row is None or row["tenant_id"] is None else str(row["tenant_id"])

    @staticmethod
    def _require_service(conn: Any) -> bool:
        row = conn.execute(
            "SELECT session_user AS db_role, CASE WHEN session_user='workspace_bootstrap' THEN "
            "r.rolcanlogin AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreatedb OR "
            "r.rolcreaterole OR r.rolreplication) AND NOT EXISTS "
            "(SELECT 1 FROM pg_auth_members WHERE member=r.oid) AND coalesce("
            "has_function_privilege(session_user,to_regprocedure('app.workspace_actor_tenant(text)'),"
            "'EXECUTE'),false) ELSE session_user <> 'app' AND (r.rolsuper OR "
            "coalesce(pg_has_role(session_user,"
            "to_regrole('workspace_provisioner'),'USAGE'),false)) "
            "END AS permitted "
            "FROM pg_roles r WHERE r.rolname=session_user"
        ).fetchone()
        allowed = row["permitted"] if isinstance(row, dict) else row[1] if row else False
        if not allowed:
            raise PermissionError("workspace provisioning requires a service connection")
        role = row["db_role"] if isinstance(row, dict) else row[0]
        return role == "workspace_bootstrap"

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
            self._require_service(conn)
            GucTenantScope(tenant_id, actor_id, _PROVISIONED_ROLE).apply(conn)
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
            self._require_service(conn)
            GucTenantScope(tenant_id, actor_id, _PROVISIONED_ROLE).apply(conn)
            self._grant_membership(cur, actor_id=actor_id, tenant_id=tenant_id)

    def _sync_current_membership(self, user: UserScopeIdentity, tenant_id: str) -> None:
        """Project one unambiguous active grant into the next provider token.

        ``UserScopeIdentity`` deliberately carries the provider subject but no
        tenant claim.  The DB is therefore the authority for the grant selected
        here.  A provider write stays inside the same service transaction as a
        projection repair; a failed write cannot leave a misleading projection.
        """
        with self._conn() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            self._require_service(conn)
            GucTenantScope(tenant_id, user.actor_id, _PROVISIONED_ROLE).apply(conn)
            cur.execute(
                "SELECT tenant_id::text AS tenant_id, role, store_id::text AS store_id "
                "FROM users WHERE id=%s AND tenant_id=%s FOR UPDATE",
                (user.actor_id, tenant_id),
            )
            projection = cur.fetchone()
            if projection is None:
                raise MembershipClaimConflict("membership_claim_unavailable")
            # Only the legacy provisioned owner needs the owner backfill.  Calling
            # this for an employee would silently add a tenant-wide owner grant
            # and turn an otherwise unambiguous store role into an ambiguity.
            if projection["role"] == _PROVISIONED_ROLE:
                self._grant_membership(cur, actor_id=user.actor_id, tenant_id=tenant_id)
            cur.execute(
                "SELECT id::text AS id, role, store_id::text AS store_id "
                "FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
                "AND status='active' ORDER BY id FOR UPDATE",
                (tenant_id, user.actor_id),
            )
            memberships = [dict(row) for row in cur.fetchall()]

            def matches_projection(row: dict[str, Any]) -> bool:
                return (
                    row["role"] == projection["role"] and row["store_id"] == projection["store_id"]
                )

            selected = next((row for row in memberships if matches_projection(row)), None)
            if selected is None:
                if not memberships:
                    raise MembershipClaimConflict("membership_claim_unavailable")
                if len(memberships) != 1:
                    raise MembershipClaimConflict("membership_claim_ambiguous")
                selected = memberships[0]
                cur.execute(
                    "UPDATE users SET role=%s, store_id=%s WHERE id=%s AND tenant_id=%s",
                    (selected["role"], selected["store_id"], user.actor_id, tenant_id),
                )

            self._directory.assign_tenant(
                subject=user.subject,
                tenant_id=tenant_id,
                role=str(selected["role"]),
                store_id=selected["store_id"],
            )

    def provision(self, user: UserScopeIdentity) -> ProvisionalWorkspace:
        existing = self._existing_tenant(user.actor_id)
        if existing is None:
            try:
                return ProvisionalWorkspace(tenant_id=self._create(user.actor_id, user.subject))
            except AlreadyProvisioned:
                existing = self._existing_tenant(user.actor_id)
                if existing is None:
                    raise
        self._sync_current_membership(user, existing)
        # 🔒 기존 테넌트여도 `requires_token_refresh` 는 True 다. user-scope 토큰에는
        #    현재 tenant claim이 없으므로, 성공한 projection을 다음 제품 토큰에 반영한다.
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
        if isinstance(exc, BillingKeySchemaNotReady):
            raise HTTPException(status_code=503, detail="billing_temporarily_unavailable") from exc
        if isinstance(exc, (PermissionDenied, CrossTenantAccess)):
            # 🔒 404 와 403 을 가르지 않는다 — 가르면 "그 매장이 존재한다"가 샌다.
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, BillingAlreadyCancelled):
            raise HTTPException(status_code=409, detail="already_cancelled") from exc
        if isinstance(exc, BillingSubscriptionNotFound):
            raise HTTPException(status_code=404, detail="subscription_not_found") from exc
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

    @router.get("/v1/onboarding/industries", response_model=IndustryOptionsDTO)
    def industries_route(request: Request) -> IndustryOptionsDTO:
        """등록 화면의 업종 선택지 (P71-F052). 🔒 카탈로그가 어휘의 유일한 출처다.

        로그인한 사용자만 읽는다. 값은 정적이지만 인증 없는 표면을 늘리지 않는다.
        """
        identity(request)
        return IndustryOptionsDTO(
            items=tuple(
                IndustryOptionDTO(value=option.value, label=option.label)
                for option in JsonIndustryDefaults().options()
            )
        )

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
        # 후보만 돌려준 응답은 매장이 없으므로 지도 검색을 예약하지 않는다(PLAN_75).
        if created.store is not None:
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
