from types import SimpleNamespace

from src.infrastructure.composition.remote_agent_projection import ManagerAnswerProjection

from test.builders import make_run_context
from test.unit.agents.test_execution_authority import setup as setup


def test_partial_publication_retries_only_settlement_and_keeps_existing_answer(setup):
    record = setup[2]
    context = make_run_context(
        tenant_id=record.tenant_id,
        store_id=record.store_id,
        actor_id=record.actor_id,
        run_id=record.run_id,
        run_version=record.run_version,
    )
    answers, receipts, checks = [], {}, []

    def publish(ctx, answer, call_id):
        answers.append(answer)

    def finish(ctx, result, key):
        receipts[key] = "synthetic-receipt:" + key
        return receipts[key]

    messages = SimpleNamespace(
        assert_run_lease=lambda ctx: checks.append("lease"),
        published_answer=lambda ctx: answers[-1] if answers else None,
        publish_answer=publish,
    )
    owner = ManagerAnswerProjection(
        context_for=lambda rec: context,
        messages=messages,
        assert_current=lambda ctx: checks.append("source"),
        lookup=lambda rec, key: receipts.get(key),
        finish=finish,
    )
    result = {
        "native_status": "success",
        "messages": [{"type": "ai", "content": "synthetic answer"}],
    }
    owner.apply(record, result, "key")
    owner.apply(record, result, "key")
    assert answers == ["synthetic answer"] and owner.receipt(record, "key")
    assert checks


def test_failure_never_publishes_a_success_answer(setup):
    record = setup[2]
    ctx = make_run_context(
        tenant_id=record.tenant_id,
        store_id=record.store_id,
        actor_id=record.actor_id,
        run_id=record.run_id,
        run_version=record.run_version,
    )

    def unexpected(*args):
        raise AssertionError("failed native run must not publish")

    owner = ManagerAnswerProjection(
        context_for=lambda rec: ctx,
        messages=SimpleNamespace(publish_answer=unexpected),
        assert_current=lambda ctx: None,
        lookup=lambda rec, key: None,
        finish=lambda ctx, result, key: "failure:" + key,
    )
    assert owner.apply(record, {"native_status": "error"}, "key") == "failure:key"
