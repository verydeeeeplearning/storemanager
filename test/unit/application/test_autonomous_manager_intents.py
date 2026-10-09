"""새 서비스도 API의 현재 사용자 권한과 명시적 검토를 그대로 사용합니다."""

from __future__ import annotations

from typing import Any

from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_conversation import ConversationAccess

TENANT = "11111111-1111-4111-8111-111111111111"
ACTOR = "22222222-2222-4222-8222-222222222222"
STORE = "33333333-3333-4333-8333-333333333333"


def test_existing_api_methods_resolve_current_access_before_repository_calls() -> None:
    access = ConversationAccess(TENANT, ACTOR, frozenset({STORE}), "owner")
    seen: list[tuple[str, Any]] = []

    class Access:
        def resolve(self, identity: Any) -> Any:
            seen.append(("resolve", identity))
            return access

    class Repository:
        def get(self, intent_id: str, current: Any, **kwargs: Any) -> Any:
            seen.append(("get", current))
            return object()

        def review_drafts(self, message_id: str, current: Any, **kwargs: Any) -> Any:
            seen.append(("review", current))
            return ()

        def accepted_reviews(self, items: Any, current: Any) -> Any:
            seen.append(("accepted", current))
            return ()

        def review_details(self, drafts: Any, current: Any, **kwargs: Any) -> Any:
            seen.append(("details", current))
            return {}

        def confirm(self, reviews: Any, current: Any, **kwargs: Any) -> Any:
            seen.append(("confirm", current))
            return object()

        def dismiss(self, request: Any, current: Any, **kwargs: Any) -> Any:
            seen.append(("dismiss", current))
            return object()

    service = AutonomousManagerIntents(Repository(), Access())
    identity = ProductIdentity(TENANT, ACTOR, "owner", STORE)
    service.get(identity, "intent")
    service.review_drafts(identity, "message")
    service.accepted_reviews(identity, ())
    service.review_details(identity, ())
    service.confirm(identity, (), idempotency_key="key")
    service.dismiss(identity, object(), idempotency_key="key")
    assert [name for name, _ in seen] == [
        "resolve",
        "get",
        "resolve",
        "review",
        "resolve",
        "accepted",
        "resolve",
        "details",
        "resolve",
        "confirm",
        "resolve",
        "dismiss",
    ]
    assert all(value is access for name, value in seen if name != "resolve")
