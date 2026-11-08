import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
const output = 'docs/design/muse-refresh-20261020';
await mkdir(output, { recursive: true });
assert((await fetch('http://127.0.0.1:33280/__reset', { method: 'POST' })).ok);
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ baseURL: 'http://127.0.0.1:33281' });
const session = await context.request.post('/api/test/session', {
  data: { secret: 'muse-design-local-only', email: 'design@local.test', role: 'owner' },
});
assert(session.ok(), 'local test authentication');
const page = await context.newPage();
const errors = [];
page.on('pageerror', error => errors.push(error.message));
const checks = [];
try {
  for (const width of [1440, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    for (const [name, route] of [['conversation', '/manager'], ['work', '/manager/work'], ['context', '/manager/context']]) {
      await page.goto(route);
      await page.getByRole('navigation', { name: '매니저 메뉴' }).waitFor();
      if (name === 'conversation') await page.getByText('현재 답변을 기다리는 점주 질문이 없습니다.').waitFor();
      await page.evaluate(() => document.fonts.ready);
      const layout = await page.evaluate(() => ({
        viewport: innerWidth, scroll: document.documentElement.scrollWidth,
        overflowing: [...document.querySelectorAll('main :is(p,h2,h3,textarea,button,li)')]
          .filter(e => e.getBoundingClientRect().width && e.scrollWidth > e.clientWidth + 2)
          .map(e => ({ tag: e.tagName, class: e.className, text: e.textContent?.slice(0, 60) })),
        outside: [...document.querySelectorAll('.pos-head button,main button,main textarea')]
          .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.left < -1 || r.right > innerWidth + 1); })
          .map(e => ({ class: e.className, text: e.textContent?.slice(0, 60) })),
      }));
      const a11y = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
      checks.push({ width, name, ...layout, violations: a11y.violations.map(v => ({
        id: v.id, impact: v.impact, nodes: v.nodes.map(n => ({ target: n.target, summary: n.failureSummary })),
      })) });
      await page.screenshot({ path: `${output}/${name}-${width}.png`, fullPage: true });
      assert(layout.scroll <= width + 1, `${name}/${width} document overflow`);
      assert.equal(layout.overflowing.length, 0, `${name}/${width} clipped content: ${JSON.stringify(layout.overflowing)}`);
      assert.equal(layout.outside.length, 0, `${name}/${width} controls beyond viewport`);
      if (name === 'conversation' && width < 769) {
        assert(await page.locator('.mgr-composer').evaluate(e => {
          const nav = document.querySelector('.pos-rail').getBoundingClientRect();
          return e.getBoundingClientRect().bottom <= nav.top - 4;
        }), `${width}px composer clears fixed navigation on first view`);
      }
    }
  }
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/manager');
  const composer = page.getByLabel('매니저에게 보낼 메시지');
  await page.getByRole('link', { name: '메시지 쓰기' }).click();
  assert(await composer.evaluate(e => e === document.activeElement), 'composer shortcut focus');
  await composer.fill('디자인 검증용 메시지');
  await composer.press('Enter');
  assert((await composer.inputValue()).endsWith('\n'), 'Enter inserts a line break');
  await page.getByRole('button', { name: '보내기', exact: true }).click();
  await page.getByText('디자인 검증용 메시지', { exact: true }).waitFor();
  assert.equal(await composer.inputValue(), '');
  await page.reload();
  await page.getByText('디자인 검증용 메시지', { exact: true }).waitFor();
  await page.getByRole('button', { name: '매장 기억 보기' }).click();
  await page.getByText('아직 저장된 기억이 없습니다.').waitFor();
  const buttons = page.getByRole('navigation', { name: '매니저 메뉴' }).getByRole('list').getByRole('link');
  for (let index = 0; index < await buttons.count(); index++) await buttons.nth(index).click({ trial: true });
  checks.push({ interactions: ['composer focus', 'Enter newline', 'send', 'reload', 'memory', 'bottom navigation hit targets'] });
  assert.deepEqual(errors, [], 'browser runtime errors');
} finally {
  await writeFile(`${output}/browser-checks.json`, JSON.stringify({ synthetic: true, checks, errors }, null, 2));
  await browser.close();
}
console.log(JSON.stringify({ screens: checks.filter(c => c.name).length, violations: checks.flatMap(c => c.violations ?? []).length, errors, output }));
