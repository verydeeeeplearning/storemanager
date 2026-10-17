"""공급자 연결 설정의 PostgreSQL 구현 (P71-F049 L2).

`ConnectionSettingsPort` 를 `app` 역할 연결 위에서 구현합니다. 호출마다 한 트랜잭션에서
테넌트 범위를 적용하고, 대상 행을 `FOR UPDATE` 로 잠근 뒤 도메인 전이 규칙으로 다음 상태를
계산하며, 변경과 감사 기록(`audit_log`)을 함께 커밋합니다.

## 자격 증명

이 구현은 자격 증명 값이나 `cred://` 참조를 쓰지 않습니다. 새 행은 자격 참조가 비어 있는
'연결 대기' 이고, `active` 로 가려면 운영자가 참조를 채운 뒤 서버 쪽 확인 경로가
`record_verification` 을 불러야 합니다. 참조 없이 `active` 가 되는 쓰기는 DB 제약(0257)이
거절합니다.

## 감사 기록

`audit_log.action` 은 `connection.created`, `connection.reconnected`, `connection.updated`,
`connection.revoked`, `connection.verified`, `connection.failed` 이고 `target` 은
`pos:<연결 id>` 또는 `review:<연결 id>` 입니다. `diff_ref` 의 JSON 에는 매장, 공급자, 전후
상태만 넣고 외부 번호 값이나 자격 참조는 넣지 않습니다.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from src.domain.entities.provider_connection import (
    ConnectionAlreadyExists,
    ConnectionNotFound,
    ConnectionStatus,
    ConnectorKind,
    ExternalRefInUse,
    VerificationOutcome,
    next_action,
    next_status,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.connection_settings import (
    ConnectionChange,
    ConnectionOutcome,
    ConnectionRecord,
)
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.tenant_scope import GucTenantScope

Clock = Callable[[], datetime]
_NO_ROW = "00000000-0000-0000-0000-000000000000"
_VERIFIER_ACTOR = "system:connection-verifier"


@dataclass(frozen=True)
class _Spec:
    """연결 종류마다 다른 표와 열 이름. 고정 상수이며 요청 값이 들어오지 않는다."""

    table: str
    provider_col: str
    ref_col: str
    credential_col: str
    needs_ref_to_verify: bool


_SPECS: dict[str, _Spec] = {
    "pos": _Spec("pos_connections", "provider", "merchant_ref", "credential_ref", True),
    "review": _Spec("review_connections", "platform", "account_ref", "webhook_secret_ref", False),
}


def _actor_uuid(actor_id: str) -> str | None:
    try:
        return str(UUID(actor_id))
    except (ValueError, AttributeError):
        return None


class PostgresConnectionSettings:
    def __init__(self, conn_factory: Callable[[], Any], *, now: Clock | None = None) -> None:
        self._connect = conn_factory
        self._now = now or (lambda: datetime.now(UTC))

    # --- 추가 -------------------------------------------------------------------------------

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
        spec = _SPECS[connector]
        now = self._now()
        try:
            with self._connect() as conn, conn.transaction():
                GucTenantScope(identity.tenant_id).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    require_store_in_scope(cur, identity, store_id)
                    cur.execute(
                        self._select(spec)
                        + f" WHERE tenant_id=%s AND store_id=%s AND {spec.provider_col}=%s"  # noqa: S608
                        " FOR UPDATE",
                        (identity.tenant_id, store_id, provider),
                    )
                    existing = cur.fetchone()
                    if existing is not None and existing["status"] != "revoked":
                        raise ConnectionAlreadyExists("this store already has this connection")
                    self._require_ref_free(
                        cur,
                        spec,
                        identity.tenant_id,
                        provider,
                        external_ref,
                        exclude_id=str(existing["id"]) if existing else _NO_ROW,
                    )
                    if existing is None:
                        connection_id = str(uuid4())
                        self._insert(
                            cur, spec, identity.tenant_id, connection_id, store_id,
                            provider, external_ref, consent_version, now,
                        )  # fmt: skip
                        outcome: ConnectionOutcome = "created"
                        previous: str | None = None
                    else:
                        connection_id = str(existing["id"])
                        next_status("revoked", "reconnected")  # 전이 규칙 확인(항상 pending)
                        self._reconnect(
                            cur, spec, identity.tenant_id, connection_id,
                            external_ref, consent_version, now,
                        )  # fmt: skip
                        outcome = "reconnected"
                        previous = "revoked"
                    self._audit(
                        cur,
                        tenant_id=identity.tenant_id,
                        actor_id=identity.actor_id,
                        action=f"connection.{outcome}",
                        connector=connector,
                        connection_id=connection_id,
                        diff={
                            "store_id": store_id,
                            "provider": provider,
                            "from": previous,
                            "to": "pending",
                            "consent_version": consent_version,
                        },
                    )
                    record = self._record(cur, spec, connector, identity.tenant_id, connection_id)
        except UniqueViolation as exc:
            # 같은 매장과 공급자를 동시에 추가한 경쟁. 이긴 쪽이 만든 행이 이미 있다.
            raise ConnectionAlreadyExists("this store already has this connection") from exc
        return ConnectionChange(record, outcome)

    # --- 수정 -------------------------------------------------------------------------------

    def update(
        self,
        identity: Any,
        *,
        connector: ConnectorKind,
        connection_id: str,
        external_ref: str | None,
    ) -> ConnectionChange:
        spec = _SPECS[connector]
        now = self._now()
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._lock(cur, spec, identity.tenant_id, connection_id)
                require_store_in_scope(cur, identity, str(row["store_id"]))
                status: ConnectionStatus = row["status"]
                target = next_status(status, "settings_changed")  # 해제된 연결은 여기서 거절
                if row["ref"] == external_ref:
                    return ConnectionChange(self._to_record(connector, row), "unchanged")
                self._require_ref_free(
                    cur,
                    spec,
                    identity.tenant_id,
                    str(row["provider"]),
                    external_ref,
                    exclude_id=connection_id,
                )
                changed_at = now if target != status else (row["status_changed_at"] or now)
                cur.execute(
                    f"UPDATE {spec.table} SET {spec.ref_col}=%s, status=%s, "  # noqa: S608
                    "status_changed_at=%s, status_reason=NULL WHERE tenant_id=%s AND id=%s",
                    (external_ref, target, changed_at, identity.tenant_id, connection_id),
                )
                self._audit(
                    cur,
                    tenant_id=identity.tenant_id,
                    actor_id=identity.actor_id,
                    action="connection.updated",
                    connector=connector,
                    connection_id=connection_id,
                    diff={
                        "store_id": str(row["store_id"]),
                        "provider": str(row["provider"]),
                        "from": status,
                        "to": target,
                        "external_ref_changed": True,
                    },
                )
                record = self._record(cur, spec, connector, identity.tenant_id, connection_id)
        return ConnectionChange(record, "updated")

    # --- 해제 -------------------------------------------------------------------------------

    def revoke(
        self,
        identity: Any,
        *,
        connector: ConnectorKind,
        connection_id: str,
    ) -> ConnectionChange:
        spec = _SPECS[connector]
        now = self._now()
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._lock(cur, spec, identity.tenant_id, connection_id)
                require_store_in_scope(cur, identity, str(row["store_id"]))
                status: ConnectionStatus = row["status"]
                if status == "revoked":
                    return ConnectionChange(self._to_record(connector, row), "unchanged")
                target = next_status(status, "revoked")
                cur.execute(
                    f"UPDATE {spec.table} SET status=%s, revoked_at=%s, "  # noqa: S608
                    "status_changed_at=%s, status_reason=NULL WHERE tenant_id=%s AND id=%s",
                    (target, now, now, identity.tenant_id, connection_id),
                )
                self._audit(
                    cur,
                    tenant_id=identity.tenant_id,
                    actor_id=identity.actor_id,
                    action="connection.revoked",
                    connector=connector,
                    connection_id=connection_id,
                    diff={
                        "store_id": str(row["store_id"]),
                        "provider": str(row["provider"]),
                        "from": status,
                        "to": target,
                        # 해제는 공급자 쪽 권한을 회수하지 않는다. 운영자가 참조를 정리할 단서다.
                        "had_credential_ref": bool(row["has_credentials"]),
                    },
                )
                record = self._record(cur, spec, connector, identity.tenant_id, connection_id)
        return ConnectionChange(record, "revoked")

    # --- 확인 결과 --------------------------------------------------------------------------

    def record_verification(
        self,
        tenant_id: str,
        *,
        connector: ConnectorKind,
        connection_id: str,
        outcome: VerificationOutcome,
        reason: str | None,
    ) -> ConnectionChange:
        spec = _SPECS[connector]
        now = self._now()
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                row = self._lock(cur, spec, tenant_id, connection_id)
                status: ConnectionStatus = row["status"]
                verified = outcome == "verified"
                target = next_status(status, "verified" if verified else "verification_failed")
                if verified and (
                    not row["has_credentials"] or (spec.needs_ref_to_verify and not row["ref_set"])
                ):
                    raise InvalidValue("verification needs the credential reference first")
                status_reason = None if verified else (reason or "verification_failed")
                cur.execute(
                    f"UPDATE {spec.table} SET status=%s, status_changed_at=%s, "  # noqa: S608
                    "status_reason=%s WHERE tenant_id=%s AND id=%s",
                    (target, now, status_reason, tenant_id, connection_id),
                )
                self._audit(
                    cur,
                    tenant_id=tenant_id,
                    actor_id=None,
                    action="connection.verified" if verified else "connection.failed",
                    connector=connector,
                    connection_id=connection_id,
                    diff={
                        "store_id": str(row["store_id"]),
                        "provider": str(row["provider"]),
                        "from": status,
                        "to": target,
                        "actor": _VERIFIER_ACTOR,
                        "reason": status_reason,
                    },
                )
                record = self._record(cur, spec, connector, tenant_id, connection_id)
        return ConnectionChange(record, "verified" if verified else "failed")

    # --- 내부 -------------------------------------------------------------------------------

    @staticmethod
    def _select(spec: _Spec) -> str:
        return (
            "SELECT id, store_id, "  # noqa: S608
            f"{spec.provider_col} AS provider, status, {spec.ref_col} AS ref, "
            f"({spec.ref_col} IS NOT NULL) AS ref_set, "
            f"({spec.credential_col} IS NOT NULL) AS has_credentials, "
            "connected_at, status_changed_at, revoked_at, status_reason "
            f"FROM {spec.table}"
        )

    def _lock(self, cur: Any, spec: _Spec, tenant_id: str, connection_id: str) -> dict[str, Any]:
        cur.execute(
            self._select(spec) + " WHERE tenant_id=%s AND id=%s FOR UPDATE",
            (tenant_id, connection_id),
        )
        row = cur.fetchone()
        if row is None:
            # RLS 가 가린 다른 테넌트의 행도 같은 결과다. 존재 여부를 알리지 않는다.
            raise ConnectionNotFound("connection not found")
        return dict(row)

    def _record(
        self, cur: Any, spec: _Spec, connector: ConnectorKind, tenant_id: str, connection_id: str
    ) -> ConnectionRecord:
        return self._to_record(connector, self._lock(cur, spec, tenant_id, connection_id))

    @staticmethod
    def _to_record(connector: ConnectorKind, row: dict[str, Any]) -> ConnectionRecord:
        status: ConnectionStatus = row["status"]
        return ConnectionRecord(
            connector=connector,
            connection_id=str(row["id"]),
            store_id=str(row["store_id"]),
            provider=str(row["provider"]),
            status=status,
            external_ref_set=bool(row["ref_set"]),
            configured_at=row["connected_at"],
            status_changed_at=row["status_changed_at"] or row["connected_at"],
            revoked_at=row["revoked_at"],
            status_reason=row["status_reason"],
            next_action=next_action(status),
        )

    @staticmethod
    def _require_ref_free(
        cur: Any,
        spec: _Spec,
        tenant_id: str,
        provider: str,
        external_ref: str | None,
        *,
        exclude_id: str,
    ) -> None:
        if external_ref is None:
            return
        cur.execute(
            f"SELECT 1 FROM {spec.table} WHERE tenant_id=%s AND {spec.provider_col}=%s "  # noqa: S608
            f"AND {spec.ref_col}=%s AND status<>'revoked' AND id<>%s LIMIT 1",
            (tenant_id, provider, external_ref, exclude_id),
        )
        if cur.fetchone() is not None:
            raise ExternalRefInUse("another store already uses this number")

    @staticmethod
    def _insert(
        cur: Any,
        spec: _Spec,
        tenant_id: str,
        connection_id: str,
        store_id: str,
        provider: str,
        external_ref: str | None,
        consent_version: str,
        now: datetime,
    ) -> None:
        if spec.table == "pos_connections":
            cur.execute(
                "INSERT INTO pos_connections(id,tenant_id,store_id,provider,merchant_ref,"
                "credential_ref,consent_version,status,connected_at,status_changed_at) "
                "VALUES (%s,%s,%s,%s,%s,NULL,%s,'pending',%s,%s)",
                (
                    connection_id,
                    tenant_id,
                    store_id,
                    provider,
                    external_ref,
                    consent_version,
                    now,
                    now,
                ),
            )
        else:
            # 리뷰 연결의 동의는 불리언이다. 동의 버전은 감사 기록에 남는다.
            cur.execute(
                "INSERT INTO review_connections(id,tenant_id,store_id,platform,account_ref,"
                "webhook_secret_ref,consent_granted,status,connected_at,status_changed_at) "
                "VALUES (%s,%s,%s,%s,%s,NULL,true,'pending',%s,%s)",
                (connection_id, tenant_id, store_id, provider, external_ref, now, now),
            )

    @staticmethod
    def _reconnect(
        cur: Any,
        spec: _Spec,
        tenant_id: str,
        connection_id: str,
        external_ref: str | None,
        consent_version: str,
        now: datetime,
    ) -> None:
        if spec.table == "pos_connections":
            cur.execute(
                "UPDATE pos_connections SET status='pending', revoked_at=NULL, "
                "status_reason=NULL, status_changed_at=%s, merchant_ref=%s, consent_version=%s "
                "WHERE tenant_id=%s AND id=%s",
                (now, external_ref, consent_version, tenant_id, connection_id),
            )
        else:
            cur.execute(
                "UPDATE review_connections SET status='pending', revoked_at=NULL, "
                "status_reason=NULL, status_changed_at=%s, account_ref=%s, consent_granted=true "
                "WHERE tenant_id=%s AND id=%s",
                (now, external_ref, tenant_id, connection_id),
            )

    @staticmethod
    def _audit(
        cur: Any,
        *,
        tenant_id: str,
        actor_id: str | None,
        action: str,
        connector: str,
        connection_id: str,
        diff: dict[str, Any],
    ) -> None:
        cur.execute(
            "INSERT INTO audit_log(id,tenant_id,actor_id,action,target,ts,diff_ref) "
            "VALUES (%s,%s,%s,%s,%s,clock_timestamp(),%s)",
            (
                str(uuid4()),
                tenant_id,
                _actor_uuid(actor_id) if actor_id else None,
                action,
                f"{connector}:{connection_id}",
                json.dumps(diff, ensure_ascii=False, sort_keys=True),
            ),
        )
