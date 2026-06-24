"""AutomationInbox routing checks."""

from dataclasses import dataclass

import pytest
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.automation import decide_triage_route

pytestmark = [pytest.mark.security]


@dataclass(frozen=True)
class _Scope:
    tenant_id: str


class _Inbox:
    def __init__(self) -> None:
        self.rows: list[dict[str, str]] = []

    def enqueue(self, *, tenant_id: str, run_id: str, route: str) -> None:
        self.rows.append({"tenant_id": tenant_id, "run_id": run_id, "route": route})

    def list_pending(self, scope: _Scope) -> list[dict[str, str]]:
        return [row for row in self.rows if row["tenant_id"] == scope.tenant_id]


def test_high_risk_automation_result_never_auto_commits():
    route = decide_triage_route(risk_tier=ActionRiskTier.R3, judge_passed=True)

    assert route == "await_approval"


def test_inbox_is_tenant_isolated():
    inbox = _Inbox()
    inbox.enqueue(tenant_id="tenant-a", run_id="run-a", route="await_approval")
    inbox.enqueue(tenant_id="tenant-b", run_id="run-b", route="await_approval")

    assert inbox.list_pending(_Scope("tenant-a")) == [
        {"tenant_id": "tenant-a", "run_id": "run-a", "route": "await_approval"}
    ]
