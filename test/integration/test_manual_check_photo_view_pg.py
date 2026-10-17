"""점검 사진 원본 열람과 재확인 사유 전달 - 실 Postgres (P71-F016 후보 1).

## 무엇을 확인하나

점주는 사진을 보지 못한 채 판정하고 있었다. 판정 API는 있었지만 사진을 읽는 경로가 없었고,
재확인 사유(`note`)도 직원에게 전달되지 않았다. 이 파일은 다음을 실제 DB와 저장소 대역으로
확인한다.

1. 점주 계열 역할은 매장 범위 안의 사진 원본을 열 수 있다.
2. 직원은 본인이 올린 사진만 열 수 있고, 감사 역할·다른 테넌트·다른 매장 담당자는 열 수 없다.
3. 일일 봉투는 사진 존재 여부만 싣고 저장소 경로나 서명 URL을 싣지 않는다.
4. 판정 사유는 직원 본인의 제출 목록에만 전달되고, 날짜가 지나도 남아 있다.

각 거부는 대조 호출(허용되는 역할)을 함께 단언한다. 둘 다 거부되는 경우와 격리가 동작하는
경우를 구별하기 위해서다.
"""

from __future__ import annotations

import base64
import zlib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.operations import PostgresOperationsService

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-2222-2222-2222-222222222222"
_OWNER = "pv-owner-a"
_MANAGER = "pv-manager-a"
_MANAGER_A2 = "pv-manager-a2"
_STAFF = "pv-staff-a"
_STAFF_OTHER = "pv-staff-a-other"
_STAFF_A2 = "pv-staff-a2"
_AUDITOR = "pv-auditor-a"
_TENANT_B_OWNER = "pv-owner-b"


def _png(*, payload: bytes = b"\x00") -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")
        )

    header = (1).to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" + payload))
        + chunk(b"IEND", b"")
    )


class _MemoryStorage:
    """StoragePort 대역. 이미 있는 키를 덮어쓰지 않는다(실물과 같은 append-only 의미)."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        if key in self.objects:
            raise AssertionError(f"append-only 위반: {key}")
        self.objects[key] = data
        return key

    def exists(self, key: str) -> bool:
        return key in self.objects

    def get(self, key: str) -> bytes:
        try:
            return self.objects[key]
        except KeyError as exc:
            raise LookupError(key) from exc

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        return f"memory://{key}"


@pytest.fixture
def storage() -> _MemoryStorage:
    return _MemoryStorage()


def _build_client(
    app_conn_factory: Any,
    storage: _MemoryStorage | None,
    *,
    now: datetime | None = None,
) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "manager-a2": ProductIdentity(DB_TENANT_A, _MANAGER_A2, "store_manager", _STORE_A2),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "staff-other": ProductIdentity(DB_TENANT_A, _STAFF_OTHER, "staff", DB_STORE_A),
        "staff-a2": ProductIdentity(DB_TENANT_A, _STAFF_A2, "staff", _STORE_A2),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _TENANT_B_OWNER, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        operations_service=PostgresOperationsService(
            app_conn_factory,
            storage=storage,
            **({"now": lambda: now} if now is not None else {}),
        ),
    )
    return TestClient(app)


@pytest.fixture
def client(_seed: None, app_conn_factory: Any, storage: _MemoryStorage) -> TestClient:
    return _build_client(app_conn_factory, storage)


@pytest.fixture
def client_at(
    _seed: None, app_conn_factory: Any, storage: _MemoryStorage
) -> Callable[[datetime], TestClient]:
    return lambda moment: _build_client(app_conn_factory, storage, now=moment)


@pytest.fixture
def _seed(seed_tenants: Any, pg_admin: Any) -> None:
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A2')",
        (_STORE_A2, DB_TENANT_A),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _MANAGER_A2, _STORE_A2, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _STAFF_OTHER, DB_STORE_A, "staff"),
        (DB_TENANT_A, _STAFF_A2, _STORE_A2, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _TENANT_B_OWNER, DB_STORE_B, "owner"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _submit(
    client: TestClient,
    token: str,
    *,
    store_id: str = DB_STORE_A,
    manual_id: str = "마감 사진",
    data: bytes | None = None,
) -> Any:
    return client.post(
        "/v1/operations/manual-checks",
        headers=_auth(token),
        json={
            "storeId": store_id,
            "manualId": manual_id,
            "filename": "close.png",
            "contentType": "image/png",
            "contentBase64": base64.b64encode(data if data is not None else _png()).decode(),
        },
    )


def _photo(client: TestClient, token: str, check_id: str) -> Any:
    return client.get(f"/v1/operations/manual-checks/{check_id}/photo", headers=_auth(token))


def _judge(
    client: TestClient,
    token: str,
    check_id: str,
    judgment: str,
    *,
    key: str,
    note: str | None = None,
) -> Any:
    body: dict[str, Any] = {"judgment": judgment, "idempotencyKey": key}
    if note is not None:
        body["note"] = note
    return client.post(
        f"/v1/operations/manual-checks/{check_id}/judge", headers=_auth(token), json=body
    )


def _mine(client: TestClient, token: str, store_id: str = DB_STORE_A) -> Any:
    return client.get(f"/v1/operations/manual-checks/mine?storeId={store_id}", headers=_auth(token))


def _daily(client: TestClient, token: str) -> Any:
    from zoneinfo import ZoneInfo

    today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    return client.get(
        f"/v1/operations/daily-status?store_id={DB_STORE_A}&date={today}", headers=_auth(token)
    )


# --- 사진 원본 열람 ---------------------------------------------------------------------


def test_the_owner_opens_the_exact_bytes_the_staff_uploaded(client: TestClient) -> None:
    original = _png(payload=b"\x07")
    check_id = _submit(client, "staff", data=original).json()["item"]["id"]

    response = _photo(client, "owner", check_id)

    assert response.status_code == 200, response.text
    assert response.content == original
    assert response.headers["content-type"] == "image/png"


def test_the_photo_is_served_with_headers_that_forbid_caching_and_sniffing(
    client: TestClient,
) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]

    response = _photo(client, "manager", check_id)

    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_a_staff_member_opens_only_their_own_photo(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]

    own = _photo(client, "staff", check_id)
    colleague = _photo(client, "staff-other", check_id)

    assert own.status_code == 200, own.text
    assert colleague.status_code in {403, 404}, colleague.text
    assert own.status_code != colleague.status_code
    assert colleague.content != own.content


def test_an_auditor_cannot_open_the_photo(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]

    allowed = _photo(client, "owner", check_id)
    refused = _photo(client, "auditor", check_id)

    assert allowed.status_code == 200
    assert refused.status_code in {403, 404}, refused.text
    assert refused.content != allowed.content


def test_another_tenants_owner_cannot_open_the_photo(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]

    allowed = _photo(client, "owner", check_id)
    refused = _photo(client, "tenant-b", check_id)

    assert allowed.status_code == 200
    assert refused.status_code in {403, 404}, refused.text
    assert refused.content != allowed.content


def test_a_manager_of_another_store_in_the_same_tenant_cannot_open_the_photo(
    client: TestClient,
) -> None:
    """같은 테넌트라도 담당 매장이 다르면 열 수 없다. 테넌트 격리만으로는 이 경계를 못 지킨다."""
    check_id = _submit(client, "staff").json()["item"]["id"]

    allowed = _photo(client, "manager", check_id)
    refused = _photo(client, "manager-a2", check_id)

    assert allowed.status_code == 200
    assert refused.status_code in {403, 404}, refused.text
    assert refused.content != allowed.content


def test_a_photo_of_another_store_is_not_opened_by_that_stores_staff(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    allowed = _photo(client, "owner", check_id)
    refused = _photo(client, "staff-a2", check_id)
    assert allowed.status_code == 200
    assert refused.status_code in {403, 404}, refused.text
    assert refused.content != allowed.content


def test_an_unknown_check_is_404(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    assert _photo(client, "owner", check_id).status_code == 200
    refused = _photo(client, "owner", str(uuid4()))
    assert refused.status_code == 404, refused.text


def test_a_missing_stored_object_is_404_and_not_a_server_error(
    client: TestClient, storage: _MemoryStorage
) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    assert _photo(client, "owner", check_id).status_code == 200
    storage.objects.clear()

    response = _photo(client, "owner", check_id)

    assert response.status_code == 404, response.text


def test_bytes_that_are_not_an_image_are_never_served(
    client: TestClient, storage: _MemoryStorage
) -> None:
    """저장소 객체가 바뀌어 마크업이 들어 있어도 이미지로 내보내지 않는다."""
    check_id = _submit(client, "staff").json()["item"]["id"]
    (key,) = storage.objects
    storage.objects[key] = b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"

    response = _photo(client, "owner", check_id)

    assert response.status_code == 422, response.text
    assert b"<svg" not in response.content


def test_photo_storage_not_configured_is_503(
    _seed: None, app_conn_factory: Any, storage: _MemoryStorage
) -> None:
    with_storage = _build_client(app_conn_factory, storage)
    check_id = _submit(with_storage, "staff").json()["item"]["id"]
    without_storage = _build_client(app_conn_factory, None)

    response = _photo(without_storage, "owner", check_id)

    assert response.status_code == 503, response.text


# --- 일일 봉투 -------------------------------------------------------------------------


def test_the_daily_envelope_says_a_photo_exists_but_never_where_it_is(
    client: TestClient, storage: _MemoryStorage
) -> None:
    _submit(client, "staff")
    (key,) = storage.objects

    response = _daily(client, "owner")

    assert response.status_code == 200, response.text
    (item,) = response.json()["data"]["manual_checks"]
    assert item["has_photo"] is True
    assert key not in response.text
    assert "memory://" not in response.text
    assert "photo_object_path" not in response.text


def test_the_owner_board_carries_the_latest_judgment_note(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    before = _daily(client, "owner").json()["data"]["manual_checks"][0]
    assert before["judgment_note"] is None

    assert (
        _judge(
            client, "owner", check_id, "INVALID", key="k-note", note="사진이 흐립니다"
        ).status_code
        == 200
    )

    after = _daily(client, "owner").json()["data"]["manual_checks"][0]
    assert after["status"] == "INVALID"
    assert after["judgment_note"] == "사진이 흐립니다"


# --- 직원 본인의 제출과 재확인 사유 -------------------------------------------------------


def test_the_staff_sees_the_recheck_reason_on_their_own_submission(client: TestClient) -> None:
    check_id = _submit(client, "staff", manual_id="마감 사진").json()["item"]["id"]
    assert (
        _judge(
            client, "owner", check_id, "INVALID", key="k-1", note="바닥이 보이게 다시 찍어 주세요"
        ).status_code
        == 200
    )

    response = _mine(client, "staff")

    assert response.status_code == 200, response.text
    (item,) = response.json()["items"]
    assert item["id"] == check_id
    assert item["manual_id"] == "마감 사진"
    assert item["status"] == "INVALID"
    assert item["note"] == "바닥이 보이게 다시 찍어 주세요"
    assert item["judged_at"] is not None


def test_a_submission_without_a_judgment_shows_no_reason(client: TestClient) -> None:
    _submit(client, "staff")

    (item,) = _mine(client, "staff").json()["items"]

    assert item["status"] == "received"
    assert item["note"] is None
    assert item["judged_at"] is None


def test_a_colleague_never_sees_someone_elses_reason(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    _judge(client, "owner", check_id, "INVALID", key="k-1", note="비공개 사유")

    own = _mine(client, "staff")
    colleague = _mine(client, "staff-other")

    assert len(own.json()["items"]) == 1
    assert colleague.status_code == 200
    assert colleague.json()["items"] == []
    assert "비공개 사유" not in colleague.text


def test_the_latest_judgment_note_wins_after_a_recheck_is_settled(client: TestClient) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    _judge(client, "owner", check_id, "INVALID", key="k-1", note="다시 찍어 주세요")
    _judge(client, "owner", check_id, "PASS", key="k-2", note="확인했습니다")

    (item,) = _mine(client, "staff").json()["items"]

    assert item["status"] == "PASS"
    assert item["note"] == "확인했습니다"


def test_the_reason_is_still_there_the_next_day(
    client_at: Callable[[datetime], TestClient],
) -> None:
    """일일 봉투는 제출한 날만 보여 준다. 재확인은 대개 다음 날 전달되므로 날짜와 무관해야 한다."""
    day_one = datetime(2026, 10, 5, 3, 0, 0, tzinfo=UTC)
    first = client_at(day_one)
    check_id = _submit(first, "staff").json()["item"]["id"]
    next_day = client_at(day_one + timedelta(days=1))
    _judge(next_day, "owner", check_id, "INVALID", key="k-1", note="다음 날 사유")

    (item,) = _mine(next_day, "staff").json()["items"]

    assert item["note"] == "다음 날 사유"
    assert _mine(client_at(day_one + timedelta(days=30)), "staff").json()["items"] == []


def test_the_auditor_cannot_list_submissions(client: TestClient) -> None:
    _submit(client, "staff")
    allowed = _mine(client, "staff")
    refused = _mine(client, "auditor")
    assert allowed.status_code == 200
    assert refused.status_code in {403, 404}, refused.text


def test_another_store_cannot_be_listed(client: TestClient) -> None:
    _submit(client, "staff")
    assert _mine(client, "staff").status_code == 200
    refused = _mine(client, "staff", store_id=_STORE_A2)
    assert refused.status_code == 403, refused.text
