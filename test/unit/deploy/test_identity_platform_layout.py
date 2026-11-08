"""Identity Platform 선언의 구조·안전 불변식 (PLAN_63 Phase A).

## 🔴 이 파일이 존재하는 가장 큰 이유: `client_secret`

설치본 `hashicorp/google v6.50.0` 의 스키마를 덤프해 확인한 결과,
`google_identity_platform_oauth_idp_config.client_secret` 은 **sensitive 로 표시돼 있지
않다.** 따라서 그 값을 `.tf` 에 적으면 두 곳으로 샌다.

1. Terraform state. 리소스의 현재 값을 평문으로 담는다.
2. `terraform plan` 출력. sensitive 가 아니므로 그대로 찍힌다. 그 출력은 개발자 터미널과
   `.github/workflows/infra-drift.yml` 의 로그로 함께 간다.

즉 노출 지점이 셋이다. 그래서 클라이언트 시크릿은 **Terraform 이 다루지 않는다.**
콘솔이나 Identity Toolkit Admin API 로 사람이 직접 넣고, Terraform 은 `client_id` 와
`issuer` 만 소유한다.

⚠️ `client_id` 는 다르다. 카카오 REST API 키와 네이버 Client ID 는 인가 요청 URL 에 그대로
실려 나가는 **식별자**이지 비밀이 아니다. 그래서 `terraform.tfvars.example` 에 두고 추적한다.

## 이 파일이 검증하지 **못하는** 것

⚠️ pytest 는 Terraform 의 의미를 모른다. 여기서는 파일 구조와 금지 패턴만 본다. 공급자가
실제로 붙는지는 **실로그인만 답한다**(`PLAN_63` Q63-01). 그 구별을 흐리면 초록을 곧
동작으로 믿게 된다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

TF_ROOT = Path("infra/terraform")
IDENTITY_MODULE = TF_ROOT / "modules" / "identity"
ENV_MAIN = TF_ROOT / "envs" / "prod" / "main.tf"

#: 등록해야 하는 generic OIDC 공급자와 그 issuer.
#:
#: 🥇 issuer 값은 2026-09-03 에 두 공급자의 discovery 문서를 직접 조회해 확인했다.
#: 둘 다 `response_types_supported: ["code"]` 이고 RS256 으로 서명한다. 따라서 code flow 를
#: 쓰며, code flow 는 클라이언트 시크릿을 요구한다(위 머리말 참조).
EXPECTED_OIDC_PROVIDERS: tuple[tuple[str, str], ...] = (
    ("kakao", "https://kauth.kakao.com"),
    ("naver", "https://nid.naver.com"),
)

#: Identity Platform 을 쓰려면 켜야 하는 API.
REQUIRED_SERVICE = "identitytoolkit.googleapis.com"


@pytest.fixture(scope="module")
def identity_tf() -> str:
    """identity 모듈의 모든 `.tf` 를 한 문자열로 잇는다."""
    files = sorted(IDENTITY_MODULE.glob("*.tf"))
    assert files, f"{IDENTITY_MODULE} 에 `.tf` 가 없다 — 모듈 경로가 바뀌었는가"
    return "\n".join(path.read_text(encoding="utf-8") for path in files)


@pytest.fixture(scope="module")
def all_tf() -> list[tuple[Path, str]]:
    """레포의 모든 `.tf`. 공급자 캐시(`.terraform/`)는 우리 코드가 아니므로 뺀다."""
    return [
        (path, path.read_text(encoding="utf-8"))
        for path in sorted(TF_ROOT.rglob("*.tf"))
        if ".terraform" not in path.parts
    ]


# ── 🔴 시크릿이 선언에 들어오지 않는가 ────────────────────────────────────────
def test_no_terraform_file_declares_a_client_secret(all_tf: list[tuple[Path, str]]) -> None:
    """🥇 **이 파일에서 가장 중요한 단언이다.**

    `client_secret` 은 provider 가 sensitive 로 표시하지 않으므로, 적는 순간 state 와
    `plan` 출력 양쪽에 평문으로 남는다. 그리고 그 유출은 오류를 내지 않는다.
    """
    offenders = [
        str(path) for path, text in all_tf if re.search(r"^\s*client_secret\s*=", text, re.M)
    ]
    assert not offenders, (
        f"`client_secret` 을 선언한 `.tf` 가 있다: {offenders}\n"
        "provider 가 이 속성을 sensitive 로 표시하지 않으므로 state 와 `terraform plan` "
        "출력에 평문으로 남는다. 시크릿은 콘솔이나 Admin API 로 사람이 직접 넣는다."
    )


def test_the_client_secret_guard_can_actually_fire(tmp_path: Path) -> None:
    """⚠️ 위 단언이 **발화할 수 있는지**를 확인한다.

    정규식이 빗나가면 위 시험은 위반이 있어도 조용히 통과한다. 발화하지 못하는 센서는
    센서가 아니므로, 같은 정규식에 위반 표본을 물려 본다.
    """
    planted = tmp_path / "bad.tf"
    planted.write_text('resource "x" "y" {\n  client_secret = "leaked"\n}\n', encoding="utf-8")
    assert re.search(r"^\s*client_secret\s*=", planted.read_text(encoding="utf-8"), re.M), (
        "심어 둔 위반을 정규식이 못 잡는다 — 위 시험은 통과해도 의미가 없다"
    )


# ── 공급자 등록 ───────────────────────────────────────────────────────────────
def test_the_expected_provider_list_is_not_empty() -> None:
    """🔒 목록이 비면 아래 시험들이 **공허하게 통과**한다.

    빈 기준은 "전부 통과"로 읽힌다. 그래서 목록 자체를 먼저 지킨다.
    """
    assert len(EXPECTED_OIDC_PROVIDERS) >= 2, (
        "OIDC 공급자 기대 목록이 비었거나 줄었다 — 아래 단언이 아무것도 검사하지 않게 된다"
    )


@pytest.mark.parametrize(("name", "issuer"), EXPECTED_OIDC_PROVIDERS)
def test_each_oidc_provider_is_declared_with_its_issuer(
    identity_tf: str, name: str, issuer: str
) -> None:
    """카카오·네이버가 generic OIDC 로 등록되고 issuer 가 실측값과 같은가.

    ⚠️ issuer 가 틀리면 Identity Platform 이 discovery 문서를 못 찾고, 그 실패는 배포가
    아니라 **사용자의 첫 로그인 시도**에서 드러난다.
    """
    assert 'google_identity_platform_oauth_idp_config" "' + name in identity_tf, (
        f"`{name}` OIDC 공급자 리소스가 없다"
    )
    assert issuer in identity_tf, f"`{name}` 의 issuer `{issuer}` 가 선언에 없다"


def test_the_provider_ids_carry_the_oidc_prefix(identity_tf: str) -> None:
    """Identity Platform 은 OIDC 공급자 이름에 `oidc.` 접두사를 요구한다.

    빠뜨리면 apply 가 거부한다. 증상이 원인을 닮는 드문 자리이지만, 되돌리는 데 드는 시간이
    아까워 코드로 잡는다.
    """
    for name, _ in EXPECTED_OIDC_PROVIDERS:
        assert f'"oidc.{name}"' in identity_tf, (
            f"`{name}` 의 공급자 이름이 `oidc.{name}` 형식이 아니다"
        )


def test_client_ids_come_from_variables_not_literals(identity_tf: str) -> None:
    """client_id 를 모듈에 박지 않고 변수로 받는가.

    값 자체는 비밀이 아니지만, 박아 두면 환경을 하나 더 만들 때 모듈을 고쳐야 한다.
    """
    for name, _ in EXPECTED_OIDC_PROVIDERS:
        assert f"var.{name}_client_id" in identity_tf, (
            f"`{name}` 의 client_id 가 `var.{name}_client_id` 로 들어오지 않는다"
        )


# ── 매직링크 ─────────────────────────────────────────────────────────────────
def test_email_sign_in_is_passwordless(identity_tf: str) -> None:
    """🔴 매직링크가 이 제품의 주 로그인 수단이다.

    `password_required = true` 로 두면 이메일 로그인이 **비밀번호를 요구하게 되고**,
    그러면 `web/components/LoginForm.tsx` 의 매직링크 흐름이 통째로 죽는다.
    """
    assert "google_identity_platform_config" in identity_tf, (
        "`google_identity_platform_config` 가 없다 — 로그인 방식을 정하는 리소스다"
    )
    assert re.search(r"password_required\s*=\s*false", identity_tf), (
        "`sign_in.email.password_required = false` 가 없다 — 매직링크가 켜지지 않는다"
    )


# ── API 활성화 ───────────────────────────────────────────────────────────────
def test_the_identity_toolkit_api_is_enabled() -> None:
    """API 를 안 켜면 apply 가 공급자 생성 단계에서 죽는다."""
    source = ENV_MAIN.read_text(encoding="utf-8")
    assert REQUIRED_SERVICE in source, (
        f"`{REQUIRED_SERVICE}` 가 `enabled_services` 에 없다 — "
        "Identity Platform 리소스를 만들 수 없다"
    )


# ── provider 설정 ────────────────────────────────────────────────────────────
def test_the_provider_sends_a_quota_project() -> None:
    """🔴 이것이 없으면 apply 가 `SERVICE_DISABLED` 로 죽는다. 2026-09-03 실측.

    Identity Platform 계열 API 는 요청마다 할당량 프로젝트를 요구하는데, provider 는 ADC 의
    `quota_project_id` 를 자동으로 쓰지 않는다. 그 결과 요청이 gcloud CLI 자신의
    프로젝트(`764086051850`)로 청구되고 거부된다.

    ⚠️ **증상이 원인을 닮지 않는다.** API 는 우리 프로젝트에 켜져 있는데도 응답은 "꺼져
    있다" 이므로, 이것을 모르면 API 활성화와 ADC 설정을 몇 번이고 다시 확인하게 된다.
    """
    source = ENV_MAIN.read_text(encoding="utf-8")
    assert re.search(r"user_project_override\s*=\s*true", source), (
        '`provider "google"` 에 `user_project_override = true` 가 없다 — '
        "Identity Platform apply 가 SERVICE_DISABLED 로 죽는다"
    )
    assert re.search(r"billing_project\s*=\s*var\.project_id", source), (
        "`billing_project` 가 없다 — override 를 켜도 어느 프로젝트로 청구할지 모른다"
    )


# ── 아직 닫히지 않은 공백 (PLAN_63 Phase B → C) ──────────────────────────────


def test_the_membership_write_still_lacks_its_iam_grant() -> None:
    """공백을 센서로 등재한다 ([[register-gaps-as-sensors]]).

    🔴 `identity_platform_directory.assign_tenant` 는 Identity Toolkit 의
    `accounts:update` 를 호출한다. 공식 문서(2026-09-04 확인)가 요구하는 권한은
    **`firebaseauth.users.update`** 인데, 그 권한을 담은 역할이 api·worker 서비스 계정
    어디에도 붙어 있지 않다.

    ⚠️ 증상이 원인을 닮지 않는다. 가입은 **성공한 것처럼 보이고** 다음 토큰부터 소속이
    비어, 사용자는 로그인은 되는데 모든 tenant-scope 호출에서 막힌다. 그 실패는 인가로
    보이므로 IAM 을 의심하기까지 오래 걸린다.

    🔒 **역할 이름을 추측해 넣지 않았다.** `firebaseauth.users.update` 는 문서에서 확인한
    권한 이름이지만 그것을 담은 사전 정의 역할 id 는 확인하지 못했다(이 기계의 gcloud
    자격증명이 만료됐다). 틀린 역할 id 를 넣으면 `terraform apply` 전체가 거부되므로,
    확인한 사람이 넣는 편이 낫다. 그때 이 단언이 빨개지고, 그 자리에서 지우면 된다.
    """
    identity_tf = (IDENTITY_MODULE / "main.tf").read_text(encoding="utf-8")
    assert "firebaseauth" not in identity_tf, (
        "🥇 Identity Toolkit 권한이 붙었다. 이 공백 센서를 지워라.\n"
        "지우기 전에 확인할 것: 역할이 **api 와 worker 둘 다**에 붙었는가. worker 만 "
        "빠지면 초대 수락 경로에서만 소속 쓰기가 실패하고, 그 경로는 가입보다 드물게 "
        "돌아 한참 뒤에 드러난다."
    )


def test_the_two_sides_of_the_login_switch_move_together() -> None:
    """🚨 **전환은 한쪽만 하면 전 사용자의 로그인이 끊긴다.**

    `composition._auth_token_verifier` 는 `IDENTITY_PLATFORM_PROJECT_ID` 가 있으면
    Identity Platform 을 **먼저** 고른다. 따라서

    - 백엔드만 넘어가면: 웹이 보내는 Supabase 토큰이 전부 거부된다
    - 웹만 넘어가면: 백엔드가 Identity Platform 토큰의 서명을 검증하지 못한다

    어느 쪽이든 증상은 *"로그인이 안 된다"* 하나이고, 다시 로그인해도 같은 화면이 나온다.
    그래서 두 변경을 **같은 배포**에 묶는다(PLAN_63 Phase C).
    """
    workflow = Path(".github/workflows/backend-deploy.yml").read_text(encoding="utf-8")
    backend_switched = "IDENTITY_PLATFORM_PROJECT_ID" in workflow
    web_switched = "@supabase/supabase-js" not in Path("web/package.json").read_text("utf-8")

    assert not (backend_switched and not web_switched), (
        "백엔드만 Identity Platform 으로 넘어갔다. 웹은 아직 Supabase 토큰을 보낸다 — "
        "배포하는 순간 전 사용자의 로그인이 거부된다. 웹 전환(Phase C)을 같은 묶음에 넣어라."
    )
    assert not (web_switched and not backend_switched), (
        "웹만 Identity Platform 으로 넘어갔다. 백엔드는 `IDENTITY_PLATFORM_PROJECT_ID` 가 "
        "없어 Supabase 검증기로 남아 있다 — 새 토큰의 서명을 검증하지 못한다.\n"
        "`backend-deploy.yml` 의 env·필수 목록·`runtime_env` 세 곳에 모두 넣어야 한다."
    )
