"""`payload_ref` 불투명성 — 통과형 판별식이 원문을 흘리지 않는가 (PLAN_51 Phase 0 · F-1).

## 이 파일이 있는 이유

`_safe_ref` 는 *"콜론이 있고 공백이 없으면 이미 ref"* 로 판정했다 — **블랙리스트**다.
이 레포의 정본 직렬화가 `separators=(",", ":")` 이므로(`runtime_trace._canonical`,
`gateway.py:520`) **압축 JSON 이 그 조건을 정확히 만족한다.** 한국어 문장도 공백만
없으면 통과한다.

그리고 `storeos.payload_ref` 는 `data_class`·`trace_policy` 와 무관하게 **무조건**
export 된다(`observability.py:168-169`). 기존 보안 테스트가 이를 못박고 있다 —
`test_trace_redaction.py:82` 는 `data_class="restricted"` 에서도 그 속성이 나가는 것을
단언한다. 즉 이 판별식 하나가 **시스템에서 가장 넓은 무조건 export 채널의 유일한
문지기**다.

⚠️ 키 이름 집합만 보는 센서로는 이걸 못 잡는다. 누출은 새 키가 아니라 **기존 키의 값**
으로 나간다. 그래서 여기서 보는 것은 값 자체다.
"""

from pathlib import Path

import pytest
from src.domain.services.observability import (
    _REF_BODY_PATTERN,
    _REF_NAMESPACE_PATTERN,
    is_opaque_ref,
)
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    TrajectoryAppendResult,
)

from test.builders import make_run_context

pytestmark = [pytest.mark.security]


class _Trajectory:
    def register_baseline(self, **_values: object) -> None:
        return None


class _Publisher:
    def __init__(self) -> None:
        self.envelopes: list[object] = []

    def publish_next(self, envelope, *_args, **_kwargs):  # type: ignore[no-untyped-def]
        self.envelopes.append(envelope)
        return TrajectoryAppendResult("event:1", True)


def _recorded_payload_ref(raw: str) -> str:
    publisher = _Publisher()
    tracer = ActiveRuntimeTracer(
        publisher=publisher,
        trajectory_store=_Trajectory(),
        run_store=object(),
        conn_factory=lambda: None,
    )
    tracer.record(make_run_context(run_id="run-ref"), "agent.step", "step:sense", payload_ref=raw)
    return publisher.envelopes[0].payload_ref  # type: ignore[attr-defined]


#: 통과하면 원문이 그대로 Langfuse 로 나가는 값들. 전부 `:` 를 갖고 공백이 없다.
LEAKING_SHAPES = (
    pytest.param('{"name":"홍길동","phone":"01012345678"}', id="compact-json"),
    pytest.param("hong@example.com:010-1234-5678", id="contact-pair"),
    pytest.param("결론:매출이8퍼센트늘었다", id="korean-prose-no-space"),
    pytest.param('{"rrn":"880101-1234567"}', id="compact-json-rrn"),
    pytest.param("owner:sk-live-abcdefghijklmnop", id="credential-in-body"),
    pytest.param("note:hong@example.com", id="email-in-body"),
)

#: production 이 실제로 만드는 ref 들. 해싱되면 조인이 끊긴다(회귀 방지).
#: 출처는 전부 `src/` 실코드다 — 추측한 모양을 넣지 않는다. 예외는 `payload:notify:` 한 건이다.
#: 그 ref 를 만들던 `notify_boundary.py` 는 2026-10-07 PLAN_70 에서 지웠고, 도메인 판별식과
#: DB CHECK 가 허용하는 계층 모양의 대조용으로 남겼다.
PRODUCTION_REF_SHAPES = (
    "sha256:" + "a" * 64,  # policy_hook.py:443
    "payload:notify:" + "b" * 64,  # 삭제된 notify_boundary.py:71 (계층 모양 대조용)
    "case-event:0f9c1a2b-3d4e-5f60-8712-9a0b1c2d3e4f",  # manager_case.py:440
    "outbox:0f9c1a2b-3d4e-5f60-8712-9a0b1c2d3e4f",  # runtime_trace.py:989
    "okf-search:sha256:" + "c" * 64,  # tool_execution.py:410
    "state:manual_checks:0f9c1a2b-3d4e-5f60-8712-9a0b1c2d3e4f",  # tool_execution.py:436
    "state:labor_calcs:0f9c1a2b-3d4e-5f60-8712-9a0b1c2d3e4f",  # tool_execution.py:476
    "agent-execute:sha256:" + "d" * 64,  # executor_seam.py:134
    "agent-notify:sha256:" + "e" * 64,  # notifier_seam.py:137
    "aggregate-saga:sha256:" + "f" * 64,  # 0057_approved_action_saga.sql:18
    "summary:dossier:0f9c1a2b-3d4e-5f60-8712-9a0b1c2d3e4f",  # dossier_producer.py:92
    "dossier-input:sha256:" + "1" * 64,  # dossier_producer.py:156
    "sensor:mon03:run-1",  # capability_sensors.py:261
    "artifact:mcp:projection-1",  # secure_runtime.py:452
    "redacted:dedupe-key-1",  # incidents.py:607
    "menu_cost:12",  # finance.py:415
    "trace-baseline:runtime-v3",  # runtime_trace.py:24
    "tenant:read",  # runtime_trace.py:970 (payload_ref_acl)
    "model-budget:model-request:dossier:case-1",  # runtime_trace.py:885 + dossier_producer.py:146
)


@pytest.mark.parametrize("raw", LEAKING_SHAPES)
def test_original_text_never_survives_as_a_payload_ref(raw: str) -> None:
    """ref 로 보이는 원문은 통과가 아니라 해싱이다."""
    recorded = _recorded_payload_ref(raw)

    assert recorded.startswith("sha256:"), f"원문이 ref 로 통과했다: {raw!r}"
    assert raw not in recorded


@pytest.mark.parametrize("raw", LEAKING_SHAPES)
def test_leaking_shapes_are_not_opaque_refs(raw: str) -> None:
    assert not is_opaque_ref(raw)


@pytest.mark.parametrize("ref", PRODUCTION_REF_SHAPES)
def test_production_ref_shapes_survive_unhashed(ref: str) -> None:
    """실제 ref 를 해싱하면 조인(`shadow_runtime`·`golden_jobs`·`mon03_semantic`)이 끊긴다."""
    assert is_opaque_ref(ref)
    assert _recorded_payload_ref(ref) == ref


def test_whitespace_and_bare_text_still_hash() -> None:
    """기존 계약(공백/콜론 없음 → 해싱)은 유지된다."""
    assert _recorded_payload_ref("owner@example.com").startswith("sha256:")
    assert _recorded_payload_ref("결론: 매출이 늘었다").startswith("sha256:")
    assert not is_opaque_ref("")
    assert not is_opaque_ref("no-colon-here")


def test_hashed_form_is_itself_a_valid_ref() -> None:
    """해싱 결과가 다시 판별식을 통과해야 DB CHECK 와 정합한다(이중 해싱 없음)."""
    hashed = _recorded_payload_ref('{"name":"홍길동"}')

    assert is_opaque_ref(hashed)
    assert _recorded_payload_ref(hashed) == hashed


def test_python_and_db_enforce_the_same_ref_shape() -> None:
    """짝 센서 — 파이썬 정규식과 마이그레이션 정규식이 갈라지면 실패한다.

    이 설계의 유일한 실패 모드가 **한쪽만 고치는 것**이다. 그러면 DB 가 받는데 파이썬이
    해싱하거나(조인 단절) 파이썬이 통과시키는데 DB 가 거부한다(tick 사망). 문자열
    동일성으로 고정하고, 6개 컬럼 전부에 붙어 있는지 **열거 하한**으로 확인한다.
    """
    migration = (
        Path(__file__).resolve().parents[2]
        / "src/infrastructure/persistence/migrations/0079_trace_ref_opacity.sql"
    ).read_text(encoding="utf-8")
    expected = (
        f"'^{_REF_NAMESPACE_PATTERN.pattern}:{_REF_BODY_PATTERN.pattern}$'"  # SQL 리터럴 형태
    )

    assert expected in migration, f"파이썬 규칙이 마이그레이션에 없다: {expected}"
    assert migration.count(expected) == 6, "ref 컬럼 6개 전부에 같은 규칙이 붙어야 한다"
    assert "NOT VALID" in migration, "append-only 테이블이라 기존 행 검증은 강제할 수 없다"
