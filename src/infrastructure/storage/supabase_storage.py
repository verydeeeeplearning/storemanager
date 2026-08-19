"""Supabase Storage 어댑터 — StoragePort 구현 (PLAN_03 · E4).

오브젝트 스토리지(사진 인증 업로드 등)를 Supabase Storage REST로 배선한다. tenant prefix 키는
호출자 책임(EXE-01), append-only는 x-upsert로 제어. signed URL은 만료시간 부여. 시크릿
(service_role)은 env로만 — composition에서 주입한다. httpx만 외부 의존(lazy·client 주입 테스트).
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote


def _has_url_delimiter_or_control(value: str) -> bool:
    return "?" in value or "#" in value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


class SupabaseStorageAdapter:
    """StoragePort — Supabase Storage REST(service_role). bucket은 단일(테넌트 prefix는 key)."""

    def __init__(
        self,
        *,
        base_url: str,
        service_key: str,
        bucket: str,
        client: Any = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._key = service_key
        self._bucket = bucket
        self._client = client

    def _http(self) -> Any:
        if self._client is None:
            import httpx

            self._client = httpx.Client(timeout=15)
        return self._client

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self._key}", "apikey": self._key}
        if extra:
            headers.update(extra)
        return headers

    def _object_path(self, key: str) -> str:
        safe_key = _normalize_storage_key(key)
        return f"{self._base}/storage/v1/object/{self._bucket}/{safe_key}"

    def ensure_bucket(self, *, public: bool = False) -> None:
        """bucket 생성(idempotent) — 이미 있으면 무시. 운영은 콘솔/마이그레이션 권장."""
        resp = self._http().post(
            f"{self._base}/storage/v1/bucket",
            json={"name": self._bucket, "public": public},
            headers=self._headers({"Content-Type": "application/json"}),
        )
        if resp.status_code not in (200, 201, 409):  # 409=이미 존재
            resp.raise_for_status()

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        """오브젝트 업로드(upsert). 반환=key. tenant prefix 키는 호출자가 부여."""
        safe_key = _normalize_storage_key(key)
        resp = self._http().post(
            self._object_path(safe_key),
            content=data,
            headers=self._headers({"Content-Type": content_type, "x-upsert": "true"}),
        )
        resp.raise_for_status()
        return safe_key

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        """만료시간 부여 signed URL(절대 URL). 비공개 bucket 공유용."""
        safe_key = _normalize_storage_key(key)
        resp = self._http().post(
            f"{self._base}/storage/v1/object/sign/{self._bucket}/{safe_key}",
            json={"expiresIn": ttl_s},
            headers=self._headers({"Content-Type": "application/json"}),
        )
        resp.raise_for_status()
        signed = resp.json()["signedURL"]
        return f"{self._base}/storage/v1{signed}"

    def get(self, key: str) -> bytes:
        """오브젝트 원본 바이트. 없으면 `LookupError` — **빈 바이트가 아니다.**

        인입 워커가 `storage_key` 로 원본을 되읽는 경로다. 여기서 조용히 `b""` 를 주면
        LightRAG 가 빈 문서를 색인하고 잡은 `processed` 로 끝난다 — 검색에는 안 잡히는데
        상태는 성공이라 관측되지 않는다.
        """
        safe_key = _normalize_storage_key(key)
        resp = self._http().get(self._object_path(safe_key), headers=self._headers())
        if resp.status_code == 404:
            raise LookupError(f"storage object not found: {safe_key}")
        resp.raise_for_status()
        return bytes(resp.content)

    def exists(self, key: str) -> bool:
        """오브젝트 존재 여부 — info 엔드포인트 200/404."""
        safe_key = _normalize_storage_key(key)
        resp = self._http().get(
            f"{self._base}/storage/v1/object/info/{self._bucket}/{safe_key}",
            headers=self._headers(),
        )
        return resp.status_code == 200


def _normalize_storage_key(key: str) -> str:
    if _has_url_delimiter_or_control(key):
        raise ValueError("storage key contains URL delimiter or control character")
    if "\\" in key:
        raise ValueError("storage key must use POSIX separators")
    if key.startswith("/"):
        raise ValueError("storage key must be relative")
    if any(token in key.lower() for token in ("%2e", "%2f", "%5c")):
        raise ValueError("storage key contains unsafe encoded path segment")
    decoded = unquote(key)
    if _has_url_delimiter_or_control(decoded):
        raise ValueError("storage key contains URL delimiter or control character")
    if decoded != key and (
        "\\" in decoded
        or decoded.startswith("/")
        or any(part in {"", ".", ".."} for part in PurePosixPath(decoded).parts)
    ):
        raise ValueError("storage key contains unsafe encoded path segment")
    parts = PurePosixPath(key).parts
    if len(parts) < 2:
        raise ValueError("storage key must include a tenant prefix")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("storage key contains unsafe path segment")
    normalized = "/".join(parts)
    if normalized != key or "//" in key:
        raise ValueError("storage key must be normalized")
    return normalized
