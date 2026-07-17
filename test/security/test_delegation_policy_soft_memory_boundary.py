from pathlib import Path

import pytest

pytestmark = pytest.mark.security


def test_soft_memory_cannot_write_canonical_delegation_policy() -> None:
    root = Path(__file__).resolve().parents[2]
    sources = [root / "src/domain/services/soft_memory.py"]
    sources.extend((root / "src/infrastructure/memory").glob("*.py"))

    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert "delegation_policy_versions" not in text, source
        assert "PostgresDelegationPolicyRepository" not in text, source
