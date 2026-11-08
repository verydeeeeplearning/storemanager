"""암호화·열린 응답·삭제 확인의 반례를 먼저 고정합니다."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from agents.shared.encryption import AES_JSON_KEYS, validate_encryption
from agents.shared.factory import GraphServerNotConfigured
from agents.shared.storage_stream import StorageDeadlineMiddleware

from test.unit.agents.test_server_storage import ctx
from test.unit.agents.test_server_storage import storage as storage  # noqa: F811

pytestmark = pytest.mark.security


@pytest.mark.parametrize(
    "payload",
    (
        {"input": {"unknown_private_field": "synthetic secret"}},
        {"config": {"configurable": {"secret": "synthetic"}}},
        {"config": {"tags": ["synthetic private tag"]}},
        {"config": {"recursion_limit": "synthetic private string"}},
        {"context": {"store_id": "synthetic private string"}},
        {"context": {"unknown_private_field": "synthetic"}},
        {"command": {"update": {"unknown": "synthetic"}}},
    ),
)
def test_unknown_payload_fields_cannot_escape_the_json_encryption_allowlist(payload):
    from agents.shared.payloads import validate_storage_payload

    with pytest.raises((ValueError, TypeError)):
        validate_storage_payload(payload)


def test_inmem_startup_requires_file_persistence_to_be_disabled(storage, monkeypatch):
    from agents.shared.encryption import validate_storage_startup

    monkeypatch.setenv("LANGGRAPH_AES_KEY", "x" * 32)
    monkeypatch.setenv("LANGGRAPH_AES_JSON_KEYS", ",".join(AES_JSON_KEYS))
    monkeypatch.setenv("LANGGRAPH_RUNTIME_EDITION", "inmem")
    monkeypatch.setenv("LANGGRAPH_DISABLE_FILE_PERSISTENCE", "false")
    monkeypatch.delenv("LANGGRAPH_ENCRYPTION", raising=False)
    with pytest.raises(GraphServerNotConfigured, match="file persistence"):
        validate_storage_startup()
    monkeypatch.setenv("LANGGRAPH_DISABLE_FILE_PERSISTENCE", "true")
    validate_storage_startup()


@pytest.mark.parametrize("missing", ("key", "fields", "dependency"))
def test_incomplete_encryption_cannot_start(missing: str, monkeypatch: Any) -> None:
    environ = {
        "LANGGRAPH_AES_KEY": "x" * 32,
        "LANGGRAPH_AES_JSON_KEYS": ",".join(AES_JSON_KEYS),
    }
    if missing == "key":
        environ.pop("LANGGRAPH_AES_KEY")
    elif missing == "fields":
        environ["LANGGRAPH_AES_JSON_KEYS"] = "input"
    else:
        from importlib.metadata import PackageNotFoundError

        def absent(name):
            raise PackageNotFoundError(name)

        monkeypatch.setattr("agents.shared.encryption.version", absent)
    with pytest.raises(GraphServerNotConfigured):
        validate_encryption(environ)


def test_framework_cipher_round_trip_covers_initial_input_and_pending_writes() -> None:
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.serde.encrypted import EncryptedSerializer

    serializer = EncryptedSerializer.from_pycryptodome_aes(key=b"x" * 32)
    sentinel = "P2_SYNTHETIC_PRIVATE_SENTINEL"
    payload = {"__start__": {"messages": [HumanMessage(sentinel)]}, "pending": sentinel}
    kind, raw = serializer.dumps_typed(payload)
    assert "aes" in kind and sentinel.encode() not in raw
    assert serializer.loads_typed((kind, raw))["pending"] == sentinel
    broken = raw[:-1] + bytes([raw[-1] ^ 1])
    with pytest.raises(ValueError):
        serializer.loads_typed((kind, broken))


def test_thread_ttl_is_clamped_in_the_actual_request_body(storage):
    import json

    _, binding, principal, _, _ = storage
    captured = []

    async def app(scope, receive, send):
        captured.append(json.loads((await receive())["body"]))

    async def observe():
        async def receive():
            return {
                "type": "http.request",
                "body": b'{"ttl":{"ttl":999999,"strategy":"keep_latest"}}',
            }

        await StorageDeadlineMiddleware(app)(
            {"type": "http", "method": "POST", "path": "/threads", "user": ctx(principal).user},
            receive,
            None,
        )

    asyncio.run(observe())
    assert captured[0]["ttl"] == {"strategy": "delete", "ttl": 3}


def test_native_json_cipher_covers_the_selected_storage_fields():
    import os
    import subprocess
    import sys
    import textwrap

    environ = os.environ.copy()
    for name in ("LANGSMITH_API_KEY", "LANGCHAIN_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        environ.pop(name, None)
    environ.update(
        {
            "REDIS_URI": "fake",
            "DATABASE_URI": ":memory:",
            "LANGSMITH_TRACING": "false",
            "PYTHONUTF8": "1",
        }
    )
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            textwrap.dedent("""
            import secrets
            from agents.shared.encryption import AES_JSON_KEYS
            import os, asyncio
            os.environ["LANGGRAPH_AES_KEY"] = secrets.token_hex(16)
            os.environ["LANGGRAPH_AES_JSON_KEYS"] = ",".join(AES_JSON_KEYS)
            from langgraph_api.encryption.aes_json import AesEncryptionInstance
            cipher = AesEncryptionInstance(secrets.token_bytes(32), AES_JSON_KEYS)
            private = "P2_PRIVATE_STORAGE_SENTINEL"
            payload = {name: {"nested": private} for name in AES_JSON_KEYS}
            payload["metadata"] = {"storage_ref": "synthetic-public-index"}
            encrypted = cipher.encrypt_json(payload)
            assert private not in str(encrypted)
            assert encrypted["metadata"] == payload["metadata"]
            assert cipher.decrypt_json(encrypted) == payload
            from langgraph_api.encryption.middleware import encrypt_request, decrypt_response
            record = {"input": {"messages": [{"role": "user", "content": private}],
                                "files": {"/scratch/private.txt": {"content": [private]}}},
                      "config": {"recursion_limit": 150,
                                 "configurable": {"langgraph_auth_user": {"secret": private}}},
                      "command": {"resume": {"decisions": [{"type": "edit", "content": private}]}}}
            fields = ["input", "config", "command"]
            protected = asyncio.run(encrypt_request(record, "run", fields))
            assert private not in str(protected), "native API leaves private fields unencrypted"
            assert asyncio.run(decrypt_response(protected, "run", fields)) == record
            print("native AES JSON field round trip passed; metadata remains an index")
        """),
        ],
        env=environ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_expiry_stops_an_already_open_response(storage) -> None:
    _, binding, principal, _, clock = storage
    events = []

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"allowed", "more_body": True})
        clock.now = binding.input_expires_at
        await send({"type": "http.response.body", "body": b"forbidden", "more_body": True})
        await send({"type": "http.response.body", "body": b"still-forbidden", "more_body": False})

    async def observe():
        async def send(event):
            events.append(event)

        await StorageDeadlineMiddleware(app)(
            {"type": "http", "user": ctx(principal).user}, None, send
        )

    asyncio.run(observe())
    bodies = b"".join(event.get("body", b"") for event in events)
    assert bodies == b"allowed"
    assert events[-1]["more_body"] is False


def test_cleanup_does_not_confuse_authentication_failure_with_deletion(storage):
    from agents.shared.storage_cleanup import purge_thread

    _, binding, _, _, clock = storage
    clock.now = binding.input_expires_at
    for status in (401, 403, 500):
        calls = []

        def transport(request, calls=calls, status=status):
            calls.append(request.method)
            return httpx.Response(status, request=request)

        with httpx.Client(
            base_url="http://127.0.0.1", transport=httpx.MockTransport(transport)
        ) as client:
            receipt = purge_thread(client, binding, clock=lambda: clock.now)
        assert receipt.confirmed is False


def test_cleanup_requires_a_real_head_404_after_delete(storage):
    from agents.shared.storage_cleanup import purge_thread

    _, binding, _, _, clock = storage
    clock.now = binding.input_expires_at
    calls = []

    def transport(request):
        calls.append(request.method)
        return httpx.Response(
            200 if len(calls) == 1 else 204 if request.method == "DELETE" else 404, request=request
        )

    with httpx.Client(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(transport)
    ) as client:
        receipt = purge_thread(client, binding, clock=lambda: clock.now)
    assert receipt.confirmed and calls == ["HEAD", "DELETE", "HEAD"]
