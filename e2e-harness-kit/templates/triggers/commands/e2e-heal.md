---
description: 실패한 E2E 테스트를 trace 기반으로 진단·수정한다 (healer).
---
대상: $ARGUMENTS  (비어 있으면 최근 실패 테스트)
1. 대상이 PR/Actions run URL이면 `e2e-debug` 스킬로 trace.zip을 로컬에 받는다.
2. `trace-debug`/`playwright-cli`로 분석한다(스냅샷·액션·네트워크·콘솔).
3. 근본 원인을 한 줄로 확정 → 수정(locator/타이밍/플로우/상태) → `e2e:test`로 재실행, green까지 반복.
4. **앱 버그면 테스트로 가리지 말고** 실패 유지/스킵 표시 후 사람에게 보고한다.
