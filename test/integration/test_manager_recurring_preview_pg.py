"""Actual private intake/tick/PG/default GET for a finite recurring review, no activation."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import ForeignKeyViolation
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.korea_time import KST
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.manager_interpretation_repository import (
    PostgresManagerInterpretationRepository,
)

from test.integration import test_manager_message_processing_pg as processing_test
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_recovery_pg import _open_review_api
from test.integration.test_manager_message_tick_e2e_pg import (
    FixedModelGateway,
    _count,
    _receipt,
    _tick_until_completed,
)
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture(autouse=True)
def explicit_recurring_message(monkeypatch):
    # Change only the initial synthetic message, before the real append owner
    # publishes it. The exact same finite terms go to the controlled model.
    original = processing_test.append_text

    def append_declared(value, **kwargs):
        now = value["admin"].execute("SELECT clock_timestamp() now").fetchone()["now"]
        terms = dict(
            starts_at=now.isoformat(),
            ends_at=(now + timedelta(days=7)).isoformat(),
            recurrence_seconds=86400,
            restart_mode="latest_only",
        )
        value["recurring_terms"] = terms
        body = (
            f"{terms['starts_at']}부터 {terms['ends_at']}까지 "
            "24시간마다 메뉴 원가를 확인해 주세요. "
            "재시작 시 놓친 확인은 최신 회차 하나로 합쳐 주세요."
        )
        return original(value, body=body, **kwargs)

    monkeypatch.setattr(processing_test, "append_text", append_declared)


def begin(env, start_worker, *, dated=True):
    terms = env["recurring_terms"]
    starts = datetime.fromisoformat(terms["starts_at"])
    item = dict(
        kind="responsibility",
        workload="margin",
        work_summary="등록한 기간과 주기로 메뉴 원가를 확인합니다.",
        target_tokens=["$store"],
        ambiguity_codes=[],
        due_at=None,
        business_date=starts.astimezone(KST).date().isoformat() if dated else None,
        schedule=terms,
    )
    return start_worker(FixedModelGateway(extra_items=(item,), with_task=False))


def effects_are_empty(env):
    for table in ("manager_cases", "agent_responsibilities", "outbox", "approval_requests"):
        assert _count(env, table) == 0


def test_actual_intake_tick_creates_one_exact_v3_recurring_review_and_replays(env, start_worker):
    runner, gateway = begin(env, start_worker)
    report = _tick_until_completed(env, runner, attempts=4)
    assert _receipt(env)["status"] == "completed", (report, gateway.stages)
    [row] = (
        env["admin"].execute("SELECT payload,preview_hash FROM agent_intent_revisions").fetchall()
    )
    payload = row["payload"]["payload"]
    assert payload["kind"] == "responsibility" and payload["schema_version"] == 3
    assert payload["schedule"] == env["recurring_terms"]
    assert gateway.stages == ["interpret", "plan"]
    effects_are_empty(env)
    before = _receipt(env)
    runner()
    assert _receipt(env) == before and gateway.stages == ["interpret", "plan"]
    assert env["admin"].execute(
        "SELECT payload,preview_hash FROM agent_intent_revisions"
    ).fetchall() == [row]


def test_default_cold_get_shows_the_original_finite_period_cadence_and_restart_terms(
    env, start_worker, monkeypatch
):
    runner, _ = begin(env, start_worker)
    _tick_until_completed(env, runner, attempts=4)
    assert _receipt(env)["status"] == "completed"
    _open_review_api(monkeypatch)
    access = env["access"]
    owner = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    client = TestClient(create_app(product_identity_resolver=lambda _token: owner))
    response = client.get(
        "/v1/manager/intents",
        params={"message_id": env["message"].message_id},
        headers={"Authorization": "Bearer owner"},
    )
    assert response.status_code == 200, response.text
    [item] = response.json()["items"]
    assert item["kind"] == "responsibility"
    actual, declared = item["schedule"], env["recurring_terms"]
    assert datetime.fromisoformat(actual["starts_at"]) == datetime.fromisoformat(
        declared["starts_at"]
    )
    assert datetime.fromisoformat(actual["ends_at"]) == datetime.fromisoformat(declared["ends_at"])
    assert actual["recurrence_seconds"] == declared["recurrence_seconds"]
    assert actual["restart_mode"] == declared["restart_mode"]
    assert (
        client.get(
            "/v1/manager/intents",
            params={"message_id": env["message"].message_id},
            headers={"Authorization": "Bearer owner"},
        ).json()
        == response.json()
    )
    effects_are_empty(env)


def test_real_live_source_pg_guard_refuses_a_raw_under_minimum_cadence(
    env, start_worker, monkeypatch
):
    from src.infrastructure.persistence import (
        manager_interpretation_repository as repository_module,
    )

    original_payload, original_save = (
        repository_module._payload,
        PostgresManagerInterpretationRepository.save,
    )
    captured = []

    def malformed_payload(snapshot):
        raw = original_payload(snapshot)
        raw["items"][0]["schedule"]["recurrence_seconds"] = 299
        return raw

    def observe_save(self, *args, **kwargs):
        try:
            return original_save(self, *args, **kwargs)
        except ForeignKeyViolation as exc:
            captured.append(str(exc))
            raise

    monkeypatch.setattr(repository_module, "_payload", malformed_payload)
    monkeypatch.setattr(PostgresManagerInterpretationRepository, "save", observe_save)
    runner, _ = begin(env, start_worker)
    runner()
    assert captured and "bounded typed fields" in captured[0]
    assert _count(env, "agent_message_interpretations") == 0
    assert _count(env, "agent_intent_drafts") == 0
    effects_are_empty(env)


def test_forward_migration_replay_preserves_the_actual_published_private_review(env, start_worker):
    from pathlib import Path

    runner, gateway = begin(env, start_worker)
    _tick_until_completed(env, runner, attempts=4)
    assert _receipt(env)["status"] == "completed"
    tables = (
        "agent_message_interpretations",
        "agent_manager_work_evidence",
        "agent_intent_drafts",
        "agent_intent_revisions",
        "agent_intent_publications",
        "agent_intent_publication_items",
        "agent_conversation_messages",
        "agent_message_processing",
    )

    def rows():
        from psycopg import sql

        return {
            table: env["admin"]
            .execute(sql.SQL("SELECT to_jsonb(r) AS value FROM {} r").format(sql.Identifier(table)))
            .fetchall()
            for table in tables
        }

    before = rows()
    migration = Path(__file__).resolve().parents[2] / (
        "src/infrastructure/persistence/migrations/0169_manager_recurring_review.sql"
    )
    for _ in range(2):
        env["admin"].execute(migration.read_text(encoding="utf-8"))
        assert rows() == before
    assert gateway.stages == ["interpret", "plan"]
    effects_are_empty(env)
