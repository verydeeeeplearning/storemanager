"""모바일웹 업로드 드라이버 — 매직링크 업로드 → Storage (PLAN_02 Phase 2 · 진단 §D-3).

매직링크 토큰을 검증해 tenant를 확정하고(메시지로 tenant 변경 불가), 콘텐츠 주소(sha256)
기반 tenant-prefixed 키로 저장한다. 서버 시각을 captured_at으로 기록하고 append-only —
동일 콘텐츠 재업로드는 덮어쓰지 않고 idempotent하게 기존 객체를 반환한다. Storage는 포트
seam(StoragePort) — 실제 Supabase Storage 어댑터는 composition root에서 주입(후속).
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

from src.domain.interfaces.ports import StoragePort
from src.domain.value_objects.driver_data import StoredFile

# 매직링크 토큰 → tenant_id (유효하지 않으면 예외). 인증 경계 seam.
TokenVerifier = Callable[[str], str]
# 서버 시각(ISO8601) — 클라이언트 시각 신뢰 금지(진단 §D-3).
ServerClock = Callable[[], str]


def _ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"


@dataclass
class UploadDriver:
    storage: StoragePort
    verify_token: TokenVerifier
    clock: ServerClock

    def upload(
        self, *, token: str, store_id: str, filename: str, data: bytes, content_type: str
    ) -> StoredFile:
        """매직링크 업로드. 토큰의 tenant로만 prefix, sha256 content-address, append-only."""
        tenant_id = self.verify_token(token)  # 무효 토큰이면 예외 → 업로드 거부
        sha = hashlib.sha256(data).hexdigest()
        captured_at = self.clock()  # 서버 시각
        key = f"{tenant_id}/{store_id}/{sha}.{_ext(filename)}"  # tenant prefix + content-address
        if self.storage.exists(key):
            # append-only: 덮어쓰지 않고 기존 객체를 idempotent하게 반환.
            return self._stored(key, tenant_id, sha, data, content_type, captured_at)
        self.storage.put(key, data, content_type=content_type)
        return self._stored(key, tenant_id, sha, data, content_type, captured_at)

    def _stored(
        self, key: str, tenant_id: str, sha: str, data: bytes,
        content_type: str, captured_at: str,
    ) -> StoredFile:
        return StoredFile(
            key=key, tenant_id=tenant_id, sha256=sha, size=len(data),
            content_type=content_type, captured_at=captured_at,
            signed_url=self.storage.signed_url(key),
        )
