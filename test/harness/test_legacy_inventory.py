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
        "infra/terraform/envs/prod/terraform.tfvars",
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
