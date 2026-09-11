"""시크릿을 담는 파일이 **git 에 추적되고 있지 않은가**.

## 왜 이 센서가 필요한가 (2026-08-19 실측)

`.env.bak.20260815` 가 추적 파일로 `461b1ae` 에 들어갔고 `origin/main` 에 올라가 있다.
값이 채워진 키 144개를 담고 있으며, 그중 **15개가 현행 `.env` 와 해시가 같다** — 즉
지금 쓰는 실제 키다(`SUPABASE_SERVICE_ROLE_KEY`·`OPENAI_API_KEY`·`DEEPSEEK_API_KEY`·
`TICK_SHARED_SECRET`·`TOOL_RECEIPT_HMAC_KEY` 등).

들어간 경로는 단순하다: `.gitignore` 는 `.env` 와 `.env.local` 은 막지만
**`.env.bak.*` 는 막지 않는다.** 이름을 한 글자 바꾸면 통과한다.

## 이 센서가 하는 일과 하지 않는 일

**한다** — 새로 추적되는 `.env*` 파일을 막는다. 위 사고는 *"막는 규칙이 없었다"* 가
원인이지 *"규칙을 어겼다"* 가 아니므로, 규칙을 코드로 세우는 것이 정확한 처방이다.

**하지 않는다** — 이미 들어간 `_KNOWN_TRACKED` 를 실패로 세지 않는다. 그것을 지울지는
**사용자 결정 사항이고 이미 결정돼 있다**(2026-08-16, `PLAN_49 §0.6.1`: *"그냥 그대로
진행하고 나중에 어차피 supabase 는 폐기할꺼야"* → `git rm --cached` 미적용, 폐기는 GCP
마이그레이션과 함께). 결정을 센서가 뒤집지 않는다.

🔒 대신 **예외를 등재해서 상태 변화가 갱신을 강제하게 한다.** 예외 파일이 사라지면
`test_known_exception_still_exists` 가 빨개지며 *"이 목록에서도 지워라"* 라고 말한다.
문서에만 적어 두면 그 문서가 낡아도 아무도 모른다.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.security]

_REPO_ROOT = Path(__file__).resolve().parents[2]

_ALLOWED_TEMPLATES = frozenset(
    {
        ".env.example",
        "web/.env.example",
        "deploy/gcp/production.env.example",
        # PLAN_66 OBS-01 — local Langfuse server-only initialization template.
        "deploy/local/langfuse/.env.example",
        # 2026-09-05 신설(CFG-7). `e2e/` TypeScript 가 읽는 키 15개의 템플릿이다.
        "e2e/.env.example",
    }
)
"""값이 아니라 **키 이름만** 담는 템플릿. 추적돼야 맞다."""

#: 🥇 **2026-09-04 에 비었다.** `.env.bak.20260815` 는 `d2ad1faf` 에서 추적을 벗었고, 그
#: 전제 조건인 **키 회전을 사용자가 먼저 끝냈다**(2026-09-04 사용자 확인). 순서가 그 반대였다면
#: 이 집합을 비우면 안 된다 — 파일을 지워도 히스토리에 남은 값은 그대로 유효하기 때문이다.
#:
#: ⚠️ 그리고 **지금도 히스토리에는 남아 있다.** `git rm --cached` 는 과거 커밋을 고치지
#: 않는다. 이 집합이 비었다는 것은 *"그 값이 더 이상 유효하지 않다"* 는 뜻이지
#: *"저장소에서 사라졌다"* 는 뜻이 아니다.
_KNOWN_TRACKED: frozenset[str] = frozenset()
"""추적 중이지만 **면제된** 시크릿 파일. 비어 있는 것이 정상 상태다."""


def _tracked_files() -> list[str]:
    proc = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=_REPO_ROOT,
        capture_output=True,
        check=False,
    )
    # 🔒 여기서 skip 하지 않는다. `test/harness/test_security_skip_guard.py` 가 보안
    #    테스트의 직접 `pytest.skip` 을 금지한다 — 인프라가 없을 때 보안 불변식 검증이
    #    조용히 0건이 되어 거짓 GREEN 으로 머지되는 것을 막으려는 규칙이고, 옳다.
    #    이 레포는 git 작업 트리이고 CI 도 checkout 으로 받으므로, 실패는 "환경이 없다"
    #    가 아니라 "무언가 잘못됐다" 이다.
    assert proc.returncode == 0, (
        f"`git ls-files` 가 실패했다(rc={proc.returncode}): "
        f"{proc.stderr.decode('utf-8', 'replace')[:200]}. "
        "추적 목록을 못 읽으면 이 센서는 아무것도 지키지 못한다"
    )
    return [name for name in proc.stdout.decode("utf-8").split("\0") if name]


_ENV_SEGMENT = re.compile(r"(^|\.)env(\.|$)")
"""`env` 가 **점으로 구분된 한 조각**으로 나오는 이름.

⚠️ 처음엔 `startswith(".env") or endswith(".env")` 로 썼다가 양성 대조에 걸렸다 —
`deploy/gcp/production.env.example` 은 **둘 다 아니다**(`.example` 로 끝난다). 그런 이름이
새로 생기면 조용히 통과했을 것이다. `environment.py`·`test_env.py` 는 조각이 아니므로
여전히 걸리지 않는다.
"""


_VENDORED_PREFIXES = ("archive/reference/",)
"""우리가 저자가 아닌 **벤더링된 상류 자료**. 이 센서의 대상은 *이 레포의 설정 파일*이다.

`archive/reference/google-open-knowledge-format/.../src/env.sh` 가 여기 걸린다 — Google 샘플의
venv 활성화 스크립트이고(실제로 열어서 확인했다) 시크릿이 없다. 우리 설정이 아니므로
이름 규칙으로 막을 대상도 아니다.

⚠️ 트리 통째 제외는 그 안의 진짜 유출을 숨길 수 있다. 좁게 유지하고, 여기에 우리 설정을
넣지 않는다 — 아래 양성 대조가 보는 템플릿 3종은 전부 이 접두사 밖에 있다.
"""


def _env_like(tracked: list[str]) -> set[str]:
    """이름에 `env` 조각이 있는 추적 파일 — 디렉터리 위치는 무관하다(벤더링 트리 제외)."""
    return {
        name
        for name in tracked
        if _ENV_SEGMENT.search(name.rsplit("/", 1)[-1]) and not name.startswith(_VENDORED_PREFIXES)
    }


def test_enumeration_is_not_vacuous() -> None:
    """양성 대조 — 열거가 0건이면 아래 단언은 전부 공허하게 통과한다.

    `git ls-files` 가 실패하거나 매칭 규칙이 망가지면 "위반 없음" 과 "검사 못 함" 이
    같은 초록으로 보인다. 알려진 템플릿이 잡히는지 먼저 확인한다.
    """
    found = _env_like(_tracked_files())
    assert _ALLOWED_TEMPLATES <= found, (
        f"알려진 env 템플릿을 열거하지 못했다: {sorted(_ALLOWED_TEMPLATES - found)}. "
        "매칭 규칙이나 git 호출이 깨졌다 — 이 상태에서 아래 테스트의 초록은 무의미하다"
    )


def test_no_unregistered_env_file_is_tracked() -> None:
    """템플릿도 등재된 예외도 아닌 `.env*` 파일이 추적되면 실패한다."""
    unexpected = _env_like(_tracked_files()) - _ALLOWED_TEMPLATES - _KNOWN_TRACKED
    assert not unexpected, (
        f"시크릿을 담을 수 있는 파일이 git 에 추적되고 있다: {sorted(unexpected)}.\n"
        "`git rm --cached <파일>` 로 내리고 `.gitignore` 에 등재하라. "
        "이미 커밋됐다면 파일 삭제로 끝나지 않는다 — 히스토리에 남으므로 "
        "해당 키를 **폐기·재발급**해야 한다"
        "(`docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md` §2)."
    )


def test_known_exception_still_exists() -> None:
    """예외 목록이 실물보다 오래 살아남지 않게 한다.

    등재된 파일이 사라졌는데 목록에 남아 있으면, 그 목록은 다음 사고 때
    **아무 근거 없이 무언가를 면제**하게 된다.
    """
    tracked = set(_tracked_files())
    stale = {name for name in _KNOWN_TRACKED if name not in tracked}
    assert not stale, (
        f"등재된 예외가 더 이상 추적되지 않는다: {sorted(stale)}. "
        "`_KNOWN_TRACKED` 에서도 지워라. "
        "그리고 파일만 지운 것이라면 **키 폐기·재발급이 끝났는지** 확인하라 — "
        "히스토리에 남은 값은 파일 삭제로 무효화되지 않는다(PLAN_49 §0.6.1)."
    )

    # 🔒 빈 집합은 위 단언을 **공허하게** 통과시킨다([[empty-criteria-reads-as-pass]]).
    #    그래서 비었을 때는 반대 방향을 확인한다 — 정말로 추적에서 벗어났는가.
    if not _KNOWN_TRACKED:
        assert ".env.bak.20260815" not in tracked, (
            "예외 목록은 비었는데 `.env.bak.20260815` 가 다시 추적되고 있다. "
            "되돌린 것이라면 회전 상태를 다시 판단해야 한다."
        )


def test_gitignore_would_catch_a_new_env_backup() -> None:
    """사고를 만든 구멍 자체를 고정한다.

    원인은 규칙 위반이 아니라 **규칙 부재**였다: `.gitignore` 가 `.env` 와 `.env.local`
    은 막지만 `.env.bak.20260815` 은 막지 않았다. 새 백업이 같은 방식으로 들어오지
    못하는지 `git check-ignore` 로 실제 판정을 받는다(패턴 문자열을 읽어 추측하지 않는다).
    """
    probe = ".env.bak.20990101"
    proc = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", probe],
        cwd=_REPO_ROOT,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"`{probe}` 이 .gitignore 에 걸리지 않는다. "
        "`.env` 로 시작하는 백업/변형 이름을 막는 패턴을 추가하라 — "
        "`.env.bak.20260815` 이 정확히 이 구멍으로 들어왔다"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 로그·도구 산출물 — 같은 구멍의 두 번째 얼굴 (2026-08-30 실측)
#
# 위 `.env` 사고의 원인은 *"규칙 부재"* 였다. 재진단 때 같은 부재를 두 군데 더 찾았다:
#
#   1. `*.log` 규칙이 **아예 없었다.** 추적된 `.log` 는 0건이었지만 그것은 **상태**이지
#      규칙이 아니다 — `git add -A` 한 번이 상태를 바꾼다. 실제로 루트에 미ignore
#      로그 13개가 쌓여 있었고 그중 `cap3.log` 에 **JWT 형태 토큰**이 있었다.
#   2. `.gitignore` 의 도구-산출물 구간이 `.codex-tmp/`(하이픈) **한 줄 열거**였는데
#      디스크의 실물은 `.codex_tmp/`(밑줄)·`.codex-docx-work/` 였다. 글자 하나가
#      달라서 79MB 가 `??` 로 남아 있었다.
#
# 🔒 **양성 대조가 이 묶음의 핵심이다.** 2를 `.codex*/` 로 "고치면" `.codex/` 자체가
#    걸려 **미러 자산 전체가 조용히 ignore 된다** — 그러면 `test_harness_selfcheck` 의
#    parity 센서가 다음에 무언가를 놓친다. 그래서 *"걸려야 할 것"* 과 *"걸리면 안 되는
#    것"* 을 함께 고정한다([[existence-check-is-not-correctness]]).
# ─────────────────────────────────────────────────────────────────────────────


def _is_ignored(path: str) -> bool:
    """`.gitignore` 의 **실판정**. 패턴 문자열을 읽어 추측하지 않는다."""
    proc = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path],
        cwd=_REPO_ROOT,
        capture_output=True,
        check=False,
    )
    return proc.returncode == 0


_MUST_BE_IGNORED = (
    "harness-20990101.log",
    "web/harness-20990101.log",
    ".codex_tmp/scratch.md",
    ".codex-docx-work/scratch.md",
    ".codex-tmp/scratch.md",
)
"""들어오면 안 되는 산출물 — 각 줄이 실제로 겪은 이름의 미래 버전이다."""

_MUST_STAY_VISIBLE = (
    ".codex/prompts/skills/infra-ops/SKILL.md",
    ".codex/prompts/agents/e2e-healer.md",
    ".claude/skills/infra-ops/SKILL.md",
)
"""🔒 미러 자산. 위 패턴을 넓히다가 이것들을 삼키면 미러 센서가 실명한다."""


def test_no_log_file_is_tracked() -> None:
    """로그가 추적되면 실패한다.

    로그는 서버 출력이라 DSN·토큰·env 덤프가 섞일 수 있다. 실제로 재진단 때 루트
    로그 하나에서 JWT 형태 문자열이 나왔다(값은 읽지 않고 패턴만 셌다).
    """
    tracked_logs = sorted(name for name in _tracked_files() if name.endswith(".log"))
    assert not tracked_logs, (
        f"로그가 git 에 추적되고 있다: {tracked_logs}.\n"
        "`git rm --cached <파일>` 로 내려라. 값이 들어 있었다면 파일 삭제로 끝나지 "
        "않는다 — 히스토리에 남으므로 해당 자격증명을 **폐기·재발급**해야 한다."
    )


def test_gitignore_blocks_logs_and_tool_scratch() -> None:
    """들어오는 **문**을 본다 — `git ls-files` 에는 정의상 나타나지 않는 결함이다."""
    leaking = [path for path in _MUST_BE_IGNORED if not _is_ignored(path)]
    assert not leaking, (
        f".gitignore 가 이 산출물들을 막지 않는다: {leaking}. "
        "열거가 아니라 **포괄**로 막아라 — `.codex-tmp/` 한 줄이 `.codex_tmp/`(밑줄)과 "
        "`.codex-docx-work/` 를 놓친 것이 정확히 이 결함이었다(2026-08-30)."
    )


def test_ignore_patterns_do_not_swallow_mirrored_assets() -> None:
    """양성 대조 — 위 패턴이 **너무 넓지 않은지**.

    `.codex-*/`·`.codex_*/` 를 `.codex*/` 로 줄이면 위 테스트는 그대로 통과하면서
    `.codex/` 전체가 ignore 된다. 그러면 미러 불변식(`AGENTS.md` ·
    `test_harness_selfcheck.py`)이 지키는 자산이 조용히 사라진다.
    """
    swallowed = [path for path in _MUST_STAY_VISIBLE if _is_ignored(path)]
    assert not swallowed, (
        f"미러 자산이 .gitignore 에 걸렸다: {swallowed}. "
        "도구 산출물 패턴이 너무 넓다 — `.codex/`(prompts·skills)는 추적 대상이다."
    )


def test_the_probe_can_actually_fail() -> None:
    """양성 대조 — `_is_ignored` 가 항상 True/False 만 돌려주는 고장이 아닌지.

    이 파일의 다른 대조와 같은 이유다: 판정기가 망가지면 위 셋이 전부 공허해진다.
    """
    assert _is_ignored("node_modules/x"), "확실히 ignore 인 경로가 False 로 나온다"
    assert not _is_ignored("AGENTS.md"), "추적 중인 파일이 True 로 나온다"
