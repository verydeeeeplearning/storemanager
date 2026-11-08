import { SETTLEMENT_FIXTURE } from '../../web/test/settlement-fixture';
import { expect, test } from '../fixtures/seed-state';

// API 응답은 합성 대역입니다. 실제 권한·원장·파기는 별도 PG 시험이 검증합니다.
test('입금 정정·철회와 보존 이력을 모바일에서 확인한다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const report = structuredClone(SETTLEMENT_FIXTURE);
  const posted: Record<string, unknown>[] = [];
  let refuseFirstCorrection = true;
  const correctedId = 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  await page.route('**/api/finance/settlement-*', async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (url.pathname.endsWith('settlement-settings')) {
      await route.fulfill({ json: { store_id: url.searchParams.get('store_id'), business_day_cutoff_hour: 0 } });
    } else if (request.method() === 'POST') {
      if (refuseFirstCorrection) {
        refuseFirstCorrection = false;
        await route.fulfill({ status: 409, json: { detail: 'settlement_entry_conflict' } });
        return;
      }
      posted.push(request.postDataJSON());
      const line = report.lines[0];
      const isVoid = posted.length === 2;
      line.deposited_minor = isVoid ? 0 : 9250;
      line.difference_minor = isVoid ? 9250 : 0;
      line.status = isVoid ? 'awaiting_deposit' : 'matched';
      line.deposits = isVoid ? [] : [{ ...line.deposits[0], id: correctedId, amount_minor: 9250 }];
      report.totals[0] = { ...report.totals[0], deposited_minor: line.deposited_minor, difference_minor: line.difference_minor };
      report.corrections = [...(report.corrections ?? []), { entry_id: isVoid ? 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee' : correctedId,
        replaces_entry_id: String(posted.at(-1)!.entry_id), entry_kind: 'deposit', source_label: '합성 은행',
        source_ref: 'deposit-1', currency: 'KRW', amount_minor: 9250, previous_amount_minor: isVoid ? 9250 : 5000,
        reason: String(posted.at(-1)!.reason), is_void: isVoid, created_by: '합성 점주', created_at: '2026-10-18T03:00:00Z' }];
      await route.fulfill({ status: 201, json: { entry_id: correctedId } });
    } else {
      await route.fulfill({ json: { ...report, store_id: url.searchParams.get('store_id'),
        date_from: url.searchParams.get('date_from'), date_to: url.searchParams.get('date_to') } });
    }
  });
  await page.goto('/settings/settlement');
  await page.getByRole('button', { name: '정산·입금 비교' }).click();
  await page.getByText('정산서와 입금 근거').click();
  await page.getByText('기록 정정·철회', { exact: true }).nth(1).click();
  const deposit = page.getByRole('group', { name: '합성 은행 · deposit-1 정정·철회' });
  await deposit.getByLabel('정정·철회 사유').fill('은행 증빙 대조');
  await deposit.getByLabel('정정 입금액').fill('9250');
  await deposit.getByRole('button', { name: '정정 기록' }).click();
  const refusal = deposit.getByRole('alert');
  await expect(refusal).toContainText('다시 시도해 주세요');
  await expect(refusal).toBeInViewport({ ratio: 1 });
  await expect(deposit.getByLabel('정정·철회 사유')).toHaveValue('은행 증빙 대조');
  await expect(deposit.getByLabel('정정 입금액')).toHaveValue('9250');
  await page.screenshot({ path: 'output/playwright/settlement-corrections-conflict-375.png', fullPage: true });
  await deposit.getByRole('button', { name: '정정 기록' }).click();
  await expect(page.getByText('입금액 일치', { exact: true })).toBeVisible();
  expect(posted[0]).toMatchObject({ entry_id: SETTLEMENT_FIXTURE.lines[0].deposits[0].id,
    replacement: { amount_minor: 9250, settles_ref: 'statement-1', deposited_at: '2026-09-03T09:00:00+09:00' } });
  await page.getByText('기록 정정·철회', { exact: true }).nth(1).click();
  await deposit.getByLabel('처리 방식').selectOption('void');
  await deposit.getByLabel('정정·철회 사유').fill('다른 매장 입금');
  await deposit.getByRole('button', { name: '기록 철회' }).click();
  await expect(page.getByText('입금 확인 대기', { exact: true })).toBeVisible();
  expect(posted[1]).toMatchObject({ entry_id: correctedId, replacement: null });
  await page.getByText('정정·철회 이력', { exact: true }).click();
  await expect(page.getByText('사유: 은행 증빙 대조', { exact: true })).toBeVisible();
  await expect(page.getByText('철회하여 합계에서 제외했습니다.', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: 'output/playwright/settlement-corrections-375.png', fullPage: true });
});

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

test('정산 조회 상한을 넘으면 이전 합계를 숨기고 재조회한다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  let reads = 0;
  await page.route('**/api/finance/settlement-*', async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('settlement-settings')) {
      await route.fulfill({ json: { store_id: url.searchParams.get('store_id'), business_day_cutoff_hour: 0 } });
    } else if (++reads === 2) {
      await route.fulfill({ status: 422, json: { detail: { code: 'settlement_rejected', reason: 'read_limit_exceeded' } } });
    } else {
      await route.fulfill({ json: { ...SETTLEMENT_FIXTURE, store_id: url.searchParams.get('store_id'),
        date_from: url.searchParams.get('date_from'), date_to: url.searchParams.get('date_to') } });
    }
  });
  await page.goto('/settings/settlement');
  const compare = page.getByRole('button', { name: '정산·입금 비교' });
  await compare.click();
  await expect(page.getByText('일부 입금', { exact: true })).toBeVisible();
  const start = await page.getByLabel('시작 영업일').inputValue();
  await compare.click();
  const refusal = page.getByRole('alert').filter({ hasText: '전체 내역을 확인하지 못했습니다' });
  await expect(refusal).toBeInViewport({ ratio: 1 });
  await expect(page.getByText('일부 입금', { exact: true })).toHaveCount(0);
  await expect(page.getByText('선택한 기간의 정산서가 없습니다.', { exact: true })).toHaveCount(0);
  await expect(page.getByLabel('시작 영업일')).toHaveValue(start);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await compare.click();
  await expect(page.getByText('일부 입금', { exact: true })).toBeVisible();
  await expect(refusal).toHaveCount(0);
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
