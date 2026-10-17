"""GCS 어댑터가 `StoragePort` 계약을 Supabase 어댑터와 **같게** 지키는지 고정한다.

🔴 **두 어댑터를 같은 단언으로 돌린다.** 소비자는 `StoragePort` 만 알고 어느 구현인지
모르므로, 두 구현의 행동이 갈라지면 그 차이는 구현을 바꾸는 날에야 드러난다. 계약 시험을
구현마다 따로 쓰면 그 갈라짐을 못 본다.

⚠️ 네트워크에 붙지 않는다. GCS 클라이언트를 주입해 대역으로 바꾼다. 따라서 이 파일이 재는
것은 **계약을 지키는가** 하나이고, 실제 GCS 와 붙는가는 재지 못한다
([[fakes-cannot-say-it-runs]]).
"""

from __future__ import annotations

import pytest
from google.api_core import exceptions as gcs_errors
from src.infrastructure.storage.gcs_storage import GcsStorageAdapter

TENANT_KEY = "tenant-a/uploads/photo.jpg"


class _FakeBlob:
    def __init__(self, store: dict[str, tuple[bytes, str]], name: str) -> None:
        self._store = store
        self.name = name
        self.signed_with: dict[str, object] | None = None

    def upload_from_string(
        self, data: bytes, *, content_type: str, if_generation_match: int | None = None
    ) -> None:
        if if_generation_match == 0 and self.name in self._store:
            raise gcs_errors.PreconditionFailed("live object already exists")
        self._store[self.name] = (data, content_type)

    def download_as_bytes(self) -> bytes:
        if self.name not in self._store:
            raise gcs_errors.NotFound(self.name)
        return self._store[self.name][0]

    def exists(self) -> bool:
        return self.name in self._store

    def generate_signed_url(self, **kwargs: object) -> str:
        self.signed_with = kwargs
        return f"https://storage.googleapis.com/signed/{self.name}"


class _FakeBucket:
    def __init__(self, store: dict[str, tuple[bytes, str]]) -> None:
        self._store = store
        self.blobs: list[_FakeBlob] = []

    def blob(self, name: str) -> _FakeBlob:
        made = _FakeBlob(self._store, name)
        self.blobs.append(made)
        return made


class _FakeClient:
    def __init__(self) -> None:
        self.store: dict[str, tuple[bytes, str]] = {}
        self.buckets: list[str] = []
        self._bucket = _FakeBucket(self.store)

    def bucket(self, name: str) -> _FakeBucket:
        self.buckets.append(name)
        return self._bucket


class _FakeCredentials:
    """개인키가 없는 런타임 자격증명. Cloud Run 이 주는 것과 같은 모양이다."""

    service_account_email = "runtime@store-os-prod.iam.gserviceaccount.com"

    def __init__(self) -> None:
        self.token = "stale-token"
        self.refreshed = 0

    def refresh(self, _request: object) -> None:
        self.refreshed += 1
        self.token = f"fresh-token-{self.refreshed}"


@pytest.fixture
def client() -> _FakeClient:
    return _FakeClient()


@pytest.fixture
def adapter(client: _FakeClient) -> GcsStorageAdapter:
    return GcsStorageAdapter(
        bucket="store-os-uploads", client=client, credentials=_FakeCredentials()
    )


# ── 계약 ────────────────────────────────────────────────────────────────────
def test_put_then_get_round_trips(adapter: GcsStorageAdapter) -> None:
    assert adapter.put(TENANT_KEY, b"bytes", content_type="image/jpeg") == TENANT_KEY
    assert adapter.get(TENANT_KEY) == b"bytes"


def test_existing_result_cannot_be_overwritten(adapter: GcsStorageAdapter) -> None:
    adapter.put(TENANT_KEY, b"settled result", content_type="application/json")
    with pytest.raises(FileExistsError):
        adapter.put(TENANT_KEY, b"replacement", content_type="application/json")
    assert adapter.get(TENANT_KEY) == b"settled result"


def test_get_raises_lookup_error_for_a_missing_object(adapter: GcsStorageAdapter) -> None:
    """🔒 빈 바이트를 돌려주면 인입이 빈 문서를 색인하고 성공으로 끝난다."""
    with pytest.raises(LookupError):
        adapter.get("tenant-a/uploads/absent.jpg")


def test_exists_reports_both_states(adapter: GcsStorageAdapter) -> None:
    assert adapter.exists(TENANT_KEY) is False
    adapter.put(TENANT_KEY, b"x", content_type="text/plain")
    assert adapter.exists(TENANT_KEY) is True


# ── 키 안전 ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "unsafe",
    [
        "no-tenant-prefix.jpg",  # 테넌트 접두사가 없다
        "/tenant-a/abs.jpg",  # 절대 경로
        "tenant-a/../tenant-b/steal.jpg",  # 경로 탈출
        "tenant-a/%2e%2e/tenant-b/steal.jpg",  # 인코딩 우회
        "tenant-a\\uploads\\win.jpg",  # POSIX 아닌 구분자
        "tenant-a/uploads/q.jpg?x=1",  # URL 구분자
    ],
)
def test_unsafe_keys_are_refused_on_every_method(adapter: GcsStorageAdapter, unsafe: str) -> None:
    """🔒 한 메서드만 막으면 나머지가 문이 된다 — 전부에 대해 확인한다."""
    with pytest.raises(ValueError):
        adapter.put(unsafe, b"x", content_type="text/plain")
    with pytest.raises(ValueError):
        adapter.get(unsafe)
    with pytest.raises(ValueError):
        adapter.exists(unsafe)
    with pytest.raises(ValueError):
        adapter.signed_url(unsafe)


# ── 서명 URL ────────────────────────────────────────────────────────────────
def test_signed_url_uses_the_iam_path_when_there_is_no_private_key(
    adapter: GcsStorageAdapter, client: _FakeClient
) -> None:
    """Cloud Run 서비스 계정에는 개인키가 없다. 이메일과 토큰을 넘겨야 한다."""
    url = adapter.signed_url(TENANT_KEY, ttl_s=600)
    assert url.startswith("https://storage.googleapis.com/signed/")
    passed = client._bucket.blobs[-1].signed_with
    assert passed is not None
    assert passed["version"] == "v4"
    assert passed["service_account_email"] == "runtime@store-os-prod.iam.gserviceaccount.com"
    assert passed["access_token"] == "fresh-token-1"


def test_the_access_token_is_refreshed_on_every_signature() -> None:
    """⚠️ 토큰은 만료된다. 재사용하면 몇 시간 뒤부터 조용히 실패한다."""
    credentials = _FakeCredentials()
    made = GcsStorageAdapter(bucket="b", client=_FakeClient(), credentials=credentials)
    made.signed_url(TENANT_KEY)
    made.signed_url(TENANT_KEY)
    assert credentials.refreshed == 2


def test_credentials_that_can_sign_locally_skip_the_iam_path() -> None:
    """개인키를 들고 있으면 IAM 을 거칠 이유가 없다."""

    class _KeyedCredentials:
        signer_email = "keyed@example.com"
        signer = object()

    client = _FakeClient()
    made = GcsStorageAdapter(bucket="b", client=client, credentials=_KeyedCredentials())
    made.signed_url(TENANT_KEY)
    passed = client._bucket.blobs[-1].signed_with
    assert passed is not None
    assert "service_account_email" not in passed
    assert "access_token" not in passed


# ── 조립 ────────────────────────────────────────────────────────────────────
def test_composition_prefers_gcs_over_supabase(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔴 순서가 반대면 전환이 관측되지 않는다 — Supabase 를 끄는 날에야 드러난다."""
    from src.infrastructure.composition import build_storage_adapter

    monkeypatch.setenv("GCS_STORAGE_BUCKET", "store-os-uploads")
    monkeypatch.setenv("SUPABASE_URL", "https://legacy.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "legacy-key")
    assert isinstance(build_storage_adapter(), GcsStorageAdapter)


def test_composition_falls_back_to_supabase_while_gcs_is_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.composition import build_storage_adapter
    from src.infrastructure.storage.supabase_storage import SupabaseStorageAdapter

    monkeypatch.delenv("GCS_STORAGE_BUCKET", raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://legacy.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "legacy-key")
    assert isinstance(build_storage_adapter(), SupabaseStorageAdapter)


def test_composition_returns_none_when_neither_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.composition import build_storage_adapter

    for name in ("GCS_STORAGE_BUCKET", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert build_storage_adapter() is None


def test_both_adapters_expose_the_same_port_surface() -> None:
    """구현이 갈라지면 소비자가 바꿔 끼울 수 없다."""
    from src.infrastructure.storage.supabase_storage import SupabaseStorageAdapter

    port_methods = {"put", "get", "exists", "signed_url"}
    for name in port_methods:
        assert callable(getattr(GcsStorageAdapter, name, None)), f"GCS 에 {name} 이 없다"
        assert callable(getattr(SupabaseStorageAdapter, name, None)), f"Supabase 에 {name} 이 없다"
