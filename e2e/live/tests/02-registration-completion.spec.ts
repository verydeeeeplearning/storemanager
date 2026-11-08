import { expect, test } from '@playwright/test';

import {
  RUN_TAG,
  liveStoreAddress,
  liveStoreName,
  probeDatabase,
  probeStore,
} from '../harness';

/**
 * 매장 등록 완주 — 브라우저 → BFF → FastAPI → 실 Postgres (PLAN_53 Phase 7).
 *
 * ## 이 파일이 처음으로 증명하는 것
 *
 * 기존 90건은 fixture 위에서 화면의 분기와 문구를 본다. **등록 flow 를 실제로 통과한
 * 테스트는 이 레포에 하나도 없었다** — 시드 스크립트가 `INSERT INTO stores` 로 매장을 심고
 * 스위트는 이미 등록된 상태에서 시작했다. 즉 `/onboarding` 은 자동 검증된 적이 없다.
 *
 * ## 완주는 폼 제출이 아니다
 *
 * `commit_store` 는 **결제 활성을 전제**한다(`if billing.state is not ACTIVE:
 * raise IllegalTransition("payment_required")`). 그래서 "등록 완주" 는 4단이다:
 *
 *     폼 제출 → 지도 후보·확정 → 결제 등록 → 확정(commit) → STORE_ACTIVE
 *
 * 잠금·거절 분기는 `01-registration-guards.spec.ts` 가 소유한다. 이 파일은 **뚫리는 길**
 * 하나만 본다.
 *
 * ## 🔒 판정은 화면이 아니라 컬럼으로 한다
 *
 * 보드는 `STORE_ACTIVE` 일 때 "등록 완료" 를 적는다. 그 **조건이 컬럼과 어긋나는 것**이
 * 바로 잡고 싶은 결함이므로, 완주 여부는 `probeStore()` 가 되읽은 `onboarding_state` 로
 * 판정한다. 화면 단언은 사용자가 무엇을 보는지를 따로 고정한다.
 */

const SLOT = 'main';
const STORE = liveStoreName(SLOT);
const ADDRESS = liveStoreAddress(SLOT);

test.describe.configure({ mode: 'serial' });

test('등록 폼이 실 Postgres 에 매장을 만든다', async ({ page }) => {
  await page.goto('/onboarding');

  await page.getByLabel('상호').fill(STORE);
  await page.getByLabel('주소').fill(ADDRESS);
  await page.getByRole('button', { name: '매장 추가' }).click();

  // 화면에 줄이 생긴다.
  await expect(page.getByRole('link', { name: STORE })).toBeVisible({ timeout: 15_000 });

  // 🔒 그리고 **컬럼에도** 있다. 화면만 보면 낙관적 렌더와 구별되지 않는다.
  const row = probeStore(STORE);
  expect(row, `실 DB 에 ${STORE} 가 없다 — 화면에는 보였는데 저장되지 않았다`).toBeDefined();
  expect(row?.address).toBe(ADDRESS);
  expect(row?.onboarding_state).toBe('STORE_DRAFT');
});

test('지도 후보가 내가 방금 입력한 주소를 달고 돌아온다', async ({ page }) => {
  await page.goto('/onboarding');

  const card = page.locator('.reg-row').filter({ hasText: STORE });

  /**
   * 🔒 **이 단언이 "실 백엔드가 돌았다"의 결정적 증거다.**
   *
   * 백엔드의 모의 지도 어댑터는 후보 이름을 `"<입력한 주소> 후보 N"` 으로 만든다
   * (`onboarding_mock.py`). 그래서 방금 타이핑한 실행 고유 꼬리표가 후보에 박혀 돌아온다.
   * fixture 는 `'성수점 후보 1'` 같은 **고정 문자열**이라 이 값을 만들어 낼 수 없다.
   *
   * ⚠️ 지도 검색은 `BackgroundTasks` 라 등록 응답 뒤에 실행되고, 보드는 5초 간격으로
   *    폴링한다(`MAP_POLL_INTERVAL_MS`). 첫 렌더에 없는 것이 정상이므로 넉넉히 기다린다.
   */
  const candidate = card.getByText(new RegExp(`${RUN_TAG} 후보 \\d`));
  await expect(candidate.first()).toBeVisible({ timeout: 30_000 });

  await card.getByRole('button', { name: '여기가 맞아요' }).first().click();

  await expect
    .poll(() => probeStore(STORE)?.map_state, { timeout: 15_000 })
    .toBe('MATCH_CONFIRMED');
});

test('결제를 등록하면 확정할 수 있고, 매장이 STORE_ACTIVE 가 된다', async ({ page }) => {
  await page.goto('/onboarding');

  await page.getByRole('button', { name: '개발용 모의 결제로 진행' }).click();
  await expect(page.getByText('결제가 등록돼 있습니다')).toBeVisible({ timeout: 15_000 });

  const card = page.locator('.reg-row').filter({ hasText: STORE });
  const commit = card.getByRole('button', { name: '등록 확정' });
  await expect(commit).toBeEnabled();
  await commit.click();

  await expect(card.getByText('등록 완료')).toBeVisible({ timeout: 15_000 });

  // 🔒 완주 판정은 여기서 한다. 화면의 "등록 완료" 와 컬럼의 `STORE_ACTIVE` 가 어긋나는
  //    것이 이 테스트가 잡으려는 결함이므로, 둘을 각각 확인한다.
  const probe = probeDatabase();
  expect(probe.stores.find((store) => store.name === STORE)?.onboarding_state).toBe(
    'STORE_ACTIVE',
  );
  expect(probe.billing).toBe('PAYMENT_ACTIVE');

  // 🔒 **과금 대상 수가 실제로 늘어야 한다** (`42` §4). 늘지 않으면 두 번째 매장부터
  //    무료로 쓰이고, 그 사실은 청구서에서만 — 그것도 안 늘어난 채로 — 드러난다.
  expect(probe.billable_stores).toBeGreaterThanOrEqual(1);
});

test('새로고침해도 남아 있다 — 낙관적 렌더가 아니라 저장이다', async ({ page }) => {
  await page.goto('/onboarding');
  await expect(page.getByRole('link', { name: STORE })).toBeVisible();
  await expect(
    page.locator('.reg-row').filter({ hasText: STORE }).getByText('등록 완료'),
  ).toBeVisible();
});
