from datetime import datetime

from src.application.notify_boundary import PolicyBoundNotifyPort
from src.application.use_cases.collect_scheduling_input import SchedulingInput
from src.application.use_cases.confirm_schedule import confirm_schedule
from src.application.use_cases.generate_schedule import generate_schedule
from src.application.use_cases.notify_missing import notify_missing
from src.domain.entities.shift import Availability, StaffingDemand, StaffProfile, TimeWindow
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.drivers.notify import InAppNotifyDriver
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry

from test.builders import make_identity, make_policy
from test.fakes import FakeActor, FakeTenantScope, InMemoryStateRepository


class _Outbox:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def enqueue(self, **kwargs: object) -> str:
        self.calls.append(kwargs)
        return f"outbox:{len(self.calls)}"


def _boundary(*, tier: ActionRiskTier, sent: list) -> tuple[PolicyBoundNotifyPort, _Outbox]:
    outbox = _Outbox()
    tool_name = "notify_in_app" if tier is ActionRiskTier.R2 else "notify_send"
    return (
        PolicyBoundNotifyPort(
            inner=InAppNotifyDriver(deliver=lambda t, m, c: sent.append((t, m, c))),
            tool_policy=StaticToolPolicyGateway(),
            tool_registry=StaticToolRegistry(),
            policy=make_policy(tenant_id="t1", allowed_tools={tool_name: tier.value}),
            identity=make_identity(tenant_id="t1"),
            outbox=outbox,
            scope=FakeTenantScope("t1"),
            channel_risk_tiers={"app": tier, "magiclink": tier},
        ),
        outbox,
    )


def _valid_draft():
    window = TimeWindow(
        start_at=datetime(2026, 6, 15, 9, 0),
        end_at=datetime(2026, 6, 15, 18, 0),
    )
    return generate_schedule(
        scheduling_input=SchedulingInput(
            availabilities=(Availability("a", (window,)),),
            demands=(StaffingDemand(window, required_headcount=1),),
        ),
        profiles={"a": StaffProfile("a")},
    )


def test_r3_notify_is_enqueued_not_delivered():
    sent: list = []
    notifier, outbox = _boundary(tier=ActionRiskTier.R3, sent=sent)

    result = notifier.send({"id": "staff-1"}, {"type": "schedule_confirmed"}, "app")

    assert result.status == "queued"
    assert sent == []
    assert outbox.calls[0]["job_type"] == "notify_send"


def test_r2_notify_executes_sync_and_records_result():
    sent: list = []
    notifier, outbox = _boundary(tier=ActionRiskTier.R2, sent=sent)

    result = notifier.send({"id": "staff-1"}, {"type": "manual_missing"}, "app")

    assert result.status == "delivered"
    assert sent
    assert outbox.calls == []
    assert any(a["event"] == "record_result" for a in notifier.tool_policy.audit)


def test_confirm_schedule_can_queue_notify_boundary_without_direct_delivery():
    sent: list = []
    notifier, outbox = _boundary(tier=ActionRiskTier.R3, sent=sent)
    repo = InMemoryStateRepository()
    scope = FakeTenantScope("t1")

    result = confirm_schedule(
        actor=FakeActor(id="mgr", role="store_mgr", tenant_id="t1"),
        draft=_valid_draft(),
        repo=repo,
        scope=scope,
        notifier=notifier,
        link="https://ml/sched",
        store_id="store-1",
    )

    assert result.notified[0].status == "queued"
    assert sent == []
    assert len(outbox.calls) == 1


def test_notify_missing_uses_same_boundary_for_each_target():
    sent: list = []
    notifier, outbox = _boundary(tier=ActionRiskTier.R3, sent=sent)

    results = notify_missing(
        store_id="store-1",
        manual_id="manual-1",
        staff_target={"id": "staff"},
        admin_target={"id": "admin"},
        notifier=notifier,
        link="https://ml/manual",
    )

    assert [r.status for r in results] == ["queued", "queued"]
    assert sent == []
    assert len(outbox.calls) == 2
