"""Restart uses the saved typed classification; no accepted work is fabricated."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.runtime.manager_interpretation_consumer import ManagerInterpretationConsumer
from test.unit.runtime.test_manager_tick_selector import setup


def test_restart_restores_current_input_and_reuses_committed_classification():
    ctx, claimed, scope = setup()
    ctx = replace(ctx, lease_owner="worker", run_version=1)
    calls = []
    value = object()
    access = object()
    snapshot = SimpleNamespace(reference="manager-interpretation:source:1")
    saved = []
    producer = SimpleNamespace(
        restore_interpretation=lambda *args: calls.append("restore") or value
    )
    intelligence = SimpleNamespace(interpret=lambda arg: calls.append("model") or ("typed-item",))
    repository = SimpleNamespace(
        get=lambda *args: calls.append("load") or (saved[0] if saved else None),
        save=lambda *args: calls.append("commit") or saved.append(snapshot) or snapshot,
    )
    consumer = ManagerInterpretationConsumer(
        producer=producer,
        access_for=lambda context: access,
        intelligence_for=lambda context, source, current: intelligence,
        interpretations=repository,
    )
    first = consumer(ctx, claimed, scope)
    second = consumer(ctx, claimed, scope)
    assert first == second
    assert first.done and first.event_name == "manager_interpreted"
    assert first.payload_ref == snapshot.reference
    assert calls == ["restore", "load", "model", "commit", "restore", "load"]


def test_committed_interpretation_prepares_each_item_with_the_supplied_evidence_owner():
    ctx, claimed, scope = setup()
    ctx = replace(ctx, lease_owner="worker", run_version=1)
    source, access = object(), object()
    snapshot = SimpleNamespace(reference="manager-interpretation:source:1", items=("one", "two"))
    seen = []
    consumer = ManagerInterpretationConsumer(
        producer=SimpleNamespace(restore_interpretation=lambda *args: source),
        access_for=lambda context: access,
        intelligence_for=lambda *args: (_ for _ in ()).throw(AssertionError("cached model")),
        interpretations=SimpleNamespace(get=lambda *args: snapshot),
        work_evidence=SimpleNamespace(prepare=lambda *args, **kwargs: seen.append((args, kwargs))),
    )
    assert consumer(ctx, claimed, scope).event_name == "manager_interpreted"
    assert seen == [
        ((source, ctx, access), {"item_index": 0}),
        ((source, ctx, access), {"item_index": 1}),
    ]


@pytest.mark.security
def test_consumer_rejects_claim_or_scope_mismatch_before_private_source():
    ctx, claimed, scope = setup()
    ctx = replace(ctx, lease_owner="worker", run_version=1)
    consumer = ManagerInterpretationConsumer(
        producer=SimpleNamespace(
            restore_interpretation=lambda *args: (_ for _ in ()).throw(AssertionError())
        ),
        access_for=lambda context: (_ for _ in ()).throw(AssertionError()),
        intelligence_for=None,
        interpretations=None,
    )
    for bad_claim, bad_scope in (
        (SimpleNamespace(run_id=claimed.run_id, lease_owner="other", run_version=1), scope),
        (SimpleNamespace(run_id=claimed.run_id, lease_owner="worker", run_version=2), scope),
        (claimed, SimpleNamespace(tenant_id="other")),
    ):
        with pytest.raises(InvalidValue, match="claim"):
            consumer(ctx, bad_claim, bad_scope)
