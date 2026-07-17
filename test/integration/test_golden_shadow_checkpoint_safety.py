from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.interfaces.ports import ContextFact, Observation
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.evaluation.shadow_runtime import (
    PostgresGoldenShadowCaseExecutor,
    golden_observation_ref,
)
from src.infrastructure.runtime.node_safety import (
    GRAPH_TASK_FAILURE_REF,
    VERSION_UNAVAILABLE_FAILURE_REF,
)

from test.builders import make_run_context

pytestmark = pytest.mark.integration

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_RUN = "shadow-run-checkpoint-safety"


class _RunFactory:
    def create_shadow_candidate(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(
            run_id=_RUN,
            status="running",
            execution_mode="shadow",
            lease_owner="golden-worker",
            run_version=7,
        )


class _Resolver:
    def __init__(self, *, failure: Exception | None = None) -> None:
        self.failure = failure
        self.calls = 0

    def resolve(self, run_id: str, scope: Any, **claim: Any) -> Any:
        self.calls += 1
        if self.failure is not None:
            raise self.failure
        return make_run_context(
            capability="mon03",
            tenant_id=scope.tenant_id,
            store_id=_STORE,
            run_id=run_id,
            actor_id="system:golden-eval",
            actor_role="platform",
            auth_type="platform_service_account",
            lease_owner=claim["lease_owner"],
            run_version=claim["run_version"],
            model_call_id=claim["model_call_id"],
        )


class _Sensor:
    def __init__(self, failure: Exception) -> None:
        self.failure = failure
        self.calls = 0

    def observe_context(self, _ctx: Any, _scope: Any) -> Any:
        self.calls += 1
        raise self.failure


class _Service:
    def __init__(self) -> None:
        self.calls = 0

    def decide(self, _ctx: Any, _observation: Any) -> Any:
        self.calls += 1
        raise AssertionError("the model service must not run after a sensor failure")


class _Trace:
    def __init__(self) -> None:
        self.records: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def record(self, *args: Any, **kwargs: Any) -> None:
        self.records.append((args, kwargs))

    def record_run(self, *args: Any, **kwargs: Any) -> None:
        self.records.append((args, kwargs))


class _NoDbShadowExecutor(PostgresGoldenShadowCaseExecutor):
    def __init__(self, **kwargs: Any) -> None:
        self.finalized: list[dict[str, Any]] = []
        self.asserted: list[str] = []
        super().__init__(**kwargs)

    def _validate_case(self, _request: Any) -> None:
        return None

    def _finalize(self, _request: Any, **values: Any) -> None:
        self.finalized.append(values)

    def _assert_terminal(self, _request: Any, run_id: str) -> None:
        self.asserted.append(run_id)


def _request() -> Any:
    return SimpleNamespace(
        tenant_id=_TENANT,
        deadline_at=datetime.now(UTC) + timedelta(minutes=5),
        capability="mon03",
        candidate_version="candidate:v2",
        idempotency_key="golden-shadow:safety",
        job_id="job-safety",
        worker_id="golden-worker",
        case=SimpleNamespace(
            case_id="case-safety",
            store_id=_STORE,
            input_ref="sha256:" + ("a" * 64),
            input_ref_acl=f"store:{_STORE}:read",
        ),
    )


def _executor(
    monkeypatch: pytest.MonkeyPatch,
    *,
    resolver: _Resolver,
    sensor: _Sensor,
) -> tuple[_NoDbShadowExecutor, _Service, _Trace, InMemorySaver]:
    monkeypatch.setenv("APP_ENV", "test")
    service = _Service()
    trace = _Trace()
    saver = InMemorySaver()
    executor = _NoDbShadowExecutor(
        tenant_id=_TENANT,
        conn_factory=lambda: None,
        run_factory=_RunFactory(),
        ctx_resolver=resolver,
        service=service,
        sensor_resolver=lambda _capability: sensor,
        runtime_tracer=trace,
        checkpointer=saver,
    )
    return executor, service, trace, saver


def _assert_secret_absent(
    secret: str,
    executor: _NoDbShadowExecutor,
    trace: _Trace,
    saver: InMemorySaver,
) -> None:
    config = {"configurable": {"thread_id": f"{_TENANT}:{_RUN}"}}
    snapshot = executor._graph.get_state(config)
    assert secret not in repr(snapshot)
    assert secret not in repr(saver.storage)
    assert secret not in repr(saver.writes)
    assert secret not in repr(saver.blobs)
    assert secret not in repr(trace.records)


@pytest.mark.parametrize(
    ("text", "contains_pii"),
    [
        ("owner phone 010-9876-5432", False),
        ("private employee note", True),
    ],
)
def test_shadow_ref_rejects_sensitive_fact_before_hashing(
    text: str,
    contains_pii: bool,
) -> None:
    with pytest.raises(ValueError, match="contains sensitive fact text"):
        golden_observation_ref(
            Observation(
                capability="mon03",
                summary_ref="summary:shadow-sensitive",
                facts=(
                    ContextFact(
                        fact_ref="fact:shadow-sensitive",
                        text=text,
                        citation_ref="source:shadow-sensitive",
                        data_class="confidential",
                        trust_level="reviewed",
                        contains_pii=contains_pii,
                    ),
                ),
            )
        )


def test_shadow_sensitive_observation_never_checkpoints_legacy_input_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = "owner phone 010-9876-5432"

    class _SensitiveSensor(_Sensor):
        def __init__(self) -> None:
            super().__init__(AssertionError("unused"))

        def observe_context(self, _ctx: Any, _scope: Any) -> Observation:
            self.calls += 1
            return Observation(
                capability="mon03",
                summary_ref="summary:legacy-sensitive",
                facts=(
                    ContextFact(
                        fact_ref="fact:legacy-sensitive",
                        text=text,
                        citation_ref="source:legacy-sensitive",
                        data_class="confidential",
                        trust_level="reviewed",
                        contains_pii=False,
                    ),
                ),
            )

    sensor = _SensitiveSensor()
    executor, service, _trace, saver = _executor(
        monkeypatch,
        resolver=_Resolver(),
        sensor=sensor,
    )
    request = _request()

    assert executor(request) == _RUN

    persisted = f"{saver.storage!r}{saver.writes!r}{saver.blobs!r}"
    assert sensor.calls == 1
    assert service.calls == 0
    assert executor.finalized[0]["termination_reason"] == "failed"
    assert text not in persisted
    assert request.case.input_ref not in persisted


def test_shadow_task_failure_is_not_replayed_and_is_safely_finalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "nvapi-shadow-secret-must-not-be-checkpointed"
    resolver = _Resolver()
    sensor = _Sensor(ValueError(secret))
    executor, service, trace, saver = _executor(
        monkeypatch,
        resolver=resolver,
        sensor=sensor,
    )
    request = _request()

    assert executor(request) == _RUN
    assert resolver.calls == sensor.calls == 1
    assert service.calls == 0
    assert executor.finalized == [
        {
            "run_id": _RUN,
            "run_version": 7,
            "lease_owner": "golden-worker",
            "termination_reason": "failed",
        }
    ]
    assert executor.asserted == [_RUN]
    assert GRAPH_TASK_FAILURE_REF in repr(trace.records)
    assert request.case.input_ref not in repr(saver.storage)
    assert request.case.input_ref not in repr(saver.writes)
    assert request.case.input_ref not in repr(saver.blobs)
    _assert_secret_absent(secret, executor, trace, saver)


def test_shadow_version_failure_keeps_terminal_classification_without_replay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "artifact lookup leaked a private registry credential"
    resolver = _Resolver(failure=VersionUnavailable(secret))
    sensor = _Sensor(AssertionError("sensor must not run"))
    executor, service, trace, saver = _executor(
        monkeypatch,
        resolver=resolver,
        sensor=sensor,
    )
    request = _request()

    assert executor(request) == _RUN
    assert resolver.calls == 1
    assert sensor.calls == service.calls == 0
    assert executor.finalized[0]["termination_reason"] == "version_unavailable"
    assert VERSION_UNAVAILABLE_FAILURE_REF in repr(trace.records)
    assert request.case.input_ref not in repr(saver.storage)
    assert request.case.input_ref not in repr(saver.writes)
    assert request.case.input_ref not in repr(saver.blobs)
    _assert_secret_absent(secret, executor, trace, saver)


@pytest.mark.parametrize("persisted_raw_error", [False, True])
def test_shadow_raw_or_nonpersisted_error_is_repropagated(
    monkeypatch: pytest.MonkeyPatch,
    persisted_raw_error: bool,
) -> None:
    executor, _service, _trace, _saver = _executor(
        monkeypatch,
        resolver=_Resolver(),
        sensor=_Sensor(AssertionError("unused")),
    )
    raw = RuntimeError("raw shadow failure")

    class _Graph:
        def __init__(self) -> None:
            self.reads = 0

        def get_state(self, config: Any) -> Any:
            self.reads += 1
            if self.reads == 1:
                return SimpleNamespace(
                    next=(), created_at=None, values={}, interrupts=(), tasks=()
                )
            tasks = (
                (SimpleNamespace(error=raw, interrupts=()),)
                if persisted_raw_error
                else ()
            )
            return SimpleNamespace(
                next=("work",), created_at="ts", values={}, interrupts=(), tasks=tasks
            )

        def invoke(self, payload: Any, config: Any, *, context: Any) -> None:
            raise raw

    executor._graph = _Graph()

    with pytest.raises(RuntimeError) as exc:
        executor(_request())

    assert exc.value is raw
    assert executor.finalized == []
