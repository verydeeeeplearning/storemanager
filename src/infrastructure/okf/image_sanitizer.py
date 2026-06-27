"""이미지 정화 — Pillow 기반 ImageSanitizerPort 구현 (PLAN_38 9A sec-vision).

untrusted 이미지(직원 사진·인입 문서)를 provider로 보내기 전 정화한다:
  · byte cap: 과대 입력 거부(메모리 DoS).
  · decode-bomb 가드: 디코드 전 픽셀 상한 검사(작은 파일·거대 캔버스 압축폭탄 차단).
  · 포맷 화이트리스트: JPEG/PNG/WEBP만(SVG/ELF/PDF/GIF 위장은 verify/포맷 불일치로 거부).
  · 메타 제거: EXIF/GPS/ICC 등 메타 없이 재인코딩(픽셀만 보존) — 위치·기기 정보 egress 차단.

Pillow 의존은 infrastructure 한정. 거부는 ImageRejected(도메인 에러 계층 미오염 위해 로컬 예외).
"""

from __future__ import annotations

import io

from src.domain.interfaces.ports import SanitizedImage

# 허용 포맷(Pillow 포맷명). SVG/PDF/GIF/BMP 등은 거부.
_ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
_DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 입력 byte cap(10MB)
_DEFAULT_MAX_PIXELS = 24_000_000  # decode-bomb 가드(24MP)


class ImageRejected(Exception):
    """이미지 정화 거부 — 위장·oversize·decode-bomb·미허용 포맷(fail-closed)."""


class PillowImageSanitizer:
    """Pillow ImageSanitizerPort 구현 — verify→포맷 화이트리스트→메타 제거 재인코딩."""

    def __init__(
        self, *, max_bytes: int = _DEFAULT_MAX_BYTES, max_pixels: int = _DEFAULT_MAX_PIXELS
    ) -> None:
        self._max_bytes = max_bytes
        self._max_pixels = max_pixels

    def sanitize(self, data: bytes) -> SanitizedImage:
        from PIL import Image, UnidentifiedImageError

        if len(data) > self._max_bytes:
            raise ImageRejected(f"이미지 byte cap 초과: {len(data)} > {self._max_bytes}")

        # 1) verify(): 구조 검증(잘린/위장 이미지 거부). format은 verify 전에 읽는다(verify가 상태
        #    리셋). verify 후 객체는 재사용 불가 → 픽셀 처리는 재오픈으로.
        try:
            with Image.open(io.BytesIO(data)) as probe:
                fmt = probe.format
                probe.verify()
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
            raise ImageRejected(f"이미지 디코드/검증 실패(위장 가능): {exc}") from exc

        if fmt not in _ALLOWED_FORMATS:
            raise ImageRejected(f"허용되지 않은 이미지 포맷: {fmt}")

        try:
            with Image.open(io.BytesIO(data)) as img:
                width, height = img.size
                # decode-bomb 가드: 전체 디코드(load) 전에 픽셀 상한 검사.
                if width * height > self._max_pixels:
                    raise ImageRejected(
                        f"decode-bomb 차단: {width}x{height} > {self._max_pixels}px"
                    )
                img.load()
                mode = img.mode
                # raw 바이트 — getdata 튜플 리스트 대비 메모리 효율(amplification 완화).
                raw = img.tobytes()
                palette = img.getpalette() if mode == "P" else None
        except ImageRejected:
            raise
        except (Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ImageRejected(f"이미지 디코드 실패/폭탄: {exc}") from exc

        # 2) 메타 없는 새 이미지로 재구성 후 인코딩 — info(EXIF/GPS/ICC) 미포함.
        clean = Image.frombytes(mode, (width, height), raw)
        if palette is not None:
            clean.putpalette(palette)
        out = io.BytesIO()
        clean.save(out, format=fmt)  # exif 인자 미전달 → 메타 제거
        return SanitizedImage(data=out.getvalue(), format=fmt, width=width, height=height)
