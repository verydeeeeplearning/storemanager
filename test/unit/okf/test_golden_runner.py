"""golden 러너 단위 — 6형태 baseline + held-out 분리 (PLAN_32B US-004 · PLAN_32A L5).

실제 golden 코퍼스(test/data/golden/*.json)로 형태별 결정론 baseline 산출과 영구 held-out 분리를
고정한다. 합성 fixture라 docker/ML 의존 0.
"""

from __future__ import annotations

from pathlib import Path

from src.domain.services.golden_runner import GoldenDoc, run_golden_metrics
from src.infrastructure.okf.golden_loader import load_golden_dir

_GOLDEN_DIR = Path(__file__).resolve().parents[2] / "data" / "golden"


def test_loads_six_forms():
    docs = load_golden_dir(_GOLDEN_DIR)
    forms = {d.form for d in docs}
    assert forms == {
        "law_articles",
        "table_byeolpyo",
        "grant_notice",
        "form_seosik",
        "scan_image",
        "held_out",
    }


def test_held_out_separated_from_baseline():
    report = run_golden_metrics(load_golden_dir(_GOLDEN_DIR))
    assert report.held_out_forms == ("held_out",)  # 영구 held-out 분리(L5)
    # baseline 집계는 비-held-out 5형태만 — held_out은 per_form엔 있되 baseline 미포함.
    assert "held_out" in report.per_form
    assert all(m in report.baseline for m in ("noise_ratio", "modal_searchable_rate"))


def test_per_form_metrics_deterministic():
    docs = load_golden_dir(_GOLDEN_DIR)
    r1 = run_golden_metrics(docs)
    r2 = run_golden_metrics(docs)
    assert r1.per_form == r2.per_form  # 결정론
    # law_articles: furniture(header·page_number·footer=3)/6 = 0.5.
    assert r1.per_form["law_articles"]["noise_ratio"] == 0.5


def test_runner_pure_on_inline_docs():
    docs = [
        GoldenDoc(form="a", content_list=[{"type": "text", "text": "x"}]),
        GoldenDoc(form="b", content_list=[{"type": "page_number", "text": "1"}], held_out=True),
    ]
    report = run_golden_metrics(docs)
    assert report.per_form["a"]["noise_ratio"] == 0.0
    assert report.per_form["b"]["noise_ratio"] == 1.0
    assert report.held_out_forms == ("b",)
    assert report.baseline["noise_ratio"] == 0.0  # held-out(b) 제외
