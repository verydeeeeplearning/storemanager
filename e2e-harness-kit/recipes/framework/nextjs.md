# framework recipe: nextjs

## base URL / 기동
- 기본 포트 3000. dev: `next dev`. CI에선 `next build && next start` 후 테스트하거나 dev로 webServer 기동.

## 라우트 인벤토리
- App Router: `app/**/page.tsx`. Pages Router: `pages/**/*.tsx`. 동적 세그먼트(`[id]`)는 대표 케이스로.

## server-side mock 경계
- SSR/Route Handler/`getServerSideProps`에서 부르는 외부 의존성은 **서버에서** 고정 응답해야 한다(브라우저 route로는 안 잡힘).
- 권장: `process.env.E2E_MOCK === '1'`일 때 서버 코드가 고정 응답을 반환하도록 분기(앱에 작은 훅 추가). recipes/mock/server-env.md 참조.
- 브라우저에서 직접 부르는 클라이언트 fetch는 Playwright `route`로 처리.

## 주의
- 미들웨어 인증 가드가 있으면 storageState가 이를 통과하는지 확인.
