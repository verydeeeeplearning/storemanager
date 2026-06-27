"""sec-upload(PLAN_38 9A): 매직바이트 positive whitelist + ext/content-type/sniff 3-way 일치.

선언 ext·content-type만 믿으면 ELF/ZIP/PDF/SVG를 image/jpeg로 위장해 업로드할 수 있다. 실제
매직바이트로 타입을 판정하고 ext·content-type과 3-way 일치를 강제해 위장 업로드를 fail-closed로
차단함을 단언한다(순수 검증 — provider/네트워크 0).
"""

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.web_upload import (
    UploadDriver,
    _sniff_image_type,
)

pytestmark = [pytest.mark.security]

_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
_WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 16


class _FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        self.objects[key] = data
        return f"storage://{key}"

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        return f"https://signed.example/{key}"

    def exists(self, key: str) -> bool:
        return key in self.objects


def _driver():
    storage = _FakeStorage()
    return UploadDriver(
        storage=storage, verify_token=lambda t: "tenant-a", clock=lambda: "2026-06-19T10:00:00Z"
    ), storage


def test_sniff_recognizes_only_image_formats():
    assert _sniff_image_type(_JPEG) == "jpeg"
    assert _sniff_image_type(_PNG) == "png"
    assert _sniff_image_type(_WEBP) == "webp"
    assert _sniff_image_type(b"\x7fELF\x02\x01\x01") is None  # ELF 바이너리
    assert _sniff_image_type(b"PK\x03\x04zipzip") is None  # ZIP
    assert _sniff_image_type(b"%PDF-1.4 ...") is None  # PDF
    assert _sniff_image_type(b"GIF89a") is None  # 미허용 포맷(GIF)


@pytest.mark.parametrize(
    "data",
    [b"\x7fELF\x02\x01\x01" + b"\x00" * 16, b"PK\x03\x04zip", b"%PDF-1.4 payload"],
)
def test_disguised_binary_rejected(data):
    # ELF/ZIP/PDF를 image/jpeg+.jpg로 위장해도 매직바이트 미인식 → 거부.
    driver, storage = _driver()
    with pytest.raises(DriverError):
        driver.upload(token="t", store_id="s1", filename="p.jpg",
                      data=data, content_type="image/jpeg")
    assert storage.objects == {}


def test_magic_ext_mismatch_rejected():
    # 실제 PNG 바이트인데 .jpg/image/jpeg로 선언 → 3-way 불일치 거부.
    driver, _ = _driver()
    with pytest.raises(DriverError):
        driver.upload(token="t", store_id="s1", filename="p.jpg",
                      data=_PNG, content_type="image/jpeg")


def test_content_type_magic_mismatch_rejected():
    # 실제 PNG 바이트·.png인데 content-type만 image/jpeg → 3-way 불일치 거부.
    driver, _ = _driver()
    with pytest.raises(DriverError):
        driver.upload(token="t", store_id="s1", filename="p.png",
                      data=_PNG, content_type="image/jpeg")


@pytest.mark.parametrize(
    "filename,ct,data",
    [
        ("p.jpg", "image/jpeg", _JPEG),
        ("p.jpeg", "image/jpeg", _JPEG),
        ("p.png", "image/png", _PNG),
        ("p.webp", "image/webp", _WEBP),
    ],
)
def test_consistent_image_passes(filename, ct, data):
    driver, storage = _driver()
    sf = driver.upload(token="t", store_id="s1", filename=filename, data=data, content_type=ct)
    assert sf.key.startswith("tenant-a/s1/")
    assert len(storage.objects) == 1
