---
description: 검토된 계획서를 실행 가능한 Playwright spec으로 옮긴다 (generator).
---
대상 계획서: $ARGUMENTS
1. `e2e/SSOT.md`·기존 컨벤션·픽스처(auth/seed/mocks)를 읽는다.
2. generator 지침으로 계획서의 각 단계를 라이브 검증하며 `e2e/tests/<id>.spec.ts`를 작성한다.
   - storageState 인증 분리, seed-state로 갈래 시작점, semantic locator, 하드 대기 금지, test.step 분할.
3. lint/type 통과 → `e2e:test`로 green 확인 → `e2e:test:burn`으로 플래키 차단.
