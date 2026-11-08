/**
 * settings-connections - 공급자 연결 추가, 수정, 해제 (P71-F049 L2).
 *
 * 작성만 했고 실행하지 않았다(이 작업 트리에서는 브라우저 시험을 돌리지 않는다). 통합 담당이 W에서
 * 실행한다. 이 시험은 백엔드 계약(PG 시험이 확인)이 아니라 화면 흐름과 폭을 확인한다.
 *
 * - 연결 BFF(`/api/manager/connections**`)를 `page.route` 로 대체한다. 그래서 어떤 시드도 연결 행을
 *   만들지 않는다.
 * - 로그인 역할은 시드 상태(`onboarding:active`)가 정한다. 그 상태의 역할이 owner 나 hq_admin 이
 *   아니면 '연결 요청' 버튼이 보이지 않고 첫 시험이 실패한다. 그때는 시드 상태를 점주 상태로
 *   바꾸거나 `canManage` 판정 경로를 확인한다.
 * - 🔒 320px 에서 입력, 선택, 버튼이 뷰포트 오른쪽 밖으로 나가지 않는지 요소 좌표로 확인한다.
 *   `.pos-content` 가 가로 넘침을 잘라 내므로 문서 `scrollWidth` 로는 이 결함이 보이지 않는다.
 */
import type { Page, Route } from '@playwright/test';
import { expect, test } from '../fixtures/seed-state';

const AT = '2026-10-10T03:00:00Z';

function connection(overrides: Record<string, unknown> = {}) {
  return {
    connection_id: '11111111-1111-4111-8111-111111111111',
    connector: 'pos',
    store_id: '22222222-2222-4222-8222-222222222222',
    provider: 'tossplace',
    status: 'pending',
    configured_at: AT,
    credential_configured: null,
    data_evidence: 'connection_record_only',
    delivery_evidence: 'none',
    effect_evidence: 'none',
    last_received_at: null,
    received_event_count: 0,
    quarantined_event_count: 0,
    external_ref_set: false,
    status_changed_at: AT,
    revoked_at: null,
    status_reason: null,
    next_action: 'wait_for_provider',
    ...overrides,
  };
}

async function stubConnections(page: Page, items: unknown[]) {
  const writes: { url: string; method: string; body: unknown }[] = [];
  await page.route('**/api/manager/connections**', async (route: Route) => {
    const request = route.request();
    if (request.method() === 'GET') {
      await route.fulfill({ json: { as_of: AT, items } });
      return;
    }
    writes.push({
      url: new URL(request.url()).pathname,
      method: request.method(),
      body: request.postDataJSON(),
    });
    await route.fulfill({ status: 201, json: { outcome: 'created', status: 'pending' } });
  });
  return writes;
}

test('점주가 연결을 요청하면 연결 대기라고 말하고 자료를 받지 않는다고 알린다', async ({
  page,
  seedTo,
}) => {
  await seedTo('onboarding:active');
  const writes = await stubConnections(page, []);
  await page.goto('/settings/connections');

  await page.getByLabel(/수집하는 데 동의합니다/).check();
  await page.getByRole('button', { name: '연결 요청' }).click();

  await expect(page.getByText(/연결을 요청했습니다/)).toBeVisible();
  await expect(page.getByText(/아직 자료를 받지 않습니다/)).toBeVisible();
  expect(writes).toHaveLength(1);
  expect(writes[0].method).toBe('POST');
  expect(writes[0].url).toBe('/api/manager/connections');
  expect(JSON.stringify(writes[0].body)).not.toMatch(/secret|token|password|credential/i);
});

test('해제는 확인 문구를 거치고, 공급자 쪽 권한이 남는다는 사실을 말한다', async ({
  page,
  seedTo,
}) => {
  await seedTo('onboarding:active');
  const writes = await stubConnections(page, [connection()]);
  await page.goto('/settings/connections');

  await page.getByRole('button', { name: '연결 해제' }).click();
  const group = page.getByRole('group', { name: '연결 해제 확인' });
  await expect(group).toContainText('이미 받은 자료와 기록은 남습니다');
  await expect(group).toContainText('공급자 쪽 권한은 이 화면에서 회수되지 않으므로');
  await group.getByRole('button', { name: '취소' }).click();
  expect(writes).toHaveLength(0);

  await page.getByRole('button', { name: '연결 해제' }).click();
  await page.getByRole('button', { name: '해제 확인' }).click();
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0].url).toMatch(/\/connections\/pos\/.+\/revoke$/);
  expect(writes[0].body).toEqual({ confirmed: true });
});

test('상태별 안내: 대기, 오류, 해제가 서로 다른 문장이다', async ({ page, seedTo }) => {
  await seedTo('onboarding:active');
  await stubConnections(page, [
    connection(),
    connection({
      connection_id: '33333333-3333-4333-8333-333333333333',
      provider: 'codef',
      status: 'error',
      status_reason: 'credential_rejected',
      next_action: 'fix_or_use_alternative',
    }),
    connection({
      connection_id: '44444444-4444-4444-8444-444444444444',
      connector: 'review',
      provider: 'google',
      status: 'revoked',
      revoked_at: AT,
      next_action: 'reconnect',
    }),
  ]);
  await page.goto('/settings/connections');

  await expect(page.getByText('연결 대기')).toBeVisible();
  await expect(page.getByText('오류', { exact: true })).toBeVisible();
  await expect(page.getByText('해제됨')).toBeVisible();
  await expect(page.getByText(/확인이 끝나기 전에는 자료를 받지 않습니다/)).toBeVisible();
  await expect(page.getByText(/다시 연결하려면/)).toBeVisible();
});

test('320px 에서 연결 화면의 입력과 버튼이 화면 밖으로 나가지 않는다', async ({
  page,
  seedTo,
}) => {
  await page.setViewportSize({ width: 320, height: 720 });
  await seedTo('onboarding:active');
  await stubConnections(page, [connection(), connection({ connection_id: '55555555-5555-4555-8555-555555555555', provider: 'codef', status: 'revoked', revoked_at: AT, next_action: 'reconnect' })]);
  await page.goto('/settings/connections');
  await expect(page.getByRole('heading', { name: '외부 서비스 연결', level: 1 })).toBeVisible();

  const outside = await page.evaluate(() => {
    const viewport = document.documentElement.clientWidth;
    const board = document.querySelector('[aria-labelledby="connections-title"]');
    if (!board) return ['보드를 찾지 못했다'];
    const found: string[] = [];
    for (const node of board.querySelectorAll('input, select, button, a, .state-badge')) {
      const box = node.getBoundingClientRect();
      if (box.width === 0 || box.height === 0) continue;
      if (box.left < -1 || box.right > viewport + 1) {
        found.push(`${node.tagName} ${node.textContent?.trim().slice(0, 20)} ${Math.round(box.left)}..${Math.round(box.right)}`);
      }
    }
    return found;
  });
  expect(outside).toEqual([]);
});
