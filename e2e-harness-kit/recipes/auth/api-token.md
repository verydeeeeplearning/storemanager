# auth recipe: api-token

UI를 거치지 않고 인증 API로 토큰을 받아 컨텍스트에 주입. UI 로그인보다 빠르고 안정적.

## 적용 조건
- 자격증명으로 토큰/세션을 발급하는 API가 있음(P1에서 인증 핸들러 흔적 감지).

## 패턴
1. `request.post('<token endpoint>', { data: { email: env, password: env } })` → 토큰/세션 획득.
2. 토큰을 앱이 기대하는 위치에 주입:
   - 쿠키 기반: `context.addCookies([...])`
   - 토큰 기반: origin localStorage에 주입(`context.addInitScript` 또는 storageState origins).
3. `storageState` 저장.

## 주의
- 토큰 만료 시간을 확인. 만료 신호를 SSOT에 인코딩해 setup 재실행.
- 엔드포인트/페이로드 형식은 코드베이스 특정 → P2/코드 탐색으로 확정.
