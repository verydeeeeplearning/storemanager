"""확인 카드 라우터 계약 (PLAN_61 Phase 6.13).

DB 없이 도는 층이다. 저장·격리는 `test/integration/test_criteria_maturity.py` 와
`test/security/test_maturity_promotion_authority.py` 가 본다.

🔴 **이 표면은 권한을 발급한다.** ✓ 하나가 그 항목을 M2 로 올리고, M2 부터 `BLOCK` 게이트가
강등되지 않는다(Q5). 그래서 여기 단언의 대부분은 *"누가 못 하는가"* 다.

⚠️ **`create_app` 은 `readiness_probe`·`tick_runner` 가 없으면 최소 앱을 준다**(실측) —
그것을 모르고 라우트를 세면 **0개**가 나오고, 배선이 멀쩡한데 결함으로 읽힌다.
"""

from __future__ import annotations

from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.api.main import create_app
from src.infrastructure.api.standards import StandardCardService

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"
_TEMPLATE = "bbbbbbbb-1111-1111-1111-111111111111"


class _FakeService:
    """라우터가 무엇을 부르는지만 본다 — 규칙은 안쪽이 소유한다."""

    def __init__(
        self,
        *,
        card: dict[str, Any] | None = None,
        standards: list[dict[str, Any]] | None = None,
        denied: bool = False,
    ) -> None:
        self._card = card
        self._standards = standards or []
        self._denied = denied
        self.decisions: list[str] = []

    def overview(self, identity: Any, store_id: str) -> dict[str, Any]:
        if self._denied:
            raise PermissionDenied("nope")
        return {"card": self._card, "standards": self._standards}

    def decide(self, identity: Any, body: Any, *, event: str) -> None:
        if self._denied:
            raise PermissionDenied("nope")
        self.decisions.append(event)


def _client(service: object | None, *, role: str = "owner") -> TestClient:
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: ProductIdentity(
                _TENANT, "actor-1", role, _STORE
            ),
            standard_card_service=cast(StandardCardService, service),
        )
    )


def _body(**overrides: object) -> dict[str, object]:
    return {
        "storeId": _STORE,
        "templateId": _TEMPLATE,
        "templateVersion": 1,
        "itemId": "close_lock",
        **overrides,
    }


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer t"}


def test_the_three_decisions_and_the_card_are_exposed() -> None:
    """🔒 셋이 **함께** 있어야 한다 — 확인만 있고 철회가 없으면 되돌릴 수 없는 결정이 된다."""
    paths = _client(_FakeService()).app.openapi()["paths"]

    assert set(paths["/v1/standards"]) == {"get"}
    for event in ("confirm", "decline", "withdraw"):
        assert set(paths[f"/v1/standards/{event}"]) == {"post"}


def test_no_card_is_two_hundred_not_four_oh_four() -> None:
    """⚠️ 물을 것이 없는 것은 **정상 상태**다 — 404 면 화면이 오류를 그린다."""
    response = _client(_FakeService(card=None)).get(
        "/v1/standards", params={"storeId": _STORE}, headers=_auth()
    )

    assert response.status_code == 200
    assert response.json()["card"] is None


def test_the_list_carries_confirmed_standards_too() -> None:
    """🔴 확인된 것이 목록에서 사라지면 *"임시"* 가 **모든 줄**에 붙어 장식이 된다.

    그리고 되돌릴 자리(철회)도 화면에서 없어진다 — 잘못 누른 ✓ 하나가 영업을 막는다.
    """
    standards = [
        {"itemId": "close_lock", "label": "문을 잠갔나요?", "confirmed": False},
        {"itemId": "fridge_temp", "label": "냉장 온도", "confirmed": True},
    ]

    body = (
        _client(_FakeService(standards=standards))
        .get("/v1/standards", params={"storeId": _STORE}, headers=_auth())
        .json()
    )

    assert [row["confirmed"] for row in body["standards"]] == [False, True]


def test_a_card_carries_the_observation_and_the_source() -> None:
    """🥇 화면이 *"지난 30일 …"* 을 그릴 수 있어야 한다 — 그것이 빈 폼과의 차이다."""
    card = {
        "templateId": _TEMPLATE,
        "templateVersion": 1,
        "itemId": "close_lock",
        "label": "문을 잠갔나요?",
        "severityOnMiss": "critical",
        "defaultSource": "industry:cafe",
        "missCount": 3,
        "observation": {
            "lo": -12.0,
            "hi": -8.0,
            "samples": 24,
            "windowDays": 30,
            "metric": "minutes_from_due",
        },
    }

    body = (
        _client(_FakeService(card=card))
        .get("/v1/standards", params={"storeId": _STORE}, headers=_auth())
        .json()
    )

    assert body["card"]["observation"]["samples"] == 24
    assert body["card"]["defaultSource"] == "industry:cafe"


@pytest.mark.parametrize("event", ["confirm", "decline", "withdraw"])
def test_each_decision_reaches_the_service(event: str) -> None:
    service = _FakeService()

    response = _client(service).post(f"/v1/standards/{event}", json=_body(), headers=_auth())

    assert response.status_code == 201
    assert service.decisions == [event]


def test_a_refused_role_is_403_not_500() -> None:
    """🔒 감사자·직원에게는 이 표면이 닫힌다 — 그리고 그 거절이 오류로 보이면 안 된다."""
    response = _client(_FakeService(denied=True)).post(
        "/v1/standards/confirm", json=_body(), headers=_auth()
    )

    assert response.status_code == 403


def test_the_service_not_being_configured_fails_closed() -> None:
    """🔴 DB 가 없으면 **503** 이다 — 조용히 성공하면 누른 ✓ 가 사라진다."""
    response = _client(None).post("/v1/standards/confirm", json=_body(), headers=_auth())

    assert response.status_code == 503
    assert response.json()["detail"] == "standards_not_configured"


def test_an_unknown_field_is_refused() -> None:
    """🔒 `extra="forbid"` — 화면이 보낸 오타 필드가 조용히 무시되면 안 된다."""
    response = _client(_FakeService()).post(
        "/v1/standards/confirm", json=_body(itemid="typo"), headers=_auth()
    )

    assert response.status_code == 422
