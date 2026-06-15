# auth recipe: ui-login (기본)

가장 보편적. UI로 실제 로그인한 뒤 storageState를 저장해 이후 테스트에서 재사용한다.

## 적용 조건
- 로그인 폼 페이지가 존재(P1에서 폼/입력 필드 감지).

## 패턴 (<name>.setup.ts)
1. `page.goto('<login route>')`
2. 이메일/비밀번호 입력 — 값은 env(`E2E_USER_EMAIL`, `E2E_USER_PASSWORD`). selector는 generator가 라이브 검증으로 확정(`getByLabel` 우선).
3. 로그인 버튼 클릭(`getByRole('button', { name: /로그인|sign in/i })`).
4. 로그인 성공 신호 확인(URL 전이 또는 사용자 메뉴 가시성).
5. `await page.context().storageState({ path: STORAGE_STATE })`.

## 주의
- 2FA/캡차가 있으면 테스트 계정은 이를 우회하도록 설정(운영 정책에 따라). 불가하면 api-token/cookie-inject 검토.
- 만료 신호가 있으면 setup 재실행 트리거를 SSOT에 명시.
