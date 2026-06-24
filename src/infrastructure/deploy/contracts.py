"""Small deterministic contracts for PLAN_34 deployment readiness.

These helpers model the deployment surface without binding the codebase to a
specific Cloud Run project, secret value, or scheduler account.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ImageBuildContract:
    runtime_user: str
    uv_lock_frozen: bool
    baked_environment: Mapping[str, str]
    runtime_secret_refs: frozenset[str]


def image_runs_as_non_root(contract: ImageBuildContract) -> bool:
    return contract.runtime_user not in {"", "0", "root"}


def uv_lock_is_frozen(contract: ImageBuildContract) -> bool:
    return contract.uv_lock_frozen


def secret_not_baked_in_image(
    contract: ImageBuildContract,
    required_secret_names: Sequence[str],
) -> bool:
    required = frozenset(required_secret_names)
    baked_keys = frozenset(contract.baked_environment)
    return baked_keys.isdisjoint(required) and required <= contract.runtime_secret_refs


@dataclass(frozen=True)
class DependencyStatus:
    name: str
    healthy: bool


@dataclass(frozen=True)
class ProbeResult:
    status: str
    status_code: int
    checked_dependencies: tuple[str, ...]
    failed_dependencies: tuple[str, ...] = ()


def healthz() -> ProbeResult:
    return ProbeResult(status="ok", status_code=200, checked_dependencies=())


def readyz(
    dependencies: Sequence[DependencyStatus],
    *,
    accepting_traffic: bool = True,
) -> ProbeResult:
    checked = tuple(dependency.name for dependency in dependencies)
    failed = tuple(dependency.name for dependency in dependencies if not dependency.healthy)
    if not accepting_traffic:
        failed = failed + ("draining",)
    status_code = 200 if not failed else 503
    status = "ready" if status_code == 200 else "not_ready"
    return ProbeResult(
        status=status,
        status_code=status_code,
        checked_dependencies=checked,
        failed_dependencies=failed,
    )


@dataclass
class DrainController:
    accepting_new_claims: bool = True
    in_flight: dict[str, int] = field(default_factory=dict)
    durable_queue: dict[str, int] = field(default_factory=dict)
    committed: dict[str, int] = field(default_factory=dict)
    _seen_runs: set[str] = field(default_factory=set)

    def claim(self, run_id: str, *, checkpoint_step: int = 0) -> bool:
        if not self.accepting_new_claims or run_id in self.in_flight:
            return False
        self.in_flight[run_id] = checkpoint_step
        self._seen_runs.add(run_id)
        return True

    def begin_drain(self) -> None:
        self.accepting_new_claims = False

    def commit_node_boundary(self, run_id: str) -> None:
        step = self.in_flight.pop(run_id)
        self.committed[run_id] = step + 1

    def requeue_unfinished(self) -> None:
        self.durable_queue.update(self.in_flight)
        self.in_flight.clear()

    def lost_runs(self) -> tuple[str, ...]:
        accounted_for = set(self.durable_queue) | set(self.committed) | set(self.in_flight)
        return tuple(sorted(self._seen_runs - accounted_for))


@dataclass
class RunQueueItem:
    run_id: str
    checkpoint_step: int = 0
    total_steps: int = 1
    due: bool = True
    claimed_by: str | None = None
    visibility_expired: bool = False
    completed: bool = False
    checkpoint_schema_version: int = 1


@dataclass
class InMemoryRunQueue:
    runs: dict[str, RunQueueItem]
    readable_checkpoint_versions: frozenset[int] = frozenset({1})

    def claim_due(self, worker_id: str, *, limit: int = 10) -> tuple[RunQueueItem, ...]:
        claimed: list[RunQueueItem] = []
        for item in sorted(self.runs.values(), key=lambda run: run.run_id):
            if len(claimed) >= limit:
                break
            if item.completed or not item.due:
                continue
            if item.checkpoint_schema_version not in self.readable_checkpoint_versions:
                continue
            if item.claimed_by is not None and not item.visibility_expired:
                continue
            item.claimed_by = worker_id
            item.visibility_expired = False
            item.due = False
            claimed.append(item)
        return tuple(claimed)

    def advance_tick(self, worker_id: str, *, limit: int = 10) -> tuple[str, ...]:
        advanced: list[str] = []
        for item in self.claim_due(worker_id, limit=limit):
            item.checkpoint_step += 1
            advanced.append(item.run_id)
            if item.checkpoint_step >= item.total_steps:
                item.completed = True
                item.claimed_by = None
            else:
                item.claimed_by = None
                item.due = True
        return tuple(advanced)


def checkpoint_schema_rollback_compatible(
    *,
    current_version: int,
    rollback_target_version: int,
    readable_by_current: Sequence[int],
) -> bool:
    return (
        rollback_target_version <= current_version
        and rollback_target_version in set(readable_by_current)
    )


@dataclass
class OutboxRelay:
    dispatched_keys: set[str] = field(default_factory=set)

    def dispatch_once(self, idempotency_keys: Sequence[str]) -> tuple[str, ...]:
        dispatched_now: list[str] = []
        for key in idempotency_keys:
            if key in self.dispatched_keys:
                continue
            self.dispatched_keys.add(key)
            dispatched_now.append(key)
        return tuple(dispatched_now)


def service_role_path_isolated(
    route_credentials: Mapping[str, str],
    *,
    service_role_prefixes: Sequence[str] = ("/internal/", "/system/"),
) -> bool:
    for route, credential in route_credentials.items():
        if credential != "service_role":
            continue
        if not any(route.startswith(prefix) for prefix in service_role_prefixes):
            return False
    return True


@dataclass(frozen=True)
class DeployGate:
    readiness_green: bool
    security_green: bool
    manifest_release_allowed: bool
    smoke_readyz_green: bool


def deploy_allowed(gate: DeployGate) -> bool:
    return (
        gate.readiness_green
        and gate.security_green
        and gate.manifest_release_allowed
        and gate.smoke_readyz_green
    )


def discord_is_notify_only(actions: Sequence[str]) -> bool:
    return "notify" in actions and not any(action in {"deploy", "approve"} for action in actions)


def webhook_secret_env_only(env_names: Sequence[str], repository_values: Mapping[str, str]) -> bool:
    secret_names = {name for name in env_names if name.endswith("_SECRET") or "TOKEN" in name}
    return bool(secret_names) and secret_names.isdisjoint(repository_values)
