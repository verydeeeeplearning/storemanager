"""자동 대응이 가진 권한의 한계 (PLAN_62 Phase 6 · `.infra` §12.5·W9 · D62-07).

## 🔴 propose-only 는 코드가 아니라 권한이 만든다

자동 대응이 머지하지 못하는 이유가 *"그렇게 짰기 때문"* 이면 그 분기를 지우는 순간 권한이
열린다. 그래서 이 파일이 보는 것은 워크플로의 `permissions` 블록과 실제로 실행되는 명령이지
주석이나 산문이 아니다.

## 🔴 금지 목록을 손으로 적지 않는다

⚠️ 시크릿 이름을 여기에 나열하면 그 목록과 워크플로가 **따로 늙는다.** 목록 넷이
완벽히 일치하면서 넷 다 틀린 적이 이 레포에 있다. 그래서 제품 시크릿의 정의를
*"자동 대응 자신을 뺀 나머지 워크플로가 참조하는 것"* 으로 **파생**시킨다.

🔴 처음에는 배포 워크플로 둘에서만 파생시켰다가 목록이 **하나**가 됐다(실측). 파생이라고
옳은 것이 아니다. 무엇에서 파생시키는가가 정확해야 하고, 그것을 확인하는 것이 양성 대조다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from src.domain.ops.remediation import (
    BLOCKING_LABEL,
    ENABLING_LABEL,
    MAX_ATTEMPTS,
    RemediationVerdict,
    decide,
    is_writable,
    refused_writes,
)

WORKFLOW = Path(".github/workflows/ops-remediation.yml")

#: 워크플로 디렉터리. 자동 대응 자신을 뺀 **나머지 전부**가 참조하는 시크릿이 곧
#: "제품 시크릿" 이다.
#:
#: 🔴 처음에는 배포 워크플로 둘에서만 파생시켰다. 그런데 그 둘이 참조하는 시크릿은
#: `DISCORD_WEBHOOK_URL` **하나**뿐이라(실측), 그 목록으로는
#: `SUPABASE_SERVICE_ROLE_KEY` 를 자동 대응이 써도 통과했다. 파생이라고 해서 옳은 것이
#: 아니다. **무엇에서 파생시키는가**가 정확해야 한다.
_WORKFLOW_DIR = Path(".github/workflows")

#: 파생 결과가 이보다 적으면 파생 자체가 깨진 것이다(현재 9종).
#: ⚠️ 이 양성 대조가 없으면 "금지 목록이 비었다" 와 "위반이 없다" 가 같은 초록이 된다.
_MINIMUM_PRODUCT_SECRETS = 5

#: 있으면 propose-only 가 아니게 되는 권한.
_FORBIDDEN_PERMISSIONS = {
    "deployments": "배포를 직접 트리거할 수 있다",
    "id-token": "GCP WIF 로 프로덕션에 들어갈 수 있다",
    "packages": "레지스트리에 이미지를 밀어 넣을 수 있다",
}

_SECRET_REFERENCE = re.compile(r"secrets\.([A-Z0-9_]+)")


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    assert WORKFLOW.exists(), f"{WORKFLOW} 가 없다. 자동 대응 워크플로가 사라졌다"
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


@pytest.fixture(scope="module")
def source(workflow: dict[str, Any]) -> str:
    """🔴 **원문이 아니라 파싱 결과를 문자열로 되돌려 준다.**

    처음에는 원문을 읽었더니 시크릿 검사가 `secrets.X` 를 잡아 실패했다. 걸린 것은 배선이
    아니라 *"`if:` 에 `secrets.X` 를 쓰면 안 된다"* 고 적은 **주석**이었다.

    ⚠️ 이번엔 시끄럽게 실패해서 다행이었지만 반대 방향이 진짜 위험하다: 주석의 설명이
    단언을 **만족시켜** 배선이 없는데도 초록이 되는 경우다. 파서는 주석을 버리므로 여기
    남는 것은 **실행되는 것뿐**이다.
    """
    return yaml.safe_dump(workflow, allow_unicode=True, default_flow_style=False)


def _run_blocks(workflow: dict[str, Any]) -> list[str]:
    """실행되는 셸 본문만 모은다.

    🔒 주석이 아니라 **명령**을 본다. 금지어를 설명하는 주석이 단언을 만족시키거나
    반대로 실패시키는 사고를 이 세션에서 이미 두 번 겪었다.
    """
    blocks: list[str] = []
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            run = step.get("run")
            if isinstance(run, str):
                blocks.append(run)
    return blocks


# ── ① 머지·배포 권한이 없다 ───────────────────────────────────────────────────
@pytest.mark.parametrize(("permission", "why"), sorted(_FORBIDDEN_PERMISSIONS.items()))
def test_no_job_holds_a_deploy_grade_permission(
    workflow: dict[str, Any], permission: str, why: str
) -> None:
    granted = [
        name
        for name, job in workflow["jobs"].items()
        if permission in (job.get("permissions") or {})
    ]
    assert not granted, f"{granted} 가 `{permission}` 를 가졌다: {why}"

    top = workflow.get("permissions") or {}
    assert permission not in top, f"워크플로 기본 권한에 `{permission}` 가 있다: {why}"


def test_the_workflow_never_merges_or_launches_a_deploy(workflow: dict[str, Any]) -> None:
    """🔴 권한이 없어도 명령이 있으면 안 된다.

    권한은 나중에 넓어질 수 있고, 그때 남아 있던 명령이 곧바로 동작한다.
    """
    commands = "\n".join(_run_blocks(workflow))
    for forbidden in ("gh pr merge", "gh workflow run", "gh release create"):
        assert forbidden not in commands, f"`{forbidden}` 가 있다. 자동 대응은 제안만 한다"


def test_actions_write_is_not_granted(workflow: dict[str, Any]) -> None:
    """`actions: write` 는 다른 워크플로를 기동시킬 수 있다. 배포도 그중 하나다."""
    for name, job in workflow["jobs"].items():
        assert (job.get("permissions") or {}).get("actions") != "write", (
            f"{name} 이 `actions: write` 를 가졌다. 배포 워크플로를 기동할 수 있다"
        )


# ── ② main 직접 push 가 거부된다 ──────────────────────────────────────────────
def test_every_push_targets_the_dedicated_branch(workflow: dict[str, Any]) -> None:
    """🔴 push 대상이 `main` 이면 propose-only 가 아니라 그냥 배포다."""
    pushes = [
        line.strip()
        for block in _run_blocks(workflow)
        for line in block.splitlines()
        if re.search(r"\bgit\s+push\b", line)
    ]
    assert pushes, "push 하는 줄이 없다. 스크립트가 바뀌었다면 이 테스트도 고쳐야 한다"

    for line in pushes:
        assert "${BRANCH}" in line, f"전용 브랜치가 아닌 곳으로 push 한다: {line}"
        assert not re.search(r"\bmain\b", line), f"main 으로 push 한다: {line}"


def test_the_branch_name_comes_from_the_validated_gate(workflow: dict[str, Any]) -> None:
    """⚠️ 브랜치 이름을 워크플로에서 조립하면 지문 검증을 건너뛴다.

    지문은 이슈 라벨에서 온 값이고, 그것이 그대로 `git` 인자가 된다.
    """
    propose = workflow["jobs"]["propose"]
    assert propose["env"]["BRANCH"] == "${{ needs.gate.outputs.branch }}", (
        "브랜치 이름이 게이트의 출력이 아니다. 검증되지 않은 값이 git 인자가 된다"
    )


# ── ③ 시크릿 격리 ────────────────────────────────────────────────────────────
def test_no_product_secret_is_reachable(source: str) -> None:
    """🔴 목록을 손으로 적지 않고 **배포 워크플로에서 파생**시킨다.

    새 제품 시크릿이 생기면 이 테스트가 자동으로 그것까지 막는다. 손으로 적었다면
    새 시크릿이 추가된 날 이 게이트는 조용히 한 칸 좁아졌을 것이다.
    """
    product: set[str] = set()
    for path in sorted(_WORKFLOW_DIR.glob("*.yml")):
        if path.name == WORKFLOW.name:
            continue
        product |= set(_SECRET_REFERENCE.findall(path.read_text(encoding="utf-8")))
    assert len(product) >= _MINIMUM_PRODUCT_SECRETS, (
        f"제품 시크릿을 {len(product)}개밖에 찾지 못했다: {sorted(product)}. "
        "파생이 좁아졌다면 이 게이트는 아무것도 막지 않는다"
    )

    used = set(_SECRET_REFERENCE.findall(source))
    leaked = sorted(used & product)
    assert not leaked, (
        f"자동 대응이 제품 시크릿을 참조한다: {leaked}. "
        "ops 경계가 무너지면 자동화가 프로덕션 데이터에 닿는다"
    )


def test_the_only_secret_it_uses_is_its_own(source: str) -> None:
    used = set(_SECRET_REFERENCE.findall(source))
    assert used <= {"OPS_REMEDIATION_API_KEY"}, f"예상 밖의 시크릿을 쓴다: {sorted(used)}"


# ── ④ 라벨 게이팅 ────────────────────────────────────────────────────────────
def test_the_enabling_label_is_required() -> None:
    assert decide(labels=[], attempts=0, fingerprint="a" * 16).verdict is (
        RemediationVerdict.NOT_ENABLED
    )


def test_a_similar_label_does_not_enable_it() -> None:
    """🔒 부분 일치로 열면 `ops-auto-disabled` 같은 이름이 기동시킨다."""
    decision = decide(labels=[f"{ENABLING_LABEL}-disabled"], attempts=0, fingerprint="a" * 16)
    assert decision.verdict is RemediationVerdict.NOT_ENABLED


def test_a_false_positive_mark_wins_over_the_enabling_label() -> None:
    """🔴 사람이 오탐이라고 적었으면 다른 라벨이 무엇이든 멈춘다.

    ⚠️ 순서가 뒤집히면 `ops-auto` 가 붙어 있는 한 오탐 표시가 무시된다. 사람의 판단을
    기계가 덮어쓰는 방향이라 특히 나쁘다.
    """
    decision = decide(labels=[ENABLING_LABEL, BLOCKING_LABEL], attempts=0, fingerprint="a" * 16)
    assert decision.verdict is RemediationVerdict.MARKED_FALSE_POSITIVE


def test_the_workflow_reads_the_whole_label_set_not_just_the_event(source: str) -> None:
    """🔴 `issues: [labeled]` 의 이벤트는 **방금 붙은 라벨 하나**만 말한다.

    이미 `false-positive` 가 붙은 이슈에 누군가 `ops-auto` 를 붙이면 이벤트는 `ops-auto`
    라고 말한다. 그 한 값만 보면 오탐 표시를 무시하고 기동한다.
    """
    assert "--json labels" in source, (
        "이슈의 라벨 전체를 다시 읽지 않는다. 이벤트의 라벨 하나만 보면 오탐 표시를 놓친다"
    )


# ── ⑤ 재시도 상한 ────────────────────────────────────────────────────────────
def test_the_attempt_cap_is_two() -> None:
    assert MAX_ATTEMPTS == 2, "`.infra` §12.5 가 이슈당 2회로 정했다"


@pytest.mark.parametrize("attempts", [0, 1])
def test_attempts_below_the_cap_are_allowed(attempts: int) -> None:
    decision = decide(labels=[ENABLING_LABEL], attempts=attempts, fingerprint="a" * 16)
    assert decision.should_attempt


@pytest.mark.parametrize("attempts", [2, 3, 99])
def test_attempts_at_or_above_the_cap_are_refused(attempts: int) -> None:
    """🔒 `>=` 다. `>` 로 쓰면 상한이 2일 때 **세 번** 돈다."""
    decision = decide(labels=[ENABLING_LABEL], attempts=attempts, fingerprint="a" * 16)
    assert decision.verdict is RemediationVerdict.ATTEMPTS_EXHAUSTED
    assert decision.branch is None


def test_a_failed_attempt_is_still_counted(workflow: dict[str, Any]) -> None:
    """🔴 성공한 시도만 세면 계속 실패하는 이슈가 **영원히** 재시도된다.

    그래서 시도 표지를 남기는 단계는 `always()` 여야 한다.
    """
    steps = workflow["jobs"]["propose"]["steps"]
    recorders = [
        step for step in steps if "storeos-remediation-attempt" in str(step.get("run", ""))
    ]
    assert len(recorders) == 1, f"시도 표지를 남기는 단계가 하나가 아니다: {len(recorders)}"
    assert "always()" in str(recorders[0].get("if", "")), (
        "시도 기록이 always() 가 아니다. 실패한 시도가 세어지지 않아 상한이 무력해진다"
    )


def test_runs_are_queued_not_cancelled(workflow: dict[str, Any]) -> None:
    """⚠️ 취소하면 `always()` 단계가 돌지 않을 수 있고, 세지 못한 시도는 상한을 무력화한다."""
    concurrency = workflow.get("concurrency") or {}
    assert concurrency.get("cancel-in-progress") is False, (
        "진행 중 실행을 취소하면 시도 기록이 사라져 상한이 무력해진다"
    )


# ── 지문 검증 ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "fingerprint", ["", "../evil", "a" * 15, "A" * 16, "zz" * 8, "a" * 16 + "b"]
)
def test_an_unusable_fingerprint_never_becomes_a_branch(fingerprint: str) -> None:
    """🔴 지문은 그대로 `git` 인자가 된다. 검증하지 않으면 이름으로 무엇이든 넣을 수 있다."""
    decision = decide(labels=[ENABLING_LABEL], attempts=0, fingerprint=fingerprint)
    assert decision.verdict is RemediationVerdict.UNUSABLE_FINGERPRINT
    assert decision.branch is None


def test_a_valid_fingerprint_produces_a_scoped_branch() -> None:
    decision = decide(labels=[ENABLING_LABEL], attempts=0, fingerprint="0123456789abcdef")
    assert decision.branch == "ops-auto/0123456789ab"


# ── 쓰기 허용 범위 ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", ["src/domain/ops/defect.py", "test/unit/ops/test_x.py"])
def test_the_agent_may_write_code_and_tests(path: str) -> None:
    assert is_writable(path)


@pytest.mark.parametrize(
    ("path", "why"),
    [
        (
            ".github/workflows/backend-tests.yml",
            "게이트의 자기수정이다. 게이트를 무력화한 변경이 자기 자신을 통과시킨다",
        ),
        (".github/workflows/ops-remediation.yml", "자기 자신의 가드를 고칠 수 있다"),
        ("infra/terraform/envs/prod/main.tf", "실 리소스 선언이다"),
        ("deploy/api/Dockerfile", "이미지 표면이 바뀐다"),
        ("pyproject.toml", "런타임 의존이 바뀐다"),
        ("uv.lock", "런타임 의존이 바뀐다"),
        (".env.example", "운영자 설정 표면이다"),
        (".claude/agents/e2e-healer.md", "미러 불변식이 걸린 쌍의 한쪽이다"),
        (".codex/prompts/agents/e2e-healer.md", "미러 불변식이 걸린 쌍의 한쪽이다"),
        (
            "src/infrastructure/persistence/migrations/0098_x.sql",
            "스키마 변경은 forward-only 경계에서 되돌릴 수 없다",
        ),
    ],
)
def test_the_agent_may_not_write_outside_code_and_tests(path: str, why: str) -> None:
    assert not is_writable(path), f"{path} 에 쓸 수 있으면 안 된다: {why}"


def test_an_unresolvable_path_is_refused_not_ignored() -> None:
    """🔒 판정 불가는 허용이 아니다.

    ⚠️ `..` 를 접었다면 `src/../.github/workflows/x.yml` 이 `src` 로 시작하는 것처럼
    보였을 것이다. 그것이 정규화를 공용 모듈 하나로 모은 이유다.
    """
    for path in ("", "   ", "../etc/passwd", "src/../.github/workflows/x.yml"):
        assert not is_writable(path), f"{path!r} 가 허용됐다"


def test_refusals_name_the_paths() -> None:
    """🔒 "제안이 거부됐다" 한 문장이면 다음에 나오는 제안은 판정기를 끄는 것이다."""
    refused = refused_writes(["src/a.py", ".github/workflows/x.yml", "test/b.py", "infra/c.tf"])
    assert refused == (".github/workflows/x.yml", "infra/c.tf")


def test_the_write_allowlist_is_an_allowlist() -> None:
    """🔴 차단 목록이었다면 새 최상위 디렉터리가 생길 때마다 아무도 묻지 않는다.

    허용 목록이면 새 디렉터리는 아무것도 안 해도 잠겨 있다. 이 단언은 그 방향을 고정한다.
    """
    assert not is_writable("brand_new_toplevel/whatever.py")
