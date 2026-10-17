import { SETTLEMENT_FIXTURE } from '../../web/test/settlement-fixture';
import { expect, test } from '../fixtures/seed-state';

// API 응답은 합성 대역입니다. 실제 권한·원장·파기는 별도 PG 시험이 검증합니다.
test('정산의 부분 입금·참조 기록·마감 설정을 확인한다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  let cutoff = 0;
  let posted: Record<string, unknown> | null = null;
  await page.route('**/api/finance/settlement-*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const storeId = url.searchParams.get('store_id');
    if (url.pathname.endsWith('settlement-settings')) {
      if (request.method() === 'PATCH') cutoff = request.postDataJSON().business_day_cutoff_hour;
      await route.fulfill({ json: { store_id: storeId ?? request.postDataJSON().store_id, business_day_cutoff_hour: cutoff } });
    } else if (request.method() === 'POST') {
      posted = request.postDataJSON();
      await route.fulfill({ status: 201, json: { entry_id: 'synthetic-entry' } });
    } else {
      await route.fulfill({ json: { ...SETTLEMENT_FIXTURE, store_id: storeId,
        date_from: url.searchParams.get('date_from'), date_to: url.searchParams.get('date_to') } });
    }
  });
  await page.goto('/settings/settlement');
  await expect(page.getByLabel('새 영업일 시작 시각')).toBeEnabled();
  await page.getByLabel('새 영업일 시작 시각').selectOption('5');
  await page.getByRole('button', { name: '마감 시각 저장' }).click();
  await expect(page.getByRole('status')).toContainText('과거 정산 내역은 바뀌지 않습니다');
  await page.getByRole('button', { name: '정산·입금 비교' }).click();
  await expect(page.getByText('일부 입금', { exact: true })).toBeVisible();
  await expect(page.getByText('정산 완료', { exact: true })).toHaveCount(0);
  const deposit = page.locator('fieldset').filter({ has: page.locator('legend', { hasText: '확인한 은행 입금' }) });
  await deposit.getByLabel('원천 이름').fill('합성 은행');
  await deposit.getByLabel('원천 참조').fill('deposit-new');
  await deposit.getByLabel('입금액').fill('4250');
  await deposit.getByLabel('입금 시각(서울)').fill('2026-09-04T09:00');
  await deposit.getByLabel('정산서 연결').selectOption(SETTLEMENT_FIXTURE.lines[0].expectation_id);
  await deposit.getByRole('button', { name: '입금 기록' }).click();
  await expect(page.getByRole('status')).toContainText('기록했습니다');
  expect(posted).toMatchObject({ amount_minor: 4250, currency: 'KRW', settles_label: '합성 카드사', settles_ref: 'statement-1' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: 'tmp/p71-settlement-375-20261013.png', fullPage: true });
});

test('삭제한 문서의 철회 목록은 기준의 남은 근거를 구분한다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 320, height: 812 });
  const id = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  await page.route('**/api/standard-revisions/**', async (route) => {
    const withdrawn = route.request().url().endsWith('/withdrawn-sources');
    const row = { templateId: id, templateVersion: 1, itemId: 'fridge', itemLabel: '냉장고 확인',
      operationKind: 'open', storeId: null, docId: 'x'.repeat(500), trackId: id, pageIndex: 0,
      manifestDigest: 'a'.repeat(64), excerptHash: 'b'.repeat(64), reason: 'source_deleted',
      withdrawnAt: '2026-10-13T00:00:00+00:00', stillGrounded: false };
    await route.fulfill({ json: withdrawn ? [row, { ...row, itemId: 'floor', itemLabel: '바닥 확인', stillGrounded: true }] : [] });
  });
  await page.goto('/ops/standards/rechecks');
  await expect(page.getByText('근거를 다시 연결해 주세요.', { exact: true })).toBeVisible();
  await expect(page.getByText('다른 문서의 근거가 남아 있습니다.', { exact: true })).toBeVisible();
  await page.getByText('문서 식별 정보', { exact: true }).first().click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.screenshot({ path: 'tmp/p71-withdrawals-320-20261013.png', fullPage: true });
});
