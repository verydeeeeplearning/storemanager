"""조건부 자동 배포 판정기 (PLAN_62 Phase 6 · `.infra` §12.6·W10).

## 🔴 이 판정기가 틀리는 방향은 대칭이 아니다

수동이어야 할 것을 자동으로 분류하면 **되돌릴 수 없는 배포**가 나간다. 이 레포의
`backend-deploy.yml` 에는 forward-only 경계가 있어서, digest 없는 리비전을 지운 뒤에는
자동 롤백이 의도적으로 꺼진다. 반대로 자동이어야 할 것을 수동으로 분류하면 사람이 버튼을
한 번 더 누른다.

⚠️ 그래서 이 파일의 단언은 *"표의 각 행이 맞는가"* 만 묻지 않는다. **분류되지 않은
입력이 수동으로 떨어지는가**를 함께 묻는다. 그것이 spec 의 수용 기준이다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.deploy.auto_deploy import DeployMode, classify_changed_paths


def _mode(*paths: str) -> DeployMode:
    return classify_changed_paths(paths).mode


# ── §12.6 표의 각 행 ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("path", "why"),
    [
        (
            "src/infrastructure/persistence/migrations/0097_add_column.sql",
            "스키마 변경은 forward-only 경계에서 자동 롤백이 불가능하다",
        ),
        ("deploy/api/Dockerfile", "배포 자체의 형태가 바뀐다"),
        ("deploy/local/ingest-worker/Dockerfile", "배포 자체의 형태가 바뀐다"),
        (".github/workflows/backend-deploy.yml", "배포 파이프라인의 자기수정이다"),
        ("scripts/db/migrate_storeos.py", "배포 잡의 동작이 바뀐다"),
        ("scripts/db/setup_storeos_checkpointer.py", "배포 잡의 동작이 바뀐다"),
        ("scripts/db/bootstrap_storeos_runtime.py", "배포 잡의 동작이 바뀐다"),
        ("scripts/db/contract_runtime_executable_digest.py", "배포 잡의 동작이 바뀐다"),
        ("pyproject.toml", "런타임 의존이 바뀌면 이미지 표면이 바뀐다"),
        ("uv.lock", "런타임 의존이 바뀌면 이미지 표면이 바뀐다"),
    ],
)
def test_manual_rows(path: str, why: str) -> None:
    assert _mode(path) is DeployMode.MANUAL, f"{path} 는 수동이어야 한다: {why}"


@pytest.mark.parametrize(
    "path",
    [
        "src/application/ops/record_defect.py",
        "src/domain/ops/defect.py",
        "web/app/today/page.tsx",
        "test/unit/ops/test_defect_fingerprint.py",
        "docs/plans/PLAN_62_production_platform_v2.md",
    ],
)
def test_automatic_rows(path: str) -> None:
    assert _mode(path) is DeployMode.AUTOMATIC, f"{path} 는 리비전 롤백으로 복구 가능하다"


# ── fail-closed ──────────────────────────────────────────────────────────────
def test_an_unlisted_path_falls_to_manual() -> None:
    """🔴 **표에 없는 경로는 자동이 아니라 수동이다.**

    이 기본값이 뒤집히면 새 최상위 디렉터리가 생길 때마다 아무도 판단하지 않은 것이
    자동으로 나간다. 자동 목록에 이름을 올리는 것은 언제나 명시적 행위여야 한다.
    """
    assert _mode("infra/terraform/envs/prod/main.tf") is DeployMode.MANUAL
    assert _mode("AGENTS.md") is DeployMode.MANUAL
    assert _mode("e2e/tests/today.spec.ts") is DeployMode.MANUAL


def test_a_workflow_that_is_not_the_deploy_pipeline_is_still_manual() -> None:
    """⚠️ 게이트를 고치는 변경이 자동으로 나가면, 게이트를 무력화한 커밋이 **자기 자신을**
    통과시켜 배포된다. 표가 그것을 이름으로 적지 않았어도 fail-closed 가 잡는다.
    """
    assert _mode(".github/workflows/backend-tests.yml") is DeployMode.MANUAL
    assert _mode(".github/workflows/infra-drift.yml") is DeployMode.MANUAL


def test_an_unlisted_script_is_manual() -> None:
    """⚠️ `scripts/` 는 자동 목록에 없으므로 **넷이 아니어도** 이미 수동이다.

    그러면 파일명 접두사 규칙은 판정에 영향이 없어 죽은 코드처럼 보인다. 그렇지 않은
    이유는 둘이다. 첫째, 보고되는 **사유**가 달라진다(알려진 배포 잡 vs 분류 불가).
    둘째, 나중에 누군가 `scripts/**` 를 자동 목록에 올려도 그 넷은 붙잡힌 채로 남는다.
    """
    assert _mode("scripts/seed/seed_local_dev.py") is DeployMode.MANUAL
    assert classify_changed_paths(["scripts/seed/seed_local_dev.py"]).unclassified_paths == (
        "scripts/seed/seed_local_dev.py",
    )
    assert classify_changed_paths(["scripts/db/migrate_storeos.py"]).manual_paths == (
        "scripts/db/migrate_storeos.py",
    )


def test_the_script_rule_matches_the_filename_not_the_folder() -> None:
    """🔴 `.infra` §12.6 의 경로가 낡았다.

    표는 `scripts/migrate*.py` 라고 적었는데 그 뒤 스크립트 32개가 용도별 7폴더로
    재배치돼(`258cd250`) 실제 경로는 `scripts/db/migrate_storeos.py` 다. 전체 경로로
    비교했다면 배포 잡 스크립트 넷이 전부 규칙에서 빠졌을 것이다.

    🔒 파일명으로 비교하므로 다음 재배치도 견딘다.
    """
    assert _mode("scripts/db/migrate_storeos.py") is DeployMode.MANUAL
    assert _mode("scripts/migrate_storeos.py") is DeployMode.MANUAL
    assert _mode("scripts/anywhere/deeper/migrate_storeos.py") is DeployMode.MANUAL


def test_no_changes_is_manual() -> None:
    """변경이 없으면 배포할 것도 없다. 자동으로 부르면 빈 배포가 승격된다."""
    assert classify_changed_paths([]).mode is DeployMode.MANUAL


# ── 섞였을 때 ────────────────────────────────────────────────────────────────
def test_one_manual_path_makes_the_whole_change_manual() -> None:
    """🔴 부분 자동 배포라는 것은 없다.

    한 커밋의 일부만 나가면 배포된 코드가 **어느 커밋에도 대응하지 않는다.**
    """
    decision = classify_changed_paths(
        [
            "src/application/ops/record_defect.py",
            "web/app/today/page.tsx",
            "src/infrastructure/persistence/migrations/0097_add_column.sql",
        ]
    )
    assert decision.mode is DeployMode.MANUAL
    assert decision.manual_paths == (
        "src/infrastructure/persistence/migrations/0097_add_column.sql",
    )


def test_the_decision_names_why_it_is_manual() -> None:
    """🔒 사유 없는 fail-closed 는 곧 우회당한다.

    사람이 *"왜 또 수동인가"* 를 물을 때 답이 없으면, 다음에 나오는 제안은 판정기를
    끄는 것이다.
    """
    decision = classify_changed_paths(["Makefile", "uv.lock"])
    assert decision.manual_paths == ("uv.lock",)
    assert decision.unclassified_paths == ("Makefile",)


# ── 경로 비교의 함정 ──────────────────────────────────────────────────────────
def test_prefix_matching_does_not_leak_across_directory_names() -> None:
    """🔴 `startswith("deploy")` 는 `deployment/` 를 함께 잡는다.

    반대 방향도 있다: `migrations` 를 문자열 접두사로 비교하면 `migrations_old/` 가
    **수동에서 새 나간다.** 그래서 조각 단위로만 비교한다.
    """
    # `deployment/` 는 `deploy/` 가 아니다. 자동 목록에도 없으므로 fail-closed 로 수동이다.
    decision = classify_changed_paths(["deployment/notes.md"])
    assert decision.manual_paths == (), "deploy/** 규칙이 다른 디렉터리를 잡았다"
    assert decision.unclassified_paths == ("deployment/notes.md",)

    # `migrations_old/` 는 마이그레이션 디렉터리가 아니고 `src/` 아래이므로 자동이다.
    assert _mode("src/infrastructure/persistence/migrations_old/x.py") is DeployMode.AUTOMATIC


def test_windows_separators_are_normalized() -> None:
    """⚠️ 이 레포는 Windows 에서 개발된다. 구분자가 다르면 규칙이 통째로 빗나가고,
    그 빗나감은 **자동 쪽으로도** 일어날 수 있다.
    """
    assert _mode("src\\infrastructure\\persistence\\migrations\\0097.sql") is DeployMode.MANUAL
    assert _mode("src\\domain\\ops\\defect.py") is DeployMode.AUTOMATIC


def test_traversal_is_not_folded_into_the_tree() -> None:
    """🔒 `..` 를 접으면 트리 밖을 가리키던 경로가 트리 안으로 들어온다.

    그 이동이 자동 판정을 만들어 낼 수 있으므로 접지 않고 수동으로 떨어뜨린다.
    """
    assert _mode("src/../deploy/api/Dockerfile") is DeployMode.MANUAL

    # ⚠️ 반면 앞의 `./` 는 같은 경로를 가리키는 다른 표기일 뿐이다. `PurePosixPath` 가
    #    이미 버리므로(실측) 자동으로 남는 것이 옳다. 이것까지 수동으로 떨어뜨리면
    #    fail-closed 가 아니라 그냥 오분류다.
    assert _mode("./src/domain/ops/defect.py") is DeployMode.AUTOMATIC


def test_blank_paths_are_unclassified_not_ignored() -> None:
    """빈 문자열을 조용히 건너뛰면 '변경 없음'과 구별되지 않는다."""
    decision = classify_changed_paths(["   ", "src/domain/ops/defect.py"])
    assert decision.mode is DeployMode.MANUAL
    assert decision.unclassified_paths == ("   ",)
