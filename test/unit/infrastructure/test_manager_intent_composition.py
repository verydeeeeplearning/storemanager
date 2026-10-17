"""The manager input source uses the supplied processing owner and never invents a lifetime."""

from typing import Any, cast

import pytest
from src.infrastructure.composition import parts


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
