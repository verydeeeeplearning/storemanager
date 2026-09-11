import { expect, test } from '@playwright/test';

import { INVITEE_ACCESS_TOKEN, RUN_TAG, seedStore } from '../harness';

// Real UI → BFF → FastAPI → PG. Test authentication does not refresh provider claims.
test('본사가 직원 역할을 같은 매장의 관리자로 변경하면 명부와 기존 직원 권한이 갱신된다', async ({ page, browser, baseURL }, testInfo) => {
  const store = seedStore();
  const name = `역할 확인 직원 ${RUN_TAG}`;
  const inviteeContext = await browser.newContext();
  const invitee = await inviteeContext.newPage();
  let membershipId: string | null = null;
  try {
    await test.step('실제 초대 수락으로 직원 소속을 만든다', async () => {
      const selected = await page.request.post('/api/stores/select', { data: { storeId: store.id } });
      expect(selected.status(), await selected.text()).toBe(200);
      await page.goto('/settings/members');
      await page.getByLabel('누구를 초대하나요 (선택)').fill(name);
      await page.getByRole('button', { name: '초대 링크 만들기' }).click();
      const link = await page.locator('input[readonly]').inputValue();
      const session = await invitee.request.post(`${baseURL}/api/test/session`, {
        data: {
          email: 'live-invitee@local.test', secret: process.env.E2E_TEST_SECRET ?? 'local-only',
          role: 'staff', accessToken: INVITEE_ACCESS_TOKEN,
        },
      });
      expect(session.ok()).toBeTruthy();
      await invitee.goto(new URL(link).pathname);
      await invitee.getByLabel('이름', { exact: true }).fill(name);
      await invitee.locator('#join-birth').fill('1996-04-11');
      await invitee.locator('#join-hire').fill(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date()));
      await invitee.getByRole('checkbox').check();
      await invitee.getByRole('button', { name: '합류하기' }).click();
      await expect(invitee).not.toHaveURL(/\/invite\//);
      const memberships = await invitee.request.get('/api/memberships');
      expect(memberships.status(), await memberships.text()).toBe(200);
    });

    await test.step('변경 전·후 역할과 같은 매장 범위를 확인하고 저장한다', async () => {
      await page.goto('/settings/members');
      const row = page.getByRole('region', { name: '구성원 명부' }).getByRole('row').filter({ hasText: name });
      await row.getByRole('button', { name: `${name} 역할 변경`, exact: true }).click();
      const confirmation = page.getByRole('alertdialog', { name: '역할 변경 확인' });
      await expect(confirmation).toBeFocused();
      await confirmation.getByLabel('새 역할').selectOption('store_manager');
      await expect(confirmation).toContainText('직원 → 매장 관리자');
      await expect(confirmation).toContainText(store.name);
      await expect(confirmation.getByRole('button', { name: '역할 변경하기' })).toBeDisabled();
      await confirmation.getByLabel('변경 이유').fill('매장 관리 담당 변경 흐름 검증');
      await page.screenshot({ path: testInfo.outputPath('member-role-confirmation-desktop.png'), fullPage: true });
      await page.setViewportSize({ width: 390, height: 844 });
      await confirmation.scrollIntoViewIfNeeded();
      await page.screenshot({ path: testInfo.outputPath('member-role-confirmation-mobile.png'), fullPage: true });
      const pending = page.waitForResponse((response) =>
        /\/api\/members\/[^/]+\/role$/.test(response.url()) && response.request().method() === 'POST');
      await confirmation.getByRole('button', { name: '역할 변경하기' }).click();
      const response = await pending;
      expect(response.status(), await response.text()).toBe(200);
      const result = await response.json() as {
        item: { id: string; role: string; store_id: string; status: string }; changed: boolean;
      };
      membershipId = result.item.id;
      expect(result.item).toMatchObject({ role: 'store_manager', store_id: store.id, status: 'active' });
      expect(result.changed).toBe(true);
      await expect(confirmation).toBeHidden();
      await expect(row).toContainText('매장 관리자');
      await expect(page.getByRole('heading', { name: '구성원 명부' })).toBeFocused();
    });

    await test.step('새로 연 명부에도 역할이 반영되고 이전 직원 세션은 거절된다', async () => {
      await page.reload();
      await expect(page.getByRole('row').filter({ hasText: name })).toContainText('매장 관리자');
      const roster = await page.request.get('/api/members');
      expect(roster.status(), await roster.text()).toBe(200);
      const body = await roster.json() as { items: { id: string; role: string; store_id: string }[] };
      expect(body.items.find((item) => item.id === membershipId)).toMatchObject({ role: 'store_manager', store_id: store.id });
      const staleSession = await invitee.request.get('/api/memberships');
      expect(staleSession.status(), await staleSession.text()).toBe(403);
    });
  } finally {
    if (membershipId) {
      // This fixture uses the shared invitee account; release its grant for later flows.
      await page.request.post(`/api/members/${membershipId}/end`, {
        headers: { origin: new URL(baseURL!).origin }, data: { reason: '역할 변경 검증 종료' },
      });
    }
    await inviteeContext.close();
  }
});
