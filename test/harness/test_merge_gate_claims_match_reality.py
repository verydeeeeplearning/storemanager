"""진입점 문서가 **있지도 않은 머지 강제력**을 주장하지 않는가 (2026-09-04).

## 🔴 무엇이 어긋나 있었나

`backend-tests.yml` 말미는 2026-08-18 실측으로 이미 알고 있었다. 이 레포는 private/무료
플랜이라 branch protection 과 ruleset API 가 **403** 이고, 필수 체크를 구성하는 것 자체가
불가능하다. 즉 **워크플로가 빨개도 머지는 막히지 않는다.**

그런데 사람이 읽는 문서 여섯 곳은 반대를 적고 있었다.

| 파일 | 적혀 있던 문장 |
|---|---|
| `AGENTS.md` (자동 적재) | *"발산하면 CI 가 머지를 막는다"*, *"실패 시 머지 차단"* |
| `CONTRIBUTING.md` | *"CI가 머지를 막는다"*, *"CI green 이어야 머지된다"* |
| `README.md` | *"발산 시 CI 머지 차단"* |
| `docs/HARNESS_PROTOCOL.md` | *"발산 시 CI가 머지를 막는다"* |

사실은 워크플로 **주석**에만 있었고, 워크플로 주석은 워크플로를 고칠 때만 읽힌다. 그 결과
기여자와 에이전트가 *"머지됐다 = CI 가 통과했다"* 로 읽는다. 그 함의는 성립한 적이 없다.
실제로 `main` 의 최신 커밋은 `backend-tests` 가 빨간 채로 머지됐다.

## 🔒 이 센서가 보는 것

강제력의 **유무 자체**는 GitHub API 응답이라 레포 안에서 잴 수 없다. 그래서 대신
*"워크플로가 스스로 적어 둔 사실"* 과 *"문서가 사람에게 하는 말"* 이 어긋나지 않는지를 본다.
전제(워크플로의 403 기록)가 사라지면 이 규칙도 함께 풀린다. 전제가 바뀌었는데 규칙만 남으면
다음 사람은 이유를 모른 채 규칙을 지키거나 지운다.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

# 사람이 먼저 여는 문서들. 여기에 적힌 말이 곧 기여자와 에이전트의 기대치가 된다.
ENTRY_POINTS = (
    Path("AGENTS.md"),
    Path("CLAUDE.md"),
    Path("README.md"),
    Path("CONTRIBUTING.md"),
    Path("docs/HARNESS_PROTOCOL.md"),
)

WORKFLOW = Path(".github/workflows/backend-tests.yml")

# 이 레포에서 **거짓인** 주장들. 조사·띄어쓰기 변형까지 좁게 열거한다.
# 넓은 정규식을 쓰지 않는 이유: '머지' 가 들어간 정당한 문장(예: 머지 전 확인 절차)까지
# 잡으면 게이트가 영구히 빨개지고, 빨간 게이트는 다른 결함을 가린다.
FALSE_CLAIMS = (
    "실패 시 머지 차단",
    "CI 머지 차단",
    "CI가 머지를 막는다",
    "CI 가 머지를 막는다",
    "CI 머지 게이트",
    "이어야 머지된다",
    # 🔴 이 표현은 독립 검토가 찾아낼 때까지 열거에 없었다(2026-09-04). `/gate` 슬래시
    #    커맨드가 이 말로 같은 거짓을 적고 있었는데 탐지기가 아예 보지 못했다.
    "머지 차단은 CI가 한다",
)

_DOCUMENTED_EXCEPTIONS = {
    "docs/plans/PLAN_05_cap_PEO-01.md": (
        "`target-state CI 머지 차단; 현재 차단 여부는 TESTING.md §2.4` 로 목표 상태임을 "
        "문장 안에서 한정한다. 계획서가 목표를 적는 정확한 형태다."
    ),
    "docs/plans/PLAN_05B_cap_MON-02.md": (
        "`CI 머지 게이트로 편입한다` 는 미래 시제 계획이다. 다만 PLAN_05 처럼 현재 상태를 "
        "함께 적지 않아 현재 사실로 읽힐 수 있다. 소유 계획이 판정한다."
    ),
    "docs/plans/PLAN_31_handbook_insights_application.md": (
        "`pytest -m regression 을 CI 머지 차단` 은 T8 항목의 목표 상태다. 위와 같은 이유로 "
        "한정어가 없다. 소유 계획이 판정한다."
    ),
    "docs/audits/AUDIT_agent_ready_20260904.md": (
        "이 문서는 **고친 문장을 근거로 인용한다**. 인용을 지우면 무엇을 왜 고쳤는지가 "
        "사라지므로, 여기서는 주장이 아니라 증거다."
    ),
}
"""주장이 아니라 목표 상태이거나 인용인 자리 (2026-09-04 실측 4건).

🔒 계획서는 아직 오지 않은 것을 적고, 감사 문서는 고친 문장을 인용한다. 둘 다 진입점과
   규칙이 다르다. 그래도 등재해 두는 이유는, 등재하지 않으면 그 자리들이 **보이지 않는
   채로** 남기 때문이다. 5번째가 생기면 실패한다.
"""

# 정본 문장이 사는 자리와, 그것을 알아보는 조각.
CANON = Path("CONTRIBUTING.md")
CANON_MARKERS = ("CI는 자문이다", "gh run list")


def _offenders(text: str) -> list[str]:
    return [claim for claim in FALSE_CLAIMS if claim in text]


def test_the_premise_still_holds() -> None:
    """🔒 **전제 고정**: 워크플로가 '필수 체크를 걸 수 없다' 를 아직 기록하고 있는가.

    플랜을 올리거나 public 으로 바꿔서 브랜치 보호를 실제로 걸었다면, 아래 규칙은 더 이상
    맞지 않는다. 그때는 이 파일을 지우고 문서를 원래대로 되돌리는 것이 옳다. 전제를 먼저
    단언해 두면 그 판단이 강제된다.
    """
    body = WORKFLOW.read_text(encoding="utf-8")
    assert "아직 지정할 수 없다" in body and "403" in body, (
        f"{WORKFLOW} 가 더 이상 '브랜치 보호를 구성할 수 없다' 를 기록하지 않는다. "
        "강제력이 생겼다면 이 센서와 진입점 문서의 '자문이다' 문장을 함께 되돌려라. "
        "기록만 지워졌다면 사실이 사라진 것이므로 되살려라."
    )


def test_the_detector_actually_catches_a_planted_claim() -> None:
    """🔒 양성 대조. 탐지기가 죽으면 아래 단언이 전부 공허하게 통과한다."""
    planted = "- PR마다 백엔드 테스트 실행. 실패 시 머지 차단. trace 는 아티팩트로."
    assert _offenders(planted) == ["실패 시 머지 차단"], (
        "심어 둔 거짓 주장을 탐지기가 잡지 못한다. 이 파일의 나머지 단언이 의미를 잃는다"
    )
    clean = "CI는 자문이다. 머지 전에 `gh run list --branch <브랜치>` 로 직접 확인한다."
    assert _offenders(clean) == [], "정당한 문장을 오탐한다. 규칙이 너무 넓다"


def test_no_entry_point_claims_a_merge_gate_that_does_not_exist() -> None:
    """🚨 **정본 RED**: 문서가 없는 강제력을 약속하면 초록과 빨강의 의미가 뒤바뀐다.

    이 문장이 남아 있으면 사람과 에이전트가 *"머지됐다 = CI 가 통과했다"* 로 읽고,
    확인하지 않은 main 위에서 작업을 시작한다.
    """
    found: list[str] = []
    for path in ENTRY_POINTS:
        assert path.exists(), f"{path} 가 없다. 진입점 목록이 낡았다"
        for claim in _offenders(path.read_text(encoding="utf-8")):
            found.append(f"{path}: {claim!r}")

    assert not found, (
        f"진입점 문서가 존재하지 않는 머지 게이트를 주장한다: {found}. 이 레포는 필수 체크를 "
        f"구성할 수 없다({WORKFLOW} 말미). 문장을 사실로 바꾸되 '따라서 머지 전에 사람이 "
        "직접 확인한다' 를 함께 적어라. 그 뒷문장이 없으면 CI 실패를 무시해도 된다는 "
        "허가로 읽혀 지금보다 나빠진다."
    )


def test_the_correction_names_what_to_do_instead() -> None:
    """🔒 **지운 것이 아니라 바꾼 것이다.**

    거짓 주장을 지우기만 하면 규약에 구멍이 남는다. 대체 절차가 정본 자리에 실제로 적혀
    있는지 확인한다. 이것이 없으면 위 규칙은 '아무 말도 하지 않는 문서' 를 통과시킨다.
    """
    text = CANON.read_text(encoding="utf-8")
    missing = [marker for marker in CANON_MARKERS if marker not in text]
    assert not missing, (
        f"{CANON} 에서 대체 절차 조각 {missing} 가 사라졌다. 거짓 주장을 지우면서 "
        "'그러면 무엇을 하는가' 까지 함께 지운 것이다."
    )


def _tracked_markdown() -> list[Path]:
    """추적된 `.md` 전부. 진입점 밖에 남은 주장을 보려면 레포 전체를 봐야 한다."""
    # 🔴 **`-z` 가 아니면 한글 경로가 통째로 빠진다.** git 은 기본적으로 비ASCII 경로를
    #    따옴표로 감싸 내보내고, 그 문자열은 실재하지 않는 경로가 되어 조용히 건너뛰어진다.
    #    이 레포에는 비ASCII 경로 `.md` 가 106개다(실측 2026-09-04). 처음에 그렇게 세어
    #    639개 중 533개만 읽었다.
    listed = subprocess.run(
        ["git", "ls-files", "-z", "*.md"],
        capture_output=True,
        cwd=_ROOT,
    ).stdout
    nul = bytes(1)  # NUL 구분자. 소스에 escape 를 두지 않는다.
    return [Path(chunk.decode("utf-8")) for chunk in listed.split(nul) if chunk]


def test_the_repo_wide_scan_actually_reads_files() -> None:
    """🔒 양성 대조. 목록이 비면 아래 규칙이 공허하게 통과한다."""
    files = _tracked_markdown()
    assert len(files) >= 200, f"추적된 .md 를 {len(files)}개만 읽었다. git 탐색이 깨졌다"
    assert Path("AGENTS.md") in files, "레포 루트의 문서조차 목록에 없다"

    # 🔒 한글 경로가 따옴표로 감싸여 실재하지 않는 경로가 되면, 아래 규칙이 그 파일들을
    #    조용히 건너뛴다. 개수만 세면 그 손실이 보이지 않는다.
    missing = [path.as_posix() for path in files if not (_ROOT / path).exists()]
    assert not missing, (
        f"목록에 있으나 실재하지 않는 경로가 있다: {missing[:5]}. "
        "git 이 비ASCII 경로를 따옴표로 감쌌을 가능성이 높다(`-z` 를 쓰는지 확인하라)."
    )
    non_ascii = [p for p in files if any(ord(ch) > 127 for ch in p.as_posix())]
    assert len(non_ascii) >= 50, (
        f"비ASCII 경로 문서를 {len(non_ascii)}개만 읽었다. 실측은 106개다. "
        "경로 인코딩이 깨지면 그 파일들이 규칙 밖으로 빠진다."
    )


def test_no_document_outside_the_plans_claims_a_merge_gate() -> None:
    """🚨 **정본 RED**: 진입점 5개만 고치면 거짓 주장은 더 권위 있는 자리에 남는다.

    🔴 실측(2026-09-04, 독립 검토). 진입점 5개를 고친 뒤에도 같은 주장이
       `docs/specs/TECH_SPEC.md`·`TESTING.md`·`docs/agents/e2e-control.md`·`.infra/spec.md`
       에 남아 있었다. 앞의 둘은 `AGENTS.md` 충돌 위계의 **최상위**이고, 셋째는 라우팅
       표가 테스트 작업에 직접 지목하는 문서다. 즉 고친 자리보다 안 고친 자리가 더 자주
       열리고 더 강한 근거로 인용된다.

    🔒 계획서는 제외한다. 계획서는 아직 오지 않은 목표 상태를 적는 문서이기 때문이다.
       다만 그 자리들도 `_DOCUMENTED_EXCEPTIONS` 에 등재해 보이게 둔다.
    """
    found: list[str] = []
    for path in _tracked_markdown():
        rel = path.as_posix()
        if rel in _DOCUMENTED_EXCEPTIONS:
            continue
        target = _ROOT / path
        if not target.exists():
            continue
        for claim in _offenders(target.read_text(encoding="utf-8", errors="replace")):
            found.append(f"{rel}: {claim!r}")

    assert not found, (
        f"문서가 존재하지 않는 머지 게이트를 주장한다: {found}. 문장을 사실로 바꾸고 "
        "'따라서 머지 전에 사람이 직접 확인한다' 를 함께 적어라. 근거는 `CONTRIBUTING.md` §5 "
        "한 곳이 소유하므로 나머지는 그리로 보낸다."
    )


def test_the_plan_register_does_not_outlive_the_claim() -> None:
    """🔒 계획서가 문장을 고쳤는데 등재가 남으면, 다음에 같은 자리가 다시 주장해도 조용하다."""
    stale = sorted(
        rel
        for rel in _DOCUMENTED_EXCEPTIONS
        if not (_ROOT / rel).exists()
        or not _offenders((_ROOT / rel).read_text(encoding="utf-8", errors="replace"))
    )
    assert not stale, (
        f"등재된 계획서에 더 이상 그 주장이 없다: {stale}. `_DOCUMENTED_EXCEPTIONS` 에서 지워라."
    )
