import { defineConfig, devices } from '@playwright/test';

/**
 * 시연 문서용 **화면 캡처** — `docs/biz/청솔로9_미팅_20260822/21_시연_운영_가이드.docx`.
 *
 * ## 다른 설정과 무엇이 다른가
 *
 * 🔒 **자기 서버를 띄우지 않는다.** 이미 손으로 띄워 둔 `:3000`(웹) · `:8080`(백엔드)에
 *    그대로 붙는다 — 발표자가 실제로 보게 될 바로 그 화면을 찍어야 문서가 거짓말을
 *    하지 않기 때문이다. Next 16 은 같은 디렉터리에 dev 서버 두 개를 거부하므로
 *    `webServer` 를 두면 이 설정은 아예 뜨지 못한다.
 *
 * 🔴 **이 스위트는 DB 를 바꾼다.** 캡처하려면 실제로 눌러야 하고, 누르면 데이터가 남는다.
 *    찍고 나면 `13_테스트_가이드` §2 재생성 → §3 재시드로 시연 출발 상태를 되돌린다.
 *
 * ## 실행
 *
 *     npx playwright test --config=playwright.capture.config.ts
 *
 * 산출물: `docs/biz/청솔로9_미팅_20260822/21_화면캡처/*.png`
 */

const BASE_URL = 'http://localhost:3000';

export default defineConfig({
  testDir: './e2e/demo/capture',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  outputDir: 'test-results-capture',
  timeout: 120_000,
  use: {
    baseURL: BASE_URL,
    // 🔒 문서에 실릴 그림이라 넓게 잡는다. 좁으면 좌측 네비가 접히고, 그러면 발표자가
    //    보는 화면과 문서의 그림이 달라진다.
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 2,
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'capture',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } },
    },
  ],
});
