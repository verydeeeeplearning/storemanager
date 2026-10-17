"""위임 근거로 제안을 접수하는 규칙 (PLAN71 R2.1, RM-01).

## 무엇을 고정하나

- 접수 행동은 기능(F03, F05, F06)마다 하나이고 위임 목록에 있다. 점주가 말로 위임할 수 있어야
  하고, 소비 경로가 읽는 행동만 올린다.
- 묶음의 모든 항목이 위임되어야 접수한다. 한 목표의 항목을 일부만 접수하면 목표가 반쪽으로 남는다.
- 금지가 위임보다 이긴다. 기존 정책 합성과 같은 방향이다.
- 지원하지 않는 기능과 빈 묶음은 접수하지 않는다. 근거가 없는 항목을 접수하지 않는다.
- 접수 근거는 사람 검토와 위임 둘뿐이다. 위임으로 접수한 것이 사람이 검토한 것으로 읽히지 않게 한다.
"""

import pytest
from src.domain.entities.operating_instruction import SUPPORTED_DELEGATIONS
from src.domain.errors import InvalidValue
from src.domain.services.standing_acceptance import (
    ACCEPT_ACTION_BY_FEATURE,
    AcceptanceBasis,
    StandingAcceptanceRefusal,
    decide_standing_acceptance,
)

GRANT = ACCEPT_ACTION_BY_FEATURE["F06"]
MARGIN = ACCEPT_ACTION_BY_FEATURE["F05"]
SCHEDULE = ACCEPT_ACTION_BY_FEATURE["F03"]


def decide(features, allowed=None, forbidden=None):
    return decide_standing_acceptance(
        features,
        allowed_by_feature=allowed or {},
        forbidden_by_feature=forbidden or {},
    )


def test_each_kernel_feature_has_its_own_acceptance_action():
    assert set(ACCEPT_ACTION_BY_FEATURE) == {"F03", "F05", "F06", "F07"}
    assert len(set(ACCEPT_ACTION_BY_FEATURE.values())) == 4


def test_every_acceptance_action_is_a_supported_delegation_for_its_feature():
    for feature, action in ACCEPT_ACTION_BY_FEATURE.items():
        supported = SUPPORTED_DELEGATIONS[action]
        assert (supported.action, supported.feature_id) == (action, feature)
        assert supported.label


def test_the_two_acceptance_bases_are_distinct_names():
    assert {AcceptanceBasis.HUMAN_REVIEW.value, AcceptanceBasis.STANDING_DELEGATION.value} == {
        "human_review",
        "standing_delegation",
    }


def test_a_delegated_feature_is_accepted_and_names_the_action_it_relied_on():
    decision = decide(["F06"], allowed={"F06": [GRANT]})
    assert decision.accepted and decision.refusal is None
    assert decision.actions == (GRANT,)


def test_no_delegation_means_a_human_reviews_the_draft():
    decision = decide(["F06"])
    assert not decision.accepted and decision.refusal is StandingAcceptanceRefusal.NOT_DELEGATED


def test_a_prohibition_wins_over_a_delegation():
    decision = decide(["F06"], allowed={"F06": [GRANT]}, forbidden={"F06": [GRANT]})
    assert not decision.accepted and decision.refusal is StandingAcceptanceRefusal.PROHIBITED


def test_one_undelegated_item_keeps_the_whole_batch_as_drafts():
    decision = decide(["F06", "F05"], allowed={"F06": [GRANT]})
    assert not decision.accepted and decision.refusal is StandingAcceptanceRefusal.NOT_DELEGATED


def test_a_delegation_for_another_feature_does_not_cover_this_one():
    decision = decide(["F06"], allowed={"F05": [MARGIN], "F06": [MARGIN]})
    assert not decision.accepted and decision.refusal is StandingAcceptanceRefusal.NOT_DELEGATED


def test_several_items_of_one_feature_rely_on_one_action_once():
    decision = decide(["F06", "F06", "F05"], allowed={"F06": [GRANT], "F05": [MARGIN]})
    assert decision.accepted and decision.actions == tuple(sorted({MARGIN, GRANT}))


def test_an_unsupported_feature_is_never_accepted_by_delegation():
    decision = decide(["F09"], allowed={"F09": ["anything"]})
    assert not decision.accepted
    assert decision.refusal is StandingAcceptanceRefusal.UNSUPPORTED_FEATURE


def test_an_empty_batch_is_a_contract_error():
    with pytest.raises(InvalidValue):
        decide([])
