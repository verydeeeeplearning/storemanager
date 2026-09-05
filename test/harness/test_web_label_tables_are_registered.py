"""웹 라벨 표가 **어떤 센서의 시야에도 없는 채로 늘어나지 않게** 한다 (2026-09-05, ARCH-7).

## 🔴 무엇이 없었나

`web/` 은 백엔드 enum 값을 사람 말로 옮기는 라벨 표를 86개 갖고 있다(실측 2026-09-05).
그중 **27개**는 `test/` 어디에서도 이름이 나오지 않는다. 즉 그 표들이 계약과 어긋나도
아무것도 발화하지 않는다.

이 어긋남의 증상이 특히 조용하다. `test_contract_enum_label_parity.py` 머리말이 이미
적어 둔 대로, 라벨 키가 틀리면 **그 값이 올 때만 영문 은어가 한 줄** 샌다. 화면은 정상으로
보이고, 그 한 줄을 본 사람은 자기가 모르는 용어라고 생각한다.

## 🔒 이 센서가 보는 것

**개수를 고정한다.** 지금 있는 27개를 등재하고 28번째를 막는다. 전수 등재를 요구하지
않는 이유는 27개를 한 번에 센서로 옮기는 것이 이 감사의 범위를 넘고, 그 크기가 착수를
미루게 하기 때문이다. 반대로 증가를 막는 것은 값이 싸고 즉시 효과가 있다.

⚠️ **"센서가 이름을 안다" 는 "센서가 그 표를 검사한다" 와 다르다.** 여기서 재는 것은
   시야이지 검사 품질이 아니다. 이름조차 없으면 검사도 없지만, 이름이 있다고 검사가
   충분한 것은 아니다. 품질은 `test_contract_enum_label_parity.py` 같은 개별 센서가 본다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_WEB = _ROOT / "web"
_TEST = _ROOT / "test"
_SELF = Path(__file__).name

# `const X_LABEL: Record<...>` · `export const X_LABELS = {...}`
_LABEL_TABLE = re.compile(r"(?:^|\s)(?:export\s+)?const\s+([A-Z][A-Z0-9_]*(?:LABEL|LABELS))\b")

_SKIPPED_DIRECTORIES = frozenset({"node_modules", ".next", "out", "coverage"})

#: 🔒 실측 2026-09-05: 라벨 표 86개 중 27개가 `test/` 어디에서도 이름이 나오지 않는다.
#:    상한이지 목표가 아니다. **줄이는 것이 목표**이고 늘리는 것은 막는다.
_UNSENSORED_TABLE_CEILING = 27


def _label_tables() -> dict[str, str]:
    """`web/` 이 선언한 라벨 표 이름 → 처음 나온 파일.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 함수**를 부르게 하기 위해서다.
    """
    found: dict[str, str] = {}
    for path in sorted(_WEB.rglob("*.ts")) + sorted(_WEB.rglob("*.tsx")):
        if _SKIPPED_DIRECTORIES & set(path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in _LABEL_TABLE.finditer(text):
            found.setdefault(match.group(1), path.relative_to(_ROOT).as_posix())
    return found


def _names_the_sensors_know() -> set[str]:
    """`test/` 안에서 이름이 등장하는 라벨 표.

    ⚠️ 이 파일 자신은 제외한다. 아래 실패 메시지가 표 이름을 그대로 찍게 되면, **보고하는
       행위 자체가** 그 표를 "센서가 안다" 로 만든다. 같은 함정을 이 레포에서 두 번 밟았다
       (`test_env_key_parity` 의 `_SELF`, 그리고 죽은 키 사유를 계획서에 적었을 때).
    """
    blob: list[str] = []
    for path in sorted(_TEST.rglob("*.py")):
        if "__pycache__" in path.parts or path.name == _SELF:
            continue
        blob.append(path.read_text(encoding="utf-8", errors="replace"))
    text = "\n".join(blob)
    return {name for name in _label_tables() if name in text}


def test_the_table_scan_actually_finds_tables() -> None:
    """🔒 양성 대조. 표를 못 찾으면 아래 규칙이 *"미등재 0"* 으로 공허하게 통과한다."""
    tables = _label_tables()
    assert len(tables) >= 70, f"라벨 표를 {len(tables)}개만 찾았다. 선언 형식이 바뀌었다"
    assert "LIST_STATE_LABEL" in tables, (
        "이미 센서가 보고 있는 표 하나조차 못 찾는다 - 파서가 깨졌다."
    )


def test_the_table_pattern_is_not_indiscriminate() -> None:
    """🔒 음성 대조. 아무 상수나 라벨 표로 세면 상한이 의미를 잃는다."""
    assert _LABEL_TABLE.findall("const LIST_STATE_LABEL: Record<string, string> = {}") == [
        "LIST_STATE_LABEL"
    ]
    assert _LABEL_TABLE.findall("export const STATUS_LABELS = {}") == ["STATUS_LABELS"]
    assert _LABEL_TABLE.findall("const MAX_ROWS = 10") == [], "라벨이 아닌 상수를 센다"
    assert _LABEL_TABLE.findall("const labelFor = (x) => x") == [], "함수를 표로 센다"


def test_the_sensor_coverage_probe_is_not_blind() -> None:
    """🔒 양성·음성 대조. 탐침이 늘 비면 미등재 수가 전체와 같아져 상한이 곧 깨진다."""
    known = _names_the_sensors_know()
    assert len(known) >= 40, f"센서가 아는 표를 {len(known)}개만 찾았다. `test/` 탐색이 깨졌다"
    assert "LIST_STATE_LABEL" in known, (
        "`test_contract_enum_label_parity.py` 가 보는 표를 모른다고 판정한다."
    )


def test_no_new_label_table_lands_outside_every_sensor() -> None:
    """🚨 **정본 RED**: 어떤 센서도 이름을 모르는 라벨 표가 늘면 안 된다.

    🔴 실측 2026-09-05(ARCH-7). 86개 중 27개가 `test/` 어디에도 이름이 없다. 그 표가
       계약과 어긋나면 화면은 정상으로 보이고 **그 값이 올 때만 영문 은어가 한 줄** 샌다.
       사용자는 자기가 모르는 용어라고 생각하고, 개발자는 그 화면을 볼 일이 없다.

    상한을 넘으면 할 일은 둘 중 하나다. 새 표를 기존 parity 센서의 대조 목록에 넣거나,
    그 표가 왜 계약과 무관한지 확인하고 이 상한을 근거와 함께 올린다.
    """
    tables = _label_tables()
    unsensored = sorted(set(tables) - _names_the_sensors_know())

    assert len(unsensored) <= _UNSENSORED_TABLE_CEILING, (
        f"센서 시야 밖의 라벨 표가 {len(unsensored)}개로 늘었다"
        f"(상한 {_UNSENSORED_TABLE_CEILING}). 새로 생긴 것: "
        + ", ".join(f"{name}({tables[name]})" for name in unsensored[:10])
        + ". 기존 parity 센서의 대조 목록에 넣어라."
    )


def test_the_ceiling_does_not_drift_far_above_reality() -> None:
    """🚨 **정본 RED**: 등재를 줄였는데 상한이 그대로면 그만큼 다시 늘 수 있다.

    🔴 같은 실패를 이 세션에서 보안 게이트 하한에서 한 번 봤다(TST-7: 기준선이 실측보다
       78건 뒤처져 그만큼의 감소를 못 봤다). 상한 규칙은 스스로 낡고, 낡은 만큼 약해진다.
    """
    unsensored = len(set(_label_tables()) - _names_the_sensors_know())
    slack = _UNSENSORED_TABLE_CEILING - unsensored
    assert slack <= 5, (
        f"상한 {_UNSENSORED_TABLE_CEILING} 이 실측 {unsensored} 보다 {slack} 만큼 높다. "
        "표를 센서에 넣었다면 상한도 실측으로 내려라 - 그러지 않으면 그만큼 다시 는다."
    )
