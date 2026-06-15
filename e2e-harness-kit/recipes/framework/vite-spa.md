# framework recipe: vite-spa

## base URL / 기동
- 기본 포트 5173(dev) / preview는 4173. dev: `vite`. CI: `vite build && vite preview`.

## 라우트 인벤토리
- 클라이언트 라우터(react-router 등) 설정에서 경로 추출. SSR 없음.

## mock 경계
- 모든 데이터가 브라우저 fetch이므로 **대부분 Playwright `route`로 처리**(recipes/mock/browser-route.md).
- 별도 API 서버가 있으면 그 경계는 서버 쪽 env mock 또는 route 인터셉트로.

## 주의
- SPA는 초기 로딩/하이드레이션 타이밍에 민감 → 조건 기반 대기 철저.
