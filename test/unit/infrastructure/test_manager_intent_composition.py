"""Assembly uses the same claim/decision owners and does not activate a consumer."""

from typing import Any, cast

import pytest
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository


def test_disabled_intent_storage_does_not_touch_dependencies(monkeypatch):
    monkeypatch.delenv("MANAGER_INTENTS_ENABLED", raising=False)
    assert (
        parts.build_manager_intent_repository(processing=cast(Any, None), decisions=cast(Any, None))
        is None
    )


def test_disabled_intelligence_does_not_read_or_invent_a_run(monkeypatch):
    monkeypatch.delenv("MANAGER_INTENTS_ENABLED", raising=False)
    assert (
        parts.build_manager_intelligence(context=cast(Any, None), gateway=cast(Any, None)) is None
    )
    assert parts.build_manager_message_input_source(processing=cast(Any, None)) is None


@pytest.mark.parametrize("validator", [None, object()])
def test_enabled_intelligence_cannot_omit_current_source_validation(monkeypatch, validator):
    from src.domain.errors import InvalidValue
    from test.unit.agents.test_manager_intelligence import context, model_input

    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    with pytest.raises(InvalidValue, match="current source validator"):
        parts.build_manager_intelligence(
            context=context(model_input()), gateway=cast(Any, None), source_validator=validator
        )


def test_production_builder_preserves_current_source_guard_before_model(monkeypatch):
    from src.domain.errors import PermissionDenied
    from test.unit.agents.test_manager_intelligence import (
        Gateway,
        classification,
        context,
        model_input,
    )

    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    value = model_input()
    provider = Gateway([classification()])
    seen = []

    def validator(candidate, stage):
        seen.append((candidate.digest, stage))
        raise PermissionDenied("current private source is no longer available")

    interpreter = parts.build_manager_intelligence(
        context=context(value), gateway=provider, source_validator=validator
    )
    with pytest.raises(PermissionDenied):
        interpreter.interpret(value)
    assert seen == [(value.digest, "interpret")] and provider.calls == []


def test_input_source_uses_the_supplied_processing_owner_without_db_discovery(monkeypatch):
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_SOURCE_FRESHNESS_SECONDS", "300")
    processing = object()
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    source = parts.build_manager_message_input_source(processing=cast(Any, processing))
    assert source._processing is processing


def test_input_source_does_not_invent_a_lifetime_when_configuration_is_missing(monkeypatch):
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    monkeypatch.delenv("MANAGER_SOURCE_FRESHNESS_SECONDS", raising=False)
    with pytest.raises(RuntimeError, match="source lifetime"):
        parts.build_manager_message_input_source(processing=cast(Any, object()))


def test_intelligence_cannot_borrow_mon03_runtime_or_default_privacy(monkeypatch):
    from src.domain.errors import InvalidValue
    from test.builders import make_run_context

    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    for ctx in (make_run_context(), make_run_context(capability="mgr01")):
        with pytest.raises(InvalidValue):
            parts.build_manager_intelligence(context=ctx, gateway=cast(Any, None))


def test_opt_in_assembly_keeps_supplied_owners_without_running_worker(monkeypatch):
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    processing, decisions = object(), object()
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    value = parts.build_manager_intent_repository(
        processing=cast(Any, processing), decisions=cast(Any, decisions)
    )
    assert isinstance(value, PostgresManagerIntentRepository)
    assert value._processing is processing and value._decisions is decisions


def test_disabled_acceptance_does_not_create_any_storage_or_read_environment(monkeypatch):
    monkeypatch.delenv("MANAGER_INTENTS_ENABLED", raising=False)
    assert (
        parts.build_manager_intent_acceptance_repository(
            intents=cast(Any, None), cases=cast(Any, None)
        )
        is None
    )


def test_enabled_acceptance_requires_separate_operational_retention(monkeypatch):
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    monkeypatch.delenv("MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", raising=False)
    monkeypatch.delenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", raising=False)
    with pytest.raises(RuntimeError, match="operational retention"):
        parts.build_manager_intent_acceptance_repository(
            intents=cast(Any, None), cases=cast(Any, None)
        )


def test_acceptance_uses_supplied_owners_and_explicit_bounded_retention(monkeypatch):
    from src.infrastructure.persistence.manager_intent_acceptance_repository import (
        PostgresManagerIntentAcceptanceRepository,
    )

    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "retention:synthetic-work")
    monkeypatch.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "86400")
    intents = type("IntentOwners", (), {"_decisions": object()})()
    cases = object()
    sources = object()
    result = parts.build_manager_intent_acceptance_repository(
        intents=cast(Any, intents), cases=cast(Any, cases), manager_sources=cast(Any, sources)
    )
    assert isinstance(result, PostgresManagerIntentAcceptanceRepository)
    assert result._intents is intents and result._cases is cases
    assert result._retention_seconds == 86400
    assert result._manager_sources is sources


def test_message_continuation_assembly_uses_explicit_reference_and_work_owners(monkeypatch):
    inputs, producer, references, preparer = object(), object(), object(), object()
    monkeypatch.delenv("MANAGER_INTENTS_ENABLED", raising=False)
    assert (
        parts.build_manager_message_run_handoff(
            inputs=inputs, producer=producer, references=references, preparer=preparer
        )
        is None
    )
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    result = parts.build_manager_message_run_handoff(
        inputs=inputs, producer=producer, references=references, preparer=preparer
    )
    assert result._inputs is inputs and result._producer is producer
    assert result._references is references and result._preparer is preparer


def test_message_settlement_and_worker_keep_supplied_owners_without_db_discovery(monkeypatch):
    from types import SimpleNamespace

    processing, references, producer = object(), object(), object()
    preparer = SimpleNamespace(_work=object())
    handoff = SimpleNamespace(
        _preparer=preparer,
        _references=references,
        _producer=producer,
        _inputs=SimpleNamespace(_processing=processing),
    )
    results = SimpleNamespace(
        _source=SimpleNamespace(_preparer=preparer, _producer=producer, _references=references)
    )
    publication = SimpleNamespace(
        _results=results, _intents=SimpleNamespace(_processing=processing)
    )
    monkeypatch.delenv("MANAGER_INTENTS_ENABLED", raising=False)
    assert (
        parts.build_manager_message_settlement(
            handoff=handoff, results=results, publication=publication, max_attempts=3
        )
        is None
    )
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    value = parts.build_manager_message_settlement(
        handoff=handoff, results=results, publication=publication, max_attempts=3
    )
    worker = parts.build_process_manager_message(
        store=processing,
        processing=processing,
        handoff=handoff,
        settlement=value,
        lease_seconds=30,
        max_attempts=3,
    )
    assert value._handoff is handoff and value._results is results
    assert value._publication is publication and worker._settlement is value
    # Unsupported and clarification items are resolved over the same work evidence owner.
    assert value._item_results._work is preparer._work


def test_message_settlement_rejects_a_different_result_reference_resolver(monkeypatch):
    from types import SimpleNamespace

    from src.domain.errors import InvalidValue

    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    processing, references, producer = object(), object(), object()
    preparer = SimpleNamespace(_work=object())
    handoff = SimpleNamespace(
        _preparer=preparer,
        _references=references,
        _producer=producer,
        _inputs=SimpleNamespace(_processing=processing),
    )
    results = SimpleNamespace(
        _source=SimpleNamespace(_preparer=preparer, _producer=producer, _references=object())
    )
    publication = SimpleNamespace(
        _results=results, _intents=SimpleNamespace(_processing=processing)
    )
    with pytest.raises(InvalidValue, match="same canonical source owners"):
        parts.build_manager_message_settlement(
            handoff=handoff, results=results, publication=publication, max_attempts=3
        )
