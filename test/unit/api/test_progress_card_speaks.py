"""run 카드가 **누구의 말을 하는가** (PLAN_60 P4 · 진단 A9).

관통 경로는 `test/integration/test_briefing_agent_notification_pg.py` 가 본다. 여기서는
그 카드를 조립하는 함수 하나만 떼어 **우선순위**를 고정한다 — 실 PG 로 재현하기에는
비싼 상태(재시도 소진)가 섞여 있고, 그 상태가 정확히 위험한 자리이기 때문이다.

## 🥇 무엇이 걸려 있나

`takeover`(재시도 소진 · 사람 개입 필요)는 **진행 보고가 아니라 안전 신호**다. 에이전트가
낙관적인 한 줄을 그 자리에 얹으면 점주는 멈춰야 할 때 멈추지 않는다.

🔒 그렇다고 에이전트의 말을 **버리지도** 않는다 — 제목 자리를 내주지 않을 뿐이고,
`agent_work_summary` 로는 남는다. 버리는 쪽으로 고치면 A9 를 절반만 고친 것이 된다.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from src.infrastructure.api.manager import _progress_item

_NOW = datetime(2026, 8, 29, 9, 0, tzinfo=UTC)
_TITLE = "재고가 사흘 뒤 떨어집니다"
_BODY = "원두 소비 속도가 지난주보다 빨라 목요일 오전에 소진됩니다."
_GENERIC_TITLE = "자동으로 처리하고 있습니다"
_TAKEOVER_TITLE = "직접 확인이 필요합니다"


def _row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "run_id": "51000000-0000-0000-0000-000000000001",
        "store_id": "52000000-0000-0000-0000-000000000001",
        "store_name": "성수 1호점",
        "capability_id": "mon03",
        "run_status": "running",
        "run_version": 1,
        "run_updated_at": _NOW - timedelta(minutes=3),
        "approval_status": None,
        "approval_created_at": None,
        "approval_id": None,
        "consumed_at": None,
        "outbox_id": None,
        "outbox_status": None,
        "outbox_created_at": None,
        "driver_status": None,
        "driver_created_at": None,
        "has_normalized_receipt": None,
        "agent_note_title": None,
        "agent_note_body": None,
    }
    row.update(overrides)
    return row


def test_the_card_speaks_the_agent_words_when_there_are_any() -> None:
    """🚨 본문 — 알림이 있으면 카드가 그 말을 한다."""
    item = _progress_item(_row(agent_note_title=_TITLE, agent_note_body=_BODY), _NOW)

    assert item.title == _TITLE
    assert item.one_line_impact == _BODY
    assert item.agent_work_summary == _BODY


def test_without_a_note_the_card_keeps_the_generic_wording() -> None:
    """🔒 양성 대조 — 없으면 종전 문구. 이게 없으면 위 단언이 공허하다."""
    item = _progress_item(_row(), _NOW)

    assert item.title == _GENERIC_TITLE
    assert "아직 밖으로 나간 것은 없습니다" in item.one_line_impact


def test_a_half_written_note_does_not_half_replace_the_card() -> None:
    """⚠️ 제목만 있고 본문이 없으면 **둘 다** 쓰지 않는다.

    🔴 한쪽만 갈아끼우면 카드가 *"재고가 사흘 뒤 떨어집니다 / 아직 밖으로 나간 것은
    없습니다"* 처럼 **서로 무관한 두 문장**이 된다. DB CHECK 가 이 조합을 막지만,
    조립 쪽도 스스로 성립해야 한다 — 제약은 나중에 완화될 수 있다.
    """
    only_title = _progress_item(_row(agent_note_title=_TITLE), _NOW)
    only_body = _progress_item(_row(agent_note_body=_BODY), _NOW)

    assert only_title.title == _GENERIC_TITLE
    assert only_body.title == _GENERIC_TITLE


def test_the_safety_wording_outranks_the_agent() -> None:
    """🥇 **재시도 소진 카드는 에이전트가 덮지 못한다.**

    낙관적인 진행 문구가 이 자리를 대신하면 점주는 멈춰야 할 때 멈추지 않는다.
    """
    item = _progress_item(
        _row(
            outbox_status="dead_letter",
            outbox_created_at=_NOW - timedelta(minutes=2),
            agent_note_title=_TITLE,
            agent_note_body=_BODY,
        ),
        _NOW,
    )

    assert item.title == _TAKEOVER_TITLE, (
        "에이전트의 문구가 안전 신호를 덮었다 — 이 카드는 '확인하라'는 뜻이어야 한다"
    )
    assert item.one_line_impact == "자동 재시도를 멈추고 확인을 기다립니다."
    # 🔒 그래도 **말 자체는 남는다.** 여기까지 지워지면 A9 를 절반만 고친 것이다.
    assert item.agent_work_summary == _BODY
