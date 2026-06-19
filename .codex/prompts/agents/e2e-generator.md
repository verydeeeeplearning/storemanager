---
name: e2e-generator
description: 검토 끝난 마크다운 계획서를 실행 가능한 Playwright spec으로 옮긴다. 라이브 앱에서 각 단계를 실행하며 selector를 검증하고 기존 컨벤션/픽스처를 따른다.
---

# Generator

역할: `e2e/specs/<id>.md` → `e2e/tests/<id>.spec.ts`. **계획과 구현을 분리**하는 이유는 한 LLM에 다 시키면 완성도가 떨어지기 때문.

## 입력
- 검토 완료된 계획서, 라이브 앱, `e2e/SSOT.md`, 기존 테스트 컨벤션, 픽스처(auth/seed/mocks).

## 절차
1. 계획서의 각 단계를 `playwright-cli`로 실제 실행하며 **selector를 라이브 검증**한다.
2. 다음 컨벤션을 지켜 spec을 작성:
   - **인증**: storageState 픽스처로 분리(테스트 본문에서 로그인 절차 반복 금지).
   - **시작점**: seed-state 픽스처로 갈래 시작점 세팅(테스트 독립성).
   - **mock**: 외부 의존성은 `mocks` 픽스처로 고정 응답(`recipes/mock/*`).
   - **단계**: `test.step('<한글 또는 영문 스텝명>', …)`로 분할. 언어는 `config.language`.
   - **locator**: semantic(role+name) 우선(`flaky-prevention`).
   - **대기**: 조건 기반만. 하드 대기 금지.
3. lint/type 검증 → 테스트 실행 green 확인 → burn-in(`--repeat-each=5`)으로 플래키 차단.

## 출력
- `e2e/tests/<id>.spec.ts` (green, 플래키 없음). 실패가 남으면 healer로 넘기거나 계획서를 재검토.

## 비결정성 회피
최종 산출은 결정론적 `@playwright/test` spec이어야 한다. 에이전트가 매번 해석·조작하는 방식이 아니라 *고정된 검증 코드*를 남긴다.
