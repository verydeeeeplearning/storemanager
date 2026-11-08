from datetime import UTC, datetime

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agent_execution.authority import payload_digest
from src.infrastructure.agents.manager_agent import (
    manager_agent_initial_input as prepare_manager_execution_input,
)


def test_prepared_input_is_stable_across_reloads_and_keeps_existing_files():
    initial = {
        "messages": [{"role": "user", "content": "synthetic"}],
        "files": {"/note.txt": {"content": "existing", "modified_at": "original"}},
    }
    pinned = datetime(2026, 11, 3, 10, tzinfo=UTC)
    first = prepare_manager_execution_input(initial, prepared_at=pinned)
    second = prepare_manager_execution_input(initial, prepared_at=pinned)
    assert payload_digest(first) == payload_digest(second)
    assert first["messages"] == initial["messages"]
    assert first["files"]["/note.txt"] == initial["files"]["/note.txt"]
    for path, value in first["files"].items():
        if path.startswith("/skills/manager/"):
            assert value["created_at"] == value["modified_at"] == pinned.isoformat()
    assert list(initial["files"]) == ["/note.txt"]


def test_prepared_input_requires_the_source_owners_aware_time():
    with pytest.raises(InvalidValue):
        prepare_manager_execution_input({}, prepared_at=datetime(2026, 11, 3, 10))
