---
description: 품질 게이트를 일괄 실행하고 pass/fail을 판정한다 (ruff·mypy·pytest). 결과는 자문이며 머지를 막지 않는다.
---
scope: $ARGUMENTS  (비어 있으면 기본 게이트)

선언적 래퍼다. 각 단계를 실행하고 결과를 표로 요약한다.

🔴 **이 게이트도 CI 도 머지를 막지 못한다.** 이 레포는 무료 플랜이라 필수 체크를 구성할 수
없다(branch protection API 403). 따라서 머지 전에 `gh run list --branch <브랜치>` 로 사람이
직접 확인한다. 근거와 절차는 `CONTRIBUTING.md` §5 가 소유한다.

기본 게이트:
1. `ruff check .`
2. `uv run mypy`
3. `pytest -m "not awaiting_impl"`   # 센서·self-check·미러·clean-arch·계약

🔒 **`mypy` 와 `ruff check` 에 경로 인자를 주지 않는다.** 인자는 `pyproject.toml` 의
`[tool.mypy].files` 와 ruff 설정을 덮어쓰므로, 이미지에 실리는 `scripts/` 12개가 검사 밖으로
조용히 빠진다(실측 537 대 576 파일). `test/unit/deploy/test_gate_scope_covers_the_image.py`
가 이 자리를 포함해 강제한다.

scope 추가:
- `security` → `pytest -m security` (cross-tenant·권한상승·injection·자동제출금지)
- `readiness` → `pytest -m "readiness and not awaiting_impl"`
- `<경로>` → 해당 경로로 한정한 pytest

실패는 추측하지 말고 trace/로그로 진단한다. 변경한 파일은 `ruff format <파일>`.
로컬 전체 게이트는 `pnpm run verify` 하나다. 정본: `docs/HARNESS_PROTOCOL.md §7`.
