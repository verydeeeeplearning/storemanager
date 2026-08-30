import type { Page } from '@playwright/test';
import { expect, test } from '@playwright/test';

import { probeDatabase, probeMargin, seedStore } from '../harness';

/**
 * 마진 완주 — 빈 화면 → 직접 입력 → 계산 → 근거 → 알림함 카드 (PLAN_54 C2 Phase 7).
 *
 * ## 이 파일이 처음으로 증명하는 것
 *
 * C2 는 이 화면에 네 가지를 붙였다 — 버려진 필드(Ph1)·또래 표준(Ph2)·수기 입력(Ph3·4)·
 * 추이(Ph5)·관찰 기록(Ph6). 각 조각은 유닛과 통합 테스트가 지키지만, **그 조각들이
 * 이어져 하나의 걸음이 되는지**는 아무도 보지 않았다. 조각별 초록은 이 레포에서
 * 반복적으로 거짓말을 했다 — 배선은 있는데 돌지 않고, 화면은 권하는데 길이 막혀 있었다.
 *
 * ## 걸음
 *
 *     매장 선택 → 마진 화면(빈 상태) → 직접 입력 → 숫자가 뜬다
 *       → 근거로 남기기 → 알림함 카드가 생기고 **그 카드가 열린다**
 *
 * ## 🔒 판정은 화면이 아니라 컬럼으로
 *
 * "기록했습니다" 는 화면 문구다. 그 문구가 실 DB 와 어긋나는 것이 잡으려는 결함이므로,
 * `probeMargin()` 이 `margin_snapshots`·`margin_exceptions`·`manager_cases` 를 되읽는다.
 * 출발 상태는 `reset_live_e2e.py` 가 비우므로 **0 → 1 델타**로 판정할 수 있다 —
 * `>= 1` 로 재면 지난 실행이 남긴 한 건이 이번 실행의 무위를 덮는다.
 *
 * ## 🔴 왜 이 스위트가 등록한 매장이 아니라 **시드 매장**인가
 *
 * 관찰 기록 트리거는 행위자의 멤버십이 그 매장 범위이거나 `store_id IS NULL` 이기를
 * 요구한다. 그런데 로컬 시드(`seed_local_dev.py`)는 dev 점주에게 **매장 범위** 행 하나만
 * 만든다 — 시드 매장에 매인 행이다. 그래서 `02` 가 새로 등록한 매장으로 기록을 시도하면
 * `42501` 로 막힌다(2026-08-22 실측).
 *
 * ⚠️ **이것은 제품 결함이 아니라 로컬 시드의 모양**이다. production 에서 가입한 점주는
 *    `onboarding._grant_membership` 이 만든 `store_id IS NULL` 행 하나만 갖고, 그 경우
 *    모든 매장에서 통과한다 — 그 갈래는
 *    `test_margin_case_projection_pg.py::test_a_tenant_wide_owner_can_record_the_observation`
 *    이 지킨다. 여기서는 **로컬에서 실제로 도달 가능한 갈래**를 완주시킨다.
 */

/** 🔒 **일부러 적자다**(원가 > 판매가). 손실 메뉴만이 `negative_margin` → high impact →
 *     알림함 카드를 만든다. 흑자로 넣으면 카드가 0건이고 완주의 마지막 칸이 비어 버린다. */
const MENU_ID = 'live-loss';
const SELL_PRICE = 3000;
const UNIT_COST = 5000;
const UNITS = 4;

test.describe.configure({ mode: 'serial' });

function activeStore(): { id: string; name: string } {
  const row = seedStore();
  expect(
    row.onboarding_state,
    '전제 위반: 시드 매장이 STORE_ACTIVE 가 아니다 — 마진은 열리지 않는다',
  ).toBe('STORE_ACTIVE');
  return { id: row.id, name: row.name };
}

/**
 * 보고 있는 매장을 못박고 마진 화면을 연다.
 *
 * 🔴 **테스트마다 다시 해야 한다.** Playwright 는 `test()` 마다 새 브라우저 컨텍스트를
 *    주므로 앞 테스트에서 심은 쿠키가 남지 않는다 — `describe.serial` 도 그것을 바꾸지
 *    않는다. 이걸 한 번만 하고 넘어갔더니 `selectStore` 가 `stores[0]` 로 떨어져
 *    **입력이 엉뚱한 매장에 저장**됐고, 화면은 정상으로 보였다(2026-08-22 실측).
 *
 * 🔒 그래서 화면 부제로 **어느 매장을 보고 있는지**를 함께 단언한다. 쿠키가 다시
 *    빠지면 저장 위치가 아니라 여기서 먼저 터진다.
 */
async function openMarginFor(page: Page, store: { id: string; name: string }) {
  const response = await page.request.post('/api/stores/select', {
    data: { storeId: store.id },
  });
  expect(response.status(), await response.text()).toBe(200);
  await page.goto('/store/margin');
  await expect(page.locator('.pos-head-title')).toContainText(store.name, { timeout: 15_000 });
}

test('전제와 출발 상태 — 활성 매장이 있고, 그 매장의 마진 근거는 비어 있다', async ({
  page,
}) => {
  const store = activeStore();

  // 🔒 출발이 0 이어야 아래 델타 단언이 의미를 갖는다. 리셋이 조용히 실패하면 여기서 터진다.
  expect(
    probeMargin(store.id).snapshots,
    '출발 상태에 관찰 기록이 남아 있다 — 리셋이 돌지 않았다',
  ).toBe(0);

  await openMarginFor(page, store);
});

test('직접 입력이 실 Postgres 까지 가고, 마진이 계산돼 돌아온다', async ({ page }) => {
  const store = activeStore();
  await openMarginFor(page, store);

  await page.getByLabel('메뉴 코드').fill(MENU_ID);
  await page.getByLabel('메뉴 이름').fill('라이브 적자메뉴');
  await page.getByLabel('판매가 (원)').fill(String(SELL_PRICE));
  await page.getByLabel('한 개당 재료비 (원)').fill(String(UNIT_COST));
  await page.getByLabel('오늘 판매 수량').fill(String(UNITS));
  await page.getByRole('button', { name: '저장하고 마진 다시 계산' }).click();

  await expect(page.getByRole('status')).toContainText('기록했습니다', { timeout: 15_000 });

  // 🔒 화면 문구가 아니라 **컬럼**으로 확인한다.
  const counts = probeMargin(store.id);
  expect(counts.menu_costs, '원가가 저장되지 않았다').toBeGreaterThanOrEqual(1);
  expect(counts.sales, '판매량이 저장되지 않았다').toBeGreaterThanOrEqual(1);

  // 그리고 그 값이 **되읽혀 화면에 계산돼** 나온다. 저장만 되고 계산이 안 되면
  // 점주에게는 아무 일도 일어나지 않은 것과 같다.
  await page.reload();
  await expect(page.getByText('라이브 적자메뉴').first()).toBeVisible({ timeout: 15_000 });
});

test('🔴 근거로 남기면 불변 스냅샷이 생기고 알림함 카드가 만들어진다', async ({ page }) => {
  const store = activeStore();
  await openMarginFor(page, store);

  await page.getByRole('button', { name: '이 계산을 근거로 남기기' }).click();

  const status = page.getByRole('status');
  await expect(status).toContainText('근거를 남겼습니다', { timeout: 20_000 });
  await expect(status).toContainText('알림함으로 보냈습니다');

  // 🔒 **0 → 1 델타.** 출발이 0 임을 앞 테스트가 확인했다.
  const counts = probeMargin(store.id);
  expect(counts.snapshots, '스냅샷이 실 DB 에 없다 — 화면만 성공했다').toBe(1);
  expect(counts.exceptions, '적자 메뉴인데 예외가 탐지되지 않았다').toBeGreaterThanOrEqual(1);
  expect(counts.cases, '알림함 카드가 만들어지지 않았다').toBeGreaterThanOrEqual(1);
});

test('그 카드는 실제로 열린다 — 행이 있는 것과 점주가 볼 수 있는 것은 다르다', async ({
  page,
}) => {
  const store = activeStore();
  const caseIds = probeDatabase().margin_case_ids[store.id] ?? [];

  // 🔒 양성 대조 — 카드가 0건이면 아래 반복이 통째로 공허하다.
  expect(caseIds.length, 'F05 카드가 없다 — 앞 테스트가 만들지 못했다').toBeGreaterThanOrEqual(1);

  await page.goto(`/cases/${caseIds[0]}`);

  // 404·403 이면 근거는 남았는데 점주는 못 본다 — 그건 완주가 아니다.
  await expect(page.locator('body')).not.toContainText('찾을 수 없습니다');
  await expect(page.locator('body')).not.toContainText('이 기능을 사용할 수 없습니다');
});

test('🔒 다시 눌러도 카드가 둘로 늘지 않는다 — 동일 사건 1카드', async ({ page }) => {
  const store = activeStore();
  const before = probeMargin(store.id);

  await openMarginFor(page, store);
  await page.getByRole('button', { name: '이 계산을 근거로 남기기' }).click();

  // 🔴 그리고 **그 사실을 말한다.** "기록했습니다" 만 돌려주면 점주는 방금 넣은 매출이
  //    이 근거에 포함된 줄로 읽는다 — 포함돼 있지 않다.
  await expect(page.getByRole('status')).toContainText('이미', { timeout: 20_000 });
  await expect(page.getByRole('status')).toContainText('그 뒤 들어온 자료는 이 기록에 없습니다');

  const after = probeMargin(store.id);
  expect(after.snapshots).toBe(before.snapshots);
  expect(after.cases).toBe(before.cases);
});
