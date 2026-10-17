"""P71-C09 묶음 A: 사용자가 제거를 승인한 `/v1/manager/*` route 9개가 라우터에 없다.

승인 범위는 재할당 요청 2개, 교정 계열 3개, 단건 초안 조회와 단건 접수 2개, 정책 버전 이력
1개다. 2026-10-11 사용자 결정(p8e2)으로 실행 영수증 단건 조회 1개를 추가로 제거했다. 필요해지면
업무 상세 응답에 필드를 추가하는 방식으로 다시 만든다. 대체 route(`assign`, 목록 조회, 배치 접수,
정책 전체 조회, 연결 현황)는 같은 시험에서 계속 동작해야 한다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent_acceptance import (
    IntentAcceptanceStatus,
    ManagerIntentCommandReceipt,
    ManagerIntentItemOutcome,
)
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import create_manager_router
from src.infrastructure.api.manager_contracts import (
    DelegationPolicyListDTO,
    ManagerConnectionListDTO,
)
from src.infrastructure.api.manager_intents import create_manager_intents_router

TENANT, ACTOR, CASE, INTENT, RECEIPT = (str(UUID(int=value)) for value in range(1, 6))
NOW = datetime(2026, 10, 10, 6, tzinfo=UTC)
HEADERS = {"Authorization": "Bearer verified-token", "Idempotency-Key": "p8a-key-1"}

#: 제거를 승인받은 (메서드, 경로) 9개.
REMOVED = (
    ("POST", f"/v1/manager/cases/{CASE}/reassign-requests"),
    ("GET", f"/v1/manager/cases/{CASE}/reassign-requests"),
    ("GET", f"/v1/manager/intents/{INTENT}"),
    ("GET", f"/v1/manager/intents/{INTENT}/family"),
    ("POST", f"/v1/manager/intents/{INTENT}/corrections"),
    ("POST", f"/v1/manager/intents/{INTENT}/family/adoptions"),
    ("POST", f"/v1/manager/intents/{INTENT}/confirm"),
    ("GET", "/v1/manager/policies/F03/versions"),
    ("GET", f"/v1/manager/action-receipts/{RECEIPT}"),
)

#: 유지하는 route의 OpenAPI 경로 템플릿과 메서드.
KEPT = {
    "/v1/manager/cases/{case_id}/assign": {"post"},
    "/v1/manager/intents": {"get"},
    "/v1/manager/intents/confirm": {"post"},
    "/v1/manager/intents/dismiss": {"post"},
    "/v1/manager/policies": {"get", "post"},
    "/v1/manager/policies/{feature_id}/activate": {"post"},
    # P71-L2: 연결 설정 생성(POST, connection_settings.py)이 같은 경로에 추가되었다.
    "/v1/manager/connections": {"get", "post"},
}

REMOVED_TEMPLATES = (
    "/v1/manager/cases/{case_id}/reassign-requests",
    "/v1/manager/intents/{intent_id}",
    "/v1/manager/intents/{intent_id}/family",
    "/v1/manager/intents/{intent_id}/corrections",
    "/v1/manager/intents/{intent_id}/family/adoptions",
    "/v1/manager/intents/{intent_id}/confirm",
    "/v1/manager/policies/{feature_id}/versions",
    "/v1/manager/action-receipts/{receipt_id}",
)


class FakeManagerService:
    """라우터가 부르는 읽기 메서드만 제공한다. 제거된 route의 메서드는 일부러 두지 않는다."""

    def policies(self, identity, *, store_id, feature_id):
        return DelegationPolicyListDTO(
            as_of=NOW, store_id=store_id, feature_ids=(), versions=(), effective=()
        )

    def connections(self, identity, *, store_id):
        return ManagerConnectionListDTO(as_of=NOW, items=())


class FakeIntentService:
    def __init__(self) -> None:
        self.confirmed: list[tuple[tuple[str, ...], str]] = []

    def review_drafts(self, identity, message_id):
        return ()

    def accepted_reviews(self, identity, items):
        return ()

    def confirm(self, identity, reviews, *, idempotency_key):
        self.confirmed.append((tuple(r.intent_id for r in reviews), idempotency_key))
        return ManagerIntentCommandReceipt(
            command_receipt_id=RECEIPT,
            tenant_id=TENANT,
            actor_id=ACTOR,
            idempotency_key=idempotency_key,
            request_hash="b" * 64,
            created_at=NOW,
            outcomes=tuple(
                ManagerIntentItemOutcome(
                    r.intent_id, r.draft_version, IntentAcceptanceStatus.NEEDS_REVIEW, "stale"
                )
                for r in reviews
            ),
        )


def _mini_app(intent_service: FakeIntentService | None = None) -> TestClient:
    resolver = lambda _token: ProductIdentity(TENANT, ACTOR, "owner")  # noqa: E731
    app = FastAPI()
    app.include_router(
        create_manager_router(identity_resolver=resolver, service=FakeManagerService())  # type: ignore[arg-type]
    )
    app.include_router(
        create_manager_intents_router(
            identity_resolver=resolver, service=intent_service or FakeIntentService()
        )
    )
    return TestClient(app)


@pytest.mark.parametrize(("method", "path"), REMOVED)
def test_removed_route_is_not_served(method: str, path: str) -> None:
    response = _mini_app().request(method, path, headers=HEADERS, json={})
    assert response.status_code in {404, 405}, (method, path, response.status_code)


def test_removed_routes_are_absent_from_the_openapi_contract() -> None:
    paths = create_app(readiness_probe=lambda: [], tick_runner=lambda: {}).openapi()["paths"]
    present = [template for template in REMOVED_TEMPLATES if template in paths]
    assert not present, f"removed routes are still published: {present}"


def test_kept_routes_are_still_published_with_their_methods() -> None:
    paths = create_app(readiness_probe=lambda: [], tick_runner=lambda: {}).openapi()["paths"]
    for template, methods in KEPT.items():
        assert template in paths, template
        assert set(paths[template]) == methods, (template, set(paths[template]))


def test_batch_confirm_replaces_the_single_confirm_route() -> None:
    service = FakeIntentService()
    body = {
        "items": [
            {
                "intent_id": INTENT,
                "draft_version": 1,
                "expected_version": 1,
                "preview_hash": "a" * 64,
                "resolved_target_refs": [],
            }
        ]
    }
    response = _mini_app(service).post("/v1/manager/intents/confirm", headers=HEADERS, json=body)
    assert response.status_code == 200, response.text
    assert service.confirmed == [((INTENT,), "p8a-key-1")]
    assert response.json()["outcomes"][0]["intent_id"] == INTENT


def test_list_route_still_serves_review_items() -> None:
    response = _mini_app().get(
        "/v1/manager/intents", params={"message_id": INTENT}, headers=HEADERS
    )
    assert response.status_code == 200
    assert response.json() == {"items": [], "accepted_outcomes": []}


def test_policy_list_and_connections_routes_still_respond() -> None:
    client = _mini_app()
    assert client.get("/v1/manager/policies", headers=HEADERS).status_code == 200
    assert client.get("/v1/manager/connections", headers=HEADERS).status_code == 200
