"""키 회전 상태를 말하는 세 자리가 서로 같은 것을 말하는가 (2026-09-05, CFG-1).

## 🔴 무엇이 어긋나 있었나

`.env.bak.20260815` 노출 대응에 대해 레포의 세 자리가 반대를 말했다.

| 자리 | 적혀 있던 것 |
|---|---|
| `docs/runbooks/key-rotation-20260815-leak.md:3` | **상태 미착수**, 체크박스 22개 전부 미체크 |
| `test/security/test_no_secret_files_tracked.py` | *"키 회전을 사용자가 먼저 끝냈다"* |
| `.gitignore` | *"키는 회전했고(사용자 확인 2026-09-04)"* |

런북을 연 사람은 미착수를, 센서를 연 사람은 완료를 읽는다. 어느 쪽이 참인지 레포 안에서
판정할 수 없었다. 회전이 실제로 끝나지 않았다면 노출된 `SUPABASE_SERVICE_ROLE_KEY`(RLS 우회,
전 매장 데이터 열람)가 유효한 채로 남는다. 반대로 끝났다면 런북이 남은 작업을 거짓으로
보고한다. 둘 다 나쁘고, **어느 쪽인지 모르는 것이 가장 나쁘다.**

## 🔒 이 센서가 보는 것

두 가지다.

첫째, **면제를 지운 것과 런북의 상태가 같은 방향인가.** `_KNOWN_TRACKED` 를 비우는 것은
런북이 *"회전이 끝난 뒤"* 에 하라고 지시한 단계다. 그 단계를 밟았는데 런북이 아직
`미착수` 라고 적으면 두 자리가 어긋난 것이다.

둘째, **체크박스가 확인 기록을 요구하는가.** 런북의 §검증은
*"옛 키로 호출이 거부되는 것"* 을 요구하고, *"새 키가 동작하는 것은 옛 키가 죽었다는 증거가
아니다"* 라고 못박는다. 즉 재발급과 거부 확인은 다른 문장이다. 체크만 채우고 확인 기록이
비어 있으면 이 런북은 자기신고가 된다.

⚠️ **회전 자체는 레포 안에서 잴 수 없다.** 외부 서비스 콘솔의 상태이기 때문이다. 여기서
   잡는 것은 *"회전했는가"* 가 아니라 *"레포의 여러 자리가 같은 것을 말하는가"* 하나다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_RUNBOOK = _ROOT / "docs" / "runbooks" / "key-rotation-20260815-leak.md"
_SECRET_SENSOR = _ROOT / "test" / "security" / "test_no_secret_files_tracked.py"

_CHECKED = "- [x] "
_UNCHECKED = "- [ ] "
_RECORD_HEADER = "### 확인 기록"
_RECORD_ROW = re.compile(r"^\|\s*20\d\d-\d\d-\d\d\s*\|")


def _runbook() -> str:
    return _RUNBOOK.read_text(encoding="utf-8")


def _exemption_is_empty() -> bool:
    """`_KNOWN_TRACKED` 가 비었는가. 비우는 것은 런북이 회전 뒤에 하라고 한 단계다."""
    source = _SECRET_SENSOR.read_text(encoding="utf-8")
    return "_KNOWN_TRACKED: frozenset[str] = frozenset()" in source


def _verification_rows(text: str) -> list[str]:
    """§확인 기록 표의 데이터 행. 날짜로 시작하는 행만 센다."""
    if _RECORD_HEADER not in text:
        return []
    tail = text.split(_RECORD_HEADER, 1)[1]
    return [line for line in tail.splitlines() if _RECORD_ROW.match(line.strip())]


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 파일을 못 읽으면 아래 규칙이 전부 공허하게 통과한다."""
    assert _RUNBOOK.exists(), f"{_RUNBOOK} 가 없다. 회전 런북이 정본이므로 경로를 고쳐라"
    assert _SECRET_SENSOR.exists(), f"{_SECRET_SENSOR} 가 없다"

    text = _runbook()
    boxes = text.count(_CHECKED) + text.count(_UNCHECKED)
    assert boxes >= 20, f"런북에서 체크박스를 {boxes}개만 읽었다. 문서 형식이 바뀌었다"
    assert "_KNOWN_TRACKED" in _SECRET_SENSOR.read_text(encoding="utf-8"), (
        "시크릿 센서에서 면제 집합 이름을 못 찾는다. 이 대조의 전제가 사라졌다."
    )


def test_the_record_reader_is_not_blind() -> None:
    """🔒 음성·양성 대조. 표 판정이 늘 0이면 아래 규칙이 모든 체크를 막는다."""
    planted = "### 확인 기록\n\n| 날짜 | 대상 |\n|---|---|\n| 2026-01-02 | A 묶음 |\n"
    assert len(_verification_rows(planted)) == 1, "심어 둔 확인 기록을 못 읽는다"
    assert _verification_rows("### 확인 기록\n\n| 날짜 | 대상 |\n|---|---|\n") == [], (
        "머리글만 있는 빈 표를 기록으로 센다"
    )
    assert _verification_rows("확인 기록이 없는 문서다") == [], "없는 절에서 기록을 만든다"


def test_the_runbook_status_agrees_with_the_exemption_being_removed() -> None:
    """🚨 **정본 RED**: 회전 뒤 단계를 밟아 놓고 런북이 미착수라고 적으면 안 된다.

    `_KNOWN_TRACKED` 를 비우는 것은 런북 §E 가 *"회전이 끝난 뒤"* 에 하라고 지시한 단계다.
    그 단계를 밟았는데 머리말이 `미착수` 면, 런북을 연 사람과 센서를 연 사람이 반대를 읽는다.
    """
    text = _runbook()
    header = text.split("## 왜 지금인가", 1)[0]
    claims_not_started = "**상태** 미착수" in header

    assert not (_exemption_is_empty() and claims_not_started), (
        "`_KNOWN_TRACKED` 는 비었는데 런북 머리말은 아직 `미착수` 라고 적는다. "
        "면제를 비우는 것은 런북 §E 가 회전 뒤에 하라고 한 단계이므로 두 자리가 어긋난다. "
        "실제 상태로 머리말을 고치거나, 면제를 되살려라."
    )


def test_checked_boxes_are_backed_by_a_verification_record() -> None:
    """🚨 **정본 RED**: 체크만 채우고 확인 기록이 없으면 자기신고다.

    런북 §검증은 *"옛 키로 호출이 거부되는 것"* 을 요구하고 *"새 키가 동작하는 것은 옛 키가
    죽었다는 증거가 아니다"* 라고 못박는다. 재발급과 거부 확인은 다른 문장이므로, 체크가
    있으면 그 문장을 누가 언제 확인했는지도 있어야 한다.
    """
    text = _runbook()
    checked = text.count(_CHECKED)
    rows = _verification_rows(text)

    assert not (checked and not rows), (
        f"런북에 체크된 항목이 {checked}개인데 §확인 기록 표가 비어 있다. "
        "재발급과 '옛 키로 호출이 거부된다' 는 다른 문장이다. 확인한 날짜·대상·사람·결과를 "
        "적어라. 아직 확인하지 않았다면 체크를 지우는 쪽이 맞다."
    )


def test_the_runbook_still_owns_the_progress() -> None:
    """🔒 **전제 고정.** 런북이 스스로 정본이라고 선언하는 문장이 사라지면 이 대조가 무너진다.

    다른 자리가 진행 상황을 소유하기 시작했다면 이 센서가 보는 곳이 틀린 것이므로,
    그 사실을 여기서 먼저 알아야 한다.
    """
    assert "이 문서의 체크박스가 곧 진행 상황이다" in _runbook(), (
        "런북이 더 이상 '체크박스가 곧 진행 상황' 이라고 선언하지 않는다. "
        "진행 상황의 정본이 옮겨졌다면 이 센서가 보는 자리도 함께 옮겨라."
    )
