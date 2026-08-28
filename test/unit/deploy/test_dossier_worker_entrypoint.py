"""MON-03 조사 워커 — **tick 밖** 실행 경로 (PLAN_60 P1.3).

## 무엇을 푸는가

`build_tick_runtime` 은 `APP_ENV=prod` 에서 `deep_agent_runtime` 을 요구하는데 그것을
**넘겨주는 production 코드가 0건**이다(실측 2026-08-28). 반대편에는 `DossierJobRunner`
가 실물로 있는데 **호출자가 0건**이다. 즉 **양쪽 다 미배선**이었다.

## 🔒 왜 tick 밖인가 (사용자 결정 2026-08-28)

코드 두 곳이 **독립으로** 같은 말을 한다:

* `dossier_runner.py:5` — *"**실행은 tick 밖**이어야 한다 — `timeout_seconds` 가 최대
  24시간인데 run lease 는 최대 1시간이라 부모 tick 안에서 끝낼 수 없다"*
* `dossier_draft_seam.py:10` — *"이 러너는 tick **밖**에서 돈다"*

그리고 그 근거는 취향이 아니라 **물리**다(24h vs 1h). `composition.py:3613` 의
in-tick 요구는 PLAN_44 가 실행 층을 지우며 남긴 **골격**이고, PLAN_45 가 채운 것은
tick 밖 러너였다.

## ⚠️ 안전 가드를 하나 없앤다 — 그 자리에 이 파일이 선다

`APP_ENV=prod requires the MON-03 Deep Agent runtime` 을 완화하면 *"조사가 아무 데서도
안 돈다"* 를 막던 것이 사라진다. 그래서 이 파일이 **대체 센서**다: 워커 진입점과
composition 빌더가 실재하고, 배포 워크플로가 그것을 Job 으로 등재하는가.

🔒 `[[register-gaps-as-sensors]]` · `[[red-gate-hides-defects]]` — 가드를 지우면서 그
자리를 비워 두면, 조사가 영원히 안 도는 것이 **아무 신호도 내지 않는다.**
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_ENTRYPOINT = _ROOT / "scripts" / "run_dossier_worker.py"


def test_the_gap_is_still_open() -> None:
    """지금은 **양쪽 다 미배선**이다 — 이 사실을 등재해 둔다.

    🔒 배선이 생기면 여기가 빨개지고, 그때 아래 `awaiting_impl` 셋의 마커를 풀어야 한다.
    실패 메시지가 **다음 단계를 지목**한다(`[[register-gaps-as-sensors]]`).
    """
    from src.infrastructure import composition

    has_entrypoint = _ENTRYPOINT.exists()
    has_builder = hasattr(composition, "build_dossier_worker")
    assert not (has_entrypoint and has_builder), (
        "MON-03 조사 워커가 배선됐다. 다음 단계:\n"
        "  ① 이 파일의 `awaiting_impl` 마커 셋을 제거하고 본문을 실제 명세로 채운다\n"
        "  ② `test/readiness/test_prod_assembly.py::"
        "test_deep_agent_runtime_has_no_production_supplier` 를 옮겨 적는다\n"
        "  ③ PLAN_34 에 Cloud Run Job 을 등재한다 (지금은 OKF 인입뿐)"
    )


@pytest.mark.awaiting_impl("PLAN_60 P1.3 — scripts/run_dossier_worker.py")
def test_worker_entrypoint_exists_and_is_registered() -> None:
    """Cloud Run Job 진입점이 실재하고 배포 워크플로가 그것을 안다.

    ⚠️ 스크립트만 만들고 Job 을 등재하지 않으면 **업로드가 조용히 큐에 쌓인다** — OKF
    인입에서 이미 겪은 모양이다(진단 §10 A10).
    """
    assert _ENTRYPOINT.exists(), f"{_ENTRYPOINT.name} 이 없다"
    deploy = (_ROOT / ".github" / "workflows" / "backend-deploy.yml").read_text(encoding="utf-8")
    assert "run_dossier_worker" in deploy, "배포 워크플로가 조사 워커 Job 을 모른다"


@pytest.mark.awaiting_impl("PLAN_60 P1.3 — composition.build_dossier_worker")
def test_composition_assembles_the_worker_from_frozen_pins() -> None:
    """빌더가 `DossierJobRunner` 를 조립한다.

    job row 는 `capability`·`graph_version`·`prompt_version`·`model_name`·
    `context_projection`·`specialist_manifest` 를 **얼어붙은 채로** 들고 있다(0033).
    그래프는 그 핀으로 세운다 — 실행 시점에 사실을 새로 읽지 않는다.

    🔒 `[[hard-fail-default-needs-a-supplier]]`: 옵션 인자를 안 넘기면 "미설정" 이 아니라
    **동작**이 된다. 이 빌더의 짝 테스트는 **안 넘기는 쪽도** 단언해야 한다.
    """
    from src.infrastructure.composition import build_dossier_worker  # type: ignore[attr-defined]

    worker = build_dossier_worker()
    assert worker is not None
    assert hasattr(worker, "run_once")


@pytest.mark.awaiting_impl("PLAN_60 P1.4 — build_tick_runtime prod 요구 완화")
def test_prod_tick_no_longer_requires_an_in_tick_deep_agent_runtime() -> None:
    """조사가 tick 밖으로 옮겨졌으므로 `/tick` 은 그것을 요구하지 않는다.

    ⚠️ **완화이지 삭제가 아니다.** `deep_agent_runtime` 을 주면 여전히 in-tick 으로 돈다
    (짧은 job 을 tick 예산 안에서 앞당길 여지를 남긴다). 바뀌는 것은 *"없으면 prod 가 안
    뜬다"* 뿐이고, 그 자리는 위 두 센서가 대신 지킨다.
    """
    raise NotImplementedError("P1.4 에서 test_prod_assembly 쪽과 함께 적는다")
