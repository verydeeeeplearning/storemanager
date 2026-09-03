"""`AuthDirectoryPort` 의 Supabase 구현 (PLAN_49 M1.1 · `23` [L3]).

가입 직후 서버가 `app_metadata.tenant_id` 를 적어야, 다음 토큰부터 tenant-scope API 가
열린다. 그 쓰기는 Supabase Admin API 이고 **service role 키**를 요구한다.

## 🔒 이 파일이 Supabase 를 아는 유일한 자리다

PLAN_49 §0.6 이 *"Supabase 를 폐기한다"* 로 정해져 있다. 그래서 프로비저닝 use case 는
`AuthDirectoryPort` 만 알고, 벤더 지식은 여기 갇힌다 — 걷어낼 때 바꾸는 것은 이 파일과
조립 한 줄이다.

## 🔒 `app_metadata` 만 쓴다

`user_metadata` 는 **사용자가 스스로 바꿀 수 있다.** 거기에 tenant 를 적으면 사용자가
자기 테넌트를 남의 것으로 고쳐 쓸 수 있다. `supabase_jwt.verify` 가 `app_metadata` 만
읽는 것과 짝이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from src.infrastructure.auth.directory_errors import AuthDirectoryUnavailable
from src.infrastructure.auth.identity_claims import validate_membership

#: 🔒 이 이름으로 import 하던 자리를 깨지 않는다. 정의는
#: `directory_errors` 로 옮겼다 — Phase E 가 **이 파일을 지우기** 때문이다.
__all__ = ["AuthDirectoryUnavailable", "SupabaseAuthDirectory"]


@dataclass
class SupabaseAuthDirectory:
    """Supabase Admin API 로 `app_metadata` 를 갱신한다.

    `transport` 는 테스트 이음매다 — 실제 HTTP 를 태우지 않고 계약만 검증한다.
    """

    project_url: str
    service_role_key: str
    transport: Any | None = None
    timeout: float = 5.0

    def __post_init__(self) -> None:
        self.project_url = self.project_url.rstrip("/")
        if not self.project_url.startswith("https://") or not self.service_role_key:
            raise ValueError("Supabase URL(https) and service role key are required")

    def _put(self, url: str, payload: dict[str, Any], headers: dict[str, str]) -> Any:
        if self.transport is not None:
            return self.transport(url=url, json=payload, headers=headers)
        return httpx.put(url, json=payload, headers=headers, timeout=self.timeout)

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        # 🔒 Supabase 에서 `subject` 는 곧 `users.id` 다(그쪽 사용자 id 가 UUID 라서).
        #    이름이 `subject` 인 이유는 포트 docstring 에 있다 — 공급자 계정 id 가 우리
        #    사용자 id 와 같다는 것은 공급자 선택의 우연이지 계약이 아니다.
        # 🔒 **`store_id` 를 값이 있을 때만 싣지 않는다 — 항상 싣는다.** Admin API 의
        #    `app_metadata` 갱신은 **병합**이라, 키를 빼면 이전 값이 **살아남는다.** 매장을
        #    옮긴 직원의 토큰이 옛 매장을 계속 주장하게 되고, `_self_access` 는 그 주장을
        #    믿는다(`identity.store_id != store_id` 검사의 좌변이 그것이다). 명시적 `null`
        #    이 곧 "이 계정은 매장에 묶여 있지 않다" 는 선언이다.
        # 🔴 **모양 검사가 요청보다 먼저다** (2026-09-04 추가). 여기가 비어 있어서 두
        #    어댑터가 갈라져 있었다 — Identity Platform 쪽은 거부하는 값을 이쪽은 그대로
        #    벤더에 적었다. 틀린 소속이 `app_metadata` 에 적히면 그 사용자는 로그인은
        #    되는데 모든 요청이 막히고, 되돌리려면 벤더에서 지워야 한다.
        #    계약은 `identity_claims` 하나가 소유한다(공급자와 무관한 조항이다).
        membership = validate_membership(tenant_id=tenant_id, role=role, store_id=store_id)
        response = self._put(
            f"{self.project_url}/auth/v1/admin/users/{subject}",
            {
                "app_metadata": {
                    "tenant_id": membership.tenant_id,
                    "role": membership.role,
                    "store_id": membership.store_id,
                }
            },
            {
                "apikey": self.service_role_key,
                "Authorization": f"Bearer {self.service_role_key}",
                "Content-Type": "application/json",
            },
        )
        status_code = int(getattr(response, "status_code", 0))
        if status_code != 200:
            # 🔒 본문을 싣지 않는다 — Admin API 오류 본문에 사용자 레코드가 통째로 담긴다.
            raise AuthDirectoryUnavailable(
                f"supabase admin rejected the tenant assignment (status={status_code})"
            )
