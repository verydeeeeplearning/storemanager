import { expect, test } from '../fixtures/seed-state';

/**
 * `E5f` 계정 (`docs/specs/SPEC_화면_배선.md` §7.10 · 스토리보드 `E5f`).
 *
 * 🔒 설계의 액션 3종(역할 전환 · 회원 탈퇴 · 명의자 권한)은 **전부 만들 수 없다** —
 *    앞의 둘은 백엔드가 없고 셋째는 [D10] 으로 소멸했다. 실패하는 버튼은 없는 버튼보다
 *    나쁘므로 그리지 않고, **없다는 사실**을 말한다.
 */

test('설정 허브에서 계정으로 갈 수 있다 [E5f]', async ({ page, seedTo }) => {
  // 만들어 놓고 링크가 없으면 URL 을 아는 사람만 도달한다 — `/work` 에서 겪은 일이다.
  await seedTo('staff-account');
  await page.goto('/settings');

  await page.getByRole('link', { name: /계정/ }).first().click();
  await expect(page).toHaveURL(/\/settings\/account/);
});

test('내 역할과 소속 매장이 보인다 [E5f]', async ({ page, seedTo }) => {
  await seedTo('staff-account');
  await page.goto('/settings/account');

  await expect(page.getByRole('heading', { name: '내 계정' })).toBeVisible();
  await expect(page.getByRole('heading', { name: '소속 매장' })).toBeVisible();
});

test('🔒 없는 능력을 버튼으로 그리지 않는다 [E5f]', async ({ page, seedTo }) => {
  await seedTo('staff-account');
  await page.goto('/settings/account');

  // 역할 전환 — `list_memberships` 가 다른 역할을 구조적으로 돌려주지 못한다.
  await expect(page.getByRole('button', { name: /역할.*전환|전환하기/ })).toHaveCount(0);
  // 회원 탈퇴 — `DELETE /v1/me` 가 없다.
  await expect(page.getByRole('button', { name: /탈퇴/ })).toHaveCount(0);
});

test('🔒 대신 왜 없는지 말한다 [E5f]', async ({ page, seedTo }) => {
  await seedTo('staff-account');
  await page.goto('/settings/account');

  await expect(page.getByText(/다른 역할로 전환하는 기능은 아직 없습니다/)).toBeVisible();
  await expect(page.getByText(/회원 탈퇴는 아직 앱에서 처리할 수 없습니다/)).toBeVisible();
});

test('🔒 [D10] 이 지운 명의자 개념을 되살리지 않는다 [E5f]', async ({ page, seedTo }) => {
  await seedTo('staff-account');
  await page.goto('/settings/account');

  // ⚠️ `main` 을 겨눴다가 한 번 헛짚었다 — `AppShell` 은 `<main>` 을 쓰지 않는다
  //    (`pos-shell` > `pos-main` > `pos-content`). 0개짜리 셀렉터에 건 부정 단언은
  //    통과가 아니라 **타임아웃**이라 다행히 드러났다.
  await expect(page.locator('.pos-content')).not.toContainText(/명의/);
});

test('로그아웃이 있고 POST 로 나간다 [E5f]', async ({ page, seedTo }) => {
  // 🔒 GET 링크면 남의 사이트 이미지 태그 하나로 로그아웃당한다.
  await seedTo('staff-account');
  await page.goto('/settings/account');

  const form = page.locator('form[action="/auth/signout"]');
  await expect(form).toHaveAttribute('method', 'post');
  await form.getByRole('button', { name: '로그아웃' }).click();
  await expect(page).toHaveURL(/\/login/);
});

test('🔒 배정이 없으면 "불러오지 못함" 과 다르게 말한다 [E5f]', async ({ page, seedTo }) => {
  // 403(배정 없음)과 장애를 같게 그리면 사용자가 오지 않을 결과를 기다린다.
  await seedTo('staff-account-unassigned');
  await page.goto('/settings/account');

  await expect(page.getByText(/아직 매장에 배정되지 않았습니다/)).toBeVisible();
});
