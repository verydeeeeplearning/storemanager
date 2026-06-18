import pytest

pytestmark = [pytest.mark.awaiting_impl]


def test_leaf_subagent_cannot_receive_write_tools():
    """Leaf subagents must have max ActionRiskTier R1 unless explicitly approved."""
    raise NotImplementedError("SubagentRuntimeManifest must cap tools and risk tier")


def test_subagent_budget_debits_parent_ledger():
    """Nested model/tool calls must consume parent run budget."""
    raise NotImplementedError("BudgetLedger must track child subagent usage")


def test_vfs_cannot_become_okf_without_proposal_approval():
    """Runtime VFS/memory may not persist into OKF/State except via propose->approval."""
    raise NotImplementedError("VFS persistence boundary must be enforced")
