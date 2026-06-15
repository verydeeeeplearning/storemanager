# P1. Profile — 자동 감지

목표: 사람에게 물을 것을 최소화하기 위해 코드베이스에서 기계적으로 알아낼 수 있는 모든 것을 감지한다.
결과는 `harness.config.yaml`의 해당 필드에 *초안*으로 채운다(P2에서 사람이 확정).

## 감지 항목과 방법
1. **패키지 매니저** — lock 파일로 판별: `pnpm-lock.yaml`→pnpm, `yarn.lock`→yarn, `bun.lockb`→bun, `package-lock.json`→npm.
2. **프레임워크** — 의존성/설정으로 판별:
   - `next` 의존성 또는 `next.config.*` → `nextjs`
   - `@remix-run/*` 또는 `remix.config.*` → `remix`
   - `vite` + (`react`/`vue`/`svelte`) + SSR 흔적 없음 → `vite-spa`
   - 위 어디에도 안 맞으면 → `generic`
   - 해당하는 `recipes/framework/<framework>.md`를 이후 단계에서 참조.
3. **dev 명령 / 포트** — `package.json` scripts(`dev`/`start`)와 프레임워크 기본 포트(next=3000, vite=5173)로 `dev_command`, `base_url` 초안.
4. **기존 테스트러너/컨벤션** — `vitest`/`jest`/`@testing-library/*` 존재, 기존 `*.spec.ts`/`*.test.ts`가 있으면 명명·구조 컨벤션을 학습해 산출물에 반영.
5. **기존 Playwright** — `@playwright/test`, `playwright.config.*`, `e2e/` 디렉토리 존재 여부. 있으면 **재실행(업그레이드) 모드**로 전환(덮어쓰기 금지).
6. **라우트 인벤토리** — 프레임워크별 라우트 디렉토리를 훑어 페이지 목록 작성:
   - nextjs: `app/**/page.tsx` 또는 `pages/**/*.tsx`
   - remix: `app/routes/**`
   - vite-spa: 라우터 설정(react-router 등)에서 경로 추출(불확실하면 P2에서 확인).
7. **인증 흔적** — 쿠키명/세션/토큰 핸들러/미들웨어/`getServerSideProps` 인증 가드 등을 스캔해
   **auth 레시피 후보**를 좁힌다(`recipes/auth/*`). 예: 로그인 폼 페이지 발견 → `ui-login` 후보 상위.

## 산출
- `harness.config.yaml` 초안(자동 채움 필드 표시).
- 감지 요약(프레임워크/매니저/route 수/auth 후보/기존 하네스 유무)을 한 줄 보고.
- 불확실하거나 비어 있는 필드를 **P2 질문 목록**으로 넘긴다.
