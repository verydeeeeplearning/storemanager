# auth recipe: cookie-inject

이미 유효한 세션 쿠키를 알고 있거나 외부에서 발급받을 수 있을 때 직접 주입.

## 적용 조건
- 세션 쿠키 이름/도메인/값 획득 경로가 있음(보안 정책 확인 필수).

## 패턴
1. 쿠키 값을 env 또는 안전한 발급 절차로 확보(평문 커밋 금지).
2. `context.addCookies([{ name, value, domain, path, httpOnly, secure, sameSite }])`.
3. 보호 페이지 접근으로 세션 유효성 확인 후 `storageState` 저장.

## 주의
- 가장 fragile. 쿠키 스펙(httpOnly/secure/sameSite)이 정확해야 한다.
- 가능하면 ui-login/api-token을 우선 고려.
