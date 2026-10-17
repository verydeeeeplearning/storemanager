"""위임 접수의 기능별 행동은 코드와 데이터베이스 검사가 같은 짝을 쓴다 (PLAN71 R2.1, RM-01).

접수를 막는 마지막 확인은 데이터베이스의 제약 trigger다. 이 trigger는 기능과 행동의 짝을 SQL에
따로 적어 두므로, 코드의 짝이 바뀌었는데 SQL이 그대로면 정상 접수가 모두 거부되고 반대로
SQL만 바뀌면 틀린 짝이 접수된다. 두 표가 어긋나면 이 시험이 발화한다.
"""

import re
from pathlib import Path

from src.domain.services.standing_acceptance import ACCEPT_ACTION_BY_FEATURE

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0317_p71_manager_inventory_observation.sql"
)
PAIR = re.compile(r"WHEN '(F\d{2})' THEN '([a-z_]+)'")


def sql_pairs(text):
    case = text[
        text.index("expected := CASE feature") : text.index("END;", text.index("CASE feature"))
    ]
    return dict(PAIR.findall(case))


def test_the_database_trigger_uses_the_same_feature_action_pairs_as_the_code():
    assert sql_pairs(MIGRATION.read_text(encoding="utf-8")) == dict(ACCEPT_ACTION_BY_FEATURE)


def test_the_sensor_fires_when_the_database_pair_drifts():
    """통제: SQL의 짝 하나를 바꾸면 위 비교가 달라진다. 비교가 아무것도 지키지 않는 일을 막는다."""
    text = MIGRATION.read_text(encoding="utf-8")
    drifted = text.replace("'F05' THEN 'accept_margin_work'", "'F05' THEN 'accept_schedule_work'")
    assert drifted != text
    assert sql_pairs(drifted) != dict(ACCEPT_ACTION_BY_FEATURE)
