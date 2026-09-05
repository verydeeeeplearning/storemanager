"""`.env.example` 이 적은 기본값이 코드의 기본값과 같은가 (2026-09-05).

## 🔴 문서가 실제보다 좁게 적히면 운영자는 안전하다고 믿는다

`.env.example` 은 운영자가 복사해 런타임을 구성하는 템플릿이고, 값을 비워 두면 **코드의
기본값**이 그대로 정책이 된다. 그래서 이 파일이 적은 기본값은 설명이 아니라 **주장**이다.

실측 2026-09-05: 양쪽에 다 있는 키 49개 중 **4개**가 갈려 있었고, 그중 셋은 문서가 실제보다
**좁게** 적혀 있었다.

| 키 | 문서 | 코드 | 뜻 |
|---|---|---|---|
| `PROACTIVE_EVENT_MAX_AGE_SECONDS` | 300 | 3600 | 5분이면 버려진다고 믿었지만 한 시간까지 받았다 |
| `SANDBOX_MAX_CPU_MILLIS` | 1000 | 2000 | 샌드박스가 문서의 두 배로 돈다 |
| `SANDBOX_MAX_MEMORY_MB` | 512 | 1024 | 샌드박스가 문서의 두 배를 쓴다 |
| `SANDBOX_MAX_ARTIFACT_BYTES` | 10485760 | 8388608 | 10MB 를 만든다고 믿지만 8MB 에서 잘린다 |

⚠️ 증상이 없다. 값을 비워 두면 코드 기본값이 조용히 이기고, 운영자는 자기가 읽은 숫자가
   도는 줄 안다. 자원 상한과 수용 시간창은 **blast radius** 라서 그 오차의 방향이 나쁘다.

## 🔒 좁히는 결정이 실제로 무엇을 건드리는가 (실측 2026-09-05)

문서를 코드에 맞췄다. 반대로 **코드를 문서 숫자로 좁히는 것**은 동작을 바꾸는 별도 결정이라
하지 않았다. 그 결정을 하려면 무엇이 걸리는지 알아야 하므로 여기 적어 둔다.

샌드박스 상한 셋은 죽은 노브가 아니라 **강제되는 천장**이다.
`sandbox/remote.py:949` 의 `_validate_limits(request.limits, self.max_limits)` 가 요청이
천장을 넘으면 `sandbox_limits_exceed_server_maximum` 으로 거부한다.

그런데 요청 쪽 값은 레포가 정하지 않는다. `SANDBOX_EXECUTION_PROFILES_JSON`(운영자가 주고
`APP_ENV=prod` 에서는 **필수**)이 프로파일마다 한도를 싣는다. 즉:

- 레포 안에서 한도를 요청하는 코드는 **없다**. 천장을 좁혀도 레포는 깨지지 않는다.
- 위험은 전적으로 **배포된 프로파일**에 있다. 2000ms·1024MB 를 쓰던 프로파일이 있으면
  좁히는 순간 그 실행이 거부된다.
- 기본값은 꺼져 있다(`.env.example` 의 `SANDBOX_ENABLED=false`).

🔴 따라서 판정에 필요한 것은 *"1000ms 가 옳은 정책인가"* 가 아니라 **"지금 배포된 프로파일이
   무엇을 요구하는가"** 다. 그것은 레포 밖의 사실이므로 여기서 답할 수 없다.

## 🔒 이 센서가 보는 것

양쪽에 **다 있는** 키만 본다. 문서에만 있는 키는 `test_env_key_parity.py` 가 보고, 코드에만
있는 값은 노브로 공개하지 않기로 한 선택일 수 있다. 여기서 묻는 것은 *"둘 다 말하는데 서로
다른 것을 말하는가"* 하나다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TEMPLATE = _ROOT / ".env.example"
_SRC = _ROOT / "src"

#: `KEY=값` 에서 값의 첫 토큰만. 꼬리주석은 값이 아니다.
_ASSIGNMENT = re.compile(r"^([A-Z][A-Z0-9_]*)=([^\s#]+)")

#: 기본값을 두 번째 인자로 받는 env 읽기 함수들.
_DEFAULTED_READERS = frozenset({"_bounded_int_env", "_bounded_float_env", "env_int", "env_float"})

#: 🔒 일부러 다르게 두는 쌍과 그 실측 사유. 비어 있는 것이 정상이다.
_INTENTIONALLY_DIFFERENT: dict[str, str] = {}


def _documented_defaults() -> dict[str, str]:
    """`.env.example` 이 적은 (키 → 기본값). 값이 빈 키는 기본값을 주장하지 않는다."""
    found: dict[str, str] = {}
    for line in _TEMPLATE.read_text(encoding="utf-8").splitlines():
        match = _ASSIGNMENT.match(line)
        if match:
            found[match.group(1)] = match.group(2)
    return found


def _code_defaults() -> dict[str, tuple[str, str]]:
    """`src/` 가 쓰는 (키 → (기본값, 파일)).

    🔒 판정을 함수로 뽑아 둔다. 아래 규칙과 대조가 **같은 파싱**을 보게 하기 위해서다.

    ⚠️ `os.environ.get(KEY, "")` 처럼 빈 문자열을 주는 자리는 기본값 주장이 아니라
       *"미설정"* 표기이므로 세지 않는다.
    """
    found: dict[str, tuple[str, str]] = {}
    for path in sorted(_SRC.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or len(node.args) < 2:
                continue
            function = node.func
            name = (
                function.attr
                if isinstance(function, ast.Attribute)
                else getattr(function, "id", "")
            )
            key_node, default_node = node.args[0], node.args[1]
            if not (isinstance(key_node, ast.Constant) and isinstance(default_node, ast.Constant)):
                continue
            key, default = key_node.value, default_node.value
            if not (isinstance(key, str) and key.isupper()):
                continue
            if name in _DEFAULTED_READERS or (
                name == "get" and isinstance(function, ast.Attribute) and default != ""
            ):
                found.setdefault(key, (str(default), path.name))
    return found


def _divergent() -> list[str]:
    """양쪽 다 말하는데 다른 것을 말하는 키. 정본과 대조가 이 함수를 함께 부른다."""
    documented = _documented_defaults()
    code = _code_defaults()
    return sorted(
        f"{key}: 문서 {documented[key]} / 코드 {code[key][0]} ({code[key][1]})"
        for key in set(documented) & set(code)
        if key not in _INTENTIONALLY_DIFFERENT
        and documented[key].strip().lower() != code[key][0].strip().lower()
    )


def test_both_sides_are_actually_read() -> None:
    """🔒 양성 대조. 한쪽이 비면 아래 규칙이 *"어긋남 0"* 으로 공허하게 통과한다."""
    documented = _documented_defaults()
    code = _code_defaults()
    assert len(documented) >= 80, (
        f"`.env.example` 에서 기본값을 {len(documented)}개만 읽었다(실측 2026-09-05: 102)"
    )
    assert len(code) >= 40, f"`src/` 에서 기본값을 {len(code)}개만 읽었다(실측 2026-09-05: 51)"
    overlap = set(documented) & set(code)
    assert len(overlap) >= 40, (
        f"양쪽 다 있는 키를 {len(overlap)}개만 찾았다(실측 2026-09-05: 49). "
        "둘 중 한쪽 파서가 깨졌다 - 이 상태에서 아래 규칙의 초록은 무의미하다."
    )


def test_the_readers_are_not_indiscriminate() -> None:
    """🔒 음성 대조. 아무 값이나 기본값으로 세면 규칙이 오탐에 묻힌다."""
    assert _ASSIGNMENT.match("KEY=7 # 설명").groups() == ("KEY", "7"), "꼬리주석을 값에 넣는다"
    assert _ASSIGNMENT.match("KEY=") is None, "빈 값을 기본값 주장으로 센다"
    assert _ASSIGNMENT.match("# KEY=7") is None, "주석 줄을 주장으로 센다"

    code = _code_defaults()
    assert "SANDBOX_MAX_CPU_MILLIS" in code, "`env_int` 형태를 못 읽는다"
    assert "PROACTIVE_EVENT_MAX_AGE_SECONDS" in code, "`_bounded_int_env` 형태를 못 읽는다"


def test_no_documented_default_disagrees_with_the_code() -> None:
    """🚨 **정본 RED**: 문서가 적은 기본값과 코드가 쓰는 기본값이 달라서는 안 된다.

    🔴 실측 2026-09-05. 49쌍 중 4쌍이 갈려 있었고 셋은 문서가 **실제보다 좁게** 적혀
       있었다. 운영자는 값을 비워 두고 문서의 숫자가 도는 줄 알지만, 실제로 도는 것은
       코드의 숫자다. 그리고 그 차이는 오류도 로그도 남기지 않는다.

    갈라졌다면 어느 쪽이 맞는지는 **제품·보안 판정**이다. 값을 좁히는 것은 동작을 바꾸므로
    문서 갱신과 같은 일이 아니다. 판정 없이 맞출 때는 **코드 쪽**으로 문서를 맞춘다 -
    그래야 지금 도는 것이 그대로 적힌다.
    """
    divergent = _divergent()
    assert not divergent, (
        f"문서가 적은 기본값이 코드와 다르다: {divergent}. "
        "`.env.example` 을 실측으로 고치거나, 일부러 다르게 둔다면 "
        "`_INTENTIONALLY_DIFFERENT` 에 이유와 함께 등재하라."
    )


def test_the_exemption_register_stays_honest() -> None:
    """🔒 등재가 실재하는 어긋남만 가리키게 한다. 해소된 이름이 남으면 아무것도 안 막는다."""
    documented = _documented_defaults()
    code = _code_defaults()
    stale = sorted(
        key
        for key in _INTENTIONALLY_DIFFERENT
        if key not in (set(documented) & set(code))
        or documented[key].strip().lower() == code[key][0].strip().lower()
    )
    assert not stale, (
        f"더 이상 어긋나지 않는 등재: {stale}. `_INTENTIONALLY_DIFFERENT` 에서 지워라."
    )
