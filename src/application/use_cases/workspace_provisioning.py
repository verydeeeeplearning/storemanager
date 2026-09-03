"""테넌트가 아직 없는 사용자 — user-scope 경계 타입 (PLAN_49 M1.1 · `23` §2.1).

`POST /v1/onboarding/workspaces/provisional` 은 **가입 직후, 테넌트가 생기기 전에** 불린다.
그런데 `ProductIdentity` 는 `tenant_id` 가 필수 필드이고 `supabase_jwt.verify` 는 그것이
UUID 가 아니면 토큰을 거부한다 — 그 흐름을 담을 자리가 없었다.

## 🔒 왜 `ProductIdentity` 를 느슨하게 만들지 않았나

`tenant_id: str | None` 로 바꾸는 것이 제일 짧은 길이었다. 그러면 **이미 존재하는 수백
군데의 tenant-scope 코드가 전부 `None` 을 받을 수 있게 된다.** 완화 지점이 하나여도
영향 범위는 전체다. 그래서 반대로 갔다 — **필드가 아예 없는 별도 타입**이라
tenant-scope 함수에 넘기는 순간 mypy 가 막고, 런타임에서는 `resolve_product_identity`
의 `isinstance` 검사가 막는다.

두 타입은 상속 관계가 아니다. 상속이면 `isinstance` 가 통과해 두 방어가 동시에 무너진다.
(`test/unit/infrastructure/test_user_scope_identity.py` 가 이를 고정한다.)
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UserScopeIdentity:
    """검증된 OAuth 사용자 — **테넌트 소속이 아직 없다.**

    🔒 **`tenant_id` 가 없다.** 빈 문자열이나 `None` 으로라도 두면 "테넌트 없음"을 값으로
    들고 다니게 되고, 그 값이 tenant-scope 경로에 흘러들어갈 통로가 생긴다. 담을 자리를
    만들지 않는 것이 방어다.

    🔴 **`subject` 는 `actor_id` 와 다른 질문에 답한다** (PLAN_63 Phase B, 2026-09-04).

    | 필드 | 답하는 질문 |
    |---|---|
    | `actor_id` | 우리 DB 의 사람은 누구인가 (`users.id`, UUID) |
    | `subject` | 인증 공급자의 계정은 무엇인가 (Identity Platform `localId`) |

    Supabase 시절에는 이 둘이 **같은 값**이었다 — 그쪽 사용자 id 가 UUID 였기 때문이다.
    그래서 포트가 `actor_id` 하나로 두 질문에 답하고 있었고, 그것이 성립한 이유는 공급자
    선택의 우연뿐이었다([[one-field-two-questions]]). Identity Platform 의 `localId` 는
    UUID 가 아니라 불투명 문자열이고, `actor_id` 는 거기서 파생한 UUID 라 **역방향이 없다**
    (`identity_claims.derive_actor_id`). 공급자에 소속을 쓰려면 `localId` 가 필요하므로
    subject 가 호출 지점까지 함께 흘러야 한다.

    ⚠️ **`subject` 를 테넌트나 인가의 열쇠로 쓰지 않는다.** 이 값이 하는 일은 공급자에게
    "어느 계정인지" 말하는 것 하나뿐이다.
    """

    actor_id: str
    subject: str


@dataclass(frozen=True)
class ProvisionalWorkspace:
    """가입 직후 만들어지는 임시 워크스페이스 (`WORKSPACE_TRIAL`).

    🔒 `requires_token_refresh` 는 `23` [L3] 이 요구하는 신호다 — 서버가 방금
    `app_metadata.tenant` 를 갱신했으므로, 클라이언트는 **세션 토큰을 갱신한 뒤에야**
    tenant-scope API 를 부를 수 있다. 이 신호를 빼먹으면 클라이언트는 갱신 전 토큰으로
    호출해 401 을 맞고, 원인이 "로그인 실패"처럼 보인다.
    """

    tenant_id: str
    workspace_state: str = "WORKSPACE_TRIAL"
    requires_token_refresh: bool = True
