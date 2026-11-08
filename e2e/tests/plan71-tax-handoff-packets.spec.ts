import { taxWorkspace, savedTaxPacket, taxApproval, taxOwnerReport } from '../../web/test/tax-packet-fixture';
import { expect, test } from '../fixtures/seed-state';

// UI와 브라우저 동작을 검증한다. API·공급자·Agent는 합성 대역이며 실제 원장은 PG 시험이 확인한다.
test('저장 응답 유실을 같은 준비본으로 복구하고 모바일에서 승인·점주 기록을 잇는다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const state = taxWorkspace({ packets: [] });
  const preparations: Record<string, string>[] = [];
  await page.route('**/api/finance/tax-handoff/**', async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (request.method() === 'GET') {
      if (url.pathname.endsWith('/workspace')) {
        state.store_id = url.searchParams.get('store_id')!;
        state.period_start = url.searchParams.get('period_start')!;
        state.period_end = url.searchParams.get('period_end')!;
        for (const item of [...state.recipients, ...state.documents, ...state.links, ...state.packets]) item.store_id = state.store_id;
        for (const item of [state.policy!, ...state.links, ...state.packets]) {
          item.period_start = state.period_start; item.period_end = state.period_end;
        }
        state.policy!.store_id = state.store_id;
        await route.fulfill({ json: state });
      } else {
        await route.fulfill({ status: 200, contentType: 'application/zip', body: Buffer.from('synthetic archive') });
      }
      return;
    }
    const body = request.postDataJSON();
    if (url.pathname.endsWith('/packets')) {
      preparations.push(body);
      state.packets = [savedTaxPacket({ ...body, policy_ref: state.policy!.policy_ref,
        storage_state: preparations.length === 1 ? 'pending' : 'ready',
        stored_at: preparations.length === 1 ? null : '2026-10-18T01:00:01Z' })];
      await route.fulfill({ status: preparations.length === 1 ? 503 : 200, json: { packet_ref: body.packet_ref } });
    } else if (url.pathname.endsWith('/approvals')) {
      state.packets[0].latest_approval = { ...taxApproval(), approval_ref: body.approval_ref,
        packet_fingerprint: body.expected_fingerprint, approved_at: '2026-10-18T03:00:00Z' };
      state.observed_at = '2026-10-18T03:00:02Z';
      await route.fulfill({ json: state.packets[0].latest_approval });
    } else if (url.pathname.endsWith('/owner-handover-reports')) {
      state.packets[0].latest_owner_report = { ...taxOwnerReport(), report_ref: body.report_ref,
        packet_ref: state.packets[0].packet_ref, approval_ref: body.approval_ref, handed_over_at: body.handed_over_at,
        packet_fingerprint: body.expected_fingerprint, reported_at: '2026-10-18T03:00:03Z' };
      state.observed_at = '2026-10-18T03:00:04Z';
      await route.fulfill({ json: state.packets[0].latest_owner_report });
    } else await route.fulfill({ status: 404, json: {} });
  });
  await page.goto('/settings/tax-handoff');
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await page.getByLabel('전달받을 사람').selectOption(state.recipients[0].recipient_ref);
  await page.getByRole('button', { name: '새 증빙 묶음 준비' }).click();
  const refusal = page.getByRole('alert').filter({ hasText: '지금 파일 준비를 확인할 수 없습니다' });
  await expect(refusal).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole('link', { name: '이 준비본 내려받기' })).toHaveCount(0);
  await page.screenshot({ path: 'output/playwright/tax-packet-pending-375.png', fullPage: true });
  await page.getByRole('button', { name: '저장 재시도' }).click();
  await expect(page.getByRole('link', { name: '이 준비본 내려받기' })).toBeVisible();
  expect(preparations).toHaveLength(2);
  expect(preparations[0]).toEqual(preparations[1]);
  await page.getByRole('button', { name: '이 준비본 승인' }).click();
  await page.getByLabel('전달한 시각(한국시간)').fill('2026-10-18T12:00:01');
  await page.getByRole('button', { name: '직접 전달한 사실 기록' }).click();
  await expect(page.getByText('점주가 전달했다고 기록했습니다.', { exact: true })).toBeVisible();
  await expect(page.getByText('수신자 확인 없음 · 전문가 검토 없음', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: 'output/playwright/tax-packet-reported-375.png', fullPage: true });
  await page.reload();
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await expect(page.getByText('점주가 전달했다고 기록했습니다.', { exact: true })).toBeVisible();
});

test('불완전한 자료와 수신자 철회를 성공으로 표시하지 않는다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const state = taxWorkspace({ packets: [savedTaxPacket({ missing_kinds: ['sales'], source_gaps: ['no_purchase_records'] })] });
  state.documents[0].title = 'source_'.repeat(40);
  state.recipients[0].display_name = 'recipient_'.repeat(19);
  let reads = 0;
  await page.route('**/api/finance/tax-handoff/workspace?**', async (route) => {
    const url = new URL(route.request().url());
    state.store_id = url.searchParams.get('store_id')!;
    state.period_start = url.searchParams.get('period_start')!; state.period_end = url.searchParams.get('period_end')!;
    for (const item of [...state.recipients, ...state.documents, ...state.links, ...state.packets, state.policy!]) item.store_id = state.store_id;
    for (const item of [...state.links, ...state.packets, state.policy!]) { item.period_start = state.period_start; item.period_end = state.period_end; }
    if (++reads === 2) {
      state.packets[0].restriction = 'recipient_revoked';
      state.recipients[0].revoked_at = '2026-10-18T03:00:00Z';
    }
    await route.fulfill({ json: state });
  });
  await page.goto('/settings/tax-handoff');
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await expect(page.getByText('빠진 증빙: 매출', { exact: true })).toBeVisible();
  await expect(page.getByText('입고 기록이 없는 기간', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: '이 준비본 승인' })).toBeDisabled();
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await expect(page.getByText('수신자가 철회되었습니다. 수신자를 확인하고 새 자료를 준비해 주세요.', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: '이 준비본 내려받기' })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: 'output/playwright/tax-packet-revoked-long-375.png', fullPage: true });
});
