"""읽기 전용 replay 요청의 신원 검사 (PLAN_71 P71-C07).

replay는 이미 끝난 실행(원본 run)의 입력을 다시 실행합니다. 이때 두 가지를 거부해야 합니다.

1. 위조 신원: 서버가 서명하지 않은 요청, 서명 뒤에 필드를 바꾼 요청, 원본 run의 테넌트·매장·접수자와
   다른 요청입니다.
2. 과거 권한 재사용: 원본 run이 가졌던 역할이나 이미 쓴 요청 표를 다시 쓰는 경우입니다. replay의
   권한은 요청에도 원본 run에도 담지 않고, 검사 시점의 현재
   멤버십(`ManagerConversationAccessPort`)에서 다시 얻습니다. 요청 표(grant)는 한 번만 쓸 수 있고
   짧은 시간만 유효합니다.

이 모듈은 DB·네트워크·모델을 쓰지 않습니다. 현재 멤버십과 사용 이력은 포트로 주입하며, 사용 이력의
영속 구현(`ReplayGrantLedger`)은 Agent Server 배포를 정할 때 함께 정합니다. 프로세스 안에서만
유지하는 `InMemoryReplayGrantLedger`는 시험과 단일 프로세스 로컬 평가용입니다.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Protocol

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerConversationAccessPort
from src.infrastructure.evaluation.application_scenarios import AuthenticatedEvalPrincipal

MIN_KEY_BYTES = 32
MAX_GRANT_LIFETIME = timedelta(minutes=5)
READ_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_FIELDS = (
    "grant_id",
    "source_run_id",
    "tenant_id",
    "store_id",
    "actor_id",
    "issued_at",
    "expires_at",
    "signature",
)


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise InvalidValue(f"replay {name} must be a short non-empty string")


def _require_aware(value: object, name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise InvalidValue(f"replay {name} must be a timezone-aware datetime")


def _require_key(key: object) -> None:
    if not isinstance(key, bytes) or len(key) < MIN_KEY_BYTES:
        raise InvalidValue(f"replay signing key must be at least {MIN_KEY_BYTES} bytes")


@dataclass(frozen=True)
class ReplaySource:
    """서버가 기록해 둔 원본 run의 신원. 요청이 주장하는 값이 아닙니다."""

    run_id: str
    tenant_id: str
    store_id: str
    actor_id: str
    role: str

    def __post_init__(self) -> None:
        for name in ("run_id", "tenant_id", "store_id", "actor_id", "role"):
            _require_text(getattr(self, name), name)

    @classmethod
    def from_run_identity(cls, identity: Any) -> ReplaySource:
        """얼린 run 신원에서 접수자(acting_for)를 읽습니다. 값이 없으면 거부합니다."""
        authority = getattr(identity, "authority_context", None) or {}
        actor = authority.get("acting_for_actor_id")
        role = authority.get("acting_for_role")
        store = getattr(identity, "store_id", None)
        if not (isinstance(actor, str) and isinstance(role, str) and isinstance(store, str)):
            raise PermissionDenied("replay source has no recorded acting identity")
        return cls(
            run_id=identity.run_id,
            tenant_id=identity.tenant_id,
            store_id=store,
            actor_id=actor,
            role=role,
        )


@dataclass(frozen=True)
class ReplayGrant:
    """서버가 서명한 일회용 replay 요청 표."""

    grant_id: str
    source_run_id: str
    tenant_id: str
    store_id: str
    actor_id: str
    issued_at: datetime
    expires_at: datetime
    signature: str = ""

    def __post_init__(self) -> None:
        for name in ("grant_id", "source_run_id", "tenant_id", "store_id", "actor_id"):
            _require_text(getattr(self, name), name)
        _require_aware(self.issued_at, "issued_at")
        _require_aware(self.expires_at, "expires_at")
        if not isinstance(self.signature, str) or (
            self.signature
            and (
                len(self.signature) != 64
                or any(c not in "0123456789abcdef" for c in self.signature)
            )
        ):
            raise InvalidValue("replay signature must be a SHA256 hexadecimal digest")

    def signing_bytes(self) -> bytes:
        body = {
            name: (
                getattr(self, name).isoformat()
                if isinstance(getattr(self, name), datetime)
                else getattr(self, name)
            )
            for name in _FIELDS
            if name != "signature"
        }
        return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sign_grant(key: bytes, grant: ReplayGrant) -> ReplayGrant:
    _require_key(key)
    digest = hmac.new(key, grant.signing_bytes(), hashlib.sha256).hexdigest()
    return replace(grant, signature=digest)


def verify_grant(key: bytes, grant: ReplayGrant, now: datetime) -> ReplayGrant:
    """서명과 유효 시간만 확인합니다. 사용 이력과 현재 멤버십은 `ReplayAuthorizer`가 확인합니다."""
    _require_aware(now, "now")
    expected = sign_grant(key, grant).signature
    if not hmac.compare_digest(expected, grant.signature):
        raise PermissionDenied("replay grant is forged or altered")
    if (
        grant.expires_at - grant.issued_at > MAX_GRANT_LIFETIME
        or grant.expires_at <= grant.issued_at
    ):
        raise PermissionDenied("replay grant lifetime is outside the allowed window")
    if now < grant.issued_at:
        raise PermissionDenied("replay grant is not yet valid")
    if now >= grant.expires_at:
        raise PermissionDenied("replay grant expired")
    return grant


def encode_grant(grant: ReplayGrant) -> str:
    body = {
        name: getattr(grant, name).isoformat()
        if isinstance(getattr(grant, name), datetime)
        else getattr(grant, name)
        for name in _FIELDS
    }
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_grant(text: str) -> ReplayGrant:
    """헤더 문자열을 요청 표로 읽습니다. 형식이 틀리면 InvalidValue이며 서명은 확인하지 않습니다."""
    if not isinstance(text, str) or not text or len(text) > 2048:
        raise InvalidValue("replay grant text is missing or too long")
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        body = json.loads(raw)
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise InvalidValue("replay grant is not valid encoded JSON") from None
    if not isinstance(body, dict) or set(body) != set(_FIELDS):
        raise InvalidValue("replay grant has unexpected fields")
    try:
        return ReplayGrant(
            grant_id=body["grant_id"],
            source_run_id=body["source_run_id"],
            tenant_id=body["tenant_id"],
            store_id=body["store_id"],
            actor_id=body["actor_id"],
            issued_at=datetime.fromisoformat(body["issued_at"]),
            expires_at=datetime.fromisoformat(body["expires_at"]),
            signature=body["signature"] if isinstance(body["signature"], str) else "",
        )
    except (TypeError, ValueError):
        raise InvalidValue("replay grant fields are malformed") from None


class ReplayGrantLedger(Protocol):
    def consume(self, grant_id: str, *, expires_at: datetime, now: datetime) -> bool:
        """처음 쓰면 True, 이미 썼으면 False. 같은 id를 두 번 True로 돌려주면 안 됩니다."""
        ...


class InMemoryReplayGrantLedger:
    """프로세스 안에서만 유지하는 사용 이력. 재시작하면 사라지므로 유효 시간 안에서만 안전합니다."""

    def __init__(self) -> None:
        self._used: dict[str, datetime] = {}
        self._lock = threading.Lock()

    def consume(self, grant_id: str, *, expires_at: datetime, now: datetime) -> bool:
        with self._lock:
            # 만료된 표는 시간 검사가 먼저 거부하므로 이력에서 지워도 재사용되지 않습니다.
            self._used = {key: end for key, end in self._used.items() if end > now}
            if grant_id in self._used:
                return False
            self._used[grant_id] = expires_at
            return True


@dataclass(frozen=True)
class ReplayAuthority:
    """검사를 통과한 replay 권한. 값은 모두 현재 멤버십에서 얻었습니다."""

    tenant_id: str
    store_id: str
    actor_id: str
    role: str
    source_run_id: str
    grant_id: str
    expires_at: datetime
    access: ConversationAccess


class ReplayAuthorizer:
    def __init__(
        self,
        *,
        key: bytes,
        access: ManagerConversationAccessPort,
        ledger: ReplayGrantLedger,
        clock: Callable[[], datetime],
    ) -> None:
        _require_key(key)
        self._key = key
        self._access = access
        self._ledger = ledger
        self._clock = clock

    def _now(self) -> datetime:
        now = self._clock()
        _require_aware(now, "clock")
        return now

    def _current_access(self, grant: ReplayGrant, role: str) -> ConversationAccess:
        access = self._access.resolve(
            SimpleNamespace(
                tenant_id=grant.tenant_id, actor_id=grant.actor_id, role=role, store_id=None
            )
        )
        if access.tenant_id != grant.tenant_id or access.actor_id != grant.actor_id:
            raise PermissionDenied("replay access belongs to another identity")
        if access.role not in READ_ROLES:
            raise PermissionDenied("replay role has no manager read authority")
        if grant.store_id not in access.authorized_store_ids:
            raise PermissionDenied("replay store is outside the current membership")
        return access

    def check(
        self,
        grant: ReplayGrant,
        principal: AuthenticatedEvalPrincipal,
        source: ReplaySource,
    ) -> ReplayAuthority:
        now = self._now()
        verify_grant(self._key, grant, now)
        if principal.tenant_id != grant.tenant_id:
            raise PermissionDenied("replay principal belongs to another tenant")
        if (grant.source_run_id, grant.tenant_id, grant.store_id, grant.actor_id) != (
            source.run_id,
            source.tenant_id,
            source.store_id,
            source.actor_id,
        ):
            raise PermissionDenied("replay grant does not match the recorded source run")
        access = self._current_access(grant, source.role)
        return ReplayAuthority(
            tenant_id=grant.tenant_id,
            store_id=grant.store_id,
            actor_id=grant.actor_id,
            role=access.role,
            source_run_id=grant.source_run_id,
            grant_id=grant.grant_id,
            expires_at=grant.expires_at,
            access=access,
        )

    def authorize(
        self,
        grant: ReplayGrant,
        principal: AuthenticatedEvalPrincipal,
        source: ReplaySource,
    ) -> ReplayAuthority:
        authority = self.check(grant, principal, source)
        if not self._ledger.consume(grant.grant_id, expires_at=grant.expires_at, now=self._now()):
            raise PermissionDenied("replay grant already used")
        return authority

    def assert_current(self, authority: ReplayAuthority) -> None:
        """모델·도구 호출 전에 부릅니다. 만료나 멤버십 회수는 그 호출부터 막습니다."""
        if self._now() >= authority.expires_at:
            raise PermissionDenied("replay authority expired")
        grant = ReplayGrant(
            grant_id=authority.grant_id,
            source_run_id=authority.source_run_id,
            tenant_id=authority.tenant_id,
            store_id=authority.store_id,
            actor_id=authority.actor_id,
            issued_at=authority.expires_at - MAX_GRANT_LIFETIME,
            expires_at=authority.expires_at,
        )
        self._current_access(grant, authority.role)
