from datetime import UTC, date, datetime
from uuid import uuid4

from src.application.use_cases.notify_deadline import DeadlineAlert
from src.domain.entities.source_event_receipt import GRANT_DEADLINE_SOURCE, source_payload_hash
from src.infrastructure.persistence.manager_agent_deadline_sources import (
    PostgresManagerAgentDeadlineSources,
    deadline_receipt_payload,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)

NOW = datetime(2026, 10, 9, 3, tzinfo=UTC)


class Cursor:
    def __init__(self, *, existing=False, states=(), catalog=None):
        self.calls, self.existing, self.states = [], existing, states
        self.catalog = catalog
        self.row = None

    def execute(self, sql, args=None):
        self.calls.append((sql, args))
        if sql.startswith("SELECT clock_timestamp"):
            self.row = {"now": NOW}
        elif sql.startswith("INSERT INTO agent_manager_deadline_sources"):
            self.row = None if self.existing else {"source_id": args[1]}
        elif "FROM grants_catalog" in sql:
            self.row = self.catalog

    def fetchone(self):
        return self.row

    def fetchall(self):
        from src.infrastructure.api.grants import _version

        return [
            {"state": state, "opportunity_version": _version(self.catalog or {})}
            for state in self.states
        ]


def test_deadline_receipt_uses_same_alert_key_without_fake_actor_conversation_or_review():
    tenant, store, grant = (str(uuid4()) for _ in range(3))
    alert = DeadlineAlert(
        store, grant, "실제 공고", date(2026, 10, 16), 7, date(2026, 10, 9), "unknown"
    )
    service = PostgresManagerAgentDeadlineSources(
        retention_policy_ref="retention:deadline-v1", retention_seconds=14 * 86400
    )
    cursor = Cursor()
    source_id = service.publish_in_transaction(cursor, tenant, alert)
    insert = next(
        args
        for sql, args in cursor.calls
        if sql.startswith("INSERT INTO agent_source_event_receipts")
    )
    assert insert[3:7] == (
        GRANT_DEADLINE_SOURCE,
        source_id,
        alert.alert_date,
        "grant-deadline-sweep",
    )
    payload = deadline_receipt_payload(
        {
            "grant_id": grant,
            "alert_date": alert.alert_date,
            "deadline": alert.apply_end,
            "days_left": 7,
            "eligibility": "unknown",
        }
    )
    assert insert[7] == source_payload_hash(payload)
    replay = Cursor(existing=True)
    assert service.publish_in_transaction(replay, tenant, alert) == source_id
    assert not any("INSERT INTO agent_source_event_receipts" in sql for sql, _ in replay.calls)
    assert not any("conversation" in sql or "accepted_intent" in sql for sql, _ in cursor.calls)


def test_readiness_requires_exact_grant_store_and_retained_unambiguous_state():
    for states, expected in [
        ((), "unknown"),
        (("draft_ready",), "draft_ready"),
        (("draft_ready", "facts_needed"), "unknown"),
    ]:
        cursor = Cursor(states=states, catalog={"id": "grant", "title": "공고 원문"})
        assert (
            PostgresManagerAgentOperationalSources._grant_readiness(
                cursor, "tenant", "store", "grant"
            )
            == expected
        )
        sql, args = cursor.calls[-1]
        assert args == ("tenant", "store", "grant")
        assert "retention_until>clock_timestamp()" in sql
    cursor = Cursor(states=("ready_for_user_submission",))
    assert (
        PostgresManagerAgentOperationalSources._grant_readiness(cursor, "tenant", "store", None)
        == "unknown"
    )
    assert cursor.calls == []


def test_missing_current_grant_never_reuses_a_previously_ready_dossier_label():
    cursor = Cursor(states=("ready_for_user_submission",), catalog=None)
    assert (
        PostgresManagerAgentOperationalSources._grant_readiness(cursor, "tenant", "store", "grant")
        == "unknown"
    )
