# mock: server-env

서버(SSR/BFF/Route Handler)에서 호출하는 외부 의존성은 브라우저 route로 못 잡는다.
E2E 전용 환경변수로 서버가 고정 응답을 반환하도록 분기한다.

## 패턴 (앱 코드에 작은 훅)
```ts
if (process.env.E2E_MOCK === '1') {
  return FIXED_RESPONSE;   // 외부 호출 대신 고정 응답
}
// ...실제 외부 호출
```
- CI/로컬 E2E 실행 시 `E2E_MOCK=1`을 주입.
- 고정 응답은 프로덕션 경로에 영향 없도록 분기 내부에 한정.

## 적용
- location: server 인 의존성 전부.

## 주의
- 앱 코드 수정이 필요하므로, 최소 침습으로 한 곳에 모은다(예: 외부 클라이언트 래퍼).
