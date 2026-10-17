"""P71-R 결정 1: 반복 책임의 회차 child Case는 점주 확인 없이 완료 계약으로 resolved가 된다.

계약 값이 어떻게 만들어졌든(예전에 접수된 snapshot 포함) 회차 child의 완료는 점주 확인을
요구하지 않는다. 회차가 아닌 업무는 이전처럼 점주 확인이 없으면 완료되지 않는다.
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from src.domain.errors import IllegalTransition
from src.domain.value_objects.manager import CaseLifecycle
from test.unit.infrastructure.test_manager_agent_followups import completion_adapter, context


def _as_round(adapter):
    adapter.source = replace(adapter.source, round=SimpleNamespace(round_id="round-witness"))
    return adapter


def test_a_round_child_resolves_from_the_source_fact_even_if_its_contract_names_the_owner():
    adapter = _as_round(completion_adapter(human=True))
    result = adapter.complete_case(
        context(adapter), adapter.source.current_case.case_id, "complete"
    )
    assert result.lifecycle is CaseLifecycle.RESOLVED
    assert adapter.saved["complete"]["terminal"] is True


def test_a_round_child_still_needs_the_current_source_fact():
    adapter = _as_round(completion_adapter(human=True, available=False))
    with pytest.raises(IllegalTransition, match="fact"):
        adapter.complete_case(context(adapter), adapter.source.current_case.case_id, "complete")
    assert adapter.saved == {}


def test_a_work_that_is_not_a_round_keeps_requiring_the_owner_confirmation():
    adapter = completion_adapter(human=True)
    assert adapter.source.round is None
    with pytest.raises(IllegalTransition, match="human_attestation"):
        adapter.complete_case(context(adapter), adapter.source.current_case.case_id, "complete")
