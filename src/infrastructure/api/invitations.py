"""F0 직원 초대 — 매장 범위 멤버십을 만드는 유일한 production 경로.

## 🔴 이 파일이 왜 생겼나

`tenant_memberships` 에 `role='staff'` 행을 만드는 코드가 `src/` 에 **0건**이었다. 유일한
writer 인 `onboarding.py` 는 `_PROVISIONED_ROLE='owner'` 를 하드코딩하고 `store_id=NULL`
을 넣는다. 그래서 직원 화면 5장(`F1`·`F2`·`F3a`·`F3b`·`F3c`)은 화면·BFF·엔드포인트·역할
게이트가 전부 옳게 짜인 채로 **그 역할을 가진 실사용자가 존재할 수 없었다.**

읽는 쪽 테스트들이 이 행을 손으로 심고 시작해서 양쪽 다 초록인 채 **이음매만 무검증**
이었다([[readers-without-a-writer]] · [[seam-verification-both-sides]]).

## 🔒 두 개의 문, 두 개의 커넥션

| 경로 | 문 | 커넥션 | 왜 |
|---|---|---|---|
| 발급·목록·취소 | tenant-scope | app + GUC | 발급자는 이미 테넌트 소속이다 |
| 미리보기·수락 | **user-scope** | **service role** | 수락자는 **아직 테넌트가 없다** |

수락자에게 tenant scope 를 요구하면 초대가 성립하지 않는다 — 테넌트에 들어가려고 부르는
호출에 테넌트 소속을 요구하는 셈이다. 그래서 이 파일은 `workspaces/provisional` 다음으로
user-scope 를 쓰는 **두 번째 자리**이고, `test_user_scope_call_sites.py` 의 허용 목록이
그 사실을 코드로 붙잡는다.

🔒 **그 완화의 대가는 "토큰이 곧 인가 근거" 라는 것이다.** 방어는 셋이다 —
256비트 난수 · 만료(기본 7일) · 단회성(`status='accepted'` 이후 거부).

## 🔒 수락이 만드는 것은 **네 가지이고 한 트랜잭션이다**

1. `users` — 이 계정이 어느 테넌트·매장인지
2. `staff` — `employment_status='employed'` (동의·고용 게이트는 도메인이 강제)
3. `tenant_memberships` — **매장 범위** 인가 근거
4. `app_metadata` — 토큰이 그 사실을 싣게 (`AuthDirectoryPort`)

`schedules._self_access` 는 2·3 을 **JOIN 으로 함께** 요구하고 4 를
`identity.store_id != store_id` 로 확인한다. 하나라도 빠지면 직원은 403 을 보는데
화면에는 "불러오지 못했습니다" 로만 나온다 — 그래서 넷이 한 트랜잭션이다.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any, NoReturn
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, status
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.domain.entities.shift import EmploymentStatus, StaffRegistration
from src.domain.entities.staff_invitation import (
    DEFAULT_INVITATION_TTL_DAYS,
    INVITABLE_ROLES,
    InvitationRejection,
    InvitationState,
    StaffInvitation,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    IllegalTransition,
    InvalidValue,
    PermissionDenied,
    ThirdPartyDataRejected,
)
from src.domain.interfaces.ports import AuthDirectoryPort
from src.domain.services.korea_time import kst_date
from src.infrastructure.api.auth import (
    IdentityResolver,
    UserScopeResolver,
    resolve_http_product_identity,
    resolve_http_user_scope_identity,
)
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.invitations")
ConnFactory = Callable[[], Connection]

_ISSUER_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
"""초대를 발급할 수 있는 역할.

🔒 **매니저가 여기 있는 이유는 결정이다** (태환 2026-08-17, D-H): *"매니저 또한 직원을
초대 할 수 있게하자 그래야 Account manager 의 버든이 줄어"*. 다점포 점주가 모든 매장의
모든 직원을 손으로 부르는 구조는 매장이 늘수록 점주 한 사람에게 병목이 된다.
"""

_TERMS_ROLES = frozenset({"owner", "hq_admin"})
"""채용 조건(입사일·시급)을 확정할 수 있는 역할. 매니저는 초대만 보낼 수 있다."""

_MANAGER_INVITABLE_ROLES = frozenset({"staff"})
"""🔒 **매니저는 매니저를 만들 수 없다.**

`store_manager` 가 `store_manager` 를 초대할 수 있으면 매장 관리자 권한이 점주를 거치지
않고 **스스로 번식한다** — 한 번 매니저가 된 사람이 임의로 매니저를 늘릴 수 있고, 점주가
그것을 승인한 적은 없다. 매니저 임명은 점주 결정이다(D-A: 계정 소유자가 매니저를 지정).
"""

_TOKEN_BYTES = 32
"""256비트. 🔒 이 토큰 하나가 매장 합류 자격이므로 추측 가능하면 안 된다."""


def _hash_token(token: str) -> str:
    """🔒 원문을 저장하지 않는다 — DB 가 유출되면 저장된 원문은 그대로 유효한 초대장이다."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class InvitationNotFound(Exception):
    """토큰에 해당하는 초대가 없다.

    🔒 **"틀린 토큰"과 "없는 초대"를 가르지 않는다.** 가르면 토큰 존재 여부가 새고, 그것은
    무차별 대입에 신호를 준다.
    """


class InvitationReactivationConflict(Exception):
    """Ending a membership invalidates older unused invitations for that person/store."""


class InvitationRejected(Exception):
    """초대는 실재하지만 지금 수락할 수 없다 — 이유를 싣는다."""

    def __init__(self, reason: InvitationRejection) -> None:
        super().__init__(str(reason))
        self.reason = reason


class AlreadyInAnotherTenant(Exception):
    """이 계정은 이미 다른 워크스페이스에 속해 있다.

    🔒 **조용히 옮기지 않는다.** `users.tenant_id` 는 NOT NULL 단일 값이라 옮기면 이전
    테넌트의 소속이 사라진다 — 그 계정이 점주였다면 자기 워크스페이스를 잃는다. OAuth
    콜백이 신규 로그인마다 워크스페이스를 만들기 때문에 이 상황은 **드물지 않다**:
    초대받은 사람이 링크를 열기 전에 그냥 로그인부터 하면 바로 이 상태가 된다.
    화면은 "다른 계정으로 로그인" 을 안내해야 하고, 그러려면 이 실패가 구별돼야 한다.
    """


# --------------------------------------------------------------------------- DTO


class IssueInvitationBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: str = Field(alias="storeId")
    role: str = Field(default="staff")
    invitee_label: str | None = Field(default=None, alias="inviteeLabel", max_length=40)
    ttl_days: int = Field(default=DEFAULT_INVITATION_TTL_DAYS, alias="ttlDays", ge=1, le=30)
    hire_date: date | None = Field(default=None, alias="hireDate")
    hourly_wage_krw: int | None = Field(default=None, alias="hourlyWageKrw", ge=1, le=1_000_000)

    @field_validator("hire_date")
    @classmethod
    def _hire_date_not_in_the_future(cls, value: date | None) -> date | None:
        if value is not None and value > _business_today():
            raise ValueError("미래 날짜는 받지 않는다")
        return value

    @field_validator("store_id")
    @classmethod
    def _uuid(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("role")
    @classmethod
    def _invitable(cls, value: str) -> str:
        if value not in INVITABLE_ROLES:
            raise ValueError(f"초대로 만들 수 없는 역할: {value}")
        return value


def _now() -> datetime:
    """시계 하나 — **테스트가 잡을 수 있는 자리.**

    🔒 `_business_today` 를 통째로 대역으로 바꾸면 그 안의 KST 변환이 **한 번도 실행되지
       않는다.** 실제로 그렇게 썼다가 UTC 로 되돌리는 뮤테이션이 4/4 통과했다 — 테스트가
       고친 것을 지키지 못하고 있었다. 시계를 여기서 끊으면 검증자→KST 변환 사슬 전체가
       테스트를 탄다.
    """

    return datetime.now(UTC)


def _business_today() -> date:
    """오늘 — **서울 기준**.

    🔴 여기가 `datetime.now(UTC).date()` 였다(2026-08-23 07:23 KST 실측으로 발견). 수락 폼의
    `max` 는 서울 날짜인데 서버는 UTC 로 돈다 — **KST 00:00~09:00 사이에는 UTC 가 아직
    어제다.** 그 9시간 동안 합류하는 사람은 폼이 허용하는 오늘을 넣고 `422` 를 받고
    *"입력한 내용을 다시 확인해 주세요"* 를 봤다. 맞게 적었는데도.

    ⚠️ **오후에 테스트하면 영원히 보이지 않는다.** 같은 live E2E 가 어제는 통과했다.

    🔒 이 레포는 이미 같은 방어를 두 곳(`grace_period`·`manager_case`)에서 한다 —
       새 규칙이 아니라 빠진 자리를 채우는 것이다.
    """

    return kst_date(_now())


class AcceptInvitationBody(BaseModel):
    """수락 화면이 함께 받는 것 — 결정 D-G.

    🔒 **`self_consent_ref` 와 `birth_date` 는 선택이 아니다.** 개인정보 동의서와 함께
    받기로 확정돼 있고(태환 2026-08-17), 받지 않으면 `is_minor` 가 기본 `False` 로 굳어
    **연소자 야간근로 금지가 조용히 꺼진다**. 그 실패는 근무표가 만들어질 때까지 안 보인다.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    self_consent_ref: str = Field(alias="selfConsentRef", min_length=1, max_length=200)
    birth_date: date = Field(alias="birthDate")
    # 점주가 입사일을 확정한 초대에서는 보내지 않아도 된다. 보내면 확정값과 같아야 한다.
    hire_date: date | None = Field(default=None, alias="hireDate")

    @field_validator("birth_date", "hire_date")
    @classmethod
    def _not_in_the_future(cls, value: date | None) -> date | None:
        # 🔒 미래 입사일은 계속근로기간을 음수로 만들고, 미래 생년월일은 나이를 음수로
        #    만든다. `payroll.py:105` 가 그것을 예외로 올리므로 여기서 먼저 거른다.
        if value is not None and value > _business_today():
            raise ValueError("미래 날짜는 받지 않는다")
        return value


class InvitationDTO(BaseModel):
    id: str
    storeId: str
    storeName: str | None = None
    role: str
    inviteeLabel: str | None = None
    status: str
    expiresAt: datetime
    createdAt: datetime
    hireDate: date | None = None
    # 시급 금액은 발급 화면 밖으로 내지 않는다. 확정 여부만 알린다.
    wageConfirmed: bool = False


class IssuedInvitationDTO(BaseModel):
    """🔒 `token` 은 **이 응답에만** 존재한다 — 저장된 것은 sha256 이라 다시 못 만든다."""

    invitation: InvitationDTO
    token: str


class InvitationListDTO(BaseModel):
    items: list[InvitationDTO]


class InvitationPreviewDTO(BaseModel):
    """수락 화면이 "무엇을 수락하는가" 를 보여주기 위한 최소 정보.

    🔒 **테넌트 이름·발급자 신원을 싣지 않는다.** 토큰을 주운 사람에게 조직도를 주지 않는다.
    매장 이름과 역할이면 "이 초대가 내가 기다리던 것인가" 를 판단하는 데 충분하다.
    """

    storeName: str
    role: str
    inviteeLabel: str | None = None
    expiresAt: datetime
    acceptable: bool
    rejection: str | None = None
    hireDate: date | None = None


class AcceptedInvitationDTO(BaseModel):
    tenantId: str
    storeId: str
    role: str
    # 🔒 `23` [L3] 과 같은 이유 — 서버가 방금 app_metadata 를 적었으므로 클라이언트는
    #    토큰을 갱신한 뒤에야 tenant-scope API 를 부를 수 있다. 빠뜨리면 401 루프다.
    requiresTokenRefresh: bool = True


# ------------------------------------------------------------------ 발급 (tenant)


def _invitation_dto(row: dict[str, Any]) -> InvitationDTO:
    return InvitationDTO(
        id=str(row["id"]),
        storeId=str(row["store_id"]),
        storeName=row.get("store_name"),
        role=str(row["role"]),
        inviteeLabel=row.get("invitee_label"),
        status=str(row["status"]),
        expiresAt=row["expires_at"],
        createdAt=row["created_at"],
        hireDate=row.get("confirmed_hire_date"),
        wageConfirmed=row.get("confirmed_hourly_wage_krw") is not None,
    )


class PostgresStaffInvitationService:
    """발급·목록·취소 — 발급자는 이미 테넌트 소속이므로 app 롤 + GUC 로 돈다."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._connect = conn_factory
        self._clock = clock

    @staticmethod
    def _require_issuer(identity: ProductIdentity, role: str, *, sets_terms: bool = False) -> None:
        if identity.role not in _ISSUER_ROLES:
            raise PermissionDenied("inviting a member requires an owner or store manager role")
        if identity.role == "store_manager" and role not in _MANAGER_INVITABLE_ROLES:
            raise PermissionDenied("a store manager may only invite staff")
        if sets_terms and identity.role not in _TERMS_ROLES:
            raise PermissionDenied("hiring terms are confirmed by an owner or head-office admin")

    def issue(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        role: str,
        invitee_label: str | None,
        ttl_days: int,
        hire_date: date | None = None,
        hourly_wage_krw: int | None = None,
    ) -> IssuedInvitationDTO:
        self._require_issuer(
            identity, role, sets_terms=hire_date is not None or hourly_wage_krw is not None
        )
        now = self._clock()
        # 🔒 도메인이 먼저 본다 — 역할·만료 불변식은 SQL 이 아니라 여기서 정해진다.
        invitation = StaffInvitation(
            invitation_id=str(uuid4()),
            tenant_id=identity.tenant_id,
            store_id=store_id,
            role=role,
            invited_by=identity.actor_id,
            expires_at=now + timedelta(days=ttl_days),
            invitee_label=invitee_label,
            confirmed_hire_date=hire_date,
            confirmed_hourly_wage_krw=hourly_wage_krw,
        )
        token = secrets.token_urlsafe(_TOKEN_BYTES)

        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                # Same authority-grant lock as control_plane.end_membership and acceptance.
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"membership-lifecycle:{identity.tenant_id}",),
                )
                # 🔒 발급자가 그 매장에 대한 권한이 있는지 — 매니저는 자기 매장만이다.
                #    `require_store_in_scope` 가 owner/hq_admin 을 tenant-wide 로 통과시키고
                #    나머지는 멤버십 매장 목록으로 좁힌 뒤, 매장 실재까지 확인한다.
                require_store_in_scope(cur, identity, store_id, store_lock="share")
                cur.execute(
                    "INSERT INTO staff_invitations"
                    "(id,tenant_id,store_id,role,token_hash,invited_by,invitee_label,"
                    "expires_at,confirmed_hire_date,confirmed_hourly_wage_krw,created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp()) RETURNING *",
                    (
                        invitation.invitation_id,
                        invitation.tenant_id,
                        invitation.store_id,
                        invitation.role,
                        _hash_token(token),
                        invitation.invited_by,
                        invitation.invitee_label,
                        invitation.expires_at,
                        invitation.confirmed_hire_date,
                        invitation.confirmed_hourly_wage_krw,
                    ),
                )
                row = cur.fetchone()
                assert row is not None
                return IssuedInvitationDTO(invitation=_invitation_dto(dict(row)), token=token)

    def list_for_store(self, identity: ProductIdentity, *, store_id: str) -> InvitationListDTO:
        if identity.role not in _ISSUER_ROLES:
            raise PermissionDenied("listing invitations requires an owner or store manager role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, identity, store_id, store_lock=None)
                cur.execute(
                    "SELECT invite.*, store.name AS store_name FROM staff_invitations invite "
                    "JOIN stores store ON store.tenant_id=invite.tenant_id "
                    "AND store.id=invite.store_id "
                    "WHERE invite.tenant_id=%s AND invite.store_id=%s "
                    "ORDER BY invite.created_at DESC, invite.id",
                    (identity.tenant_id, store_id),
                )
                return InvitationListDTO(
                    items=[_invitation_dto(dict(row)) for row in cur.fetchall()]
                )

    def revoke(self, identity: ProductIdentity, invitation_id: str) -> InvitationDTO:
        if identity.role not in _ISSUER_ROLES:
            raise PermissionDenied("revoking an invitation requires an owner or manager role")
        scope = GucTenantScope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM staff_invitations WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, invitation_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise InvitationNotFound(invitation_id)
                require_store_in_scope(cur, identity, str(row["store_id"]), store_lock=None)
                # 🔒 이미 수락된 초대는 취소되지 않는다. 취소로 멤버십이 사라지지 않으므로
                #    "취소했는데 그 사람은 여전히 들어와 있다" 는 거짓 안심을 만든다.
                #    직원을 내보내는 것은 멤버십 비활성화이지 초대 취소가 아니다.
                if str(row["status"]) == InvitationState.ACCEPTED:
                    raise IllegalTransition("an accepted invitation cannot be revoked")
                cur.execute(
                    "UPDATE staff_invitations SET status='revoked' "
                    "WHERE tenant_id=%s AND id=%s RETURNING *",
                    (identity.tenant_id, invitation_id),
                )
                updated = cur.fetchone()
                assert updated is not None
                return _invitation_dto(dict(updated))


# ------------------------------------------------------------- 수락 (user-scope)


class PostgresInvitationAcceptanceService:
    """미리보기·수락 — 수락자는 아직 테넌트가 없으므로 **service role** 로 돈다.

    🔒 `PostgresWorkspaceProvisioningService` 와 같은 이유의 같은 선택이다. `tenants`·
    `users` 는 FORCE RLS 이고 정책이 `id = app.tenant_id` 라, "이 사용자가 어느 테넌트인지"
    를 정하는 쓰기는 GUC 에 넣을 값이 아직 없다.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        auth_directory: AuthDirectoryPort,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._connect = conn_factory
        self._directory = auth_directory
        self._clock = clock

    @staticmethod
    def _as_invitation(row: dict[str, Any]) -> StaffInvitation:
        return StaffInvitation(
            invitation_id=str(row["id"]),
            tenant_id=str(row["tenant_id"]),
            store_id=str(row["store_id"]),
            role=str(row["role"]),
            invited_by=str(row["invited_by"]),
            expires_at=row["expires_at"],
            state=InvitationState(str(row["status"])),
            invitee_label=row.get("invitee_label"),
            confirmed_hire_date=row.get("confirmed_hire_date"),
            confirmed_hourly_wage_krw=row.get("confirmed_hourly_wage_krw"),
        )

    def preview(self, token: str) -> InvitationPreviewDTO:
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT invitation.*, store.name AS store_name FROM staff_invitations invitation "
                "JOIN stores store ON store.tenant_id=invitation.tenant_id "
                "AND store.id=invitation.store_id WHERE invitation.token_hash=%s",
                (_hash_token(token),),
            )
            row = cur.fetchone()
        if row is None:
            raise InvitationNotFound("token")
        invitation = self._as_invitation(dict(row))
        rejection = invitation.rejection(now=self._clock())
        return InvitationPreviewDTO(
            storeName=str(row["store_name"]),
            role=invitation.role,
            inviteeLabel=invitation.invitee_label,
            expiresAt=invitation.expires_at,
            acceptable=rejection is None,
            rejection=None if rejection is None else str(rejection),
            hireDate=invitation.confirmed_hire_date,
        )

    def accept(
        self,
        user: UserScopeIdentity,
        token: str,
        *,
        name: str,
        self_consent_ref: str,
        birth_date: date,
        hire_date: date | None,
    ) -> AcceptedInvitationDTO:
        now = self._clock()
        # 🔴 여기가 `now.date()` 였다. 서버는 UTC 로 돌므로 KST 00:00~09:00 에는
        #    하루 전이고, 그러면 **오늘 열아홉이 되는 사람**이 그 9시간 동안
        #    미성년으로 판정돼 법정대리인 동의를 요구받는다. 같은 파일의
        #    `_business_today` 가 2026-08-23 에 정확히 같은 이유로 고쳐졌는데,
        #    이 줄은 남아 있었다 — 한 파일 안에서도 두 어휘가 갈린다.
        is_minor = _is_minor(birth_date, kst_date(now))

        # 🔒 도메인 게이트를 **DB 를 열기 전에** 통과시킨다. 동의 없음·미고용은 여기서
        #    거부되고, 그러면 트랜잭션이 시작조차 하지 않는다.
        registration = StaffRegistration(
            staff_id=user.actor_id,
            name=name,
            employment_status=EmploymentStatus.EMPLOYED,
            self_consent_ref=self_consent_ref,
            is_minor=is_minor,
            hire_date=hire_date,
        )

        with self._connect() as conn, conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                invitation = self._claim(cur, token, now=now)
                cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"membership-lifecycle:{invitation.tenant_id}",),
                )
                self._require_fresh_reactivation(cur, user.actor_id, invitation)
                self._ensure_user(cur, user.actor_id, invitation)
                # 입사일 정본은 점주 확정값이다. 확정값이 없는 옛 초대에서만 수락자 입력을 쓴다.
                registration = replace(
                    registration, hire_date=_resolve_hire_date(invitation, hire_date)
                )
                self._insert_staff(cur, registration, invitation)
                self._grant_membership(cur, user.actor_id, invitation)
                cur.execute(
                    "UPDATE staff_invitations SET status='accepted', accepted_by=%s, "
                    "accepted_at=%s WHERE id=%s",
                    (user.actor_id, now, invitation.invitation_id),
                )
            # 🔒 트랜잭션 **안에서** 부른다 — `_create` 와 같은 이유다. 커밋 뒤에 부르고
            #    실패하면 DB 에는 직원인데 토큰은 영원히 그것을 모르는 계정이 남는다.
            self._directory.assign_tenant(
                # 🔒 공급자 계정 id 다 — `users.id` 가 아니다(포트 docstring · PLAN_63 B).
                subject=user.subject,
                tenant_id=invitation.tenant_id,
                role=invitation.role,
                store_id=invitation.store_id,
            )

        return AcceptedInvitationDTO(
            tenantId=invitation.tenant_id,
            storeId=invitation.store_id,
            role=invitation.role,
        )

    def _claim(self, cur: Any, token: str, *, now: datetime) -> StaffInvitation:
        """🔒 `FOR UPDATE` 로 잡는다 — 같은 링크를 두 번 눌러도 한 번만 수락된다."""
        cur.execute(
            "SELECT * FROM staff_invitations WHERE token_hash=%s FOR UPDATE",
            (_hash_token(token),),
        )
        row = cur.fetchone()
        if row is None:
            raise InvitationNotFound("token")
        invitation = self._as_invitation(dict(row))
        rejection = invitation.rejection(now=now)
        if rejection is not None:
            raise InvitationRejected(rejection)
        return invitation

    @staticmethod
    def _require_fresh_reactivation(cur: Any, actor_id: str, invitation: StaffInvitation) -> None:
        """A grant ended or changed after issuance cannot be restored by that old token.

        Audit events remain after a new invitation reactivates the row, so an even
        older spare token cannot later undo another grant change. Unknown historical
        inactive rows have no trustworthy end time and require explicit reconciliation.
        """
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM tenant_memberships membership "
            "JOIN audit_log audit ON audit.tenant_id=membership.tenant_id "
            "AND audit.target=membership.id::text "
            "AND audit.action IN ('membership.ended','membership.role_changed') "
            "JOIN staff_invitations invitation ON invitation.tenant_id=membership.tenant_id "
            "AND invitation.id=%s "
            "WHERE membership.tenant_id=%s AND membership.user_id=%s "
            "AND membership.store_id=%s AND audit.ts>=invitation.created_at) "
            "OR EXISTS (SELECT 1 FROM tenant_memberships membership "
            "WHERE membership.tenant_id=%s AND membership.user_id=%s "
            "AND membership.store_id=%s AND membership.status<>'active' "
            "AND NOT EXISTS (SELECT 1 FROM audit_log audit "
            "WHERE audit.tenant_id=membership.tenant_id AND audit.target=membership.id::text "
            "AND audit.action='membership.ended')) AS reactivation_blocked",
            (
                invitation.invitation_id,
                invitation.tenant_id,
                actor_id,
                invitation.store_id,
                invitation.tenant_id,
                actor_id,
                invitation.store_id,
            ),
        )
        row = cur.fetchone()
        if row is None or row["reactivation_blocked"]:
            raise InvitationReactivationConflict(
                "membership reactivation requires a fresh invitation"
            )

    @staticmethod
    def _ensure_user(cur: Any, actor_id: str, invitation: StaffInvitation) -> None:
        cur.execute("SELECT tenant_id::text AS tenant_id FROM users WHERE id=%s", (actor_id,))
        existing = cur.fetchone()
        if existing is not None:
            if str(existing["tenant_id"]) != invitation.tenant_id:
                raise AlreadyInAnotherTenant(actor_id)
            # 같은 테넌트다 — 매장·역할만 이 초대에 맞춘다(재초대·매장 이동).
            cur.execute(
                "UPDATE users SET store_id=%s, role=%s WHERE id=%s",
                (invitation.store_id, invitation.role, actor_id),
            )
            return
        cur.execute(
            "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,%s)",
            (actor_id, invitation.tenant_id, invitation.store_id, invitation.role),
        )

    @staticmethod
    def _insert_staff(
        cur: Any, registration: StaffRegistration, invitation: StaffInvitation
    ) -> None:
        """🔒 `staff.staff_id` 는 **인증 `actor_id` 와 같아야 한다.**

        `schedules._self_access` 가 `staff.staff_id = membership.user_id` 로 JOIN 하기
        때문이다. 여기서 임의의 사번을 넣으면 행은 둘 다 생기는데 JOIN 이 비고, 직원은
        403 을 보면서 화면에는 "불러오지 못했습니다" 만 뜬다.
        """
        cur.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role,employment_status,"
            "self_consent_ref,is_minor,hire_date,hourly_wage_krw) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id,staff_id) DO UPDATE SET "
            "name=EXCLUDED.name, role=EXCLUDED.role, "
            "employment_status=EXCLUDED.employment_status, "
            "self_consent_ref=EXCLUDED.self_consent_ref, "
            # 재수락이 연소자 보호를 끄지 못하게 한다. 해제는 점주 확인을 거쳐야 한다.
            "is_minor=(staff.is_minor OR EXCLUDED.is_minor), "
            # 점주가 새로 확정한 입사일만 기존 값을 바꾼다. 수락자 입력은 기존 값을 덮지 않는다.
            "hire_date=CASE WHEN %s THEN EXCLUDED.hire_date "
            "ELSE COALESCE(staff.hire_date, EXCLUDED.hire_date) END, "
            "hourly_wage_krw=COALESCE(EXCLUDED.hourly_wage_krw, staff.hourly_wage_krw)",
            (
                str(uuid4()),
                invitation.tenant_id,
                registration.staff_id,
                registration.name,
                invitation.role,
                registration.employment_status.value,
                registration.self_consent_ref,
                registration.is_minor,
                registration.hire_date,
                invitation.confirmed_hourly_wage_krw,
                invitation.confirmed_hire_date is not None,
            ),
        )

    @staticmethod
    def _grant_membership(cur: Any, actor_id: str, invitation: StaffInvitation) -> None:
        """매장 범위 인가 근거를 만든다 — 이 한 행이 F그룹 전체를 연다.

        🔒 **`ON CONFLICT` 를 쓰지 않는다.** `UNIQUE (tenant_id,user_id,brand_id,store_id)`
        는 `brand_id` 가 NULL 이면 무력하다 — PostgreSQL 은 NULL 을 서로 다른 값으로 보므로
        같은 조합이 몇 개든 들어간다. `onboarding._grant_membership` 이 같은 이유로 같은
        방어를 쓴다.
        """
        cur.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "SELECT %s,%s,%s,%s,%s,'active' WHERE NOT EXISTS ("
            "  SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "  AND store_id=%s AND role=%s"
            ")",
            (
                str(uuid4()),
                invitation.tenant_id,
                actor_id,
                invitation.store_id,
                invitation.role,
                invitation.tenant_id,
                actor_id,
                invitation.store_id,
                invitation.role,
            ),
        )
        # 재수락(비활성 상태로 남아 있던 경우)에도 활성으로 되돌린다.
        cur.execute(
            "UPDATE tenant_memberships SET status='active' WHERE tenant_id=%s AND user_id=%s "
            "AND store_id=%s AND role=%s AND status<>'active'",
            (invitation.tenant_id, actor_id, invitation.store_id, invitation.role),
        )


def _resolve_hire_date(invitation: StaffInvitation, submitted: date | None) -> date:
    """Owner-confirmed date wins; a different submitted date is refused, not ignored."""
    confirmed = invitation.confirmed_hire_date
    if confirmed is not None:
        if submitted is not None and submitted != confirmed:
            raise InvalidValue("hire date differs from the date the owner confirmed")
        return confirmed
    if submitted is None:
        raise InvalidValue("hire date is required when the owner has not confirmed one")
    return submitted


def _is_minor(birth_date: date, today: date) -> bool:
    """🔒 만 나이. 생일이 지났는지까지 본다 — 연 단위 뺄셈만 하면 생일 전 미성년자를
    성년으로 판정하고, 그러면 연소자 야간근로 금지(제70조)가 조용히 꺼진다.
    """
    years = today.year - birth_date.year
    if (today.month, today.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years < 19


# ------------------------------------------------------------------------ router


def create_invitation_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresStaffInvitationService | None,
    user_scope_resolver: UserScopeResolver | None = None,
    acceptance: PostgresInvitationAcceptanceService | None = None,
) -> APIRouter:
    router = APIRouter()

    def identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "invitation identity verification unavailable"
        )

    def invitee(request: Request) -> UserScopeIdentity:
        """🔒 **초대 수락 전용이다.** 수락자는 아직 테넌트가 없어서 tenant-scope 문을 지날
        수 없다 — 그것이 초대의 정의다. `test_user_scope_call_sites.py` 가 이 자리를
        허용 목록에 명시적으로 담아, 다른 라우트로 번지면 먼저 깨진다.
        """
        if user_scope_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_user_scope_identity(
            request, user_scope_resolver, _log, "invitation user-scope verification unavailable"
        )

    def configured() -> PostgresStaffInvitationService:
        if service is None:
            raise HTTPException(status_code=503, detail="invitations_not_configured")
        return service

    def accepter() -> PostgresInvitationAcceptanceService:
        if acceptance is None:
            raise HTTPException(status_code=503, detail="invitations_not_configured")
        return acceptance

    def translate(exc: Exception) -> NoReturn:
        if isinstance(exc, InvitationReactivationConflict):
            raise HTTPException(
                status_code=409, detail="membership_reactivation_requires_new_invitation"
            ) from None
        if isinstance(exc, AlreadyInAnotherTenant):
            # 🔒 403 이 아니라 409 다. 권한 문제가 아니라 **상태 충돌**이고, 사용자가 할 일은
            #    권한을 얻는 것이 아니라 **다른 계정으로 로그인**하는 것이다.
            raise HTTPException(status_code=409, detail="already_in_another_tenant") from exc
        if isinstance(exc, InvitationRejected):
            raise HTTPException(status_code=409, detail=str(exc.reason)) from exc
        if isinstance(exc, IllegalTransition):
            raise HTTPException(status_code=409, detail="invitation_already_accepted") from exc
        if isinstance(exc, InvitationNotFound):
            raise HTTPException(status_code=404, detail="invitation_not_found") from exc
        if isinstance(exc, (PermissionDenied, CrossTenantAccess)):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, ConsentRequired):
            raise HTTPException(status_code=422, detail="self_consent_required") from exc
        if isinstance(exc, (ThirdPartyDataRejected, InvalidValue)):
            raise HTTPException(status_code=422, detail="invalid_invitation_input") from exc
        raise exc

    @router.post(
        "/v1/invitations",
        response_model=IssuedInvitationDTO,
        status_code=status.HTTP_201_CREATED,
    )
    def issue_route(body: IssueInvitationBody, request: Request) -> IssuedInvitationDTO:
        try:
            return configured().issue(
                identity(request),
                store_id=body.store_id,
                role=body.role,
                invitee_label=body.invitee_label,
                ttl_days=body.ttl_days,
                hire_date=body.hire_date,
                hourly_wage_krw=body.hourly_wage_krw,
            )
        except Exception as exc:
            translate(exc)

    @router.get("/v1/invitations", response_model=InvitationListDTO)
    def list_route(request: Request, storeId: str = Query(...)) -> InvitationListDTO:
        try:
            return configured().list_for_store(identity(request), store_id=str(UUID(storeId)))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid_store_id") from exc
        except Exception as exc:
            translate(exc)

    @router.post("/v1/invitations/{invitation_id}/revoke", response_model=InvitationDTO)
    def revoke_route(invitation_id: str, request: Request) -> InvitationDTO:
        try:
            return configured().revoke(identity(request), str(UUID(invitation_id)))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid_invitation_id") from exc
        except Exception as exc:
            translate(exc)

    @router.get("/v1/invitations/preview", response_model=InvitationPreviewDTO)
    def preview_route(
        token: str = Query(..., min_length=16, max_length=200),
    ) -> InvitationPreviewDTO:
        """🔒 **인증이 없다.** 수락자는 로그인 전에 "무엇을 수락하는가" 를 봐야 한다 —
        그것을 보려고 먼저 로그인하면, 초대와 무관한 계정으로 로그인해 버린 사람이
        `AlreadyInAnotherTenant` 에 걸린다. 노출은 매장 이름·역할·만료뿐이고, 토큰을
        모르면 아무것도 얻지 못한다.
        """
        try:
            return accepter().preview(token)
        except Exception as exc:
            translate(exc)

    @router.post("/v1/invitations/accept", response_model=AcceptedInvitationDTO)
    def accept_route(
        body: AcceptInvitationBody,
        request: Request,
        token: str = Query(..., min_length=16, max_length=200),
    ) -> AcceptedInvitationDTO:
        try:
            return accepter().accept(
                invitee(request),
                token,
                name=body.name,
                self_consent_ref=body.self_consent_ref,
                birth_date=body.birth_date,
                hire_date=body.hire_date,
            )
        except Exception as exc:
            translate(exc)

    return router
