"""테넌트 국외이전 옵트아웃에 공급자가 있는가 (PLAN_51 Phase 0 · P0.5 · F-4).

## 이 파일이 있는 이유

`tenant_trace_enabled` 는 domain(`prepare_trace_export`) → publisher(`_fan_out`) →
exporter(`OtelTraceExporter.export`) **3층을 관통하는 인자**다. 그런데 기본값 아닌 값을
넘기는 production 호출자가 **0건**이었다 — `_record_snapshot` 은 인자를 아예 넘기지 않았고,
값을 넘기는 곳은 테스트 2개뿐이었다.

옵션 인자를 아무도 넘기지 않으면 그건 "미설정"이 아니라 **동작**이다. 여기서는
*"전 테넌트 항상 국외 전송"* 이라는 동작이었고, 옵트아웃 배선은 세 층에 다 있는데 그 관을
타고 흐르는 값이 없었다. `[[hard-fail-default-needs-a-supplier]]`.

## 값의 출처

새 포트 필드를 만들지 않는다. `PolicySnapshot.trace_retention_policy` 가 이미 테넌트별
트레이스 정책 운반자다(`policy.py:62`). 키 하나를 쓴다.

⚠️ 그 운반자에는 별도 결함이 있었다 — 생산자는 `"retention_class"` 키를 넣고 소비자는
`"runtime"` 키를 읽었다. 그래서 `retention_class` 는 정책이 아니라 **상수**였다. 같은
매핑을 쓰는 작업이므로 여기서 함께 고정한다.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.services.observability import (
    TRACE_EXTERNAL_EXPORT_KEY,
    TRACE_RETENTION_CLASS_KEY,
    tenant_trace_enabled,
)
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    RuntimeTracePublisher,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

pytestmark = [pytest.mark.security]


class _Store:
    def __init__(self) -> None:
        self.appended: list[object] = []

    def register_baseline(self, **_values: object) -> None:
        return None

    def append_next(self, envelope, *_args, **_kwargs):  # type: ignore[no-untyped-def]
        self.appended.append(envelope)
        return TrajectoryAppendResult("event:1", True), envelope

    def append_many(self, envelopes, *a, **kw):  # type: ignore[no-untyped-def]
        """배치 경로(PLAN_51 §10.9). 대역이 이것을 빼먹으면 배치 발화가 AttributeError 로 죽는다."""
        return [self.append_next(envelope, *a, **kw) for envelope in envelopes]


class _Exporter:
    def __init__(self) -> None:
        self.exported: list[object] = []

    def export(self, envelope, _payload, **_kwargs):  # type: ignore[no-untyped-def]
        self.exported.append(envelope)
        return True


def _record(
    retention_policy: dict[str, str], trace_policy_ref: str = "trace-redacted-v1"
) -> tuple[_Store, _Exporter]:
    store, exporter = _Store(), _Exporter()
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(trajectory_store=store, otel_exporter=exporter),
        trajectory_store=store,
        run_store=object(),
        conn_factory=lambda: None,
    )
    ctx = make_run_context(run_id="run-optout")
    # 🔒 **실 정책 ref 를 쓴다.** 빌더 기본값(`trace_policy_ref="tp1"`)은 도메인 allowlist 에
    #    없어서 `prepare_trace_export` 가 ValueError 를 내고, `_fan_out` 이 그걸 삼킨 뒤
    #    export 를 건너뛴다(`fail_closed=False`). 그러면 옵트아웃 단언이 **옵트아웃이 아니라
    #    정책 ref 오류 때문에** 통과한다 — 실제로 이 테스트를 처음 돌렸을 때 그랬다.
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            trace_retention_policy=retention_policy,
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref=trace_policy_ref,
        ),
    )

    tracer.record(ctx, "agent.step", "step:sense", payload_ref="sha256:" + "a" * 64)
    return store, exporter


def test_opted_out_tenant_span_never_leaves_the_country() -> None:
    store, exporter = _record({TRACE_EXTERNAL_EXPORT_KEY: "disabled"})

    assert len(store.appended) == 1, "내구 저장은 계속된다 — 옵트아웃은 export 다리만 끊는다"
    assert exporter.exported == [], "옵트아웃 테넌트의 span 이 외부로 나갔다"


def test_default_tenant_still_exports() -> None:
    """옵트아웃은 명시적 결정이다 — 기본값을 끄면 관측이 통째로 사라진다."""
    _, exporter = _record({})

    assert len(exporter.exported) == 1


def test_retention_class_comes_from_policy_not_a_constant() -> None:
    store, _ = _record({TRACE_RETENTION_CLASS_KEY: "trace_short"})

    assert store.appended[0].retention_class == "trace_short"


def test_opt_out_predicate_is_explicit_and_case_insensitive() -> None:
    assert tenant_trace_enabled({}) is True
    assert tenant_trace_enabled({TRACE_EXTERNAL_EXPORT_KEY: "enabled"}) is True
    assert tenant_trace_enabled({TRACE_EXTERNAL_EXPORT_KEY: "disabled"}) is False
    assert tenant_trace_enabled({TRACE_EXTERNAL_EXPORT_KEY: " DISABLED "}) is False


def test_manager_policy_span_exports_by_default_and_not_when_opted_out() -> None:
    """매니저 정책 ref(`metrics-only-v1`)도 같은 옵트아웃 경로를 탄다.

    ref 가 export 허용 목록에 없으면 두 단언이 모두 '나가지 않음'으로 보이므로, 기본 테넌트는
    나가야 하고 옵트아웃 테넌트만 나가지 않아야 한다.
    """
    _, default_exporter = _record({}, "metrics-only-v1")
    store, opted_out_exporter = _record({TRACE_EXTERNAL_EXPORT_KEY: "disabled"}, "metrics-only-v1")

    assert len(default_exporter.exported) == 1
    assert len(store.appended) == 1 and opted_out_exporter.exported == []
