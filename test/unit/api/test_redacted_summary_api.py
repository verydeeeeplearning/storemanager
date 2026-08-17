"""PLAN_50 Phase 1 — 정제 요약 라우터 계약.

DB 없이 도는 층이다. 저장 동작은 `test/integration/test_redacted_summary_pg.py`,
격리는 `test/security/test_redacted_summary_rls.py` 가 본다.
"""

from __future__ import annotations

from typing import cast

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.redacted_summaries import PostgresRedactedSummaryService

_TENANT = "11111111-1111-1111-1111-111111111111"
_STORE = "aaaaaaaa-1111-1111-1111-111111111111"


def _client(*, service: object | None = None, role: str = "staff") -> TestClient:
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: ProductIdentity(
                _TENANT, "actor-1", role, _STORE
            ),
            redacted_summary_service=cast(
                PostgresRedactedSummaryService, service if service is not None else object()
            ),
        )
    )


def _body(**overrides: object) -> dict[str, object]:
    return {
        "storeId": _STORE,
        "purpose": "incident_summary",
        "body": "3번 냉장고에서 물이 새고 있습니다.",
        "idempotencyKey": "incident-intake-0001",
        **overrides,
    }


def test_router_exposes_only_the_write_endpoint() -> None:
    # 🔒 Phase 1 은 쓰기만이다. 읽기가 여기 있으면 인가를 안 짠 채 노출한 것이다.
    paths = _client().app.openapi()["paths"]
    assert set(paths["/v1/redacted-summaries"]) == {"post"}


def test_service_not_configured_fails_closed() -> None:
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: ProductIdentity(_TENANT, "a", "staff", _STORE),
        redacted_summary_service=None,
    )
    response = TestClient(app).post(
        "/v1/redacted-summaries", json=_body(), headers={"Authorization": "Bearer t"}
    )
    # 🔒 DB 가 없으면 **503** 이다. 200 이나 201 로 조용히 성공하면 사고 요약이 사라진
    #    것을 아무도 모른다.
    assert response.status_code == 503


class TestBodyContract:
    @pytest.mark.parametrize(
        "override",
        [
            {"purpose": "gossip"},
            {"storeId": "not-a-uuid"},
            {"idempotencyKey": "short"},
            {"body": ""},
        ],
    )
    def test_malformed_body_is_rejected_before_any_service_call(
        self, override: dict[str, object]
    ) -> None:
        called: list[object] = []

        class _Spy:
            def record(self, *args: object, **kwargs: object) -> dict[str, object]:
                called.append(args)
                raise AssertionError("service must not be called for a malformed body")

        response = _client(service=_Spy()).post(
            "/v1/redacted-summaries",
            json=_body(**override),
            headers={"Authorization": "Bearer t"},
        )
        assert response.status_code == 422
        assert called == []

    def test_unknown_field_is_refused(self) -> None:
        # 🔒 `extra="forbid"`. 클라이언트가 `authorId` 같은 필드를 실어 보내도 통하지
        #    않아야 한다 — 작성자는 **검증된 신원**에서만 온다.
        response = _client().post(
            "/v1/redacted-summaries",
            json=_body(authorId="someone-else"),
            headers={"Authorization": "Bearer t"},
        )
        assert response.status_code == 422


def _service_that_must_not_touch_db() -> PostgresRedactedSummaryService:
    """🔒 **DB 를 건드리면 터지는 서비스.**

    역할 검사와 본문 거부는 연결을 열기 **전에** 끝나야 한다. 뒤에서 하면 거부한 원문이
    그 사이 쿼리 로그·트레이스에 남을 수 있고, 인가 없는 호출이 DB 왕복을 한 번 얻는다.
    이 팩토리는 그 순서를 **증명**한다 — 순서가 뒤집히면 여기서 시끄럽게 실패한다.
    """

    def _forbidden() -> object:
        raise AssertionError("authorization and rejection must complete before any DB connection")

    return PostgresRedactedSummaryService(_forbidden)  # type: ignore[arg-type]


class TestRejectionSurface:
    def test_rejected_body_returns_the_reason_code_without_echoing_content(self) -> None:
        response = _client(service=_service_that_must_not_touch_db()).post(
            "/v1/redacted-summaries",
            json=_body(body="고객 연락처는 010-1234-5678 입니다."),
            headers={"Authorization": "Bearer t"},
        )
        assert response.status_code == 422
        detail = response.json()["detail"]
        assert detail == {"code": "summary_rejected", "reason": "identity_data"}
        # 🔒 **거부한 원문이 응답에 되돌아 나오면 안 된다.** 오류 본문은 로그·트레이스로
        #    흘러가므로, 되돌려 주면 막은 의미가 사라진다.
        assert "010-1234-5678" not in response.text


class TestAuthorRole:
    def test_auditor_may_not_author(self) -> None:
        # 감사 역할은 설계상 읽기 전용이다. 사고 접수 경계(`_REPORT_ROLES`)와 같게 둔다.
        response = _client(role="auditor", service=_service_that_must_not_touch_db()).post(
            "/v1/redacted-summaries", json=_body(), headers={"Authorization": "Bearer t"}
        )
        assert response.status_code == 403

    def test_staff_may_author(self) -> None:
        # 🔒 양성 대조 — 역할 게이트를 전부 잠가 놓고 "안전하다"고 하지 않는다.
        #    직원이 못 쓰면 `F4` 자체가 성립하지 않는다.
        summary_id = "3f8a1c2e-4b5d-4e6f-8a9b-0c1d2e3f4a5b"

        class _Ok:
            def record(self, identity: object, body: object) -> dict[str, object]:
                return {"id": summary_id, "ref": f"redacted:{summary_id}"}

        response = _client(service=_Ok()).post(
            "/v1/redacted-summaries", json=_body(), headers={"Authorization": "Bearer t"}
        )
        assert response.status_code == 201
        assert response.json()["ref"].startswith("redacted:")
