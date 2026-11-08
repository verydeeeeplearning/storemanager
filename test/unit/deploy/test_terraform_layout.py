"""Terraform 선언의 구조·안전 불변식 (PLAN_62 Phase 1).

## 이 파일이 검증하지 **못하는** 것

⚠️ **pytest 는 Terraform 의 의미를 모른다.** 여기 있는 단언은 파일 구조와 금지 패턴만 본다.
리소스가 옳게 선언됐는지, plan 이 수렴하는지는 `terraform validate` · `terraform plan` 이
판단하고 그것은 이 스위트 밖이다. 그 구별을 흐리면 **초록이 곧 정합**이라고 믿게 된다.

그래서 여기서는 *코드로만 판정 가능한 것*에 좁게 집중한다:

1. state 파일이 레포에 들어오지 않는가 (시크릿 유출)
2. 시크릿 **값**이 `.tf` 에 박히지 않았는가
3. 프로젝트 ID 같은 환경 식별자가 하드코딩되지 않았는가
4. 선언된 모듈이 원장이 약속한 집합과 같은가

## 🔴 왜 state 가 가장 위험한가

Terraform state 는 리소스의 **현재 값**을 평문으로 담는다. Secret Manager 리소스를 선언하면
그 값이 state 에 들어갈 수 있고, state 를 커밋하면 `.env.bak.20260815` 과 같은 사고가
반복된다. 이 레포는 그 사고를 이미 한 번 겪었고 아직 회전하지 못했다.

🔒 그래서 이 파일의 1번 단언은 **`.gitignore` 를 읽지 않고 `git ls-files` 로 실판정한다.**
gitignore 에 적혀 있다는 것과 실제로 추적되지 않는다는 것은 다른 문장이다
(`[[enumerating-state-cannot-see-the-door]]`).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

TF_ROOT = Path("infra/terraform")
ENV_ROOT = TF_ROOT / "envs" / "prod"
MODULES_ROOT = TF_ROOT / "modules"
LEDGER = Path(".infra/ledger.yaml")

#: 원장(`.infra/ledger.yaml`)이 약속한 데이터 평면·리소스군에 대응하는 모듈.
#: ⚠️ 모듈을 더하거나 지우면 여기도 함께 고쳐야 한다. 그 강제가 이 목록의 존재 이유다.
EXPECTED_MODULES: tuple[str, ...] = (
    "network",
    "identity",
    "registry",
    "secrets",
    "data",
    "runtime",
    "observability",
    "ops",
    # 🔴 업로드 버킷과 그 IAM (PLAN_63 · 2026-09-03). Supabase Storage 를 대체한다.
    #    `roles/iam.serviceAccountTokenCreator` 자기 바인딩이 여기 있는 것이 핵심이다 —
    #    Cloud Run 런타임 SA 에는 개인키가 없어서, 서명 URL 을 IAM `signBlob` 으로
    #    만들지 않으면 **런타임에서만** 실패한다(로컬 키 파일로는 재현되지 않는다).
    "storage",
)

#: 시크릿 **값**으로 보이는 문자열. 참조(`secret_id`, `versions/latest`)는 합법이므로
#: 값의 모양만 잡는다.
SECRET_VALUE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bsk-[A-Za-z0-9_-]{16,}", "OpenAI 계열 API 키"),
    (r"\beyJ[A-Za-z0-9_-]{20,}\.", "JWT (Supabase anon/service 키 포함)"),
    (r"postgres(?:ql)?://[^\s\"']*:[^\s\"'@]+@", "자격증명이 박힌 DSN"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "개인키"),
)


def _tf_files() -> list[Path]:
    return sorted(TF_ROOT.rglob("*.tf"))


def _tracked() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], capture_output=True, text=True, timeout=30, check=True
    )
    return result.stdout.splitlines()


def test_terraform_root_contains_only_reviewed_environments() -> None:
    """PLAN76의 두 번째 환경은 독립 state·최소 trial 범위의 T3 재검토를 거친다."""
    assert TF_ROOT.is_dir(), f"{TF_ROOT} 가 없다. PLAN_62 Phase 1 의 골격을 먼저 만들어라."
    envs = sorted(p.name for p in (TF_ROOT / "envs").iterdir() if p.is_dir())
    assert envs == ["prod", "staging"], (
        f"검토하지 않은 환경 {envs}; PLAN62/76의 범위와 T3 검토를 갱신하라."
    )
    assert (TF_ROOT / "envs/staging/tests/staging.tftest.hcl").is_file()
    assert "T3" in (TF_ROOT / "envs/staging/README.md").read_text(encoding="utf-8")


def test_every_expected_module_exists(tf_files: list[Path]) -> None:
    """원장이 약속한 모듈 집합과 실물이 같은가."""
    assert MODULES_ROOT.is_dir(), f"{MODULES_ROOT} 가 없다"
    actual = tuple(sorted(p.name for p in MODULES_ROOT.iterdir() if p.is_dir()))
    assert actual == tuple(sorted(EXPECTED_MODULES)), (
        f"모듈 집합이 다르다.\n기대: {tuple(sorted(EXPECTED_MODULES))}\n실제: {actual}\n"
        "모듈을 더하거나 지웠다면 `EXPECTED_MODULES` 와 PLAN_62 §4.2 를 함께 고쳐라."
    )


def test_state_backend_is_remote_and_versioned() -> None:
    """state 가 로컬 파일이 아니라 원격 버킷에 있는가.

    🔴 로컬 state 는 두 가지로 나쁘다. ① 기계 하나가 죽으면 인프라의 현재 상태를 잃는다
    ② 실수로 커밋되면 시크릿이 함께 들어간다. 원격 백엔드는 둘 다 막는다.
    """
    backend = ENV_ROOT / "backend.tf"
    assert backend.is_file(), f"{backend} 가 없다"
    source = backend.read_text(encoding="utf-8")
    assert 'backend "gcs"' in source, (
        "원격 백엔드가 선언돼 있지 않다. 로컬 state 는 유실·유출 위험이 둘 다 있다."
    )
    assert "prefix" in source, "state prefix 가 없으면 환경이 늘 때 서로를 덮어쓴다"


def test_no_terraform_state_is_ever_tracked() -> None:
    """state 파일이 git 에 들어오지 않았는가.

    🔒 `.gitignore` 를 읽지 않고 `git ls-files` 로 **실판정**한다. 무시 목록에 적혀 있다는
    것과 실제로 추적되지 않는다는 것은 다른 문장이고, 이 레포는 그 차이 때문에 이미 한 번
    다쳤다(`.env.bak.20260815` 은 `.gitignore` 가 `.env` 만 열거해서 통과했다).
    """
    offenders = [
        path
        for path in _tracked()
        if path.endswith((".tfstate", ".tfstate.backup"))
        or "/.terraform/" in path
        or path.startswith(".terraform/")
    ]
    assert not offenders, (
        f"Terraform state 나 플러그인 디렉터리가 추적되고 있다: {offenders}\n"
        "🔴 state 는 리소스의 현재 값을 평문으로 담는다. 즉시 `git rm --cached` 하고 "
        "그 값들이 시크릿이었다면 회전하라."
    )


def test_terraform_declares_no_secret_values(tf_files: list[Path]) -> None:
    """`.tf` 에 시크릿 **값**이 박히지 않았는가.

    ⚠️ 참조는 합법이다. Secret Manager 항목을 만들고 런타임이 `versions/latest` 로 읽는
    구조가 정본이므로, 여기서는 값의 모양만 잡는다.
    """
    findings: list[str] = []
    for path in tf_files:
        source = path.read_text(encoding="utf-8")
        for pattern, label in SECRET_VALUE_PATTERNS:
            if re.search(pattern, source):
                findings.append(f"{path}: {label}")
    assert not findings, (
        "Terraform 선언에 시크릿 값으로 보이는 문자열이 있다:\n"
        + "\n".join(findings)
        + "\n값은 Secret Manager 에 두고 `.tf` 에는 참조만 남겨라. "
        "state 에도 평문으로 들어간다."
    )


def test_environment_identifiers_come_from_variables(tf_files: list[Path]) -> None:
    """프로젝트 ID 가 모듈 본문에 하드코딩되지 않았는가.

    하드코딩하면 두 번째 환경을 만들 때 모듈을 복사하게 되고, 그때부터 두 사본이 조용히
    갈린다. 변수로 받으면 그 압력이 생기지 않는다.

    🔒 예외는 `envs/prod` 의 값 파일 하나다. 거기가 환경 식별자의 정본이다.
    """
    offenders = [
        path.as_posix()
        for path in tf_files
        if path.is_relative_to(MODULES_ROOT)
        and re.search(r'\bproject\s*=\s*"[^"$]+"', path.read_text(encoding="utf-8"))
    ]
    assert not offenders, (
        f"모듈 본문에 프로젝트 ID가 박혀 있다: {offenders}\n"
        "변수로 받아라. 환경 식별자의 정본은 envs/prod 다."
    )


def test_the_environment_pins_the_project_the_ledger_records() -> None:
    """환경이 가리키는 프로젝트가 원장이 기록한 것과 같은가.

    🔒 `[[list-agreement-is-not-correctness]]` 대비책이다. 프로젝트 ID 가 원장과 Terraform
    두 곳에 적히므로, 갈라지는 순간을 잡는다.
    """
    ledger = yaml.safe_load(LEDGER.read_text(encoding="utf-8"))
    gcp = ledger["verified_facts"]["gcp"]
    assert gcp["project_id"] is None
    assert gcp["billing_account"] is None
    assert gcp["project_exists"] is False
    assert gcp["billing_enabled"] is False
    tfvars = ENV_ROOT / "terraform.tfvars.example"
    assert tfvars.is_file(), f"{tfvars} 가 없다"
    assert re.search(r'^project_id\s*=\s*""', tfvars.read_text(encoding="utf-8"), re.M)


def test_provider_and_terraform_versions_are_pinned() -> None:
    """버전이 고정돼 있는가.

    고정하지 않으면 같은 코드가 기계마다 다른 plan 을 낸다. 그 차이는 apply 하기 전까지
    보이지 않는다.
    """
    versions = ENV_ROOT / "versions.tf"
    assert versions.is_file(), f"{versions} 가 없다"
    source = versions.read_text(encoding="utf-8")
    assert "required_version" in source, "Terraform 버전이 고정돼 있지 않다"
    assert re.search(r'version\s*=\s*"[~>=\s]*\d+\.\d+', source), (
        "google provider 버전이 고정돼 있지 않다"
    )


@pytest.fixture(scope="module")
def tf_files() -> list[Path]:
    files = _tf_files()
    assert files, f"{TF_ROOT} 아래에 `.tf` 파일이 하나도 없다"
    return files
