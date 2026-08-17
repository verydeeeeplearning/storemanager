"""인가 근거 테이블에는 **production writer** 가 있어야 한다 (회귀가드, 2026-08-17).

## 왜 생겼나

`tenant_memberships` 는 "이 사람이 이 테넌트에서 행동해도 되는가"의 근거다. `src/` 는 그
행을 **16곳에서 읽는데 한 곳에서도 쓰지 않았다.** 유일한 writer 가 배포 이미지에 들어가지
않는 `scripts/seed_local_dev.py` 였다.

결과: 실제로 가입한 사용자는 `tenants`·`users` 행만 얻고 멤버십은 영원히 없다. 그 행을
읽는 경로가 전부 **403** 이 된다 — 설정·동의·구성원·근태·스케줄·브리핑. 즉 **가입은 되는데
제품이 열리지 않는다.**

## 왜 아무도 못 봤나

소비자 쪽 통합 테스트가 하나같이 멤버십 행을 **손으로 심고** 시작한다
(`test_control_plane_api_pg.py::_seed` 등). 생산자 쪽에는 그 행을 만드는 코드가 없고,
소비자 쪽에는 그 행이 항상 있다. 양쪽 다 자기 자리에서는 옳은데 **이음매만 무검증**이었다.
E2E 는 `E2E_MOCK=1` 이라 백엔드에 닿지도 않는다.

## 이 센서의 범위

의도적으로 **좁다.** "읽지만 쓰지 않는 테이블"을 전부 훑는 넓은 형태를 먼저 시도했으나
`FROM`/`JOIN` 정규식이 Python `from X import` 와 산문까지 긁어 read-only 후보가 109개로
나왔다 — 그런 센서는 소음이 되고, 소음이 되면 mute 된다. 그래서 **인가 근거로 쓰이는
테이블만** 명시적으로 세고, 새 인가 테이블이 생기면 사람이 여기에 한 줄 더한다.
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"

# 행 하나가 곧 "행동해도 된다"는 판정 근거가 되는 테이블.
# 🔒 새 인가 테이블을 만들면 여기에 더한다 — 그 순간 writer 부재가 RED 로 드러난다.
_AUTHORIZATION_TABLES = ("tenant_memberships",)


def _python_sources() -> list[str]:
    return [
        path.read_text(encoding="utf-8", errors="ignore")
        for path in _SRC.rglob("*.py")
        if "__pycache__" not in path.parts
    ]


def _writes(table: str, sources: list[str]) -> int:
    # `INSERT INTO t`(생성) 과 `UPDATE t ... status='active'`(복구) 를 모두 writer 로 본다.
    pattern = re.compile(rf"\b(?:INSERT\s+INTO|UPDATE)\s+{re.escape(table)}\b", re.IGNORECASE)
    return sum(len(pattern.findall(text)) for text in sources)


def _reads(table: str, sources: list[str]) -> int:
    pattern = re.compile(rf"\b(?:FROM|JOIN)\s+{re.escape(table)}\b", re.IGNORECASE)
    return sum(len(pattern.findall(text)) for text in sources)


def test_every_authorization_table_has_a_production_writer() -> None:
    sources = _python_sources()
    missing = [table for table in _AUTHORIZATION_TABLES if _writes(table, sources) == 0]
    assert not missing, (
        f"{missing} 는 인가 근거인데 src/ 에 이 행을 만드는 코드가 없다. "
        "시드 스크립트는 배포 이미지에 들어가지 않으므로 writer 가 아니다 — "
        "실제 가입자는 이 행을 영영 얻지 못하고 관련 경로가 전부 403 이 된다."
    )


def test_the_sensor_is_not_vacuous() -> None:
    """🔒 공허한 통과 방지 — 대상 테이블이 실제로 인가에 쓰이고 있는지 확인한다.

    reader 가 0 이면 이 테이블은 더 이상 인가 근거가 아니고, 그렇다면 위 단언은
    아무것도 지키지 않으면서 초록으로 남는다. 그 상태가 되면 목록에서 빼야 한다.
    """
    sources = _python_sources()
    for table in _AUTHORIZATION_TABLES:
        assert _reads(table, sources) > 0, f"{table} 을 인가 근거로 읽는 곳이 없다"
