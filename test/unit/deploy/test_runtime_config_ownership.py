"""컨테이너 안쪽의 소유자가 하나인가 (2026-09-03 실측).

## 🔴 형제 센서가 못 보는 자리

`test_deploy_covers_prod_requirements.py` 는 배포가 조립의 요구를 전부 주는지 지킨다.
그리고 그것은 **초록이었다.** 입력이 `.github/workflows/backend-deploy.yml` 하나이고,
그 워크플로는 실제로 요구를 덮고 있기 때문이다.

⚠️ 그런데 같은 Cloud Run 서비스에 쓰는 **기록자가 둘**이다. `infra/terraform/modules/runtime`
도 같은 서비스의 `env` 를 선언한다. 형제 센서의 시야에 Terraform 은 아예 없으므로, 그쪽이
무엇을 하든 그 파일은 조용하다([[sensor-cannot-reach-across-the-boundary]]).

🔴 **그래서 초록인 채로 부팅하지 못했다.** 실측(2026-09-03):

| 기록자 | 한 번에 싣는 env | 의미 |
|---|---|---|
| 워크플로 `runtime_env`(`backend-deploy.yml:642`) | 41개 | 조립 요구를 덮는다 |
| Terraform `runtime_env`(`envs/prod/variables.tf`) | 28개 | 13개가 없다 |

Cloud Run 은 `--set-env-vars` 도 이 리소스도 **집합 전체를 치환**한다. 따라서 나중에 돈
쪽이 상대의 것을 지우고, `terraform apply` 뒤에는 서비스가 부팅을 멈춘다.

## 🔒 경계를 어디에 두는가 — 그리고 왜 반대 방향인가

D62-12 는 *"리소스 수렴은 terraform apply 가 맡는다"* 로 예정했다. 그 전제는 재기 전에
쓴 것이고, 측정이 반증했다.

`RUNTIME_ARTIFACT_MANIFEST_JSON` 은 `src/` 트리와 Dockerfile 을 해시해 **빌드 시점에**
만들어진다(`backend-deploy.yml:225`). 선언형 도구는 그것을 계산할 수 없다. 그 값이 없으면
`APP_ENV=prod` 조립이 첫 줄에서 거부되므로(`composition.py:101`), **Terraform 만으로는
부팅 가능한 리비전이 원리적으로 나오지 않는다.**

따라서 경계는 **리소스는 Terraform, 컨테이너 안쪽은 워크플로**다. 이 파일은 그 경계가
지워지지 않았는지만 본다.

⚠️ 이 파일은 *"env 가 옳다"* 를 증명하지 않는다. 그것은 형제 센서의 일이다. 여기서 보는
것은 **기록자가 하나로 유지되는가** 하나뿐이다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

RUNTIME_TF = Path("infra/terraform/modules/runtime/main.tf")

#: 컨테이너 안쪽으로 분류돼 Terraform 이 손대지 않아야 하는 속성.
_MUST_BE_IGNORED = (
    "template[0].containers[0].image",
    "template[0].containers[0].env",
)

#: 🔒 양성 대조 앵커. 파서가 빗나가면 집합이 비고, 빈 집합은 무엇이든 통과시킨다
#: ([[empty-table-hides-a-false-green]]).
_RESOURCE_ANCHOR = 'resource "google_cloud_run_v2_service" "shared_image"'


def _shared_image_block() -> str:
    text = RUNTIME_TF.read_text(encoding="utf-8")
    start = text.find(_RESOURCE_ANCHOR)
    assert start >= 0, f"{RUNTIME_TF} 에서 {_RESOURCE_ANCHOR} 를 찾지 못했다 — 파서가 낡았다"

    depth = 0
    open_brace = text.index("{", start)
    for index in range(open_brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_brace : index + 1]
    pytest.fail("shared_image 리소스 블록의 끝을 찾지 못했다")


def _ignored_attributes() -> set[str]:
    """`lifecycle { ignore_changes = [...] }` 안의 속성 경로.

    ⚠️ **비탐욕 `\\[(.*?)\\]` 로는 안 된다.** 항목 자체가 `template[0].containers[0].env`
    처럼 대괄호를 품고 있어서, 첫 `]` 에서 멈추면 `template[0` 하나만 얻는다. 처음에
    그렇게 썼고, 반환 집합이 비어 있지 않다는 이유로 양성 대조가 **공허하게 통과**했다.
    그래서 대괄호를 센다.

    🔒 주석을 먼저 지운다. 주석 안의 대괄호가 세는 것을 어긋나게 하기 때문이다.
    """
    block = re.sub(r"#[^\n]*", "", _shared_image_block())
    start = block.find("ignore_changes")
    assert start >= 0, (
        "shared_image 에 `ignore_changes` 가 없다.\n"
        "🔴 이것이 없으면 `terraform apply` 가 워크플로의 env 를 통째로 지운다 — "
        "그리고 그 증상은 Cloud Run 화면에서 *'revision failed to become healthy'* 로만 "
        "보인다."
    )

    depth = 0
    open_bracket = block.index("[", start)
    for index in range(open_bracket, len(block)):
        if block[index] == "[":
            depth += 1
        elif block[index] == "]":
            depth -= 1
            if depth == 0:
                body = block[open_bracket + 1 : index]
                break
    else:  # pragma: no cover - 균형이 맞지 않는 HCL 은 terraform validate 가 먼저 잡는다
        pytest.fail("ignore_changes 목록의 끝을 찾지 못했다")

    return {item.strip() for item in body.split(",") if item.strip()}


def test_terraform_does_not_own_the_container_interior() -> None:
    """🚨 **핵심 단언** — 이미지와 env 는 Terraform 이 손대지 않는다.

    🔴 하나라도 빠지면 다음 `terraform apply` 가 런타임 설정을 지운다. 실측에서 정확히
    그렇게 됐고, 서비스는 그 뒤로 한 번도 Ready 가 되지 못했다.
    """
    ignored = _ignored_attributes()
    missing = [attribute for attribute in _MUST_BE_IGNORED if attribute not in ignored]
    assert missing == [], (
        "Terraform 이 컨테이너 안쪽을 다시 소유하려 한다: " + ", ".join(missing) + "\n\n"
        "🔒 되돌리기 전에 알아야 할 것: 선언형 도구는 "
        "`RUNTIME_ARTIFACT_MANIFEST_JSON` 을 계산할 수 없다. 그 값은 `src/` 트리를 해시한 "
        "빌드 산물이고(`backend-deploy.yml:225`), 없으면 `APP_ENV=prod` 조립이 거부된다"
        "(`composition.py:101`).\n"
        "⚠️ 즉 이 항목을 지우면 **Terraform 이 부팅 불가능한 리비전을 쓰게 된다.** "
        "경계를 옮기려면 manifest 생성을 먼저 옮겨야 한다."
    )


def test_the_ownership_check_can_actually_fail() -> None:
    """🔒 음성 대조 — 위 검사가 *"무엇이든 통과"* 가 아닌지.

    ⚠️ 이 파일의 위험은 파서가 빗나가 `_ignored_attributes()` 가 거대해지거나, 반대로
    비어서 단언이 공허해지는 것이다. 실재하지 않는 속성 하나로 확인한다.
    """
    ignored = _ignored_attributes()
    assert ignored, "무시 목록이 비었다 — 파서가 빗나갔다"

    # 🔴 비어 있지 않다는 것만으로는 부족하다. 처음 파서는 `template[0` 을 돌려줬고,
    #    그 값도 이 단언을 통과했다. **모양**까지 봐야 파싱 실패가 드러난다.
    malformed = sorted(item for item in ignored if not re.fullmatch(r"[\w.\[\]]+", item))
    assert malformed == [], f"속성 경로처럼 보이지 않는 항목이 있다: {malformed}"
    assert all(item.count("[") == item.count("]") for item in ignored), (
        f"대괄호가 맞지 않는 항목이 있다 — 파서가 중간에서 잘렸다: {sorted(ignored)}"
    )

    sentinel = "template[0].containers[0]." + "absent_probe_attribute"
    assert sentinel not in ignored, "대조군 sentinel 이 실제 무시 목록에 있다"

    probe = [*_MUST_BE_IGNORED, sentinel]
    missing = [attribute for attribute in probe if attribute not in ignored]
    assert missing == [sentinel], f"음성 대조가 sentinel 하나만 잡아야 하는데 {missing} 를 잡았다"


def test_the_two_writers_still_disagree_on_env() -> None:
    """공백을 센서로 등재한다 ([[register-gaps-as-sensors]]).

    🔴 지금 두 기록자의 env 집합은 다르다. 그 차이가 이 경계를 필요하게 만든 이유다.
    누군가 Terraform 쪽을 워크플로와 같게 맞추면 여기가 빨개지고, 그때 경계를 다시
    판단하면 된다 — 같아졌다면 `ignore_changes` 없이도 안전할 수 있기 때문이다.

    ⚠️ 영구히 빨간 게이트를 만들지 않는다([[red-gate-hides-defects]]). 이 단언은 *"아직
    다르다"* 를 고정하는 것이지 다름을 요구하는 것이 아니다.
    """
    workflow = Path(".github/workflows/backend-deploy.yml").read_text(encoding="utf-8")
    line = re.search(r'runtime_env="\^\|\^(.*?)"\n', workflow, re.DOTALL)
    assert line is not None, "workflow 에서 runtime_env= 줄을 찾지 못했다"
    workflow_keys = set(re.findall(r"([A-Z][A-Z0-9_]+)=", line.group(1)))
    assert len(workflow_keys) >= 30, f"워크플로 env 파서가 {len(workflow_keys)}개만 찾았다"

    variables = Path("infra/terraform/envs/prod/variables.tf").read_text(encoding="utf-8")
    main = Path("infra/terraform/envs/prod/main.tf").read_text(encoding="utf-8")
    terraform_keys = set(re.findall(r"^\s{4}([A-Z][A-Z0-9_]+)\s*=", variables + main, re.M))
    assert len(terraform_keys) >= 5, f"Terraform env 파서가 {len(terraform_keys)}개만 찾았다"

    only_in_workflow = workflow_keys - terraform_keys
    assert only_in_workflow, (
        "🥇 두 기록자의 env 집합이 같아졌다.\n"
        "그렇다면 `ignore_changes` 의 `env` 항목이 더는 필요 없을 수 있다. 지우기 전에 "
        "`RUNTIME_ARTIFACT_MANIFEST_JSON` 을 Terraform 이 **정확한 값으로** 주는지 "
        "확인하라 — 낡은 manifest 는 없는 것보다 나쁘다. 실행 digest 가 어긋나면 run "
        "생성이 거부되는데, 그 거부는 배포가 아니라 첫 실행에서 나타난다."
    )


def _terraform_computed_env_keys() -> set[str]:
    """`envs/prod` 이 **계산해서** 런타임 모듈에 넘기는 env 키.

    `var.runtime_env` 는 tfvars 가 주는 것이라 사람이 워크플로에도 적을 수 있다. 반면
    `merge(var.runtime_env, { … })` 안쪽은 모듈 출력에서 나오므로 tfvars 에 없고, 그래서
    **아무도 워크플로에 적지 않는다** — 이 파서는 그 안쪽만 본다.
    """
    text = re.sub(r"#[^\n]*", "", Path("infra/terraform/envs/prod/main.tf").read_text("utf-8"))
    start = text.find("runtime_env = merge(var.runtime_env")
    if start < 0:
        return set()

    depth = 0
    open_brace = text.index("{", start)
    for index in range(open_brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                body = text[open_brace + 1 : index]
                break
    else:  # pragma: no cover - 균형이 맞지 않는 HCL 은 terraform validate 가 먼저 잡는다
        pytest.fail("runtime_env merge 블록의 끝을 찾지 못했다")

    return set(re.findall(r"^\s*([A-Z][A-Z0-9_]+)\s*=", body, re.M))


def _workflow_env_keys() -> set[str]:
    workflow = Path(".github/workflows/backend-deploy.yml").read_text(encoding="utf-8")
    line = re.search(r'runtime_env="\^\|\^(.*?)"\n', workflow, re.DOTALL)
    assert line is not None, "workflow 에서 runtime_env= 줄을 찾지 못했다"
    keys = set(re.findall(r"([A-Z][A-Z0-9_]+)=", line.group(1)))
    assert len(keys) >= 30, f"워크플로 env 파서가 {len(keys)}개만 찾았다 — 파서가 낡았다"
    return keys


def test_terraform_computed_runtime_values_are_not_dead() -> None:
    """🚨 **Terraform 만 아는 env 는 컨테이너에 닿지 않는다.**

    🔴 위 `ignore_changes` 가 `env` 전체를 무시하게 만든 순간, Terraform 쪽 `runtime_env`
    는 **선언은 되지만 적용되지 않는 값**이 됐다. 그런데 그 사실이 선언하는 자리에는
    적혀 있지 않아서, 모듈 출력을 env 로 넘기는 코드가 자연스러워 보인다.

    실측(2026-09-04): `GCS_STORAGE_BUCKET` 이 정확히 그 상태였다. Terraform 은 버킷을
    만들고 IAM 까지 붙였는데 그 이름이 런타임에 닿지 않았고, 그래서 조립은 **GCS 어댑터를
    고르지 못하고** Supabase Storage 로 되돌아간다 — *"GCP 생태계로 옮겼다"* 가 거짓이 된다.
    같은 결함이 `STOREOS_DB_POOL_MAX` 에서 한 번 있었다.

    🔒 증상이 원인을 닮지 않는다. 배포는 성공하고, 업로드도 성공한다. 다만 **다른 곳에**
    저장된다.

    올바른 경로는 값을 Terraform `output` 으로 내고, `emit_github_variables.py` 가 GitHub
    변수로 옮기고, 워크플로가 `runtime_env` 에 싣는 것이다.
    """
    dead = sorted(_terraform_computed_env_keys() - _workflow_env_keys())
    assert dead == [], (
        "Terraform 이 계산한 런타임 env 가 워크플로에 없다: "
        + ", ".join(dead)
        + "\n\n"
        + "🔴 이 값들은 **선언돼 있지만 컨테이너에 닿지 않는다.** 같은 파일의 "
        "`test_terraform_does_not_own_the_container_interior` 가 `env` 를 통째로 "
        "`ignore_changes` 에 넣었기 때문이다.\n"
        "🔒 고치는 방향은 `ignore_changes` 를 되돌리는 것이 아니다(그러면 부팅 불가능한 "
        "리비전이 나온다). `infra/terraform/envs/prod/outputs.tf` 에 output 을 내고, "
        "`scripts/ops/emit_github_variables.py` 가 GitHub 변수로 옮기고, "
        "`backend-deploy.yml` 의 `runtime_env` 에 싣는다."
    )
