"""Each step output is summarized into a timeline row: status, reasons, sources and branch."""

from src.infrastructure.runtime.store_workflow_engine import describe_step

SOURCE = {"source_evidence": [{"source_ref": "sales:1"}, {"source_ref": "menu-cost:2"}]}


def test_read_with_problems_is_withheld_and_names_its_sources():
    record = describe_step(
        {"type": "read"}, {"source": SOURCE, "reason_codes": ["stale_evidence"]}, {}
    )
    assert record == {
        "status": "withheld",
        "reason_codes": ["stale_evidence"],
        "source_refs": ["sales:1", "menu-cost:2"],
        "branch": None,
    }


def test_condition_records_the_branch_it_took():
    record = describe_step({"type": "condition"}, {"branch": "no"}, {"source": SOURCE})
    assert record["status"] == "completed" and record["branch"] == "no"


def test_verify_uses_the_read_sources_and_withholds_when_unverified():
    record = describe_step(
        {"type": "verify"},
        {"verified": False, "reason_codes": ["source_changed"]},
        {"source": SOURCE},
    )
    assert record["status"] == "withheld"
    assert record["reason_codes"] == ["source_changed"]
    assert record["source_refs"] == ["sales:1", "menu-cost:2"]


def test_notify_mirrors_the_published_result():
    result = {"status": "completed", "reason_codes": [], "source_refs": ["sales:1"]}
    record = describe_step({"type": "notify"}, {"result": result}, {"source": SOURCE})
    assert record == {
        "status": "completed",
        "reason_codes": [],
        "source_refs": ["sales:1"],
        "branch": None,
    }


def test_steps_without_data_are_completed_without_sources():
    for kind, output in (("start", {"last": "n0"}), ("calculate", {"margin": {}})):
        assert describe_step({"type": kind}, output, {}) == {
            "status": "completed",
            "reason_codes": [],
            "source_refs": [],
            "branch": None,
        }
