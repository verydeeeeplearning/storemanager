"""테넌트 멤버십·store 스코프 인가 프리미티브 — 단일 정본 (진단 #16).

같은 의미의 멤버십 조회·스코프 판정 SQL이 api 모듈 12곳에 복붙되며 이미 변형이
발생했다(store_id 캐스트 2종, stores 확인 lock 모드 편차, tenant-wide role 집합 편차).
코어 판정(멤버십 존재 → store 스코프 → store 실재)은 이 모듈이 정본이다.

모듈별 고유 정책은 여기로 흡수하지 않고 명시 인자/호출부에 남긴다:
- 사전 role 게이트·verified identity.store_id 대조 → 각 모듈 호출부
- tenant-wide role 집합(기본 owner+hq_admin — 2026-08-17 개정) → 인자
- stores 실재 확인 잠금 모드(share/update/none) → 인자
"""

from __future__ import annotations

from typing import Any, Protocol

from src.domain.errors import PermissionDenied

TENANT_WIDE_ROLES_DEFAULT = frozenset({"owner", "hq_admin"})
"""매장 단위 멤버십 없이 테넌트 전 매장에 닿는 역할.

🔒 **`owner` 는 2026-08-17 에 들어왔다** — 그 전에는 `hq_admin` 뿐이었고, 그래서 신규 가입
점주가 자기 매장을 못 봤다. 가입이 만드는 행은 `store_id = NULL` 인데
`active_membership_store_ids` 가 NULL 행을 **목록에서 제외**하므로, tenant-wide 가 아닌
`owner` 는 `require_store_in_scope` 를 통과할 방법이 아예 없었다(`finance`·`incidents`·
`operations`·`pos_webhooks`·`redacted_summaries` 전부 403).

소비자 테스트 141곳이 이 행을 손으로 심는데 **대부분 `store_id` 를 실어서** 심어
(`test_margin_api_pg.py:50-53` 이 `owner` 를 매장 범위로 심는다) 아무도 못 봤다.
정본 RED = `test_workspace_provisioning_pg.py::TestTheOwnerReachesStoreScopedSurfaces`.

⚠️ **이것이 매장 검사를 끄는 것은 아니다.** `require_store_in_scope` 는 스코프 판정을
건너뛴 뒤에도 `require_store_exists` 로 **테넌트 경계를 그대로 확인**한다 — 같은 테스트
클래스의 양성 대조가 남의 테넌트 매장에 대해 403 을 고정한다.

결정(태환, 2026-08-17 · `AUDIT_remaining_plan_20260817` §0.5 D-A): **Owner 는 테넌트 전
매장을 본다. 매장 지정 멤버십은 매니저·직원의 것이다.** 대안(매장 등록 때마다 점주 행을
추가로 만들기)은 "매장은 등록됐는데 권한을 빠뜨림" 이라는 새 결함면을 만든다.
"""

_STORE_LOCK_SQL = {"share": " FOR SHARE", "update": " FOR UPDATE", None: ""}


class _Identity(Protocol):
    # read-only property — frozen dataclass·Literal role(str 서브타입)과 호환.
    @property
    def tenant_id(self) -> str: ...

    @property
    def actor_id(self) -> str: ...

    @property
    def role(self) -> str: ...


def is_tenant_wide(
    identity: _Identity, *, tenant_wide_roles: frozenset[str] = TENANT_WIDE_ROLES_DEFAULT
) -> bool:
    """이 역할이 매장 단위 멤버십 없이 테넌트 전 매장에 닿는가.

    🔒 **상수가 아니라 이 판정이 정본이다** (2026-08-17). 그 전에는 `TENANT_WIDE_ROLES_DEFAULT`
    라는 상수만 있었고 그것을 읽는 곳은 `require_store_in_scope` 하나뿐이었다. 나머지 여덟
    곳은 `identity.role == "hq_admin"` 을 **각자 손으로 들고 있었다** — 이 모듈이 없애려던
    바로 그 복붙이 판정 층에 그대로 남아 있었던 것이다.

    그래서 상수에 `owner` 를 넣어도 대시보드·지원금·성장·문의·승인·자동화·매장목록은 여전히
    점주를 막았다. **한 곳을 고쳤는데 절반만 열리는** 두 번째 층이었다.

    ⚠️ **모든 `hq_admin` 비교가 이 함수의 대상은 아니다.** `automation.py` 의
    *"tenant-wide automations require hq_admin"* 은 매장 범위 판정이 아니라 **누가 테넌트
    전역 자동화를 만들 수 있는가** 라는 별개의 권한 규칙이다 — 그것은 넓히지 않는다.
    구분 기준: *"매장 목록을 좁히는 데 쓰이는가"* 면 여기, *"기능 자체를 허락하는가"* 면 거기.
    """
    return identity.role in tenant_wide_roles


def active_membership_store_ids(cur: Any, identity: _Identity) -> tuple[str, ...]:
    """active 멤버십의 store_id 목록(중복 제거·정렬·str 정규화).

    멤버십이 하나도 없으면 PermissionDenied. store_id가 NULL(테넌트 전역 멤버십)인
    행은 목록에서 제외되지만 멤버십 존재로는 인정된다.
    """
    cur.execute(
        "SELECT store_id::text FROM tenant_memberships "
        "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' FOR SHARE",
        (identity.tenant_id, identity.actor_id, identity.role),
    )
    rows = cur.fetchall()
    if not rows:
        raise PermissionDenied("active tenant membership is required")
    return tuple(sorted({str(row["store_id"]) for row in rows if row["store_id"] is not None}))


def require_store_exists(
    cur: Any, identity: _Identity, store_id: str, *, store_lock: str | None = "share"
) -> None:
    """store가 이 테넌트에 실재하는지 확인(스코프 판정과 분리된 실재 확인)."""
    cur.execute(
        "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s" + _STORE_LOCK_SQL[store_lock],
        (identity.tenant_id, store_id),
    )
    if cur.fetchone() is None:
        raise PermissionDenied("store is outside the tenant scope")


def require_store_in_scope(
    cur: Any,
    identity: _Identity,
    store_id: str,
    *,
    tenant_wide_roles: frozenset[str] = TENANT_WIDE_ROLES_DEFAULT,
    store_lock: str | None = "share",
) -> tuple[str, ...]:
    """store_id가 호출자의 active 스코프 안임을 강제하고 멤버십 store 목록을 반환.

    tenant_wide_roles의 role은 매장 단위 멤버십 없이 테넌트 전 매장에 접근한다.
    """
    member_store_ids = active_membership_store_ids(cur, identity)
    if not is_tenant_wide(identity, tenant_wide_roles=tenant_wide_roles) and (
        store_id not in member_store_ids
    ):
        raise PermissionDenied("store is outside the active membership scope")
    require_store_exists(cur, identity, store_id, store_lock=store_lock)
    return member_store_ids
