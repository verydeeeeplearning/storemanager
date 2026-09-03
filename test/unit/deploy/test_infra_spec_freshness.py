"""`.infra/` 인프라 계약이 실물과 어긋나면 발화하는 센서 (PLAN_62 Phase 0).

## 왜 이 파일이 필요한가 (실측 2026-09-03)

`.infra/context.md` · `spec.md` · `ledger.yaml` 은 2026-08-07 브라운필드 스캔의 산출물이고,
그 뒤 넉 주 동안 레포가 움직이는 사이 **세 곳이 낡았다**:

| 낡은 진술 | 현재 사실 |
|---|---|
| "web 컨테이너 Dockerfile·배포 워크플로 없음" | `deploy/web/Dockerfile` + `web-deploy.yml` 존재 |
| "OKF 워커에 운영 Job 없음"(HANDOFF §1.2) | `store-os-okf-ingest`·`store-os-okf-purge` 존재 |
| D-005 "십수 개 규모에 Terraform은 과하다" | 실측 45개. 전환 트리거(40)를 넘었다 |

🔴 **셋 다 조용했다.** 계획 문서가 사실을 주장해도 그 주장을 검사하는 것이 없으면, 다음 사람은
그것을 **측정으로 읽는다**. 실제로 인계 문서(`HANDOFF_20260819`)가 *"인입·파기 워커에 운영 잡이
없다"* 를 차단 사유로 적어 두었는데 그 잡은 이미 만들어져 있었다.

## 이 센서가 하는 일

`.infra/ledger.yaml` 의 `verified_facts` 블록을 **실물과 대조**한다. 산문을 읽는 것이 아니라,
그 블록이 이름 댄 경로·Job·개수를 레포에서 직접 확인한다. 그러므로 방향이 양쪽이다:

- 레포가 바뀌면(워크플로에서 Job 을 지우면) 여기가 빨개지고 원장 갱신이 강제된다.
- 원장이 거짓을 주장하면(있지도 않은 경로를 적으면) 역시 빨개진다.

⚠️ **개수는 계산하지 않고 대조한다.** 워크플로에서 리소스를 세는 코드를 쓰면 그 코드가 곧
두 번째 정본이 되고, 둘이 갈리는 날 어느 쪽이 맞는지 알 수 없다. 대신 구성요소의 합이 총계와
맞는지만 본다 — 항목을 더하면서 총계를 안 고치면 발화한다.

🔒 이 파일은 `awaiting_impl` 을 달지 않는다. 상시 실행되는 센서다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

LEDGER = Path(".infra/ledger.yaml")
CONTEXT = Path(".infra/context.md")
SPEC = Path(".infra/spec.md")
BACKEND_DEPLOY = Path(".github/workflows/backend-deploy.yml")

#: 이미 해소됐는데 문서에 남아 있던 주장들. 다시 나타나면 발화한다.
#: 🔒 산문 대조는 브리틀하다. 그래서 **해소된 것만** 좁게 열거하고, 살아 있는 사실
#:    (예: "IaC 없음")은 넣지 않는다 — 그것은 아직 참이다.
RETIRED_CLAIMS: tuple[tuple[Path, str, str], ...] = (
    (
        CONTEXT,
        "컨테이너 Dockerfile·배포 워크플로 없음",
        "web 배포 경로는 2026-08-16 이후 실재한다 (deploy/web/Dockerfile · web-deploy.yml)",
    ),
    (
        SPEC,
        "web(Next.js) 빌드·배포 산출물 없음",
        "D-06 은 해소됐다. 진단표에서 내리고 해소 사실을 적어라",
    ),
)


def _ledger() -> dict[str, Any]:
    return yaml.safe_load(LEDGER.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def facts() -> dict[str, Any]:
    ledger = _ledger()
    verified = ledger.get("verified_facts")
    assert isinstance(verified, dict), (
        "`.infra/ledger.yaml` 에 `verified_facts` 블록이 없다. "
        "그 블록이 이 센서의 입력이다 — 없으면 `.infra/` 의 주장은 아무도 검사하지 않는다. "
        "PLAN_62 Phase 0 을 참고해 추가하라."
    )
    return verified


def test_ledger_records_when_the_facts_were_verified(facts: dict[str, Any]) -> None:
    """언제 잰 사실인지가 없으면 낡았는지 알 수 없다."""
    assert facts.get("verified_at"), "`verified_at` 이 필요하다 (YYYY-MM-DD)"


def test_every_path_the_ledger_names_exists(facts: dict[str, Any]) -> None:
    """원장이 이름 댄 경로가 실재하는가.

    이 단언이 빨개지면 둘 중 하나다. ① 경로가 옮겨졌거나 지워졌다 ② 원장이 없는 것을 적었다.
    어느 쪽이든 `.infra/` 의 다음 독자가 잘못된 전제로 착수하게 된다.
    """
    declared = facts.get("required_paths") or []
    assert declared, "`required_paths` 가 비어 있다 — 대조할 것이 없으면 센서가 아니다"
    missing = [path for path in declared if not Path(path).exists()]
    assert not missing, (
        f"원장이 이름 댄 경로가 없다: {missing}\n"
        "경로를 옮겼다면 `.infra/ledger.yaml` 의 `required_paths` 를 함께 고쳐라."
    )


def test_production_jobs_the_ledger_claims_are_in_the_deploy_workflow(
    facts: dict[str, Any],
) -> None:
    """원장이 "운영 Job 이 있다" 고 주장하는 것들이 실제로 배포 워크플로에 있는가.

    🔴 이 단언이 이 파일의 존재 이유에 가장 가깝다. `HANDOFF_20260819 §1.2` 가
    *"인입·파기 워커에 운영 잡이 없다"* 를 배포 차단 사유로 적었는데, 실측하면 그 잡은
    이미 있었다. 차단이 아닌 것을 차단으로 읽으면 배포가 이유 없이 멈춘다.
    """
    declared = facts.get("production_jobs") or []
    assert declared, "`production_jobs` 가 비어 있다"
    source = BACKEND_DEPLOY.read_text(encoding="utf-8")
    missing = [job for job in declared if job not in source]
    assert not missing, (
        f"원장이 주장한 운영 Job 이 배포 워크플로에 없다: {missing}\n"
        f"{BACKEND_DEPLOY} 에서 지웠다면 원장의 `production_jobs` 도 함께 고쳐라."
    )


def test_managed_resource_components_sum_to_the_recorded_total(
    facts: dict[str, Any],
) -> None:
    """구성요소의 합과 총계가 맞는가.

    ⚠️ 총계는 Terraform 도입 근거로 쓰이는 숫자다(D62-02). 항목을 더하면서 총계를 안 고치면
    근거가 조용히 낡는다. 그래서 합을 강제한다.
    """
    resources = facts.get("managed_resources")
    assert isinstance(resources, dict), "`managed_resources` 블록이 필요하다"
    total = resources.get("total")
    assert isinstance(total, int), "`managed_resources.total` 이 정수가 아니다"
    components = {name: value for name, value in resources.items() if name != "total"}
    assert components, "구성요소가 없다 — 총계만 적으면 어디서 온 숫자인지 알 수 없다"
    assert sum(components.values()) == total, (
        f"구성요소 합 {sum(components.values())} 과 총계 {total} 이 다르다: {components}"
    )


def test_the_terraform_transition_trigger_is_actually_met(facts: dict[str, Any]) -> None:
    """Terraform 도입이 `.infra` 자신의 전환 조건을 만족하는가.

    `.infra/spec.md` D-005 는 2026-08-07 에 Terraform 을 **기각**했고, 같은 문서의
    `tier_transition_triggers.T2_to_T3` 가 `managed_resource_count > 40` 이면
    `terraform_migration` 을 해제한다고 적어 뒀다.

    🥇 **그러므로 PLAN_62 의 Terraform 도입은 결정을 어기는 것이 아니라 결정이 예고한
    시점이다.** 이 단언이 그 근거를 코드로 붙잡는다.

    이 단언이 빨개지면 총계가 40 이하로 내려간 것이고, 그때는 Terraform 유지 근거를
    **다시 세워야 한다** — 자동으로 되돌리라는 뜻은 아니다.
    """
    threshold = facts.get("terraform_trigger_threshold")
    total = (facts.get("managed_resources") or {}).get("total")
    assert isinstance(threshold, int) and isinstance(total, int)
    assert total > threshold, (
        f"관리 리소스 {total} 개가 전환 임계 {threshold} 을 넘지 않는다. "
        "D62-02(D-005 갱신)의 근거가 사라졌으니 Terraform 유지 근거를 다시 적어라."
    )


def test_the_ledger_threshold_matches_the_spec_transition_trigger() -> None:
    """임계값이 두 곳에 따로 적혀 갈라지지 않는가.

    🔒 `[[list-agreement-is-not-correctness]]` 의 반대편 대비책이다. 목록이 둘이면 언젠가
    갈라지므로, 갈라지는 순간을 잡는다.
    """
    ledger = _ledger()
    declared = ledger["verified_facts"]["terraform_trigger_threshold"]
    triggers = ledger["tier_transition_triggers"]["T2_to_T3"]
    matching = [
        trigger
        for trigger in triggers
        if trigger.get("metric") == "managed_resource_count"
        and "terraform_migration" in (trigger.get("unlocks") or [])
    ]
    assert len(matching) == 1, (
        f"`managed_resource_count → terraform_migration` 트리거가 {len(matching)} 개다 — "
        "정확히 하나여야 임계값의 출처가 하나로 남는다"
    )
    assert matching[0]["value"] == declared, (
        f"임계값이 갈렸다: verified_facts={declared} vs tier_transition_triggers="
        f"{matching[0]['value']}"
    )


@pytest.mark.parametrize(
    ("path", "claim", "why"),
    RETIRED_CLAIMS,
    ids=[f"{path.name}:{claim[:24]}" for path, claim, _ in RETIRED_CLAIMS],
)
def test_retired_claims_do_not_come_back(path: Path, claim: str, why: str) -> None:
    """해소된 주장이 문서에 남아 있지 않은가.

    ⚠️ 산문 대조는 표현을 바꾸면 빠져나간다. 그래서 이것을 **1차 방어로 쓰지 않는다** —
    위의 경로·Job 대조가 1차이고, 이것은 *이미 한 번 사람을 오도한 특정 문장*이 되살아나는
    것만 막는다.
    """
    assert claim not in path.read_text(encoding="utf-8"), (
        f"{path} 에 해소된 주장이 남아 있다: {claim!r}\n{why}"
    )
