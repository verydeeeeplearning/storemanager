"""평가 비용 한도는 두 자리 반복 번호와 하위 폴더의 실제 사용량도 포함합니다."""

import json

from scripts.dev.r1_live_trace_eval import spent_so_far


def test_the_budget_counts_every_repetition_and_only_execution_evidence(tmp_path):
    evidence = tmp_path / "candidate"
    evidence.mkdir()
    for rep in (1, 9, 10, 12, 101):
        (evidence / f"candidate-K-{rep}.json").write_text(
            json.dumps({"ledger": [{"actual_cost_krw": 5}]}), encoding="utf-8"
        )
    (tmp_path / "baseline-K-1.json").write_text(
        json.dumps({"ledger": [{"actual_cost_krw": 7}]}), encoding="utf-8"
    )
    (tmp_path / "summary.json").write_text(
        json.dumps({"ledger": [{"actual_cost_krw": 10000}]}), encoding="utf-8"
    )
    (evidence / "candidate-K-11.json").write_text("unfinished", encoding="utf-8")
    assert spent_so_far(tmp_path) == 32
