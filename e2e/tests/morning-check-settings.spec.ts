import type { Page, Route } from '@playwright/test';
import { expect, test } from '../fixtures/seed-state';

/**
 * `W-MORNING-CHECK` 아침 점검 설정 (PLAN_70 7.8 · 사용자 결정 D2-10).
 *
 * 켜기, 점검 시각, 매장 월 비용 한도는 운영자가 아니라 점주가 이 화면에서 정한다. 이 spec 은 화면과
 * BFF 사이 계약(`/api/manager/morning-check`)을 `page.route` 로 고정하고, 그 위에서 화면 동작을
 * 확인한다. 백엔드 규칙(한도 없이 켜기 거절, 확인 체크 없이 켜기 거절 등)은 PG 시험이 소유한다.
 *
 * ⚠️ 작성만 하고 실행하지 않았다(병렬 흐름 규칙: 브라우저 시험은 통합 담당이 실행한다). 선택자는
 *    `MorningCheckSettings.test.tsx` 가 같은 문구로 이미 확인한 것을 쓴다.
 */

const LIMITS = { earliest_time: '05:00', latest_time: '11:30', step_minutes: 30, max_monthly_budget_krw: 300000 };
const BLANK = {
  configured: false, state: 'off', version: 0, epoch: 0, check_time: null, next_check_time: null,
  next_check_from: null, starts_on: null, monthly_budget_krw: null, spent_krw: 0, last_check: null,
  changed_at: null, changed_by_role: null, changed_by_self: false, basis_confirmed_at: null,
  basis_confirmed_role: null, basis_confirmed_by_self: false, can_change: true, feature_available: true,
  limits: LIMITS,
};

type Mock = { body: (storeId: string) => Record<string, unknown>; posts: unknown[] };

/** BFF 응답을 고정한다. 매장 ID 는 화면이 보낸 질의에서 읽어 되돌려 준다. */
async function mockMorningCheck(page: Page, mock: Mock) {
  await page.route('**/api/manager/morning-check**', async (route: Route) => {
    const request = route.request();
    if (request.method() === 'POST') {
      mock.posts.push(request.postDataJSON());
      const sent = request.postDataJSON() as { store_id: string };
      await route.fulfill({ json: { ...mock.body(sent.store_id), store_id: sent.store_id, configured: true,
        state: 'on', version: 1, epoch: 1, check_time: '09:30', monthly_budget_krw: 30000,
        changed_at: '2026-10-10T01:00:00Z', changed_by_role: 'owner', changed_by_self: true,
        basis_confirmed_at: '2026-10-10T01:00:00Z', basis_confirmed_role: 'owner', basis_confirmed_by_self: true } });
      return;
    }
    const storeId = new URL(request.url()).searchParams.get('store_id') ?? '';
    await route.fulfill({ json: { ...mock.body(storeId), store_id: storeId } });
  });
}

test('설정 허브에서 아침 점검으로 갈 수 있다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  // 만들어 놓고 링크가 없으면 URL 을 아는 사람만 도달한다.
  await seedTo('onboarding:active');
  await page.goto('/settings');
  await page.getByRole('link', { name: /아침 점검/ }).first().click();
  await expect(page).toHaveURL(/\/settings\/morning-check/);
});

test('🔒 기본은 꺼짐이고 시각과 한도는 비어 있다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await mockMorningCheck(page, { body: () => ({ ...BLANK }), posts: [] });
  await page.goto('/settings/morning-check');

  await expect(page.getByRole('heading', { name: '아침 점검', level: 2 })).toBeVisible();
  await expect(page.getByText('꺼짐', { exact: true })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: /아침 점검 사용/ })).not.toBeChecked();
  await expect(page.getByLabel('점검 시각')).toHaveValue('');
  await expect(page.getByLabel(/매장 월 비용 한도/)).toHaveValue('');
  await expect(page.getByRole('checkbox', { name: /근거와 동의를 확인했습니다/ })).toHaveCount(0);
});

test('🔒 시각, 한도, 근거·동의 확인을 모두 채워야 켤 수 있고, 켜면 그 값이 서버로 간다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  const mock: Mock = { body: () => ({ ...BLANK }), posts: [] };
  await mockMorningCheck(page, mock);
  await page.goto('/settings/morning-check');

  await page.getByRole('checkbox', { name: /아침 점검 사용/ }).check();
  const turnOn = page.getByRole('button', { name: '아침 점검 켜기' });
  await expect(turnOn).toBeDisabled();
  await page.getByLabel('점검 시각').selectOption('09:30');
  await page.getByLabel(/매장 월 비용 한도/).fill('30000');
  await expect(turnOn).toBeDisabled();
  await page.getByRole('checkbox', { name: /근거와 동의를 확인했습니다/ }).check();
  await expect(turnOn).toBeEnabled();
  await turnOn.click();

  await expect(page.getByText(/아침 점검을 켰습니다/)).toBeVisible();
  expect(mock.posts).toHaveLength(1);
  expect(mock.posts[0]).toMatchObject({ enabled: true, check_time: '09:30', monthly_budget_krw: 30000,
    basis_confirmed: true, expected_version: 0, expected_epoch: 0 });
});

test('🔒 한도가 상한을 넘으면 켜기 버튼이 열리지 않는다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await mockMorningCheck(page, { body: () => ({ ...BLANK }), posts: [] });
  await page.goto('/settings/morning-check');

  await page.getByRole('checkbox', { name: /아침 점검 사용/ }).check();
  await page.getByLabel('점검 시각').selectOption('09:30');
  await page.getByLabel(/매장 월 비용 한도/).fill('300001');
  await page.getByRole('checkbox', { name: /근거와 동의를 확인했습니다/ }).check();
  await expect(page.getByText(/300,000원 이하의 정수로 입력/)).toBeVisible();
  await expect(page.getByRole('button', { name: '아침 점검 켜기' })).toBeDisabled();
});

test('🔒 권한이 없는 역할에는 입력 칸 없이 읽기 전용 안내만 보인다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await mockMorningCheck(page, { body: () => ({ ...BLANK, can_change: false }), posts: [] });
  await page.goto('/settings/morning-check');

  await expect(page.getByText(/점주나 본사 관리자만 바꿀 수 있습니다/)).toBeVisible();
  await expect(page.getByRole('checkbox')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /켜기|끄기|저장/ })).toHaveCount(0);
});

test('🔒 기능이 닫혀 있으면 이유를 적고 켜기를 막는다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await mockMorningCheck(page, { body: () => ({ ...BLANK, feature_available: false }), posts: [] });
  await page.goto('/settings/morning-check');

  await expect(page.getByText(/지금 이 환경에서는 아침 점검 기능을 제공하지 않습니다/)).toBeVisible();
  await expect(page.getByRole('checkbox', { name: /아침 점검 사용/ })).toBeDisabled();
});

test('🔒 접근이 막힌 계정에는 설정 대신 안내가 보인다 [W-MORNING-CHECK]', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await page.route('**/api/manager/morning-check**', (route) =>
    route.fulfill({ status: 403, json: { code: 'forbidden' } }));
  await page.goto('/settings/morning-check');

  await expect(page.getByText(/이 계정으로는 아침 점검 설정을 볼 수 없습니다/)).toBeVisible();
  await expect(page.getByRole('checkbox')).toHaveCount(0);
});

/**
 * 🔒 320px 에서 가로로 넘치지 않는다. `.pos-content` 가 `overflow-x: hidden` 이라 문서 폭은 못 믿는다
 *    (`shell-narrow.spec.ts` 머리말). 설정 영역 안의 요소를 뷰포트와 직접 대조한다.
 */
for (const width of [320, 375]) {
  test(`${width}px 에서 아침 점검 설정이 화면 밖으로 나가지 않는다 [W-MORNING-CHECK]`, async ({ page, seedTo }) => {
    await seedTo('onboarding:active');
    await page.setViewportSize({ width, height: 900 });
    await mockMorningCheck(page, { body: () => ({ ...BLANK, configured: true, state: 'on', version: 2, epoch: 1,
      check_time: '09:30', next_check_time: '11:30', next_check_from: '2026-10-11', monthly_budget_krw: 300000,
      spent_krw: 123456, last_check: { business_date: '2026-10-09', outcome: 'budget_exhausted' },
      changed_at: '2026-10-09T01:00:00Z', changed_by_role: 'hq_admin', basis_confirmed_at: '2026-10-09T01:00:00Z',
      basis_confirmed_role: 'hq_admin' }), posts: [] });
    await page.goto('/settings/morning-check');
    await expect(page.getByText('켜짐', { exact: true })).toBeVisible();

    const overflow = await page.evaluate(() => {
      const vw = document.documentElement.clientWidth;
      const board = document.querySelector('.reg-board');
      if (!board) return { vw, boxes: -1, outside: ['.reg-board 가 없다'] };
      const nodes = [board, ...board.querySelectorAll('*')];
      const outside = nodes.filter((node) => {
        const rect = node.getBoundingClientRect();
        return rect.width > 0 && (rect.left < -1 || rect.right > vw + 1);
      }).map((node) => `${node.tagName.toLowerCase()}.${(node as HTMLElement).className}`);
      return { vw, boxes: nodes.length, outside };
    });
    expect(overflow.boxes, '설정 영역 요소를 하나도 못 찾았다').toBeGreaterThan(10);
    expect(overflow.outside, `${width}px 에서 화면 밖으로 나간 요소`).toEqual([]);
  });
}
