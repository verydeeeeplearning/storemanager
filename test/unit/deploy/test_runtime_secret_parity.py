"""런타임 시크릿 이름의 **세 출처**가 갈라지지 않게 한다 (감사 §9.1, 2026-08-18).

## 🔴 왜 필요한가

같은 13개 키 목록이 세 곳에 있다:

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

import re
from pathlib import Path

BOOTSTRAP = Path("deploy/gcp/bootstrap-production.sh")
WORKFLOW = Path(".github/workflows/backend-deploy.yml")
RUNBOOK = Path("docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md")

# 파서가 무엇을 찾아야 하는지 아는 앵커. 세 곳 모두에 반드시 있다.
_ANCHORS = ("STOREOS_APP_DSN", "DEEPSEEK_API_KEY", "LANGFUSE_SECRET_KEY")
_EXPECTED_COUNT = 13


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
