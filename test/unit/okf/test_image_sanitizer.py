"""PillowImageSanitizer — 메타 제거·포맷 화이트리스트·bomb/oversize 거부 (PLAN_38 9A). DB 불요.

Pillow로 픽셀 이미지를 만들어 EXIF 제거·verify·포맷 제한·byte cap·decode-bomb 가드를 단언한다.
"""

import io

import pytest
from PIL import Image
from src.infrastructure.okf.image_sanitizer import ImageRejected, PillowImageSanitizer


def _img(fmt="JPEG", size=(8, 8), mode="RGB", color=(255, 64, 0)):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format=fmt)
    return buf.getvalue()


def _jpeg_with_exif():
    exif = Image.Exif()
    exif[0x0110] = "SECRET-CAMERA-MODEL"  # Model
    exif[0x9286] = "GPS-ish user comment with location"
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (0, 128, 255)).save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def test_strips_exif_metadata():
    raw = _jpeg_with_exif()
    assert dict(Image.open(io.BytesIO(raw)).getexif())  # 원본엔 EXIF 존재
    out = PillowImageSanitizer().sanitize(raw)
    assert not dict(Image.open(io.BytesIO(out.data)).getexif())  # 정제본 EXIF 0
    assert b"SECRET-CAMERA-MODEL" not in out.data  # 메타 문자열도 미포함
    assert out.format == "JPEG"
    assert (out.width, out.height) == (8, 8)


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_allowed_formats_pass(fmt):
    out = PillowImageSanitizer().sanitize(_img(fmt=fmt))
    assert out.format == fmt
    # 정제본은 다시 열려야 한다(유효 이미지).
    assert Image.open(io.BytesIO(out.data)).size == (8, 8)


def test_non_image_rejected():
    for blob in (b"not an image at all", b"\x7fELF\x02\x01", b"%PDF-1.4 ..."):
        with pytest.raises(ImageRejected):
            PillowImageSanitizer().sanitize(blob)


def test_svg_markup_rejected():
    with pytest.raises(ImageRejected):
        PillowImageSanitizer().sanitize(b"<svg xmlns='..'><script>alert(1)</script></svg>")


def test_disallowed_format_rejected():
    # GIF는 유효 이미지지만 화이트리스트 밖 → 거부.
    with pytest.raises(ImageRejected):
        PillowImageSanitizer().sanitize(_img(fmt="GIF"))


def test_byte_cap_rejected():
    with pytest.raises(ImageRejected):
        PillowImageSanitizer(max_bytes=10).sanitize(_img())


def test_decode_bomb_guard_rejects_oversize_pixels():
    # 8x8=64px인데 상한 10px → decode 전 거부(bomb 가드 경로).
    with pytest.raises(ImageRejected):
        PillowImageSanitizer(max_pixels=10).sanitize(_img(size=(8, 8)))


def test_truncated_image_rejected():
    raw = _img(fmt="PNG")
    with pytest.raises(ImageRejected):
        PillowImageSanitizer().sanitize(raw[: len(raw) // 2])  # 잘린 PNG → verify 실패
