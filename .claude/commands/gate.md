---
description: 품질 게이트를 일괄 실행하고 pass/fail을 판정한다 (ruff·mypy·pytest). 실제 머지 차단은 CI가 한다.
---
scope: $ARGUMENTS  (비어 있으면 기본 게이트)

선언적 래퍼다 — 각 단계를 실행하고 결과를 표로 요약한다. 실제 머지 차단은 CI(`backend-tests.yml`)가 한다.

기본 게이트:
1. `ruff check src test`
2. `mypy src`
3. `pytest -m "not awaiting_impl"`   # 센서·self-check·미러·clean-arch·계약

scope 추가:
- `security` → `pytest -m security` (cross-tenant·권한상승·injection·자동제출금지)
- `readiness` → `pytest -m "readiness and not awaiting_impl"`
- `<경로>` → 해당 경로로 한정한 pytest

실패는 추측하지 말고 trace/로그로 진단한다. 변경한 파일은 `ruff format <파일>`. 정본: `docs/HARNESS_PROTOCOL.md §7`.
