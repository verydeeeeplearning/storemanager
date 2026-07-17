"""Mobile-web upload driver contract.

PLAN: PLAN_02 Phase 2 · PLAN_03 EXE-01
GREEN: UploadDriver가 매직링크 토큰의 tenant로만 prefix, sha256 content-address, 서버
captured_at, append-only(덮어쓰기 없음·idempotent)로 저장한다. 무효 토큰은 거부. fake Storage.
"""

import hashlib
from dataclasses import dataclass, field

import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.web_upload import UploadDriver

pytestmark = [pytest.mark.integration]


@dataclass
class FakeStorage:
    objects: dict[str, bytes] = field(default_factory=dict)
    put_count: int = 0

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        if key in self.objects:  # append-only — 덮어쓰기 금지
            raise DriverError(f"append-only 위반: {key} 이미 존재")
        self.objects[key] = data
        self.put_count += 1
        return f"storage://{key}"

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        return f"https://signed.example/{key}?ttl={ttl_s}"

    def exists(self, key: str) -> bool:
        return key in self.objects


def _verify(token: str) -> str:
    mapping = {"tok-a": "tenant-a", "tok-b": "tenant-b"}
    if token not in mapping:
        raise DriverError(f"무효 매직링크 토큰: {token}")
    return mapping[token]


def _driver() -> tuple[UploadDriver, FakeStorage]:
    storage = FakeStorage()
    driver = UploadDriver(
        storage=storage, verify_token=_verify, clock=lambda: "2026-06-19T10:00:00Z"
    )
    return driver, storage


def test_magiclink_upload_stores_tenant_prefixed_append_only_object():
    driver, storage = _driver()
    data = b"\xff\xd8\xff" + b"jpeg-bytes"  # 실 JPEG 매직바이트(3-way sniff 통과)
    sf = driver.upload(
        token="tok-a",
        store_id="s1",
        filename="photo.JPG",
        data=data,
        content_type="image/jpeg",
    )
    assert sf.tenant_id == "tenant-a"
    assert sf.key.startswith("tenant-a/s1/")  # tenant prefix
    assert sf.sha256 == hashlib.sha256(data).hexdigest()
    assert sf.captured_at == "2026-06-19T10:00:00Z"  # 서버 시각
    assert sf.size == len(data)
    assert sf.signed_url
    assert storage.exists(sf.key)

    # append-only/idempotent: 동일 콘텐츠 재업로드 → 덮어쓰지 않음(같은 key, put 1회).
    sf2 = driver.upload(
        token="tok-a",
        store_id="s1",
        filename="photo.JPG",
        data=data,
        content_type="image/jpeg",
    )
    assert sf2.key == sf.key
    assert storage.put_count == 1


def test_upload_rejects_invalid_magiclink_token():
    driver, _ = _driver()
    with pytest.raises(DriverError):
        driver.upload(
            token="bad-token",
            store_id="s1",
            filename="x.jpg",
            data=b"y",
            content_type="image/jpeg",
        )


def test_upload_tenant_isolation_by_token():
    # 토큰이 tenant를 결정 — 다른 토큰은 다른 tenant prefix(메시지로 tenant 변경 불가).
    driver, _ = _driver()
    jpg = b"\xff\xd8\xff" + b"img"  # 실 JPEG 매직바이트
    a = driver.upload(
        token="tok-a", store_id="s1", filename="p.jpg", data=jpg, content_type="image/jpeg"
    )
    b = driver.upload(
        token="tok-b", store_id="s1", filename="p.jpg", data=jpg, content_type="image/jpeg"
    )
    assert a.key.startswith("tenant-a/")
    assert b.key.startswith("tenant-b/")
