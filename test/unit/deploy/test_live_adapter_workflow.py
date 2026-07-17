from pathlib import Path


def test_live_adapter_workflow_pins_actions_and_smokes_model_providers() -> None:
    source = Path(".github/workflows/live-adapter-checks.yml").read_text(
        encoding="utf-8"
    )

    assert "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5" in source
    assert "astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86" in source
    assert "NVIDIA_API_KEY: ${{ secrets.NVIDIA_API_KEY }}" in source
    assert "for name in NVIDIA_API_KEY LANGSMITH_API_KEY" in source
    assert (
        source.index("Require live adapter secrets")
        < source.index("scripts/smoke_model_providers.py")
        < source.index("Run env-gated live adapter checks")
    )
