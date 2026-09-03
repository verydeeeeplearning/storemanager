"""`AuthDirectoryPort` 의 Identity Platform 구현 — `supabase_directory` 의 대체 (PLAN_63 B).

가입 직후·초대 수락 직후 서버가 **커스텀 클레임**을 적어야, 다음 토큰부터 tenant-scope API
가 열린다. 그 쓰기는 Identity Toolkit `accounts:update` 이고 `localId` 와
`customAttributes` 를 요구한다(2026-09-04 공식 문서 확인). 스코프는 `identitytoolkit` 또는
`cloud-platform` 이며, Cloud Run 에서는 서비스 계정 ADC 가 그것을 준다.

## 🔒 이 파일이 Identity Platform 을 아는 유일한 자리다

프로비저닝 use case 는 `AuthDirectoryPort` 만 알고, 공급자 지식은 여기 갇힌다 — 공급자를
또 바꾸는 날 손대는 것은 이 파일과 조립 한 줄이다(D63-02).

## 🔒 `localId` 이지 `users.id` 가 아니다

인자 이름이 `subject` 인 이유는 포트 docstring 에 있다. Supabase 에서는 둘이 같은 값이었고,
그것이 성립한 이유는 그쪽 사용자 id 가 UUID 라는 우연뿐이었다.

## 🔒 클레임 모양은 여기서 정하지 않는다

`identity_claims.build_custom_attributes` 가 쓰는 쪽과 읽는 쪽의 **단일 계약**이다. 여기서
JSON 을 손으로 만들면 검증기와 갈라지고, 그 어긋남은 역할이 빈 토큰으로 나타난다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from src.infrastructure.auth.directory_errors import AuthDirectoryUnavailable
from src.infrastructure.auth.identity_claims import build_custom_attributes

#: Identity Toolkit 관리자 엔드포인트. `{project_id}` 하나만 채운다.
ACCOUNTS_UPDATE_URL: Final = (
    "https://identitytoolkit.googleapis.com/v1/projects/{project_id}/accounts:update"
)

#: `accounts:update` 가 요구하는 스코프. `identitytoolkit` 도 되지만, Cloud Run 서비스
#: 계정 토큰은 `cloud-platform` 으로 발급되므로 그쪽을 쓴다.
IDENTITY_TOOLKIT_SCOPES: Final = ("https://www.googleapis.com/auth/cloud-platform",)


@dataclass
class IdentityPlatformAuthDirectory:
    """Identity Toolkit 으로 커스텀 클레임을 갱신한다.

    `session` 은 시험 이음매다 — 실제 HTTP 와 ADC 없이 계약만 검증한다.
    """

    project_id: str
    session: Any | None = None
    timeout: float = 5.0

    def __post_init__(self) -> None:
        self.project_id = (self.project_id or "").strip()
        if not self.project_id:
            raise ValueError("Identity Platform project id is required")

    def _authorized_session(self) -> Any:
        """🔒 **늦게 만든다.** 조립 시점에 ADC 를 요구하면 자격증명이 없는 개발 기계에서
        앱이 통째로 뜨지 않는다 — 결제 어댑터가 같은 이유로 클라이언트를 늦게 만든다."""
        if self.session is None:
            import google.auth
            from google.auth.transport import requests as google_requests

            credentials, _ = google.auth.default(scopes=list(IDENTITY_TOOLKIT_SCOPES))
            self.session = google_requests.AuthorizedSession(credentials)
        return self.session

    def assign_tenant(
        self, *, subject: str, tenant_id: str, role: str, store_id: str | None = None
    ) -> None:
        cleaned_subject = (subject or "").strip()
        if not cleaned_subject:
            # 🔒 빈 `localId` 로 나가면 벤더가 400 을 주고, 그 실패는 "가입 실패" 로만 보인다.
            raise AuthDirectoryUnavailable("identity platform write requires a subject")

        # ⚠️ 모양 검사가 **먼저**다. 통과하지 못하면 요청 자체가 나가지 않는다.
        #    `ClaimContractError` 는 우리 데이터가 틀렸다는 뜻이므로 벤더 장애로 옮기지 않는다.
        attributes = build_custom_attributes(tenant_id=tenant_id, role=role, store_id=store_id)

        try:
            response = self._authorized_session().post(
                ACCOUNTS_UPDATE_URL.format(project_id=self.project_id),
                json={"localId": cleaned_subject, "customAttributes": attributes},
                timeout=self.timeout,
            )
        except Exception as exc:  # noqa: BLE001 - 닿지 못한 것은 전부 같은 뜻이다
            # 🔒 `str(exc)` 를 옮기지 않는다 — URL·본문 조각에 계정 식별자가 섞인다.
            raise AuthDirectoryUnavailable(
                f"identity platform is unreachable ({type(exc).__name__})"
            ) from exc

        status_code = int(getattr(response, "status_code", 0))
        if status_code != 200:
            # 🔒 본문을 싣지 않는다 — 오류 본문에 사용자 레코드가 통째로 담긴다.
            raise AuthDirectoryUnavailable(
                f"identity platform rejected the membership write (status={status_code})"
            )
