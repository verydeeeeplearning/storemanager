"""checkpoint thread_id 규약 — DB 파서와 파이썬이 같은 판정을 한다.

PLAN: PLAN_27 A.11 · PLAN_39 M0.4 · PLAN_45 Phase 2

`storeos_checkpoint_thread_tenant(text)`(0028 마이그레이션)가 파싱에 실패하면 checkpoint
RLS가 write를 거부한다. 종전 생산자는 `graph_driver._thread_id`였고 에이전트 층과 함께
사라졌다. 도너는 `thread_id = case_id`(단일 값)를 쓰므로 **접합 시 반드시 변환**해야 하고,
그 변환 규약이 여기 고정된다.
"""

from __future__ import annotations

import uuid

import pytest
from src.domain.services.checkpoint_safety import (
    checkpoint_thread_id,
    parse_checkpoint_thread_id,
)

# 대소문자 정규화를 실제로 검사하려면 hex 문자가 있는 UUID 여야 한다.
_TENANT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeffff0011"
_RUN = "22222222-2222-2222-2222-222222222222"


def test_thread_id_is_two_canonical_uuids_joined_by_a_colon() -> None:
    assert checkpoint_thread_id(_TENANT, _RUN) == f"{_TENANT}:{_RUN}"


def test_non_canonical_input_is_normalised_before_it_reaches_the_database() -> None:
    """대문자·중괄호·URN 표기를 받아도 DB가 받아들이는 형태로 정규화한다."""
    variants = (
        _TENANT.upper(),
        f"{{{_TENANT}}}",
        f"urn:uuid:{_TENANT}".replace("urn:uuid:", ""),
        _TENANT.replace("-", ""),
    )
    for variant in variants:
        assert checkpoint_thread_id(variant, _RUN) == f"{_TENANT}:{_RUN}"


@pytest.mark.parametrize(
    ("tenant", "run"),
    [
        ("not-a-uuid", _RUN),
        (_TENANT, "not-a-uuid"),
        ("", _RUN),
        (None, _RUN),
        (f"{_TENANT}:extra", _RUN),
    ],
    ids=["bad_tenant", "bad_run", "empty", "none", "colon_in_part"],
)
def test_non_uuid_parts_fail_loudly_at_construction(tenant: object, run: object) -> None:
    """형식 위반은 **생산 시점에** 터진다 — DB에서 RLS 거부로 발견되면 늦다."""
    with pytest.raises(ValueError, match="must be a UUID"):
        checkpoint_thread_id(tenant, run)  # type: ignore[arg-type]


def test_round_trip() -> None:
    assert parse_checkpoint_thread_id(checkpoint_thread_id(_TENANT, _RUN)) == (_TENANT, _RUN)


@pytest.mark.parametrize(
    "thread_id",
    [
        _RUN,  # 도너 방식: case_id 단일 값 — 골격에서는 거부된다
        f"{_TENANT}:{_RUN}:extra",
        f"not-a-uuid:{_RUN}",
        f"{_TENANT}:not-a-uuid",
        f" {_TENANT}:{_RUN}",
        f"{_TENANT.upper()}:{_RUN}",  # DB 파서는 canonical 표기가 아니면 거부한다
        "",
        None,
        123,
    ],
    ids=[
        "donor_case_id_only",
        "three_parts",
        "bad_tenant",
        "bad_run",
        "leading_space",
        "uppercase",
        "empty",
        "none",
        "int",
    ],
)
def test_parser_rejects_everything_the_database_rejects(thread_id: object) -> None:
    """파이썬 파서가 DB 파서보다 관대하면 안 된다 — 관대하면 런타임에서 터진다."""
    assert parse_checkpoint_thread_id(thread_id) is None


def test_donor_case_id_needs_an_explicit_pairing_rule() -> None:
    """도너의 `thread_id = case_id`는 그대로는 통과하지 못한다.

    이 테스트가 PLAN_45 Phase 2의 접합 요구를 고정한다 — 도너 case_id를 checkpoint
    thread로 쓰려면 **소속 tenant와 run을 명시적으로 짝지어야** 한다.
    """
    case_id = str(uuid.uuid4())

    assert parse_checkpoint_thread_id(case_id) is None  # 단일 값은 거부

    paired = checkpoint_thread_id(_TENANT, case_id)  # run_id 자리에 case_id를 놓는 규약
    assert parse_checkpoint_thread_id(paired) == (_TENANT, case_id)
