"""Q03 Phase 2 actual app-role clock/rollback contracts. Authoring only by child.

No fixture disables triggers or rewrites immutable timestamps/DTOs. The parent
alone executes this file; natural DB deadlines and real queued locks are used.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from time import monotonic, sleep

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus
from src.domain.errors import IllegalTransition, PermissionDenied
from src.infrastructure.persistence import manager_intent_repository as publication_module
from src.infrastructure.persistence.manager_message_input import PostgresManagerMessageInputSource
from src.infrastructure.persistence.manager_message_item_results import (
    PostgresManagerMessageItemResults,
)
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)
from src.infrastructure.persistence.manager_plan_publication import PostgresManagerPlanPublication
from src.infrastructure.persistence.manager_work_evidence import PostgresManagerWorkEvidence
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_manager_intent_families_pg import (
    candidate,
    correction,
)
from test.integration.test_manager_intent_families_pg import (
    decision_env as decision_env,
)
from test.integration.test_manager_intent_families_pg import (
    event_env as event_env,
)
from test.integration.test_manager_intent_families_pg import (
    families as families,
)
from test.integration.test_manager_intent_families_pg import (
    interpretation as interpretation,
)
from test.integration.test_manager_interpretation_checkpoint_pg import checkpoint as checkpoint
from test.integration.test_manager_message_processing_pg import (
    claim,
    database_now,
    result,
)
from test.integration.test_manager_message_processing_pg import (
    env as env,
)
from test.integration.test_manager_message_processing_pg import (
    short_retention_env as short_retention_env,
)
from test.integration.test_manager_plan_publication_pg import publication as publication
from test.integration.test_manager_plan_source_pg import plan_source as plan_source

pytestmark = pytest.mark.integration


def wait_until(cur, deadline):
    row = cur.execute("SELECT clock_timestamp() AS now").fetchone()
    current = row["now"] if isinstance(row, dict) else row[0]
    cur.execute("SELECT pg_sleep(%s)", (max(0, (deadline - current).total_seconds()) + 0.05,))


def receipt_row(value):
    return (
        value["admin"]
        .execute(
            "SELECT * FROM agent_message_processing WHERE message_id=%s",
            (value["message"].message_id,),
        )
        .fetchone()
    )


def private_counts(value):
    tables = (
        "agent_conversation_contents",
        "agent_conversation_messages",
        "agent_intent_drafts",
        "agent_intent_revisions",
        "agent_action_decisions",
        "agent_manager_events",
        "agent_intent_publications",
        "agent_intent_publication_items",
        "agent_manager_message_item_results",
        "agent_intent_family_candidates",
        "manager_cases",
        "outbox",
    )
    return {
        table: value["admin"].execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        for table in tables
    }


@pytest.mark.parametrize("skew", [-900, 900])
def test_actual_typed_completion_preserves_original_content_and_result_timestamps(env, skew):
    claimed = claim(env)
    answer = result(env)
    before = database_now(env)
    done = env["processing"].complete(
        env["message"].message_id,
        env["access"],
        answer,
        owner="worker-one",
        expected_generation=claimed.claim_generation,
        now=before + timedelta(seconds=skew),
    )
    after = database_now(env)
    row = (
        env["admin"]
        .execute(
            "SELECT m.created_at AS message_at,c.created_at AS prepared_at,c.content_sha256 "
            "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "USING(tenant_id,content_id) WHERE m.message_id=%s",
            (answer.message_id,),
        )
        .fetchone()
    )
    assert done.status is MessageProcessingStatus.COMPLETED
    assert row["message_at"] == answer.created_at
    assert row["prepared_at"] == answer.content.prepared_at
    assert row["content_sha256"] == answer.content.content_sha256
    updated = (
        env["admin"]
        .execute(
            "SELECT updated_at FROM agent_conversations WHERE conversation_id=%s",
            (answer.conversation_id,),
        )
        .fetchone()["updated_at"]
    )
    assert before <= updated <= after


@pytest.mark.parametrize("boundary", ["lease", "retention"])
def test_actual_completion_final_write_wait_rolls_back_answer_and_receipt(
    request, monkeypatch, boundary
):
    value = request.getfixturevalue("short_retention_env" if boundary == "retention" else "env")
    claimed = claim(value, lease_seconds=1 if boundary == "lease" else 30)
    answer = result(value)
    deadline = claimed.lease_until if boundary == "lease" else value["conversation"].expires_at
    before = private_counts(value)
    original = value["processing"]._persist_processing

    def delayed_commit(cur, completed):
        stored = original(cur, completed)
        assert stored.status is MessageProcessingStatus.COMPLETED
        wait_until(cur, deadline)
        return stored

    monkeypatch.setattr(value["processing"], "_persist_processing", delayed_commit)
    with pytest.raises(IllegalTransition if boundary == "lease" else PermissionDenied):
        value["processing"].complete(
            value["message"].message_id,
            value["access"],
            answer,
            owner="worker-one",
            expected_generation=claimed.claim_generation,
            now=database_now(value),
        )
    assert private_counts(value) == before
    assert receipt_row(value)["status"] == "processing"
    assert receipt_row(value)["claim_generation"] == claimed.claim_generation


@pytest.mark.parametrize("skew", [-900, 900])
def test_actual_new_text_uses_db_time_after_current_source_hook(publication, monkeypatch, skew):
    value, prepared, context, _, results, intents = publication
    original = intents._publish
    observed = []
    captured = []

    def publish(*args, **kwargs):
        guard = kwargs["before_publish"]

        def before(cur):
            guard(cur)
            cur.execute("SELECT pg_sleep(0.03)")
            cur.execute("SELECT clock_timestamp() AS now")
            observed.append(cur.fetchone()["now"])

        kwargs["before_publish"] = before
        captured.append((args, dict(kwargs)))
        return original(*args, **kwargs)

    monkeypatch.setattr(intents, "_publish", publish)
    body = "DB에서 현재 자료를 확인한 검토 계획입니다."
    drafts = PostgresManagerPlanPublication(results, intents).publish_text(
        (context,), value["access"], body, now=database_now(value) + timedelta(seconds=skew)
    )
    assert drafts == (prepared.draft,)
    answer = (
        value["admin"]
        .execute(
            "SELECT m.created_at AS message_at,c.created_at AS prepared_at,c.body "
            "FROM agent_conversation_messages m JOIN agent_conversation_contents c "
            "USING(tenant_id,content_id) WHERE m.role='assistant'"
        )
        .fetchone()
    )
    assert observed[0] <= answer["message_at"] <= database_now(value)
    assert answer["message_at"] == answer["prepared_at"] and answer["body"] == body
    before_counts = private_counts(value)
    args, kwargs = captured[0]
    kwargs["before_publish"] = lambda cur: pytest.fail("terminal replay ran live producer hook")
    kwargs["now"] = database_now(value) + timedelta(days=2)
    assert original(*args, **kwargs) == drafts
    assert private_counts(value) == before_counts


def test_actual_published_replay_keeps_current_membership_fence(publication, monkeypatch):
    value, _, context, _, results, intents = publication
    original = intents._publish
    captured = []

    def capture(*args, **kwargs):
        captured.append((args, dict(kwargs)))
        return original(*args, **kwargs)

    monkeypatch.setattr(intents, "_publish", capture)
    PostgresManagerPlanPublication(results, intents).publish_text(
        (context,), value["access"], "검토할 계획입니다.", now=database_now(value)
    )
    before = private_counts(value)
    value["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (value["access"].actor_id,),
    )
    args, kwargs = captured[0]
    with pytest.raises(PermissionDenied):
        original(*args, **kwargs)
    assert private_counts(value) == before


@pytest.fixture
def short_publication(request, monkeypatch):
    # Choose a supported short lease when the canonical fixture first claims.
    # No existing live lease is shortened or timestamp rewritten afterward.
    original = PostgresManagerMessageProcessingRepository.claim

    def short_claim(self, *args, **kwargs):
        return original(self, *args, **{**kwargs, "lease_seconds": 3})

    if request.param == "lease":
        monkeypatch.setattr(PostgresManagerMessageProcessingRepository, "claim", short_claim)
    else:
        original_init = PostgresManagerMessageInputSource.__init__

        def short_input(self, processing, *, input_ttl_seconds):
            original_init(self, processing, input_ttl_seconds=3)

        monkeypatch.setattr(PostgresManagerMessageInputSource, "__init__", short_input)
    return request.getfixturevalue("publication")


@pytest.mark.parametrize("short_publication", ["lease", "source"], indirect=True)
def test_actual_plan_run_lock_wait_rechecks_processing_lease_and_source(
    short_publication, admin_conn_factory
):
    value, prepared, context, _, results, _ = short_publication
    deadline = min(receipt_row(value)["lease_until"], prepared.input.expires_at)
    assert database_now(value) < deadline
    connected = Event()
    pid = []
    app = value["app"]

    def worker_app():
        connection = app()
        backend, role, superuser, bypass = connection.execute(
            "SELECT pg_backend_pid(),current_user,rolsuper,rolbypassrls "
            "FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        assert role == "app" and not superuser and not bypass
        connection.commit()
        pid.append(backend)
        connected.set()
        return connection

    processing = results._source._preparer._work._interpretations._processing
    original_app = processing._connect
    processing._connect = worker_app

    def attempt():
        with processing._session(value["access"]) as cur:
            results._claim(cur, prepared, context, value["access"], allow_completed=True)

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with admin_conn_factory() as blocker, blocker.transaction():
                blocker.execute(
                    "SELECT run_id FROM graph_runs WHERE run_id=%s FOR UPDATE",
                    (context.identity.run_id,),
                )
                blocker_pid = blocker.execute("SELECT pg_backend_pid()").fetchone()[0]
                future = pool.submit(attempt)
                limit = monotonic() + 5
                while not connected.is_set() and monotonic() < limit:
                    if future.done():
                        future.result()
                        pytest.fail("worker finished before connection barrier")
                    sleep(0.01)
                assert connected.is_set()
                blocked = False
                while monotonic() < limit:
                    if future.done():
                        future.result()
                        pytest.fail("worker finished before actual run row lock wait")
                    blocked = (
                        value["admin"]
                        .execute(
                            "SELECT %s=ANY(pg_blocking_pids(%s)) AS blocked", (blocker_pid, pid[0])
                        )
                        .fetchone()["blocked"]
                    )
                    if blocked:
                        break
                    sleep(0.01)
                assert blocked
                wait_until(blocker, deadline)
            with pytest.raises((IllegalTransition, PermissionDenied)):
                future.result(timeout=5)
    finally:
        processing._connect = original_app
    assert receipt_row(value)["status"] == "processing"
    assert receipt_row(value)["claim_generation"] == prepared.input.claim_generation


def test_actual_family_link_then_original_lease_expiry_rolls_back_every_new_row(
    families, monkeypatch
):
    value = families
    reserved, _ = correction(value)
    original_claim = value["processing"].claim

    def short_claim(*args, **kwargs):
        return original_claim(*args, **{**kwargs, "lease_seconds": 3})

    monkeypatch.setattr(value["processing"], "claim", short_claim)
    proposal = candidate(value, reserved)
    deadline = (
        value["admin"]
        .execute(
            "SELECT lease_until FROM agent_message_processing WHERE message_id=%s",
            (reserved.source.message_id,),
        )
        .fetchone()["lease_until"]
    )
    assert database_now(value) < deadline
    before = private_counts(value)
    link = publication_module.link_family_publication
    linked = []

    def delayed_link(cur, *args, **kwargs):
        link(cur, *args, **kwargs)
        cur.execute(
            "SELECT count(*) AS n FROM agent_intent_family_candidates WHERE intent_id=%s",
            (proposal[0].intent_id,),
        )
        assert cur.fetchone()["n"] == 1
        linked.append(proposal[0].intent_id)
        wait_until(cur, deadline)

    monkeypatch.setattr(publication_module, "link_family_publication", delayed_link)
    with pytest.raises(IllegalTransition):
        value["intents"].publish_text(
            (proposal[0],),
            (proposal[1],),
            (proposal[2],),
            "정정한 검토 후보를 준비했습니다.",
            value["access"],
            processor_owner="correction-worker",
            expected_generation=proposal[0].source_claim_generation,
            now=database_now(value),
        )
    assert linked == [proposal[0].intent_id]
    assert private_counts(value) == before
    receipt = (
        value["admin"]
        .execute(
            "SELECT * FROM agent_message_processing WHERE message_id=%s",
            (reserved.source.message_id,),
        )
        .fetchone()
    )
    assert receipt["status"] == "processing" and receipt["result_message_id"] is None


def test_actual_first_item_result_db_timestamp_preserves_private_input_hash(
    checkpoint, monkeypatch
):
    value, source, context, _, _, interpretations, items = checkpoint
    interpretations.save(source, items, context, value["access"])
    owner = PostgresManagerMessageItemResults(
        PostgresManagerWorkEvidence(
            interpretations,
            PostgresManagerWorkSources(value["app"], expected_grant_sources=("bizinfo",)),
        )
    )
    observed = []
    fence = interpretations._fence

    def current_source(cur, *args, **kwargs):
        version = fence(cur, *args, **kwargs)
        cur.execute("SELECT pg_sleep(0.03)")
        cur.execute("SELECT clock_timestamp() AS now")
        observed.append(cur.fetchone()["now"])
        return version

    monkeypatch.setattr(interpretations, "_fence", current_source)
    before = database_now(value)
    result = owner.resolve(source, context, value["access"], item_index=1)
    after = database_now(value)
    assert result is not None and before <= result.created_at <= after
    assert result.created_at >= observed[1]
    assert result.input_sha256 == source.digest and result.basis == source.basis
    assert (
        result.claim_generation == source.claim_generation
        and result.expires_at == source.expires_at
    )
    assert private_counts(value)["agent_manager_message_item_results"] == 0
