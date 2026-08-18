from pathlib import Path


def test_live_adapter_workflow_pins_actions_and_smokes_model_providers() -> None:
    """⚠️ 2026-08-18: 단일 게이트(`Require live adapter secrets`)를 **둘로 나눴다.**

    `LAW_OC` 하나가 없어서 provider 스모크가 한 번도 실행되지 못하던 상태였다 —
    근거·센서는 `test_runtime_secret_parity.py` 의 hostage 테스트에 있다.
    여기서는 **순서**만 계속 못박는다: 게이트가 자기 단계보다 앞선다.
    """
    source = Path(".github/workflows/live-adapter-checks.yml").read_text(encoding="utf-8")

    assert "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5" in source
    assert "astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86" in source
    assert "DEEPSEEK_API_KEY: ${{ secrets.DEEPSEEK_API_KEY }}" in source
    assert "for name in DEEPSEEK_API_KEY" in source
    assert (
        source.index("Require model provider secrets")
        < source.index("scripts/smoke_model_providers.py")
        < source.index("Require live data-plane secrets")
        < source.index("Run env-gated live adapter checks")
    )
