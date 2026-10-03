"""PLAN_66 증거 경로가 선언한 루트 안에 있는지 검사한다 (PLAN_66 §8.5).

## 🔴 왜 문서가 아니라 테스트인가

이 계획의 증거는 두 층으로 갈려 있다. 요약과 판정은 `docs/release/plan66/` 에서
추적하지만, 원시 실행 산출물은 `.omx/plan66/<run-id>/` 에 있고 **그 루트는
`.gitignore` 가 제외한다.** 즉 추적되는 evidence JSON 이 인용하는 경로 상당수가
**이 기계에만 있다.** 클론한 사람에게는 그 파일이 없다.

⚠️ 이것이 위험한 이유는 실패가 **조용하기** 때문이다. JSON 은 문자열을 담을 뿐이므로
가리키는 파일이 없어도 문서는 멀쩡해 보이고, 수치와 sha256 이 적혀 있어 오히려
확인된 증거처럼 읽힌다. 2026-09-12 점검에서 §8.5 의 제안 구조(`docs/release/plan66/
<run-id>/manifest.json`)가 실제로는 한 건도 없다는 것을 그렇게 발견했다.

🔒 그래서 두 가지를 단언한다. 첫째, 인용 경로는 **선언한 루트** 안이어야 한다. 새
루트를 쓰려면 §8.5 의 표와 이 파일에 먼저 등재해야 한다. 둘째, 기계 한정으로 선언한
루트는 **실제로 추적되지 않아야** 한다, 추적되기 시작하면 그 선언이 거짓이 되고,
"전달 불가" 라는 경고가 근거 없이 남는다.

🥇 이 센서는 증거의 **내용**을 검증하지 않는다. 어떤 주장이 참인지는 여전히 실행
대장과 해당 시험이 말한다. 여기서 막는 것은 *"가리키는 곳이 어디인지 아무도 모르는
증거"* 하나뿐이다.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
_RELEASE = _ROOT / "docs" / "release" / "plan66"

#: 값이 경로로 읽히는 JSON 키. 명령 문자열(`command`)은 제외한다, 거기 적힌 `--junitxml`
#: 출력 경로는 인용이 아니라 **그때 실행한 명령의 기록**이라 지금 없을 수 있다.
_PATH_KEYS = {"path", "artifact", "artifacts", "report", "file", "files"}

#: 레포가 배포하는 트리. 여기 인용한 파일은 클론한 사람에게도 있어야 한다.
_TRACKED_ROOTS = (
    ".github/",
    "deploy/",
    "docs/",
    "e2e/",
    "infra/",
    "scripts/",
    "src/",
    "test/",
    "web/",
)

#: ⚠️ **기계 한정 루트.** 여기 있는 것은 전달되지 않으므로 출시 게이트 승격의 근거가
#: 될 수 없다(§8.5). 루트를 늘리려면 §8.5 의 표와 이 목록을 함께 고친다.
_MACHINE_LOCAL_ROOTS = (".omx/",)

#: 🔴 **등재한 공백.** `hq-c704-local-evidence.json` 은 artifact 를 디렉터리 없이
#:    파일 이름만 적는다. 어느 run 디렉터리 기준인지 그 파일 안에 없어서 해석할 수
#:    없다. 고치려면 그 JSON 의 스키마를 바꿔야 하므로 우선 수를 고정해 **늘어나는
#:    것만 막는다.** 줄어들면 이 숫자를 내린다.
_BASENAME_ONLY_FILE = "hq-c704-local-evidence.json"
_BASENAME_ONLY_COUNT = 18


def _evidence_documents() -> list[Path]:
    """증거 JSON 과 실행 로그를 함께 센다.

    🔒 `execution-log.jsonl` 을 빠뜨리면 **로그 항목이 가리키는 artifact 가 사라져도
    조용하다.** 로그는 각 실행이 어느 증거를 남겼는지 말하는 자리이므로, 그 인용이
    깨지는 것은 증거 자체가 깨지는 것과 같다.
    """
    return sorted(_RELEASE.glob("*.json")) + sorted(_RELEASE.glob("*.jsonl"))


def _documents_of(doc: Path) -> list[Any]:
    """`.json` 은 문서 하나, `.jsonl` 은 줄마다 문서 하나다."""
    text = doc.read_text(encoding="utf-8")
    if doc.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return [json.loads(text)]


def _collect(node: Any, into: set[str], key: str | None = None) -> None:
    """경로 필드의 문자열만 모은다. 누적기를 인자로 받아 루프 변수를 닫지 않는다."""
    if isinstance(node, dict):
        for k, v in node.items():
            _collect(v, into, k)
    elif isinstance(node, list):
        for v in node:
            _collect(v, into, key)
    elif isinstance(node, str) and key in _PATH_KEYS:
        into.add(node)


def _cited_paths() -> dict[str, set[str]]:
    """파일 이름에 그 문서가 경로 필드에 적은 값의 집합을 대응시킨다."""
    cited: dict[str, set[str]] = {}
    for doc in _evidence_documents():
        values: set[str] = set()
        for node in _documents_of(doc):
            _collect(node, values)
        cited[doc.name] = values
    return cited


def test_the_extraction_actually_reads_evidence_paths() -> None:
    """🥇 **양성 대조.** 키 이름이 바뀌면 아래 단언이 전부 공허하게 통과한다."""
    cited = _cited_paths()
    every = {value for values in cited.values() for value in values}

    assert len(cited) >= 10, f"증거 JSON 을 {len(cited)}개만 찾았다, 경로가 바뀌었나?"
    assert len(every) >= 250, f"경로 값을 {len(every)}건만 찾았다, 추출기가 빗나갔다"
    assert any(v.startswith(".omx/") for v in every), "기계 한정 인용을 못 본다"
    assert any(v.startswith("docs/") for v in every), "추적 트리 인용을 못 본다"


def test_every_cited_path_sits_under_a_declared_root() -> None:
    """새 루트가 등재 없이 생기면 여기서 멈춘다."""
    declared = _TRACKED_ROOTS + _MACHINE_LOCAL_ROOTS
    stray: dict[str, list[str]] = {}
    for name, values in _cited_paths().items():
        off = sorted(v for v in values if "/" in v and not v.startswith(declared))
        if off:
            stray[name] = off

    assert not stray, (
        "선언하지 않은 루트를 가리키는 증거 경로가 있다. PLAN_66 §8.5 의 표와 이 파일의 "
        "`_TRACKED_ROOTS`/`_MACHINE_LOCAL_ROOTS` 에 먼저 등재하라:\n  "
        + "\n  ".join(f"{name} ← {paths}" for name, paths in sorted(stray.items()))
    )


def test_citations_into_the_tracked_tree_actually_resolve() -> None:
    """추적 트리를 가리키는 인용은 기계와 무관하게 존재해야 한다."""
    broken: dict[str, list[str]] = {}
    for name, values in _cited_paths().items():
        missing = sorted(
            v for v in values if v.startswith(_TRACKED_ROOTS) and not (_ROOT / v).exists()
        )
        if missing:
            broken[name] = missing

    assert not broken, (
        "추적 트리를 가리키는 증거 경로가 실물을 못 찾는다, 파일이 옮겨졌거나 지워졌다. "
        "경로를 고치거나, 증거가 무효가 됐다면 §8.5 대로 superseded 로 표시하라:\n  "
        + "\n  ".join(f"{name} ← {paths}" for name, paths in sorted(broken.items()))
    )


def test_machine_local_roots_are_really_untracked() -> None:
    """⚠️ 선언이 거짓이 되지 않게 한다, 추적되기 시작하면 경고가 근거를 잃는다."""
    for root in _MACHINE_LOCAL_ROOTS:
        proc = subprocess.run(
            ["git", "ls-files", "-z", "--", root],
            cwd=_ROOT,
            capture_output=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"`git ls-files -- {root}` 가 실패했다(rc={proc.returncode}). "
            "실패를 '위반 없음' 으로 읽으면 안 된다: "
            f"{proc.stderr.decode('utf-8', 'replace')[:200]}"
        )
        tracked = [chunk for chunk in proc.stdout.split(b"\0") if chunk]
        assert not tracked, (
            f"`{root}` 를 기계 한정으로 선언했는데 추적 파일이 {len(tracked)}개 있다. "
            "추적하기로 했다면 §8.5 의 표와 `_MACHINE_LOCAL_ROOTS` 를 함께 고쳐라"
        )


def test_the_basename_only_gap_does_not_grow() -> None:
    """🔴 등재한 공백, 해석할 수 없는 인용이 늘어나는 것만 막는다."""
    cited = _cited_paths()
    offenders = {
        name: sorted(v for v in values if "/" not in v)
        for name, values in cited.items()
        if any("/" not in v for v in values)
    }

    assert set(offenders) == {_BASENAME_ONLY_FILE}, (
        "디렉터리 없이 파일 이름만 적은 증거 인용이 새 문서로 번졌다. 새 증거는 루트부터 "
        f"적어라:\n  {sorted(set(offenders) - {_BASENAME_ONLY_FILE})}"
    )
    actual = len(offenders[_BASENAME_ONLY_FILE])
    assert actual <= _BASENAME_ONLY_COUNT, (
        f"`{_BASENAME_ONLY_FILE}` 의 해석 불가 인용이 {_BASENAME_ONLY_COUNT}건에서 "
        f"{actual}건으로 늘었다"
    )
    assert actual == _BASENAME_ONLY_COUNT, (
        f"🎉 해석 불가 인용이 {_BASENAME_ONLY_COUNT}건에서 {actual}건으로 줄었다, "
        "`_BASENAME_ONLY_COUNT` 를 내려서 되돌아가지 못하게 하라"
    )
