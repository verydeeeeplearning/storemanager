/**
 * 외부 의존성 mock — '통제 가능한 것만 테스트' 원칙. (SPEC §13 drivers)
 *
 * 내 가게 매니저의 외부 의존성(기업마당·기상청·소진공·법제처·매직링크 이메일)은 전부 **server-side**
 * (Next.js SSR/Route Handler)에서 호출된다 → Playwright route로는 못 잡는다.
 * 따라서 서버가 E2E_MOCK=1 일 때 고정 응답을 반환하도록 앱에 작은 훅을 둔다(recipes/mock/server-env.md).
 *
 * 이 파일은 (드물게) 브라우저에서 직접 호출하는 의존성이 생길 때를 위한 자리.
 */
import { type Page } from '@playwright/test';

/** 브라우저에서 직접 호출하는 외부 의존성이 있으면 여기서 route로 고정 응답. */
export async function installBrowserMocks(_page: Page) {
  // 현재 Phase 1 의존성은 모두 server-side → 여기서 처리할 항목 없음.
  // 예) await page.route('**/maps/tiles/**', r => r.fulfill({ status: 200, body: FIXED }));
}

/**
 * server-side mock 켜는 법(참고): CI/로컬 E2E 실행 시 앱 프로세스에 E2E_MOCK=1 주입.
 * 앱 측 권장 구현 위치 — 외부 클라이언트 래퍼 한 곳:
 *   if (process.env.E2E_MOCK === '1') return FIXED_RESPONSE;
 * 고정 응답은 분기 내부에 한정해 프로덕션 경로에 영향 없게 한다.
 */
export const E2E_MOCK_DEPENDENCIES = [
  'grant-bizinfo-api',
  'weather-kma',
  'region-semas',
  'law-moleg',
  'magiclink-email',
] as const;
