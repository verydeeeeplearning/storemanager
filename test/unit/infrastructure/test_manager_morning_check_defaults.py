"""기본 아침 점검은 전역 기능 플래그가 꺼진 상태가 기본이다.

P71-R 사용자 결정 4(2026-10-10 1차)는 '근거 확인 전까지 꺼 두고 시각은 09:30 KST 고정'이었다.
같은 날 2차 결정 D2-10이 시각·월 비용 한도·근거 확인을 점주가 설정 화면에서 직접 정하도록
바꿨으므로, 09:30 고정과 '변경 요청에 시각을 담을 수 없음'을 고정하던 시험 두 개는 지웠다.
점주가 정하는 시각의 규칙(05:00~11:30, 30분 단위, 다음 한국 날짜부터 적용, 켜지 않은 매장은
열지 않음)은 `test/unit/domain/test_manager_morning_check.py`와 PG 시험이 고정한다.

이 파일은 여전히 유효한 부분만 고정한다. 전역 플래그는 '기능 제공 여부'이며 기본값이 꺼짐이다.
배포 파일이 근거 확인 없이 기능을 켜지 못한다.
"""

import re
from pathlib import Path

from src.infrastructure.composition import manager_agent

ROOT = Path(__file__).resolve().parents[3]
FLAG = "MANAGER_MORNING_CHECK_ENABLED"
_TRUTHY = re.compile(r"^\s*(1|true|on|yes)\s*$", re.IGNORECASE)


def test_the_documented_default_is_off():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    values = [line.split("=", 1)[1] for line in lines if line.startswith(f"{FLAG}=")]
    assert values == ["false"], "the example environment must keep the morning check off"


def test_no_deployment_file_turns_the_morning_check_on():
    scanned = []
    for folder in ("deploy", "infra", ".github"):
        for path in (ROOT / folder).rglob("*"):
            if not path.is_file() or path.stat().st_size > 2_000_000:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            scanned.append(path)
            for line in text.splitlines():
                if FLAG in line:
                    value = re.split(r"[=:]", line, maxsplit=1)[-1].strip().strip("'\"")
                    assert not _TRUTHY.match(value), f"{path} turns the morning check on"
    assert scanned, "the scan must have read deployment files"


def test_an_unset_or_blank_flag_stays_off(monkeypatch):
    for value in (None, "", "false", "0", "off"):
        if value is None:
            monkeypatch.delenv(FLAG, raising=False)
        else:
            monkeypatch.setenv(FLAG, value)
        assert manager_agent.morning_check_enabled() is False, value
