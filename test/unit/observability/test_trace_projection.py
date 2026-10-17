"""TraceRouteBindingV1 / TraceProjectionV1 순수 계약 시험 (PLAN_71 P71-C03).

도메인 순수 함수만 시험합니다. 네트워크도 SDK도 쓰지 않습니다. 시험 대상은 다음 불변식입니다.

- route binding은 등록된 목적지(endpoint, workspace, project, credential 한 벌)와 등록된 정책만
  통과합니다.
- 투영은 allowlist 필드만 내보냅니다. 입력 tag, events, attachments, 오류 원문, 알 수 없는 metadata
  키는 나가지 않습니다.
- actor 식별자는 어떤 표면에서도 나가지 않습니다. 발견하면 이벤트 전체를 차단합니다.
- 운영 자료 mode에서는 불투명 ref만 입력과 출력으로 나갑니다.
- 피드백은 key와 점수만 나가고, dataset 복사는 항상 차단됩니다.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from src.domain.services.trace_projection import (
    DATA_MODE_PRODUCTION_REFS,
    DATA_MODE_SYNTHETIC,
    TRACE_SINK_LANGSMITH,
    TraceDestinationV1,
    TraceRouteAllowlist,
    TraceRouteBindingError,
    TraceRouteBindingV1,
    decide_dataset_copy,
    find_egress_leaks,
    project_feedback,
    project_trace_event,
    route_binding_ref,
    route_binding_violations,
)

DEST = TraceDestinationV1(
    endpoint_ref="endpoint:ls-isolated",
    workspace_ref="workspace:storeos-eval",
    project_ref="project:storeos-isolated",
    credential_ref="credential:ls-isolated-key",
)
ALLOWLIST = TraceRouteAllowlist(
    sinks=frozenset({TRACE_SINK_LANGSMITH}),
    destinations=frozenset({DEST}),
    projection_policy_refs=frozenset({"lsproj-prod-refs-v1", "lsproj-synthetic-v1"}),
    retention_policy_refs=frozenset({"ls-retention-short-v1"}),
)


def _binding(**overrides: Any) -> TraceRouteBindingV1:
    base: dict[str, Any] = dict(
        operation_ref="operation:op-1",
        sink=TRACE_SINK_LANGSMITH,
        endpoint_ref=DEST.endpoint_ref,
        workspace_ref=DEST.workspace_ref,
        project_ref=DEST.project_ref,
        credential_ref=DEST.credential_ref,
        projection_policy_ref="lsproj-prod-refs-v1",
        created_at="2026-10-10T00:00:00Z",
        retention_policy_ref="ls-retention-short-v1",
    )
    base.update(overrides)
    return TraceRouteBindingV1(**base)


def _source(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = dict(
        source_event_ref="event:e-1",
        execution_binding_ref="execution:x-1",
        name="model.turn",
        run_type="llm",
        metadata={"capability": "manual_check", "model_name": "claude", "cost_ref": "cost:c-1"},
        inputs={"prompt": "payload:p-1"},
        outputs={"answer": "payload:a-1"},
        started_at="2026-10-10T00:00:00Z",
        ended_at="2026-10-10T00:00:01Z",
        usage_refs=["cost:c-1"],
    )
    base.update(overrides)
    return base


def _project(source: dict[str, Any], binding: TraceRouteBindingV1 | None = None, **kw: Any):
    return project_trace_event(source, binding or _binding(), **kw)


# ---------------------------------------------------------------------------
# route binding
# ---------------------------------------------------------------------------


def test_a_registered_binding_has_no_violations() -> None:
    assert route_binding_violations(_binding(), ALLOWLIST) == ()


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        pytest.param({"sink": "langfuse"}, "sink_not_allowed", id="other-sink"),
        pytest.param(
            {"endpoint_ref": "endpoint:rogue"}, "destination_not_allowlisted", id="endpoint"
        ),
        pytest.param({"project_ref": "project:rogue"}, "destination_not_allowlisted", id="project"),
        pytest.param(
            {"workspace_ref": "workspace:rogue"}, "destination_not_allowlisted", id="workspace"
        ),
        pytest.param(
            {"credential_ref": "credential:rogue"}, "destination_not_allowlisted", id="credential"
        ),
        pytest.param(
            {"projection_policy_ref": "lsproj-everything-v1"},
            "projection_policy_unknown",
            id="policy",
        ),
        pytest.param(
            {"retention_policy_ref": "ls-retention-forever-v1"},
            "retention_policy_not_allowlisted",
            id="retention",
        ),
    ],
)
def test_a_binding_outside_the_allowlist_is_refused(overrides: dict[str, Any], code: str) -> None:
    assert code in route_binding_violations(_binding(**overrides), ALLOWLIST)


def test_mixing_registered_parts_of_different_destinations_is_refused() -> None:
    """endpoint 와 project 가 각각 등록돼 있어도 **한 벌**이 아니면 거부합니다."""
    other = TraceDestinationV1(
        endpoint_ref="endpoint:other",
        workspace_ref="workspace:other",
        project_ref="project:other",
        credential_ref="credential:other",
    )
    allowlist = dataclasses.replace(ALLOWLIST, destinations=frozenset({DEST, other}))

    mixed = _binding(endpoint_ref=DEST.endpoint_ref, project_ref=other.project_ref)

    assert "destination_not_allowlisted" in route_binding_violations(mixed, allowlist)


@pytest.mark.parametrize(
    "field",
    ["operation_ref", "endpoint_ref", "workspace_ref", "project_ref", "credential_ref"],
)
def test_binding_references_must_be_opaque_refs_not_urls_or_secrets(field: str) -> None:
    for raw in ("https://api.example.com", "lsv2_pt_abcdefghijklmnop", "user@example.com"):
        with pytest.raises(TraceRouteBindingError):
            _binding(**{field: raw})


def test_binding_rejects_an_unparseable_created_at() -> None:
    with pytest.raises(TraceRouteBindingError):
        _binding(created_at="yesterday")


def test_route_binding_ref_is_stable_across_retries_and_changes_with_destination() -> None:
    first = route_binding_ref(_binding())
    retried = route_binding_ref(_binding(created_at="2026-10-11T09:00:00Z"))
    moved = route_binding_ref(_binding(project_ref="project:rogue"))

    assert first == retried
    assert first != moved
    assert first.startswith("routebind:")


# ---------------------------------------------------------------------------
# 투영: 허용 필드만
# ---------------------------------------------------------------------------


def test_a_clean_event_projects_with_server_chosen_mode_and_binding_ref() -> None:
    result = _project(_source())

    assert result.projection is not None
    projection = result.projection
    assert projection.data_mode == DATA_MODE_PRODUCTION_REFS
    assert projection.route_binding_ref == route_binding_ref(_binding())
    assert projection.inputs_or_refs == {"prompt": "payload:p-1"}
    assert projection.outputs_or_refs == {"answer": "payload:a-1"}
    assert projection.safe_error_code is None
    assert projection.usage_refs == ("cost:c-1",)
    assert result.blocked_reasons == ()


def test_mode_comes_from_the_server_policy_not_from_an_input_tag_or_field() -> None:
    result = _project(
        _source(tags=["mode:synthetic_semantic", "data_mode:synthetic_semantic"], data_mode="x")
    )

    assert result.projection is not None
    assert result.projection.data_mode == DATA_MODE_PRODUCTION_REFS
    synthetic = _project(_source(), _binding(projection_policy_ref="lsproj-synthetic-v1"))
    assert synthetic.projection is not None
    assert synthetic.projection.data_mode == DATA_MODE_SYNTHETIC


def test_unregistered_surfaces_are_dropped_and_reported_by_name_only() -> None:
    result = _project(
        _source(
            tags=["customer-vip"],
            events=[{"name": "new_token", "kwargs": {"token": "hello 홍길동"}}],
            attachments={"receipt": ("image/png", b"raw-bytes")},
            extra={"runtime": {"host": "pc"}},
            serialized={"name": "x"},
            reference_example_id="00000000-0000-0000-0000-000000000000",
        )
    )

    assert result.projection is not None
    dumped = dataclasses.asdict(result.projection)
    flat = repr(dumped)
    for needle in ("customer-vip", "new_token", "raw-bytes", "runtime", "홍길동", "serialized"):
        assert needle not in flat
    assert {"tags", "events", "attachments", "extra", "serialized", "reference_example_id"} <= set(
        result.dropped_surfaces
    )


def test_unknown_metadata_keys_are_dropped_not_forwarded() -> None:
    result = _project(
        _source(metadata={"capability": "manual_check", "store_nickname": "별빛 카페", "x": "y"})
    )

    assert result.projection is not None
    assert set(result.projection.metadata) <= {"capability"}
    assert "metadata:unknown_key" in result.dropped_surfaces


def test_metadata_values_must_match_their_key_type() -> None:
    bad_ref = _project(_source(metadata={"cost_ref": "free text with spaces"}))
    bad_token = _project(_source(metadata={"capability": "홍길동에게 보냄"}))

    assert bad_ref.projection is None
    assert bad_token.projection is None
    assert "metadata_value_invalid" in bad_ref.blocked_reasons
    assert "metadata_value_invalid" in bad_token.blocked_reasons


# ---------------------------------------------------------------------------
# 투영: actor_id 0, 개인정보 0
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "where",
    ["top", "metadata", "inputs", "outputs"],
)
@pytest.mark.parametrize("key", ["actor_id", "actor_role", "Actor-Id", "user_id"])
def test_an_actor_identity_key_anywhere_blocks_the_whole_event(where: str, key: str) -> None:
    source = _source()
    if where == "top":
        source[key] = "actor-1"
    else:
        container = {"metadata": "metadata", "inputs": "inputs", "outputs": "outputs"}[where]
        source[container] = {**source[container], key: "actor-1"}

    result = _project(source)

    assert result.projection is None
    assert "identity_key" in result.blocked_reasons


def test_actor_identity_keys_are_blocked_in_synthetic_payloads_at_depth() -> None:
    nested = _source(inputs={"a": {"b": [{"actor_id": "actor-1"}]}})

    result = _project(nested, _binding(projection_policy_ref="lsproj-synthetic-v1"))

    assert result.projection is None
    assert "identity_key" in result.blocked_reasons


def test_a_canary_value_in_an_allowed_field_blocks_the_event() -> None:
    """actor 값이 허용 키 안에 들어가도 canary 로 잡습니다."""
    result = _project(
        _source(metadata={"capability": "owner-7f3a9c"}), canaries=frozenset({"owner-7f3a9c"})
    )

    assert result.projection is None
    assert "canary" in result.blocked_reasons


def test_error_text_never_leaves_only_a_safe_code_does() -> None:
    text_only = _project(_source(error="전화 010-1234-5678 로 연락하다 실패 hong@example.com"))
    with_code = _project(
        _source(error="Traceback ... hong@example.com", error_code="model.timeout")
    )

    assert text_only.projection is not None
    assert text_only.projection.safe_error_code == "error.unclassified"
    assert with_code.projection is not None
    assert with_code.projection.safe_error_code == "model.timeout"
    for result in (text_only, with_code):
        assert "hong@example.com" not in repr(result.projection)
        assert "010-1234-5678" not in repr(result.projection)
        assert "error_text" in result.dropped_surfaces


def test_an_error_code_that_is_not_a_plain_code_blocks_the_event() -> None:
    result = _project(_source(error_code="fail for hong@example.com"))

    assert result.projection is None
    assert "error_code_invalid" in result.blocked_reasons


def test_production_mode_refuses_free_text_as_input_or_output() -> None:
    free_text = _project(_source(inputs={"prompt": "오늘 매출이 얼마야"}))
    pii = _project(_source(outputs={"answer": "hong@example.com"}))

    assert free_text.projection is None
    assert pii.projection is None
    assert "non_ref_value" in free_text.blocked_reasons
    assert "non_ref_value" in pii.blocked_reasons


def test_synthetic_mode_blocks_sensitive_values_instead_of_redacting_them() -> None:
    synthetic = _binding(projection_policy_ref="lsproj-synthetic-v1")

    allowed = _project(_source(inputs={"prompt": "오늘 매출이 얼마야"}), synthetic)
    leaked = _project(_source(inputs={"prompt": "문의는 hong@example.com"}), synthetic)
    secret = _project(_source(outputs={"note": "Bearer abcdefghijklmnop"}), synthetic)

    assert allowed.projection is not None
    assert allowed.projection.inputs_or_refs == {"prompt": "오늘 매출이 얼마야"}
    assert leaked.projection is None and "sensitive_value" in leaked.blocked_reasons
    assert secret.projection is None and "sensitive_value" in secret.blocked_reasons


@pytest.mark.parametrize(
    "mutation",
    [
        {"source_event_ref": "free text"},
        {"execution_binding_ref": "hong@example.com"},
        {"name": "Model Turn!"},
        {"run_type": "agent-secret"},
        {"started_at": "not a time"},
        {"usage_refs": ["not a ref"]},
    ],
)
def test_structurally_invalid_events_are_blocked(mutation: dict[str, Any]) -> None:
    result = _project(_source(**mutation))

    assert result.projection is None
    assert result.blocked_reasons


def test_an_unknown_projection_policy_blocks_projection() -> None:
    binding = _binding(projection_policy_ref="lsproj-everything-v1")

    result = _project(_source(), binding)

    assert result.projection is None
    assert "projection_policy_unknown" in result.blocked_reasons


# ---------------------------------------------------------------------------
# 피드백과 dataset 복사
# ---------------------------------------------------------------------------


def test_feedback_keeps_only_key_and_score() -> None:
    result = project_feedback(
        {
            "source_event_ref": "event:e-1",
            "key": "helpfulness",
            "score": 1,
            "comment": "사장님 010-1234-5678 로 전화",
            "value": {"raw": "free"},
            "correction": {"x": "y"},
            "source_info": {"actor_id": "actor-1"},
            "extend_trace_retention": True,
        },
        _binding(),
    )

    assert result.projection is not None
    assert result.projection.key == "helpfulness"
    assert result.projection.score == 1.0
    assert {"comment", "value", "correction", "source_info", "extend_trace_retention"} <= set(
        result.dropped_surfaces
    )
    assert "010-1234-5678" not in repr(result.projection)


@pytest.mark.parametrize(
    "feedback",
    [
        {"source_event_ref": "event:e-1", "key": "free_text_key", "score": 1},
        {"source_event_ref": "event:e-1", "key": "helpfulness", "score": 7},
        {"source_event_ref": "event:e-1", "key": "helpfulness"},
        {"source_event_ref": "bad ref", "key": "helpfulness", "score": 1},
        {"source_event_ref": "event:e-1", "key": "helpfulness", "score": 1, "actor_id": "a"},
    ],
)
def test_feedback_outside_the_allowlist_is_blocked(feedback: dict[str, Any]) -> None:
    assert project_feedback(feedback, _binding()).projection is None


def test_dataset_copy_is_always_blocked_with_the_requested_copy_surfaces_named() -> None:
    decision = decide_dataset_copy(
        {"source_run_id": "x", "use_source_run_io": True, "use_source_run_attachments": ["a"]},
        _binding(),
    )

    assert decision.allowed is False
    assert {
        "dataset_copy_disabled",
        "copy_source_run_io",
        "copy_source_run_attachments",
        "copy_from_source_run",
    } <= set(decision.reasons)
    assert decide_dataset_copy({}, _binding()).allowed is False


# ---------------------------------------------------------------------------
# 전선 검사 공용 함수
# ---------------------------------------------------------------------------


def test_find_egress_leaks_walks_keys_values_and_canaries() -> None:
    body = {"extra": {"metadata": {"actor_id": "a"}}, "inputs": {"x": ["mail hong@example.com"]}}

    assert {"identity_key", "sensitive_value"} <= set(find_egress_leaks(body))
    assert find_egress_leaks({"name": "ok"}, canaries=frozenset({"ok"})) == ("canary",)
    assert find_egress_leaks({"name": "fine", "n": 3}) == ()
