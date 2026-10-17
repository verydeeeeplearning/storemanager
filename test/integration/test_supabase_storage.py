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
        assert request.headers["x-upsert"] == "false"
        return httpx.Response(200, json={"Key": "uploads/" + path.split("/uploads/", 1)[1]})
    if request.method == "GET" and "/object/info/" in path:
        return httpx.Response(200 if "exists" in path else 404)
    if request.method == "GET" and "/storage/v1/object/uploads/" in path:
        key = path.split("/uploads/", 1)[1]
        if "missing" in key:
            return httpx.Response(404, json={"error": "not_found"})
        return httpx.Response(200, content=b"stored bytes for " + key.encode())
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


def test_get_downloads_the_object_bytes() -> None:
    """🔴 **업로드는 쓰는데 되읽을 계약이 없었다** (실측 2026-08-18).

    `StoragePort` 는 `put`·`signed_url`·`exists` 뿐이었다. 그래서 인입 워커가 잡의
    `storage_key` 를 들고도 **원본 바이트를 가져올 방법이 없었다** — 업로드 표면이 만든
    잡을 소비하려면 이 한 칸이 있어야 한다. signed URL 로 우회할 수도 있었지만 그러면
    워커가 자기 자격증명 대신 **URL 을 신뢰**하게 되고, 만료·재발급이 인입 실패 사유로
    섞여 들어온다.
    """
    assert _adapter().get("t1/doc.txt") == b"stored bytes for t1/doc.txt"


def test_get_raises_when_the_object_is_missing() -> None:
    """🔒 **없는 것을 빈 바이트로 돌려주지 않는다.**

    `b""` 를 돌려주면 인입이 *빈 문서를 성공적으로 색인* 한다 — 실패가 아니라 침묵이고,
    그 문서는 검색에 잡히지 않으면서 상태만 `processed` 로 남는다. 워커의 drain 은
    예외를 재시도/종단으로 나누므로 여기서 터지는 편이 정확하다.
    """
    with pytest.raises(LookupError):
        _adapter().get("t1/missing.txt")


def test_get_rejects_the_same_keys_put_rejects() -> None:
    """🔒 키 정규화를 **두 방향 모두** 적용한다 — 읽기만 느슨하면 traversal 로 남의
    테넌트 오브젝트를 끌어올 수 있다."""
    with pytest.raises(ValueError):
        _adapter().get("t1/../secret.jpg")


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
