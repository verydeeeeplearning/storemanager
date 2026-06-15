# P4. Seed — 첫 critical flow 시드 테스트

목표: critical flow 1~3개로 첫 통과 테스트를 만들어 루프의 출발점을 확보한다.

## 전제
- 대상 앱이 `base_url`에서 떠 있어야 한다(planner/generator는 라이브 앱 필요). 안 떠 있으면 `dev_command`로 기동.
- 인증이 필요한 흐름이면 auth 픽스처(storageState)가 먼저 동작해야 한다.

## 절차 (planner → generator)
1. **planner**: `agents/planner.md` 지침으로 각 critical flow를 탐색하고 `e2e/specs/<id>.md` 계획서를 만든다.
   - 시나리오/사전조건/단계/기대결과/성공·실패 기준을 사람이 읽을 수 있는 마크다운으로.
   - **사람이 계획서를 검토**한 뒤 generator로 넘긴다(사고는 위임, 이해는 위임 불가).
2. **generator**: `agents/generator.md` 지침으로 계획서를 `e2e/tests/<id>.spec.ts`로 옮긴다.
   - 라이브 앱에서 각 단계를 실행하며 selector를 검증. semantic locator(role+name) 우선.
   - 기존 컨벤션·픽스처(auth/seed/mocks)·test step 분할을 따른다. step명 언어는 config.language.
3. **검증**: lint/type 통과 + 테스트 실행 green 확인. 작성 직후 burn-in(repeat 3~5회)으로 플래키 차단(`flaky-prevention` 스킬).

## 산출
- `e2e/specs/*.md`, `e2e/tests/*.spec.ts` (green).
- 첫 통과 스크린샷/trace 경로를 보고. 이어서 P5.
