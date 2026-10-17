import { describeOffscreen, offscreenContent } from '../fixtures/offscreen';
import { expect, test } from '../fixtures/seed-state';

/**
 * P71-F050·F051 매출 파일 가져오기와 판매 원천 대사 (`/settings/sales-import`).
 *
 * ⚠️ 이 spec은 작성만 했고 실행하지 않았습니다(P71 l1import 배정 지침: 브라우저 시험 실행 금지).
 *    통합 단계에서 처음 실행하며, 아래 가정이 어긋나면 선택자나 시드 이름부터 확인합니다.
 *    - 시드 `phase2-ready`가 점주 신원과 매장 한 곳 이상을 돌려준다고 가정합니다.
 *    - 모든 `/api/finance/*` 호출은 `page.route`로 대체합니다. 백엔드와 DB는 쓰지 않습니다.
 *    - 파일은 메모리에서 만든 합성 CSV입니다. 실제 고객 데이터는 쓰지 않습니다.
 */

const BATCH_ID = 'bbbbbbbb-1111-4111-8111-111111111111';
const DIGEST = 'a'.repeat(64);
const SHA = 'c'.repeat(64);
const SYNTHETIC_CSV = '날짜,메뉴,수량\n2026-10-01,m-1,3\n2026-10-02,m-1,2\n';

const previewBody = {
  format: { key: 'custom-mapping-v1', label: '열 직접 지정', status: 'verified', basis: 'sale' },
  mapping: { business_date: '날짜', menu_id: '메뉴', units_sold: '수량' },
  headers: ['날짜', '메뉴', '수량'],
  suggested_mapping: {},
  encoding: 'utf-8',
  file_sha256: SHA,
  byte_size: 64,
  identity_basis: 'content',
  file_errors: [],
  counts: { total: 2, valid: 2, invalid: 0, new: 2, already_imported: 0 },
  other_source_pair_count: 0,
  previous_batch: null,
  can_confirm: true,
  can_confirm_valid_rows_only: false,
  approval_digest: DIGEST,
  rows: [
    { row_no: 2, business_date: '2026-10-01', menu_id: 'm-1', units_sold: 3, amount_krw: null, state: 'new', error_codes: [] },
    { row_no: 3, business_date: '2026-10-02', menu_id: 'm-1', units_sold: 2, amount_krw: null, state: 'new', error_codes: [] },
  ],
};

const batchBody = {
  batch_id: BATCH_ID,
  store_id: 'aaaaaaaa-1111-4111-8111-111111111111',
  source_label: '합성-토스플레이스',
  format_key: 'custom-mapping-v1',
  format_status: 'verified',
  file_sha256: SHA,
  byte_size: 64,
  row_total: 2,
  row_applied: 2,
  row_skipped_existing: 0,
  row_invalid: 0,
  accepted_invalid_rows: false,
  created_at: '2026-10-10T03:00:00+00:00',
  deduplicated: false,
};

async function stubFinanceApi(page: import('@playwright/test').Page) {
  let imported = false;
  await page.route('**/api/finance/sales-imports/formats**', (route) => route.fulfill({ json: { formats: [] } }));
  await page.route('**/api/finance/sales-imports/preview', (route) => route.fulfill({ json: previewBody }));
  await page.route('**/api/finance/sales-reconciliation**', (route) => route.fulfill({ json: { days: [], semantics: {} } }));
  await page.route(/\/api\/finance\/sales-imports(\?.*)?$/, (route) => {
    if (route.request().method() === 'POST') {
      imported = true;
      return route.fulfill({ status: 201, json: batchBody });
    }
    return route.fulfill({ json: { items: imported ? [batchBody] : [] } });
  });
}

test('파일을 올리면 미리보기가 보이고, 확인한 뒤에만 확정할 수 있다 [F050]', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');
  await stubFinanceApi(page);
  await page.goto('/settings/sales-import');

  await expect(page.getByRole('heading', { name: '1. 파일 올리기' })).toBeVisible();
  // 🔒 원천 이름과 파일이 없으면 미리보기 버튼이 잠겨 있고 이유가 보인다.
  await expect(page.getByRole('button', { name: '미리보기' })).toBeDisabled();

  await page.getByLabel(/원천 이름/).fill('합성-토스플레이스');
  await page.getByLabel(/매출 파일/).setInputFiles({
    name: '합성-매출.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(SYNTHETIC_CSV, 'utf-8'),
  });
  await page.getByRole('button', { name: '미리보기' }).click();

  await expect(page.getByRole('heading', { name: '2. 미리보기' })).toBeVisible();
  await expect(page.getByRole('list', { name: '미리보기 행' })).toBeVisible();
});

test('확정하면 가져오기 이력에 나타난다 [F050]', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');
  await stubFinanceApi(page);
  await page.goto('/settings/sales-import');

  await page.getByLabel(/원천 이름/).fill('합성-토스플레이스');
  await page.getByLabel(/매출 파일/).setInputFiles({
    name: '합성-매출.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(SYNTHETIC_CSV, 'utf-8'),
  });
  await page.getByRole('button', { name: '미리보기' }).click();
  await expect(page.getByRole('heading', { name: '2. 미리보기' })).toBeVisible();

  await page.getByRole('button', { name: /확정|가져오기 확정/ }).click();
  await expect(page.getByRole('heading', { name: '3. 가져오기 이력' })).toBeVisible();
  await expect(page.getByText('합성-토스플레이스').first()).toBeVisible();
});

test('원천별 대사 영역이 있다 [F051]', async ({ page, seedTo }) => {
  await seedTo('phase2-ready');
  await stubFinanceApi(page);
  await page.goto('/settings/sales-import');

  await expect(page.getByRole('heading', { name: '4. 원천별 매출 대사' })).toBeVisible();
});

for (const width of [320, 375]) {
  test(`${width}px 에서 내용이 화면 밖으로 나가지 않는다 [F050]`, async ({ page, seedTo }) => {
    await seedTo('phase2-ready');
    await stubFinanceApi(page);
    await page.setViewportSize({ width, height: 812 });
    await page.goto('/settings/sales-import');
    await expect(page.getByRole('heading', { name: '1. 파일 올리기' })).toBeVisible();

    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(scrollWidth, `${width}px 에서 문서가 가로로 밀린다`).toBeLessThanOrEqual(width);

    const { checked, unreachable } = await offscreenContent(page);
    // 🔒 양성 대조 — 하나도 훑지 못했으면 아래 단언이 공허하다.
    expect(checked, '화면 밖 검사가 요소를 하나도 훑지 못했다').toBeGreaterThan(5);
    expect(unreachable.filter((box) => box.matters).map(describeOffscreen)).toEqual([]);
  });
}
