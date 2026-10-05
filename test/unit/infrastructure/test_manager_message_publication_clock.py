"""Actual publication methods with transactional SQL state, without PG connections.

This fake proves adapter decisions and transaction ownership, not RLS/triggers or
PostgreSQL lock/rollback behavior; the separately authored PG suite owns those.
"""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from src.domain.entities.manager_conversation import ConversationMessage, MessageProcessingStatus
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_message_item_result import ManagerMessageItemResult
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.persistence import manager_intent_repository as publication
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository
from src.infrastructure.persistence.manager_message_item_results import (
    PostgresManagerMessageItemResults,
)
from src.infrastructure.persistence.manager_plan_results import PostgresManagerPlanResults
from test.unit.domain.test_manager_conversation_contracts import (
    CLIENT,
    CONVERSATION,
    MESSAGE,
    NOW,
    OWNER,
    RESULT,
    TENANT,
    access,
)
from test.unit.infrastructure.test_manager_message_processing_clock import MemoryProcessing, live


class PublicationState(MemoryProcessing):
    def __init__(self):
        super().__init__(live())
        self.conversation = replace(self.conversation, version=2, last_sequence=1)
        self.contents = {}
        self.messages = {}
        self.marker = None
        self.items = []
        self.family_links = []
        self.content_wait = timedelta()
        self.write_wait = timedelta()

    @contextmanager
    def _session(self, granted):
        with super()._session(granted):
            names = (
                "receipt",
                "conversation",
                "contents",
                "messages",
                "marker",
                "items",
                "family_links",
                "writes",
            )
            original = deepcopy({name: getattr(self, name) for name in names})
            try:
                yield self
            except Exception:
                for name, value in original.items():
                    setattr(self, name, value)
                raise

    def execute(self, sql, params=()):
        if sql.startswith("INSERT INTO agent_conversation_contents"):
            fields = (
                "tenant_id",
                "conversation_id",
                "content_id",
                "owner_actor_id",
                "body",
                "content_sha256",
                "retention_policy_ref",
                "created_at",
                "expires_at",
            )
            self.contents[params[2]] = dict(zip(fields, params, strict=True))
        elif sql.startswith("SELECT * FROM agent_conversation_contents"):
            self.clock += self.content_wait
            self.content_wait = timedelta()
            self.row = self.contents.get(params[1])
        elif sql.startswith("INSERT INTO agent_conversation_messages"):
            self.messages[params[2]] = params
        elif sql.startswith("UPDATE agent_conversations"):
            self.clock += self.write_wait
            self.write_wait = timedelta()
            self.rowcount = int(params[4] == self.conversation.version)
            self.conversation = replace(
                self.conversation,
                version=self.conversation.version + 1,
                last_sequence=params[0],
                updated_at=params[1],
            )
        elif sql.startswith("SELECT * FROM agent_intent_publications"):
            self.row = self.marker
        elif "FROM tenant_memberships" in sql:
            self.row = {"id": CLIENT, "now": self.clock}
        elif sql.startswith("INSERT INTO agent_intent_publications"):
            self.marker = {"request_hash": params[7], "result_message_id": params[4]}
        elif "FROM agent_conversation_messages" in sql:
            self.row = {
                "conversation_id": CONVERSATION,
                "role": "user",
                "source_expires_at": self.source_expires_at,
                "expires_at": self.source_expires_at,
                "content_id": MESSAGE,
                "created_at": NOW,
                "sequence": 1,
            }
        else:
            return super().execute(sql, params)
        return self

    def prepared_result(self):
        content = self._prepare(self, self.conversation, "합법적으로 준비한 결과", self.clock)
        return ConversationMessage(
            TENANT, CONVERSATION, RESULT, CLIENT, 2, "assistant", content, self.clock
        )


def item_result(*, expires_at=NOW + timedelta(days=1)):
    return ManagerMessageItemResult(
        TENANT,
        CONVERSATION,
        MESSAGE,
        OWNER,
        1,
        0,
        ManagerIntentKind.TASK,
        "unsupported",
        "unsupported",
        "unsupported",
        (),
        (ManagerActionBasis(f"manager-message:{MESSAGE}", 1, NOW, expires_at),),
        "a" * 64,
        RESULT,
        1,
        None,
        NOW,
        expires_at,
    )


def publisher(monkeypatch, db, *, link_wait=timedelta()):
    monkeypatch.setattr(publication, "fence_intent_families", lambda *args: None)
    monkeypatch.setattr(
        publication, "check_family_publication", lambda *args, **kwargs: "reservation"
    )
    monkeypatch.setattr(publication, "insert_item_result", lambda cur, item: cur.items.append(item))

    def link(cur, *args):
        cur.family_links.append("exact reserved source link")
        cur.clock += link_wait

    monkeypatch.setattr(publication, "link_family_publication", link)
    repo = PostgresManagerIntentRepository(db, SimpleNamespace())
    monkeypatch.setattr(repo, "_drafts", lambda *args: ())
    return repo


def publish(repo, *, now=NOW, result="처리 결과", before=None, item=None):
    return repo._publish(
        (),
        (),
        (),
        result,
        access(),
        processor_owner="worker",
        expected_generation=1,
        now=now,
        before_publish=before,
        item_results=(item or item_result(),),
    )


@pytest.mark.parametrize("skew", [timedelta(minutes=-15), timedelta(minutes=15)])
def test_new_text_is_prepared_after_source_hook_with_db_clock(monkeypatch, skew):
    db = PublicationState()
    repo = publisher(monkeypatch, db)

    def source_hook(cur):
        cur.clock += timedelta(seconds=2)

    publish(repo, now=NOW + skew, before=source_hook)
    content = next(iter(db.contents.values()))
    assert content["created_at"] == NOW + timedelta(seconds=2)
    assert next(iter(db.messages.values()))[-1] == content["created_at"]
    assert db.receipt.status is MessageProcessingStatus.COMPLETED


@pytest.mark.parametrize("skew", [timedelta(minutes=-15), timedelta(minutes=15)])
def test_typed_completion_keeps_original_dto_under_host_skew(skew):
    db = PublicationState()
    result = db.prepared_result()
    db.clock += timedelta(seconds=2)
    done = db.complete(
        MESSAGE, access(), result, owner="worker", expected_generation=1, now=NOW + skew
    )
    assert done.result_message_id == result.message_id
    assert db.messages[RESULT][-1] == result.created_at == result.content.prepared_at == NOW
    assert db.conversation.updated_at == db.clock


@pytest.mark.parametrize("boundary", ["lease", "source", "content"])
def test_completion_rechecks_private_boundaries_after_content_wait(boundary):
    db = PublicationState()
    result = db.prepared_result()
    if boundary == "source":
        db.source_expires_at = NOW + timedelta(seconds=1)
    if boundary == "content":
        db.contents[result.content.body_ref.split(":", 1)[1]]["expires_at"] = NOW + timedelta(
            seconds=1
        )
    db.content_wait = timedelta(seconds=11)
    with pytest.raises((IllegalTransition, PermissionDenied)):
        db.complete(MESSAGE, access(), result, owner="worker", expected_generation=1, now=NOW)
    assert db.receipt.status is MessageProcessingStatus.PROCESSING
    assert not db.messages and db.conversation.version == 2


def test_completion_rechecks_original_lease_after_last_write_wait():
    db = PublicationState()
    result = db.prepared_result()
    db.write_wait = timedelta(seconds=11)
    with pytest.raises(IllegalTransition):
        db.complete(MESSAGE, access(), result, owner="worker", expected_generation=1, now=NOW)
    assert not db.messages and db.receipt.status is MessageProcessingStatus.PROCESSING


@pytest.mark.parametrize("boundary", ["lease", "source", "item", "conversation"])
def test_after_family_link_expiry_rolls_back_entire_new_publication(monkeypatch, boundary):
    db = PublicationState()
    item = item_result(
        expires_at=NOW + timedelta(seconds=1) if boundary == "item" else db.conversation.expires_at
    )
    if boundary == "source":
        db.source_expires_at = NOW + timedelta(seconds=1)
        item = item_result(expires_at=db.source_expires_at)
    if boundary == "conversation":
        db.conversation = replace(db.conversation, expires_at=NOW + timedelta(seconds=1))
        db.source_expires_at = db.conversation.expires_at
        item = item_result(expires_at=db.source_expires_at)
    repo = publisher(monkeypatch, db, link_wait=timedelta(seconds=11 if boundary == "lease" else 2))
    with pytest.raises((IllegalTransition, PermissionDenied, ManagerContractConflict)):
        publish(repo, item=item)
    assert not db.contents and not db.messages and not db.items and not db.family_links
    assert db.marker is None and db.conversation.version == 2
    assert db.receipt.status is MessageProcessingStatus.PROCESSING


def test_terminal_exact_replay_does_not_prepare_or_require_live_old_claim(monkeypatch):
    db = PublicationState()
    repo = publisher(monkeypatch, db)
    publish(repo)
    before = deepcopy((db.contents, db.messages, db.marker, db.receipt))
    db.clock += timedelta(seconds=20)
    publish(
        repo,
        now=NOW + timedelta(days=3),
        before=lambda cur: pytest.fail("terminal replay ran live source hook"),
    )
    assert (db.contents, db.messages, db.marker, db.receipt) == before
    with pytest.raises(ManagerContractConflict):
        publish(repo, result="다른 결과")


@pytest.mark.parametrize("boundary", ["membership", "retention"])
def test_terminal_replay_still_requires_current_access_and_retention(monkeypatch, boundary):
    db = PublicationState()
    repo = publisher(monkeypatch, db)
    publish(repo)
    original = deepcopy((db.contents, db.messages, db.marker, db.receipt))
    if boundary == "membership":
        db.authorized = False
    else:
        db.clock = db.conversation.expires_at
    with pytest.raises(PermissionDenied):
        publish(repo)
    assert (db.contents, db.messages, db.marker, db.receipt) == original


@pytest.mark.parametrize("change", ["future", "hash", "sequence", "owner"])
def test_typed_result_is_never_restamped_or_rebound(change):
    db = PublicationState()
    result = db.prepared_result()
    if change == "future":
        result = replace(result, created_at=NOW + timedelta(seconds=20))
    elif change == "hash":
        result = replace(result, content=replace(result.content, content_sha256="b" * 64))
    elif change == "sequence":
        result = replace(result, sequence=3)
    else:
        db.contents[result.content.body_ref.split(":", 1)[1]]["owner_actor_id"] = CLIENT
    with pytest.raises((InvalidValue, PermissionDenied)):
        db.complete(MESSAGE, access(), result, owner="worker", expected_generation=1, now=NOW)
    assert not db.messages and db.receipt.status is MessageProcessingStatus.PROCESSING


@dataclass(frozen=True)
class Context:
    identity: object
    run_version: int = 1


@pytest.mark.parametrize("boundary", ["lease", "source", "run"])
def test_plan_claim_checks_after_actual_run_lock_wait(boundary):
    db = PublicationState()
    source_expiry = NOW + timedelta(seconds=1) if boundary == "source" else db.source_expires_at
    calls = []

    def fence(cur, context, granted, *, allow_completed):
        calls.append(allow_completed)
        if len(calls) == 1:
            cur.clock += timedelta(seconds=11 if boundary == "lease" else 2)
        elif boundary == "run":
            raise PermissionDenied("actual run lease expired while acquiring its row lock")

    source = SimpleNamespace(
        _preparer=SimpleNamespace(
            _work=SimpleNamespace(_interpretations=SimpleNamespace(_processing=db))
        ),
        _fence=fence,
    )
    repo = PostgresManagerPlanResults(source)
    context = Context(SimpleNamespace(authority_context={"manager_processor_owner": "worker"}))
    prepared = SimpleNamespace(
        input=SimpleNamespace(message_id=MESSAGE, claim_generation=1, expires_at=source_expiry)
    )
    with pytest.raises((IllegalTransition, PermissionDenied)):
        repo._claim(db, prepared, context, access(), allow_completed=True)
    assert calls and all(calls)


def test_live_plan_claim_preserves_completed_graph_producer_admission():
    db = PublicationState()
    calls = []

    def fence(cur, context, granted, *, allow_completed):
        calls.append(allow_completed)
        cur.clock += timedelta(milliseconds=1)

    source = SimpleNamespace(
        _preparer=SimpleNamespace(
            _work=SimpleNamespace(_interpretations=SimpleNamespace(_processing=db))
        ),
        _fence=fence,
    )
    context = Context(SimpleNamespace(authority_context={"manager_processor_owner": "worker"}))
    prepared = SimpleNamespace(
        input=SimpleNamespace(
            message_id=MESSAGE, claim_generation=1, expires_at=db.source_expires_at
        )
    )
    PostgresManagerPlanResults(source)._claim(db, prepared, context, access(), allow_completed=True)
    assert calls == [True, True]
    assert db.receipt == live()


def test_first_item_result_uses_db_time_after_current_classification_fence():
    db = PublicationState()
    item = SimpleNamespace(
        kind=ManagerIntentKind.TASK, workload="unsupported", target_refs=(), ambiguity_codes=()
    )
    source = SimpleNamespace(
        scope=SimpleNamespace(tenant_id=TENANT),
        conversation_id=CONVERSATION,
        message_id=MESSAGE,
        owner_actor_id=OWNER,
        claim_generation=1,
        basis=item_result().basis,
        digest="a" * 64,
        expires_at=db.source_expires_at,
    )
    context = Context(SimpleNamespace(run_id=RESULT))

    def fence(cur, *args, **kwargs):
        cur.clock += timedelta(seconds=1)
        return 1

    interpretations = SimpleNamespace(
        _processing=db,
        _fence=fence,
        _get=lambda *args: SimpleNamespace(items=(item,), created_at=NOW),
    )
    work = SimpleNamespace(_interpretations=interpretations, _item=lambda *args, **kwargs: item)
    result = PostgresManagerMessageItemResults(work).resolve(
        source, context, access(), item_index=0
    )
    assert result.created_at >= NOW + timedelta(seconds=1)
    assert result.created_at <= db.clock and result.created_at < NOW + timedelta(seconds=10)
    assert result.basis == source.basis and result.input_sha256 == source.digest


@pytest.mark.parametrize("boundary", ["source", "classification"])
def test_first_item_result_cannot_hide_expiry_or_classification_change(boundary):
    db = PublicationState()
    item = SimpleNamespace(
        kind=ManagerIntentKind.TASK, workload="unsupported", target_refs=(), ambiguity_codes=()
    )
    source = SimpleNamespace(
        scope=SimpleNamespace(tenant_id=TENANT),
        conversation_id=CONVERSATION,
        message_id=MESSAGE,
        owner_actor_id=OWNER,
        claim_generation=1,
        basis=item_result().basis,
        digest="a" * 64,
        expires_at=NOW + timedelta(seconds=1),
    )

    def fence(cur, *args, **kwargs):
        if boundary == "source":
            cur.clock += timedelta(seconds=2)
            raise PermissionDenied("current private source expired during its fence")
        return 1

    changed = SimpleNamespace(
        kind=ManagerIntentKind.QUESTION, workload="unsupported", target_refs=(), ambiguity_codes=()
    )
    interpretations = SimpleNamespace(
        _processing=db,
        _fence=fence,
        _get=lambda *args: SimpleNamespace(items=(changed,), created_at=NOW),
    )
    work = SimpleNamespace(_interpretations=interpretations, _item=lambda *args, **kwargs: item)
    with pytest.raises(PermissionDenied):
        PostgresManagerMessageItemResults(work).resolve(
            source, Context(SimpleNamespace(run_id=RESULT)), access(), item_index=0
        )
