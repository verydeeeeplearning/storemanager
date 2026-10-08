import { defineConfig, devices } from '@playwright/test';

import {
  LIVE_ADMIN_DSN,
  LIVE_API_PORT,
  LIVE_BASE_URL,
  LIVE_WEB_PORT,
  LIVE_WORKER_PORT,
} from './e2e/live/harness';

/**
 * 실 백엔드 관통 E2E — 브라우저 → BFF → FastAPI → 실 Postgres (PLAN_53 Phase 7).
 *
 * ## `playwright.config.ts` 와 왜 분리했나
 *
 * 기본 스위트(90건)는 `E2E_MOCK=1` + 갈래 쿠키로 **fixture** 를 검증한다. 이 설정은 정반대로
 * fixture 를 **끄고** 실 백엔드를 세운다. 둘의 `webServer` 가 서로 다른 env 를 요구하므로
 * 한 파일에 섞으면 기본 스위트가 매번 불필요한 uvicorn 을 띄우거나, 더 나쁘게는 두 스위트가
 * 같은 서버를 공유해 **어느 쪽을 검증했는지 모르게** 된다.
 *
 * ## 🔒 초록이 거짓말하지 못하게 하는 세 가지
 *
 * 1. **`reuseExistingServer: false`** — 손으로 띄워 둔 `pnpm dev`(fixture 켜짐)를 절대
 *    재사용하지 않는다. 재사용하면 이 스위트는 통과하면서 아무것도 검증하지 않는다.
 * 2. **포트 분리(3100·8100)** — 3000/8080 을 피해 그 사고를 구조적으로 막는다.
 *    ⚠️ 동시 실행이 되는 것은 **아니다** — Next 16 은 같은 디렉터리에 dev 서버 두 개를
 *    거부하므로 기존 `pnpm dev` 를 먼저 멈춰야 한다(실측). `harness.ts` 참조.
 * 3. **양성 대조** — 첫 spec 이 fixture 전용 매장(`연남점`)의 **부재**와 시드 매장의
 *    **존재**를 함께 확인한다. `harness.ts` 의 `NEVER_REAL`·`SEEDED_STORE` 참조.
 *
 * 🔬 **뮤테이션으로 확인했다**(2026-08-20): `STOREOS_API_URL` 을 죽은 포트로 돌리면
 *    첫 대조 spec 에서 즉시 빨개진다. 이 스위트의 초록은 실 백엔드에 대한 진술이 맞다.
 *
 * ## 🔴 이 스위트는 CI 에서 돌지 않는다 (사용자 결정, 2026-08-20)
 *
 * 그래서 **조용히 썩을 수 있다.** 완화책으로 상시 도는 pytest 센서가 이 하네스가 의존하는
 * *사실* 을 고정한다 — `test/unit/test_live_e2e_harness_contract.py`. 그 센서는 문구가
 * 아니라 배선(토큰 일치·포트·스크립트 존재)을 검사한다.
 *
 * ## 실행
 *
 *     pnpm run e2e:live
 *
 * 선행 조건: 로컬 Postgres(5433)에 `storeos_dev` 가 마이그레이션·시드된 상태.
 * `AGENTS.md` §E 참조.
 */

/**
 * 🔴 **라이브 스위트는 자기 DB 를 쓴다** (PLAN_54 C4 Phase 2, 실측 2026-08-22).
 *
 * 예전에는 `storeos_dev` 였다. 그런데 이 스위트의 리셋은 `billing_subscriptions` 와 F05
 * 관찰 근거를 **테넌트 단위로** 지운다 — 매장 단위로 좁힐 수 없다(구독은 테넌트 것이고
 * 스위트 01 이 "미결제" 를 전제한다). 같은 DB 에 데모 시드가 있으면 그것을 파괴한다.
 * 실제로 **두 번** 파괴했다. `reset_live_e2e.guard_foreign_stores` 가 이제 그것을 막고,
 * 이 두 줄이 막힌 뒤에 갈 곳을 준다.
 */
const DEV_DSN_APP = process.env.STOREOS_LIVE_APP_DSN
  ?? 'postgresql://app:app@127.0.0.1:5433/storeos_live';
const DEV_DSN_ADMIN = LIVE_ADMIN_DSN;

export default defineConfig({
  testDir: './e2e/live',
  // 🔒 결제 상태는 **테넌트 단위이고 한 번 ACTIVE 면 계속 ACTIVE** 다
  //    (`billing_subscriptions` 의 `UNIQUE (tenant_id)`). 병렬로 돌리면 "미결제라 잠긴다"를
  //    보는 테스트와 결제를 켜는 테스트가 같은 행을 두고 경합한다 — 순서가 곧 정답이므로
  //    직렬이 타협이 아니라 **요구사항**이다.
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  // 재시도 0 — 실 DB 상태를 바꾸는 스위트라 재시도가 상태를 두 번 밟는다.
  retries: 0,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report-live', open: 'never' }]],
  outputDir: 'test-results-live',
  timeout: 60_000,
  use: {
    baseURL: LIVE_BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    {
      // 실 DB 를 이 실행의 출발 상태로 되돌린다. 🔒 **뒤가 아니라 앞에서** 지운다.
      name: 'reset',
      testMatch: /fixtures\/reset\.setup\.ts/,
    },
    {
      name: 'auth',
      testMatch: /fixtures\/auth\.setup\.ts/,
      dependencies: ['reset'],
    },
    {
      name: 'live',
      testMatch: /tests\/.*\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/live/.auth/owner.json' },
      dependencies: ['auth'],
    },
  ],
  webServer: [
    {
      // 실 FastAPI. 🔒 토큰 하나만 통과하고 `APP_ENV=prod` 면 조립 자체가 죽는다
      //    (`scripts/dev/run_local_dev_api.py` docstring 의 3겹 가드).
      command: 'uv run python scripts/dev/run_local_dev_api.py',
      url: `http://127.0.0.1:${LIVE_API_PORT}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        LOCAL_DEV_API_PORT: String(LIVE_API_PORT),
        DATABASE_URL: DEV_DSN_APP,
        STOREOS_SERVICE_DSN: DEV_DSN_ADMIN,
        STOREOS_PHONE_HASH_PEPPER: 'local-dev-pepper-at-least-16-chars',
      },
    },
    {
      // 로컬 worker. 🔴 `/tick` 은 api 앱에 없고 worker 앱이 소유한다(PLAN_62 D62-04). api 포트로
      //    쏘면 404 다(PLAN_70 D-56). 배포와 같은 `worker_main.app` 을 띄우며, 루프백에만 묶이고
      //    `APP_ENV=prod`·로컬 개발 DB 밖이면 기동을 거부하고 `/tick` 은 고정 토큰 하나만 통과한다
      //    (`scripts/dev/run_local_dev_worker.py` docstring 의 5겹 가드).
      // ⚠️ 상태 DB 만 넘긴다. `build_tick_runtime` 은 서비스 DSN 도 전화 해시 pepper 도 읽지 않는다.
      //    권한이 넓은 DSN 을 이 프로세스에 줄 이유가 없다.
      // ⚠️ `...live` 를 펼치는 설정(hq·data-return 등)도 이 서버를 함께 띄운다. `/tick` 을 부르지
      //    않는 스위트에서는 대기만 하는 프로세스다.
      command: 'uv run python scripts/dev/run_local_dev_worker.py',
      url: `http://127.0.0.1:${LIVE_WORKER_PORT}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        LOCAL_DEV_WORKER_PORT: String(LIVE_WORKER_PORT),
        DATABASE_URL: DEV_DSN_APP,
      },
    },
    {
      // ⚠️ 포트는 **인자가 아니라 env 로** 넘긴다(실측 2026-08-20). 두 형태가 다 실패했다:
      //    `pnpm --dir web exec next dev --port …` → `Command "next" not found`
      //    `pnpm --dir web run dev -- --port …`    → `--` 가 그대로 전달돼 디렉터리로 해석됨
      //    `next dev` 는 `PORT` 를 읽으므로 전달 규칙에 의존하지 않는 이 형태가 안전하다.
      command: 'pnpm --dir web run dev',
      url: LIVE_BASE_URL,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        PORT: String(LIVE_WEB_PORT),
        // 🔒 이 한 줄이 fixture 를 끈다. `shouldServeFixture` 는 `STOREOS_API_URL` 이
        //    있으면 갈래 쿠키가 있어도 fixture 를 내보내지 않는다(PLAN_53 Phase 3).
        STOREOS_API_URL: `http://127.0.0.1:${LIVE_API_PORT}`,
        // 테스트 세션 발급(`/api/test/session`)만 열려면 여전히 필요하다.
        E2E_MOCK: '1',
        E2E_TEST_SECRET: 'local-only',
        // 모의 결제 버튼. 없으면 결제를 켤 방법이 없어 `commit` 까지 갈 수 없다.
        NEXT_PUBLIC_MOCK_BILLING: '1',
      },
    },
  ],
});
