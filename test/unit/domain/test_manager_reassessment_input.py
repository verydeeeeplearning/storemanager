"""PLAN68 K08-A: the bounded input of one model reassessment of an accepted case.

A reassessment has no message of its own. It is bound to the case, its version and the
wakeup commitment that asked for it, and it carries the previous action so the model can
choose differently when the facts changed. Facts bind only to the case's actual basis.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_intelligence import ManagerToolOption
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_reassessment import ActionSignature, ManagerReassessmentInput
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
CASE = "33333333-3333-4333-8333-333333333333"
COMMITMENT = "44444444-4444-4444-8444-444444444444"
OWNER = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)


def _input(**changes) -> ManagerReassessmentInput:
    value = ManagerReassessmentInput(
        scope=ManagerWorkScope(TENANT, STORE),
        case_id=CASE,
        case_version=4,
        commitment_id=COMMITMENT,
        owner_actor_id=OWNER,
        feature_id="F05",
        summary="오늘 상품별 마진을 확인합니다.",
        previous_action=ActionSignature(NextActionKind.WAIT, None, "new_evidence", ()),
        basis=(
            ManagerActionBasis(f"manager-case:{CASE}", 4, NOW, NOW + timedelta(hours=1)),
            ManagerActionBasis("manager-event:e1", 1, NOW, NOW + timedelta(hours=1)),
        ),
        facts=((f"manager-case:{CASE}", "판매량 자료가 새로 들어왔습니다."),),
        tools=(
            ManagerToolOption("manager_margin_evidence", "read"),
            ManagerToolOption("manager_margin_compute", "compute"),
        ),
        expected_result_refs=("result:margin_assessment",),
        now=NOW,
        expires_at=NOW + timedelta(minutes=10),
    )
    return replace(value, **changes) if changes else value


def test_the_model_sees_the_task_previous_action_and_options_but_no_identities():
    payload = json.loads(_input().model_payload())

    assert payload["request"] == "오늘 상품별 마진을 확인합니다."
    assert payload["previous_action"] == {
        "action_kind": "wait",
        "tool_name": None,
        "wait_condition": "new_evidence",
        "missing_inputs": [],
    }
    assert [t["tool"] for t in payload["tools"]] == [
        "manager_margin_evidence",
        "manager_margin_compute",
    ]
    assert payload["expected_results"] == ["result:margin_assessment"]
    encoded = json.dumps(payload)
    for identity in (TENANT, STORE, COMMITMENT, OWNER):
        assert identity not in encoded
    # The case appears only inside the opaque evidence reference the model must cite.
    assert encoded.count(CASE) == 1 and payload["facts"][0]["ref"] == f"manager-case:{CASE}"


def test_a_first_reassessment_may_have_no_previous_action():
    assert json.loads(_input(previous_action=None).model_payload())["previous_action"] is None


def test_the_digest_binds_the_case_version_basis_and_commitment():
    base = _input()
    assert base.digest == _input().digest
    assert base.digest != _input(case_version=5).digest
    assert base.digest != _input(commitment_id=OWNER).digest
    newer = (
        *base.basis,
        ManagerActionBasis("manager-event:e2", 1, NOW, NOW + timedelta(hours=1)),
    )
    assert base.digest != _input(basis=newer).digest


@pytest.mark.parametrize(
    "changes",
    [
        {"basis": ()},
        {"facts": (("manager-event:unknown", "근거 밖 사실"),)},
        {"tools": (ManagerToolOption("manager_margin_evidence", "read"),) * 2},
        {"expected_result_refs": ()},
        {"expires_at": NOW},
        {"case_version": 0},
        {"case_id": "case-1"},
        {"feature_id": "F99"},
        {"summary": "  "},
        {"basis": [ManagerActionBasis("manager-event:e1", 1, NOW, NOW + timedelta(hours=1))]},
    ],
)
def test_an_input_outside_its_bounds_is_rejected(changes):
    with pytest.raises(InvalidValue):
        _input(**changes)


def test_the_case_basis_is_required():
    other = (ManagerActionBasis("manager-event:e1", 1, NOW, NOW + timedelta(hours=1)),)
    with pytest.raises(InvalidValue):
        _input(basis=other, facts=())
