"""`TESTING.md` 의 테스트 수 주장이 실제 수집 결과와 같은가 (2026-09-05, TST-6).

## 🔴 무엇이 검증되지 않았나

`TESTING.md` 는 102KB 짜리 **손으로 쓰는 인벤토리**다. 그런데 이 문서를 보는 유일한 센서
(`test_deploy_paths_exist.py` 계열)는 **경로가 실재하는지**만 검사한다. 즉 문서가
*"`test/x.py`(33)"* 이라고 적어도 그 33 이 맞는지는 아무도 재지 않는다.

실측 2026-09-05: `` `경로`(N) `` 형태의 주장 13건 중 **3건**이 틀렸다(33 대 34, 7 대 6,
5 대 6). 어긋남이 크지 않다는 것이 오히려 문제다. 크게 틀리면 눈에 띄지만, 하나씩 어긋나면
문서를 믿고 그 숫자로 다른 판단을 한다.

## 🔒 이 센서가 보는 것

`` `test/....py`(N) `` 형태만 본다. 나머지 수치는 대부분 **날짜가 붙은 실측 기록**이고
(예: *"Local production preflight evidence(2026-07-13): 1,594 collected"*), 그것을 오늘
값과 맞추라고 요구하면 기록을 지우게 된다. 기록은 그때의 사실이므로 낡는 것이 정상이다.

⚠️ **AST 로 세지 않는다.** `def test_*` 개수와 pytest 가 수집하는 개수는 다르다
   (`parametrize` 가 하나를 여럿으로 편다). 실측에서 33 대 6 처럼 크게 벌어졌고, AST 로
   쟀다면 맞는 주장 넷을 틀렸다고 보고했을 것이다. **문서가 말하는 것은 수집 개수**다.

🔒 수집은 **한 번만** 부른다. 파일마다 부르면 13개에 25초가 든다.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TESTING = _ROOT / "TESTING.md"

# `` `test/unit/x.py`(4) `` 형태. 경로와 개수를 함께 잡는다.
_COUNT_CLAIM = re.compile(r"`(test/[^`]+?\.py)`\((\d+)\)")


def _claims() -> dict[str, int]:
    """문서가 적은 (경로 → 테스트 수). 판정을 함수로 뽑아 대조가 같은 것을 부른다."""
    return {path: int(count) for path, count in _COUNT_CLAIM.findall(_TESTING.read_text("utf-8"))}


def _collected_counts(paths: list[str]) -> dict[str, int]:
    """pytest 가 실제로 수집하는 개수. 한 번의 호출로 전부 센다.

    🔒 `--collect-only` 는 노드 id 를 한 줄씩 찍는다(`경로::이름`). 그 줄을 경로별로
       세면 `parametrize` 로 펼쳐진 것까지 그대로 포함된다.

    🔴 **`-q` 를 붙이지 않는다.** `pyproject.toml` 의 `addopts` 가 이미 `-q` 를 주므로
       여기서 하나 더 붙이면 `-qq` 가 되고, 그러면 출력이 노드 id 목록이 아니라
       `경로: 개수` 요약 한 줄로 바뀐다. 그 상태에서 이 함수는 **전부 0** 을 돌려주고,
       위 규칙은 모든 주장을 틀렸다고 보고한다. 실제로 그렇게 한 번 틀렸다.
       ⚠️ 이 레포는 같은 `-qq` 함정을 워크플로에서도 겪었고
          `test_no_workflow_adds_its_own_quiet_flag_to_pytest` 가 그것을 막고 있다.
    """
    result = subprocess.run(
        ["uv", "run", "pytest", *paths, "--collect-only"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=_ROOT,
    )
    counts = dict.fromkeys(paths, 0)
    for line in result.stdout.splitlines():
        node = line.strip().replace("\\", "/")
        if "::" not in node:
            continue
        path = node.split("::", 1)[0]
        if path in counts:
            counts[path] += 1
    return counts


def test_the_claim_reader_is_not_blind() -> None:
    """🔒 양성·음성 대조. 주장을 못 읽으면 아래 규칙이 공허하게 통과한다."""
    claims = _claims()
    assert len(claims) >= 10, f"수 주장을 {len(claims)}건만 읽었다. 표기가 바뀌었다"
    for path in claims:
        assert (_ROOT / path).exists(), f"주장이 가리키는 파일이 없다: {path}"

    assert _COUNT_CLAIM.findall("`test/a.py`(4)") == [("test/a.py", "4")], "표준형을 못 읽는다"
    assert _COUNT_CLAIM.findall("`test/a.py` 는 4건이다") == [], "괄호 없는 문장을 주장으로 센다"
    assert _COUNT_CLAIM.findall("`src/a.py`(4)") == [], "테스트가 아닌 경로를 센다"


def test_the_collector_counts_more_than_function_definitions() -> None:
    """🔒 음성 대조. **AST 로 세는 것과 다르다는 전제**를 고정한다.

    🔴 이 전제가 무너지면 이 파일이 굳이 pytest 를 부를 이유가 없어진다. 반대로 전제를
       모른 채 AST 로 세면 `parametrize` 를 쓴 파일에서 맞는 주장을 틀렸다고 보고한다.
       실제로 그렇게 한 번 틀렸다 - `test_trace_ref_opacity.py` 를 6 으로 세고 문서의
       33 을 오류라고 판정했는데, pytest 는 34 를 수집한다.
    """
    probe = "test/security/test_trace_ref_opacity.py"
    assert probe in _claims(), f"{probe} 주장이 사라졌다. 이 대조의 전제가 없어졌다"

    source = (_ROOT / probe).read_text(encoding="utf-8")
    definitions = len(re.findall(r"^\s*(?:async )?def test_", source, re.M))
    collected = _collected_counts([probe])[probe]
    assert collected > definitions, (
        f"수집 {collected} 이 함수 정의 {definitions} 보다 많지 않다. `parametrize` 가 "
        "사라졌다면 이 파일의 전제를 다시 판단하라."
    )


def test_every_count_claim_matches_what_pytest_collects() -> None:
    """🚨 **정본 RED**: 문서가 적은 테스트 수가 실제와 달라서는 안 된다.

    🔴 실측 2026-09-05(TST-6). 13건 중 3건이 하나씩 어긋나 있었다. 어긋남이 작은 것이
       오히려 나쁘다. 크게 틀리면 눈에 띄지만, 하나씩 틀리면 그 숫자로 다른 판단을 한다.
    """
    claims = _claims()
    collected = _collected_counts(sorted(claims))

    divergent = sorted(
        f"{path}: 문서 {claimed} / 수집 {collected[path]}"
        for path, claimed in claims.items()
        if collected[path] != claimed
    )
    assert not divergent, (
        f"`TESTING.md` 의 테스트 수 주장이 실제와 다르다: {divergent}. "
        "문서의 숫자를 수집 결과로 고쳐라. 테스트를 지운 것이라면 그쪽이 먼저다."
    )
