import { SETTLEMENT_FIXTURE } from '../../web/test/settlement-fixture';
import { expect, test } from '../fixtures/seed-state';

// Browser layout/interaction evidence uses synthetic API responses; PG covers authority and persistence.
for (const width of [320, 375]) {
  for (const state of ['idle', 'working', 'unavailable']) {
    test(`직원 메뉴가 ${width}px ${state} 상태에서 조작 바에 가리지 않는다`, async ({ page, seedTo }) => {
      await page.request.post('/api/test/session', { data: {
        secret: process.env.E2E_TEST_SECRET ?? 'local-only', email: 'e2e-staff', role: 'staff',
      } });
      await seedTo(state === 'working' ? 'staff-clock-working' : 'staff-clock-idle');
      await page.setViewportSize({ width, height: 812 });
      if (state === 'unavailable') await page.route('**/api/attendance/today**', (route) => route.fulfill({ status: 503, json: {} }));
      await page.goto('/work');
      if (state === 'unavailable') await expect(page.getByRole('button', { name: '다시 확인', exact: true })).toBeVisible();
      else await expect(page.getByRole('button', { name: state === 'working' ? '퇴근 찍기' : '출근 찍기' })).toBeEnabled();
      const nav = page.getByRole('navigation', { name: '직원 메뉴' });
      for (const label of ['오늘', '근태', '더보기']) {
        const link = nav.getByRole('link', { name: label, exact: true });
        await link.click({ trial: true });
        expect(await link.evaluate((node) => {
          const r = node.getBoundingClientRect(); return node.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
        })).toBe(true);
      }
      await nav.getByRole('link', { name: '더보기', exact: true }).click();
      await expect(page).toHaveURL(/\/work\/more$/);
    });
  }
  test(`정산 카드가 ${width}px에서 허용된 긴 참조와 최대 금액을 모두 담는다`, async ({ page, seedTo }) => {
    await seedTo('onboarding:active');
    await page.setViewportSize({ width, height: 812 });
    const ref = 'R'.repeat(200); const maximum = 10 ** 13;
    await page.route('**/api/finance/settlement-*', (route) => {
      const url = new URL(route.request().url()); const store_id = url.searchParams.get('store_id');
      return route.fulfill({ json: url.pathname.endsWith('settlement-settings')
        ? { store_id, business_day_cutoff_hour: 0 }
        : { ...SETTLEMENT_FIXTURE, store_id, date_from: url.searchParams.get('date_from'), date_to: url.searchParams.get('date_to'),
          totals: [{ currency: 'KRW', expected_net_minor: maximum, deposited_minor: 0, difference_minor: maximum }],
          lines: [{ ...SETTLEMENT_FIXTURE.lines[0], source_ref: ref, gross_minor: maximum, cancel_minor: 0, fee_minor: 0,
            expected_net_minor: maximum, deposited_minor: 0, difference_minor: maximum, deposits: [], status: 'awaiting_deposit' }] } });
    });
    await page.goto('/settings/settlement');
    await page.getByRole('button', { name: '정산·입금 비교' }).click();
    const heading = page.getByRole('heading', { name: `합성 카드사 · ${ref}` });
    await expect(heading).toBeVisible();
    const card = page.locator('article').filter({ has: heading });
    await card.locator('summary').filter({ hasText: '정산서와 입금 근거' }).click();
    const metrics = await card.evaluate((node) => [node, ...node.querySelectorAll('h3,p,details')].map((element) => {
      const r = element.getBoundingClientRect(); return { width: r.width, client: element.clientWidth, scroll: element.scrollWidth };
    }));
    for (const metric of metrics) { expect(metric.width).toBeLessThanOrEqual(width); expect(metric.scroll).toBeLessThanOrEqual(metric.client + 1); }
    await expect(card).toContainText('₩10,000,000,000,000');
    await page.screenshot({ path: `tmp/p71-ux-settlement-${width}-20261013.png`, fullPage: true });
  });
}
