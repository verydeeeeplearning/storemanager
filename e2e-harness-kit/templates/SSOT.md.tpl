# E2E 단일 출처 문서 (SSOT)

> 이 문서는 E2E 테스트 운영·작성 규칙의 단일 출처다. Claude Code와 Codex가 공유한다.
> P2(Elicit) 답변 + 운영 정책을 인코딩한다. 변경 시 여기부터 갱신한다.

## 1. 무엇을 테스트하는가 (Critical User Flows)
{{CRITICAL_FLOWS_TABLE}}
- 원칙: 모든 분기·기능이 아니라, 실패 시 매출/데이터/신뢰가 깨지는 **핵심 경로**만.

## 2. 실행 환경
- 프레임워크: {{FRAMEWORK}} / 패키지매니저: {{PKG}}
- base URL: {{BASE_URL}} (env `E2E_BASE_URL`로 오버라이드)
- dev 기동: `{{DEV_COMMAND}}`
- 테스트 실행: `npx playwright test`  / 단일: `npx playwright test e2e/tests/<id>.spec.ts`

## 3. 인증
- recipe: {{AUTH_RECIPE}} / storageState: {{STORAGE_STATE}}
- 자격증명: env(`{{CRED_EMAIL_ENV}}`, `{{CRED_PASSWORD_ENV}}`). **시크릿은 절대 커밋 금지.**
- 만료 신호: {{EXPIRY_SIGNAL}} → 발생 시 setup 재실행.

## 4. 상태 시딩
- test_api: {{TEST_API}} {{SEED_NOTE}}
- 각 테스트는 seed-state 픽스처로 갈래 시작점에서 독립 출발한다.

## 5. Mock 경계
- 통제 불가한 외부 의존성은 실제 호출하지 않는다.
{{MOCK_TABLE}}

## 6. 작성 규칙 (요약)
- semantic locator(role+name) 우선, 하드 대기 금지, 작성 직후 burn-in.
- test.step 분할(언어: {{LANG}}). 인증/시작점/ mock은 픽스처로 분리.

## 7. 이전 의사결정 / 백로그
- (여기에 "왜 X는 테스트 안 하기로 했는지" 등 결정 기록)
- {{BACKLOG}}
