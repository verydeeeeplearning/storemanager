"""Server-owned curation of store-scoped golden evaluation inputs.

The caller supplies only case metadata and the expected output reference.  The
input reference is derived from the active capability sensor under an
authenticated, store-scoped RuntimeIdentity and is never accepted from an API
client.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, cast
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row
from src.domain.entities.phase2_foundations import VersionBundle
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RuntimeIdentity, SensorPort, TenantScope
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.evaluation.runtime_eval import (
    GoldenTrajectoryCase,
    PostgresGoldenEvalRunner,
)
from src.infrastructure.evaluation.shadow_runtime import golden_observation_ref
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver

_ADMIN_ROLES = frozenset({"owner", "hq_admin"})
_BUNDLE_FIELDS = (
    "graph_version",
    "executable_digest",
    "prompt_version",
    "agent_version",
    "tool_registry_version",
    "model_policy_version",
    "policy_version",
    "okf_commit_sha",
    "ruleset_version",
)


@dataclass(frozen=True)
class GoldenCaseCurationResult:
    """Safe API projection; the server-derived input reference is not exposed."""

    case_id: str
    dataset_id: str
    capability: str
    case_key: str
    store_id: str
    expected_output_ref: str
    required_events: tuple[str, ...]
    input_ref_acl: str


class PostgresGoldenCaseCurator:
    """Create immutable golden cases from the active tenant/store sensor projection."""

    def __init__(
        self,
        conn_factory: Any,
        *,
        sensor_resolver: Callable[[str], SensorPort | None],
        case_registry: PostgresGoldenEvalRunner,
        artifact_resolver: RuntimeArtifactResolver,
    ) -> None:
        self._connect = conn_factory
        self._sensors = sensor_resolver
        self._cases = case_registry
        self._artifacts = artifact_resolver

    def curate(
        self,
        *,
        tenant_id: str,
        actor_id: str,
        actor_role: str,
        actor_store_id: str | None,
        dataset_id: str,
        case_key: str,
        store_id: str,
        expected_output_ref: str,
        required_events: Sequence[str],
    ) -> GoldenCaseCurationResult:
        if actor_role not in _ADMIN_ROLES:
            raise PermissionDenied("tenant admin role is required")
        if not tenant_id or not actor_id or not dataset_id or not case_key or not store_id:
            raise InvalidValue("golden case curation identity and keys are required")
        events = tuple(required_events)
        identity = self._runtime_identity(
            tenant_id=tenant_id,
            actor_id=actor_id,
            actor_role=actor_role,
            actor_store_id=actor_store_id,
            dataset_id=dataset_id,
            case_key=case_key,
            store_id=store_id,
        )
        sensor = self._sensors(identity["capability"])
        if sensor is None:
            raise InvalidValue("golden case capability has no active sensor")
        observation = sensor.observe(
            identity["runtime"], cast(TenantScope, GucTenantScope(tenant_id))
        )
        if observation.capability != identity["capability"]:
            raise InvalidValue("active sensor returned a different capability")
        input_ref = golden_observation_ref(observation)
        try:
            cases = self._cases.register_cases(
                tenant_id=tenant_id,
                dataset_id=dataset_id,
                cases=((case_key, store_id, input_ref, expected_output_ref, events),),
            )
        except ValueError as exc:
            raise InvalidValue(str(exc)) from exc
        case = cases[0]
        return self._result(dataset_id, identity["capability"], case)

    def _runtime_identity(
        self,
        *,
        tenant_id: str,
        actor_id: str,
        actor_role: str,
        actor_store_id: str | None,
        dataset_id: str,
        case_key: str,
        store_id: str,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT store_id::text FROM tenant_memberships "
                    "WHERE tenant_id=%s AND user_id=%s AND role=%s AND status='active' "
                    "FOR SHARE",
                    (tenant_id, actor_id, actor_role),
                )
                membership = cur.fetchone()
                if membership is None:
                    raise PermissionDenied("active tenant admin membership is required")
                membership_store = membership["store_id"]
                if membership_store is not None:
                    if actor_store_id != membership_store:
                        raise PermissionDenied(
                            "authenticated store scope differs from membership"
                        )
                    if membership_store != store_id:
                        raise PermissionDenied(
                            "golden case store is outside the admin store scope"
                        )
                cur.execute(
                    "SELECT capability FROM eval_datasets WHERE tenant_id=%s AND id=%s "
                    "AND redacted=true AND tombstoned_at IS NULL FOR SHARE",
                    (tenant_id, dataset_id),
                )
                dataset = cur.fetchone()
                if dataset is None:
                    raise InvalidValue("golden cases require an active redacted dataset")
                capability = str(dataset["capability"])
                cur.execute(
                    "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
                    (tenant_id, store_id),
                )
                if cur.fetchone() is None:
                    raise PermissionDenied("golden case store is outside the tenant scope")
                cur.execute(
                    "SELECT version,model_name,version_bundle FROM model_versions "
                    "WHERE tenant_id=%s AND capability=%s AND status='known_good' "
                    "AND traffic_percent>0 ORDER BY created_at DESC,id DESC LIMIT 2",
                    (tenant_id, capability),
                )
                versions = cur.fetchall()
                if len(versions) != 1:
                    raise InvalidValue(
                        "golden curation requires exactly one live known-good runtime"
                    )
                version = versions[0]
        bundle_value = version["version_bundle"]
        if not isinstance(bundle_value, dict):
            raise InvalidValue("active runtime version bundle is invalid")
        try:
            bundle = {field: str(bundle_value[field]) for field in _BUNDLE_FIELDS}
        except (KeyError, TypeError) as exc:
            raise InvalidValue("active runtime version bundle is incomplete") from exc
        try:
            self._artifacts.require_bundle(
                capability,
                VersionBundle(**bundle),
                model_name=str(version["model_name"]),
                artifact_ref=str(version["version"]),
            )
        except VersionUnavailable as exc:
            raise InvalidValue("active known-good runtime artifact is unavailable") from exc
        identity_seed = uuid5(
            NAMESPACE_URL,
            f"store-os:golden-curation:{tenant_id}:{dataset_id}:{case_key}:{store_id}",
        )
        identity_ref = f"golden-curation:{identity_seed}"
        runtime = RuntimeIdentity(
            tenant_id=tenant_id,
            store_id=store_id,
            actor_id=actor_id,
            actor_role=actor_role,
            session_id=f"{identity_ref}:session",
            thread_id=f"{identity_ref}:thread",
            run_id=f"{identity_ref}:run",
            trace_id=f"{identity_ref}:trace",
            event_id=f"{identity_ref}:event",
            idempotency_key=identity_ref,
            graph_version=bundle["graph_version"],
            executable_digest=bundle["executable_digest"],
            prompt_version=bundle["prompt_version"],
            agent_version=bundle["agent_version"],
            model_name=str(version["model_name"]),
            tool_registry_version=bundle["tool_registry_version"],
            model_policy_version=bundle["model_policy_version"],
            policy_version=bundle["policy_version"],
            okf_commit_sha=bundle["okf_commit_sha"],
            ruleset_version=bundle["ruleset_version"],
            auth_type="on_behalf_of",
            caller_actor_id=actor_id,
        )
        return {"capability": capability, "runtime": runtime}

    @staticmethod
    def _result(
        dataset_id: str, capability: str, case: GoldenTrajectoryCase
    ) -> GoldenCaseCurationResult:
        return GoldenCaseCurationResult(
            case_id=case.case_id,
            dataset_id=dataset_id,
            capability=capability,
            case_key=case.case_key,
            store_id=case.store_id,
            expected_output_ref=case.expected_output_ref,
            required_events=case.required_events,
            input_ref_acl=case.input_ref_acl,
        )
