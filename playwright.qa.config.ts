import { defineConfig, devices } from '@playwright/test';

import {
  BLOCKED_ENV,
  QA_API_PORT,
  QA_API_URL,
  QA_BASE_URL,
  QA_DSN_ADMIN,
  QA_DSN_APP,
  QA_LLM_ENV,
  QA_LLM_STUB_PORT,
  QA_WEB_PORT,
} from './e2e/qa/harness';

/**
 * QA 라운드 설정 — 프론트·백엔드·에이전트 3층을 project 로 가른다.
 *
 * 기존 세 설정(`playwright.config.ts` fixture · `.live` 실백엔드 · `.demo` 데모)을 건드리지
 * 않는다. 그것들은 각자의 센서이고, 이 파일은 그 위에 얹는 QA 표면이다.
 *
 * 실행 (지금 존재하는 것만 적는다 — 없는 명령을 적으면 그것이 계획이 아니라 사실처럼 읽힌다):
 *   npx playwright test --config=playwright.qa.config.ts --project=api
 *   npx playwright test --config=playwright.qa.config.ts --project=frontend
 *   npx playwright test --config=playwright.qa.config.ts --project=a11y
 *
 * 🔒 **`agent-live` 는 기본 project 목록에 없다.** `QA_AGENT_LIVE=1` 일 때만 목록에 나타난다.
 *    목록에 두면 project 인자 없는 `npx playwright test` 한 번에 승인도 비용 보고도 없이
 *    실행된다. 아래 `agentLiveProjects` 를 본다.
 */

const AGENT_LIVE_ENABLED = process.env.QA_AGENT_LIVE === '1';

const agentLiveProjects = AGENT_LIVE_ENABLED
  ? [
      {
        name: 'agent-live',
        testMatch: /agent\/.*\.live\.spec\.ts/,
        use: { ...devices['Desktop Chrome'], storageState: 'e2e/qa/.auth/owner.json' },
        dependencies: ['setup'],
        // 레이트리밋 때문에 낮춘다. 429 백오프 횟수는 리포트에 남긴다.
        // 타임아웃이 긴 이유: 실 모델 호출은 초 단위이고 툴 루프는 그것을 여러 번 한다.
        timeout: 180_000,
      },
    ]
  : [];

export default defineConfig({
  testDir: './e2e/qa',
  /*
   * 실행마다 실행 id 를 발급한다. 부분 실행(`-g`)·뮤테이션 실행이 산출물 디렉터리의
   * 파일 몇 개만 덮어도, 합산기가 **섞였다는 것을 알 수 있게** 하는 유일한 표식이다.
   * 시각으로는 구별되지 않는다(실측: 뮤테이션 실행이 실측 직후라 전체 폭 5.5분).
   */
  globalSetup: './e2e/qa/global-setup.ts',
  fullyParallel: false,
  // 🔒 재시도로 불안정을 통과로 바꾸지 않는다. CI 분기에서도 올리지 않는다.
  //    Live 의 흔들림은 재시도가 아니라 3회 실행 통과율로 다룬다.
  retries: 0,
  forbidOnly: !!process.env.CI,
  workers: process.env.CI ? 1 : undefined,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report-qa', open: 'never' }]],
  outputDir: 'test-results-qa',
  timeout: 45_000,
  use: {
    baseURL: QA_BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    // 날짜·상대시간·통화 표시를 단언하는 시나리오가 있으므로 고정한다.
    locale: 'ko-KR',
    timezoneId: 'Asia/Seoul',
  },
  projects: [
    {
      // 🔒 **앞에서** 출발 상태를 만든다. 크래시한 실행은 뒤처리를 하지 않으므로, 뒤에서
      //    치우면 다음 실행의 초록이 운에 대한 진술이 된다.
      name: 'setup',
      testMatch: /fixtures\/.*\.setup\.ts/,
    },
    {
      name: 'api',
      testMatch: /api\/.*\.spec\.ts/,
      dependencies: ['setup'],
      // 브라우저가 필요 없다 — `request` 픽스처만 쓴다.
      use: { baseURL: QA_API_URL },
    },
    {
      name: 'frontend',
      testMatch: /frontend\/.*\.spec\.ts/,
      dependencies: ['setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/qa/.auth/owner.json' },
      /*
       * dev 서버는 라우트를 **처음 열 때 컴파일한다.** 46장을 한 번씩 여는 스위트는
       * 그 첫 컴파일 비용을 전부 낸다 — 45초 기본값으로는 앞쪽 몇 장이 타임아웃으로
       * 죽고, 그 실패가 제품 결함처럼 보인다.
       */
      timeout: 90_000,
    },
    {
      name: 'a11y',
      testMatch: /a11y\/.*\.spec\.ts/,
      dependencies: ['setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/qa/.auth/owner.json' },
      // axe 주입 + 규칙 실행이 화면당 1~3초 더 든다. 첫 컴파일까지 겹치면 45초로는 모자란다.
      timeout: 90_000,
    },
    /**
     * 🔴 **`visual` · `agent-mock` · `agent-replay` 는 여기 없다 —
     *    아직 spec 이 0개이기 때문이다.**
     *
     * spec 이 없는 project 를 선언해 두면 그 project 는 **초록을 보고한다**: 의존성
     * (`setup`)만 실행되고 `exit 0 · "2 passed"` 가 나온다(실측 2026-08-24 — 그때
     * `frontend`·`a11y` 등 5개가 그 상태였다). 즉 `--project=<이름>` 이 테스트 0건인
     * 채로 통과처럼 보이고, 그것을 "그 층 통과" 로 읽는 것은 자연스럽다.
     *
     * 없는 것을 선언하지 않는다. 지금 그 이름을 부르면 Playwright 가
     * **"project not found"** 로 크게 죽는다 — 조용한 초록보다 낫다.
     *
     * 첫 spec 과 **같은 커밋에서** 이 목록에 돌아온다. 그 짝은
     * `test/unit/test_live_e2e_harness_contract.py::test_every_declared_qa_project_owns_at_least_one_spec`
     * 가 강제한다. 그 센서는 **상시 도는 pytest 쪽**에 있다 — 자기가 설명하는 스위트
     * 안에 두면 그 스위트가 안 돌 때 함께 침묵한다.
     */
    ...agentLiveProjects,
  ],
  webServer: [
    {
      // LLM 프로바이더 스텁. 🔒 **모든 project 에서 뜬다** — 어떤 project 도 실수로 실
      //    프로바이더를 부르지 못하게 하려면 배선이 항상 스텁을 향해야 한다.
      command: 'node e2e/qa/llm-stub.mjs',
      url: `http://127.0.0.1:${QA_LLM_STUB_PORT}/__control/state`,
      reuseExistingServer: false,
      timeout: 30_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        QA_LLM_STUB_PORT: String(QA_LLM_STUB_PORT),
        // 상한을 코드로 강제한다(사용자 결정 2026-08-24: 40회 / 3 USD).
        QA_MAX_REAL_CALLS: process.env.QA_MAX_REAL_CALLS ?? '40',
        QA_MAX_REAL_USD: process.env.QA_MAX_REAL_USD ?? '3',
        // RECORD 는 여기서만 전달된다. 제어 표면으로는 켤 수 없다.
        ...(process.env.RECORD === '1' ? { RECORD: '1' } : {}),
      },
    },
    {
      command: 'uv run python scripts/dev/run_local_dev_api.py',
      url: `${QA_API_URL}/healthz`,
      // 🔒 손으로 띄워 둔 서버를 채택하지 않는다. 재사용 경로는 아래 env 를 통째로
      //    건너뛰므로, 그 서버가 루트 `.env`(hosted DSN)를 들고 있으면 그대로 이긴다.
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        LOCAL_DEV_API_PORT: String(QA_API_PORT),
        DATABASE_URL: QA_DSN_APP,
        STOREOS_SERVICE_DSN: QA_DSN_ADMIN,
        STOREOS_PHONE_HASH_PEPPER: 'qa-only-pepper-at-least-16-chars',
        ...QA_LLM_ENV,
        ...BLOCKED_ENV,
      },
    },
    {
      command: 'pnpm --dir web run dev',
      url: QA_BASE_URL,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        // ⚠️ 포트는 인자가 아니라 env 로 넘긴다 — `--port` 두 형태가 다 실패한 실측이 있다.
        PORT: String(QA_WEB_PORT),
        // 실 백엔드를 태운다. 이 한 줄이 fixture 를 끈다(`shouldServeFixture`).
        STOREOS_API_URL: QA_API_URL,
        // 테스트 세션 발급(`/api/test/session`)만 열려면 여전히 필요하다.
        E2E_MOCK: '1',
        E2E_TEST_SECRET: 'qa-local-only',
        NEXT_PUBLIC_MOCK_BILLING: '1',
        ...BLOCKED_ENV,
      },
    },
  ],
});
