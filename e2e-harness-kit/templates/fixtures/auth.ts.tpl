/**
 * 인증 픽스처 — recipe: {{AUTH_RECIPE}}
 * storageState({{STORAGE_STATE}})를 생성/주입한다. 시크릿은 env로만.
 * 구체 구현은 recipes/auth/{{AUTH_RECIPE}}.md 패턴을 따른다.
 *
 * 이 파일은 보통 <name>.setup.ts 로 쓰여 setup 프로젝트에서 1회 실행되어 storageState를 저장한다.
 */
import { test as setup, expect } from '@playwright/test';

const STORAGE_STATE = '{{STORAGE_STATE}}';

setup('authenticate', async ({ page, request }) => {
  // === recipe별 구현 지점 ===
  // ui-login   : page.goto('/login') → fill(env) → submit → 로그인 확인 → context.storageState 저장
  // api-token  : request.post(token endpoint, env creds) → 토큰을 cookie/origin storage로 주입 → 저장
  // cookie-inject: context.addCookies([...]) → 저장
  //
  // 만료 신호 처리: {{EXPIRY_SIGNAL}}  (있으면 setup 재실행 트리거)

  // 예시(ui-login). 실제 selector는 generator가 라이브 검증으로 확정한다.
  // await page.goto('/login');
  // await page.getByLabel(/이메일|email/i).fill(process.env.E2E_USER_EMAIL!);
  // await page.getByLabel(/비밀번호|password/i).fill(process.env.E2E_USER_PASSWORD!);
  // await page.getByRole('button', { name: /로그인|sign in/i }).click();
  // await expect(page).toHaveURL(/\/(home|dashboard)?/);

  await page.context().storageState({ path: STORAGE_STATE });
});
