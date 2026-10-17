"""공급자 연결 설정 use case (P71-F049 L2).

역할, 입력 형식, 동의 확인, 해제 확인은 여기서 포트를 부르기 전에 끝납니다. 매장 범위,
테넌트 경계, 행 잠금, 상태 전이, 감사 기록은 포트 구현이 한 트랜잭션에서 합니다.

이 모듈은 자격 증명 값을 받지 않습니다. 연결을 추가해도 연결 대기 행이 생길 뿐이고, 수신을
받는 `active` 는 공급자 자격 확인 결과를 기록하는 서버 쪽 호출(`record_verification`)만 만듭니다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.domain.entities.provider_connection import (
    CONNECTION_CONSENT_VERSION,
    CONNECTION_MANAGER_ROLES,
    normalize_external_ref,
    require_connector,
    require_provider,
    require_reason_code,
    require_uuid,
)
from src.domain.errors import InvalidValue, PermissionDenied

if TYPE_CHECKING:
    from src.domain.entities.provider_connection import ConnectorKind, VerificationOutcome
    from src.domain.interfaces.ports.connection_settings import (
        ConnectionChange,
        ConnectionSettingsPort,
    )


def _require_manager(identity: Any) -> None:
    if identity.role not in CONNECTION_MANAGER_ROLES:
        raise PermissionDenied("only an owner or head office can change connections")


def _require_true(value: object, message: str) -> None:
    # `1`, `"true"` 같은 값은 확인으로 치지 않습니다. 명시적인 불리언 참만 통과합니다.
    if value is not True:
        raise InvalidValue(message)


class ConnectionSettings:
    def __init__(self, port: ConnectionSettingsPort) -> None:
        self._port = port

    def add(
        self,
        identity: Any,
        *,
        store_id: str,
        connector: str,
        provider: str,
        external_ref: str | None,
        consent_acknowledged: object,
    ) -> ConnectionChange:
        _require_manager(identity)
        _require_true(consent_acknowledged, "connection needs the owner's explicit consent")
        kind = require_connector(connector)
        return self._port.add(
            identity,
            store_id=require_uuid(store_id, "connection store"),
            connector=kind,
            provider=require_provider(kind, provider),
            external_ref=normalize_external_ref(external_ref),
            consent_version=CONNECTION_CONSENT_VERSION,
        )

    def update(
        self,
        identity: Any,
        *,
        connector: str,
        connection_id: str,
        external_ref: str | None,
    ) -> ConnectionChange:
        _require_manager(identity)
        return self._port.update(
            identity,
            connector=require_connector(connector),
            connection_id=require_uuid(connection_id, "connection id"),
            external_ref=normalize_external_ref(external_ref),
        )

    def revoke(
        self,
        identity: Any,
        *,
        connector: str,
        connection_id: str,
        confirmed: object,
    ) -> ConnectionChange:
        _require_manager(identity)
        _require_true(confirmed, "revoking a connection needs an explicit confirmation")
        return self._port.revoke(
            identity,
            connector=require_connector(connector),
            connection_id=require_uuid(connection_id, "connection id"),
        )

    def record_verification(
        self,
        tenant_id: str,
        *,
        connector: str,
        connection_id: str,
        outcome: VerificationOutcome,
        reason: str | None,
    ) -> ConnectionChange:
        """공급자 자격 확인 결과. 사람 요청이 아니라 서버 쪽 확인 경로가 부릅니다."""
        if outcome not in ("verified", "failed"):
            raise InvalidValue("verification outcome must be verified or failed")
        kind: ConnectorKind = require_connector(connector)
        return self._port.record_verification(
            require_uuid(tenant_id, "connection tenant"),
            connector=kind,
            connection_id=require_uuid(connection_id, "connection id"),
            outcome=outcome,
            reason=require_reason_code(reason),
        )
