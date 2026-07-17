from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.application.use_cases.phase2_foundations import build_eval_dataset
from src.domain.entities.phase2_foundations import EvalCandidate
from src.domain.errors import InvalidValue

pytestmark = pytest.mark.capability


def test_only_three_gate_redacted_candidates_enter_eval_dataset():
    tenant = "11111111-1111-1111-1111-111111111111"
    valid = EvalCandidate(
        tenant,
        "MON-03",
        "trace-1",
        "payload://input/1",
        "payload://output/1",
        True,
        True,
        True,
    )
    saved: list = []
    dataset = build_eval_dataset(
        tenant_id=tenant,
        capability="MON-03",
        tag="phase2-v1",
        as_of=datetime(2026, 7, 13, tzinfo=UTC),
        candidates=(valid,),
        snapshot_bytes=b'{"redacted":true}',
        persist=saved.append,
    )
    assert saved == [dataset]
    invalid = EvalCandidate(
        tenant,
        "MON-03",
        "trace-2",
        "payload://input/2",
        "payload://output/2",
        True,
        False,
        True,
    )
    with pytest.raises(InvalidValue, match="three gates"):
        build_eval_dataset(
            tenant_id=tenant,
            capability="MON-03",
            tag="blocked",
            as_of=datetime(2026, 7, 13, tzinfo=UTC),
            candidates=(invalid,),
            snapshot_bytes=b"redacted",
            persist=lambda _: pytest.fail("invalid candidate persisted"),
        )
