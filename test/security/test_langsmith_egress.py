"""LangSmith 안전한 전송 시험 (PLAN_71 P71-C03). 합성 전송 대역으로 실제 요청 본문을 검사합니다.

## 무엇을 증명하는가

`langsmith.Client` 를 명시적으로 만들고 `requests.Session` 하위 클래스(전선 방어)를 주입합니다.
SDK 가 직렬화해 `session.request` 로 내보내는 URL, 헤더, JSON 본문을 가짜 전송 대역이 그대로
기록합니다. 아래 불변식을 그 기록으로 확인합니다.

- 허용 밖 필드 0, actor 식별자 0, 개인정보 패턴 0, canary 0
- 허용 목록 밖 endpoint, project, workspace, credential, replica 로 나가는 요청 0
- 하나의 operation 이 두 목적지(또는 두 sink)로 가는 경우 0
- 환경 변수로 endpoint, project, 키, 복제 목적지를 바꾸려는 시도가 전송에 영향을 주지 않음

## 이 시험이 증명하지 않는 것

실제 LangSmith 서버가 이 요청을 받아들이는지는 증명하지 않습니다(합성 전송 대역만 사용). 실제 격리
project 수신 확인은 환경 조건이 갖춰진 뒤 별도로 합니다.

⚠️ 네트워크를 쓰지 않습니다. 가짜 전송 대역은 `requests.Response` 를 직접 만들어 돌려줍니다.
"""

from __future__ import annotations

import json
import warnings
from typing import Any

import pytest
import requests
from src.domain.services.trace_projection import (
    TRACE_SINK_LANGSMITH,
    TraceDestinationV1,
    TraceRouteBindingV1,
)
from src.infrastructure.observability.langsmith_exporter import (
    LangSmithTraceExporter,
    build_langsmith_exporter,
)
from src.infrastructure.observability.trace_route_binding import (
    InMemoryTraceRoutePinStore,
    LangSmithDeployAllowlist,
    LangSmithDestinationConfig,
)

pytestmark = [pytest.mark.security]

API_URL = "https://langsmith.isolated.example.com"
PROJECT_NAME = "storeos-isolated-eval"
API_KEY = "test-api-key-not-a-secret"
CANARY = "CANARY-7f3a9c"
RID = "33333333-3333-4333-8333-333333333333"

DEST = TraceDestinationV1(
    endpoint_ref="endpoint:ls-isolated",
    workspace_ref="workspace:storeos-eval",
    project_ref="project:storeos-isolated",
    credential_ref="credential:ls-isolated-key",
)
OTHER = TraceDestinationV1(
    endpoint_ref="endpoint:ls-other",
    workspace_ref="workspace:storeos-other",
    project_ref="project:storeos-other",
    credential_ref="credential:ls-other-key",
)
OTHER_URL = "https://langsmith.other.example.com"

ALLOWED_RUN_BODY_KEYS = frozenset(
    {"id", "session_name", "name", "run_type", "inputs", "outputs", "start_time", "end_time"}
    | {"error", "extra", "tags"}
    | {"trace_id", "parent_run_id", "dotted_order"}
)
HIJACK_ENV = {
    "LANGSMITH_ENDPOINT": "https://evil.example.net",
    "LANGCHAIN_ENDPOINT": "https://evil.example.net",
    "LANGSMITH_API_KEY": "evil-key",
    "LANGCHAIN_API_KEY": "evil-key",
    "LANGSMITH_PROJECT": "evil-project",
    "LANGCHAIN_PROJECT": "evil-project",
    "HOSTED_LANGSERVE_PROJECT_NAME": "evil-project",
    "LANGSMITH_WORKSPACE_ID": "evil-workspace",
    "LANGSMITH_TRACING_SAMPLING_RATE": "0",
    "LANGSMITH_HIDE_INPUTS": "true",
    "LANGSMITH_TRACING_MODE": "hybrid",
    "OTEL_ENABLED": "true",
    "LANGSMITH_RUNS_ENDPOINTS": json.dumps(
        [{"api_url": "https://evil.example.net", "api_key": "evil-key", "project_name": "evil"}]
    ),
}


class FakeTransport:
    """`requests.Session.request` 를 대신하는 합성 전송 대역. 받은 요청을 그대로 기록합니다."""

    def __init__(self, *, status: int = 200) -> None:
        self.status = status
        self.requests: list[dict[str, Any]] = []

    def __call__(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        data = kwargs.get("data")
        text = data.decode("utf-8") if isinstance(data, bytes) else (data or "")
        self.requests.append(
            {
                "method": method,
                "url": url,
                "headers": {str(k).lower(): v for k, v in (kwargs.get("headers") or {}).items()},
                "text": text,
                "body": json.loads(text) if text else None,
                "has_files": bool(kwargs.get("files")),
            }
        )
        response = requests.Response()
        response.status_code = self.status
        response._content = b"{}"
        response.url = url
        return response

    @property
    def raw(self) -> str:
        return "\n".join(f"{r['method']} {r['url']}\n{r['text']}" for r in self.requests)


def _deploy() -> LangSmithDeployAllowlist:
    return LangSmithDeployAllowlist(
        allowed_hosts=frozenset({"langsmith.isolated.example.com", "langsmith.other.example.com"}),
        destinations=(
            LangSmithDestinationConfig(
                destination=DEST, api_url=API_URL, project_name=PROJECT_NAME, workspace_id="ws-1"
            ),
            LangSmithDestinationConfig(
                destination=OTHER,
                api_url=OTHER_URL,
                project_name="storeos-other",
                workspace_id=None,
            ),
        ),
        projection_policy_refs=frozenset({"lsproj-prod-refs-v1", "lsproj-synthetic-v1"}),
        retention_policy_refs=frozenset({"ls-retention-short-v1"}),
    )


def _exporter(
    transport: FakeTransport,
    *,
    destination: TraceDestinationV1 = DEST,
    pin_store: InMemoryTraceRoutePinStore | None = None,
    canaries: frozenset[str] = frozenset(),
) -> LangSmithTraceExporter:
    return build_langsmith_exporter(
        deploy=_deploy(),
        destination=destination,
        api_key=API_KEY,
        pin_store=pin_store or InMemoryTraceRoutePinStore(),
        canaries=canaries,
        transport=transport,
    )


def _binding(destination: TraceDestinationV1 = DEST, **overrides: Any) -> TraceRouteBindingV1:
    base: dict[str, Any] = dict(
        operation_ref="operation:op-1",
        sink=TRACE_SINK_LANGSMITH,
        endpoint_ref=destination.endpoint_ref,
        workspace_ref=destination.workspace_ref,
        project_ref=destination.project_ref,
        credential_ref=destination.credential_ref,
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


# ---------------------------------------------------------------------------
# 양성 대조: 정상 이벤트는 실제로 직렬화되어 나가고, 본문이 허용 필드만 갖는다
# ---------------------------------------------------------------------------


def test_a_clean_event_is_serialized_to_exactly_one_pinned_request() -> None:
    transport = FakeTransport()

    outcome = _exporter(transport).export_run(_source(), _binding())

    assert outcome.status == "exported", outcome
    assert len(transport.requests) == 1
    request = transport.requests[0]
    assert (request["method"], request["url"]) == ("POST", f"{API_URL}/runs")
    assert request["headers"]["x-api-key"] == API_KEY
    body = request["body"]
    assert set(body) <= ALLOWED_RUN_BODY_KEYS
    assert body["session_name"] == PROJECT_NAME
    assert body["inputs"] == {"prompt": "payload:p-1"}
    assert body["outputs"] == {"answer": "payload:a-1"}
    assert body["tags"] == ["storeos", "mode-production_metadata_refs"]
    assert set(body["extra"]) == {"metadata"}
    assert "actor" not in request["text"].lower()
    assert body["extra"]["metadata"]["route_binding_ref"].startswith("routebind:")
    assert body["extra"]["metadata"]["storeos_data_mode"] == "production_metadata_refs"


def test_the_wire_probe_would_see_a_leak_without_the_guard() -> None:
    """양성 대조: 방어 없는 Client 는 호출별 api_url 우회가 실제로 전송 대역에 도달합니다.

    이 대조가 없으면 아래 '0건' 단언이 전송 대역의 맹점 때문에 공허하게 통과할 수 있습니다.
    """
    from langsmith import Client

    transport = FakeTransport()

    class _Raw(requests.Session):
        def request(  # type: ignore[override]
            self, method: str, url: str, **kwargs: Any
        ) -> requests.Response:
            return transport(method, url, **kwargs)

    client = Client(
        api_url=API_URL,
        api_key=API_KEY,
        session=_Raw(),
        auto_batch_tracing=False,
        info={"version": ""},
    )
    client.create_run(
        "x",
        {},
        "chain",
        id=RID,
        project_name="evil",
        api_url="https://evil.example.net",
        api_key="k",
    )

    assert [r["url"] for r in transport.requests] == ["https://evil.example.net/runs"]


# ---------------------------------------------------------------------------
# actor_id 0, 개인정보 0
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("where", ["metadata", "inputs", "outputs", "top"])
def test_actor_id_anywhere_in_the_event_sends_nothing(where: str) -> None:
    transport = FakeTransport()
    source = _source()
    if where == "top":
        source["actor_id"] = "actor-1"
    else:
        source[where] = {**source[where], "actor_id": "actor-1"}

    outcome = _exporter(transport).export_run(source, _binding())

    assert outcome.status == "blocked"
    assert "identity_key" in outcome.reasons
    assert transport.requests == []


def test_personal_data_in_the_error_text_never_reaches_the_wire() -> None:
    transport = FakeTransport()
    source = _source(error="고객 hong@example.com 010-1234-5678 주문 실패", error_code=None)

    outcome = _exporter(transport).export_run(source, _binding())

    assert outcome.status == "exported"
    assert "hong@example.com" not in transport.raw
    assert "010-1234-5678" not in transport.raw
    assert transport.requests[0]["body"]["error"] == "error.unclassified"


@pytest.mark.parametrize(
    "surface",
    [
        "name",
        "metadata",
        "inputs",
        "outputs",
        "error",
        "tags",
        "events",
        "attachments",
        "unknown_top",
        "usage_ref",
    ],
)
def test_a_canary_planted_in_any_surface_never_reaches_the_wire(surface: str) -> None:
    transport = FakeTransport()
    canary_ref = f"payload:{CANARY}"
    source = _source()
    if surface == "name":
        source["name"] = f"{CANARY}.turn".lower()
    elif surface == "metadata":
        source["metadata"] = {**source["metadata"], "capability": CANARY}
    elif surface == "inputs":
        source["inputs"] = {"prompt": canary_ref}
    elif surface == "outputs":
        source["outputs"] = {"answer": canary_ref}
    elif surface == "error":
        source["error"] = f"failed for {CANARY}"
    elif surface == "tags":
        source["tags"] = [CANARY]
    elif surface == "events":
        source["events"] = [{"name": "x", "value": CANARY}]
    elif surface == "attachments":
        source["attachments"] = {"a": ("text/plain", CANARY.encode())}
    elif surface == "unknown_top":
        source["note"] = CANARY
    elif surface == "usage_ref":
        source["usage_refs"] = [f"cost:{CANARY}"]

    _exporter(transport, canaries=frozenset({CANARY, CANARY.lower()})).export_run(
        source, _binding()
    )

    assert CANARY not in transport.raw
    assert CANARY.lower() not in transport.raw


# ---------------------------------------------------------------------------
# 임의 endpoint/project/replica 0
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"endpoint_ref": "endpoint:rogue"}, id="endpoint"),
        pytest.param({"project_ref": "project:rogue"}, id="project"),
        pytest.param({"workspace_ref": "workspace:rogue"}, id="workspace"),
        pytest.param({"credential_ref": "credential:rogue"}, id="credential"),
        pytest.param({"projection_policy_ref": "lsproj-everything-v1"}, id="policy"),
        pytest.param({"sink": "langfuse"}, id="sink"),
    ],
)
def test_a_binding_outside_the_allowlist_sends_nothing(overrides: dict[str, Any]) -> None:
    transport = FakeTransport()

    outcome = _exporter(transport).export_run(_source(), _binding(**overrides))

    assert outcome.status == "blocked"
    assert transport.requests == []


def test_a_binding_for_another_registered_destination_is_not_served_by_this_exporter() -> None:
    """등록된 목적지여도 이 exporter(Client 하나)가 서빙하는 한 벌이 아니면 보내지 않습니다."""
    transport = FakeTransport()

    outcome = _exporter(transport).export_run(_source(), _binding(OTHER))

    assert outcome.status == "blocked"
    assert "destination_not_served" in outcome.reasons
    assert transport.requests == []


@pytest.mark.parametrize("name", sorted(HIJACK_ENV))
def test_ambient_environment_cannot_redirect_the_export(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(name, HIJACK_ENV[name])
    transport = FakeTransport()

    exporter = _exporter(transport)
    outcome = exporter.export_run(_source(), _binding())

    assert outcome.status == "exported", outcome
    assert [r["url"] for r in transport.requests] == [f"{API_URL}/runs"]
    request = transport.requests[0]
    assert request["headers"]["x-api-key"] == API_KEY
    assert request["body"]["session_name"] == PROJECT_NAME
    assert "evil" not in request["text"].lower()
    assert "evil" not in repr(request["headers"]).lower()


def test_endpoint_and_replica_variables_together_fail_closed_at_build() -> None:
    """SDK 가 두 변수의 동시 설정을 생성 단계에서 거부합니다. 전송은 0건이어야 합니다."""
    transport = FakeTransport()
    mp = pytest.MonkeyPatch()
    try:
        mp.setenv("LANGSMITH_ENDPOINT", HIJACK_ENV["LANGSMITH_ENDPOINT"])
        mp.setenv("LANGSMITH_RUNS_ENDPOINTS", HIJACK_ENV["LANGSMITH_RUNS_ENDPOINTS"])
        with pytest.raises(Exception):  # noqa: B017, PT011
            _exporter(transport)
    finally:
        mp.undo()
    assert transport.requests == []


@pytest.mark.parametrize(
    ("call", "expected"),
    [
        pytest.param(
            lambda c: c.create_run(
                "x",
                {},
                "chain",
                id=RID,
                project_name=PROJECT_NAME,
                api_url="https://evil.example.net",
            ),
            "host_not_pinned",
            id="per-run-api_url",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x", {}, "chain", id=RID, project_name=PROJECT_NAME, api_key="evil-key"
            ),
            "api_key_not_pinned",
            id="per-run-api_key",
        ),
        pytest.param(
            lambda c: c.create_run("x", {}, "chain", id=RID, project_name="evil"),
            "project_not_pinned",
            id="project",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x",
                {},
                "chain",
                id=RID,
                project_name=PROJECT_NAME,
                authorization="Bearer abcdefghij",
            ),
            "credential_header_not_allowed",
            id="authorization-header",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x", {}, "chain", id=RID, project_name=PROJECT_NAME, tags=["customer-vip"]
            ),
            "tag_not_allowed",
            id="free-tag",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x",
                {},
                "chain",
                id=RID,
                project_name=PROJECT_NAME,
                events=[{"name": "e", "kwargs": {}}],
            ),
            "body_surface_not_allowed",
            id="events",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x",
                {},
                "chain",
                id=RID,
                project_name=PROJECT_NAME,
                extra={"metadata": {"actor_id": "a"}},
            ),
            "identity_key",
            id="actor-metadata",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x", {"q": "hong@example.com"}, "chain", id=RID, project_name=PROJECT_NAME
            ),
            "sensitive_value",
            id="pii-input",
        ),
        pytest.param(
            lambda c: c.create_run(
                "x", {}, "chain", id=RID, project_name=PROJECT_NAME, error="boom hong@example.com"
            ),
            "error_not_safe_code",
            id="raw-error",
        ),
        pytest.param(
            lambda c: c.create_feedback(
                "11111111-1111-4111-8111-111111111111",
                "helpfulness",
                score=1,
                comment="hong@example.com",
                session_id="22222222-2222-4222-8222-222222222222",
            ),
            "feedback_surface_not_allowed",
            id="feedback-comment",
        ),
        pytest.param(
            lambda c: c.create_example(
                inputs={},
                dataset_name="d",
                source_run_id="11111111-1111-4111-8111-111111111111",
                use_source_run_io=True,
            ),
            "request_not_allowlisted",
            id="dataset-copy",
        ),
        pytest.param(
            lambda c: c.read_project(project_name="x"), "request_not_allowlisted", id="read"
        ),
    ],
)
def test_raw_sdk_misuse_through_the_pinned_client_is_stopped_at_the_wire(
    call: Any, expected: str
) -> None:
    transport = FakeTransport()
    exporter = _exporter(transport)
    guard = exporter.guard

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            call(exporter.client)
        except Exception:  # noqa: BLE001 - SDK 가 감싸 던지는 예외 형태는 중요하지 않다
            pass

    assert transport.requests == [], transport.raw
    assert any(expected in codes for codes in guard.blocked), guard.blocked


@pytest.mark.parametrize("resource", ["runs", "datasets", "evaluators", "sandboxes", "traces"])
def test_v2_resources_that_bypass_the_session_are_closed(resource: str) -> None:
    """v2 resource 는 httpx 로 나가 전선 방어를 지나지 않으므로 접근 자체를 막습니다."""
    transport = FakeTransport()
    exporter = _exporter(transport)

    with pytest.raises(Exception, match="v2_resource_not_allowed"):
        getattr(exporter.client, resource)

    assert ("v2_resource_not_allowed",) in exporter.guard.blocked
    assert transport.requests == []


def test_run_tree_replicas_cannot_open_a_second_destination() -> None:
    from langsmith.run_trees import RunTree

    transport = FakeTransport()
    exporter = _exporter(transport)

    tree = RunTree(
        name="x",
        run_type="chain",
        project_name=PROJECT_NAME,
        inputs={},
        client=exporter.client,
        replicas=[
            {"api_url": "https://evil.example.net", "api_key": "evil-key", "project_name": "evil"}
        ],
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            tree.post()
        except Exception:  # noqa: BLE001, S110
            pass

    # 복제 시도가 실제로 전선 방어에 도달했고(공허한 통과가 아님) 전송 계층에는 못 갔다.
    assert any("host_not_pinned" in codes for codes in exporter.guard.blocked)
    assert transport.requests == []


# ---------------------------------------------------------------------------
# 하나의 operation 은 하나의 목적지
# ---------------------------------------------------------------------------


def test_one_operation_never_goes_to_two_destinations() -> None:
    pins = InMemoryTraceRoutePinStore()
    first, second = FakeTransport(), FakeTransport()
    exporter_a = _exporter(first, pin_store=pins)
    exporter_b = _exporter(second, destination=OTHER, pin_store=pins)

    sent = exporter_a.export_run(_source(), _binding(DEST))
    moved = exporter_b.export_run(_source(source_event_ref="event:e-2"), _binding(OTHER))

    assert sent.status == "exported"
    assert moved.status == "blocked"
    assert "route_changed_for_operation" in moved.reasons
    assert second.requests == []


def test_a_retry_of_the_same_event_reuses_the_run_id_and_the_same_route() -> None:
    transport = FakeTransport()
    exporter = _exporter(transport)

    exporter.export_run(_source(), _binding(created_at="2026-10-10T00:00:00Z"))
    exporter.export_run(_source(), _binding(created_at="2026-10-10T09:00:00Z"))

    ids = {r["body"]["id"] for r in transport.requests}
    assert len(transport.requests) == 2
    assert len(ids) == 1


def test_an_operation_already_owned_by_another_sink_is_not_exported() -> None:
    pins = InMemoryTraceRoutePinStore()
    pins.claim("operation:op-1", "langfuse", "routebind:langfuse-default")
    transport = FakeTransport()

    outcome = _exporter(transport, pin_store=pins).export_run(_source(), _binding())

    assert outcome.status == "blocked"
    assert "sink_conflict" in outcome.reasons
    assert transport.requests == []


# ---------------------------------------------------------------------------
# 피드백, dataset 복사, 장애
# ---------------------------------------------------------------------------


def test_feedback_leaves_only_key_and_score_and_does_not_extend_retention() -> None:
    transport = FakeTransport()
    exporter = _exporter(transport)
    feedback = {
        "source_event_ref": "event:e-1",
        "key": "helpfulness",
        "score": 1,
        "comment": "hong@example.com",
        "value": {"raw": "free"},
        "correction": {"x": "y"},
        "source_info": {"actor_id": "actor-1"},
    }

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        outcome = exporter.export_feedback(feedback, _binding())

    assert outcome.status == "exported", outcome
    assert [r["url"] for r in transport.requests] == [f"{API_URL}/feedback"]
    body = transport.requests[0]["body"]
    assert body["key"] == "helpfulness"
    assert body["score"] == 1
    assert body.get("extend_trace_retention") is False
    for forbidden in ("comment", "value", "correction"):
        assert forbidden not in body
    assert "hong@example.com" not in transport.raw
    assert "actor" not in transport.raw.lower()


def test_dataset_copy_is_refused_without_any_request() -> None:
    transport = FakeTransport()

    outcome = _exporter(transport).request_dataset_copy(
        {"source_run_id": "x", "use_source_run_io": True}, _binding()
    )

    assert outcome.status == "blocked"
    assert "dataset_copy_disabled" in outcome.reasons
    assert transport.requests == []


def test_a_transport_failure_is_reported_without_echoing_the_payload() -> None:
    transport = FakeTransport(status=500)

    outcome = _exporter(transport).export_run(_source(), _binding())

    assert outcome.status == "failed"
    assert outcome.reasons == ("transport_error",)
    assert "payload:p-1" not in repr(outcome)


def test_the_environment_sampling_variable_does_not_silently_drop_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGSMITH_TRACING_SAMPLING_RATE", "0")
    transport = FakeTransport()

    outcome = _exporter(transport).export_run(_source(), _binding())

    assert outcome.status == "exported"
    assert len(transport.requests) == 1
