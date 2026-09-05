"""`e2e/` 가 읽는 환경 변수가 템플릿에 적혀 있는가 (2026-09-05, CFG-7).

## 🔴 무엇이 없었나

`e2e/` TypeScript 가 `process.env` 로 15개 키를 읽는데, 실측 2026-09-04 기준 그중 **14개**가
루트 `.env.example` 에도 `web/.env.example` 에도 없었다. 즉 그 노브들은 코드를 읽은 사람만
안다.

그중 둘이 특히 나쁘다. `QA_MAX_REAL_CALLS`(기본 40)와 `QA_MAX_REAL_USD`(기본 3)는 **실
provider 호출의 비용 상한**이다. 존재를 모르면 상한을 조정할 수 없고, 그러면 기본값이 곧
정책이 된다. 정책을 고른 적이 없는데 정책이 서 있는 상태다.

## 🔒 이 센서가 보는 것

`e2e/` 의 `process.env` 읽기를 템플릿 셋(`e2e/`·`web/`·루트)과 대조한다. 방향은 한쪽뿐이다.
**읽는 키는 전부 템플릿에 있어야 한다.** 반대는 강제하지 않는다 - 템플릿이 아직 안 온
노브를 미리 적을 수 있고, 그것은 이 센서가 판정할 일이 아니다.

⚠️ 루트 `.env.example` 과 합치지 않는다. 그 파일은 운영자가 복사해 **런타임**을 구성하는
   템플릿이고, 여기 값은 테스트 하네스 전용이다. 섞으면 운영자가 채우지 않아도 되는 값을
   채우게 되고, 채워도 아무 일이 일어나지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_E2E = _ROOT / "e2e"
_TEMPLATES = (
    _E2E / ".env.example",
    _ROOT / "web" / ".env.example",
    _ROOT / ".env.example",
)
"""운영자·기여자가 노브를 찾는 자리 셋. **어디에 적혀 있든** 적혀 있으면 된다.

🔒 `e2e/.env.example` 하나만 보면 이미 `web/.env.example` 이 적고 있는 키를 누락으로
   잡는다(실측: `E2E_TEST_SECRET`). 묻는 것은 *"이 파일에 있는가"* 가 아니라
   **"어딘가에 적혀 있는가"** 다.
"""

# `process.env.NAME` 과 `process.env["NAME"]` 둘 다 받는다.
#
# 🔴 **대입은 읽기가 아니다** (2026-09-05 실측). `run-selftest.cjs` 가
#    `process.env.E2E_NO_SERVER = '1'` 로 **써 넣는데**, 그것을 읽기로 세면 하네스가
#    스스로 만드는 값을 운영자가 채워야 하는 노브로 잘못 요구하게 된다. 뒤에 `=` 가
#    오는 경우를 제외한다(`==`·`===` 는 비교이므로 읽기로 남긴다).
#
# ⚠️ **이름 뒤에 `\b` 를 반드시 둔다.** 없으면 정규식이 이름을 한 글자 짧게(`E2E_NO_SERVE`)
#    잡아 lookahead 를 만족시키는 역추적이 일어난다. 실제로 그렇게 한 번 틀렸다 -
#    없는 키 이름 둘이 미문서화로 보고됐다.
_NOT_AN_ASSIGNMENT = r"(?!\s*=[^=])"
# 🔒 점 표기에만 `\b` 를 둔다. 대괄호 표기는 이름이 따옴표로 이미 닫혀 있어 역추적이
#    일어나지 않고, `]` 뒤에 `\b` 를 두면 문자열 끝에서 경계가 성립하지 않아 못 잡는다.
_DOTTED = re.compile(r"process\.env\.([A-Z][A-Z0-9_]*)\b" + _NOT_AN_ASSIGNMENT)
_INDEXED = re.compile(r"process\.env\[['\"]([A-Z][A-Z0-9_]*)['\"]\]" + _NOT_AN_ASSIGNMENT)

# 하네스가 **스스로 채우는** 값. 운영자가 넣는 것이 아니라 실행 중에 써 넣는다.
_WRITTEN_BY_THE_HARNESS = frozenset({"CAPTURE_INVITE_PATH"})

# Node·CI 가 주는 표준 변수. 우리 템플릿이 소유하지 않는다.
_AMBIENT = frozenset({"CI", "NODE_ENV", "PATH", "HOME", "GITHUB_ACTIONS", "TZ"})


def _e2e_env_reads() -> set[str]:
    """`e2e/` 가 읽는 환경 변수 이름.

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 함수**를 부르게 하기 위해서다.
    """
    found: set[str] = set()
    for path in sorted(_E2E.rglob("*")):
        if path.suffix not in {".ts", ".mts", ".cts", ".mjs", ".cjs", ".js"}:
            continue
        if "node_modules" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        found.update(_DOTTED.findall(text))
        found.update(_INDEXED.findall(text))
    return found - _AMBIENT


def _documented_keys() -> set[str]:
    """세 템플릿이 적는 키 전체. 주석과 빈 줄은 건너뛴다."""
    found: set[str] = set()
    for template in _TEMPLATES:
        for line in template.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            found.add(stripped.split("=", 1)[0].strip())
    return found


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 공허하게 통과한다."""
    for template in _TEMPLATES:
        assert template.exists(), f"{template} 가 없다. 이 센서의 대조 상대가 하나 사라졌다"

    reads = _e2e_env_reads()
    assert len(reads) >= 10, f"`e2e/` 의 env 읽기를 {len(reads)}개만 찾았다. 파서가 깨졌다"
    assert "QA_MAX_REAL_USD" in reads, (
        "비용 상한 키를 못 읽는다. 이 센서가 만들어진 이유가 바로 그 키다."
    )

    documented = _documented_keys()
    assert len(documented) >= 50, f"템플릿에서 키를 {len(documented)}개만 읽었다"
    assert "E2E_TEST_SECRET" in documented, (
        "`web/.env.example` 이 적는 키를 못 읽는다 - 템플릿을 하나만 보고 있다."
    )


def test_the_readers_do_not_agree_by_being_equally_blind() -> None:
    """🔒 음성 대조. 두 파서가 각각 무엇을 세는지 심어 둔 값으로 확인한다."""
    assert _DOTTED.findall("const x = process.env.QA_RUN_ID ?? null") == ["QA_RUN_ID"]
    assert _INDEXED.findall("process.env['QA_RUN_ID']") == ["QA_RUN_ID"]
    assert _DOTTED.findall("process.envelope.THING") == [], "비슷한 이름을 env 읽기로 센다"
    assert _DOTTED.findall("process.env.lowercase") == [], "소문자 식별자를 env 키로 센다"

    # 🔒 대입과 비교를 가르는지 본다. 이 구별이 없으면 하네스가 써 넣는 값을 운영자에게
    #    요구하게 되고, 그 요구는 채워도 아무 일이 일어나지 않는다.
    assert _DOTTED.findall("process.env.E2E_NO_SERVER = '1';") == [], "대입을 읽기로 센다"
    assert _DOTTED.findall("if (process.env.RECORD === '1')") == ["RECORD"], (
        "비교(`===`)를 대입으로 오인해 읽기에서 뺀다"
    )


def test_every_env_key_the_e2e_harness_reads_is_documented() -> None:
    """🚨 **정본 RED**: `e2e/` 가 읽는 키는 템플릿에 있어야 한다.

    🔴 실측 2026-09-04(CFG-7). 15개 중 14개가 어떤 템플릿에도 없었다. 그중
       `QA_MAX_REAL_CALLS`·`QA_MAX_REAL_USD` 는 실 provider 호출의 **비용 상한**이다.
       노브의 존재를 모르면 기본값이 곧 정책이 되고, 아무도 그 정책을 고른 적이 없다.
    """
    undocumented = sorted(_e2e_env_reads() - _documented_keys() - _WRITTEN_BY_THE_HARNESS)
    assert not undocumented, (
        f"`e2e/` 가 읽는데 `e2e/.env.example` 에 없는 키: {undocumented}. "
        "템플릿에 기본값과 뜻을 적어라. 하네스가 스스로 채우는 값이라면 "
        "`_WRITTEN_BY_THE_HARNESS` 에 이유와 함께 넣어라."
    )


def test_the_harness_written_register_does_not_outlive_its_reason() -> None:
    """🔒 하네스가 더 이상 그 값을 쓰지 않으면 등재가 남을 이유도 없다."""
    stale = sorted(_WRITTEN_BY_THE_HARNESS - _e2e_env_reads())
    assert not stale, (
        f"등재된 키를 `e2e/` 가 더 이상 읽지 않는다: {stale}. "
        "`_WRITTEN_BY_THE_HARNESS` 에서 지워라."
    )
