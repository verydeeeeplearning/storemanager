import { defineConfig, devices } from '@playwright/test';

import { DEMO_API_PORT, DEMO_BASE_URL, DEMO_WEB_PORT } from './e2e/demo/harness';

/**
 * 시연 **릴레이 리허설**. 원본 절차는 고객사 미팅 기록 `20_시연시나리오_전체_3역할릴레이.md` §8 이다
 * (2026-09-15 삭제, 원문은 커밋 `4a171237`).
 *
 * ## `playwright.demo.config.ts` 와 무엇이 다른가
 *
 * 데모 스위트는 **본사 구간(막 1·4)** 만 본다. 읽기 전용이고, 시연 시드를 전제하며,
 * 아무것도 바꾸지 않는다. 이 설정은 정반대다 — **점주·직원 구간(막 2·3)** 을 확인하려면
 * 원가를 넣고, 직원을 합류시키고, 근무표를 만들어야 한다. 즉 **쓰기 스위트**다.
 *
 * 🔴 **그래서 돌리고 나면 DB 가 시연 출발 상태가 아니다.** 최소한 브리핑 카드가 하나
 *    늘어난다(점주가 원가를 근거로 남기면 제품이 카드를 만든다 — 그게 확인하려는 것이다).
 *    `manager_case_events` 가 append-only 라 행만 지울 수 없으므로, 리허설 뒤에는
 *    **DB 재생성 → 재시드**가 필요하다(`docs/agents/e2e-control.md` §B 의 `storeos_dev` 재생성).
 *
 * 🔒 **그래서 `e2e/demo/tests/` 안에 두지 않았다.** 거기 두면 `pnpm run e2e:demo` 가
 *    시연 직전 점검을 돌릴 때마다 시연 데이터를 오염시킨다. 파일은 `e2e/demo/rehearsal/`
 *    에 살고, `demo` 프로젝트의 `testMatch`(`tests/…`)에 걸리지 않는다.
 *
 * ## 실행
 *
 *     pnpm run e2e:rehearsal
 *
 * 선행: `storeos_dev` 에 `seed_local_dev.py` + `seed_franchise_demo.py` 적용.
 * ⚠️ 떠 있는 `pnpm dev` 를 먼저 멈춘다 — Next 16 은 같은 디렉터리에 dev 서버 두 개를
 *    거부한다(포트가 달라도).
 */

const DEV_DSN_APP = 'postgresql://app:app@127.0.0.1:5433/storeos_dev';
const DEV_DSN_ADMIN = 'postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev';

export default defineConfig({
  testDir: './e2e/demo',
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: [['list']],
  outputDir: 'test-results-rehearsal',
  // 릴레이 한 단계가 여러 창을 오가므로 데모(60초)보다 넉넉히 준다.
  timeout: 120_000,
  use: {
    baseURL: DEMO_BASE_URL,
    trace: 'retain-on-failure',
    // 🔒 **성공해도 남긴다.** 발표자가 실제로 말하며 시연하므로, 이 스위트의 산출물은
    //    합격/불합격이 아니라 **단계별 화면**이다 — 대본에 붙이고 백업으로도 쓴다.
    screenshot: 'on',
    video: 'retain-on-failure',
  },
  projects: [
    /*
      🔴 **리허설이 리셋 없이 돌고 있었다.** 데모 스위트는 `reset` 프로젝트가 앞에
         서는데 여기는 `auth` 부터였다 — 그래서 백엔드 소스를 고친 뒤 R5 가
         *"집행 연결이 열리지 않았습니다"* 로 빨개졌다(실측 2026-08-25). 라우트의
         `executable_digest` 핀이 낡은 것인데 **화면 문구는 제품 결함처럼 생겼다.**
      🔒 두 스위트가 같은 DB(`storeos_dev`)를 쓰므로 출발 상태를 만드는 자리도 같다.
    */
    {
      name: 'reset',
      testMatch: /fixtures\/reset\.setup\.ts/,
    },
    {
      name: 'auth',
      testMatch: /fixtures\/auth\.setup\.ts/,
      dependencies: ['reset'],
    },
    {
      name: 'rehearsal',
      testMatch: /rehearsal\/.*\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/demo/.auth/owner.json' },
      dependencies: ['auth'],
    },
  ],
  webServer: [
    {
      command: 'uv run python scripts/dev/run_local_dev_api.py',
      url: `http://127.0.0.1:${DEMO_API_PORT}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        LOCAL_DEV_API_PORT: String(DEMO_API_PORT),
        DATABASE_URL: DEV_DSN_APP,
        STOREOS_SERVICE_DSN: DEV_DSN_ADMIN,
        STOREOS_PHONE_HASH_PEPPER: 'local-dev-pepper-at-least-16-chars',
      },
    },
    {
      command: 'pnpm --dir web run dev',
      url: DEMO_BASE_URL,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        PORT: String(DEMO_WEB_PORT),
        // 🔒 이 한 줄이 fixture 를 끈다.
        STOREOS_API_URL: `http://127.0.0.1:${DEMO_API_PORT}`,
        E2E_MOCK: '1',
        E2E_TEST_SECRET: 'local-only',
      },
    },
  ],
});
