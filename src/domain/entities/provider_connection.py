"""공급자 연결의 상태 모델과 입력 규칙 (P71-F049 L2).

점주가 설정 화면에서 외부 서비스(POS, 리뷰 플랫폼) 연결을 추가, 수정, 해제할 때 지키는 순수
규칙입니다. 외부 의존과 입출력이 없습니다. 저장은 `ConnectionSettingsPort` 의 구현이 맡습니다.

## 상태 모델

| 상태 | 뜻 | 수신 |
|---|---|---|
| `pending` | 연결 대기. 점주가 요청했고 공급자 승인과 자격 확인이 끝나지 않았습니다 | 받지 않음 |
| `active` | 확인됨. 자격 확인이 끝나 수신을 받습니다 | 받음 |
| `error` | 오류. 확인에 실패했거나 확인된 뒤 문제가 생겼습니다 | 받지 않음 |
| `revoked` | 해제됨. 점주가 연결을 끊었습니다. 행과 이력은 남습니다 | 받지 않음 |

## 불변식

1. 수신을 받는 상태는 `active` 하나뿐입니다.
2. 점주의 동작(수정, 해제, 재연결)은 `active` 를 만들 수 없습니다. `active` 는 공급자 자격 확인
   결과(`verified`)만 만듭니다. 그 확인 경로는 공급자 계정이 있어야 하는 외부 조건이므로 이
   모듈은 전이 규칙만 정하고 확인 자체는 하지 않습니다.
3. 해제에서 돌아오는 길은 재연결(`reconnected`)이 만드는 `pending` 하나뿐이며, 자격은 다시
   확인해야 합니다.
4. 확인된 연결의 식별 번호를 점주가 바꾸면(`settings_changed`) 다시 `pending` 이 됩니다. 바뀐
   번호로는 아직 확인되지 않았기 때문입니다.
"""

from __future__ import annotations

import re
from typing import Final, Literal, get_args

from src.domain.errors import DomainError, IllegalTransition, InvalidValue

ConnectorKind = Literal["pos", "review"]
ConnectionStatus = Literal["pending", "active", "error", "revoked"]
ConnectionEvent = Literal[
    "verified", "verification_failed", "settings_changed", "revoked", "reconnected"
]
# 상태마다 화면이 보여 줄 다음 행동 하나. 화면 문구와 링크는 웹이 정합니다.
ConnectionNextAction = Literal["wait_for_provider", "none", "fix_or_use_alternative", "reconnect"]
VerificationOutcome = Literal["verified", "failed"]

#: 연결 설정(추가, 수정, 해제)을 할 수 있는 역할. 읽기는 매장 관리자도 합니다.
CONNECTION_MANAGER_ROLES: Final = frozenset({"owner", "hq_admin"})

#: 점주가 연결 요청 때 확인하는 동의 문안의 버전. 문안이 바뀌면 이 값을 올립니다.
#: 수신 경로는 비어 있지 않은 동의 버전을 동의 기록으로 읽습니다(`pos_webhooks.py`).
CONNECTION_CONSENT_VERSION: Final = "connection-consent.v1"

# 두 값 목록은 기존 어휘의 정본(`PosProvider`, `ReviewPlatform`)과 같아야 합니다.
POS_PROVIDERS: Final = ("tossplace", "codef", "pos_partner")
REVIEW_PLATFORMS: Final = ("google", "naver", "kakao", "baemin")

EXTERNAL_REF_MAX_LENGTH: Final = 120
_REASON_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)

_TRANSITIONS: Final[dict[tuple[ConnectionStatus, ConnectionEvent], ConnectionStatus]] = {
    ("pending", "verified"): "active",
    ("pending", "verification_failed"): "error",
    ("active", "verification_failed"): "error",
    ("error", "verified"): "active",
    ("pending", "settings_changed"): "pending",
    ("active", "settings_changed"): "pending",
    ("error", "settings_changed"): "pending",
    ("pending", "revoked"): "revoked",
    ("active", "revoked"): "revoked",
    ("error", "revoked"): "revoked",
    ("revoked", "reconnected"): "pending",
}

_NEXT_ACTION: Final[dict[ConnectionStatus, ConnectionNextAction]] = {
    "pending": "wait_for_provider",
    "active": "none",
    "error": "fix_or_use_alternative",
    "revoked": "reconnect",
}


class ConnectionNotFound(DomainError):
    """이 테넌트 범위에 그 연결이 없다. 다른 테넌트의 연결도 같은 오류다(존재를 알리지 않음)."""


class ConnectionAlreadyExists(DomainError):
    """같은 매장과 공급자의 연결이 이미 있고 해제되지 않았다."""


class ExternalRefInUse(DomainError):
    """같은 테넌트의 다른 매장이 해제되지 않은 연결로 같은 외부 번호를 쓰고 있다."""


def next_status(current: ConnectionStatus, event: ConnectionEvent) -> ConnectionStatus:
    """허용된 전이의 결과 상태. 허용되지 않은 조합은 `IllegalTransition` 이다."""
    try:
        return _TRANSITIONS[(current, event)]
    except KeyError:
        raise IllegalTransition(f"connection cannot move from {current} by {event}") from None


def receives_data(status: ConnectionStatus) -> bool:
    """수신을 받는 상태인가. 확인됨(`active`) 하나뿐이다."""
    return status == "active"


def next_action(status: ConnectionStatus) -> ConnectionNextAction:
    return _NEXT_ACTION[status]


def providers_for(kind: ConnectorKind) -> tuple[str, ...]:
    if kind == "pos":
        return POS_PROVIDERS
    if kind == "review":
        return REVIEW_PLATFORMS
    raise InvalidValue("unknown connector kind")


def require_connector(kind: str) -> ConnectorKind:
    if kind not in get_args(ConnectorKind):
        raise InvalidValue("unknown connector kind")
    return kind  # type: ignore[return-value]


def require_provider(kind: ConnectorKind, provider: str) -> str:
    if kind not in get_args(ConnectorKind) or provider not in providers_for(kind):
        raise InvalidValue("unknown provider for this connector kind")
    return provider


def require_uuid(value: object, name: str) -> str:
    if not isinstance(value, str) or _UUID.fullmatch(value) is None:
        raise InvalidValue(f"{name} must be a UUID")
    return value.lower()


def normalize_external_ref(value: str | None) -> str | None:
    """공급자가 발급한 식별 번호(가맹점 번호, 계정이나 위치 번호). 비밀이 아니다.

    앞뒤 공백을 지우고 빈 값은 '지정 안 함'으로 본다. 공백이나 제어 문자가 들어 있으면 번호가
    아니라 문장이나 키 조각일 수 있으므로 거절한다. 비밀 참조(`cred://`)와 주소(`://`)도 거절한다.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidValue("external ref must be text")
    text = value.strip()
    if not text:
        return None
    if len(text) > EXTERNAL_REF_MAX_LENGTH:
        raise InvalidValue("external ref is too long")
    if any(ch.isspace() or ord(ch) < 32 for ch in text):
        raise InvalidValue("external ref cannot contain whitespace")
    if "://" in text:
        raise InvalidValue("external ref cannot be a reference or an address")
    return text


def require_reason_code(value: str | None) -> str | None:
    """확인 실패 이유는 고정 형식 코드만 받는다(자유 문장은 비밀이나 개인정보를 담을 수 있다)."""
    if value is None:
        return None
    if not isinstance(value, str) or _REASON_CODE.fullmatch(value) is None:
        raise InvalidValue("reason must be a lowercase code")
    return value


__all__ = [
    "CONNECTION_CONSENT_VERSION",
    "CONNECTION_MANAGER_ROLES",
    "EXTERNAL_REF_MAX_LENGTH",
    "POS_PROVIDERS",
    "REVIEW_PLATFORMS",
    "ConnectionAlreadyExists",
    "ConnectionEvent",
    "ConnectionNextAction",
    "ConnectionNotFound",
    "ConnectionStatus",
    "ConnectorKind",
    "ExternalRefInUse",
    "VerificationOutcome",
    "next_action",
    "next_status",
    "normalize_external_ref",
    "providers_for",
    "receives_data",
    "require_connector",
    "require_provider",
    "require_reason_code",
    "require_uuid",
]
