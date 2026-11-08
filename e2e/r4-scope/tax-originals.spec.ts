import { createHash } from 'node:crypto';
import { taxOriginal, taxWorkspace } from '../../web/test/tax-packet-fixture';
import { expect, test } from '../fixtures/seed-state';

// 실제 앱·브라우저와 합성 API입니다. 원장·외부 저장소·Agent 인수는 별도입니다.
test('375px에서 세무 원본 접수 후 재방문하고 같은 서버 원본으로 보관을 재시도한다', async ({ page, seedTo }, info) => {
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 812 });
  const bytes = Buffer.from('%PDF-1.4\nsynthetic private tax receipt\n');
  const original = taxOriginal({ filename: '세무 원본.pdf', content_type: 'application/pdf',
    original_sha256: createHash('sha256').update(bytes).digest('hex'), byte_size: bytes.length });
  const state = taxWorkspace({ documents: [], links: [], packets: [] });
  const uploads: Record<string, unknown>[] = [], retries: Record<string, unknown>[] = [];
  const knowledgeRequests: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/api/knowledge/')) knowledgeRequests.push(request.url());
  });
  await page.route('**/api/finance/tax-handoff/**', async (route) => {
    const request = route.request(), url = new URL(request.url());
    if (request.method() === 'GET' && url.pathname.endsWith('/workspace')) {
      state.store_id = url.searchParams.get('store_id')!;
      state.period_start = url.searchParams.get('period_start')!;
      state.period_end = url.searchParams.get('period_end')!;
      original.store_id = state.store_id;
      for (const item of [...state.recipients, state.policy!]) item.store_id = state.store_id;
      for (const item of [...state.links, state.policy!]) {
        item.store_id = state.store_id; item.period_start = state.period_start; item.period_end = state.period_end;
      }
      await route.fulfill({ json: state }); return;
    }
    if (request.method() === 'GET' && url.pathname.includes('/originals/')) {
      expect(url.searchParams.get('store_id')).toBe(state.store_id);
      await route.fulfill({ json: original }); return;
    }
    const body = request.postDataJSON();
    if (url.pathname.endsWith('/upload')) {
      uploads.push(body); state.originals = [original];
      await route.fulfill({ status: 201, json: original }); return;
    }
    if (url.pathname.endsWith('/retry')) {
      retries.push(body);
      if (retries.length === 1) { await route.fulfill({ status: 503, json: {} }); return; }
      original.storage_state = 'ready'; original.stored_at = '2026-10-17T00:00:01Z';
      state.documents = [{ track_id: original.original_ref, store_id: state.store_id,
        document_ref: `tax-original:${original.original_ref}`, title: original.filename,
        uploaded_at: original.created_at, original_sha256: original.original_sha256,
        manifest_sha256: original.manifest_sha256 }];
      await route.fulfill({ json: original }); return;
    }
    if (url.pathname.endsWith('/evidence-links')) {
      state.links.push({ ...body, created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z' });
      await route.fulfill({ json: { link_ref: body.link_ref } }); return;
    }
    await route.fulfill({ status: 404, json: {} });
  });
  await page.goto('/settings/tax-handoff');
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  await page.getByLabel('증빙 파일', { exact: true }).setInputFiles({ name: original.filename,
    mimeType: 'application/pdf', buffer: bytes });
  await page.getByRole('button', { name: '증빙 파일 업로드', exact: true }).click();
  await expect(page.getByText('원본 보관 확인 전', { exact: true })).toBeVisible();
  expect(uploads).toHaveLength(1);
  expect(uploads[0]).toMatchObject({ storeId: state.store_id, filename: original.filename,
    contentType: 'application/pdf', contentBase64: bytes.toString('base64') });
  await expect(page.getByRole('button', { name: '이 문서 연결' })).toBeDisabled();
  await page.reload();
  await page.getByRole('button', { name: '저장한 자료 불러오기' }).click();
  const row = page.getByRole('list', { name: '세무 원본 보관 기록' }).getByRole('listitem');
  await expect(row.getByText('원본 보관 확인 전', { exact: true })).toBeVisible();
  expect(await page.getByLabel('증빙 파일', { exact: true }).inputValue()).toBe('');
  await row.getByRole('button', { name: `${original.filename} 원본 보관 재시도` }).click();
  await expect(row.getByRole('alert')).toBeVisible();
  await expect(row.getByText('원본 보관 확인 전', { exact: true })).toBeVisible();
  await row.getByRole('button', { name: `${original.filename} 원본 보관 재시도` }).click();
  await expect(row.getByText('원본 보관 확인됨', { exact: true })).toBeVisible();
  expect(retries).toEqual([{ store_id: state.store_id }, { store_id: state.store_id }]);
  await page.getByRole('combobox', { name: '원본 문서', exact: true }).selectOption(original.original_ref);
  await page.getByRole('button', { name: '이 문서 연결' }).click();
  await expect(page.getByRole('list', { name: '연결한 증빙' }).getByText(`매출 · ${original.filename}`)).toBeVisible();
  expect(knowledgeRequests).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.screenshot({ path: info.outputPath('tax-original-recovered-375.png'), fullPage: true });
  await info.attach('synthetic-boundary', { contentType: 'application/json', body: JSON.stringify({
    actual: 'Next.js and Chromium', synthetic: 'API, storage and identity', uploads, retries,
  }) });
});
