import { expect, test } from '@playwright/test';

import { INVITEE_ACCESS_TOKEN, RUN_TAG, seedStore } from '../harness';

// Real BFF/FastAPI/PG flow. Only account authentication and store selection use helpers;
// the invitation, acceptance and membership termination are performed through the UI.
test.describe.configure({ mode: 'serial' });

test('본사가 직원을 초대하고 소속을 종료하면 기존 직원 세션도 접근하지 못한다', async ({ page, browser, baseURL }, testInfo) => {
  const store = seedStore();
  const name = `소속 확인 직원 ${RUN_TAG}`;
  const context = await browser.newContext();
  const invitee = await context.newPage();
  let link = '';

  try {
    await test.step('본사가 실제 매장에 초대 링크를 만든다', async () => {
      const selected = await page.request.post('/api/stores/select', { data: { storeId: store.id } });
      expect(selected.status(), await selected.text()).toBe(200);
      await page.goto('/settings/members');
      await page.getByLabel('누구를 초대하나요 (선택)').fill(name);
      await page.getByRole('button', { name: '초대 링크 만들기' }).click();
      const field = page.locator('input[readonly]');
      await expect(field).toBeVisible();
      link = await field.inputValue();
      expect(link).toMatch(/\/invite\/[A-Za-z0-9_-]{16,}$/);
    });

    await test.step('별도 직원 세션에서 초대를 수락한다', async () => {
      const session = await invitee.request.post(`${baseURL}/api/test/session`, {
        data: {
          email: 'live-invitee@local.test', secret: process.env.E2E_TEST_SECRET ?? 'local-only',
          role: 'staff', accessToken: INVITEE_ACCESS_TOKEN,
        },
      });
      expect(session.ok()).toBeTruthy();
      await invitee.goto(new URL(link).pathname);
      await expect(invitee.getByRole('heading', { name: '합류 정보를 확인해 주세요' })).toBeVisible();
      await invitee.getByLabel('이름', { exact: true }).fill(name);
      await invitee.locator('#join-birth').fill('1996-04-11');
      const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
      await invitee.locator('#join-hire').fill(today);
      await invitee.getByRole('checkbox').check();
      await invitee.getByRole('button', { name: '합류하기' }).click();
      await expect(invitee).not.toHaveURL(/\/invite\//);
      const current = await invitee.request.get('/api/memberships');
      expect(current.status(), await current.text()).toBe(200);
    });

    await test.step('본사가 대상을 확인하고 이유를 적어 소속을 종료한다', async () => {
      await page.goto('/settings/members');
      const roster = page.getByRole('region', { name: '구성원 명부' });
      const row = roster.getByRole('row').filter({ hasText: name });
      await expect(row).toBeVisible();
      await row.getByRole('button', { name: `${name} 소속 종료`, exact: true }).click();
      const confirmation = page.getByRole('alertdialog', { name: '소속 종료 확인' });
      await expect(confirmation).toContainText(name);
      await expect(confirmation).toContainText(store.name);
      await confirmation.getByLabel('종료 이유').fill('소속 종료 흐름 검증');
      await page.screenshot({ path: testInfo.outputPath('membership-end-confirmation.png') });
      const pending = page.waitForResponse((response) =>
        /\/api\/members\/[^/]+\/end$/.test(response.url())
        && response.request().method() === 'POST');
      await confirmation.getByRole('button', { name: '소속 종료하기' }).click();
      const response = await pending;
      expect(response.status(), await response.text()).toBe(200);
      const result = await response.json() as { item: { id: string; status: string }; changed: boolean };
      expect(result.item.status).toBe('inactive');
      expect(result.changed).toBe(true);
      await expect(confirmation).toBeHidden();
      await expect(row).toContainText('소속 종료');
      await expect(row.getByRole('button')).toHaveCount(0);
      const reread = await page.request.get('/api/members');
      expect(reread.status()).toBe(200);
      const rosterData = await reread.json() as { items: { id: string; status: string }[] };
      expect(rosterData.items.find((item) => item.id === result.item.id)?.status).toBe('inactive');
    });

    await test.step('명부를 다시 열어도 종료 상태이고 기존 직원 세션은 거절된다', async () => {
      await page.reload();
      await expect(page.getByRole('row').filter({ hasText: name })).toContainText('소속 종료');
      const stale = await invitee.request.get('/api/memberships');
      expect(stale.status(), await stale.text()).toBe(403);
    });
  } finally {
    await context.close();
  }
});
