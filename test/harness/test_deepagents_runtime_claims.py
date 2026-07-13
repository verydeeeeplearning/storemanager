"""Guard docs/runtime alignment for the scoped Deep Agents pilot."""

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_STATUS_MARKER = (
    "M5 status: MON-03 async dossier Deep Agents lifecycle is active; "
    "general-purpose Deep Agents remains planned/contract-only."
)
_PRIMARY_DOCS = (
    _ROOT / "AGENTS.md",
    _ROOT / "TESTING.md",
    _ROOT / "docs" / "specs" / "내가게매니저_제품SPEC_v1.0.md",
)


def test_deepagents_docs_claim_only_the_wired_mon03_pilot():
    for path in _PRIMARY_DOCS:
        assert _STATUS_MARKER in path.read_text(encoding="utf-8"), path


def test_deepagents_active_claim_has_runtime_migration_and_e2e_evidence():
    required_paths = (
        _ROOT / "src" / "application" / "mon03_dossier.py",
        _ROOT / "src" / "infrastructure" / "agents" / "mon03_deep_agent.py",
        _ROOT / "src" / "infrastructure" / "agents" / "deep_agent_jobs.py",
        _ROOT / "src" / "infrastructure" / "api" / "deep_agent_jobs.py",
        _ROOT
        / "src"
        / "infrastructure"
        / "persistence"
        / "migrations"
        / "0033_deep_agent_jobs.sql",
        _ROOT / "test" / "e2e" / "test_mon03_deep_agent_job.py",
        _ROOT / "test" / "integration" / "test_deep_agent_jobs_pg.py",
    )
    for path in required_paths:
        assert path.is_file(), path

    composition = (_ROOT / "src" / "infrastructure" / "composition.py").read_text(
        encoding="utf-8"
    )
    graph_driver = (
        _ROOT / "src" / "infrastructure" / "runtime" / "graph_driver.py"
    ).read_text(encoding="utf-8")
    assert "build_mon03_dossier_runtime" in composition
    assert "Mon03DossierDispatcher" in composition
    assert "dossier_dispatcher.enqueue" in graph_driver
    assert "async_job_resolver" in graph_driver
