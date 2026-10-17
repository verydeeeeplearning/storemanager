"""운영 추적 sink 선택과 LangSmith 설정 해석 (PLAN_71 P71-C08)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.infrastructure.observability.trace_sink_selection import (
    langsmith_settings_from_env,
    langsmith_sink_accepted,
    resolve_trace_sink_plan,
)

GOOD = {
    "LANGSMITH_API_KEY": "key-not-a-secret",
    "LANGSMITH_PROJECT": "storeos-iso",
    "LANGSMITH_ENDPOINT": "https://langsmith.isolated.example.com",
    "STOREOS_LANGSMITH_HOSTS": "langsmith.isolated.example.com",
}


def test_the_default_keeps_the_existing_langfuse_path() -> None:
    plan = resolve_trace_sink_plan({})
    assert (plan.selected, plan.previous, plan.diagnostics) == ("langfuse", None, ())
    assert resolve_trace_sink_plan({"STOREOS_TRACE_SINK": "  "}).selected == "langfuse"


@pytest.mark.parametrize("value", ["langfuse", "langsmith", "none", "LangSmith"])
def test_a_known_value_selects_exactly_that_sink(value: str) -> None:
    plan = resolve_trace_sink_plan({"STOREOS_TRACE_SINK": value})
    assert plan.selected == value.lower() and plan.diagnostics == ()


@pytest.mark.parametrize("value", ["langsmit", "both", "langfuse,langsmith", "otel"])
def test_a_typo_closes_the_sink_instead_of_opening_another(value: str) -> None:
    plan = resolve_trace_sink_plan({"STOREOS_TRACE_SINK": value})
    assert plan.selected == "none" and plan.diagnostics == ("trace_sink_value_invalid",)


def test_a_switch_needs_both_the_previous_sink_and_a_valid_time() -> None:
    env = {
        "STOREOS_TRACE_SINK": "langsmith",
        "STOREOS_TRACE_SINK_PREVIOUS": "langfuse",
        "STOREOS_TRACE_SINK_SWITCH_AT": "2026-10-10T12:00:00Z",
    }
    plan = resolve_trace_sink_plan(env)
    assert plan.is_switching and plan.previous == "langfuse"
    assert plan.switch_at == datetime(2026, 10, 10, 12, tzinfo=UTC)

    for broken in ("", "yesterday", "2026-13-40"):
        closed = resolve_trace_sink_plan({**env, "STOREOS_TRACE_SINK_SWITCH_AT": broken})
        assert closed.selected == "none" and not closed.is_switching
        assert closed.diagnostics == ("trace_sink_switch_at_invalid",)


@pytest.mark.parametrize("previous", ["langsmith", "nope"])
def test_the_previous_sink_must_differ_and_be_known(previous: str) -> None:
    plan = resolve_trace_sink_plan(
        {
            "STOREOS_TRACE_SINK": "langsmith",
            "STOREOS_TRACE_SINK_PREVIOUS": previous,
            "STOREOS_TRACE_SINK_SWITCH_AT": "2026-10-10T12:00:00Z",
        }
    )
    assert plan.selected == "none" and plan.diagnostics == ("trace_sink_previous_invalid",)


def test_a_full_langsmith_configuration_opens() -> None:
    settings, diagnostics = langsmith_settings_from_env(GOOD)
    assert diagnostics == () and settings is not None
    assert settings.project == "storeos-iso" and settings.workspace_id is None
    assert "key-not-a-secret" not in repr(settings), "키가 repr 로 샌다"


@pytest.mark.parametrize(
    ("missing", "code"),
    [
        ("LANGSMITH_API_KEY", "langsmith_api_key_missing"),
        ("LANGSMITH_PROJECT", "langsmith_project_missing"),
        ("LANGSMITH_ENDPOINT", "langsmith_endpoint_missing"),
    ],
)
def test_a_missing_value_closes_the_sink_with_a_code_not_a_value(missing: str, code: str) -> None:
    env = {k: v for k, v in GOOD.items() if k != missing}
    settings, diagnostics = langsmith_settings_from_env(env)
    assert settings is None and code in diagnostics
    assert not any("key-not-a-secret" in d or "example.com" in d for d in diagnostics)
    assert langsmith_sink_accepted(env) is False


def test_the_endpoint_must_be_in_the_allowlist() -> None:
    env = {**GOOD, "STOREOS_LANGSMITH_HOSTS": "other.example.com"}
    settings, diagnostics = langsmith_settings_from_env(env)
    assert settings is None and diagnostics == ("langsmith_endpoint_rejected",)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://langsmith.isolated.example.com",
        "https://user:pw@langsmith.isolated.example.com",
        "https://langsmith.isolated.example.com?x=1",
        "ftp://langsmith.isolated.example.com",
        "not-a-url",
    ],
)
def test_malformed_or_plaintext_endpoints_are_rejected(endpoint: str) -> None:
    settings, diagnostics = langsmith_settings_from_env({**GOOD, "LANGSMITH_ENDPOINT": endpoint})
    assert settings is None and "langsmith_endpoint_rejected" in diagnostics


def test_without_an_allowlist_dev_trusts_only_the_given_host_and_prod_refuses() -> None:
    env = {k: v for k, v in GOOD.items() if k != "STOREOS_LANGSMITH_HOSTS"}
    settings, diagnostics = langsmith_settings_from_env(env)
    assert diagnostics == () and settings is not None
    assert settings.allowed_hosts == frozenset({"langsmith.isolated.example.com"})

    prod, prod_diag = langsmith_settings_from_env({**env, "APP_ENV": "prod"})
    assert prod is None and prod_diag == ("langsmith_hosts_missing",)


@pytest.mark.parametrize(
    "name",
    ["LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"],
)
def test_langchain_ambient_tracing_keeps_the_guarded_sink_closed(name: str) -> None:
    """환경 변수만으로 켜지는 자동 추적은 투영과 전선 방어를 지나지 않는다."""
    settings, diagnostics = langsmith_settings_from_env({**GOOD, name: "true"})
    assert settings is None and "langsmith_ambient_tracing_enabled" in diagnostics

    off, _ = langsmith_settings_from_env({**GOOD, name: "false"})
    assert off is not None


def test_destination_refs_hide_the_url_the_project_and_the_key() -> None:
    settings, _ = langsmith_settings_from_env(GOOD)
    assert settings is not None
    refs = settings.destination
    joined = "|".join(
        (refs.endpoint_ref, refs.workspace_ref, refs.project_ref, refs.credential_ref)
    )
    for secret in ("example.com", "storeos-iso", "key-not-a-secret"):
        assert secret not in joined
    other, _ = langsmith_settings_from_env({**GOOD, "LANGSMITH_PROJECT": "another"})
    assert other is not None and other.destination.project_ref != refs.project_ref
