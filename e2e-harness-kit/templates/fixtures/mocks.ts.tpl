/**
 * 외부 의존성 mock — '통제 가능한 것만 테스트' 원칙.
 * 호출 위치별로 다르게 처리:
 *  - browser 호출 : Playwright route 로 고정 응답 (recipes/mock/browser-route.md)
 *  - server 호출  : E2E 전용 env로 서버가 고정 응답 반환 (recipes/mock/server-env.md)
 *
 * external_deps 는 harness.config.yaml 에서 주입됨.
 */
import { type Page } from '@playwright/test';

export async function installBrowserMocks(page: Page) {
  // 예: 브라우저에서 직접 부르는 외부 의존성 고정 응답
  // await page.route('**/maps/tiles/**', route =>
  //   route.fulfill({ status: 200, body: FIXED_TILE })
  // );
}

// server-side(SSR/BFF) 의존성은 코드 변경 없이 env 스위치로 고정 응답을 반환하도록 앱 쪽에 분기를 둔다.
// 예) if (process.env.E2E_MOCK === '1') return FIXED_RESPONSE;  (recipes/mock/server-env.md 참조)
