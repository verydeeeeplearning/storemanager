"""Supabase Storage 어댑터 (E4 · PLAN_03).

httpx.MockTransport로 put/signed_url/exists·StoragePort 적합성을 검증(네트워크 0) + LIVE 스모크
(SUPABASE_URL+SERVICE_ROLE_KEY present 시 실 Supabase 라운드트립, 아니면 skip).
"""

import os

import httpx
import pytest
from src.infrastructure.storage.supabase_storage import SupabaseStorageAdapter

pytestmark = pytest.mark.integration

_BASE = "https://proj.supabase.co"


def _handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.method == "POST" and "/object/sign/" in path:
        key = path.split("/object/sign/uploads/", 1)[1]
        return httpx.Response(200, json={"signedURL": f"/object/sign/uploads/{key}?token=abc"})
    if request.method == "POST" and "/storage/v1/object/uploads/" in path:
        assert request.headers["authorization"] == "Bearer svc-key"
        return httpx.Response(200, json={"Key": "uploads/" + path.split("/uploads/", 1)[1]})
    if request.method == "GET" and "/object/info/" in path:
        return httpx.Response(200 if "exists" in path else 404)
    return httpx.Response(404)


def _adapter() -> SupabaseStorageAdapter:
    client = httpx.Client(transport=httpx.MockTransport(_handler))
    return SupabaseStorageAdapter(
        base_url=_BASE, service_key="svc-key", bucket="uploads", client=client
    )


def test_put_uploads_with_service_role_auth():
    assert _adapter().put("t1/photo.jpg", b"bytes", content_type="image/jpeg") == "t1/photo.jpg"


def test_signed_url_is_absolute():
    url = _adapter().signed_url("t1/k.jpg", ttl_s=60)
    assert url == f"{_BASE}/storage/v1/object/sign/uploads/t1/k.jpg?token=abc"


def test_exists_true_and_false():
    a = _adapter()
    assert a.exists("t1/exists.jpg") is True
    assert a.exists("t1/missing.jpg") is False


@pytest.mark.parametrize(
    "key",
    [
        "",
        "k.jpg",
        "/t1/k.jpg",
        "t1/../secret.jpg",
        "t1//secret.jpg",
        r"t1\secret.jpg",
        "t1/%2e%2e/secret.jpg",
        "t1/%2f/secret.jpg",
        "t1/file?x=y.jpg",
        "t1/file#frag.jpg",
        "t1/file%3Fx=y.jpg",
        "t1/file%23frag.jpg",
    ],
)
def test_storage_key_rejects_traversal_absolute_and_missing_tenant_prefix(key):
    with pytest.raises(ValueError):
        _adapter().put(key, b"x", content_type="text/plain")


def test_implements_storage_port():
    from src.domain.interfaces.ports import StoragePort

    assert isinstance(_adapter(), StoragePort)  # runtime_checkable 구조 적합


# --- LIVE ---

_LIVE = bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_ROLE_KEY"))


@pytest.mark.skipif(not _LIVE, reason="SUPABASE_URL/SERVICE_ROLE_KEY 미설정 — 라이브 skip")
def test_supabase_storage_live_roundtrip():
    from src.infrastructure.composition import build_storage_adapter

    adapter = build_storage_adapter()
    assert adapter is not None
    adapter.ensure_bucket()
    key = "smoke/okf-storage-test.txt"
    adapter.put(key, b"hello okf storage", content_type="text/plain")
    assert adapter.exists(key) is True
    url = adapter.signed_url(key, ttl_s=60)
    assert url.startswith("http")
    print(f"STORAGE_LIVE_PASS {url[:70]}")
