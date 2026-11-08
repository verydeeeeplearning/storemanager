import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
const output = 'docs/design/muse-refresh-20261020';
const browser = await chromium.launch();
const context = await browser.newContext({ baseURL: 'http://127.0.0.1:33281', viewport: { width: 375, height: 812 } });
await context.request.post('/api/test/session', { data: { secret: 'muse-design-local-only', role: 'owner' } });
const page = await context.newPage();
const checks = [];
try {
  await page.goto('/manager');
  await page.getByText('현재 답변을 기다리는 점주 질문이 없습니다.').waitFor();
  await page.screenshot({ path: `${output}/conversation-mobile.png` });
  await page.locator('.pos-storepick-current').click();
  await page.getByRole('list', { name: '매장 선택' }).waitFor();
  assert(await page.getByRole('list', { name: '매장 선택' }).evaluate(e => e.getBoundingClientRect().left >= 0));
  await page.keyboard.press('Escape');
  checks.push('store menu opens within 375px');
  const question = { note_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
    case_id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', store_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    kind: 'question', result_ref: 'manager-agent-case-question:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
    body: '냉장고에 남은 우유가 몇 리터인가요? 현재 수량을 알려 주세요.',
    created_at: '2026-10-20T00:00:00Z', conflicting_instructions: false };
  await page.route('**/api/manager/questions?*', route => route.fulfill({ json: { items: [question] } }));
  await page.route('**/api/manager/questions/*/reply', route => route.fulfill({ status: 503, json: {} }));
  await page.reload();
  const answer = page.getByLabel('이 질문에 대한 답변');
  await answer.fill('우유 6리터가 남았습니다.');
  const reply = page.getByRole('button', { name: '답변 보내고 다시 확인하기' });
  await reply.scrollIntoViewIfNeeded();
  assert(await reply.evaluate(e => {
    const r = e.getBoundingClientRect();
    return e.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
  }), 'question reply button must not be covered by composer or navigation');
  await reply.click();
  await page.getByText('답변 접수 여부를 확인하지 못했습니다. 같은 답변으로 다시 확인해 주세요.').waitFor();
  assert.equal(await answer.inputValue(), '우유 6리터가 남았습니다.');
  await page.getByRole('button', { name: '같은 답변으로 다시 확인', exact: true }).click({ trial: true });
  const a11y = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  assert.deepEqual(a11y.violations.map(v => v.id), [], 'question/error accessibility');
  await page.screenshot({ path: `${output}/question-error-mobile.png` });
  checks.push('same-case question input accessible', 'uncertain reply keeps draft and retry', 'question/error axe AA: 0');
  await page.route('**/api/manager/conversations/*/messages*', route => route.fulfill({ json: { items: [], next_cursor: null } }));
  await page.unroute('**/api/manager/questions?*');
  page.on('dialog', dialog => dialog.accept());
  await page.reload();
  await page.getByText('아직 보낸 메시지가 없어요. 맡기고 싶은 일을 적어 주세요.').waitFor();
  await page.setViewportSize({ width: 375, height: 450 });
  const composer = page.getByLabel('매니저에게 보낼 메시지');
  await page.getByRole('link', { name: '메시지 쓰기' }).click();
  await composer.fill('작은 화면 확인');
  await page.getByRole('button', { name: '보내기', exact: true }).click({ trial: true });
  checks.push('empty history and reduced viewport composer');
  await composer.fill('');
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto('/manager/context');
  assert(await page.locator('.pos-storepick-current').evaluate(e => e.getBoundingClientRect().right <= innerWidth));
  for (const link of await page.getByRole('navigation', { name: '매니저 메뉴' }).getByRole('list').getByRole('link').all()) {
    await link.click({ trial: true });
  }
  checks.push('1024px navigation and store selector');
} finally {
  await writeFile(`${output}/state-checks.json`, JSON.stringify({ synthetic: true, checks }, null, 2));
  await browser.close();
}
console.log(JSON.stringify({ checks }));
