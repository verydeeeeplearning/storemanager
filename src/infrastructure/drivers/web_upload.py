"""모바일웹 업로드 드라이버 — 매직링크 업로드 → Storage (PLAN_02 Phase 2 · 진단 §D-3).

매직링크 토큰을 검증해 tenant를 확정하고(메시지로 tenant 변경 불가), 콘텐츠 주소(sha256)
기반 tenant-prefixed 키로 저장한다. 서버 시각을 captured_at으로 기록하고 append-only —
동일 콘텐츠 재업로드는 덮어쓰지 않고 idempotent하게 기존 객체를 반환한다. Storage는 포트
seam(StoragePort) — 실제 Supabase Storage 어댑터는 composition root에서 주입(후속).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass

from src.domain.errors import DriverError
from src.domain.interfaces.ports import StoragePort
from src.domain.value_objects.driver_data import StoredFile
from src.infrastructure.app_env import env_int

# 매직링크 토큰 → tenant_id (유효하지 않으면 예외). 인증 경계 seam.
TokenVerifier = Callable[[str], str]
# 서버 시각(ISO8601) — 클라이언트 시각 신뢰 금지(진단 §D-3).
ServerClock = Callable[[], str]

# 보안 검증(감사 driver-upload-1/2/3): store_id·확장자·content-type 화이트리스트, 크기 상한,
# 마크업 콘텐츠 거부. store_id/확장자는 '/'·'.'·'..'를 구조적으로 배제해 경로 탈출(크로스테넌트
# storage write)을 차단한다. 신뢰 tenant_id(토큰 도출)만 prefix가 된다.
_STORE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# ext·content-type → 정규 이미지 타입(3-way 일치 비교의 단일 어휘).
_EXT_TO_TYPE = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp"}
_CT_TO_TYPE = {"image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp"}
# 단건 업로드 크기 상한(기본 10MB) — 메모리/스토리지 DoS 방지. env로 운영 조정.
_MAX_UPLOAD_BYTES = env_int("UPLOAD_MAX_BYTES", 10 * 1024 * 1024)
# 이미지로 위장한 마크업/스크립트(stored XSS) 시그니처 — 매직바이트 positive whitelist의 보조방어.
_MARKUP_SIGNATURES = (b"<?xml", b"<svg", b"<!doctype", b"<html", b"<script", b"<!--")


def _safe_ext(filename: str) -> str:
    """확장자 화이트리스트. 슬래시·'..' 포함 등 비정상 확장자는 거부(경로 주입 차단)."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in _EXT_TO_TYPE:
        raise DriverError(f"허용되지 않은 파일 확장자: {ext!r}")
    return ext


def _sniff_image_type(data: bytes) -> str | None:
    """매직바이트 positive whitelist — JPEG/PNG/WEBP만 인식, 그 외(ELF/ZIP/PDF/SVG 등)는 None.

    선언 ext/content-type을 신뢰하지 않고 실제 바이트로 타입을 판정한다(위장 업로드 차단).
    """
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


_TYPE_TO_MEDIA_TYPE = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def sniff_image_media_type(data: bytes) -> str | None:
    """저장된 바이트의 이미지 media type. 매직바이트로 판정하고 모르면 `None`.

    업로드 때와 같은 판정을 읽을 때도 쓴다. 저장소 객체가 바뀌었더라도 이미지가 아닌
    바이트를 이미지로 내보내지 않기 위해서다.
    """
    if _looks_like_markup(data):
        return None
    sniffed = _sniff_image_type(data)
    return _TYPE_TO_MEDIA_TYPE[sniffed] if sniffed else None


def _looks_like_markup(data: bytes) -> bool:
    head = data[:64].lstrip().lower()
    return any(head.startswith(sig) for sig in _MARKUP_SIGNATURES)


@dataclass
class UploadDriver:
    storage: StoragePort
    verify_token: TokenVerifier
    clock: ServerClock

    def upload(
        self, *, token: str, store_id: str, filename: str, data: bytes, content_type: str
    ) -> StoredFile:
        """매직링크 업로드. 토큰의 tenant로만 prefix, sha256 content-address, append-only.

        보안(감사 driver-upload-1/2/3): store_id·확장자 화이트리스트 + content-type 제한 +
        크기 상한 + 마크업 거부 + 키 경계 assert로 경로 탈출·stored XSS·DoS를 fail-closed 차단.
        """
        tenant_id = self.verify_token(token)  # 무효 토큰이면 예외 → 업로드 거부
        if not _STORE_ID_RE.match(store_id):
            raise DriverError(f"잘못된 store_id(영숫자·_- 1~64자만 허용): {store_id!r}")
        if content_type not in _CT_TO_TYPE:
            raise DriverError(f"허용되지 않은 content-type: {content_type!r}")
        if len(data) > _MAX_UPLOAD_BYTES:
            raise DriverError(f"업로드 크기 초과: {len(data)} > {_MAX_UPLOAD_BYTES}")
        if _looks_like_markup(data):
            raise DriverError("이미지로 위장한 마크업/스크립트 콘텐츠 거부(stored XSS 방지)")
        ext = _safe_ext(filename)
        # ext·content-type·실제 매직바이트 3-way 일치 강제(위장 업로드 fail-closed).
        sniffed = _sniff_image_type(data)
        if sniffed is None:
            raise DriverError("이미지 매직바이트 미인식(JPEG/PNG/WEBP 아님) — 위장 업로드 거부")
        if not (sniffed == _EXT_TO_TYPE[ext] == _CT_TO_TYPE[content_type]):
            raise DriverError(
                f"ext/content-type/매직바이트 3-way 불일치: "
                f"ext={ext} ct={content_type} sniff={sniffed}"
            )
        sha = hashlib.sha256(data).hexdigest()
        captured_at = self.clock()  # 서버 시각
        key = f"{tenant_id}/{store_id}/{sha}.{ext}"  # tenant prefix + content-address
        # 경로 탈출 방어: 키는 신뢰 tenant prefix로 시작 + '..'·'//' 없음(fail-closed).
        if ".." in key or "//" in key or not key.startswith(f"{tenant_id}/"):
            raise DriverError("스토리지 키 경계 위반(경로 탈출 차단)")
        # append-only: 이미 있으면 덮어쓰지 않고 idempotent하게 동일 메타 반환.
        if not self.storage.exists(key):
            self.storage.put(key, data, content_type=content_type)
        return self._stored(key, tenant_id, sha, data, content_type, captured_at)

    def _stored(
        self,
        key: str,
        tenant_id: str,
        sha: str,
        data: bytes,
        content_type: str,
        captured_at: str,
    ) -> StoredFile:
        return StoredFile(
            key=key,
            tenant_id=tenant_id,
            sha256=sha,
            size=len(data),
            content_type=content_type,
            captured_at=captured_at,
            signed_url=self.storage.signed_url(key),
        )
