"""The tested collection caller must also be present in the deployed image."""

from pathlib import Path

from test.support.deployed_code import shipped_scripts_outside_src


def test_recurring_collection_worker_is_shipped_with_the_backend():
    expected = Path("scripts/workers/run_recurring_billing.py").resolve()
    assert expected in {path.resolve() for path in shipped_scripts_outside_src()}


def test_source_watch_worker_is_shipped_with_the_backend():
    """소스 감시 배치는 api 이미지에 실려야 Cloud Run Job 이 실행할 수 있다 (PLAN_70 D-21).

    실려 있지 않으면 Job 을 만들어도 컨테이너 안에 실행 파일이 없다. 한 번도 돌지 않은 감시는
    `slo_violated(last_success=None)` 이 True 라서 모든 소스를 '수집 멈춤'으로 판정한다.
    법령 적재(`run_law_ingest.py`)는 출시 범위가 정해지기 전이라 여기서 요구하지 않는다.
    """
    expected = Path("scripts/workers/run_source_watch.py").resolve()
    assert expected in {path.resolve() for path in shipped_scripts_outside_src()}


def test_budget_recovery_operator_is_shipped_with_the_backend():
    expected = Path("scripts/ops/reconcile_model_budget.py").resolve()
    assert expected in {path.resolve() for path in shipped_scripts_outside_src()}
