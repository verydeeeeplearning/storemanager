"""공유 심볼이 native 소유 모듈에 있는지 확인한다 (B0). 옛 위치 모듈은 삭제되었다."""

from __future__ import annotations

import importlib

import pytest

_OWNERS = (
    # (새 소유 모듈, 심볼). 옛 모듈은 PLAN70 8.4(p8c, p8c2)에서 지웠으므로 재수출 대조는 없다.
    ("src.infrastructure.persistence.manager_intent_codecs", "decode_intent_payload"),
    ("src.infrastructure.persistence.manager_intent_codecs", "decode_intent_draft"),
    ("src.infrastructure.persistence.manager_accepted_snapshots", "decode_accepted_snapshot"),
    ("src.domain.services.manager_workload_catalog", "MANAGER_RESULT_FACTS"),
)


@pytest.mark.parametrize(("owner", "name"), _OWNERS)
def test_shared_symbol_lives_in_its_native_owner(owner: str, name: str) -> None:
    assert getattr(importlib.import_module(owner), name) is not None


def test_result_fact_table_is_a_domain_constant() -> None:
    """`MANAGER_RESULT_FACTS`는 domain 계층에 있고 값은 바뀌지 않는다."""
    from src.domain.services.manager_workload_catalog import MANAGER_RESULT_FACTS

    assert dict(MANAGER_RESULT_FACTS) == {
        "F03": "result:staffing_assessment",
        "F05": "result:margin_assessment",
        "F06": "result:grant_assessment",
        "F07": "result:inventory_assessment",
    }
    with pytest.raises(TypeError):
        MANAGER_RESULT_FACTS["F99"] = "result:x"  # type: ignore[index]


@pytest.mark.parametrize(
    "name", ["work_evidence_business_dates", "draft_business_dates", "_WORK_EVIDENCE_PREFIX"]
)
def test_the_work_evidence_readers_are_gone_from_the_codecs(name: str) -> None:
    """업무 근거 표를 읽던 함수는 표와 함께 지웠다(migration 0292). 영업일은 native 선언이 채운다"""
    codecs = importlib.import_module("src.infrastructure.persistence.manager_intent_codecs")
    assert not hasattr(codecs, name)
