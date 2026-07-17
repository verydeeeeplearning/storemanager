from __future__ import annotations

from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import (
    ProductIdentity,
    StagedProductAction,
)
from src.domain.errors import InvalidValue
from src.infrastructure.api.main import create_app
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    ApprovalStateConflict,
)


def _stager(identity, action):
    return StagedProductAction(action.surface, action.action, "R3", "proposal_pending", {})


class _Approvals:
    def __init__(self) -> None:
        self.decisions: list[tuple[str, str, str]] = []

    def list_pending(self, identity):
        return [
            {
                "id": "proposal:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                "kind": "proposal",
                "source": "product_proposal",
                "target_kind": "schedule",
                "action_risk_tier": "R2",
                "action_preview": "다음 주 근무표 확정",
                "preview_hash": "a" * 64,
            }
        ]

    def list_stores(self, identity):
        return [
            {"id": "11111111-1111-1111-1111-111111111111", "name": "성수점"},
            {"id": "22222222-2222-2222-2222-222222222222", "name": "연남점"},
        ]

    def decide(self, identity, approval_id, decision, expected_preview_hash):
        self.decisions.append((approval_id, decision, expected_preview_hash))
        return "run" if approval_id.startswith("approval:") else "proposal"


class _FailingApprovals(_Approvals):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error = error

    def decide(self, identity, approval_id, decision, expected_preview_hash):
        raise self.error


def _client(resolver=lambda token: ProductIdentity("tenant", "actor", "owner")) -> TestClient:
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=resolver,
            product_action_stager=_stager,
            product_approval_service=_Approvals(),
        )
    )


def test_product_action_requires_bearer_token():
    response = _client().post(
        "/v1/actions",
        json={"surface": "orders", "action": "발주 승인", "idempotencyKey": "order:1"},
    )
    assert response.status_code == 401


def test_product_action_returns_staged_contract_without_external_effect():
    response = _client().post(
        "/v1/actions",
        headers={"Authorization": "Bearer verified"},
        json={"surface": "orders", "action": "발주 승인", "idempotencyKey": "order:1"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "status": "proposal_pending",
        "surface": "orders",
        "store_id": None,
        "risk_tier": "R3",
        "external_effect": False,
        "execution_performed": False,
        "execution_authorized": False,
        "detail": "제안이 저장되었습니다. 실행은 수행되지 않았습니다.",
    }


def test_product_action_explicit_store_overrides_jwt_default_for_db_recheck():
    captured = []

    def stager(identity, action):
        captured.append(identity)
        return _stager(identity, action)

    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: ProductIdentity(
                "tenant", "actor", "owner", "11111111-1111-1111-1111-111111111111"
            ),
            product_action_stager=stager,
            product_approval_service=_Approvals(),
        )
    )
    response = client.post(
        "/v1/actions",
        headers={"Authorization": "Bearer verified"},
        json={
            "surface": "orders",
            "action": "발주 승인",
            "idempotencyKey": "order:store-override",
            "storeId": "22222222-2222-2222-2222-222222222222",
        },
    )
    assert response.status_code == 200
    assert response.json()["store_id"] == "22222222-2222-2222-2222-222222222222"
    assert captured[0].store_id == "22222222-2222-2222-2222-222222222222"


def test_store_options_only_use_service_authorized_rows_and_safe_default():
    client = _client(
        lambda token: ProductIdentity(
            "tenant", "actor", "owner", "22222222-2222-2222-2222-222222222222"
        )
    )
    response = client.get("/v1/stores", headers={"Authorization": "Bearer verified"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "items": [
            {"id": "11111111-1111-1111-1111-111111111111", "name": "성수점"},
            {"id": "22222222-2222-2222-2222-222222222222", "name": "연남점"},
        ],
        "default_store_id": "22222222-2222-2222-2222-222222222222",
    }


def test_product_action_rejects_malformed_explicit_store_id():
    response = _client().post(
        "/v1/actions",
        headers={"Authorization": "Bearer verified"},
        json={
            "surface": "orders",
            "action": "발주 승인",
            "idempotencyKey": "order:bad-store",
            "storeId": "not-a-uuid",
        },
    )
    assert response.status_code == 422


def test_invalid_token_is_unauthorized():
    def reject(token: str):
        import jwt

        raise jwt.InvalidTokenError("bad")

    response = _client(reject).post(
        "/v1/actions",
        headers={"Authorization": "Bearer bad"},
        json={"surface": "orders", "action": "발주 승인", "idempotencyKey": "order:1"},
    )
    assert response.status_code == 401


def test_approval_queue_and_atomic_decision_surface():
    approvals = _Approvals()
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: ProductIdentity("tenant", "actor", "owner"),
            product_action_stager=_stager,
            product_approval_service=approvals,
        )
    )
    queue = client.get("/v1/approvals", headers={"Authorization": "Bearer verified"})
    assert queue.status_code == 200
    item = queue.json()["items"][0]
    assert item["id"].startswith("proposal:")
    assert item["action_preview"] == "다음 주 근무표 확정"
    decision = client.post(
        f"/v1/approvals/{item['id']}/decision",
        headers={"Authorization": "Bearer verified"},
        json={"decision": "approve", "expectedPreviewHash": "a" * 64},
    )
    assert decision.status_code == 200
    assert decision.json()["execution_performed"] is False
    assert "실행은 수행되지 않았습니다" in decision.json()["detail"]
    assert approvals.decisions == [(item["id"], "approve", "a" * 64)]


def test_approval_decision_requires_preview_hash():
    response = _client().post(
        "/v1/approvals/proposal:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/decision",
        headers={"Authorization": "Bearer verified"},
        json={"decision": "approve"},
    )
    assert response.status_code == 422


def test_runtime_approval_decision_is_forwarded_after_service_policy_checks():
    approvals = _Approvals()
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: ProductIdentity("tenant", "actor", "owner"),
            product_action_stager=_stager,
            product_approval_service=approvals,
        )
    )
    response = client.post(
        "/v1/approvals/approval:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb/decision",
        headers={"Authorization": "Bearer verified"},
        json={"decision": "approve", "expectedPreviewHash": "b" * 64},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "runtime_approval_approved"
    assert response.json()["kind"] == "run"
    assert response.json()["execution_performed"] is False
    assert response.json()["execution_authorized"] is True
    assert approvals.decisions == [
        ("approval:bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "approve", "b" * 64)
    ]


def test_approval_domain_errors_have_strict_http_statuses():
    for error, status in (
        (InvalidValue("bad namespace"), 422),
        (ApprovalNotFound("missing"), 404),
        (ApprovalStateConflict("stale"), 409),
    ):
        client = TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: ProductIdentity("tenant", "actor", "owner"),
                product_action_stager=_stager,
                product_approval_service=_FailingApprovals(error),
            )
        )
        response = client.post(
            "/v1/approvals/proposal:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/decision",
            headers={"Authorization": "Bearer verified"},
            json={"decision": "approve", "expectedPreviewHash": "a" * 64},
        )
        assert response.status_code == status
