"""P0 authentication and authorization contracts, including positive controls."""

import json
import secrets
from types import SimpleNamespace
from uuid import uuid4

import auth as probe_auth
import pytest
from langgraph_sdk import Auth


@pytest.fixture
def tokens(monkeypatch):
    first, second = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    monkeypatch.setenv(
        "P0_PROBE_TENANT_TOKENS", json.dumps({first: "synthetic-a", second: "synthetic-b"})
    )
    return first, second


@pytest.mark.parametrize("table", [None, "", "{", "[]", "{}", '"text"', "null"])
async def test_missing_or_malformed_token_table_is_closed(monkeypatch, table):
    if table is None:
        monkeypatch.delenv("P0_PROBE_TENANT_TOKENS", raising=False)
    else:
        monkeypatch.setenv("P0_PROBE_TENANT_TOKENS", table)
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.authenticate("Bearer " + secrets.token_urlsafe(32))
    assert caught.value.status_code == 401
    assert caught.value.detail == "unauthorized"


@pytest.mark.parametrize("header", [None, "", "Basic value", "Bearer", "Bearer ", "Bearer unknown"])
async def test_bad_credentials_have_same_rejection(tokens, header):
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.authenticate(header)
    assert caught.value.status_code == 401
    assert caught.value.detail == "unauthorized"


async def test_valid_token_is_bound_to_its_tenant(tokens):
    for token, tenant in zip(tokens, ("synthetic-a", "synthetic-b"), strict=True):
        user = await probe_auth.authenticate("bEaReR " + token)
        assert user == {"identity": "p0:" + tenant, "tenant_id": tenant}
        assert token not in repr(user)


@pytest.mark.parametrize("tenant", ["", " ", None, 3, {}, []])
async def test_invalid_tenant_is_rejected(monkeypatch, tenant):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("P0_PROBE_TENANT_TOKENS", json.dumps({token: tenant}))
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.authenticate("Bearer " + token)
    assert caught.value.status_code == 401


@pytest.mark.parametrize("metadata", [None, {}, {"tenant_id": "forged", "synthetic": True}])
async def test_scope_overrides_forged_metadata(metadata):
    ctx = SimpleNamespace(user=SimpleNamespace(identity="p0:synthetic-a", tenant_id="synthetic-a"))
    value = {"metadata": metadata}
    assert await probe_auth.same_tenant(ctx, value) == {"tenant_id": "synthetic-a"}
    assert value["metadata"]["tenant_id"] == "synthetic-a"


async def test_scope_adds_missing_metadata():
    ctx = SimpleNamespace(user=SimpleNamespace(tenant_id="synthetic-a"))
    value = {}
    assert await probe_auth.same_tenant(ctx, value) == {"tenant_id": "synthetic-a"}
    assert value == {"metadata": {"tenant_id": "synthetic-a"}}


async def test_threadless_run_is_not_exposed():
    ctx = SimpleNamespace(user=SimpleNamespace(tenant_id="synthetic-a"))
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.thread_run(ctx, {"thread_id": None})
    assert caught.value.status_code == 403
    value = {"thread_id": str(uuid4())}
    assert await probe_auth.thread_run(ctx, value) == {"tenant_id": "synthetic-a"}


async def test_unregistered_operations_are_denied():
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.deny_everything_else(SimpleNamespace(), {})
    assert caught.value.status_code == 403


async def test_scope_without_authenticated_tenant_is_closed():
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.same_tenant(SimpleNamespace(user=SimpleNamespace()), {})
    assert caught.value.status_code == 401


async def test_malformed_metadata_is_rejected():
    ctx = SimpleNamespace(user=SimpleNamespace(tenant_id="synthetic-a"))
    with pytest.raises(Auth.exceptions.HTTPException) as caught:
        await probe_auth.same_tenant(ctx, {"metadata": []})
    assert caught.value.status_code == 403
