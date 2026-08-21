import { defineConfig, devices } from '@playwright/test';

import { DEMO_API_PORT, DEMO_BASE_URL, DEMO_WEB_PORT } from './e2e/demo/harness';

/**
 * 시연 시나리오 관통 E2E — 브라우저 → BFF → FastAPI → 실 Postgres.
 * 정본 시나리오: `docs/biz/청솔로9_미팅_20260822/11_시연_시나리오.md`
 *
 * ## 왜 설정이 세 개인가
 *
 * | 설정 | 무엇을 검증하나 | 데이터 |
 * |---|---|---|
 * | `playwright.config.ts` | 화면의 분기·문구 | fixture (`E2E_MOCK=1` + 갈래 쿠키) |
 * | `playwright.live.config.ts` | **매장 등록 flow** 관통 | 자기가 만들고 시작할 때 지운다 |
 * | `playwright.demo.config.ts` (이 파일) | **시연 시나리오** 관통 | 시연 시드를 **전제한다** |
 *
 * 🔒 **이 스위트는 리셋하지 않는다.** `e2e/live/` 는 자기 흔적을 앞에서 지우지만, 여기는
 *    시연용 시드가 이미 있는 상태 위에서 *대표에게 무엇이 보이는가* 를 본다. 지우면
 *    검증 대상이 사라진다. 대신 `00-preflight` 가 전제를 **실패로** 만든다 — 데이터가
 *    없으면 "0건 통과" 가 아니라 다음 단계를 지목하며 빨개진다.
 *
 * ## 🔒 초록이 거짓말하지 못하게 하는 세 가지
 *
 * 1. **`reuseExistingServer: false`** — 손으로 띄운 `pnpm dev`(fixture 켜짐)를 재사용하면
 *    이 스위트는 통과하면서 아무것도 검증하지 않는다.
 * 2. **포트 분리(3200·8200)** — 3000/8080 과 라이브(3100/8100) 양쪽을 피한다.
 *    ⚠️ 동시 실행이 되는 건 **아니다**. Next 16 은 같은 디렉터리에 dev 서버 두 개를
 *    거부하므로 기존 `pnpm dev` 를 먼저 멈춰야 한다.
 * 3. **양성 대조** — `00-preflight` 가 fixture 전용 문구의 **부재**와 시드 데이터의
 *    **존재**를 함께 확인한다. 부재만 보면 빈 화면도 통과한다.
 *
 * ## 🔴 CI 에서 돌지 않는다
 *
 * 시연 데이터에 의존하기 때문이다. **시연 직전에 손으로 한 번 돌린다.**
 * 하네스가 의존하는 *사실*(토큰 일치·스크립트 존재·localhost)은 상시 도는
 * `test/unit/test_live_e2e_harness_contract.py` 가 라이브 스위트와 함께 고정한다.
 *
 * ## 실행
 *
 *     pnpm run e2e:demo
 *
 * 선행: 로컬 Postgres(5433) `storeos_dev` 에 `scripts/seed_cheongsolro9_demo.py` 적용.
 */

const DEV_DSN_APP = 'postgresql://app:app@127.0.0.1:5433/storeos_dev';
const DEV_DSN_ADMIN = 'postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev';

export default defineConfig({
  testDir: './e2e/demo',
  // 🔒 읽기 전용 스위트라 병렬이 안전하지만, 시연 시나리오는 **순서가 곧 이야기**다.
  //    실패했을 때 어느 단계에서 무너졌는지가 바로 읽히도록 직렬로 둔다.
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: 0,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report-demo', open: 'never' }]],
  outputDir: 'test-results-demo',
  timeout: 60_000,
  use: {
    baseURL: DEMO_BASE_URL,
    trace: 'retain-on-failure',
    // 🔒 시연 리허설을 겸하므로 **성공해도** 스크린샷을 남긴다 — 당일 백업 자료가 된다.
    screenshot: 'on',
    video: 'retain-on-failure',
  },
  projects: [
    {
      name: 'auth',
      testMatch: /fixtures\/auth\.setup\.ts/,
    },
    {
      name: 'demo',
      testMatch: /tests\/.*\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/demo/.auth/owner.json' },
      dependencies: ['auth'],
    },
  ],
  webServer: [
    {
      // 🔒 `run_local_dev_api.py` 는 인증을 우회한다. 배포 이미지에 실리지 않고,
      //    `APP_ENV=prod` 면 조립 시점에 죽으며, 지정 토큰 하나만 통과한다.
      command: 'uv run python scripts/run_local_dev_api.py',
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
      // ⚠️ 포트는 인자가 아니라 **env 로** 넘긴다 — `pnpm --dir web run dev -- --port` 는
      //    `--` 가 그대로 전달돼 디렉터리로 해석된다(라이브 설정에서 실측).
      command: 'pnpm --dir web run dev',
      url: DEMO_BASE_URL,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        PORT: String(DEMO_WEB_PORT),
        // 🔒 이 한 줄이 fixture 를 끈다 — `shouldServeFixture` 는 `STOREOS_API_URL` 이
        //    있으면 갈래 쿠키가 있어도 fixture 를 내보내지 않는다.
        STOREOS_API_URL: `http://127.0.0.1:${DEMO_API_PORT}`,
        // 테스트 세션 발급(`/api/test/session`)만 열려면 여전히 필요하다.
        E2E_MOCK: '1',
        E2E_TEST_SECRET: 'local-only',
      },
    },
  ],
});
