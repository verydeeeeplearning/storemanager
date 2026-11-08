import { taxEvidenceChange, taxWorkspace, savedTaxPacket } from '../../web/test/tax-packet-fixture';
import { expect, test } from '../fixtures/seed-state';

// 실제 앱·브라우저와 합성 API입니다. DB 원장·Agent·수신자 전달 인수로 세지 않습니다.
test('모바일에서 증빙 철회를 재시도하고 복원 뒤 새 준비본을 만든다', async ({ page, seedTo }, info) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const state = taxWorkspace({ packets: [], evidence_revision: 'e'.repeat(64) });
  const preparations: Record<string, string>[] = [];
  const changes: Record<string, unknown>[] = [];
  await page.route('**/api/finance/tax-handoff/**', async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (request.method() === 'GET') {
      state.store_id = url.searchParams.get('store_id')!;
      state.period_start = url.searchParams.get('period_start')!;
      state.period_end = url.searchParams.get('period_end')!;
      for (const item of [...state.recipients, ...state.documents, ...state.links, ...state.packets, state.policy!]) item.store_id = state.store_id;
      for (const item of [...state.links, ...state.packets, state.policy!]) {
        item.period_start = state.period_start; item.period_end = state.period_end;
      }
      await route.fulfill({ json: state }); return;
    }
    const body = request.postDataJSON();
    if (url.pathname.endsWith('/packets')) {
      preparations.push(body);
      state.packets.push(savedTaxPacket({ ...body, evidence_revision: state.evidence_revision,
        storage_state: preparations.length === 1 ? 'pending' : 'ready',
        stored_at: preparations.length === 1 ? null : '2026-10-18T01:00:01Z' }));
      await route.fulfill({ status: preparations.length === 1 ? 503 : 200, json: { packet_ref: body.packet_ref } });
    } else if (url.pathname.endsWith('/changes')) {
      changes.push(body);
      if (changes.length === 1) { await route.fulfill({ status: 503, json: {} }); return; }
      const changed = taxEvidenceChange({ store_id: body.store_id, change_ref: body.change_ref,
        active: body.active, reason: body.reason, version: body.expected_version + 1,
        link_ref: state.links[0].link_ref, changed_at: '2026-10-18T02:00:00Z' });
      state.links[0].latest_change = changed;
      state.evidence_revision = (body.active ? 'a' : 'f').repeat(64);
      state.packets.forEach((packet) => { packet.restriction = 'evidence_changed'; });
      await route.fulfill({ json: changed });
    } else await route.fulfill({ status: 404, json: {} });
  });
  await page.goto('/settings/tax-handoff');
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await page.getByLabel('전달받을 사람').selectOption(state.recipients[0].recipient_ref);
  await page.getByRole('button', { name: '새 증빙 묶음 준비' }).click();
  await expect(page.getByRole('button', { name: '저장 재시도' })).toBeVisible();
  const row = page.getByRole('list', { name: '연결한 증빙' }).getByRole('listitem');
  await row.getByLabel('변경 사유').fill('다른 원본을 잘못 연결했습니다');
  await row.getByRole('button', { name: '증빙 연결 철회' }).click();
  await expect(row.getByRole('alert')).toHaveText(/증빙 변경 결과를 확인하지 못했습니다/);
  await expect(row.getByRole('alert')).toBeInViewport({ ratio: 1 });
  await expect(row.getByLabel('변경 사유')).toHaveValue('다른 원본을 잘못 연결했습니다');
  await row.getByRole('button', { name: '증빙 연결 철회' }).click();
  await expect(row.getByText('철회됨 · 변경 1회', { exact: true })).toBeVisible();
  expect(changes[0]).toEqual(changes[1]);
  expect(changes[1]).toMatchObject({ expected_version: 0, active: false });
  await expect(page.getByRole('button', { name: '저장 재시도' })).toBeDisabled();
  await row.getByLabel('변경 사유').fill('원본 확인 후 다시 연결합니다');
  await row.getByRole('button', { name: '증빙 연결 복원' }).click();
  await expect(row.getByText('사용 중 · 변경 2회', { exact: true })).toBeVisible();
  expect(changes[2]).toMatchObject({ expected_version: 1, active: true });
  expect(changes[2].change_ref).not.toBe(changes[1].change_ref);
  await page.getByRole('button', { name: '새 증빙 묶음 준비' }).click();
  await expect(page.getByRole('link', { name: '이 준비본 내려받기' })).toHaveCount(1);
  expect(preparations).toHaveLength(2);
  expect(preparations[1].packet_ref).not.toBe(preparations[0].packet_ref);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: info.outputPath('tax-evidence-restored-375.png'), fullPage: true });
});

test('원본이 없으면 복원을 막고 권한 회수 뒤 기록을 지운다', async ({ page, seedTo }, info) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const state = taxWorkspace({ documents: [], evidence_revision: 'f'.repeat(64),
    packets: [savedTaxPacket({ restriction: 'evidence_changed' })] });
  let denied = false;
  await page.route('**/api/finance/tax-handoff/workspace?**', async (route) => {
    if (denied) { await route.fulfill({ status: 403, json: {} }); return; }
    const url = new URL(route.request().url());
    state.store_id = url.searchParams.get('store_id')!;
    state.period_start = url.searchParams.get('period_start')!; state.period_end = url.searchParams.get('period_end')!;
    for (const item of [...state.recipients, ...state.links, ...state.packets, state.policy!]) item.store_id = state.store_id;
    for (const item of [...state.links, ...state.packets, state.policy!]) { item.period_start = state.period_start; item.period_end = state.period_end; }
    state.links[0].latest_change = taxEvidenceChange({ store_id: state.store_id,
      reason: '확인할 원본이 없어 철회했습니다 ' + '사유'.repeat(90) });
    await route.fulfill({ json: state });
  });
  await page.goto('/settings/tax-handoff');
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  const row = page.getByRole('list', { name: '연결한 증빙' }).getByRole('listitem');
  await row.getByLabel('변경 사유').fill('원본 확인 전에는 복원할 수 없습니다');
  await expect(row.getByRole('button', { name: '증빙 연결 복원' })).toBeDisabled();
  await expect(page.getByRole('link', { name: '이 준비본 내려받기' })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: info.outputPath('tax-evidence-unavailable-375.png'), fullPage: true });
  denied = true;
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await expect(page.getByRole('alert').filter({ hasText: '권한과 이용 상태를 확인' })).toHaveText(/권한과 이용 상태를 확인/);
  await expect(page.getByRole('list', { name: '연결한 증빙' })).toHaveCount(0);
});
