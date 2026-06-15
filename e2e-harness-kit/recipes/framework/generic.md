# framework recipe: generic (fallback / Remix 등 기타)

알려진 프레임워크에 정확히 매칭되지 않을 때. (Remix, SvelteKit, Astro, 순수 SSR/정적 등)

## 접근
- base URL/기동 명령은 P1 감지 + P2 확인으로 확정.
- 라우트 인벤토리는 라우터/디렉토리 관례를 휴리스틱으로 추출하되 불확실하면 P2에서 사람에게 확인.
- mock 경계: 호출이 브라우저면 route, 서버면 env 분기 — 위치를 의존성별로 판별.
- 인증: ui-login을 기본 후보로, 안 맞으면 api-token/cookie-inject.

## 원칙
프레임워크별 특수성보다 **호출 위치(browser/server)와 사용자 관점 흐름**을 기준으로 일반화한다.
