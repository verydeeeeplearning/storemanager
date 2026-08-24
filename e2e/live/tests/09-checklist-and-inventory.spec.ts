import { expect, test } from '@playwright/test';

import {
  LIVE_API_PORT,
  liveStoreName,
  probeInventory,
  probeOperations,
  probeStore,
  seedStore,
} from '../harness';

/**
 * 점검 **면제** 완주 + 재고→발주안→CSV 완주, 3개 매장에서 반복 (PLAN_54 M2 Exit ③④).
 *
 * ## 왜 `07` 을 그대로 늘리지 않았나
 *
 * `07-operations-and-tasks.spec.ts` 는 이미 "개시→증빙" 을 실 PG 로 증명한다. 그 파일의
 * `beforeAll` 은 세션 하나에 항목을 **하나만** 두고 그 하나를 증빙으로 끝까지 쓴다 —
 * 면제로 쓸 두 번째 항목이 없다. 세션을 공유하며 항목을 끼워 넣으면 두 파일의 상태가
 * 얽혀서 어느 쪽을 고쳐도 다른 쪽이 흔들린다. 그래서 이 파일은 **자기 세션**을 만든다.
 *
 * 🔴 **`operationKind` 는 `close` 를 쓴다** — `open` 을 쓰면 `07` 이 SEED 매장에 이미
 *    만들어 둔 (매장·`open`·오늘) 세션과 `operation_session_conflict` 409 로 충돌한다
 *    (`reset_live_e2e.py` 의 주석이 이 함정을 미리 적어 뒀다).
 *
 * ## 재고 → 발주안 → CSV
 *
 * `OrderProposalStart` 는 **재고에 알려진 품목**으로만 발주안을 만든다(`known.length===0`
 * 이면 버튼 자체가 없다) — 그래서 먼저 `InventoryEntryForm` 으로 품목을 하나 적어야
 * 발주안 만들기 문이 열린다. 두 폼이 `/store/inventory` 에 함께 떠서 "지금 남은 수량"
 * 라벨이 **양쪽에 다 있다** — `getByLabel` 로 걸면 strict-mode 위반이라, 폼 필드는
 * `id` 선택자(`#start-onhand` 등)로 짚는다.
 *
 * 🔒 **판정은 화면이 아니라 컬럼으로 한다.** `probeOperations`·`probeInventory` 가 실
 *    Postgres 를 되읽는다.
 */

const API = `http://127.0.0.1:${LIVE_API_PORT}`;
/** `scripts/run_local_dev_api.DEV_BEARER_TOKEN` — 이 API 가 통과시키는 유일한 토큰. */
const DEV_TOKEN = 'e2e-mock-access-token';
const ITEM_ID = 'closing-till-check';
const ITEM_LABEL = '마감 시재 확인';

/** 오늘(서울). 🔒 UTC 로 자르면 한국 00~09시에 어제가 박혀 세션이 화면에서 사라진다. */
function seoulToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
}

type Target = { slot: string; store: () => { id: string; name: string } };

const TARGETS: Target[] = [
  { slot: 'seed', store: () => seedStore() },
  {
    slot: 'main',
    store: () => {
      const found = probeStore(liveStoreName('main'));
      if (!found) throw new Error(`${liveStoreName('main')} 가 없다 — 02 가 먼저 돌아야 한다`);
      return found;
    },
  },
  {
    slot: 'second',
    store: () => {
      const found = probeStore(liveStoreName('second'));
      if (!found) throw new Error(`${liveStoreName('second')} 가 없다 — 03 이 먼저 돌아야 한다`);
      return found;
    },
  },
];

for (const target of TARGETS) {
  test(`점검 면제 + 발주 CSV 완주 — ${target.slot} 매장 [M2 Exit ③④]`, async ({
    page,
    playwright,
  }) => {
    const store = target.store();

    // ── 없는 걸음(템플릿·세션 생성 화면)은 제품 자신의 API 로 심는다 (07 과 같은 규약).
    const api = await playwright.request.newContext({
      baseURL: API,
      extraHTTPHeaders: { authorization: `Bearer ${DEV_TOKEN}` },
    });

    // 🔴 `assignable-members` 로 "나 자신" 을 찾지 않는다 — 그 문은
    //    `membership.store_id=%s` **정확히 일치**만 본다(`control_plane.py`
    //    `list_assignable_members`). 시드 매장은 로컬 전용으로 매장 범위 멤버십을
    //    따로 갖지만(`harness.ts`의 `seedStore()` 주석), `main`/`second` 는 이 스위트가
    //    실 온보딩으로 만든 매장이라 점주 멤버십이 **`store_id IS NULL`**(테넌트 전체)
    //    이다 — production 과 같은 모양이다. 그래서 그 둘에서는 목록이 항상 비고,
    //    "점주 자신이 배정 대상에 없다" 로 죽는다(2026-08-24 실측). dev 우회 토큰은
    //    매장에 상관없이 항상 이 actor 하나로 풀린다(`run_local_dev_api.py` 의
    //    `ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", None)`) — 그 값을
    //    직접 쓴다.
    const ownerId = '00000000-0000-4000-8000-0000000000a1';

    const now = new Date();
    const template = await api.post('/v1/operations/templates', {
      data: {
        storeId: store.id,
        operationKind: 'close',
        effectiveFrom: now.toISOString(),
        timezone: 'Asia/Seoul',
        calendarRule: 'business-day',
        items: [
          {
            itemId: ITEM_ID,
            label: ITEM_LABEL,
            requiredRole: 'staff',
            dueOffsetMinutes: 30,
            severityOnMiss: 'critical',
            evidenceRule: {
              allowedKinds: ['acknowledgment'],
              minimumCount: 1,
              acknowledgmentRequired: true,
            },
            privacyClass: 'internal',
          },
        ],
      },
    });
    expect(template.status(), await template.text()).toBe(201);

    const created = await api.post('/v1/operations/sessions', {
      data: {
        storeId: store.id,
        operationKind: 'close',
        businessDate: seoulToday(),
        templateVersion: 1,
        dueAt: new Date(now.getTime() + 3_600_000).toISOString(),
        assignments: [{ itemId: ITEM_ID, assigneeId: ownerId }],
      },
    });
    expect(created.status(), await created.text()).toBe(201);
    const sessionId = (await created.json()).data.sessionId;

    await api
      .post(`/v1/operations/sessions/${sessionId}/open?storeId=${store.id}`)
      .then(async (response) => expect(response.status(), await response.text()).toBe(200));
    await api.dispose();

    const selected = await page.request.post('/api/stores/select', { data: { storeId: store.id } });
    expect(selected.status(), await selected.text()).toBe(200);

    // ── 면제 완주.
    await page.goto(`/ops/sessions/${sessionId}`);
    await expect(page.getByText(ITEM_LABEL)).toBeVisible({ timeout: 15_000 });
    await page.getByRole('button', { name: '면제 · 재배정' }).click();
    await page.getByRole('button', { name: '다른 방법으로 확인함' }).click();
    await expect(page.getByText(/면제됨/)).toBeVisible({ timeout: 15_000 });

    const ops = probeOperations(store.id);
    expect(ops.items.waived ?? 0, `면제가 DB 에 남지 않았다: ${JSON.stringify(ops.items)}`).toBe(1);

    // ── 재고 → 발주안 → CSV 완주.
    // 🔴 재고 입력 폼은 기본으로 접혀 있다(`InventoryEntryForm`의 `tab==='none'`) — 먼저
    //    "재고 적기" 를 눌러야 `#sku-0` 등이 DOM 에 나타난다.
    await page.goto('/store/inventory');
    await page.getByRole('button', { name: '재고 적기' }).click();
    await page.locator('#sku-0').fill(`원두-${target.slot}`);
    await page.locator('#unit-0').fill('kg');
    await page.locator('#quantity-0').fill('10');
    await page.locator('#usage-0').fill('2');
    await page.locator('#cost-0').fill('5000');
    await page.getByRole('button', { name: '재고 기록하기' }).click();
    await expect(page.getByText('재고를 기록했습니다.')).toBeVisible({ timeout: 15_000 });

    await page.getByRole('button', { name: '발주안 만들기' }).click();
    await expect(page.locator('#start-sku')).toBeVisible({ timeout: 15_000 });
    await page.locator('#start-onhand').fill('10');
    await page.locator('#start-usage').fill('2');
    await page.locator('#start-cost').fill('5000');
    await page.getByRole('button', { name: '발주안 만들기' }).click();
    await expect(page.getByText(/발주안을 만들었습니다/)).toBeVisible({ timeout: 15_000 });

    const inventory = probeInventory(store.id);
    expect(inventory.inventory_items, 'inventory_items 가 DB 에 남지 않았다').toBeGreaterThanOrEqual(1);
    expect(
      inventory.order_recommendations,
      '발주 제안이 DB 에 남지 않았다',
    ).toBeGreaterThanOrEqual(1);

    // 🔒 발주안이 반복 실행마다 쌓인다(reset 이 `orders` 를 지우지 않는다) — `.last()` 로
    //    이번 실행이 만든 것을 겨눈다.
    await page.locator('a[href*="/store/orders/"]').last().click();
    await expect(page).toHaveURL(/\/store\/orders\//);
    await page.getByRole('button', { name: '발주서 만들기 — 표 파일 (CSV)' }).click();
    await expect(page.getByText('발주서를 만들었습니다.')).toBeVisible({ timeout: 15_000 });
  });
}
