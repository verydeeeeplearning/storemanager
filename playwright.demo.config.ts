import { defineConfig, devices } from '@playwright/test';

import {
  DEMO_ADMIN_DSN,
  DEMO_API_PORT,
  DEMO_APP_DSN,
  DEMO_BASE_URL,
  DEMO_WEB_PORT,
} from './e2e/demo/harness';

/**
 * 시연 시나리오 관통 E2E — 브라우저 → BFF → FastAPI → 실 Postgres.
 * 시나리오 원본: 고객사 미팅 기록 `11_시연_시나리오.md`(2026-09-15 삭제, 원문은 커밋 `4a171237`).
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
 * 선행: 로컬 Postgres(5433) `storeos_dev` 에 `scripts/seed/seed_franchise_demo.py` 적용.
 */

// 🔒 DSN 정본은 `e2e/demo/harness.ts` 다 — 리셋 setup 도 같은 값을 쓴다.
const DEV_DSN_APP = DEMO_APP_DSN;
const DEV_DSN_ADMIN = DEMO_ADMIN_DSN;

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
    /*
      🔴 **스위트가 자기 발등을 찍고 있었다.** 두 번째 실행부터 브리핑 2건이 빨개졌다 —
         제품 표면을 열면 로컬 run 생산자가 `graph_runs` 를 만들고, 스위트 종료 시
         Playwright 가 API 를 죽이면 진행 중이던 run 이 `created` 로 남는다. 그 한 줄이
         다음 실행에서 `자동 처리 중 1` 이 되어 시연 문서의 출발 상태와 어긋난다.
      🔒 그래서 **가장 앞**이다. `auth` 보다도 먼저 — 로그인 전 상태여야 한다.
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
      name: 'demo',
      testMatch: /tests\/.*\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/demo/.auth/owner.json' },
      dependencies: ['auth'],
    },
    /*
      🔴 **캡처 spec 을 어떤 프로젝트도 집지 않고 있었다** (PLAN_56 Phase 8 실측).
         `e2e/demo/capture/screens.spec.ts` 는 실재하는데 `testMatch` 가 `tests/` 만
         보므로 **실행 경로가 없었다** — 빨간 것도 초록인 것도 아니고 그냥 없었다
         (`[[red-gate-hides-defects]]`: 실행되지 않은 것은 통과가 아니다).
      🔒 **기본 실행에는 넣지 않는다.** 시연 검증을 한 번 돌릴 때마다 문서의 그림 29장이
         덮이면 놀랍다. `pnpm run e2e:demo` 는 `--project=demo` 로 좁히고, 이쪽은
         `pnpm run e2e:demo:capture` 로 따로 부른다.
    */
    {
      name: 'capture',
      testMatch: /capture\/.*\.spec\.ts/,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/demo/.auth/owner.json',
        // 🔴 **이관 때 이 한 줄이 빠졌다** (PLAN_60 P0.7, 실측 2026-08-27). 캡처는 원래
        //    `playwright.capture.config.ts` 가 `deviceScaleFactor: 2` 로 찍었는데, 실행
        //    경로만 이쪽으로 옮기고 이 설정은 따라오지 않았다. 산출물 30장이 전부 1440px
        //    폭인 것이 그 증거다 — scale 2 였다면 2880 이어야 한다.
        // 🔒 **그 손실은 어떤 센서도 못 잡는다.** 파일은 생기고 치수도 정상으로 보이며,
        //    문서에 실린 뒤 사람이 흐릿하다고 느낄 때에야 드러난다
        //    (`[[rendered-output-needs-human-eyes]]`).
        // ⚠️ 뷰포트는 여기서 정하지 않는다 — `screens.spec.ts` 가 `SHOT_WIDTH` 로
        //    소유하고 내용 높이에 맞춰 `setViewportSize` 를 반복 호출한다.
        deviceScaleFactor: 2,
      },
      dependencies: ['auth'],
    },
  ],
  webServer: [
    {
      // 🔒 `run_local_dev_api.py` 는 인증을 우회한다. 배포 이미지에 실리지 않고,
      //    `APP_ENV=prod` 면 조립 시점에 죽으며, 지정 토큰 하나만 통과한다.
      //
      // 🔴 **`--env-file .env` 는 모델 키 하나 때문에 붙인다** (PLAN_56 Phase 0).
      //    `uv run` 은 그것 없이는 `.env` 를 싣지 않아 `DEEPSEEK_API_KEY` 가 안 들어오고,
      //    키가 없으면 게이트웨이가 `_degraded_provider` 로 떨어져 **모든 모델 호출이 빈
      //    문자열**을 돌려준다 — 에이전트는 조용히 아무 말도 못 한다.
      //
      // ⚠️ 그런데 `.env` 는 키만 들고 오지 않는다. 아래 `env` 가 그 오염을 되받아친다.
      command: 'uv run --env-file .env python scripts/dev/run_local_dev_api.py',
      url: `http://127.0.0.1:${DEMO_API_PORT}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        LOCAL_DEV_API_PORT: String(DEMO_API_PORT),
        // 🔒 **DSN 을 여기서 못박는다.** `.env` 의 `DATABASE_URL`·`STOREOS_APP_DSN` 은
        //    hosted Supabase 를 가리킨다 — 그대로 두면 시연이 로컬 시드가 아니라 운영
        //    데이터베이스에 붙고, 라우트가 없어 `no unique known-good route` 로 죽는다.
        //    `uv run --env-file` 은 **기존 env 를 덮지 않으므로**(실측) 이 값이 이긴다.
        DATABASE_URL: DEV_DSN_APP,
        STOREOS_APP_DSN: DEV_DSN_APP,
        STOREOS_SERVICE_DSN: DEV_DSN_ADMIN,
        STOREOS_PHONE_HASH_PEPPER: 'local-dev-pepper-at-least-16-chars',
        // 🔴 **별칭을 쓰면 게이트웨이가 전 호출을 차단한다.** `deepseek-chat` 은 DeepSeek
        //    쪽에서 200 을 돌려주며 `deepseek-v4-flash` 로 해소되지만, allowlist 는 이름으로
        //    비교하므로 `model deepseek-chat not allowed` 가 된다 — **키 검증은 통과하는
        //    실패**다. 게다가 그 오류는 체크포인트에 얼어붙어 재시도로 안 풀린다.
        //    `test/unit/test_demo_env_contract.py` 가 이 값과 provider 기본값의 일치를 고정한다.
        DEEPSEEK_MODEL: 'deepseek-v4-flash',
        // 🔴 **근거 대조는 판정과 다른 모델이어야 한다.** 게이트웨이는 두 이름이 같으면
        //    review 슬롯을 비워 호출을 차단한다 — 그런데 `deepseek-reasoner` 는 이름만
        //    다르고 **똑같이 `deepseek-v4-flash` 로 해소되는 별칭**이라 그 `!==` 검사를
        //    통과하면서 자기가 자기를 검토한다(2026-08-19 정정, AGENTS.md §5).
        DEEPSEEK_REVIEW_MODEL: 'deepseek-v4-pro',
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
        // 🔴 **Next 개발 인디케이터가 캡처 30장 전부에 찍혀 있었다** (실측 2026-08-25).
        //    좌하단 검은 원이 제품 아바타 위에 겹쳐 앉는데, DOM 밖이라 어떤 센서도
        //    보지 못한다 — 사람이 그림을 열어야 보인다. 시연 자료에 남을 수 없다.
        STOREOS_HIDE_DEV_INDICATOR: '1',
      },
    },
  ],
});
