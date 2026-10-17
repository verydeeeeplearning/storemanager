"""RLS-scoped append-only persistence for PLAN_40 delegation policy."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.services.delegation_policy import (
    CompiledDelegationPolicy,
    DelegationPolicyVersion,
    DelegationScope,
    SafetyDenyOverlay,
    compile_delegation_policy,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]


class DelegationPolicyConflict(RuntimeError):
    """The requested version or idempotency binding no longer matches."""


def _decode(row: dict[str, Any]) -> DelegationPolicyVersion:
    return DelegationPolicyVersion(
        policy_id=str(row["policy_id"]),
        tenant_id=str(row["tenant_id"]),
        scope_kind=DelegationScope(row["scope_kind"]),
        store_id=str(row["store_id"]) if row["store_id"] is not None else None,
        feature_id=row["feature_id"],
        version=int(row["version"]),
        goal=row["goal"],
        thresholds=row["thresholds"],
        digest_schedule=tuple(row["digest_schedule"]),
        escalation_chain=tuple(row["escalation_chain"]),
        allowed_a0_actions=tuple(row["allowed_a0_actions"]),
        a1_bundle_limits=row["a1_bundle_limits"],
        forbidden_actions=tuple(row["forbidden_actions"]),
        retention_days=row["retention_days"],
        effective_from=row["effective_from"],
        expires_at=row["expires_at"],
        created_by=row["created_by"],
        approved_by=row["approved_by"],
        supersedes_version=row["supersedes_version"],
        canonical_json=row["canonical_json"],
        canonical_hash=row["canonical_hash"],
    )


def _scope_lock(policy: DelegationPolicyVersion) -> str:
    return ":".join(
        (
            policy.tenant_id,
            policy.scope_kind.value,
            policy.store_id or "*",
            policy.feature_id or "*",
        )
    )


class PostgresDelegationPolicyRepository:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def create_version(
        self,
        policy: DelegationPolicyVersion,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        scope: GucTenantScope,
    ) -> tuple[DelegationPolicyVersion, bool]:
        if policy.tenant_id != str(scope.tenant_id):
            raise CrossTenantAccess("delegation policy tenant scope mismatch")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.create_version_in_cursor(
                    cur,
                    policy,
                    expected_version=expected_version,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                )

    @staticmethod
    def create_version_in_cursor(
        cur: Any,
        policy: DelegationPolicyVersion,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
    ) -> tuple[DelegationPolicyVersion, bool]:
        """Append one version inside the caller's transaction (same RLS scope, same CAS).

        A caller that must commit another record atomically with the version uses this and
        owns the transaction and the tenant scope. `create_version` wraps it for the usual case.
        """

        if expected_version < 0 or policy.version != expected_version + 1:
            raise DelegationPolicyConflict("delegation policy version CAS mismatch")
        if len(idempotency_key) < 8 or not idempotency_key.strip():
            raise InvalidValue("idempotency_key must be at least 8 characters")
        if len(request_hash) != 64 or any(c not in "0123456789abcdef" for c in request_hash):
            raise InvalidValue("request_hash must be a lowercase sha256")

        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"{policy.tenant_id}:delegation-idem:{idempotency_key}",),
        )
        cur.execute(
            "SELECT * FROM delegation_policy_versions WHERE tenant_id=%s AND idempotency_key=%s",
            (policy.tenant_id, idempotency_key),
        )
        replay = cur.fetchone()
        if replay is not None:
            if replay["request_hash"] != request_hash:
                raise DelegationPolicyConflict("idempotency key was rebound")
            return _decode(replay), True

        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (_scope_lock(policy),),
        )
        cur.execute(
            "SELECT version,policy_id::text FROM delegation_policy_versions "
            "WHERE tenant_id=%s AND scope_kind=%s "
            "AND store_id IS NOT DISTINCT FROM %s "
            "AND feature_id IS NOT DISTINCT FROM %s "
            "ORDER BY version DESC LIMIT 1",
            (
                policy.tenant_id,
                policy.scope_kind.value,
                policy.store_id,
                policy.feature_id,
            ),
        )
        current = cur.fetchone()
        current_version = int(current["version"]) if current else 0
        if current_version != expected_version:
            raise DelegationPolicyConflict("delegation policy version CAS mismatch")
        if current is not None and current["policy_id"] != policy.policy_id:
            raise DelegationPolicyConflict("delegation policy stream identity changed")

        row_id = str(uuid5(NAMESPACE_URL, f"{policy.policy_id}:v{policy.version}"))
        cur.execute(
            "INSERT INTO delegation_policy_versions("
            "id,tenant_id,policy_id,scope_kind,store_id,feature_id,version,goal,"
            "thresholds,digest_schedule,escalation_chain,allowed_a0_actions,"
            "a1_bundle_limits,forbidden_actions,retention_days,effective_from,"
            "expires_at,created_by,approved_by,supersedes_version,canonical_json,"
            "canonical_hash,request_hash,idempotency_key) VALUES ("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s::jsonb,%s,%s,%s,"
            "%s,%s,%s,%s,%s::jsonb,%s,%s,%s) RETURNING *",
            (
                row_id,
                policy.tenant_id,
                policy.policy_id,
                policy.scope_kind.value,
                policy.store_id,
                policy.feature_id,
                policy.version,
                policy.goal,
                json.dumps(policy.canonical_json["thresholds"], separators=(",", ":")),
                list(policy.digest_schedule),
                list(policy.escalation_chain),
                list(policy.allowed_a0_actions),
                json.dumps(policy.canonical_json["a1_bundle_limits"], separators=(",", ":")),
                list(policy.forbidden_actions),
                policy.retention_days,
                policy.effective_from,
                policy.expires_at,
                policy.created_by,
                policy.approved_by,
                policy.supersedes_version,
                json.dumps(
                    policy.canonical_json,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                ),
                policy.canonical_hash,
                request_hash,
                idempotency_key,
            ),
        )
        inserted = cur.fetchone()
        if inserted is None:  # pragma: no cover - RETURNING is contractual
            raise DelegationPolicyConflict("delegation policy insert returned no row")
        return _decode(inserted), False

    @staticmethod
    def latest_version_in_cursor(
        cur: Any,
        *,
        tenant_id: str,
        scope_kind: DelegationScope,
        store_id: str | None,
        feature_id: str | None,
    ) -> DelegationPolicyVersion | None:
        """The newest version of one exact policy stream, or None when it has no version."""

        cur.execute(
            "SELECT * FROM delegation_policy_versions WHERE tenant_id=%s AND scope_kind=%s "
            "AND store_id IS NOT DISTINCT FROM %s AND feature_id IS NOT DISTINCT FROM %s "
            "ORDER BY version DESC LIMIT 1",
            (tenant_id, scope_kind.value, store_id, feature_id),
        )
        row = cur.fetchone()
        return _decode(row) if row is not None else None

    def list_versions(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        feature_id: str | None,
        scope: GucTenantScope,
        limit: int = 200,
    ) -> tuple[DelegationPolicyVersion, ...]:
        if tenant_id != str(scope.tenant_id):
            raise CrossTenantAccess("delegation policy tenant scope mismatch")
        clauses = ["tenant_id=%s"]
        params: list[Any] = [tenant_id]
        if store_id is not None:
            clauses.append("(store_id IS NULL OR store_id=%s)")
            params.append(store_id)
        if feature_id is not None:
            clauses.append("(feature_id IS NULL OR feature_id=%s)")
            params.append(feature_id)
        params.append(limit)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM delegation_policy_versions WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY created_at DESC,id DESC LIMIT %s",
                    params,
                )
                return tuple(_decode(row) for row in cur.fetchall())

    def compile(
        self,
        *,
        tenant_id: str,
        store_id: str | None,
        feature_id: str,
        now: datetime,
        scope: GucTenantScope,
        platform_hard_denies: frozenset[str] = frozenset(),
    ) -> CompiledDelegationPolicy:
        if tenant_id != str(scope.tenant_id):
            raise CrossTenantAccess("delegation policy tenant scope mismatch")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.compile_from_cursor(
                    cur,
                    tenant_id=tenant_id,
                    store_id=store_id,
                    feature_id=feature_id,
                    now=now,
                    platform_hard_denies=platform_hard_denies,
                )

    @staticmethod
    def compile_from_cursor(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str | None,
        feature_id: str,
        now: datetime,
        platform_hard_denies: frozenset[str] = frozenset(),
    ) -> CompiledDelegationPolicy:
        cur.execute(
            "SELECT * FROM (SELECT DISTINCT ON (scope_kind,store_id,feature_id) * "
            "FROM delegation_policy_versions WHERE tenant_id=%s AND effective_from<=%s "
            "ORDER BY scope_kind,store_id,feature_id,version DESC) current "
            "WHERE expires_at IS NULL OR %s<expires_at",
            (tenant_id, now, now),
        )
        policies = tuple(_decode(row) for row in cur.fetchall())
        cur.execute(
            "SELECT revocation_epoch,forbidden_actions FROM delegation_policy_revocations "
            "WHERE tenant_id=%s ORDER BY revocation_epoch DESC LIMIT 1",
            (tenant_id,),
        )
        revocation = cur.fetchone()
        overlay = SafetyDenyOverlay(
            tuple(revocation["forbidden_actions"]) if revocation else (),
            int(revocation["revocation_epoch"]) if revocation else 0,
        )
        return compile_delegation_policy(
            tenant_id=tenant_id,
            store_id=store_id,
            feature_id=feature_id,
            policies=policies,
            platform_hard_denies=platform_hard_denies,
            safety_overlay=overlay,
            now=now,
        )

    @staticmethod
    def compile_for_effect_from_cursor(
        cur: Any,
        *,
        tenant_id: str,
        store_id: str | None,
        feature_id: str,
        now: datetime,
        platform_hard_denies: frozenset[str] = frozenset(),
    ) -> CompiledDelegationPolicy:
        """Compile the policy a real effect depends on and keep revocation behind that effect.

        A plain compile reads and returns. A revocation that commits between that read and the
        effect's own write leaves an effect that happened after the owner took the delegation
        back. This variant holds shared locks on every stream the compile reads until the
        caller's transaction ends, so a revocation (which takes the exclusive stream lock)
        commits either before this read or after the effect.

        The caller must write the effect in the same transaction. Locks are taken in sorted
        order and only shared, so effects never wait on each other and cannot deadlock.
        """

        for key in effect_serialization_keys(tenant_id, store_id, feature_id):
            cur.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,0))", (key,))
        return PostgresDelegationPolicyRepository.compile_from_cursor(
            cur,
            tenant_id=tenant_id,
            store_id=store_id,
            feature_id=feature_id,
            now=now,
            platform_hard_denies=platform_hard_denies,
        )


def effect_serialization_keys(
    tenant_id: str, store_id: str | None, feature_id: str
) -> tuple[str, ...]:
    """Advisory lock keys of every policy stream that can change a (store, feature) compile.

    The stream keys match `_scope_lock`, so a writer's exclusive lock collides with these.
    The safety overlay's key is the one its append trigger takes.
    """

    streams = (
        (DelegationScope.TENANT, None, None),
        (DelegationScope.STORE, store_id, None),
        (DelegationScope.FEATURE, None, feature_id),
        (DelegationScope.STORE_FEATURE, store_id, feature_id),
    )
    keys = [
        ":".join((tenant_id, scope.value, store or "*", feature or "*"))
        for scope, store, feature in streams
    ]
    keys.append(f"{tenant_id}:delegation-revocation")
    return tuple(sorted(keys))


__all__ = [
    "DelegationPolicyConflict",
    "PostgresDelegationPolicyRepository",
]
