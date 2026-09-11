"""The tested collection caller must also be present in the deployed image."""

from pathlib import Path

from test.support.deployed_code import shipped_scripts_outside_src


def test_recurring_collection_worker_is_shipped_with_the_backend():
    expected = Path("scripts/workers/run_recurring_billing.py").resolve()
    assert expected in {path.resolve() for path in shipped_scripts_outside_src()}


def test_budget_recovery_operator_is_shipped_with_the_backend():
    expected = Path("scripts/ops/reconcile_model_budget.py").resolve()
    assert expected in {path.resolve() for path in shipped_scripts_outside_src()}
