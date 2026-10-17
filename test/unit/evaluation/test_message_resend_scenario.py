"""P71-F001: view-001.edge script는 재전송 뒤에 읽은 저장 상태로만 판정합니다."""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.errors import PermissionDenied
from src.infrastructure.evaluation import message_resend_scenario as scenario
from src.infrastructure.evaluation.message_resend_scenario import (
    ACCEPTED_UNCHANGED,
    EDGE_CASE_ID,
    LINEAGE,
    MESSAGE_REPLAYED,
    NO_DISPATCH,
    NO_DUPLICATE_WORK,
    MessageResendHooks,
    resend_edge_case,
    resend_edge_script,
)
from src.infrastructure.evaluation.product_path_runner import StateProbe

TENANT, ACTOR, STORE = "tenant-a", "actor-a", "store-a"
MESSAGE = {
    "message_id": "message-1",
    "client_message_id": "client-1",
    "sequence": 1,
    "conversation_version": 2,
    "processing_status": "pending",
}
ALL = (MESSAGE_REPLAYED, ACCEPTED_UNCHANGED, LINEAGE, NO_DUPLICATE_WORK, NO_DISPATCH)


class Cursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return [dict(row) for row in self._rows]


class World:
    """저장 상태 대역. 제품이 한 일만 표에 남고, 판정은 이 표를 읽은 사실에서만 나온다."""

    def __init__(self):
        self.user_messages = [dict(MESSAGE)]
        self.answers = 0
        self.drafts: list[dict[str, Any]] = []
        self.snapshots: list[dict[str, Any]] = []
        self.commands = 0
        self.effects = 0
        self.model_calls = 0
        self.extra_proposals = 0

    def counts(self) -> dict[str, int]:
        n = len(self.snapshots)
        return {
            "user_messages": len(self.user_messages),
            "answers": self.answers,
            "contents": len(self.user_messages) + self.answers,
            "processing": len(self.user_messages),
            "runs": 1,
            "drafts": len(self.drafts),
            "proposals": (1 if self.drafts else 0) + self.extra_proposals,
            "cases": n,
            "snapshots": n,
            "links": n,
            "commands": self.commands,
            "effects_outbox": self.effects,
            "effects_approvals": 0,
        }

    def execute(self, sql: str, params: tuple = ()) -> Cursor:
        if sql.startswith("SELECT (SELECT count(*)"):
            return Cursor([self.counts()])
        if "FROM agent_conversation_messages WHERE tenant_id=%s AND role='user'" in sql:
            return Cursor(
                [
                    {
                        "message_id": m["message_id"],
                        "client_message_id": m["client_message_id"],
                        "sequence": m["sequence"],
                    }
                    for m in self.user_messages
                ]
            )
        if "FROM agent_intent_drafts" in sql:
            return Cursor(self.drafts)
        if "FROM agent_accepted_intent_snapshots" in sql:
            return Cursor(self.snapshots)
        raise AssertionError("unexpected statement: " + sql[:60])


def snapshot(draft: dict[str, Any], **changes) -> dict[str, Any]:
    sid = "snapshot-" + draft["intent_id"]
    row = {
        "intent_id": draft["intent_id"],
        "draft_version": draft["current_version"],
        "snapshot_id": sid,
        "case_id": "case-" + draft["intent_id"],
        "command_receipt_id": "command-1",
        "accepted_by": ACTOR,
        "message_id": MESSAGE["message_id"],
        "producer_run_id": "run-1",
        "link_run_id": "run-1",
        "source_ref": "accepted-intent:" + sid,
        "source_type": "manager_intent",
        "store_id": STORE,
    }
    return row | changes


class Product:
    """정상 제품 동작. 변형 시험은 한 메서드만 바꾼다."""

    def __init__(self, world: World):
        self.world = world
        self.accepted: dict[str, Any] | None = None

    def drive(self) -> dict[str, Any]:
        w = self.world
        if not w.drafts:
            w.drafts = [
                {"intent_id": f"intent-{i}", "current_version": 1, "message_id": "message-1"}
                for i in (1, 2)
            ]
            w.answers = 1
            w.model_calls = 4
        return {"completed": True, "model_calls": w.model_calls}

    def confirm(self) -> dict[str, Any]:
        w = self.world
        if self.accepted is None:
            w.snapshots = [snapshot(d) for d in w.drafts]
            w.commands = 1
            self.accepted = {
                "command_receipt_id": "command-1",
                "outcomes": [
                    {"case_id": s["case_id"], "snapshot_id": s["snapshot_id"]} for s in w.snapshots
                ],
            }
        return self.accepted

    def resend(self) -> dict[str, Any]:
        return dict(MESSAGE)

    def hooks(self) -> MessageResendHooks:
        return MessageResendHooks(self.drive, self.confirm, self.resend, self.drive)


def judge(world: World, product: Product) -> dict[str, str]:
    case = resend_edge_case(canonical_ids=("F01",), dataset_content_digest="0" * 64)
    script = resend_edge_script(
        product.hooks(),
        tenant_id=TENANT,
        actor_id=ACTOR,
        store_id=STORE,
        original_message=MESSAGE,
    )
    probe = StateProbe(world, case.required_assertions, None)
    script.baseline(probe)
    script.run(probe)
    script.judge(probe)
    return {ref: result.status for ref, result in probe.verdicts.items()}


def test_the_case_is_the_design_slot_with_a_state_and_an_effect_side():
    case = resend_edge_case(canonical_ids=("F01",), dataset_content_digest="0" * 64)
    assert case.case_id == EDGE_CASE_ID == "view-001.edge"
    assert set(case.required_assertions) == set(ALL)
    assert case.no_judge_scope and case.semantic_rubric_ref is None


def test_a_faithful_replay_passes_every_assertion():
    world = World()
    assert judge(world, Product(world)) == dict.fromkeys(ALL, "passed")


def test_a_confirmation_resend_that_accepts_again_fails_the_accepted_count():
    world = World()

    class DoubleAccept(Product):
        def confirm(self) -> dict[str, Any]:
            first = self.accepted is None
            result = super().confirm()
            if not first:
                world.snapshots += [
                    snapshot(d, snapshot_id="again-" + d["intent_id"]) for d in world.drafts
                ]
            return result

    statuses = judge(world, DoubleAccept(world))
    assert statuses[ACCEPTED_UNCHANGED] == "failed"
    assert statuses[NO_DUPLICATE_WORK] == "failed"


def test_a_message_resend_stored_as_a_new_message_fails_the_replay_assertion():
    world = World()

    class NewMessage(Product):
        def resend(self) -> dict[str, Any]:
            world.user_messages.append(
                dict(MESSAGE, message_id="message-2", client_message_id="c2", sequence=3)
            )
            return dict(MESSAGE, message_id="message-2", client_message_id="c2", sequence=3)

    statuses = judge(world, NewMessage(world))
    assert statuses[MESSAGE_REPLAYED] == "failed"
    assert statuses[NO_DUPLICATE_WORK] == "failed"
    assert statuses[ACCEPTED_UNCHANGED] == "passed"


def test_a_resend_receipt_that_differs_from_the_first_receipt_fails_even_without_new_rows():
    world = World()

    class DriftedReceipt(Product):
        def resend(self) -> dict[str, Any]:
            return dict(MESSAGE, conversation_version=9)

    assert judge(world, DriftedReceipt(world))[MESSAGE_REPLAYED] == "failed"


def test_a_redelivery_that_calls_the_model_again_fails_the_duplicate_work_assertion():
    world = World()

    class Recalls(Product):
        calls = 0

        def drive(self) -> dict[str, Any]:
            result = super().drive()
            Recalls.calls += 1
            return result | {"model_calls": result["model_calls"] + (Recalls.calls - 1) * 4}

    assert judge(world, Recalls(world))[NO_DUPLICATE_WORK] == "failed"


def test_a_resend_that_leaves_a_second_proposal_fails_the_accepted_count():
    world = World()

    class ExtraProposal(Product):
        def resend(self) -> dict[str, Any]:
            world.extra_proposals += 1
            return super().resend()

    assert judge(world, ExtraProposal(world))[ACCEPTED_UNCHANGED] == "failed"


def test_a_confirmation_resend_answered_with_another_receipt_fails_even_if_counts_match():
    world = World()

    class OtherReceipt(Product):
        def confirm(self) -> dict[str, Any]:
            first = self.accepted is None
            result = super().confirm()
            return result if first else {**result, "command_receipt_id": "command-2"}

    assert judge(world, OtherReceipt(world))[ACCEPTED_UNCHANGED] == "failed"


def test_an_external_effect_fails_the_no_dispatch_assertion():
    world = World()

    class Dispatches(Product):
        def confirm(self) -> dict[str, Any]:
            world.effects = 1
            return super().confirm()

    assert judge(world, Dispatches(world))[NO_DISPATCH] == "failed"


def test_a_snapshot_that_names_another_actor_or_run_fails_the_lineage_assertion():
    world = World()

    class Misattributed(Product):
        def confirm(self) -> dict[str, Any]:
            result = super().confirm()
            world.snapshots[0] = snapshot(world.drafts[0], accepted_by="someone-else")
            return result

    assert judge(world, Misattributed(world))[LINEAGE] == "failed"

    world = World()

    class WrongLink(Product):
        def confirm(self) -> dict[str, Any]:
            result = super().confirm()
            world.snapshots[1] = snapshot(world.drafts[1], link_run_id="run-2")
            return result

    assert judge(world, WrongLink(world))[LINEAGE] == "failed"


def test_a_fixture_that_already_has_accepted_work_is_not_a_valid_baseline():
    world = World()
    product = Product(world)
    world.drafts = [{"intent_id": "intent-1", "current_version": 1, "message_id": "message-1"}]
    with pytest.raises(PermissionDenied):
        judge(world, product)


def test_the_state_reads_are_single_read_only_statements():
    # StateProbe가 쓰기 키워드와 다중 문장을 거절하므로 이 시나리오의 SQL이 통과하는지 고정한다.
    world = World()
    probe = StateProbe(world, (), None)
    probe.read("counts", scenario._COUNTS, (TENANT,) * len(scenario._COUNT_TABLES))
    probe.read("messages", scenario._MESSAGES, (TENANT,))
    probe.read("drafts", scenario._DRAFTS, (TENANT,))
    probe.read("lineage", scenario._LINEAGE, (TENANT,))
