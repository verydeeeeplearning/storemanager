"""Real private source/checkpoint transactions; synthetic run provenance, no live admission."""

from dataclasses import asdict, replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import src.infrastructure.persistence.manager_interpretation_repository as checkpoint_module
from psycopg.errors import InsufficientPrivilege, SerializationFailure
from psycopg.types.json import Jsonb
from src.domain.entities.manager_intelligence import ManagerInterpretationItem
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.services.delegation_policy import NO_DELEGATION_POLICY_REF
from src.infrastructure.persistence.manager_interpretation_repository import (
    PostgresManagerInterpretationRepository,
    _payload,
)
from src.infrastructure.runtime.manager_interpretation_consumer import ManagerInterpretationConsumer
from src.infrastructure.runtime.manager_run_producer import PostgresManagerRunProducer

from test.builders import make_run_context
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_run_producer_pg import input_for

pytestmark = pytest.mark.integration


@pytest.fixture
def checkpoint(env):
    source, value = input_for(env)
    captured = []
    producer = PostgresManagerRunProducer(
        source, SimpleNamespace(create=lambda **kwargs: captured.append(kwargs))
    )
    producer.create_interpretation(
        value, env["access"], processor_owner="worker-one", salt_version="synthetic-v1"
    )
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=value.scope.tenant_id,
        store_id=None,
        actor_id=value.owner_actor_id,
        caller_actor_id=value.owner_actor_id,
        actor_role=env["access"].role,
        run_id=str(uuid4()),
        authority_context=captured[0]["authority_context"],
        lease_owner="tick-worker",
        run_version=1,
    )
    ctx = replace(
        ctx,
        policy=replace(
            ctx.policy,
            data_classification_policy_ref="manager-dc-v1",
            trace_policy_ref="metrics-only-v1",
            delegation_policy_ref=NO_DELEGATION_POLICY_REF,
        ),
    )
    env["admin"].execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,capability,status,run_version,"
        "lease_owner,lease_expires_at,runtime_identity,policy_snapshot,snapshot_schema_version) "
        "VALUES (%s,%s,NULL,'mgr01','running',1,'tick-worker',"
        "now()+interval '1 minute',%s,%s,4)",
        (
            ctx.identity.run_id,
            value.scope.tenant_id,
            Jsonb(asdict(ctx.identity)),
            Jsonb(asdict(ctx.policy)),
        ),
    )
    repo = PostgresManagerInterpretationRepository(env["processing"], source)
    items = (
        ManagerInterpretationItem(
            ManagerIntentKind.QUESTION, "margin", "원가 자료에 대한 질문", (), (), None
        ),
        ManagerInterpretationItem(
            ManagerIntentKind.TASK,
            "unsupported",
            "현재 지원하지 않는 요청",
            (),
            ("unsupported",),
            None,
        ),
    )
    return env, value, ctx, source, producer, repo, items


def test_private_checkpoint_restart_reuses_model_result_and_does_not_accept_or_finish_work(
    checkpoint,
):
    env, value, ctx, source, producer, repo, items = checkpoint
    calls = []
    consumer = ManagerInterpretationConsumer(
        producer=producer,
        access_for=lambda context: env["access"],
        intelligence_for=lambda *args: SimpleNamespace(
            interpret=lambda v: calls.append(v) or items
        ),
        interpretations=repo,
    )
    claim = SimpleNamespace(
        run_id=ctx.identity.run_id, lease_owner=ctx.lease_owner, run_version=ctx.run_version
    )
    scope = SimpleNamespace(tenant_id=value.scope.tenant_id)
    first = consumer(ctx, claim, scope)
    restarted = ManagerInterpretationConsumer(
        producer=producer,
        access_for=lambda context: env["access"],
        intelligence_for=lambda *args: (_ for _ in ()).throw(AssertionError("repeated model")),
        interpretations=PostgresManagerInterpretationRepository(env["processing"], source),
    )
    assert restarted(ctx, claim, scope) == first
    assert calls == [value]
    saved = repo.get(value, ctx, env["access"])
    assert saved.items == items and saved.input_sha256 == value.digest
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_message_interpretations").fetchone()["n"]
        == 1
    )
    assert (
        env["admin"].execute("SELECT status FROM agent_message_processing").fetchone()["status"]
        == "processing"
    )
    for table in (
        "agent_intent_drafts",
        "agent_action_decisions",
        "manager_cases",
        "agent_responsibilities",
        "outbox",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0


def test_changed_classification_replay_is_a_conflict(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    first = repo.save(value, items, ctx, env["access"])
    assert repo.save(value, items, ctx, env["access"]) == first
    with pytest.raises(ManagerContractConflict):
        repo.save(value, (replace(items[0], work_summary="다른 해석"),), ctx, env["access"])


@pytest.mark.parametrize("worker_clock_offset", [-1, 1])
def test_checkpoint_creation_uses_database_time_despite_worker_clock_skew(
    checkpoint, monkeypatch, worker_clock_offset
):
    """Only the checkpoint author's host clock drifts; source/claims/SQL stay real.

    The initial interpretation timestamp must come from DB after its current
    source and run locks, and replay must preserve that timestamp and digest.
    """
    env, value, ctx, _, _, repo, items = checkpoint

    class WorkerClock:
        @staticmethod
        def now(tz):
            return datetime.now(tz) + timedelta(seconds=worker_clock_offset)

        fromisoformat = datetime.fromisoformat

    monkeypatch.setattr(checkpoint_module, "datetime", WorkerClock)
    before = env["admin"].execute("SELECT clock_timestamp() now").fetchone()["now"]
    try:
        saved = repo.save(value, items, ctx, env["access"])
    except SerializationFailure as exc:
        # The diagnostic is intentionally only the static Store OS primary. Do
        # not copy SQL, detail, context, parameters or prepared private content.
        primary = exc.diag.message_primary
        if primary != "classification requires live private source and interpretation producer":
            primary = "unrecognized storage fence"
        pytest.fail(
            f"checkpoint clock fence sqlstate={exc.sqlstate} message_primary={primary}",
            pytrace=False,
        )
    after = env["admin"].execute("SELECT clock_timestamp() now").fetchone()["now"]
    assert before <= saved.created_at <= after
    assert saved.input_sha256 == value.digest and saved.expires_at == value.expires_at
    assert repo.save(value, items, ctx, env["access"]) == saved
    assert repo.get(value, ctx, env["access"]) == saved
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_message_interpretations").fetchone()["n"]
        == 1
    )


def test_reclaimed_run_reuses_the_prior_committed_stage_version(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    saved = repo.save(value, items, ctx, env["access"])
    env["admin"].execute(
        "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s", (ctx.identity.run_id,)
    )
    reclaimed = replace(ctx, run_version=ctx.run_version + 1)
    assert repo.get(value, reclaimed, env["access"]) == saved
    assert saved.producer_run_version == 1 and reclaimed.run_version == 2


@pytest.mark.security
def test_cached_snapshot_cannot_claim_a_future_producer_version(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    saved = repo.save(value, items, ctx, env["access"])
    payload = _payload(saved)
    payload["producer_run_version"] = ctx.run_version + 1
    env["admin"].execute(
        "UPDATE agent_message_interpretations SET producer_run_version=%s,payload=%s",
        (ctx.run_version + 1, Jsonb(payload)),
    )
    with pytest.raises(ManagerContractConflict):
        repo.get(value, ctx, env["access"])


@pytest.mark.security
@pytest.mark.parametrize("change", ["membership", "alias", "lease", "version", "stop"])
def test_revalidation_prevents_private_checkpoint_after_current_authority_or_claim_changes(
    checkpoint, change
):
    env, value, ctx, _, _, repo, items = checkpoint
    if change == "membership":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "alias":
        env["admin"].execute(
            "UPDATE stores SET name='바뀐 이름' WHERE id=%s", (env["conversation"].store_ids[0],)
        )
    else:
        query = {
            "lease": "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' "
            "WHERE run_id=%s",
            "version": "UPDATE graph_runs SET run_version=run_version+1 WHERE run_id=%s",
            "stop": "UPDATE graph_runs SET stop_requested_at=now(),"
            "stop_requested_by='synthetic-owner',stop_reason='user_request',"
            "stop_requested_run_version=run_version WHERE run_id=%s",
        }[change]
        env["admin"].execute(query, (ctx.identity.run_id,))
    with pytest.raises((PermissionDenied, IllegalTransition)):
        repo.save(value, items, ctx, env["access"])
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_message_interpretations").fetchone()["n"]
        == 0
    )


@pytest.mark.security
def test_forged_target_is_rejected_before_storage(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    foreign = replace(items[0], target_refs=(f"store:{uuid4()}",))
    with pytest.raises(PermissionDenied, match="target"):
        repo.save(value, (foreign,), ctx, env["access"])


@pytest.mark.security
def test_raw_app_insert_cannot_forge_a_classification_target(checkpoint):
    from psycopg.errors import ForeignKeyViolation

    env, value, ctx, _, _, repo, items = checkpoint
    saved = repo.save(value, items, ctx, env["access"])
    env["admin"].execute("DELETE FROM agent_message_interpretations")
    payload = _payload(saved)
    payload["items"][0]["target_refs"] = [f"store:{uuid4()}"]
    with env["processing"]._session(env["access"]) as cur:
        with pytest.raises(ForeignKeyViolation, match="classification item"):
            cur.execute(
                "INSERT INTO agent_message_interpretations(tenant_id,conversation_id,message_id,"
                "owner_actor_id,claim_generation,input_sha256,producer_run_id,producer_run_version,"
                "payload,created_at,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    value.scope.tenant_id,
                    value.conversation_id,
                    value.message_id,
                    value.owner_actor_id,
                    value.claim_generation,
                    value.digest,
                    ctx.identity.run_id,
                    ctx.run_version,
                    Jsonb(payload),
                    saved.created_at,
                    saved.expires_at,
                ),
            )


@pytest.mark.security
def test_cached_row_is_revalidated_even_if_a_privileged_writer_corrupts_items(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    saved = repo.save(value, items, ctx, env["access"])
    payload = _payload(saved)
    payload["items"][0]["target_refs"] = [f"store:{uuid4()}"]
    env["admin"].execute("UPDATE agent_message_interpretations SET payload=%s", (Jsonb(payload),))
    with pytest.raises(PermissionDenied, match="target"):
        repo.get(value, ctx, env["access"])


@pytest.mark.security
def test_private_checkpoint_is_hidden_from_another_actor_and_immutable(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    repo.save(value, items, ctx, env["access"])
    with env["app"]() as conn:
        from src.infrastructure.persistence.tenant_scope import GucTenantScope

        GucTenantScope(value.scope.tenant_id, str(uuid4()), "owner").apply(conn)
        assert conn.execute("SELECT count(*) FROM agent_message_interpretations").fetchone()[0] == 0
    with env["processing"]._session(env["access"]) as cur:
        with pytest.raises(InsufficientPrivilege):
            cur.execute("UPDATE agent_message_interpretations SET payload='{}'")


@pytest.mark.security
def test_database_itself_rejects_insert_without_live_message_claim(checkpoint):
    env, value, ctx, _, _, repo, items = checkpoint
    record = repo.save(value, items, ctx, env["access"])
    env["admin"].execute("DELETE FROM agent_message_interpretations")
    env["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
        (ctx.identity.run_id,),
    )
    with env["processing"]._session(env["access"]) as cur:
        with pytest.raises(SerializationFailure):
            cur.execute(
                "INSERT INTO agent_message_interpretations(tenant_id,conversation_id,message_id,"
                "owner_actor_id,claim_generation,input_sha256,producer_run_id,producer_run_version,"
                "payload,created_at,expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    value.scope.tenant_id,
                    value.conversation_id,
                    value.message_id,
                    value.owner_actor_id,
                    value.claim_generation,
                    value.digest,
                    ctx.identity.run_id,
                    ctx.run_version,
                    Jsonb(_payload(record)),
                    record.created_at,
                    record.expires_at,
                ),
            )


def test_actual_consumer_assembly_uses_tool_strategy_and_current_private_source(
    checkpoint, monkeypatch
):
    from src.infrastructure.composition import build_manager_interpretation_consumer
    from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

    from test.unit.agents.test_manager_intelligence import Gateway, classification

    env, value, ctx, source, producer, repo, _ = checkpoint
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "true")
    gateway = Gateway([classification()])
    consumer = build_manager_interpretation_consumer(
        producer=producer,
        inputs=source,
        interpretations=repo,
        access=PostgresManagerConversationAccess(env["app"]),
        gateway=gateway,
    )
    claim = SimpleNamespace(
        run_id=ctx.identity.run_id, lease_owner=ctx.lease_owner, run_version=ctx.run_version
    )
    outcome = consumer(ctx, claim, SimpleNamespace(tenant_id=value.scope.tenant_id))
    assert outcome.done and outcome.event_name == "manager_interpreted"
    assert len(gateway.calls) == 1
    assert gateway.calls[0].trace_policy == "metrics_only"
    assert gateway.calls[0].privacy_decision.data_classification_row_id == "DCM-009"
    assert repo.get(value, ctx, env["access"]).items[0].target_refs == (value.targets[0].reference,)


@pytest.mark.security
def test_model_result_cannot_be_committed_after_owner_is_revoked_during_call(
    checkpoint, monkeypatch
):
    from src.infrastructure.composition import build_manager_interpretation_consumer
    from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

    from test.unit.agents.test_manager_intelligence import Gateway, classification

    env, value, ctx, source, producer, repo, _ = checkpoint
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "true")

    class RevokingGateway(Gateway):
        def complete(self, request, policy, budget):
            result = super().complete(request, policy, budget)
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
                (value.owner_actor_id,),
            )
            return result

    gateway = RevokingGateway([classification()])
    consumer = build_manager_interpretation_consumer(
        producer=producer,
        inputs=source,
        interpretations=repo,
        access=PostgresManagerConversationAccess(env["app"]),
        gateway=gateway,
    )
    claim = SimpleNamespace(
        run_id=ctx.identity.run_id, lease_owner=ctx.lease_owner, run_version=ctx.run_version
    )
    with pytest.raises(PermissionDenied):
        consumer(ctx, claim, SimpleNamespace(tenant_id=value.scope.tenant_id))
    assert len(gateway.calls) == 1
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_message_interpretations").fetchone()["n"]
        == 0
    )
