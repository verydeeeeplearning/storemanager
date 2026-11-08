"""A Native dossier execution identifies its real job and its frozen parent."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agent_execution.authority import FrozenExecution


def record(**overrides):
    values = dict(
        run_id=str(uuid4()),
        tenant_id=str(uuid4()),
        store_id=str(uuid4()),
        actor_id=str(uuid4()),
        graph="dossier",
        run_version=1,
        source_ref="deep-agent-job:canonical",
        input_expires_at=datetime.now(UTC) + timedelta(minutes=5),
        input_sha256="a" * 64,
        context_run_id=str(uuid4()),
        context_run_version=0,
    )
    return FrozenExecution(**(values | overrides))


def test_real_job_and_parent_are_independently_pinned_and_round_trip():
    frozen = record()
    assert frozen.run_id != frozen.context_run_id
    assert FrozenExecution.parse(frozen.wire()) == frozen


@pytest.mark.security
@pytest.mark.parametrize(
    "changes",
    [
        {"graph": "manager"},
        {"context_run_id": None},
        {"context_run_version": None},
        {"context_run_version": -1},
    ],
)
def test_parent_alias_cannot_relabel_a_manager_or_lose_its_generation(changes):
    with pytest.raises(InvalidValue):
        record(**changes)
