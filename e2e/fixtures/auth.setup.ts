/**
 * 인증 픽스처 — recipe: api-token (매직링크 우회)
 * 테스트 전용 세션 endpoint(/api/test/session)로 Supabase 세션을 발급받아
 * storageState(e2e/.auth/user.json)에 저장한다. 시크릿은 env로만.
 *
 * endpoint는 E2E_MOCK=1인 비-production 서버에서만 열리며, 상세 계약은 e2e/SSOT.md §3을 따른다.
 */
import { test as setup, expect } from '@playwright/test';
import { mkdirSync } from 'node:fs';

const STORAGE_STATE = 'e2e/.auth/user.json';
const SESSION_ENDPOINT = process.env.E2E_SESSION_ENDPOINT ?? '/api/test/session';

setup('authenticate', async ({ page, baseURL }) => {
  const email = process.env.E2E_USER_EMAIL;
  const secret = process.env.E2E_TEST_SECRET;
  if (!email || !secret) {
    throw new Error(
      'auth.setup: E2E_USER_EMAIL / E2E_TEST_SECRET env가 필요합니다. (시크릿은 커밋 금지)',
    );
  }

  // 1) 테스트 전용 세션 발급 (매직링크 이메일 왕복을 건너뜀). prod에서는 비활성이어야 함.
  const res = await page.context().request.post(`${baseURL}${SESSION_ENDPOINT}`, {
    data: { email, secret },
  });
  expect(res.ok(), `세션 발급 실패: ${res.status()} — /api/test/session 구현/가드 확인`).toBeTruthy();

  // 2) 발급된 세션 쿠키가 브라우저 컨텍스트에 적용됐는지 확인 후 보호 페이지 접근.
  //    (api-token 응답이 Set-Cookie면 request.post가 컨텍스트에 반영. 토큰 본문이면 아래 주입 분기 사용.)
  // const { access_token } = await res.json();
  // await page.context().addCookies([{ name: 'sb-access-token', value: access_token, url: baseURL! }]);

  await page.goto('/');
  // 로그인 성공 신호 — 실제 selector는 generator가 라이브 검증으로 확정.
  // await expect(page.getByRole('navigation')).toBeVisible();

  mkdirSync('e2e/.auth', { recursive: true });
  await page.context().storageState({ path: STORAGE_STATE });
});
