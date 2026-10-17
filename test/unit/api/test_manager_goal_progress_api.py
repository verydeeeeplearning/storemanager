"""Goal progress is a fixed read-only DTO with explicit scope and no achievement field."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_goal_criteria import MetricDirection, MetricRole, OutcomeVerdict
from src.domain.entities.manager_goal_progress import (
    GoalDerivedWork,
    GoalItemProgress,
    GoalItemState,
    GoalMetricView,
    GoalOutcomeProgress,
    GoalProgress,
    GoalProgressPage,
    GoalRoundSummary,
    GoalVerdictView,
)
from src.domain.entities.manager_plan_revision import StepState
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.manager_goal_progress import create_manager_goal_progress_router

NOW = datetime(2026, 10, 10, tzinfo=UTC)
STORE, TENANT, ACTOR = (str(uuid4()) for _ in range(3))
HEADERS = {"Authorization": "Bearer verified"}


def own_goal():
    states = (
        GoalItemState.DONE,
        GoalItemState.IN_PROGRESS,
        GoalItemState.AWAITING_DECISION,
    )
    items = [
        GoalItemProgress(
            case_id=str(uuid4()),
            state=state,
            updated_at=NOW,
            kind=AutonomousIntentKind.TASK,
            summary="가게 마감 점검",
            result_recorded=state is GoalItemState.DONE,
            owner_confirmed=state is GoalItemState.DONE,
        )
        for state in states
    ]
    items.append(
        GoalItemProgress(
            case_id=str(uuid4()),
            state=GoalItemState.IN_PROGRESS,
            updated_at=NOW,
            kind=AutonomousIntentKind.RESPONSIBILITY,
            summary="매일 확인",
            result_recorded=False,
            owner_confirmed=False,
            rounds=GoalRoundSummary(recorded=2, completed=1),
        )
    )
    return GoalProgress(
        goal_id=str(uuid4()),
        store_id=STORE,
        accepted_at=NOW - timedelta(hours=2),
        expires_at=NOW + timedelta(days=3),
        item_count=5,
        title="마감 정리",
        own=True,
        items=tuple(items),
    )


def others_goal():
    return GoalProgress(
        goal_id=str(uuid4()),
        store_id=STORE,
        accepted_at=NOW - timedelta(hours=2),
        expires_at=NOW + timedelta(days=3),
        item_count=1,
        title=None,
        own=False,
        items=(GoalItemProgress(case_id=str(uuid4()), state=GoalItemState.DONE, updated_at=NOW),),
    )


class Service:
    def __init__(self, error=None):
        self.calls, self.error = [], error

    def list(self, identity, **kwargs):
        self.calls.append((identity, kwargs))
        if self.error:
            raise self.error
        return GoalProgressPage((own_goal(), others_goal()), NOW)


def client(service, role="owner", resolver=True):
    app = FastAPI()
    app.include_router(
        create_manager_goal_progress_router(
            service=service,
            identity_resolver=(lambda token: ProductIdentity(TENANT, ACTOR, role))
            if resolver
            else None,
        )
    )
    return TestClient(app)


def get(service, query=f"store_id={STORE}", **kw):
    return client(service, **kw).get(f"/v1/manager/goals/progress?{query}", headers=HEADERS)


def test_fixed_fields_with_counts_and_no_achievement_claim():
    service = Service()
    response = get(service)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert service.calls[0][1] == {"store_id": STORE, "limit": 20}
    body = response.json()
    assert set(body) == {"goals", "as_of"}
    mine, theirs = body["goals"]
    assert set(mine) == {
        "goal_id", "store_id", "accepted_at", "expires_at", "item_count", "title", "own",
        "counts", "items", "outcome", "plan_revision", "derived",
    }  # fmt: skip
    assert mine["outcome"] is None and mine["plan_revision"] is None and mine["derived"] == []
    assert mine["counts"] == {
        "done": 1, "in_progress": 2, "awaiting_decision": 1, "stopped": 0, "failed": 0,
    }  # fmt: skip
    assert mine["item_count"] == 5 and mine["own"] is True and mine["title"] == "마감 정리"
    assert set(mine["items"][0]) == {
        "case_id", "state", "updated_at", "kind", "summary", "result_recorded",
        "owner_confirmed", "rounds",
    }  # fmt: skip
    assert mine["items"][0]["owner_confirmed"] is True
    assert mine["items"][3]["rounds"] == {"recorded": 2, "completed": 1}
    assert mine["items"][0]["rounds"] is None
    flat = repr(body).lower()
    assert "achiev" not in flat and "success" not in flat
    # Another manager's goal carries only general metadata.
    assert theirs["outcome"] is None and theirs["plan_revision"] is None
    assert theirs["derived"] == []
    assert theirs["own"] is False and theirs["title"] is None
    assert theirs["items"][0]["summary"] is None
    assert theirs["items"][0]["kind"] is None
    assert theirs["items"][0]["result_recorded"] is None
    assert theirs["items"][0]["owner_confirmed"] is None


def goal_with_outcome(*, version=2, judged=1, kind=OutcomeVerdict.NOT_OBSERVED):
    verdict_fields = (
        {"unobserved": ("stockout_days",)} if kind is OutcomeVerdict.NOT_OBSERVED else {}
    )
    return replace(
        own_goal(),
        outcome=GoalOutcomeProgress(
            criteria_version=version,
            statement="품절을 줄이고 싶어요",
            window_start=date(2026, 10, 1),
            window_end=date(2026, 10, 31),
            metrics=(
                GoalMetricView(
                    "stockout_days",
                    "품절 일수",
                    MetricRole.PRIMARY,
                    MetricDirection.DECREASE_FROM_BASELINE,
                    Decimal("4.5"),
                    "재고가 0이던 날의 수",
                ),
            ),
            latest=GoalVerdictView(kind, judged, NOW, **verdict_fields),
        ),
        plan_revision=3,
        derived=(
            GoalDerivedWork(
                str(uuid4()),
                "F06",
                "원두 마진을 점검합니다",
                GoalItemState.IN_PROGRESS,
                NOW,
                StepState.ACTIVE,
                1,
            ),
            GoalDerivedWork(str(uuid4()), "F03", "근무표를 확인합니다", GoalItemState.STOPPED, NOW),
        ),
    )


def test_the_acceptors_criteria_verdict_plan_and_derived_work_have_a_fixed_shape():
    class WithOutcome(Service):
        def list(self, identity, **kwargs):
            return GoalProgressPage((goal_with_outcome(), others_goal()), NOW)

    body = get(WithOutcome()).json()
    mine, theirs = body["goals"]
    outcome = mine["outcome"]
    assert set(outcome) == {
        "criteria_version", "statement", "window_start", "window_end", "metrics", "latest",
    }  # fmt: skip
    assert outcome["criteria_version"] == 2 and outcome["window_end"] == "2026-10-31"
    assert set(outcome["metrics"][0]) == {
        "key", "label", "role", "direction", "reference", "definition",
    }  # fmt: skip
    assert outcome["metrics"][0]["reference"] == "4.5"
    assert set(outcome["latest"]) == {
        "verdict", "criteria_version", "evaluated_at", "unobserved", "failed", "current",
    }  # fmt: skip
    # The verdict judged version 1 while the criteria are at version 2, so it is not current.
    assert outcome["latest"]["verdict"] == "not_observed"
    assert outcome["latest"]["unobserved"] == ["stockout_days"]
    assert outcome["latest"]["current"] is False
    assert mine["plan_revision"] == 3
    assert [set(work) for work in mine["derived"]] == [
        {"case_id", "feature_id", "summary", "state", "updated_at", "plan_state", "generation"}
    ] * 2
    assert mine["derived"][0]["plan_state"] == "active" and mine["derived"][0]["generation"] == 1
    assert mine["derived"][1]["plan_state"] is None and mine["derived"][1]["generation"] is None
    assert theirs["outcome"] is None and theirs["derived"] == []
    # The derived work is not counted among the accepted items.
    assert mine["counts"] == {
        "done": 1, "in_progress": 2, "awaiting_decision": 1, "stopped": 0, "failed": 0,
    }  # fmt: skip


def test_a_current_verdict_is_marked_current_and_shown_as_stored():
    class Current(Service):
        def list(self, identity, **kwargs):
            return GoalProgressPage(
                (goal_with_outcome(version=2, judged=2, kind=OutcomeVerdict.NOT_OBSERVED),), NOW
            )

    latest = get(Current()).json()["goals"][0]["outcome"]["latest"]
    assert latest["current"] is True and latest["criteria_version"] == 2


def test_a_goal_without_any_verdict_has_no_latest_block():
    class Fresh(Service):
        def list(self, identity, **kwargs):
            value = goal_with_outcome()
            return GoalProgressPage(
                (replace(value, outcome=replace(value.outcome, latest=None)),), NOW
            )

    assert get(Fresh()).json()["goals"][0]["outcome"]["latest"] is None


def test_a_page_limit_is_passed_and_bounded():
    service = Service()
    assert get(service, f"store_id={STORE}&limit=5").status_code == 200
    assert service.calls[0][1]["limit"] == 5
    for query in (f"store_id={STORE}&limit=0", f"store_id={STORE}&limit=51"):
        assert get(Service(), query).status_code == 422


@pytest.mark.parametrize(
    "query",
    ["", "store_id=not-a-uuid", f"store_id={STORE}&tenant_id={TENANT}", f"store_id={STORE}&x=1"],
)
def test_scope_must_be_one_explicit_store_and_no_injected_authority(query):
    service = Service()
    assert get(service, query).status_code == 422
    assert service.calls == []


def test_authentication_and_roles_are_checked_before_the_service():
    service = Service()
    assert get(service, resolver=False).status_code == 503
    assert get(service, role="staff").status_code == 403
    assert service.calls == []
    assert get(None).status_code == 503


@pytest.mark.parametrize(
    ("error", "status"),
    [(PermissionDenied("scope"), 403), (InvalidValue("bad"), 422)],
)
def test_domain_errors_become_fixed_codes_without_their_text(error, status):
    response = get(Service(error))
    assert response.status_code == status
    assert "scope" not in response.text and "bad" not in response.text


def test_writes_are_not_routed():
    for method in ("post", "put", "patch", "delete"):
        response = getattr(client(Service()), method)(
            f"/v1/manager/goals/progress?store_id={STORE}", headers=HEADERS
        )
        assert response.status_code == 405
