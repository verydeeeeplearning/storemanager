"""MON-03 조사 워커 — **tick 밖** 실행 경로 (PLAN_60 P1.3).

## 무엇을 풀었나

`build_tick_runtime` 은 `APP_ENV=prod` 에서 `deep_agent_runtime` 을 요구했는데 그것을
**넘겨주는 production 코드가 0건**이었다(실측 2026-08-28). 반대편에는 `DossierJobRunner`
가 실물로 있는데 **호출자가 0건**이었다. 즉 **양쪽 다 미배선**이었고, F06 케이스는
`dossier_researching` 에 들어간 뒤 영원히 그 상태였다 — 오류가 아니라 **조용함**이다.

## 🔒 왜 tick 밖인가 (사용자 결정 2026-08-28)

코드 두 곳이 **독립으로** 같은 말을 한다:

* `dossier_runner.py:5` — *"**실행은 tick 밖**이어야 한다 — `timeout_seconds` 가 최대
  24시간인데 run lease 는 최대 1시간이라 부모 tick 안에서 끝낼 수 없다"*
* `dossier_draft_seam.py:10` — *"이 러너는 tick **밖**에서 돈다"*

그 근거는 취향이 아니라 **물리**다(24h vs 1h).

## ⚠️ 이 파일이 안전 가드 하나를 대신한다

`APP_ENV=prod requires the MON-03 Deep Agent runtime` 을 걷었으므로, *"조사가 아무 데서도
안 돈다"* 를 막던 것이 사라졌다. 그 자리를 이 파일이 지킨다 — 진입점·빌더·배포 Job
등재 셋이 **함께** 있어야 조사가 실제로 돈다.

🔒 `[[register-gaps-as-sensors]]` · `[[red-gate-hides-defects]]` — 셋 중 하나만 빠져도
증상이 다르고, 전부 *"조사 중이 끝나지 않는다"* 한 문장으로 보인다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test.support.composition_source import composition_source

_ROOT = Path(__file__).resolve().parents[3]
_ENTRYPOINT = _ROOT / "scripts" / "workers" / "run_dossier_worker.py"
_DEPLOY = _ROOT / ".github" / "workflows" / "backend-deploy.yml"
_DOCKERFILE = _ROOT / "deploy" / "api" / "Dockerfile"


def test_worker_entrypoint_exists_and_is_registered() -> None:
    """Cloud Run Job 진입점이 실재하고 배포 워크플로가 그것을 안다.

    ⚠️ 스크립트만 만들고 Job 을 등재하지 않으면 **큐가 조용히 쌓인다** — OKF 인입에서
    이미 겪은 모양이다(진단 §10 A10).
    """
    assert _ENTRYPOINT.exists(), f"{_ENTRYPOINT.name} 이 없다"
    deploy = _DEPLOY.read_text(encoding="utf-8")
    assert "scripts/workers/run_dossier_worker.py" in deploy, (
        "배포 워크플로가 조사 워커 Job 을 모른다"
    )
    assert "DOSSIER_WORKER_SCHEDULE" in deploy, (
        "Job 만 있고 Scheduler 가 없으면 아무도 그것을 치지 않는다 — "
        "배포는 성공하고 조사는 영원히 안 돈다"
    )


def test_the_entrypoint_is_actually_in_the_runtime_image() -> None:
    """🔴 `scripts/` 는 **파일 단위로만** 복사된다.

    이 줄이 없어서 공고 인입이 이미지에 없던 적이 있다(PLAN_54 C9 Phase 7 실측). 그때
    증상은 *"Job 은 만들어졌는데 실행 파일이 없다"* 였고, 워크플로만 보면 완전해 보인다.
    """
    dockerfile = _DOCKERFILE.read_text(encoding="utf-8")
    assert "scripts/workers/run_dossier_worker.py" in dockerfile, (
        "런타임 이미지에 워커 진입점이 없다 — Job 을 만들어도 실행 파일이 없다"
    )


def test_composition_assembles_a_runnable_worker() -> None:
    """빌더가 `run_once` 를 가진 워커를 조립한다."""
    from src.infrastructure import composition

    worker = composition.build_dossier_worker(
        app_factory=lambda: None, storage=object(), gateway=object(), worker_id="test-worker"
    )
    assert worker is not None
    assert hasattr(worker, "run_once")


def test_the_builder_refuses_a_worker_that_cannot_write_drafts(monkeypatch) -> None:
    """저장소 공급자가 없으면 **워커를 만들지 않는다**.

    🔒 `[[hard-fail-default-needs-a-supplier]]` — *"안 넘기는 쪽"* 을 단언한다. 초안 본문은
    Postgres 에 넣지 않으므로(`0033`: content-addressed 참조만) 저장소 없는 워커는 조사를
    **할 수 없는 워커**다. 그것이 만들어지면 호출자는 알 방법이 없다.

    ⚠️ 두 공급자를 **둘 다** 막는다. 하나만 막으면 다른 하나가 조용히 채워, 이 테스트가
    아무것도 검사하지 않으면서 통과한다.
    """
    from src.infrastructure import composition

    monkeypatch.setattr(composition.parts, "build_storage_adapter", lambda: None)
    monkeypatch.setattr(composition.parts, "build_local_file_storage", lambda: None)
    assert composition.build_dossier_worker(app_factory=lambda: None, gateway=object()) is None


def test_prod_tick_no_longer_requires_an_in_tick_deep_agent_runtime() -> None:
    """조사가 tick 밖으로 옮겨졌으므로 `/tick` 은 그것을 요구하지 않는다.

    ⚠️ **완화이지 삭제가 아니다.** `deep_agent_runtime` 을 주면 여전히 in-tick 으로 돈다 —
    짧은 job 을 tick 예산 안에서 앞당길 여지를 남긴다. 바뀐 것은 *"없으면 prod 가 안
    뜬다"* 뿐이다.

    🔒 소스를 읽어 단언한다. 실제 prod 조립은
    `test/readiness/test_prod_assembly.py` 가 **서브프로세스로** 확인한다 — 여기서
    `APP_ENV=prod` 를 흉내 내면 다른 게이트 열 몇 개가 먼저 걸려 이 한 줄을 못 본다.
    """
    source = composition_source()
    assert "APP_ENV=prod requires the MON-03 Deep Agent runtime" not in source, (
        "prod 가 in-tick 조사 런타임을 여전히 요구한다 — 그것을 넘겨주는 코드는 0건이므로 "
        "prod 조립이 영구 실패한다"
    )
    assert "deep_runtime = deep_agent_runtime" in source, (
        "주입 경로까지 지워졌다 — 완화는 삭제가 아니다(짧은 job 의 in-tick 여지를 남긴다)"
    )


@pytest.mark.parametrize("code", [0, 1, 2])
def test_the_entrypoint_separates_not_configured_from_nothing_to_do(code: int) -> None:
    """종료코드 셋이 **서로 다른 사실**을 말한다.

    🔴 조립 실패(2)를 0 으로 끝내면 *"돌았는데 할 일이 없었다"* 와 구별되지 않고, 그
    구별이 정확히 이 결함이 오래 안 보인 이유다.
    """
    source = _ENTRYPOINT.read_text(encoding="utf-8")
    names = {0: "EXIT_OK", 1: "EXIT_TENANT_ERRORS", 2: "EXIT_NOT_CONFIGURED"}
    assert f"{names[code]} = {code}" in source, f"종료코드 {code}({names[code]})가 정의되지 않았다"
