"""전선 방어가 계층과 사용량 필드를 검사한다 (PLAN_71 P71-C08).

C03 의 전선 방어는 본문 키를 허용 목록으로 제한했다. C08 은 `trace_id`, `parent_run_id`,
`dotted_order`, `extra.metadata.usage_metadata` 를 허용 목록에 넣었다. 그 필드가 새 우회로가 되지
않도록 위조된 값을 SDK 로 직접 보내 보고 전송 계층에 닿지 않는지 본다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from src.infrastructure.observability.langsmith_sink import build_langsmith_span_sink

from test.support.trace_sink_kit import FakeTransport, settings

pytestmark = [pytest.mark.security]

NOW = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
STAMP = NOW.strftime("%Y%m%dT%H%M%S%fZ")


def _client():
    transport = FakeTransport()
    sink = build_langsmith_span_sink(settings(), worker=False, transport=transport)
    return sink.exporter, transport


def _ids():
    return uuid.uuid4(), uuid.uuid4()


def _send(**fields):
    exporter, transport = _client()
    run = uuid.uuid4()
    base = dict(
        id=run, project_name=settings().project, start_time=NOW, extra={"metadata": {}}, tags=[]
    )
    base.update(fields)
    try:
        exporter.client.create_run("x", {}, "chain", **base)
    except Exception:  # noqa: BLE001 - 막히면 예외가 난다. 아래에서 막힌 이유를 본다.
        pass
    return exporter.guard.blocked, transport.requests, run


def test_a_consistent_hierarchy_passes() -> None:
    root, child = _ids()
    root_seg = f"{STAMP}{root}"
    blocked, sent, _ = _send(
        id=child,
        trace_id=root,
        parent_run_id=root,
        dotted_order=f"{root_seg}.{STAMP}{child}",
    )
    assert blocked == [] and len(sent) == 1


@pytest.mark.parametrize(
    "case",
    [
        "wrong_trace",
        "wrong_parent",
        "last_segment_is_not_me",
        "garbage",
        "orphan_parent",
        "no_dotted",
    ],
)
def test_a_forged_hierarchy_never_reaches_the_wire(case: str) -> None:
    root, child = _ids()
    other = uuid.uuid4()
    fields = {
        "wrong_trace": dict(
            trace_id=other, parent_run_id=root, dotted_order=f"{STAMP}{root}.{STAMP}{child}"
        ),
        "wrong_parent": dict(
            trace_id=root, parent_run_id=other, dotted_order=f"{STAMP}{root}.{STAMP}{child}"
        ),
        "last_segment_is_not_me": dict(
            trace_id=root, parent_run_id=root, dotted_order=f"{STAMP}{root}.{STAMP}{other}"
        ),
        "garbage": dict(trace_id=root, parent_run_id=root, dotted_order="x.y"),
        "orphan_parent": dict(trace_id=child, parent_run_id=root, dotted_order=f"{STAMP}{child}"),
        "no_dotted": dict(trace_id=root, parent_run_id=root),
    }[case]
    blocked, sent, _ = _send(id=child, **fields)

    assert sent == [] and blocked and blocked[0] == ("hierarchy_not_valid",)


@pytest.mark.parametrize(
    "usage",
    [
        {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3, "total_cost": 0.1},
        {"input_tokens": "12"},
        {"input_tokens": -1},
        {"input_tokens": True},
        {"input_tokens": 1.5},
        {"note": 1},
        {},
        "12",
    ],
)
def test_usage_metadata_has_exactly_three_integer_keys(usage) -> None:
    blocked, sent, _ = _send(extra={"metadata": {"usage_metadata": usage}})

    assert sent == [] and blocked
    assert ("usage_metadata_not_valid",) in blocked


def test_a_valid_usage_object_is_not_blocked_by_the_token_key_rule() -> None:
    blocked, sent, _ = _send(
        extra={
            "metadata": {
                "usage_metadata": {"input_tokens": 5, "output_tokens": 6, "total_tokens": 11}
            }
        }
    )
    assert blocked == [] and len(sent) == 1


def test_the_usage_exemption_does_not_exempt_a_secret_placed_beside_it() -> None:
    """usage_metadata 를 빼고 검사하는 것이 나머지 metadata 의 민감 키 검사를 끄면 안 된다."""
    blocked, sent, _ = _send(
        extra={
            "metadata": {
                "usage_metadata": {"input_tokens": 5},
                "api_token": "x",
            }
        }
    )
    assert sent == [] and blocked


def test_a_token_key_outside_usage_metadata_is_still_a_sensitive_key() -> None:
    blocked, sent, _ = _send(extra={"metadata": {"input_tokens": 5}})
    assert sent == [] and blocked
