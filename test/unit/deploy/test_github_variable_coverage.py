"""배포 워크플로가 읽는 변수를 **누가 만들어 주는가** (2026-09-04).

## 🔴 이 파일이 메우는 공백

`scripts/ops/emit_github_variables.py` 는 Terraform 출력에서 GitHub 변수를 파생시킨다.
그런데 **그 스크립트가 워크플로를 따라잡고 있는지 아무도 확인하지 않았다.**

실측 2026-09-04: `GCS_STORAGE_BUCKET` 을 워크플로 필수 목록에 넣는 변경을 하면서 이미터를
같이 고치지 않았다면, 배포는 첫 단계에서
*"GCS_STORAGE_BUCKET is required by the protected production environment"* 로 죽는다.
그 실패는 코드가 아니라 **GitHub 설정**을 가리키므로, 원인을 이미터에서 찾기까지 한참
걸린다. 목록이 둘인데 서로를 세지 못하는 전형적인 자리다
([[sync-list-cannot-count-itself]]).

## 🔒 무엇을 통과로 보는가

변수는 둘 중 하나여야 한다.

- **파생된다** — `derive()` 가 이름을 만든다
- **파생할 수 없다** — `UNDERIVABLE` 에 **이유와 함께** 등재돼 있다

⚠️ 두 번째가 핵심이다. 등재를 허용하지 않으면 이 센서는 영구히 빨간 게이트가 되고, 빨간
게이트는 결함을 가린다([[red-gate-hides-defects]]). 반대로 등재를 이유 없이 허용하면 그냥
목록이 하나 더 느는 것이라, 이유 문자열의 길이까지 본다.

## ⚠️ 이 파일이 증명하지 않는 것

*"값이 옳다"* 를 재지 않는다. 이름이 **만들어질 수 있는가**만 본다. 값의 정확성은
`terraform output` 이 정본이고, 이 스크립트는 그것을 옮길 뿐이다.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Any

import pytest

_EMITTER = Path("scripts/ops/emit_github_variables.py")
_WORKFLOWS = (
    Path(".github/workflows/backend-deploy.yml"),
    Path(".github/workflows/web-deploy.yml"),
)

#: 🔒 워크플로가 읽지만 GitHub **변수**가 아닌 이름. `vars.` 문맥에서만 뽑으므로 지금은
#: 비어 있다. 예외가 생기면 여기에 이유와 함께 적는다 — 정규식을 느슨하게 만들지 않는다.
_NOT_A_VARIABLE: dict[str, str] = {}


class _Probe(str):
    """`terraform output -json` 대역.

    🔒 실제 Terraform 을 돌리지 않는다. 이 센서가 보는 것은 **이름**이지 값이 아니므로,
    어떤 키를 물어도 값이 있는 것처럼 답하면 충분하다. 실제 출력을 요구하면 이 검사가
    자격증명과 상태 파일에 묶여 CI 에서 돌 수 없게 된다.
    """

    def __getitem__(self, key: object) -> _Probe:
        return _Probe("store-os-probe-value")

    def get(self, key: object, default: object = None) -> _Probe:
        return _Probe("store-os-probe-value")


def _emitter() -> Any:
    spec = importlib.util.spec_from_file_location("_emit_github_variables_probe", _EMITTER)
    assert spec is not None and spec.loader is not None, f"{_EMITTER} 를 적재하지 못했다"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _covered_names() -> tuple[set[str], set[str]]:
    module = _emitter()
    derived = set(module.derive(_Probe()))
    assert len(derived) >= 20, f"derive() 가 {len(derived)}개만 냈다 — 대역이 빗나갔다"
    return derived, set(module.UNDERIVABLE)


def _workflow_variable_names() -> set[str]:
    names: set[str] = set()
    for path in _WORKFLOWS:
        text = path.read_text(encoding="utf-8")
        names |= set(re.findall(r"vars\.([A-Z][A-Z0-9_]*)", text))
    assert len(names) >= 30, f"워크플로 변수 파서가 {len(names)}개만 찾았다 — 파서가 낡았다"
    return names - set(_NOT_A_VARIABLE)


def test_every_workflow_variable_has_a_supplier() -> None:
    """🚨 **핵심 단언** — 워크플로가 읽는 변수는 만들어지거나 등재돼 있어야 한다.

    🔴 빠진 변수의 증상은 코드가 아니라 설정을 가리킨다. 워크플로는 첫 검증 단계에서
    *"… is required by the protected production environment"* 로 멈추는데, 그 문장은
    사람이 콘솔에 값을 넣어야 한다는 뜻으로 읽힌다. 손으로 넣으면 Terraform 선언과
    갈라지는 **두 번째 목록**이 생기고, 그 갈라짐은 며칠 뒤 데이터에서만 보인다.
    """
    derived, underivable = _covered_names()
    orphans = sorted(_workflow_variable_names() - derived - underivable)
    assert orphans == [], (
        "워크플로가 읽는데 아무도 만들어 주지 않는 변수가 있다: "
        + ", ".join(orphans)
        + "\n\n"
        + "🔒 둘 중 하나를 하라.\n"
        "  - Terraform 출력에서 만들 수 있으면 `derive()` 에 줄을 더한다\n"
        "  - 출처가 외부면 `UNDERIVABLE` 에 **이유와 함께** 등재한다\n"
        "⚠️ 콘솔에 손으로 넣고 끝내지 마라. 그러면 목록이 둘이 되고, 갈라졌을 때의 증상은 "
        "원인을 닮지 않는다."
    )


def test_the_undeliverable_register_explains_itself() -> None:
    """🔒 등재가 도피처가 되지 않게 한다.

    이유 없이 등재할 수 있으면 `UNDERIVABLE` 은 *"아직 안 만들었다"* 와 *"만들 수 없다"* 를
    구별하지 못하는 두 번째 목록일 뿐이다. 그 구별이 이 표의 존재 이유다.
    """
    _, underivable = _covered_names()
    module = _emitter()
    thin = sorted(name for name, why in module.UNDERIVABLE.items() if len(why.strip()) < 20)
    assert thin == [], f"이유가 비었거나 너무 짧은 등재: {thin}"
    assert underivable, "UNDERIVABLE 이 비었다 — 파서가 빗나갔다"


def test_the_coverage_check_can_actually_fail() -> None:
    """🔒 음성 대조 — 위 검사가 *"무엇이든 통과"* 가 아닌지.

    ⚠️ 위험은 `_workflow_variable_names()` 가 빗나가 빈 집합을 돌려주는 것이다. 빈 집합은
    **모든 차집합을 비게 만들어** 무엇이든 통과시킨다([[empty-table-hides-a-false-green]]).
    """
    names = _workflow_variable_names()
    assert "GCP_PROJECT_ID" in names, "가장 기본적인 변수조차 못 찾았다 — 파서가 빗나갔다"

    derived, underivable = _covered_names()
    sentinel = "GCP_ABSENT_PROBE_VARIABLE"
    assert sentinel not in derived | underivable, "대조군 sentinel 이 실제 목록에 있다"
    assert sorted({*names, sentinel} - derived - underivable) == [sentinel], (
        "음성 대조가 sentinel 하나만 잡아야 하는데 다른 것도 잡았다"
    )


def test_the_bucket_name_travels_from_terraform_to_the_container() -> None:
    """🥇 **왕복 하나를 통째로 고정한다** (PLAN_63 Phase D).

    🔴 `GCS_STORAGE_BUCKET` 은 Terraform 이 만든 버킷 이름인데 Terraform 이 컨테이너에
    넣지 못한다(컨테이너 안쪽은 워크플로가 소유한다). 그래서 **output → 이미터 → GitHub
    변수 → 워크플로 `runtime_env`** 라는 네 칸짜리 경로를 지나야 하고, 한 칸만 빠져도
    조립이 GCS 대신 Supabase Storage 로 되돌아간다.

    ⚠️ 그 되돌아감은 아무 데서도 실패하지 않는다. 배포도 업로드도 성공하고, 파일만 다른
    곳에 쌓인다 — 사람 눈에는 *"GCP 로 옮겼다"* 가 참으로 보인다.
    """
    outputs = Path("infra/terraform/envs/prod/outputs.tf").read_text(encoding="utf-8")
    assert 'output "storage_bucket_name"' in outputs, "1칸: Terraform output 이 없다"

    derived, _ = _covered_names()
    assert "GCS_STORAGE_BUCKET" in derived, "2칸: 이미터가 이 변수를 만들지 않는다"

    workflow = Path(".github/workflows/backend-deploy.yml").read_text(encoding="utf-8")
    assert "GCS_STORAGE_BUCKET: ${{ vars.GCS_STORAGE_BUCKET }}" in workflow, (
        "3칸: 워크플로가 GitHub 변수를 읽지 않는다"
    )

    line = re.search(r'runtime_env="\^\|\^(.*?)"\n', workflow, re.DOTALL)
    assert line is not None, "workflow 에서 runtime_env= 줄을 찾지 못했다"
    assert "GCS_STORAGE_BUCKET=${GCS_STORAGE_BUCKET}" in line.group(1), (
        "4칸: 컨테이너 env 집합에 없다 — 앞의 세 칸이 다 있어도 런타임에는 닿지 않는다"
    )


def test_worker_service_name_is_derived_and_reaches_the_deploy_workflow() -> None:
    """`/tick` worker의 이름은 Terraform output과 workflow에서 하나의 값이어야 한다."""
    derived, _ = _covered_names()
    assert "GCP_WORKER_SERVICE" in derived
    outputs = Path("infra/terraform/modules/runtime/outputs.tf").read_text(encoding="utf-8")
    assert 'output "service_names"' in outputs
    workflow = Path(".github/workflows/backend-deploy.yml").read_text(encoding="utf-8")
    assert "WORKER_SERVICE: ${{ vars.GCP_WORKER_SERVICE || 'store-os-worker' }}" in workflow


def test_the_emitter_refuses_a_stale_terraform_state() -> None:
    """🔒 새 output 이 상태 파일에 없을 때 **무엇을 하라고** 말하는지.

    ⚠️ `out[name]` 을 그대로 쓰면 화면에 `KeyError` 만 남는데, 그것은 *"terraform apply 를
    다시 돌려라"* 로 읽히지 않는다. 값을 손으로 적는 쪽으로 사람을 밀어낸다.
    """
    module = _emitter()
    with pytest.raises(SystemExit) as raised:
        module._required({}, "storage_bucket_name")
    message = str(raised.value)
    assert "storage_bucket_name" in message and "apply" in message, (
        f"실패 메시지가 다음 행동을 말하지 않는다: {message}"
    )


def test_the_emitter_prints_on_a_cp949_console() -> None:
    """🔴 **Windows 콘솔의 기본 인코딩은 cp949 다** (2026-09-04 실측).

    이 스크립트의 안내문에는 한글과 이모지가 섞여 있어, 인코딩을 고정하지 않으면
    `UnicodeEncodeError` 로 죽는다. `--help` 조차 죽었다.

    ⚠️ 증상이 원인을 닮지 않는다. 실패 지점이 **변수를 전부 만든 뒤 마지막 보고**라,
    화면만 보면 파생이 실패한 것처럼 읽힌다. 그러면 사람은 값을 콘솔에 손으로 넣는 쪽으로
    밀려나고, 그 순간 목록이 둘이 된다 — 이 스크립트가 막으려던 바로 그 상태다.
    """
    import os
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(_EMITTER), "--help"],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp949"},
        timeout=60,
    )
    assert result.returncode == 0, (
        "cp949 콘솔에서 `--help` 가 죽는다:\n"
        + result.stderr.decode("utf-8", "replace")[-600:]
        + "\n🔒 `main()` 첫 줄에서 출력 스트림을 UTF-8 로 고정해야 한다. "
        "`parse_args` 보다 **먼저**다 — `--help` 는 그 안에서 찍힌다."
    )
