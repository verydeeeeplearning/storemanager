"""P71-C07: 평가 전용 Agent Server 진입점 초안의 인증·차단 계약(서버는 실행하지 않습니다)."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from langgraph_sdk import Auth
from src.infrastructure.evaluation import agent_server
from src.infrastructure.evaluation.replay_auth import ReplayGrant, encode_grant, sign_grant
from test.unit.evaluation.test_replay_auth import KEY, NOW, OWNER, RUN, STORE, TENANT

ROOT = Path(__file__).resolve().parents[3]
HEADER = agent_server.GRANT_HEADER.encode()


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STOREOS_REPLAY_GRANT_KEY", KEY.decode())
    monkeypatch.setattr(agent_server, "_now", lambda: NOW)
    monkeypatch.setattr(agent_server, "_provider", None)
    monkeypatch.setattr(agent_server, "_access_check", lambda grant: None, raising=False)


def _grant(**changes: Any) -> ReplayGrant:
    base: dict[str, Any] = {
        "grant_id": "grant-1",
        "source_run_id": RUN,
        "tenant_id": TENANT,
        "store_id": STORE,
        "actor_id": OWNER,
        "issued_at": NOW,
        "expires_at": NOW + timedelta(seconds=120),
    }
    return sign_grant(KEY, ReplayGrant(**{**base, **changes}))


def _authenticate(headers: dict[bytes, bytes]) -> Any:
    return asyncio.run(agent_server.authenticate(headers))


def test_a_valid_signed_grant_becomes_the_server_identity() -> None:
    user = _authenticate({HEADER: encode_grant(_grant()).encode()})
    assert user["identity"] == "grant-1"
    assert (user["tenant_id"], user["store_id"], user["actor_id"]) == (TENANT, STORE, OWNER)
    assert user["source_run_id"] == RUN


def test_authentication_fails_closed_without_current_access_checks(monkeypatch: Any) -> None:
    monkeypatch.setattr(agent_server, "_access_check", None)
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        _authenticate({HEADER: encode_grant(_grant()).encode()})
    assert caught.value.status_code == 401


def test_revoked_membership_blocks_state_reads_too(monkeypatch: Any) -> None:
    from src.domain.errors import PermissionDenied

    def revoked(grant: Any) -> None:
        raise PermissionDenied("membership revoked")

    monkeypatch.setattr(agent_server, "_access_check", revoked)
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        _authenticate({HEADER: encode_grant(_grant()).encode()})
    assert caught.value.status_code == 401


@pytest.mark.parametrize("case", ["unicode_signature", "non_utf8_header"])
def test_malformed_credentials_produce_401_instead_of_an_internal_error(case: str) -> None:
    if case == "non_utf8_header":
        headers = {HEADER: b"\xff"}
    else:
        import base64

        body = json.loads(base64.urlsafe_b64decode(encode_grant(_grant()) + "=="))
        body["signature"] = "한글"
        headers = {HEADER: base64.urlsafe_b64encode(json.dumps(body).encode())}
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        _authenticate(headers)
    assert caught.value.status_code == 401


@pytest.mark.parametrize("case", ["missing", "garbage", "forged", "expired", "no_key", "short_key"])
def test_every_other_request_is_rejected_with_401(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers: dict[bytes, bytes] = {HEADER: encode_grant(_grant()).encode()}
    if case == "missing":
        headers = {}
    elif case == "garbage":
        headers = {HEADER: b"not-a-grant"}
    elif case == "forged":
        headers = {HEADER: encode_grant(sign_grant(b"x" * 32, _grant())).encode()}
    elif case == "expired":
        monkeypatch.setattr(agent_server, "_now", lambda: NOW + timedelta(hours=1))
    elif case == "no_key":
        monkeypatch.delenv("STOREOS_REPLAY_GRANT_KEY")
    elif case == "short_key":
        monkeypatch.setenv("STOREOS_REPLAY_GRANT_KEY", "short")
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        _authenticate(headers)
    assert caught.value.status_code == 401


def test_threads_are_owned_by_the_grant_and_other_resources_are_denied() -> None:
    ctx = SimpleNamespace(user=SimpleNamespace(identity="grant-1"))
    value: dict[str, Any] = {}
    assert asyncio.run(agent_server.thread_owner(ctx, value)) == {"owner": "grant-1"}
    assert value["metadata"]["owner"] == "grant-1"
    spoofed: dict[str, Any] = {"metadata": {"owner": "grant-2"}}
    assert asyncio.run(agent_server.thread_owner(ctx, spoofed)) == {"owner": "grant-1"}
    assert spoofed["metadata"]["owner"] == "grant-1"
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        asyncio.run(agent_server.deny_everything_else(ctx, {}))
    assert caught.value.status_code == 403


def test_handlers_are_registered_on_the_auth_object() -> None:
    # `_handlers` 등은 SDK의 비공개 속성이다. SDK가 바뀌면 이 시험이 먼저 알려 준다.
    assert agent_server.auth._authenticate_handler is agent_server.authenticate
    assert agent_server.auth._global_handlers == [agent_server.deny_everything_else]
    assert set(agent_server.auth._handlers) == {
        ("threads", "create"),
        ("threads", "read"),
        ("threads", "update"),
        ("threads", "search"),
        ("threads", "create_run"),
        ("assistants", "read"),
        ("assistants", "search"),
    }


def test_threadless_runs_are_rejected_and_the_store_context_is_server_owned() -> None:
    ctx = SimpleNamespace(user=SimpleNamespace(identity="grant-1", store_id=STORE))
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        asyncio.run(agent_server.thread_run_owner(ctx, {"thread_id": None}))
    assert caught.value.status_code == 403
    value: dict[str, Any] = {"thread_id": "thread-1", "kwargs": {"context": {"store_id": "forged"}}}
    assert asyncio.run(agent_server.thread_run_owner(ctx, value)) == {"owner": "grant-1"}
    assert value["kwargs"]["context"]["store_id"] == STORE


def test_the_graph_factory_fails_closed_until_a_provider_is_installed() -> None:
    with pytest.raises(agent_server.ReplayServerNotConfigured):
        asyncio.run(agent_server.make_graph({"configurable": {}}))
    sentinel = object()
    agent_server.configure_replay_graph_provider(lambda config: sentinel)
    assert asyncio.run(agent_server.make_graph({"configurable": {}})) is sentinel


@pytest.mark.parametrize(
    "name",
    ["LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"],
)
def test_replay_binding_rejects_automatic_unprojected_tracing(name: str, monkeypatch: Any) -> None:
    from test.unit.evaluation.test_replay_auth import build, source

    authorizer, _, _ = build()
    monkeypatch.setenv(name, "true")
    with pytest.raises(agent_server.ReplayServerNotConfigured, match="automatic tracing"):
        agent_server.configure_replay_server(
            authorizer=authorizer,
            source_resolver=lambda run: source(),
            graph_provider=lambda *args: None,
        )


def test_the_evaluation_langgraph_json_exposes_one_graph_and_closes_everything_else() -> None:
    config = json.loads((ROOT / "langgraph.eval.json").read_text(encoding="utf-8"))
    assert config["graphs"] == {
        "storeos_manager_readonly_replay": ("src.infrastructure.evaluation.agent_server:make_graph")
    }
    assert config["auth"]["path"] == "src.infrastructure.evaluation.agent_server:auth"
    assert config["auth"].get("disable_studio_auth") is True
    assert config["auth"].get("allow_langsmith_api_keys") is not True
    http = config["http"]
    for flag in ("disable_store", "disable_mcp", "disable_a2a", "disable_ui", "disable_webhooks"):
        assert http[flag] is True, flag
    # 비밀 값은 파일에 두지 않는다.
    assert "env" not in config
    assert not (ROOT / "langgraph.json").exists()
