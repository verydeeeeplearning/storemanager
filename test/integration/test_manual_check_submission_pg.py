"""직원이 올린 점검 사진이 **실 DB 에 착지한다** — PLAN_57 Phase 3.

## 🔴 무엇이 없었나

이 레포에는 사진 업로드에 필요한 조각이 **둘 다 완성돼 있었고 호출자가 0건**이었다:

| 조각 | 상태 | 호출자 |
|---|---|---|
| `drivers/web_upload.py` | 완성(매직바이트 whitelist·3-way 일치·크기 상한) | **0건** |
| `use_cases/receive_manual_photo.py` | 완성(append-only insert) | **0건** |

그래서 `manual_checks` 는 **읽는 쪽만 있고 쓰는 쪽이 통째로 없었다**
(`14_업무묶음_구현진단.md` 가 🔴 로 적어 둔 항목이다. 진단 문서는 2026-09-15 에 삭제했고,
원문은 커밋 `4a171237` 에 있다). 화면의 `체크 판정` 은 영구 공백이었고,
시연에서는 시드가 raw INSERT 로 채우고 있었다.

⇒ 이 파일은 그 배선이 **실제로 도는지**를 데이터로 확인한다. grep 으로 *"호출자가 생겼다"*
   를 세는 것으로는 부족하다 — 이 레포는 그 오진을 여러 번 했다([[grep-shaped-conclusions]]).

## 🔒 보안은 **각각 다른 이유로** 거부되어야 한다

거부 이유가 뭉치면 *"막혔다"* 는 알지만 *"무엇이 막았나"* 를 모른다. 그러면 나중에
가드 하나가 죽어도 다른 가드가 대신 막아 **테스트는 계속 초록**이다.
"""

from __future__ import annotations

import base64
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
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

_OWNER = "mc-owner-a"
_MANAGER = "mc-manager-a"
_STAFF = "mc-staff-a"
_AUDITOR = "mc-auditor-a"
_TENANT_B_OWNER = "mc-owner-b"


def _png(*, width: int = 1, payload: bytes = b"\x00") -> bytes:
    """진짜 PNG 바이트. 🔒 드라이버가 **매직바이트로** 타입을 판정하므로 흉내가 통하지 않는다."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")
        )

    header = width.to_bytes(4, "big") + (1).to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" + payload))
        + chunk(b"IEND", b"")
    )


class _MemoryStorage:
    """StoragePort 대역 — 이 테스트가 검증하는 것은 **배선**이지 Supabase 가 아니다.

    🔒 실물과 **같은 봉쇄 의미**를 갖는다: 이미 있는 키는 덮어쓰지 않는다(append-only).
       그냥 dict 에 넣기만 하면 대역이 실물보다 관대해진다
       ([[narrow-test-runs-hide-broken-doubles]]).
    """

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        if key in self.objects:
            raise AssertionError(f"append-only 위반 — 이미 있는 키를 덮어썼다: {key}")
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
    storage: _MemoryStorage,
    *,
    now: datetime | None = None,
) -> TestClient:
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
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
    """🥇 **고정 시계로 제출한다.**

    `captured_at` 은 장식이 아니라 **영업일을 정하는 값**이다 — 봉투가
    `(captured_at AT TIME ZONE 'Asia/Seoul')::date` 로 하루를 가른다. 그러니 KST 자정
    경계를 실제로 세워 볼 수 있어야 하는데, 그러려면 서비스가 **주입 시계**를 써야 한다
    ([[timezone-boundary-defects]]).
    """
    return lambda moment: _build_client(app_conn_factory, storage, now=moment)


@pytest.fixture
def _seed(seed_tenants: Any, pg_admin: Any) -> None:
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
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
    filename: str = "close.png",
    content_type: str = "image/png",
    data: bytes | None = None,
) -> Any:
    return client.post(
        "/v1/operations/manual-checks",
        headers=_auth(token),
        json={
            "storeId": store_id,
            "manualId": manual_id,
            "filename": filename,
            "contentType": content_type,
            "contentBase64": base64.b64encode(data if data is not None else _png()).decode(),
        },
    )


def _rows(pg_admin: Any, tenant_id: str = DB_TENANT_A) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in pg_admin.execute(
            "SELECT * FROM manual_checks WHERE tenant_id=%s ORDER BY captured_at, id",
            (tenant_id,),
        ).fetchall()
    ]


def test_a_staff_photo_lands_as_a_row(
    client: TestClient, pg_admin: Any, storage: _MemoryStorage
) -> None:
    """🥇 **증거는 grep 이 아니라 데이터다.** 행이 생겼는지를 되읽어 센다."""
    response = _submit(client, "staff")

    assert response.status_code == 201, response.text
    rows = _rows(pg_admin)
    assert len(rows) == 1, "제출이 행을 만들지 않았다 — 배선이 도는 것처럼 보이기만 했다"
    row = rows[0]
    assert row["manual_id"] == "마감 사진"
    assert str(row["submitted_by"]) == _STAFF
    assert str(row["store_id"]) == DB_STORE_A
    # 🔒 제출은 판정이 아니다 — 사람이 보기 전까지 `received` 다.
    assert row["status"] == "received"
    # 🔒 키는 **테넌트 prefix + 내용주소**여야 한다(경로 탈출·중복 저장 방지).
    assert list(storage.objects) == [f"{DB_TENANT_A}/{DB_STORE_A}/{row['content_sha256']}.png"]


def test_the_same_photo_twice_does_not_store_twice(client: TestClient, pg_admin: Any) -> None:
    """🔒 내용주소라 같은 사진은 같은 키다 — 스토리지는 덮어쓰지 않는다.

    ⚠️ 그렇다고 **제출 기록까지** 하나로 접지는 않는다. 같은 사진을 두 번 낸 것은
       두 번의 제출이고, 그것이 감사에서 의미가 있다.
    """
    same = _png(payload=b"\x11")
    assert _submit(client, "staff", data=same).status_code == 201
    assert _submit(client, "staff", data=same).status_code == 201
    rows = _rows(pg_admin)
    assert len(rows) == 2
    assert rows[0]["content_sha256"] == rows[1]["content_sha256"]


@pytest.mark.parametrize(
    ("kwargs", "why"),
    [
        ({"data": b"GIF89a" + b"\x00" * 32, "filename": "x.png"}, "매직바이트 불일치"),
        ({"data": b"<svg xmlns='x'/>", "filename": "x.png"}, "이미지로 위장한 마크업"),
        ({"filename": "x.exe", "content_type": "image/png"}, "확장자 화이트리스트"),
        ({"content_type": "text/html"}, "content-type 화이트리스트"),
    ],
)
def test_a_disguised_upload_is_refused(
    client: TestClient, pg_admin: Any, kwargs: dict[str, Any], why: str
) -> None:
    """🔒 **각각 다른 가드가 막는다.** 이유가 뭉치면 가드 하나가 죽어도 초록이다."""
    response = _submit(client, "staff", **kwargs)
    assert response.status_code in {400, 422}, f"{why}: {response.status_code} {response.text}"
    assert _rows(pg_admin) == [], f"{why} — 거부했는데 행이 남았다"


def test_an_auditor_cannot_submit(client: TestClient, pg_admin: Any) -> None:
    """🥇 대조 호출을 단언의 일부로 — 직원이 되는 것을 함께 봐야 거부가 의미를 갖는다."""
    allowed = _submit(client, "staff")
    refused = _submit(client, "auditor")
    assert allowed.status_code == 201
    assert refused.status_code in {401, 403, 404}, refused.text
    assert allowed.status_code != refused.status_code
    assert len(_rows(pg_admin)) == 1


def test_another_tenants_store_is_refused(client: TestClient, pg_admin: Any) -> None:
    refused = _submit(client, "staff", store_id=DB_STORE_B)
    assert refused.status_code in {401, 403, 404}, refused.text
    assert _rows(pg_admin) == []
    assert _rows(pg_admin, DB_TENANT_B) == []


def _judge(client: TestClient, token: str, check_id: str, judgment: str, key: str = "k-1") -> Any:
    return client.post(
        f"/v1/operations/manual-checks/{check_id}/judge",
        headers=_auth(token),
        json={"judgment": judgment, "idempotencyKey": key},
    )


def _daily(client: TestClient, token: str) -> Any:
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    return client.get(
        f"/v1/operations/daily-status?store_id={DB_STORE_A}&date={today}", headers=_auth(token)
    )


def test_staff_cannot_judge_even_their_own_submission(client: TestClient, pg_admin: Any) -> None:
    """🔒 화면이 이미 적어 뒀다: *"예외 판정과 면제는 점주가 승인해야 반영됩니다."*

    그 문장이 참이려면 **백엔드가** 강제해야 한다. 화면만 버튼을 숨기면 그것은 안내이지
    경계가 아니다([[ui-capability-vs-backend-authority]]).

    🥇 대조 호출을 단언의 일부로 둔다 — 점주가 되는 것을 함께 보지 않으면 *"둘 다 안 된다"*
       와 *"직원만 안 된다"* 가 구별되지 않는다([[4xx-without-reaching-authz]]).
    """
    created = _submit(client, "staff")
    check_id = created.json()["item"]["id"]

    refused = _judge(client, "staff", check_id, "PASS", key="k-staff")
    allowed = _judge(client, "manager", check_id, "PASS", key="k-manager")

    assert refused.status_code in {401, 403, 404}, refused.text
    assert allowed.status_code == 200, allowed.text
    assert refused.status_code != allowed.status_code
    rows = pg_admin.execute("SELECT judgment, judged_by FROM manual_check_judgments").fetchall()
    assert [(row["judgment"], row["judged_by"]) for row in rows] == [("PASS", _MANAGER)]


def test_the_daily_envelope_shows_the_judgment_not_the_submission_status(
    client: TestClient,
) -> None:
    """🔴 증빙 행은 `received` 그대로다 — 봉투가 **합쳐서** 보여 준다(PLAN_57 Phase 2).

    화면 계약(`status`)을 바꾸지 않고 판정을 반영하는 것이 이 설계의 요점이다.
    """
    check_id = _submit(client, "staff").json()["item"]["id"]

    before = _daily(client, "owner").json()["data"]["manual_checks"]
    assert [item["status"] for item in before] == ["received"]
    # 🔒 아직 판정이 없으니 셋 다 열려 있다 — 화면은 이 목록만 그린다.
    assert set(before[0]["available_judgments"]) == {"PASS", "INVALID", "FAIL"}

    assert _judge(client, "owner", check_id, "INVALID", key="k-inv").status_code == 200

    after = _daily(client, "owner").json()["data"]["manual_checks"]
    assert [item["status"] for item in after] == ["INVALID"]
    # 🔒 재확인에서는 통과·미이행만 남는다 — 화면이 짐작하지 않는 이유가 이것이다.
    assert set(after[0]["available_judgments"]) == {"PASS", "FAIL"}


def test_a_settled_judgment_is_refused_with_a_conflict_not_a_crash(client: TestClient) -> None:
    """⚠️ 되돌림 금지가 **500** 으로 새면 서버 결함처럼 보이고, 그 오해가 진짜 결함을 가린다."""
    check_id = _submit(client, "staff").json()["item"]["id"]
    assert _judge(client, "owner", check_id, "PASS", key="k-a").status_code == 200
    again = _judge(client, "owner", check_id, "FAIL", key="k-b")
    assert again.status_code == 409, again.text


def test_an_unknown_judgment_is_refused_by_the_domain(client: TestClient) -> None:
    """🔒 BFF 가 어휘를 다시 적지 않으므로 **여기가** 그 벽이다."""
    check_id = _submit(client, "staff").json()["item"]["id"]
    response = _judge(client, "owner", check_id, "통과", key="k-hangul")
    assert response.status_code == 422, response.text


def test_another_tenants_check_cannot_be_judged(client: TestClient, pg_admin: Any) -> None:
    check_id = _submit(client, "staff").json()["item"]["id"]
    refused = _judge(client, "tenant-b", check_id, "PASS", key="k-foreign")
    assert refused.status_code in {401, 403, 404, 422}, refused.text
    assert pg_admin.execute("SELECT count(*) AS n FROM manual_check_judgments").fetchone()["n"] == 0


class TestTheCaptureTimeDecidesTheBusinessDay:
    """🔴 **KST 자정 경계** — `captured_at` 이 어느 영업일에 속하는가.

    ## 왜 이것이 결함의 자리인가

    서버는 UTC 로 돌고 매장은 서울 시간으로 산다. 그래서 **KST 00~09 시에만** 하루가
    밀리고, 낮에 확인하면 영원히 정상으로 보인다 — 이 레포에서 같은 뿌리의 결함을
    여덟 자리에서 찾았다([[timezone-boundary-defects]]).

    ## ⚠️ 이 테스트를 쓸 수 없던 상태였다

    처음 배선에서 `UploadDriver` 의 시계를 `datetime.now(UTC)` 로 **직접** 넣었다.
    그러면 시각을 세울 수 없어 경계 테스트 자체가 불가능하다 — 결함이 아니라
    **결함을 볼 수 없는 상태**가 된다. `test_clock_injection_hygiene.py` 가 그것을 잡았다.
    """

    @staticmethod
    def _seoul_date(pg_admin: Any) -> str:
        rows = list(
            pg_admin.execute(
                "SELECT (captured_at AT TIME ZONE 'Asia/Seoul')::date AS day "
                "FROM manual_checks WHERE tenant_id=%s",
                (DB_TENANT_A,),
            )
        )
        assert len(rows) == 1, f"제출이 한 건이어야 한다 (실제 {len(rows)})"
        return str(dict(rows[0])["day"])

    def test_one_second_before_seoul_midnight_still_belongs_to_the_old_day(
        self, client_at: Callable[[datetime], TestClient], pg_admin: Any
    ) -> None:
        client = client_at(datetime(2026, 8, 25, 14, 59, 59, tzinfo=UTC))
        assert _submit(client, "staff").status_code == 201
        assert self._seoul_date(pg_admin) == "2026-08-25"

    def test_one_second_later_belongs_to_the_next_day(
        self, client_at: Callable[[datetime], TestClient], pg_admin: Any
    ) -> None:
        """🔒 **1초 뒤는 다음 영업일이다.** 여기가 어긋나면 마감 사진이 다음 날 점검으로
        넘어가고, 점주 화면에서는 *"오늘 아무도 안 올렸다"* 로 보인다."""
        client = client_at(datetime(2026, 8, 25, 15, 0, 0, tzinfo=UTC))
        assert _submit(client, "staff").status_code == 201
        assert self._seoul_date(pg_admin) == "2026-08-26"

    def test_the_matching_window_agrees_both_ways(
        self, client_at: Callable[[datetime], TestClient], pg_admin: Any
    ) -> None:
        """🥇 **양성 대조.** UTC 와 KST 의 날짜가 같은 구간(UTC 03시)에서는 구현이
        틀려 있어도 같은 답이 나온다 — 위 두 검사가 *판별하는* 검사라는 증거다.
        주입 시계가 안 먹히면 여기부터 조용히 통과한다."""
        client = client_at(datetime(2026, 8, 25, 3, 0, 0, tzinfo=UTC))
        assert _submit(client, "staff").status_code == 201
        assert self._seoul_date(pg_admin) == "2026-08-25"
