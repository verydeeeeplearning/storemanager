"""공급자 연결 설정(추가, 수정, 해제, 확인 결과 기록) 포트 (P71-F049 L2).

모든 호출은 자기 트랜잭션에서 테넌트 범위를 적용하고, 대상 연결과 매장이 호출자 범위 안인지
다시 확인합니다. 호출자는 행위자, 테넌트, 상태 전이 결과를 정하지 않습니다. 전이는 구현이
`provider_connection.next_status` 로 계산합니다.

값 객체는 자격 증명 값이나 참조를 담지 않습니다. 외부 번호(가맹점 번호 등)도 돌려주지 않고
설정 여부만 알립니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from src.domain.entities.provider_connection import (
        ConnectionNextAction,
        ConnectionStatus,
        ConnectorKind,
        VerificationOutcome,
    )

ConnectionOutcome = Literal[
    "created", "reconnected", "updated", "unchanged", "revoked", "verified", "failed"
]


@dataclass(frozen=True, slots=True)
class ConnectionRecord:
    """연결 한 건의 현재 상태. 비밀 값, 비밀 참조, 외부 번호 원문 없이 번호 설정 여부만 담습니다."""

    connector: ConnectorKind
    connection_id: str
    store_id: str
    provider: str
    status: ConnectionStatus
    external_ref_set: bool
    configured_at: datetime
    status_changed_at: datetime
    revoked_at: datetime | None
    status_reason: str | None
    # 상태에서 정해지는 값이며 구현이 `provider_connection.next_action` 으로 채웁니다.
    next_action: ConnectionNextAction


@dataclass(frozen=True, slots=True)
class ConnectionChange:
    record: ConnectionRecord
    outcome: ConnectionOutcome


class ConnectionSettingsPort(Protocol):
    def add(
        self,
        identity: Any,
        *,
        store_id: str,
        connector: ConnectorKind,
        provider: str,
        external_ref: str | None,
        consent_version: str,
    ) -> ConnectionChange:
        """연결 대기 행을 만듭니다. 해제된 행이 있으면 같은 행을 다시 대기로 되돌립니다.

        해제되지 않은 같은 매장과 공급자의 행이 있으면 `ConnectionAlreadyExists` 입니다.
        같은 테넌트의 다른 매장이 해제되지 않은 연결로 같은 외부 번호를 쓰면 `ExternalRefInUse`
        입니다.
        """
        ...

    def update(
        self,
        identity: Any,
        *,
        connector: ConnectorKind,
        connection_id: str,
        external_ref: str | None,
    ) -> ConnectionChange:
        """외부 번호를 바꿉니다. 바뀌면 확인됨과 오류는 연결 대기로 돌아갑니다."""
        ...

    def revoke(
        self,
        identity: Any,
        *,
        connector: ConnectorKind,
        connection_id: str,
    ) -> ConnectionChange:
        """수신을 멈춥니다. 이미 해제된 연결은 바꾸지 않고 `unchanged` 로 답합니다."""
        ...

    def record_verification(
        self,
        tenant_id: str,
        *,
        connector: ConnectorKind,
        connection_id: str,
        outcome: VerificationOutcome,
        reason: str | None,
    ) -> ConnectionChange:
        """공급자 자격 확인 결과를 기록하는 서버 쪽 호출입니다. 사람 행위자가 없습니다."""
        ...
