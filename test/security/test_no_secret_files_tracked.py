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
    }
)
"""값이 아니라 **키 이름만** 담는 템플릿. 추적돼야 맞다."""

_KNOWN_TRACKED = frozenset({".env.bak.20260815"})
"""이미 추적 중이며 **제거가 GCP 마이그레이션으로 이연된** 파일 (PLAN_49 §0.6.1 · §0.7 결정 3).

⚠️ 이 집합이 비는 날 = 실제 키 폐기·재발급이 끝난 날이어야 한다. 파일만 지우고 키를
그대로 쓰면 히스토리에 남은 값이 여전히 유효하다 — `git rm` 은 폐기가 아니다.
"""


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


_VENDORED_PREFIXES = ("reference/",)
"""우리가 저자가 아닌 **벤더링된 상류 자료**. 이 센서의 대상은 *이 레포의 설정 파일*이다.

`reference/google-open-knowledge-format/.../src/env.sh` 가 여기 걸린다 — Google 샘플의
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
