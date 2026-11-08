"""레거시 정리의 경계 (PLAN_62 Phase 8).

## 🔴 이 파일은 "무엇을 지울까" 가 아니라 "무엇을 지키나" 를 적는다

정리 작업에서 손해가 나는 자리는 대개 **정리해도 될 것처럼 생긴 것**이다. 그래서 이
센서의 무게는 삭제 목록이 아니라 보호 목록에 있다.

⚠️ 그리고 이 파일은 Phase 8 이 시작되기 **전부터** 값을 낸다. 정리는 계획된 시점에만
일어나지 않는다. 트리를 훑는 누구든(사람이든 에이전트든) 정리해도 될 것처럼 생긴 것을
지울 수 있고, 그 삭제는 조용하다.

## 🔴 삭제보다 위험한 것은 대체재 없는 삭제다

이 레포는 `grep` 으로 *"호출자 0건"* 을 확인하고 내린 판단이 7번 틀렸다. 조립된 경로는
전체 문자열이 소스에 없어 열거 도구가 보지 못하기 때문이다. 그래서 여기서는 호출자를
세지 않고 **대체재가 실재하는가**를 묻는다. 정리는 옮기는 일이지 없애는 일이 아니므로,
대상이 사라졌는데 대체재가 없으면 그것은 정리가 아니라 손실이다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test.support.composition_source import composition_source

ROOT = Path(__file__).resolve().parents[2]

#: 🔒 **지우지 않는다.** 이름이 `archive/` 라서, 또는 `docs/` 라서 정리 대상처럼 보이지만
#: 아니다. 값은 지키는 이유이며, 이유가 사라지면 항목도 함께 내려야 한다.
PROTECTED: dict[str, str] = {
    "archive/mobile": (
        "동결이지 삭제가 아니다. 테스트 61개가 회귀 센서로 계속 돈다. 더 만들지 않을 뿐이다"
    ),
    "archive/reference": "playbook·handbook 의 참조 계층이다. 죽은 코드가 아니라 문서다",
    "docs/release/lab01": "이름만 docs 다. 실행 번들의 입력이라 지우면 조립이 깨진다",
    "docs/runbooks": "이름만 docs 다. readiness 게이트가 읽는다",
}

#: 레거시 대상과 그것을 대체하는 것. **대상이 사라졌다면 대체재는 반드시 있어야 한다.**
#:
#: ⚠️ 반대는 강제하지 않는다. 대체재가 먼저 생기고 대상이 한동안 남아 있는 것은 정상적인
#: 이행 상태다. Phase 8 이 그 상태를 닫는다.
REPLACEMENTS: tuple[tuple[str, str, str], ...] = (
    (
        "deploy/gcp/bootstrap-production.sh",
        "infra/terraform/envs/prod/main.tf",
        "셸 부트스트랩의 자원 생성을 Terraform 이 대체한다",
    ),
    (
        "deploy/gcp/production.env.example",
        "infra/terraform/envs/prod/terraform.tfvars.example",
        "환경 식별자의 정본이 tfvars 로 옮겨졌다",
    ),
)

#: 부트스트랩 안에서 **Terraform 이 대체하지 못하는** 함수.
#:
#: 🔴 이것이 Phase 8 의 핵심 함정이다. 부트스트랩을 통째로 지우면 이 기능을 잃는데,
#: 잃었다는 사실은 다음번 신규 프로젝트를 세울 때까지 드러나지 않는다.
UNREPLACEABLE_BOOTSTRAP_FUNCTION = "set_github_variables"

_BOOTSTRAP = Path("deploy/gcp/bootstrap-production.sh")
_TF_VERSIONS = Path("infra/terraform/envs/prod/versions.tf")


@pytest.mark.parametrize(("path", "why"), sorted(PROTECTED.items()))
def test_protected_paths_are_not_cleaned_up(path: str, why: str) -> None:
    """🔒 보호 대상이 사라지면 그 자리에서 발화한다.

    ⚠️ 이 단언이 빨개졌을 때 고칠 것은 대개 코드가 아니라 **삭제한 행위**다. 정말로
    내려야 하는 항목이라면 `PROTECTED` 에서 이유와 함께 지우는 것이 먼저다.
    """
    assert (ROOT / path).exists(), f"{path} 가 사라졌다. 지키던 이유: {why}"


@pytest.mark.parametrize(("legacy", "replacement", "why"), REPLACEMENTS)
def test_nothing_is_deleted_before_its_replacement_exists(
    legacy: str, replacement: str, why: str
) -> None:
    """🔴 대상이 사라졌다면 대체재는 반드시 있어야 한다.

    정리는 옮기는 일이지 없애는 일이 아니다. 대체재 없이 대상만 사라지면 그것은 정리가
    아니라 손실이고, 손실은 배포한 뒤에야 드러난다.
    """
    if (ROOT / legacy).exists():
        pytest.skip(f"{legacy} 가 아직 있다. 이행 중인 정상 상태다")
    assert (ROOT / replacement).exists(), (
        f"{legacy} 를 지웠는데 대체재 {replacement} 가 없다. {why}"
    )


def test_the_unreplaceable_bootstrap_function_is_registered() -> None:
    """🔴 Terraform 이 GitHub 저장소 변수를 설정하지 못한다는 사실을 코드로 고정한다.

    `versions.tf` 가 선언한 provider 가 `google` 하나뿐이면 GitHub API 를 부를 수단이
    없다(실측 2026-09-03). 그동안 부트스트랩의 `set_github_variables` 는 **대체되지 않은
    상태**이므로 함께 지우면 안 된다.

    ⚠️ 나중에 GitHub provider 를 더하면 이 단언이 빨개진다. 그때가 이 함수를 실제로
    지워도 되는 시점이고, 그 판단을 사람이 하도록 여기서 멈춰 세운다.

    🔒 provider 가 없는 동안에는 부트스트랩이 **존재하는 것 자체**를 요구한다. 없어진
    상태를 skip 으로 넘기면 잃어버린 상태가 초록으로 보인다.
    """
    has_github_provider = "github" in (ROOT / _TF_VERSIONS).read_text(encoding="utf-8")
    if has_github_provider:
        pytest.fail(
            "Terraform 에 GitHub provider 가 생겼다. 이제 "
            f"`{UNREPLACEABLE_BOOTSTRAP_FUNCTION}` 을 Terraform 으로 옮길 수 있다. "
            "PLAN_62 Phase 8 의 표와 이 테스트를 함께 갱신하라"
        )

    # 🔴 여기서 skip 하면 안 된다. 부트스트랩이 사라졌는데 Terraform 이 아직 그 일을
    #    못 하는 상태가 **정확히 잃어버린 상태**이고, skip 은 그것을 초록으로 그린다.
    #    처음 이 파일을 쓸 때 실제로 skip 을 넣어 두고 "아래 단언이 본다" 고 적었는데
    #    그 아래 단언이 없었다. 산문이 가드보다 넓으면 구멍은 조용하다.
    assert (ROOT / _BOOTSTRAP).exists(), (
        f"부트스트랩이 사라졌는데 Terraform 은 아직 `{UNREPLACEABLE_BOOTSTRAP_FUNCTION}` "
        "을 하지 못한다(provider 가 google 하나뿐이다). 지운 것이 아니라 잃은 것이다. "
        f"그 기능을 옮겼다면 옮긴 자리를 이 테스트에 등재하라"
    )

    bootstrap = (ROOT / _BOOTSTRAP).read_text(encoding="utf-8")
    assert f"{UNREPLACEABLE_BOOTSTRAP_FUNCTION}()" in bootstrap, (
        f"`{UNREPLACEABLE_BOOTSTRAP_FUNCTION}` 이 부트스트랩에서 사라졌는데 Terraform 은 "
        "아직 그것을 하지 못한다. 지운 것이 아니라 잃은 것이다"
    )


def test_the_bootstrap_replacement_covers_api_enablement() -> None:
    """부트스트랩이 하던 일 중 Terraform 이 **실제로** 맡은 것을 하나 표본으로 고정한다.

    🥇 양성 대조다. 대체재 파일이 존재한다는 것과 그 파일이 대체를 **수행한다**는 것은
    다른 문장이므로, 파일 존재만 보는 위 단언을 이것이 받친다.
    """
    main_tf = (ROOT / "infra/terraform/envs/prod/main.tf").read_text(encoding="utf-8")
    assert "google_project_service" in main_tf, (
        "Terraform 이 API 활성화를 선언하지 않는다. 부트스트랩의 `enable_apis` 를 "
        "대체하지 못하므로 그것을 지우면 안 된다"
    )


def test_supabase_auth_is_not_a_cleanup_target() -> None:
    """🔴 데이터베이스는 Cloud SQL 로 옮기지만 **인증은 남는다**(D62-09).

    ⚠️ 둘을 가르지 않고 `supabase` 라는 이름으로 한꺼번에 지우면 로그인이 죽는다.
    그 실패는 배포한 뒤 사용자 화면에서 처음 드러난다.
    """
    directory = ROOT / "src/infrastructure/auth/supabase_directory.py"
    assert directory.exists(), (
        "Supabase 인증 어댑터가 사라졌다. D62-09 는 인증을 유지하기로 정했다. "
        "Identity Platform 이관은 별도 계획이 소유한다"
    )


# ── Supabase 표면의 분류 (PLAN_62 Phase 8 준비) ───────────────────────────────
#
# 🔴 계획서는 *"DB 경로는 지우고 인증은 남긴다"* 고만 적었고 **어느 파일이 어느 쪽인지는
# 세어 본 적이 없다.** 정리 당일에 그 판단을 하면 늦다. 그래서 여기서 미리 가른다.
#
# ⚠️ 그 과정에서 계획이 답하지 않은 것이 하나 드러났다. **스토리지**다. D62-09 는
# 데이터베이스와 인증만 정했는데 `SupabaseStorageAdapter` 는 실제로 배선돼 있다
# (`composition.py` 가 1순위로 고르고 로컬 파일을 대비책으로 둔다). 즉 이전이 끝나도
# 제품은 Supabase 에 남는다. 그것을 GCS 로 옮길지는 **사람이 정할 일**이므로 여기서는
# `undecided` 로 등재해 시야에서 사라지지 않게 한다.
SUPABASE_SURFACES: dict[str, str] = {
    # 🔴 **2026-09-04 정정.** D62-09 는 *"인증은 유지한다"* 였으나 PLAN_63 이 그것을
    #    뒤집었고(Phase B 가 Identity Platform 구현을 이미 세웠다), Phase E 가 이 두 파일을
    #    **지운다**. 표를 `keep` 으로 두면 정리 당일에 판단하게 되는데, 이 표의 존재 이유가
    #    바로 그것을 막는 것이다.
    "src/infrastructure/auth/supabase_directory.py": "remove",
    "src/infrastructure/auth/supabase_jwt.py": "remove",
    # 대체하는 쪽(PLAN_63 Phase B). Supabase 를 import 하지 않고, 옛 공급자의 모양을
    # **거부한다**는 사실을 docstring 과 테스트에 적어 두었기에 이름이 걸린다.
    "src/infrastructure/auth/identity_platform_jwt.py": "mention",
    "src/infrastructure/auth/identity_platform_directory.py": "mention",
    "src/infrastructure/auth/identity_claims.py": "mention",
    # 🔒 오류 타입만 있는 파일이다. `supabase_directory.py` 에서 옮겨 왔다 — 그 파일이
    #    Phase E 에서 사라져도 두 공급자가 같은 예외를 올려야 하기 때문이다.
    "src/infrastructure/auth/directory_errors.py": "mention",
    # 데이터베이스 접근은 Cloud SQL 이 대체한다.
    "src/infrastructure/persistence/supabase_repo.py": "remove",
    # 🔴 아무도 정하지 않았다. 아래 전용 단언이 이것을 지킨다.
    "src/infrastructure/storage/supabase_storage.py": "undecided",
    # GCS 어댑터(2026-09-03, D63-04)는 Supabase 를 **대체**하는 쪽인데, 키 정규화 헬퍼
    # (`_normalize_storage_key`)를 아직 `supabase_storage.py` 에서 import 한다. Supabase
    # 스토리지를 지우는 날 그 헬퍼를 먼저 옮겨야 한다 — 그래서 `mention` 이 아니라 `rewire` 다.
    "src/infrastructure/storage/gcs_storage.py": "rewire",
    # 원본 읽기 포트도 공용 키 정규화 도우미에 의존합니다. 저장소 제거 때 함께 옮깁니다.
    "src/infrastructure/okf/document_file_reader.py": "rewire",
    # 조립과 게이트는 위 결정을 따라간다. 스스로 정하지 않는다.
    "src/infrastructure/composition/parts.py": "rewire",
    "src/infrastructure/composition/runtime.py": "rewire",
    # PLAN_70의 실제 조립은 PostgresStateRepository를 도구 감사 저장소로 사용한다.
    # 이 runtime 경계는 유지하고, supabase_repo 이전 때 어댑터 import를 함께 옮긴다.
    "src/infrastructure/composition/manager_agent.py": "rewire",
    # Decision 게이트웨이 조립(dm1)도 같은 이유로 PostgresStateRepository 를 감사 저장소로 쓴다.
    # supabase_repo 이전 때 이 어댑터 import 를 함께 옮긴다.
    "src/infrastructure/composition/decision_model.py": "rewire",
    # Native 앱 알림도 같은 Postgres 어댑터를 씁니다. 저장소 이전 때 import를 함께 옮깁니다.
    "src/infrastructure/persistence/manager_case_notifications.py": "rewire",
    # 아래는 주석·docstring 의 언급뿐이다. 런타임 의존이 아니다.
    "src/domain/interfaces/ports/onboarding.py": "mention",
    "src/infrastructure/drivers/naver_local_search.py": "mention",
    "src/infrastructure/drivers/web_upload.py": "mention",
    "src/infrastructure/runtime/automation_provisioning.py": "mention",
    "src/application/use_cases/workspace_provisioning.py": "mention",
    "src/infrastructure/storage/local_file_storage.py": "mention",
    "src/infrastructure/api/main.py": "mention",
    "src/infrastructure/persistence/data_migration.py": "mention",
}

#: `mention` 으로 분류한 파일이 실제로 의존을 갖게 되면 잡아내는 표지.
_RUNTIME_DEPENDENCY_MARKERS = (
    "supabase_directory import",
    "supabase_jwt import",
    "supabase_storage import",
    "supabase_repo import",
    'os.environ.get("SUPABASE',
    'os.getenv("SUPABASE',
)


def _files_mentioning_supabase() -> set[str]:
    found: set[str] = set()
    for path in (ROOT / "src").rglob("*.py"):
        if "supabase" in path.read_text(encoding="utf-8").lower():
            found.add(path.relative_to(ROOT).as_posix())
    return found


def test_every_supabase_surface_is_classified() -> None:
    """🔒 새 Supabase 의존이 생기면 **분류를 강제한다.**

    목록을 손으로 유지하면 조용히 낡는다. 그래서 목록을 소스에서 파생시켜 견주고,
    분류되지 않은 파일이 나오면 그 자리에서 멈춘다.
    """
    actual = _files_mentioning_supabase()
    assert actual, "src/ 에서 supabase 언급을 하나도 못 찾았다. 탐색이 빗나갔다"

    unclassified = sorted(actual - set(SUPABASE_SURFACES))
    assert not unclassified, (
        f"분류되지 않은 Supabase 표면: {unclassified}. "
        "Phase 8 이 지울 것인지 남길 것인지 지금 정해 `SUPABASE_SURFACES` 에 적어라. "
        "정리 당일에 판단하면 늦다"
    )

    vanished = sorted(set(SUPABASE_SURFACES) - actual)
    assert not vanished, (
        f"목록에 있으나 실재하지 않는 항목: {vanished}. "
        "이미 정리했다면 목록에서도 내려라(유령 항목은 목록을 길어 보이게만 한다)"
    )


def test_the_storage_decision_is_still_open() -> None:
    """🔴 **D62-09 는 스토리지를 정하지 않았다.**

    데이터베이스는 Cloud SQL 로, 인증은 Supabase 유지로 정했는데 스토리지는 언급이 없다.
    그런데 `SupabaseStorageAdapter` 는 실제로 배선돼 있으므로, 이전이 끝나도 제품은
    Supabase 에 남는다.

    ⚠️ 이 단언은 결론이 아니라 **질문을 살려 두는 장치**다. 누가 정하면 이 테스트가
    빨개지고, 그때 계획서에 결정을 적으며 함께 내리면 된다. 정하지 않은 채로 지우거나
    정하지 않은 채로 남기는 것을 막는다.
    """
    undecided = [path for path, kind in SUPABASE_SURFACES.items() if kind == "undecided"]
    assert undecided == ["src/infrastructure/storage/supabase_storage.py"], (
        f"미결정 항목이 바뀌었다: {undecided}. PLAN_62 의 열린 질문과 함께 갱신하라"
    )

    composition = composition_source()
    assert "SupabaseStorageAdapter" in composition, (
        "스토리지 어댑터가 조립에서 사라졌다. 누군가 결정을 내린 것이라면 "
        "PLAN_62 에 그 결정을 적고 이 테스트를 갱신하라"
    )


@pytest.mark.parametrize(
    "path", sorted(p for p, kind in SUPABASE_SURFACES.items() if kind == "mention")
)
def test_a_mention_is_really_only_a_mention(path: str) -> None:
    """⚠️ `mention` 으로 분류해 두면 그 파일은 정리 대상에서 빠진다.

    그런데 나중에 진짜 의존이 생기면 분류는 그대로 남아 조용히 틀린다. 그래서 분류를
    주장이 아니라 **검사**로 만든다.
    """
    source = (ROOT / path).read_text(encoding="utf-8")
    hits = [marker for marker in _RUNTIME_DEPENDENCY_MARKERS if marker in source]
    assert not hits, (
        f"{path} 는 `mention` 으로 분류돼 있는데 런타임 의존이 있다: {hits}. 분류를 고쳐라"
    )
