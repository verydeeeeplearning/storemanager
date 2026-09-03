"""관측 투영 Job — **tick 밖** 실행 경로 (PLAN_60 P2.6 · 진단 A7).

## 무엇을 풀었나

에이전트의 사실 입력은 제품 표가 아니라 `agent_store` 다. 그런데 그 표에 쓰는 production
코드가 **0건**이었다(실측 2026-08-29, AST) — 투영기도 읽기도 실물이 있는데 둘을 이어
부르는 곳이 **시연 시드 하나뿐**이었다.

⚠️ 그래서 데모에서는 표가 차 있고 프로덕션에서는 비어, **같은 코드가 환경에 따라 다른
제품**이 됐다. 증상은 오류가 아니라 **침묵**이다 — 도구가 `absent` 를 돌려주고 지시문이
*"확인 불가 → 알리지 않음"* 을 택한다([[readers-without-a-writer]]).

## 🔒 왜 tick 밖인가

`test_donor_reachability.py` 가 그 판단을 먼저 적어 뒀다 — *"run 하나가 자기 사실을
만들어 자기가 읽으면 그것은 관측이 아니라 자기충족"*. 그리고 실제로 tick 안에서 하면
`StoreObservations` 의 `freshness_hours` 창과 `stale_sources`(*"수집이 3주 멈췄다"* 를
잡는 장치)가 **통째로 죽은 코드**가 된다.

🔴 처음엔 tick 안에 넣었다가 그 주석을 읽고 되돌렸다. 형제 워커
(`test_dossier_worker_entrypoint.py`)가 같은 모양을 이미 보여 주고 있었다.

## ⚠️ 셋이 **함께** 있어야 관측이 실제로 최신화된다

진입점 · 배포 Job · Scheduler — 하나만 빠져도 증상이 다르고, 전부 *"에이전트가 아무 말도
안 한다"* 한 문장으로 보인다([[register-gaps-as-sensors]] · [[red-gate-hides-defects]]).
"""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_ENTRYPOINT = _ROOT / "scripts" / "workers" / "refresh_agent_observations.py"
_DEPLOY = _ROOT / ".github" / "workflows" / "backend-deploy.yml"
_DOCKERFILE = _ROOT / "deploy" / "api" / "Dockerfile"


def test_entrypoint_exists_and_the_deploy_knows_it() -> None:
    """Cloud Run Job 진입점이 실재하고 배포 워크플로가 그것을 안다."""
    assert _ENTRYPOINT.exists(), f"{_ENTRYPOINT.name} 이 없다"
    deploy = _DEPLOY.read_text(encoding="utf-8")
    assert "scripts/workers/refresh_agent_observations.py" in deploy, (
        "배포 워크플로가 관측 투영 Job 을 모른다"
    )
    assert "OBSERVATION_SCHEDULE" in deploy, (
        "Job 만 있고 Scheduler 가 없으면 아무도 그것을 치지 않는다 — "
        "배포는 성공하고 관측은 영원히 낡는다"
    )


def test_the_entrypoint_is_actually_in_the_runtime_image() -> None:
    """🔴 `scripts/` 는 **파일 단위로만** 복사된다.

    이 줄이 없어서 공고 인입이 이미지에 없던 적이 있다(PLAN_54 C9 Phase 7 실측). 그때
    증상은 *"Job 은 만들어졌는데 실행 파일이 없다"* 였고, 워크플로만 보면 완전해 보인다.
    """
    dockerfile = _DOCKERFILE.read_text(encoding="utf-8")
    assert "scripts/workers/refresh_agent_observations.py" in dockerfile, (
        "런타임 이미지에 관측 투영 진입점이 없다 — Job 을 만들어도 실행 파일이 없다"
    )


def test_the_required_deploy_vars_include_the_new_job() -> None:
    """🔒 배포 전 검사 목록에 들어 있어야 **빈 값으로 조용히 배포되지 않는다**.

    ⚠️ GitHub 은 빈 값 시크릿·변수를 조용히 저장한다([[github-free-tier-silent-walls]]).
    필수 목록에 없으면 Job 이름이 빈 문자열이 되고, `gcloud` 가 엉뚱한 오류를 낸다.
    """
    deploy = _DEPLOY.read_text(encoding="utf-8")
    assert "OBSERVATION_JOB OBSERVATION_SCHEDULE" in deploy, (
        "필수 변수 검사 목록에 관측 Job 이 없다 — 빈 값으로 배포될 수 있다"
    )


def test_composition_assembles_a_runnable_worker() -> None:
    """빌더가 `run_once` 를 가진 워커를 조립한다 — 이름만 맞고 속이 비면 안 된다."""
    from src.infrastructure import composition

    worker = composition.build_observation_projection_worker(
        app_factory=lambda: None, admin_factory=lambda: None
    )
    assert worker is not None, "DSN 을 주입했는데도 워커가 조립되지 않았다"
    assert callable(getattr(worker, "run_once", None)), "워커에 `run_once` 가 없다"


def test_the_job_is_not_executed_on_every_deploy() -> None:
    """🔒 배포마다 `execute` 하지 않는다 — 주기 실행은 Scheduler 가 소유한다.

    ⚠️ 형제 Job 의 주석이 그 이유를 적어 뒀다(조사 초안이 배포 횟수만큼 생긴다). 관측
    투영은 멱등이라 덜 위험하지만, 배포가 데이터 경로를 건드리는 습관 자체를 두지 않는다.
    """
    deploy = _DEPLOY.read_text(encoding="utf-8")
    block = deploy[deploy.index("Deploy and schedule the observation projection job") :]
    block = block[: block.index("\n      - name:")] if "\n      - name:" in block else block
    assert 'jobs execute "$OBSERVATION_JOB"' not in block, (
        "배포 스텝이 Job 을 직접 실행한다 — 주기 실행은 Scheduler 가 소유한다"
    )


# ── 이 Job 은 **둘**을 한다 (PLAN_61 P6.10) ─────────────────────────────────
#
# 🔴 위 다섯은 파일·배포·조립만 본다 — `main()` 을 **한 번도 실행하지 않는다.**
#    그래서 6.10 이 두 번째 워커를 얹었을 때 그 분기는 어느 테스트도 안 지나갔다
#    ([[wiring-exists-vs-wiring-runs]]). 아래가 그 자리를 막는다.


class _Worker:
    def __init__(self, report: dict[str, object]) -> None:
        self._report = report
        self.ran = 0

    def run_once(self) -> dict[str, object]:
        self.ran += 1
        return self._report


def _entrypoint() -> object:
    import importlib

    return importlib.import_module("scripts.workers.refresh_agent_observations")


def test_one_run_does_both_jobs() -> None:
    """🔒 새 진입점을 만들지 않았다 — 한 번 실행이 투영과 기준 관측을 **둘 다** 한다."""
    import pytest

    module = _entrypoint()
    projection = _Worker({"tenants": 1, "errors": []})
    standards = _Worker({"stores": 1, "groundings_written": 2, "errors": []})

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, "build_observation_projection_worker", lambda: projection)
        patch.setattr(module, "build_standard_observation_worker", lambda: standards)
        code = module.main([])

    assert code == module.EXIT_OK
    assert (projection.ran, standards.ran) == (1, 1), "한쪽이 안 돌았다"


def test_a_tenant_failure_in_either_half_is_reported() -> None:
    """🔒 둘의 실패를 섞지 않되 **어느 쪽이든** 종료 코드에 나타난다.

    🥇 기준 관측만 실패한 경우를 따로 잰다 — 투영만 보면 그 실패가 조용히 0으로 끝난다.
    """
    import pytest

    module = _entrypoint()

    for projection_errors, standards_errors in (([], ["t-1"]), (["t-1"], [])):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                module,
                "build_observation_projection_worker",
                lambda e=projection_errors: _Worker({"errors": e}),
            )
            patch.setattr(
                module,
                "build_standard_observation_worker",
                lambda e=standards_errors: _Worker({"errors": e}),
            )
            assert module.main([]) == module.EXIT_TENANT_ERRORS


def test_an_unassembled_standards_worker_is_not_success() -> None:
    """🔴 조립 실패를 0 으로 끝내면 *"돌았는데 갱신할 것이 없었다"* 와 구별되지 않는다."""
    import pytest

    module = _entrypoint()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            module, "build_observation_projection_worker", lambda: _Worker({"errors": []})
        )
        patch.setattr(module, "build_standard_observation_worker", lambda: None)
        assert module.main([]) == module.EXIT_NOT_CONFIGURED
