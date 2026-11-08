"""입력 원천의 기한·범위. TTL sweeper의 삭제 시각을 접근 권한으로 쓰지 않습니다."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from src.domain.errors import PermissionDenied

from agents.shared.factory import AgentScope, GraphServerNotConfigured


@dataclass(frozen=True, slots=True)
class StorageBinding:
    ref: str
    scope: AgentScope
    thread_id: str
    source_ref: str
    input_expires_at: datetime

    def __post_init__(self) -> None:
        UUID(self.thread_id)
        if not self.ref or not self.source_ref:
            raise ValueError("storage requires its authoritative source reference")
        if self.input_expires_at.tzinfo is None or self.input_expires_at.utcoffset() is None:
            raise ValueError("storage deadline must be timezone aware")


@dataclass(frozen=True, slots=True)
class StoragePrincipal:
    scope: AgentScope
    binding_ref: str
    cleanup: bool = False
    replay_grant: str | None = None
    operation_ref: str | None = None
    method: str = ""
    path: str = ""
    cancel_action: str = "interrupt"


@dataclass(frozen=True, slots=True)
class StorageServices:
    authenticate: Callable[[Mapping[Any, Any]], StoragePrincipal]
    resolve: Callable[[str, AgentScope], StorageBinding]
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    authorize: Callable[[StoragePrincipal, str, Any], None] | None = None
    check: Callable[[StoragePrincipal], None] | None = None

    def binding(self, principal: StoragePrincipal) -> StorageBinding:
        try:
            result = self.resolve(principal.binding_ref, principal.scope)
        except LookupError:
            raise PermissionDenied("storage source is unavailable") from None
        if result.ref != principal.binding_ref or result.scope != principal.scope:
            raise PermissionDenied("storage source belongs to another scope")
        return result

    def assert_current(self, principal: StoragePrincipal) -> StorageBinding:
        result = self.binding(principal)
        if principal.cleanup or self.clock() >= result.input_expires_at:
            raise PermissionDenied("storage source has expired or is not executable")
        if self.check is not None:
            self.check(principal)
        return result


_services: StorageServices | None = None


def configure_storage_services(services: StorageServices | None) -> None:
    """신뢰된 조립이 현재 원천 조회를 주입합니다. 요청 metadata로 만들지 않습니다."""
    global _services
    _services = services


def storage_services() -> StorageServices | None:
    return _services


def require_storage_services() -> StorageServices:
    if _services is None:
        raise GraphServerNotConfigured("no authoritative storage services are installed")
    return _services


def principal_for_user(user: Any) -> StoragePrincipal:
    def field(name: str) -> Any:
        return user.get(name) if isinstance(user, Mapping) else getattr(user, name, None)

    scope = AgentScope(*(field(name) for name in ("tenant_id", "store_id", "actor_id")))
    ref = field("storage_ref")
    if (
        not isinstance(ref, str)
        or not ref
        or any(
            not isinstance(value, str) or not value
            for value in (
                scope.tenant_id,
                scope.store_id,
                scope.actor_id,
            )
        )
    ):
        raise PermissionDenied("authenticated storage source is missing")
    return StoragePrincipal(
        scope,
        ref,
        field("storage_cleanup") is True,
        replay_grant=field("replay_grant"),
        operation_ref=field("execution_operation_ref"),
        method=field("storage_http_method") or "",
        path=field("storage_http_path") or "",
        cancel_action=field("storage_cancel_action") or "interrupt",
    )


def storage_check_for_user(
    user: Any,
    *,
    thread_id: str | None = None,
) -> Callable[[], None] | None:
    # Legacy P1 direct builder comparisons do not start a server. The operating lifespan
    # requires StorageServices, so an HTTP deployment cannot use this compatibility path.
    services = storage_services()
    if services is None:
        return None
    principal = principal_for_user(user)

    def check() -> None:
        binding = services.assert_current(principal)
        if thread_id is not None and thread_id != binding.thread_id:
            raise PermissionDenied("graph thread differs from its original input source")

    check()
    return check
