"""Guard docs/runtime alignment for deepagents harness status."""

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SPECS_DIR = _ROOT / "docs" / "specs"
_OPERATIONAL_DOCS = (
    _ROOT / "AGENTS.md",
    _ROOT / "README.md",
    _ROOT / "TESTING.md",
    _ROOT / "docs" / "plans" / "PLAN_01_foundation.md",
    _ROOT / "docs" / "plans" / "PLAN_24_meeting_20260617.md",
    _ROOT / "docs" / "plans" / "PLAN_27_agent_runtime_orchestration_contract.md",
    _ROOT / "docs" / "plans" / "PLAN_29_langsmith_observability_contract.md",
    _ROOT / "docs" / "plans" / "PLAN_34_production_runtime_deployment.md",
)


def test_deepagents_docs_do_not_claim_active_runtime_without_wiring():
    docs_paths = tuple(_SPECS_DIR.glob("*.md")) + _OPERATIONAL_DOCS
    docs_text = "\n".join(path.read_text(encoding="utf-8") for path in docs_paths)

    assert "planned/contract-only" in docs_text
    assert "future deepagents lifecycle subagents" in docs_text

    forbidden_active_claims = (
        "Agent Kernel | LangGraph + deepagents",
        "+ deepagents harness",
        "LangGraph+deepagents",
        "LangGraph/deepagents runtime",
    )
    for claim in forbidden_active_claims:
        assert claim not in docs_text
