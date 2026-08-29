from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory

pytestmark = [pytest.mark.security]


class _NoDatabase:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self):
        self.calls += 1
        raise AssertionError("unknown capability reached the database")


def test_unknown_live_run_fails_before_database_policy_or_provider():
    connect = _NoDatabase()
    factory = PostgresAgentRunFactory(connect, policy_provider=object())

    with pytest.raises(InvalidValue, match="no fallback"):
        factory.create(
            tenant_id="tenant-a",
            store_id="store-a",
            actor_id="owner-a",
            actor_role="owner",
            session_id="session-a",
            capability="unknown",
            idempotency_key="unknown:1",
            salt_version="salt-v1",
        )

    assert connect.calls == 0


def test_unknown_shadow_run_fails_before_database():
    connect = _NoDatabase()
    factory = PostgresAgentRunFactory(connect, policy_provider=object())

    with pytest.raises(InvalidValue, match="no fallback"):
        factory.create_shadow_candidate(
            tenant_id="tenant-a",
            store_id="store-a",
            capability="unknown",
            candidate_version="candidate-v1",
            idempotency_key="unknown:shadow:1",
            job_id="job-1",
            worker_id="worker-1",
            deadline_at=datetime.now(UTC) + timedelta(minutes=5),
        )

    assert connect.calls == 0
