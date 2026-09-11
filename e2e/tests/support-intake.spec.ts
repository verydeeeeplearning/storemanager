import type { Page, TestInfo } from '@playwright/test';
import { test, expect } from '../fixtures/seed-state';
import { measureReadability } from '../fixtures/readable';
import { clippedContent } from '../fixtures/clipping';

/** Browser/UI proof against guarded local server fixtures, not SUP-03 operator acceptance. */
const STORE_A = '11111111-1111-4111-8111-111111111111';
const STORE_B = '22222222-2222-4222-8222-222222222222';

async function checkView(page: Page, info: TestInfo, label: string) {
  const report = await measureReadability(page);
  expect(report.checked, '실제로 검사한 글자가 있어야 한다').toBeGreaterThan(8);
  expect(report.unreadable, JSON.stringify(report.unreadable)).toEqual([]);
  const geometry = await page.evaluate(() => ({
    viewport: window.innerWidth, documentWidth: document.documentElement.scrollWidth,
    bodyWidth: document.body.scrollWidth,
  }));
  expect(geometry.documentWidth).toBeLessThanOrEqual(geometry.viewport + 1);
  expect(geometry.bodyWidth).toBeLessThanOrEqual(geometry.viewport + 1);
  const clipping = await clippedContent(page);
  expect(clipping.clipped, JSON.stringify(clipping.clipped)).toEqual([]);
  await info.attach(`${label}-measurements`, { body: JSON.stringify({ readability: report, geometry, clipping }), contentType: 'application/json' });
  const screenshot = info.outputPath(`${label}.png`);
  await page.screenshot({ path: screenshot, fullPage: true });
  await info.attach(label, { path: screenshot, contentType: 'image/png' });
}

test.beforeEach(async ({ context, baseURL }) => {
  const origin = new URL(baseURL!).origin;
  await context.route('**/*', async (route) => {
    if (new URL(route.request().url()).origin !== origin) {
      throw new Error('Support fixture browser attempted a nonlocal request');
    }
    await route.continue();
  });
});

for (const width of [1280, 375]) {
  test.describe(`SUPPORT ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test('실제 문의 폼에서 영수증을 확인하고 새 문의를 연다', async ({ page, seedTo }, info) => {
      await seedTo('onboarding:active');
      await page.goto('/support');
      await expect(page.getByRole('heading', { name: '문의하기', exact: true })).toBeVisible();
      const send = page.getByRole('button', { name: '문의 보내기', exact: true });
      await expect(send).toBeDisabled();
      await page.getByLabel('제목', { exact: true }).fill('지원 브라우저 검증');
      await page.getByLabel('문의 내용').fill('선택한 매장의 문의 접수 기록을 확인합니다.');
      await checkView(page, info, 'before-intake');
      const received = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/inquiries' && response.request().method() === 'POST');
      await send.click();
      const response = await received;
      expect(response.status()).toBe(201);
      const receipt = (await response.json()).item;
      expect(receipt.to_role).toBe('hq_admin');
      expect(receipt.case_number).toMatch(/^SUP-[A-Z0-9]{12}$/);
      await expect(page.getByRole('status').filter({ hasText: '문의를 접수했습니다' })).toBeVisible();
      await expect(page.getByText('답변은 이 화면에서 확인할 수 있습니다.', { exact: true })).toHaveCount(0);
      await expect(page.getByLabel('제목', { exact: true })).toHaveValue('');
      await expect(page.getByLabel('문의 내용')).toHaveValue('');
      await expect(page.getByLabel('문의 내용')).toBeEnabled();
      await checkView(page, info, 'confirmed-intake');
    });

    test('fixture 응답 유실 뒤 새로고침해도 원래 본문과 키로 확인한다', async ({ page, context, seedTo }, info) => {
      await seedTo('onboarding:active');
      const commands: Record<string, unknown>[] = [];
      await context.route('**/api/inquiries', async (route) => {
        if (route.request().method() !== 'POST') return route.continue();
        commands.push(route.request().postDataJSON());
        // Obtain the actual local BFF fixture response, then lose only its transport.
        const response = await route.fetch();
        expect(response.status()).toBe(201);
        if (commands.length === 1) await route.abort('failed');
        else await route.fulfill({ response });
      });
      await page.goto('/support');
      await page.getByLabel('제목', { exact: true }).fill('새로고침 확인');
      await page.getByLabel('문의 내용').fill('이 원본문을 같은 접수 키와 함께 보관합니다.');
      await page.getByRole('button', { name: '문의 보내기', exact: true }).click();
      await expect(page.getByRole('status').filter({ hasText: '접수 결과를 확인하지 못했습니다' })).toBeVisible();
      await expect(page.getByLabel('문의 내용')).toBeDisabled();
      await checkView(page, info, 'unconfirmed-intake');
      await page.reload();
      await expect(page.getByLabel('문의 내용')).toHaveValue('이 원본문을 같은 접수 키와 함께 보관합니다.');
      await expect(page.getByLabel('문의 내용')).toBeDisabled();
      await page.getByRole('button', { name: '원래 문의 접수 결과 확인' }).click();
      await expect(page.getByRole('status').filter({ hasText: '문의를 접수했습니다' })).toBeVisible();
      expect(commands).toHaveLength(2);
      expect(commands[1]).toEqual(commands[0]);
      expect(commands[0].storeId).toBe(STORE_A);
      await expect(page.getByLabel('문의 내용')).toHaveValue('');
      await expect(page.getByLabel('문의 내용')).toBeEnabled();
      await info.attach('same-fixture-command', { body: JSON.stringify(commands), contentType: 'application/json' });
    });
  });
}

test('SUPPORT 본사 문의는 실제 platform 수신과 미연결 상태를 표시한다', async ({ page, context, seedTo }, info) => {
  await context.request.post('/api/test/session', { data: { email: 'support-hq@local.test', role: 'hq_admin', secret: process.env.E2E_TEST_SECRET } });
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 900 });
  await page.goto('/support');
  await expect(page.getByText(/플랫폼 지원 담당자가 아직 연결되지 않았습니다/)).toBeVisible();
  await page.getByLabel('제목', { exact: true }).fill('본사 지원 요청');
  await page.getByLabel('문의 내용').fill('플랫폼 지원 연결 상태를 확인합니다.');
  await page.getByRole('button', { name: '문의 보내기', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: '문의는 저장됐지만' })).toBeVisible();
  await expect(page.getByText('답변은 이 화면에서 확인할 수 있습니다.', { exact: true })).toHaveCount(0);
  await checkView(page, info, 'platform-receipt');
});

test('SUPPORT 직원 화면은 매장 해소 후 입력하고 실제 수신 역할을 받는다', async ({ page, context, seedTo }, info) => {
  await context.request.post('/api/test/session', { data: { email: 'support-staff@local.test', role: 'staff', secret: process.env.E2E_TEST_SECRET } });
  await seedTo('onboarding:active');
  await page.setViewportSize({ width: 375, height: 900 });
  let release!: () => void;
  const held = new Promise<void>((resolve) => { release = resolve; });
  await context.route('**/api/stores', async (route) => { const response = await route.fetch(); await held; await route.fulfill({ response }); });
  await page.goto('/work/support');
  await expect(page.getByRole('status').filter({ hasText: '문의할 매장을 확인하고 있습니다' })).toBeVisible();
  await expect(page.getByLabel('제목', { exact: true })).toHaveCount(0);
  release();
  await page.getByLabel('제목', { exact: true }).fill('직원 문의');
  await page.getByLabel('문의 내용').fill('직원 소속 매장으로 문의합니다.');
  const received = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/inquiries' && response.request().method() === 'POST');
  await page.getByRole('button', { name: '문의 보내기', exact: true }).click();
  expect((await (await received).json()).item.to_role).toBe('store_manager');
  await expect(page.getByRole('status').filter({ hasText: '문의를 접수했습니다' })).toBeVisible();
  await checkView(page, info, 'staff-receipt');
});

test('SUPPORT 매장 전환은 문의 초안과 요청 범위를 함께 바꾼다', async ({ page, seedTo }) => {
  await seedTo('onboarding:multi-store');
  await page.goto('/support');
  await page.getByLabel('제목', { exact: true }).fill('성수점 초안');
  await page.getByLabel('문의 내용').fill('성수점에 남길 본문');
  await page.getByRole('button', { name: '성수점 사용 중', exact: true }).click();
  await page.getByRole('list', { name: '매장 선택' }).getByRole('button', { name: /연남점/ }).click();
  await expect(page.getByRole('button', { name: '연남점 등록 진행 중', exact: true })).toBeVisible();
  await expect(page.getByLabel('제목', { exact: true })).toHaveValue('');
  await page.getByLabel('제목', { exact: true }).fill('연남점 문의');
  await page.getByLabel('문의 내용').fill('연남점으로 보낼 본문');
  const sent = page.waitForRequest((request) => new URL(request.url()).pathname === '/api/inquiries' && request.method() === 'POST');
  await page.getByRole('button', { name: '문의 보내기', exact: true }).click();
  expect((await sent).postDataJSON().storeId).toBe(STORE_B);
  await expect(page.getByRole('status').filter({ hasText: '문의를 접수했습니다' })).toBeVisible();
  await page.getByRole('button', { name: '연남점 등록 진행 중', exact: true }).click();
  await page.getByRole('list', { name: '매장 선택' }).getByRole('button', { name: /성수점/ }).click();
  await expect(page.getByLabel('제목', { exact: true })).toHaveValue('성수점 초안');
});
