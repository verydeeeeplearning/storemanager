"""드라이버 보안 불변식 — egress allowlist + credential_ref (PLAN_02 · PLAN_31 T6-F5·T6-F2).

순수 도메인. egress: 목적지 host가 `PolicySnapshot.provider_allowlist`에 없으면 `DriverError`
(HTTP_PROXY 환경변수 의존 금지 — 정책 레이어 코드로 강제). credential_ref: 민감 인자에 raw
secret이 직접 유입되면 거부 — `cred://` 핸들(credential_ref)만 허용(DCM-007).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.domain.errors import DriverError
from src.domain.interfaces.ports import PolicySnapshot

# raw secret이 직접 오면 안 되는 민감 인자 키(소문자 비교).
_SENSITIVE_ARG_KEYS = frozenset(
    {
        "service_key",
        "servicekey",
        "crtfc_key",
        "crtfckey",
        "authorization",
        "api_key",
        "apikey",
        "secret",
        "password",
        "token",
        "oc",
        # POS/카드사 연동(§5.3) — 토스플레이스·CODEF·per-POS 크레덴셜 raw 유입 차단.
        "client_id",
        "client_secret",
        "access_token",
        "pos_api_key",
    }
)
# credential 핸들 접두사 — 실제 secret이 아니라 resolver가 푸는 참조.
_CREDENTIAL_REF_PREFIX = "cred://"


def assert_egress_allowed(target_host: str, policy: PolicySnapshot) -> None:
    """target_host가 provider_allowlist에 없으면 DriverError (allowlist 외 목적지 차단)."""
    if target_host not in policy.provider_allowlist:
        raise DriverError(
            f"egress 거부: {target_host}는 provider_allowlist에 없음 "
            f"(허용: {', '.join(policy.provider_allowlist) or '없음'})"
        )


def assert_no_raw_secret(arguments: Mapping[str, Any]) -> None:
    """민감 인자에 raw secret이 직접 들어오면 거부 — credential_ref(`cred://…`)만 허용."""
    for key, value in arguments.items():
        if key.lower() not in _SENSITIVE_ARG_KEYS:
            continue
        if not isinstance(value, str) or not value.startswith(_CREDENTIAL_REF_PREFIX):
            raise DriverError(
                f"raw secret 거부: 인자 {key!r}는 credential_ref여야 함"
                f"('{_CREDENTIAL_REF_PREFIX}…')"
            )
