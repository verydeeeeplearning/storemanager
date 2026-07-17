"""감사 driver-upload-1/2/3 회귀: 업로드 경로 탈출·stored XSS·DoS 차단(fail-closed).

기존 contract 테스트(test_upload_driver.py)는 정상 입력만 써서 이 공격면을 잡지 못했다(거짓 GREEN).
여기서 store_id/filename 경로 탈출(크로스테넌트 storage write), SVG/HTML stored XSS, 크기 DoS를
보안 마커로 코드 강제한다.
"""

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.web_upload import UploadDriver

pytestmark = [pytest.mark.security]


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


def _verify(token: str) -> str:
    if token != "tok-a":
        raise DriverError(f"무효 토큰: {token}")
    return "tenant-a"


def _driver():
    storage = _FakeStorage()
    return UploadDriver(
        storage=storage, verify_token=_verify, clock=lambda: "2026-06-19T10:00:00Z"
    ), storage


def test_store_id_path_traversal_rejected():
    driver, storage = _driver()
    with pytest.raises(DriverError):
        driver.upload(
            token="tok-a",
            store_id="../tenant-b/s1",
            filename="p.jpg",
            data=b"x",
            content_type="image/jpeg",
        )
    assert storage.objects == {}  # 어떤 객체도 기록되지 않음(크로스테넌트 write 차단)


def test_filename_extension_injection_rejected():
    driver, _ = _driver()
    # 슬래시·'..'를 확장자로 주입해 sha 뒤 경로를 비트는 공격 — 화이트리스트로 거부.
    with pytest.raises(DriverError):
        driver.upload(
            token="tok-a",
            store_id="s1",
            filename="x.evil/../../tenant-b/s1/pwn",
            data=b"x",
            content_type="image/jpeg",
        )


def test_svg_html_content_type_rejected():
    driver, _ = _driver()
    for ct in ("image/svg+xml", "text/html", "application/octet-stream"):
        with pytest.raises(DriverError):
            driver.upload(
                token="tok-a", store_id="s1", filename="p.jpg", data=b"x", content_type=ct
            )


def test_markup_payload_disguised_as_image_rejected():
    driver, _ = _driver()
    # content-type을 image/jpeg로 위장해도 마크업 시그니처는 거부(stored XSS 심층방어).
    with pytest.raises(DriverError):
        driver.upload(
            token="tok-a",
            store_id="s1",
            filename="p.jpg",
            data=b"<svg onload=alert(1)>",
            content_type="image/jpeg",
        )


def test_oversize_upload_rejected(monkeypatch):
    import src.infrastructure.drivers.web_upload as wu

    monkeypatch.setattr(wu, "_MAX_UPLOAD_BYTES", 10)
    driver, _ = _driver()
    with pytest.raises(DriverError):
        driver.upload(
            token="tok-a",
            store_id="s1",
            filename="p.jpg",
            data=b"x" * 100,
            content_type="image/jpeg",
        )


def test_legit_upload_still_succeeds():
    driver, storage = _driver()
    sf = driver.upload(
        token="tok-a",
        store_id="s1",
        filename="photo.JPG",
        data=b"\xff\xd8\xff" + b"jpeg-bytes",
        content_type="image/jpeg",
    )
    assert sf.key.startswith("tenant-a/s1/")
    assert len(storage.objects) == 1
