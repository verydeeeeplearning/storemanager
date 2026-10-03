"""Restore frozen preparation before the model and before private candidate commit."""

from types import SimpleNamespace

from src.infrastructure.runtime.manager_plan_consumer import ManagerPlanConsumer


def test_restart_reuses_private_candidate_after_current_source_restore():
    seen = []
    cached = []
    context = SimpleNamespace(
        identity=SimpleNamespace(run_id="run", tenant_id="tenant"),
        lease_owner="worker",
        run_version=1,
    )
    claimed = SimpleNamespace(run_id="run", lease_owner="worker", run_version=1)
    prepared = SimpleNamespace(input="actual-current-input")
    source = SimpleNamespace(restore=lambda *args: seen.append("restore") or prepared)
    result = SimpleNamespace(
        get=lambda *args: cached[0] if cached else None,
        save=lambda *args: seen.append("commit") or cached.append("candidate") or "candidate",
    )
    model = SimpleNamespace(plan=lambda value: seen.append("model") or "candidate")
    consumer = ManagerPlanConsumer(
        source=source,
        results=result,
        access_for=lambda ctx: "owner",
        intelligence_for=lambda *args: model,
    )
    first = consumer(context, claimed, SimpleNamespace(tenant_id="tenant"))
    second = consumer(context, claimed, SimpleNamespace(tenant_id="tenant"))
    assert first == second and first.event_name == "manager_plan_prepared"
    assert seen == ["restore", "model", "restore", "commit", "restore"]
