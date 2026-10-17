"""LangSmith 배포 allowlist 와 route pin 시험 (PLAN_71 P71-C03). 네트워크를 쓰지 않습니다."""

from __future__ import annotations

import pytest
from src.domain.services.trace_projection import TraceDestinationV1
from src.infrastructure.observability.trace_route_binding import (
    InMemoryTraceRoutePinStore,
    LangSmithDeployAllowlist,
    LangSmithDestinationConfig,
    LangSmithEndpointError,
    validated_langsmith_endpoint,
)

DEST = TraceDestinationV1(
    endpoint_ref="endpoint:ls-isolated",
    workspace_ref="workspace:w",
    project_ref="project:p",
    credential_ref="credential:k",
)
HOSTS = frozenset({"langsmith.isolated.example.com"})


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("ftp://langsmith.isolated.example.com", id="scheme"),
        pytest.param("not-a-url", id="malformed"),
        pytest.param("https://user:pw@langsmith.isolated.example.com", id="credentials"),
        pytest.param("https://langsmith.isolated.example.com/?k=v", id="query"),
        pytest.param("https://langsmith.isolated.example.com/#f", id="fragment"),
        pytest.param("http://langsmith.isolated.example.com", id="plaintext-remote"),
        pytest.param("https://evil.example.net", id="host-not-listed"),
        pytest.param("https://langsmith.isolated.example.com.evil.net", id="suffix-trick"),
    ],
)
def test_refused_endpoints(url: str) -> None:
    with pytest.raises(LangSmithEndpointError):
        validated_langsmith_endpoint(url, allowed_hosts=HOSTS, prod=False)


def test_an_empty_host_allowlist_refuses_everything() -> None:
    with pytest.raises(LangSmithEndpointError):
        validated_langsmith_endpoint(
            "https://langsmith.isolated.example.com", allowed_hosts=frozenset(), prod=False
        )


def test_the_listed_host_is_accepted_and_trailing_slash_is_removed() -> None:
    url = validated_langsmith_endpoint(
        "https://langsmith.isolated.example.com/", allowed_hosts=HOSTS, prod=True
    )

    assert url == "https://langsmith.isolated.example.com"


def test_local_plaintext_is_allowed_only_outside_prod() -> None:
    hosts = frozenset({"localhost"})

    assert validated_langsmith_endpoint("http://localhost:1984", allowed_hosts=hosts, prod=False)
    with pytest.raises(LangSmithEndpointError):
        validated_langsmith_endpoint("http://localhost:1984", allowed_hosts=hosts, prod=True)


def test_the_langfuse_sink_host_variable_is_not_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Langfuse 싱크의 allowlist(`STOREOS_TRACE_SINK_HOSTS`)와 섞이지 않습니다."""
    monkeypatch.setenv("STOREOS_TRACE_SINK_HOSTS", "langsmith.isolated.example.com")

    with pytest.raises(LangSmithEndpointError):
        validated_langsmith_endpoint(
            "https://langsmith.isolated.example.com", allowed_hosts=frozenset(), prod=False
        )


def test_deploy_allowlist_validates_every_destination_at_construction() -> None:
    bad = LangSmithDestinationConfig(
        destination=DEST, api_url="https://evil.example.net", project_name="p"
    )

    with pytest.raises(LangSmithEndpointError):
        LangSmithDeployAllowlist(
            allowed_hosts=HOSTS,
            destinations=(bad,),
            projection_policy_refs=frozenset({"lsproj-prod-refs-v1"}),
            retention_policy_refs=frozenset({"ls-retention-short-v1"}),
        )


def test_deploy_allowlist_refuses_duplicate_refs_with_different_urls() -> None:
    first = LangSmithDestinationConfig(
        destination=DEST, api_url="https://langsmith.isolated.example.com", project_name="a"
    )
    second = LangSmithDestinationConfig(
        destination=DEST, api_url="https://langsmith.isolated.example.com", project_name="b"
    )

    with pytest.raises(ValueError, match="duplicate"):
        LangSmithDeployAllowlist(
            allowed_hosts=HOSTS,
            destinations=(first, second),
            projection_policy_refs=frozenset({"lsproj-prod-refs-v1"}),
            retention_policy_refs=frozenset({"ls-retention-short-v1"}),
        )


def test_pin_store_claims_are_idempotent_per_route_and_conflict_otherwise() -> None:
    pins = InMemoryTraceRoutePinStore()

    assert pins.claim("operation:a", "langsmith", "routebind:1").ok
    assert pins.claim("operation:a", "langsmith", "routebind:1").ok
    moved = pins.claim("operation:a", "langsmith", "routebind:2")
    other_sink = pins.claim("operation:a", "langfuse", "routebind:1")
    other_operation = pins.claim("operation:b", "langsmith", "routebind:2")

    assert not moved.ok and moved.reason == "route_changed_for_operation"
    assert not other_sink.ok and other_sink.reason == "sink_conflict"
    assert other_operation.ok
