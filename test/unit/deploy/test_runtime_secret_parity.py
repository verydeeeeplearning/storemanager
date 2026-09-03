"""런타임 시크릿 이름의 **세 출처**가 갈라지지 않게 한다 (감사 §9.1, 2026-08-18).

## 🔴 왜 필요한가

같은 키 목록이 **네 곳**에 있다 (🔴 2026-08-29 정정 — 이 문서는 오래 *"세 곳"* 이라
적고 있었다. 넷째는 형제 센서 `test_gcp_production_bootstrap.py` 의 기대 배열이다):

| # | 출처 | 역할 |
|---|---|---|
| ① | `deploy/gcp/bootstrap-production.sh` `RUNTIME_SECRET_KEYS` | Secret Manager에 실제로 만든다 |
| ② | `.github/workflows/backend-deploy.yml` `required=(…)` | 배포 전 **개수·존재**를 검증한다 |
| ③ | `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md` | 사람이 보고 map을 채운다 |

2026-08-17 진단에서 ③만 낡아 있었다 — PLAN_44(NVIDIA→DeepSeek)와 Langfuse 전환이 ①②에는
반영됐는데 런북에 `NVIDIA_API_KEY`·`LANGSMITH_API_KEY`가 남아 있었다. 그 목록을 손으로
옮긴 사람은 *"Validate immutable production configuration"* 스텝에서 즉시 실패한다.

⚠️ **그때 감사가 내린 처방은 "런북을 고친다"였고, 고쳤다. 그런데 그건 같은 일이 다시
일어나는 것을 막지 않는다.** 문서는 코드가 바뀌어도 조용하다. 기존 센서
(`test_gcp_production_bootstrap.py:71`)는 ①만 붙잡고 ②③은 아무도 안 본다.
그래서 여기서 **셋의 합의**를 고정한다 — 어느 하나를 바꾸면 나머지 둘을 함께 고치게 된다.

🔒 **파싱이 빗나가면 이 테스트는 조용히 공허해진다**(빈 집합끼리는 언제나 같다).
그래서 세 파서 각각에 양성 대조를 건다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

BOOTSTRAP = Path("deploy/gcp/bootstrap-production.sh")
WORKFLOW = Path(".github/workflows/backend-deploy.yml")
RUNBOOK = Path("docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md")

# 파서가 무엇을 찾아야 하는지 아는 앵커. 세 곳 모두에 반드시 있다.
# ⚠️ 2026-09-04 까지 `LANGFUSE_SECRET_KEY` 가 앵커였다 — 그것이 목록에서 빠지며 앵커도 바꿨다.
_ANCHORS = ("STOREOS_APP_DSN", "DEEPSEEK_API_KEY", "PAYMENT_GATEWAY_API_KEY")
#: PLAN_54 C9 Phase 7 — 공고 인입(`BIZINFO_CRTFC_KEY`)이 더해져 14 가 됐다.
#: PLAN_60 P7.4 — **소비자에서 역추적**하니 4개가 빠져 있었다(→18). 아래 세 목록은
#: 서로 완벽히 일치했지만 셋 중 **어느 것도 조립이 실제로 요구하는 것에서 나오지
#: 않았다** — 목록끼리의 합의는 목록이 옳다는 증거가 아니다.
#: 그 네 번째 변은 `test_deploy_covers_prod_requirements.py` 가 채운다.
#: 2026-09-04 — `LANGFUSE_SECRET_KEY` 를 뺐고(아래 `test_the_langfuse_secret_stays_out…`)
#: `PAYMENT_GATEWAY_API_KEY`(토스, B1 결정)를 더해 **여전히 18** 이다. 숫자가 같다고
#: 목록이 같은 것이 아니다 — 앵커가 그 차이를 잡는다.
_EXPECTED_COUNT = 18


def _checked(name: str, keys: set[str]) -> set[str]:
    """🔒 양성 대조 — 파서가 빗나가 빈/짧은 집합을 돌려주면 여기서 죽는다."""
    assert keys, f"{name} 파싱이 0건이다 — 아래 비교가 공허해진다"
    missing = [anchor for anchor in _ANCHORS if anchor not in keys]
    assert not missing, f"{name} 파싱이 앵커를 놓쳤다: {missing}"
    assert len(keys) == _EXPECTED_COUNT, (
        f"{name}이 {len(keys)}개다(기대 {_EXPECTED_COUNT}). 키를 늘렸다면 세 출처를 "
        "모두 고치고 이 상수도 함께 올려라 — 한 곳만 고치면 배포가 개수 비교에서 죽는다."
    )
    return keys


def _bootstrap_keys() -> set[str]:
    body = re.search(
        r"readonly -a RUNTIME_SECRET_KEYS=\(\n(.*?)\n\)",
        BOOTSTRAP.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert body is not None, "bootstrap에서 RUNTIME_SECRET_KEYS 배열을 찾지 못했다"
    return _checked(
        "bootstrap", {line.strip() for line in body.group(1).splitlines() if line.strip()}
    )


def _workflow_keys() -> set[str]:
    body = re.search(r"required=\((.*?)\)", WORKFLOW.read_text(encoding="utf-8"), re.DOTALL)
    assert body is not None, "workflow에서 required=(...) 배열을 찾지 못했다"
    # 줄 끝 `\` 연속을 제거하고 공백으로 자른다.
    return _checked("workflow", set(body.group(1).replace("\\", " ").split()))


def _runbook_keys() -> set[str]:
    """런북의 ```text 블록 중 시크릿 목록인 것 — 앵커로 고른다.

    ⚠️ "첫 번째 코드블록"으로 고르지 않는다. 문서가 앞에 다른 블록을 하나 추가하는 순간
    조용히 엉뚱한 것을 읽게 되고, 그건 이 파일이 막으려는 바로 그 실패 모양이다.
    """
    blocks = re.findall(r"```text\n(.*?)```", RUNBOOK.read_text(encoding="utf-8"), re.DOTALL)
    matching = [b for b in blocks if all(anchor in b for anchor in _ANCHORS)]
    assert len(matching) == 1, (
        f"런북에서 시크릿 목록 블록을 정확히 하나 찾지 못했다(찾은 수={len(matching)})"
    )
    return _checked("runbook", {part.strip() for part in matching[0].split(",") if part.strip()})


def test_the_three_secret_name_sources_agree() -> None:
    """🚨 셋이 같은 이름을 말하는가 — 하나만 낡아도 배포가 죽는다."""
    bootstrap, workflow, runbook = _bootstrap_keys(), _workflow_keys(), _runbook_keys()

    assert bootstrap == workflow, (
        "bootstrap이 만드는 시크릿과 workflow가 요구하는 집합이 다르다: "
        f"bootstrap에만={sorted(bootstrap - workflow)} workflow에만={sorted(workflow - bootstrap)}"
    )
    assert bootstrap == runbook, (
        "런북이 낡았다(2026-08-17에 한 번 그랬다). 사람이 이 목록을 손으로 옮기면 "
        '"Validate immutable production configuration" 스텝에서 즉시 실패한다: '
        f"코드에만={sorted(bootstrap - runbook)} 런북에만={sorted(runbook - bootstrap)}"
    )


def test_the_retired_vendor_names_stay_retired() -> None:
    """🔒 PLAN_44(DeepSeek)·Langfuse 전환으로 죽은 이름이 되살아나지 않게 한다.

    되살아나는 경로는 오타가 아니라 **오래된 문서를 복사하는 것**이다.
    """
    # ⚠️ 파일 본문을 grep하지 않는다 — 런북의 **정정 기록**이 옛 이름을 정당하게 인용한다.
    #    보는 것은 세 *목록*뿐이다.
    live = _bootstrap_keys() | _workflow_keys() | _runbook_keys()
    for name in ("NVIDIA_API_KEY", "LANGSMITH_API_KEY"):
        assert name not in live, f"폐기된 시크릿 {name} 이 런타임 시크릿 목록에 있다"


_TERRAFORM_MAP = Path("infra/terraform/envs/prod/main.tf")


def _terraform_keys() -> set[str]:
    body = re.search(
        r"runtime_secret_by_env = \{\n(.*?)\n  \}",
        _TERRAFORM_MAP.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert body is not None, "Terraform 에서 runtime_secret_by_env 지도를 찾지 못했다"
    return _checked("terraform", set(re.findall(r"^\s+([A-Z][A-Z0-9_]+)\s*=", body.group(1), re.M)))


def test_the_terraform_map_agrees_with_the_bootstrap_list() -> None:
    """🔴 **다섯 번째 출처** (2026-09-04 실측) — Terraform 지도가 세 목록과 갈라져 있었다.

    09-03 에 `LANGFUSE_SECRET_KEY` 를 Terraform 에서만 뺐다. 그 지도가 GitHub 변수
    `GCP_RUNTIME_SECRET_MAP` 의 출처이고(`emit_github_variables.py`), 워크플로는 그 변수와
    `required=(…)` 의 **개수**를 비교한다 — 17 대 18 이라 배포가 첫 검증에서 죽었을 것이다.
    위 셋은 서로 완벽히 일치한 채 넷째와 어긋나 있었다([[sync-list-cannot-count-itself]]).
    """
    assert _terraform_keys() == _bootstrap_keys(), (
        "Terraform 지도와 bootstrap 배열이 다르다: "
        f"terraform에만={sorted(_terraform_keys() - _bootstrap_keys())} "
        f"bootstrap에만={sorted(_bootstrap_keys() - _terraform_keys())}"
    )


def test_the_langfuse_secret_stays_out_until_langfuse_exists() -> None:
    """🔒 `LANGFUSE_SECRET_KEY` 는 Langfuse 를 실제로 세우기 전까지 **어느 목록에도 없다.**

    앱이 그 값을 읽는 경로는 OTLP 목적지가 Langfuse 일 때 인증 헤더를 파생하는 한 곳뿐이고,
    Cloud Run 은 버전 없는 시크릿을 마운트하려 하면 컨테이너를 띄우지 않는다. 되살릴 때는
    Terraform 지도·bootstrap·워크플로·런북 네 곳과 `OTEL_EXPORTER_OTLP_ENDPOINT` 를 **한
    배포에서** 함께 되살린다 — 한 곳만 되살리면 조용히 배포가 죽는다(2026-09-04 에 그랬다).
    """
    live = _bootstrap_keys() | _workflow_keys() | _runbook_keys() | _terraform_keys()
    assert "LANGFUSE_SECRET_KEY" not in live, (
        "LANGFUSE_SECRET_KEY 가 런타임 시크릿 목록에 되살아났다 — Langfuse 를 세운 것이 아니라면 "
        "빼라. 세운 것이라면 이 테스트와 네 곳을 함께 고쳐라"
    )


# ── 시크릿 게이트가 무관한 검증을 가리지 않는가 (2026-08-18) ──────────────

_LIVE_WORKFLOW = Path(".github/workflows/live-adapter-checks.yml")
_SMOKE = Path("scripts/checks/smoke_model_providers.py")


def _live_steps() -> list[str]:
    """`live-adapter-checks.yml` 의 스텝 본문을 **순서대로**."""
    body = _LIVE_WORKFLOW.read_text(encoding="utf-8")
    chunks = body.split("      - name: ")
    return chunks[1:]  # [0] 은 헤더


def _required_names(chunk: str) -> set[str]:
    match = re.search(r"for name in ([A-Z_ ]+); do", chunk)
    return set(match.group(1).split()) if match else set()


def _env_names_read_by_smoke() -> set[str]:
    tree = ast.parse(_SMOKE.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            names.add(node.args[0].value)
    return names


def test_the_provider_smoke_is_not_held_hostage_by_unrelated_secrets() -> None:
    """🔴 **빨간 게이트가 무관한 검증을 가리고 있었다** (실측 2026-08-18).

    이 잡은 7개 시크릿을 **한 번에** 요구했다. `LAW_OC`(법령 적재용)가 미설정이라 매일
    예약 실행마다 첫 게이트에서 죽었고, **뒤의 두 단계는 한 번도 실행된 적이 없다.**

    가려진 것 중 하나가 `smoke_model_providers.py` 다 — `DEEPSEEK_API_KEY`·
    `OPENAI_API_KEY` 만 읽는데 무관한 시크릿에 발이 묶였다. 그 스크립트는 자기 docstring 에
    *"빨간 게이트가 두 번째 결함을 가리고 있었다"* 고 적어 두었는데, **고친 뒤에도 여전히
    안 돌고 있었다.** 같은 병이 두 번 났다.
    """
    steps = _live_steps()
    smoke_at = next(
        (i for i, chunk in enumerate(steps) if "smoke_model_providers.py" in chunk), None
    )
    assert smoke_at is not None, "provider 스모크 스텝을 못 찾았다 — 워크플로가 바뀌었다"

    gates_before: set[str] = set()
    for chunk in steps[:smoke_at]:
        gates_before |= _required_names(chunk)

    # 양성 대조 — 게이트를 하나도 못 읽었으면 아래 부분집합 단언이 공허하다.
    assert gates_before, "스모크 앞에 시크릿 게이트가 없다 — 파싱이 빗나갔거나 검증이 사라졌다"

    read_by_smoke = _env_names_read_by_smoke()
    assert "DEEPSEEK_API_KEY" in read_by_smoke, "스모크 파싱 실패 — 아래 비교가 공허해진다"

    hostage = gates_before - read_by_smoke
    assert not hostage, (
        f"provider 스모크가 자기와 무관한 시크릿 {sorted(hostage)} 때문에 막힌다. "
        "그 시크릿이 없는 동안 이 스모크는 **한 번도 실행되지 않는다** — 게이트를 "
        "해당 단계 바로 앞으로 옮겨라. (느슨해지는 것이 아니다: 잡은 여전히 빨갛다)"
    )


def test_splitting_the_gate_did_not_drop_any_secret() -> None:
    """🔒 **나눈 것이지 뺀 것이 아니다.**

    게이트를 단계별로 쪼갤 때 가장 쉬운 실수는 하나를 흘리는 것이고, 흘리면 그 시크릿은
    조용히 선택사항이 된다 — 검증이 강화된 것처럼 보이면서 실제로는 약해진다.
    """
    declared = {
        line.split(":", 1)[0].strip()
        for line in _LIVE_WORKFLOW.read_text(encoding="utf-8").splitlines()
        if "${{ secrets." in line
    }
    guarded: set[str] = set()
    for chunk in _live_steps():
        guarded |= _required_names(chunk)

    assert declared, "양성 대조 — env 블록에서 시크릿을 하나도 못 읽었다"
    assert declared <= guarded, (
        f"env 로 주입되지만 어느 게이트도 요구하지 않는 시크릿: {sorted(declared - guarded)}. "
        "미설정이면 그 단계가 조용히 이상하게 돈다 — 요구 목록에 넣어라."
    )
