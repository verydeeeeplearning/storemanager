"""Run-local model budget reservation and measured settlement (PLAN_39 M0.2)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from threading import Lock
from typing import Any, cast
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import (
    ModelBudgetReservation,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    RuntimeIdentity,
    TokenBudget,
)
from src.domain.services.model_pricing import estimate_cost_krw
from src.domain.value_objects.decision import DECISION_MODEL, DECISION_PROVIDER
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.model.budget_reconciliation import (
    PostgresModelBudgetReconciliation,
    run_reservation_key,
)
from src.infrastructure.model.monthly_budget import (
    reserve_monthly_budget_from_cursor,
    settle_monthly_budget_from_cursor,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]
_Caps = tuple[int, int, int]
_DEEP_AGENT_LEASE_PREFIX = "deep-agent:"


@dataclass
class _Record:
    caps: _Caps
    budget_policy_version: str
    estimator_version: str
    reserved: _Caps
    identity: RuntimeIdentity
    policy: PolicySnapshot
    model_name: str
    usage: ModelUsage | None = None
    reported_usage: ModelUsage | None = None


_MODEL_CALLABLE_STATUSES = frozenset(
    {
        RunStatus.CREATED.value,
        RunStatus.CONTEXT_LOADING.value,
        RunStatus.PLANNING.value,
        RunStatus.RUNNING.value,
        RunStatus.RESUMING.value,
    }
)
_DELEGATED_PARENT_STATUSES = _MODEL_CALLABLE_STATUSES


def _caps(budget: TokenBudget) -> _Caps:
    return (budget.max_input_tokens, budget.max_output_tokens, budget.max_cost_krw)


def _policy_caps(policy: PolicySnapshot) -> _Caps | None:
    names = ("max_input_tokens", "max_output_tokens", "max_cost_krw")
    values = tuple(policy.budget_caps.get(name) for name in names)
    if all(type(value) is int for value in values):
        return values  # type: ignore[return-value]
    return None


def _valid_amounts(*values: int) -> bool:
    return all(type(value) is int and value >= 0 for value in values)


def _usage_tuple(usage: ModelUsage) -> tuple[int, int, int, str, int]:
    required = (
        "input_tokens",
        "output_tokens",
        "estimated_cost_krw",
        "model_name",
        "latency_ms",
    )
    if any(name not in usage for name in required):
        raise ValueError("model usage is incomplete")
    counters = (
        usage["input_tokens"],
        usage["output_tokens"],
        usage["estimated_cost_krw"],
        usage["latency_ms"],
    )
    if (
        not _valid_amounts(*counters)
        or usage["input_tokens"] == 0
        or not isinstance(usage["model_name"], str)
        or not usage["model_name"]
    ):
        raise ValueError("model usage is invalid")
    expected_cost = estimate_cost_krw(
        usage["model_name"], usage["input_tokens"], usage["output_tokens"]
    )
    if usage["estimated_cost_krw"] != expected_cost:
        raise ValueError("model usage cost does not match frozen pricing")
    return (*counters[:3], usage["model_name"], counters[3])


def _usage_evidence(usage: ModelUsage) -> tuple[str, str]:
    if "usage_provenance" not in usage or "usage_estimator_version" not in usage:
        raise ValueError("model usage estimator evidence missing")
    provenance = usage["usage_provenance"]
    estimator_version = usage["usage_estimator_version"]
    if not isinstance(provenance, str) or provenance not in {"measured", "estimated"}:
        raise ValueError("model usage provenance is invalid")
    if not isinstance(estimator_version, str) or not estimator_version.strip():
        raise ValueError("model usage estimator evidence missing")
    return provenance, estimator_version


def _charged_usage(usage: ModelUsage, reserved: _Caps) -> ModelUsage:
    """Keep measured values exact; estimated values cannot release a reservation."""
    provenance, _ = _usage_evidence(usage)
    charged = ModelUsage(**usage)
    if provenance == "estimated":
        charged["input_tokens"] = max(usage["input_tokens"], reserved[0])
        charged["output_tokens"] = max(usage["output_tokens"], reserved[1])
        repriced = estimate_cost_krw(
            usage["model_name"], charged["input_tokens"], charged["output_tokens"]
        )
        charged["estimated_cost_krw"] = max(repriced, reserved[2])
    return charged


def _charged_tuple(usage: ModelUsage) -> tuple[int, int, int, str, int]:
    """Serialize an internally charged usage after reported usage was validated."""

    return (
        usage["input_tokens"],
        usage["output_tokens"],
        usage["estimated_cost_krw"],
        usage["model_name"],
        usage["latency_ms"],
    )


def _reservation_amounts(
    estimated_input_tokens: int,
    reserved_output_tokens: int,
    reserved_cost_krw: int,
) -> _Caps | None:
    values = (estimated_input_tokens, reserved_output_tokens, reserved_cost_krw)
    return values if _valid_amounts(*values) else None


def _deep_agent_lease(value: str) -> tuple[str, str] | None:
    if not value.startswith(_DEEP_AGENT_LEASE_PREFIX):
        return None
    parts = value.split(":", 2)
    if len(parts) != 3 or not parts[2] or len(parts[2]) > 120:
        return None
    try:
        job_id = str(UUID(parts[1]))
    except ValueError:
        return None
    return job_id, parts[2]


def _request_model(request: ModelRequest, policy: PolicySnapshot) -> str | None:
    """Resolve the provider model from the frozen policy, never caller text."""
    identity = request.identity
    if not identity.model_name or identity.model_name not in policy.allowed_models:
        return None
    if request.model_route == "identity":
        return identity.model_name
    if request.model_route == "embedding":
        provider = policy.embedding_provider
        model = policy.embedding_model
        if (
            provider
            and model
            and provider in request.provider_allowlist
            and provider in policy.provider_allowlist
        ):
            return model
    if request.model_route == "decision":
        # Decisions API 는 지원 모델이 하나다. 정책이 그 모델과 provider 를 허용할 때만 푼다.
        provider = DECISION_PROVIDER
        if (
            DECISION_MODEL in policy.allowed_models
            and provider in request.provider_allowlist
            and provider in policy.provider_allowlist
        ):
            return DECISION_MODEL
    if request.model_route == "review":
        # 근거 대조 비용은 **review 모델에 귀속**한다 (PLAN_46 Phase 3). identity로 달면
        # 후보마다 도는 reasoner 지출이 판정 모델 비용에 섞여 어느 쪽이 비싼지 못 본다.
        provider = policy.review_provider
        model = policy.review_model
        if (
            provider
            and model
            and model in policy.allowed_models
            and model != identity.model_name
            and provider in request.provider_allowlist
            and provider in policy.provider_allowlist
        ):
            return model
    return None


class InMemoryModelBudgetLedger:
    """Thread-safe contract twin used outside the durable runtime composition."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._records: dict[tuple[str, str, str], _Record] = {}

    def reserve(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
        *,
        estimator_version: str,
        estimated_input_tokens: int,
        reserved_output_tokens: int,
        reserved_cost_krw: int,
    ) -> ModelBudgetReservation:
        reserved = _reservation_amounts(
            estimated_input_tokens, reserved_output_tokens, reserved_cost_krw
        )
        requested_caps = _caps(budget)
        frozen_caps = _policy_caps(policy)
        caps = frozen_caps or requested_caps
        if (
            reserved is None
            or not isinstance(estimator_version, str)
            or not estimator_version.strip()
            or not _valid_amounts(*requested_caps, *caps)
            or any(value > limit for value, limit in zip(reserved, requested_caps, strict=True))
            or any(requested > cap for requested, cap in zip(requested_caps, caps, strict=True))
            or (bool(policy.budget_caps) and frozen_caps is None)
        ):
            return ModelBudgetReservation(False, "invalid model budget reservation")
        identity = request.identity
        selected_model = _request_model(request, policy)
        if (
            selected_model is None
            or identity.tenant_id != policy.tenant_id
            or (
                identity.policy_version != policy.policy_version
                or identity.model_policy_version != policy.model_policy_version
            )
        ):
            return ModelBudgetReservation(False, "model budget policy mismatch")
        key = (identity.tenant_id, identity.run_id, request.request_id)
        run_key = key[:2]
        with self._lock:
            if key in self._records:
                return ModelBudgetReservation(False, "model budget request already reserved")
            if frozen_caps is None:
                # Legacy/non-run callers have no authoritative cumulative cap. Their TokenBudget is
                # a per-call remaining slice; retain duplicate/crash protection without inventing
                # a run cap.
                self._records[key] = _Record(
                    caps=caps,
                    budget_policy_version=policy.budget_policy_version,
                    estimator_version=estimator_version,
                    reserved=reserved,
                    identity=identity,
                    policy=policy,
                    model_name=selected_model,
                )
                return ModelBudgetReservation(True)
            records = [
                record for current, record in self._records.items() if current[:2] == run_key
            ]
            if any(
                record.caps != caps
                or record.budget_policy_version != policy.budget_policy_version
                or record.identity != identity
                or record.policy != policy
                for record in records
            ):
                return ModelBudgetReservation(False, "model budget policy mismatch")
            totals = [0, 0, 0]
            for record in records:
                values = (
                    (
                        record.usage["input_tokens"],
                        record.usage["output_tokens"],
                        record.usage["estimated_cost_krw"],
                    )
                    if record.usage is not None
                    else record.reserved
                )
                totals = [total + value for total, value in zip(totals, values, strict=True)]
            if any(
                total + value > cap
                for total, value, cap in zip(totals, reserved, caps, strict=True)
            ):
                return ModelBudgetReservation(False, "remaining model budget exhausted")
            self._records[key] = _Record(
                caps=caps,
                budget_policy_version=policy.budget_policy_version,
                estimator_version=estimator_version,
                reserved=reserved,
                identity=identity,
                policy=policy,
                model_name=selected_model,
            )
            return ModelBudgetReservation(True)

    def settle(self, request: ModelRequest, usage: ModelUsage) -> None:
        _usage_tuple(usage)
        evidence = _usage_evidence(usage)
        identity = request.identity
        key = (identity.tenant_id, identity.run_id, request.request_id)
        with self._lock:
            record = self._records.get(key)
            if record is None:
                raise ValueError("model budget reservation missing")
            if record.identity != request.identity or usage["model_name"] != record.model_name:
                raise ValueError("model budget identity mismatch")
            if record.usage is None:
                record.reported_usage = ModelUsage(**usage)
                record.usage = _charged_usage(usage, record.reserved)
            elif record.reported_usage is None or (
                _usage_tuple(record.reported_usage) != _usage_tuple(usage)
                or _usage_evidence(record.reported_usage) != evidence
            ):
                raise ValueError("model budget already settled with different usage")

    def discard_unsettled(self, request: ModelRequest) -> None:
        """Rollback a local reservation when a durable monthly admission fails.

        The durable runless source is the authority.  Removing only an
        un-settled in-memory record lets a transient monthly denial be retried
        without making the process-local duplicate guard lie about a provider
        call that never happened.
        """

        identity = request.identity
        key = (identity.tenant_id, identity.run_id, request.request_id)
        with self._lock:
            record = self._records.get(key)
            if record is not None and record.usage is None:
                del self._records[key]


class PostgresModelBudgetLedger:
    """Atomic reservation/settlement serialized by the owning graph_runs row."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._reconciliation = PostgresModelBudgetReconciliation(conn_factory)

    def mark_unknown(
        self,
        request: ModelRequest,
        *,
        reason_code: str,
        usage: Mapping[str, Any] | None = None,
    ) -> None:
        """Persist a provider or settlement uncertainty marker for this run call."""

        self._reconciliation.mark_unknown(
            tenant_id=request.identity.tenant_id,
            source="run",
            reservation_key=run_reservation_key(request.identity.run_id, request.request_id),
            reason_code=reason_code,
            usage=usage,
        )

    def reserve(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
        *,
        estimator_version: str,
        estimated_input_tokens: int,
        reserved_output_tokens: int,
        reserved_cost_krw: int,
    ) -> ModelBudgetReservation:
        reserved = _reservation_amounts(
            estimated_input_tokens, reserved_output_tokens, reserved_cost_krw
        )
        requested_caps = _caps(budget)
        if (
            reserved is None
            or not isinstance(estimator_version, str)
            or not estimator_version.strip()
            or not _valid_amounts(*requested_caps)
            or any(value > limit for value, limit in zip(reserved, requested_caps, strict=True))
        ):
            return ModelBudgetReservation(False, "invalid model budget reservation")
        identity = request.identity
        selected_model = _request_model(request, policy)
        if selected_model is None:
            return ModelBudgetReservation(False, "model budget policy mismatch")
        lease_owner = getattr(request, "lease_owner", None)
        run_version = getattr(request, "run_version", None)
        if (
            not isinstance(lease_owner, str)
            or not lease_owner.strip()
            or type(run_version) is not int
            or run_version < 0
        ):
            return ModelBudgetReservation(False, "run claim mismatch")
        delegated_claim = _deep_agent_lease(lease_owner)
        if lease_owner.startswith(_DEEP_AGENT_LEASE_PREFIX) and delegated_claim is None:
            return ModelBudgetReservation(False, "run claim mismatch")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT status, lease_owner = %s AND run_version = %s "
                    "AND lease_expires_at > now() AS claim_matches, policy_snapshot, "
                    "runtime_identity = %s AS identity_matches, "
                    "policy_snapshot = %s AS policy_matches FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (
                        lease_owner,
                        run_version,
                        Jsonb(asdict(identity)),
                        Jsonb(asdict(policy)),
                        identity.tenant_id,
                        identity.run_id,
                    ),
                )
                run = cur.fetchone()
                if run is None:
                    return ModelBudgetReservation(False, "run budget ledger unavailable")
                if not run["identity_matches"] or not run["policy_matches"]:
                    return ModelBudgetReservation(False, "model budget policy mismatch")
                deep_agent_job_id: str | None = None
                if delegated_claim is None:
                    if run["status"] not in _MODEL_CALLABLE_STATUSES:
                        return ModelBudgetReservation(False, "run is not model-callable")
                    if not run["claim_matches"]:
                        return ModelBudgetReservation(False, "run claim mismatch")
                else:
                    if run["status"] not in _DELEGATED_PARENT_STATUSES:
                        return ModelBudgetReservation(
                            False, "delegated parent is not model-callable"
                        )
                    deep_agent_job_id, delegated_worker = delegated_claim
                    cur.execute(
                        "SELECT job_id FROM deep_agent_jobs "
                        "WHERE tenant_id=%s AND job_id=%s AND parent_run_id=%s "
                        "AND parent_run_version=%s AND status='running' "
                        "AND lease_owner=%s AND lease_expires_at > now() "
                        "AND deadline_at > now() AND policy_snapshot_hash=%s "
                        "AND graph_version=%s AND prompt_version=%s AND agent_version=%s "
                        "AND model_name=%s AND tool_registry_version=%s "
                        "AND model_policy_version=%s AND policy_version=%s FOR UPDATE",
                        (
                            identity.tenant_id,
                            deep_agent_job_id,
                            identity.run_id,
                            run_version,
                            delegated_worker,
                            policy.snapshot_hash,
                            identity.graph_version,
                            identity.prompt_version,
                            identity.agent_version,
                            identity.model_name,
                            identity.tool_registry_version,
                            identity.model_policy_version,
                            identity.policy_version,
                        ),
                    )
                    if cur.fetchone() is None:
                        return ModelBudgetReservation(False, "deep agent job claim mismatch")
                caps = self._frozen_caps(run["policy_snapshot"], policy, budget)
                if caps is None:
                    return ModelBudgetReservation(False, "model budget policy mismatch")
                cur.execute(
                    "SELECT cap_input_tokens, cap_output_tokens, cap_cost_krw, "
                    "policy_snapshot_hash, budget_policy_version, model_name, estimator_version, "
                    "reserved_input_tokens, reserved_output_tokens, "
                    "reserved_cost_krw, deep_agent_job_id FROM model_budget_reservations "
                    "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
                    (identity.tenant_id, identity.run_id, request.request_id),
                )
                existing = cur.fetchone()
                if existing is not None:
                    same = (
                        tuple(
                            int(existing[name])
                            for name in ("cap_input_tokens", "cap_output_tokens", "cap_cost_krw")
                        )
                        == caps
                        and existing["policy_snapshot_hash"] == policy.snapshot_hash
                        and existing["budget_policy_version"] == policy.budget_policy_version
                        and existing["model_name"] == selected_model
                        and existing["estimator_version"] == estimator_version
                        and (
                            str(existing["deep_agent_job_id"])
                            if existing["deep_agent_job_id"] is not None
                            else None
                        )
                        == deep_agent_job_id
                        and tuple(
                            int(existing[name])
                            for name in (
                                "reserved_input_tokens",
                                "reserved_output_tokens",
                                "reserved_cost_krw",
                            )
                        )
                        == reserved
                    )
                    reason = (
                        "model budget request already reserved"
                        if same
                        else "model budget reservation conflict"
                    )
                    return ModelBudgetReservation(False, reason)
                cur.execute(
                    "SELECT "
                    "COALESCE(SUM(CASE WHEN status='settled' THEN actual_input_tokens "
                    "ELSE reserved_input_tokens END),0) AS input_tokens, "
                    "COALESCE(SUM(CASE WHEN status='settled' THEN actual_output_tokens "
                    "ELSE reserved_output_tokens END),0) AS output_tokens, "
                    "COALESCE(SUM(CASE WHEN status='settled' THEN actual_cost_krw "
                    "ELSE reserved_cost_krw END),0) AS cost_krw "
                    "FROM model_budget_reservations WHERE tenant_id=%s AND run_id=%s",
                    (identity.tenant_id, identity.run_id),
                )
                totals_row = cur.fetchone()
                assert totals_row is not None
                totals = tuple(
                    int(totals_row[name]) for name in ("input_tokens", "output_tokens", "cost_krw")
                )
                if any(
                    total + value > cap
                    for total, value, cap in zip(totals, reserved, caps, strict=True)
                ):
                    return ModelBudgetReservation(False, "remaining model budget exhausted")
                monthly = reserve_monthly_budget_from_cursor(
                    cur,
                    tenant_id=identity.tenant_id,
                    source="run",
                    reservation_key=run_reservation_key(identity.run_id, request.request_id),
                    request_id=request.request_id,
                    purpose=str(request.purpose),
                    run_id=identity.run_id,
                    store_id=identity.store_id,
                    model_name=selected_model,
                    policy=policy,
                    reserved_input_tokens=reserved[0],
                    reserved_output_tokens=reserved[1],
                    reserved_cost_krw=reserved[2],
                )
                if not monthly.allowed:
                    return ModelBudgetReservation(False, monthly.reason)
                cur.execute(
                    "INSERT INTO model_budget_reservations("
                    "tenant_id,run_id,request_id,policy_snapshot_hash,budget_policy_version,model_name,"
                    "estimator_version,"
                    "cap_input_tokens,cap_output_tokens,cap_cost_krw,"
                    "reserved_input_tokens,reserved_output_tokens,reserved_cost_krw,status"
                    ",deep_agent_job_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'reserved',%s)",
                    (
                        identity.tenant_id,
                        identity.run_id,
                        request.request_id,
                        policy.snapshot_hash,
                        policy.budget_policy_version,
                        selected_model,
                        estimator_version,
                        *caps,
                        *reserved,
                        deep_agent_job_id,
                    ),
                )
                return ModelBudgetReservation(True)

    def settle(self, request: ModelRequest, usage: ModelUsage) -> None:
        reported = _usage_tuple(usage)
        provenance, usage_estimator_version = _usage_evidence(usage)
        identity = request.identity
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT runtime_identity = %s AS identity_matches FROM graph_runs "
                    "WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
                    (Jsonb(asdict(identity)), identity.tenant_id, identity.run_id),
                )
                run = cur.fetchone()
                if run is None:
                    raise ValueError("run budget ledger unavailable")
                if not run["identity_matches"]:
                    raise ValueError("model budget identity mismatch")
                cur.execute(
                    "SELECT status, model_name, reserved_input_tokens, reserved_output_tokens, "
                    "reserved_cost_krw, actual_input_tokens, actual_output_tokens, "
                    "actual_cost_krw, actual_model_name, actual_latency_ms, "
                    "reported_input_tokens, reported_output_tokens, reported_cost_krw, "
                    "usage_provenance, usage_estimator_version "
                    "FROM model_budget_reservations "
                    "WHERE tenant_id=%s AND run_id=%s AND request_id=%s FOR UPDATE",
                    (identity.tenant_id, identity.run_id, request.request_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise ValueError("model budget reservation missing")
                if reported[3] != row["model_name"]:
                    raise ValueError("model budget identity mismatch")
                if row["status"] == "settled":
                    stored = (
                        int(row["reported_input_tokens"]),
                        int(row["reported_output_tokens"]),
                        int(row["reported_cost_krw"]),
                        row["actual_model_name"],
                        int(row["actual_latency_ms"]),
                    )
                    stored_evidence = (row["usage_provenance"], row["usage_estimator_version"])
                    if stored != reported or stored_evidence != (
                        provenance,
                        usage_estimator_version,
                    ):
                        raise ValueError("model budget already settled with different usage")
                    return
                reserved = (
                    int(row["reserved_input_tokens"]),
                    int(row["reserved_output_tokens"]),
                    int(row["reserved_cost_krw"]),
                )
                charged = _charged_tuple(_charged_usage(usage, reserved))
                cur.execute(
                    "UPDATE model_budget_reservations SET status='settled', "
                    "actual_input_tokens=%s, actual_output_tokens=%s, actual_cost_krw=%s, "
                    "actual_model_name=%s, actual_latency_ms=%s, "
                    "reported_input_tokens=%s, reported_output_tokens=%s, reported_cost_krw=%s, "
                    "usage_provenance=%s, usage_estimator_version=%s, settled_at=now() "
                    "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
                    (
                        *charged,
                        *reported[:3],
                        provenance,
                        usage_estimator_version,
                        identity.tenant_id,
                        identity.run_id,
                        request.request_id,
                    ),
                )
                settle_monthly_budget_from_cursor(
                    cur,
                    tenant_id=identity.tenant_id,
                    source="run",
                    reservation_key=run_reservation_key(identity.run_id, request.request_id),
                    actual_input_tokens=charged[0],
                    actual_output_tokens=charged[1],
                    actual_cost_krw=charged[2],
                )

    @staticmethod
    def _frozen_caps(stored: Any, policy: PolicySnapshot, budget: TokenBudget) -> _Caps | None:
        if not isinstance(stored, dict):
            return None
        caps = stored.get("budget_caps")
        if not isinstance(caps, dict):
            return None
        names = ("max_input_tokens", "max_output_tokens", "max_cost_krw")
        frozen = tuple(caps.get(name) for name in names)
        requested = _caps(budget)
        identity_matches = (
            stored.get("tenant_id") == policy.tenant_id
            and stored.get("snapshot_hash") == policy.snapshot_hash
            and stored.get("policy_version") == policy.policy_version
            and stored.get("model_policy_version") == policy.model_policy_version
            and stored.get("budget_policy_version") == policy.budget_policy_version
        )
        if not identity_matches or not all(type(value) is int and value >= 0 for value in frozen):
            return None
        frozen_caps = cast(_Caps, frozen)
        if any(value > cap for value, cap in zip(requested, frozen_caps, strict=True)):
            return None
        return frozen_caps


@dataclass
class PlatformCorpusBudgetLedger:
    """전역 코퍼스 인입 전용 원장 — **면제가 아니라 다른 계량기** (결정 ⓑ, 2026-08-18).

    ## 🔴 무엇이 막혀 있었나

    법령 코퍼스를 임베딩하려면 게이트웨이를 지나야 하고, 게이트웨이는 예산 예약을 요구하고,
    `PostgresModelBudgetLedger.reserve` 는 `graph_runs` 행을 `FOR UPDATE` 로 잡으며 살아 있는
    리스를 요구한다. 그 행은 테넌트와 capability 를 요구하고, capability 는 `F01~F10` **제품
    기능**을 요구한다. 법령 코퍼스는 어느 매장 것도 아니다 — 빠진 것은 값 하나가 아니라
    회계·권한 모델에 **"플랫폼 자신" 이라는 주체가 없다**는 것이었다.

    ## 🔒 면제한 것은 하나뿐이다

    | 유지 | 면제 |
    |---|---|
    | privacy 판정 · redaction · provider allowlist | `graph_runs` 기반 **run 범위** 예약 |
    | 모델 호출 감사 기록 | |
    | caps·identity 검증(`InMemoryModelBudgetLedger` 위임) | |
    | **지출 상한**(runaway backstop) · 누적 측정 | |

    ⚠️ **가장 위험한 실패는 이 원장이 일반 경로로 새는 것이다.** 에이전트 호출이 여기로
    들어오면 그 순간 *"예산 없이 모델을 부르지 않는다"* 가 제품 전체에서 무너진다. 그래서
    목적·경로·상한 셋을 동시에 요구하고 하나라도 어긋나면 거부한다.

    🔒 **상한 0 은 무제한이 아니라 닫힘이다.** 설정이 비었을 때 무제한이 되면 그 실수는
    청구서에서 처음 드러난다 — 이 레포가 반복해 피해 온 fail-open 모양이다.
    """

    ceiling_krw: int
    allowed_purposes: frozenset[str] = frozenset({"okf_ingest"})
    #: 🔴 **한때 `{"embedding"}` 뿐이었다** — 그래서 임베딩은 통과하는데 엔티티/관계
    #: 추출 LLM 이 막혀, 문서가 색인은 되고 **지식 그래프는 비는** 상태가 됐다
    #: (실측 2026-08-19: `vdb_chunks` 1건 / `vdb_entity` 0건). RAG-Anything 은 파싱·추출·
    #: 임베딩 셋을 다 하는데 원장이 마지막 하나만 열어 둔 것이다.
    #:
    #: 🔒 넓혀도 누수 방향은 안 열린다 — 진짜 방어선은 위의 `allowed_purposes` 다.
    #: 일반 에이전트 호출은 목적에서 걸리므로 route 를 넓혀도 이 원장으로 못 들어온다.
    #: `review` 는 여전히 밖이다: 인입은 판정 모델을 부르지 않는다.
    allowed_routes: frozenset[str] = frozenset({"embedding", "identity"})
    _inner: InMemoryModelBudgetLedger = field(default_factory=InMemoryModelBudgetLedger)
    _spent_krw: int = 0

    @property
    def spent_krw(self) -> int:
        """지금까지 정산된 누적 지출. 면제는 예약뿐이고 **측정은 포기하지 않는다.**"""
        return self._spent_krw

    def reserve(
        self,
        request: ModelRequest,
        policy: PolicySnapshot,
        budget: TokenBudget,
        *,
        estimator_version: str,
        estimated_input_tokens: int,
        reserved_output_tokens: int,
        reserved_cost_krw: int,
    ) -> ModelBudgetReservation:
        purpose = str(getattr(request, "purpose", "") or "")
        if purpose not in self.allowed_purposes:
            return ModelBudgetReservation(
                False,
                f"platform corpus ledger accepts only {sorted(self.allowed_purposes)}"
                f" (got {purpose!r}) — run 범위 예약을 면제받은 원장이라 일반 경로가 빌릴 수 없다",
            )
        route = str(getattr(request, "model_route", "") or "")
        if route not in self.allowed_routes:
            return ModelBudgetReservation(
                False,
                f"platform corpus ledger accepts only {sorted(self.allowed_routes)} route"
                f" (got {route!r})",
            )
        if not isinstance(reserved_cost_krw, int) or reserved_cost_krw < 0:
            return ModelBudgetReservation(False, "invalid reserved cost")
        if self._spent_krw + reserved_cost_krw > self.ceiling_krw:
            return ModelBudgetReservation(
                False,
                f"platform corpus spend ceiling reached: spent={self._spent_krw}"
                f" + reserve={reserved_cost_krw} > ceiling={self.ceiling_krw}",
            )
        return self._inner.reserve(
            request,
            policy,
            budget,
            estimator_version=estimator_version,
            estimated_input_tokens=estimated_input_tokens,
            reserved_output_tokens=reserved_output_tokens,
            reserved_cost_krw=reserved_cost_krw,
        )

    def settle(self, request: ModelRequest, usage: ModelUsage) -> None:
        self._spent_krw += max(0, int(usage.get("estimated_cost_krw", 0) or 0))
        self._inner.settle(request, usage)
