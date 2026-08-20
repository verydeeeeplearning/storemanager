import { expect, test, type Page } from '@playwright/test';

import { liveStoreAddress, liveStoreName, probeDatabase, probeStore } from '../harness';

/**
 * 등록이 **거절되어야 하는 자리들** — 실 백엔드 (PLAN_53 Phase 7).
 *
 * ## 왜 완주보다 이쪽이 중요한가
 *
 * 뚫리는 길은 한 번 뚫리면 눈에 보인다. 잠겨야 하는 문은 **열려 있어도 아무 일이 안
 * 일어나므로** 조용히 열린 채로 남는다. `commit` 이 결제 없이 통과하면 화면은 정상이고
 * 로그도 조용하며, 그 사실은 청구서에서만 — 그것도 안 나간 채로 — 드러난다.
 *
 * ## 🔒 화면과 백엔드를 **따로** 확인한다
 *
 * 확정 버튼은 `disabled={pending || !confirmed || !paid}` 라 UI 로는 잠긴 문을 두드릴 수
 * 없다. 그래서 잠금은 화면으로, 거절은 **BFF 직접 호출**로 각각 본다. 둘은 다른 주장이다:
 *
 * - 화면 잠금이 없으면 → 사용자가 실패할 요청을 보낸다(나쁜 UX)
 * - 백엔드 거절이 없으면 → 버튼만 되살리면 무료로 확정된다(**게이트 소멸**)
 *
 * `page.request` 는 브라우저 컨텍스트의 쿠키를 그대로 쓰므로, 이 호출도 실제 사용자와
 * 같은 신원으로 나간다 — 별도 인증 우회가 아니다.
 *
 * ## ⚠️ 이 파일은 **미결제 상태**를 요구한다
 *
 * 결제는 테넌트 단위이고 한 번 활성이면 계속 활성이다. `02-*` 가 결제를 켜므로 이 파일이
 * **먼저** 돌아야 한다 — 파일명의 `01` 이 그 순서를 만든다.
 */

const SLOT = 'guard';
const STORE = liveStoreName(SLOT);
const ADDRESS = liveStoreAddress(SLOT);
const TWIN = liveStoreName('twin');

test.describe.configure({ mode: 'serial' });

async function register(page: Page, name: string, address: string): Promise<void> {
  await page.getByLabel('상호').fill(name);
  await page.getByLabel('주소').fill(address);
  await page.getByRole('button', { name: '매장 등록' }).click();
}

test('같은 주소를 다시 등록하면 409 가 아니라 한 번 묻는다 [D3]', async ({ page }) => {
  /**
   * ⚠️ **대화까지 한 테스트 안에서 끝낸다.** `test()` 마다 새 페이지가 열리므로 대화는
   *    클라이언트 상태(`useState`)와 함께 사라진다. `mode: 'serial'` 이 공유하는 것은
   *    **DB 상태이지 화면 상태가 아니다** — 나눠 썼다가 실제로 여기서 걸렸다.
   */
  await page.goto('/onboarding');
  await register(page, STORE, ADDRESS);
  await expect(page.getByRole('link', { name: STORE })).toBeVisible({ timeout: 15_000 });

  // 두 번째 — 같은 주소다. `_similar` 는 `address_normalized` 동일로 판정한다.
  await register(page, TWIN, ADDRESS);

  /**
   * 🔒 **유사 매장은 오류가 아니다.** 분점·양수도는 정상 경로이므로 409 로 막으면
   *    실제 사용자를 막는다. 계약은 `200 + similar[]` 이고 화면은 **한 번 묻는다**.
   *    (`23` §2.3.1 · 스키마도 같은 결정을 한다 — `ix_stores_similar` 는 NON-UNIQUE.)
   */
  const dialog = page.getByRole('alertdialog', { name: '이미 등록한 매장인가요?' });
  await expect(dialog).toBeVisible({ timeout: 15_000 });
  await expect(dialog).toContainText(STORE);

  /**
   * 🔴 **여기서부터는 알려진 결함을 고치지 않고 등재한다** (PLAN_53 §13 과 같은 방식).
   *
   * `StoreRegistrationBoard` 의 주석은 이 대화를 이렇게 설명한다:
   *   *"1회 질문이다. **'예'를 고르면 방금 만든 것을 정리하고**, '아니오'면 그대로 간다."*
   *
   * 그런데 핸들러는 `onClick={() => setSimilar([])}` 뿐이다 — **아무것도 정리하지 않는다.**
   * 매장은 이미 만들어져 있고(그건 의도된 설계다), 사용자가 "같은 매장이에요" 라고
   * 답해도 그 중복은 그대로 남는다. 즉 **주석이 약속한 동작이 코드에 없다.**
   * 과금 단위가 매장이므로 이 중복은 지저분한 목록이 아니라 **청구 대상**이다.
   *
   * 올바른 동작이 무엇인지는 제품 결정이다 — 방금 만든 것을 지울지, 아니면 애초에
   * 만들지 않고 물을지(그러면 `23` §2.3.1 의 "이미 만들어졌다" 설계를 뒤집는다).
   * 그래서 여기서는 **현재 동작을 못박기만** 한다. 누군가 고치면 이 단언이 빨개지고,
   * 그때 이 주석과 계획서를 함께 갱신하게 된다.
   */
  await dialog.getByRole('button', { name: '네 — 같은 매장이에요' }).click();
  await expect(dialog).toBeHidden();

  const sameAddress = probeDatabase().stores.filter((store) => store.address === ADDRESS);
  expect(
    sameAddress.map((store) => store.name).sort(),
    '중복이 정리됐다면 이 결함이 고쳐진 것이다 — PLAN_53 §13 과 이 테스트를 함께 갱신하라',
  ).toEqual([STORE, TWIN].sort());
});

test('지도를 확정하기 전에는 확정이 잠긴다 — 화면과 백엔드가 다른 사유를 댄다', async ({
  page,
}) => {
  await page.goto('/onboarding');
  const card = page.locator('.reg-row').filter({ hasText: STORE });

  await expect(card.getByRole('button', { name: '등록 확정' })).toBeDisabled();
  await expect(card).toContainText('지도에서 위치를 먼저 확정해 주세요');

  // 🔒 버튼만 흐린 것이 아니라 **백엔드가 실제로 막는지** 본다. 여기가 열려 있으면
  //    버튼 하나만 되살려도 사용자가 고른 적 없는 좌표로 매장이 확정된다.
  const store = probeStore(STORE);
  expect(store?.map_state).not.toBe('MATCH_CONFIRMED');

  const response = await page.request.post(`/api/onboarding/stores/${store?.id}/commit`);
  expect(response.status(), '지도 미확정인데 확정이 통과했다').toBe(409);

  /**
   * ⚠️ **화면은 지도를, 백엔드는 결제를 먼저 댄다** (실측 2026-08-20).
   *
   * 지금 두 조건이 **다 미충족**인데 각자 자기 순서의 첫 미충족 사유를 말한다:
   *
   *     화면   `disabled={… || !confirmed || !paid}` → 힌트는 `!confirmed` 부터
   *     백엔드 `commit_store` → **결제 검사가 지도 검사보다 위**에 있다
   *
   * 둘 다 참이라 결함은 아니다. 다만 이 순서 때문에 **`map_not_confirmed` 는 결제가
   * 활성일 때만 도달 가능한 분기**이고, 그래서 그쪽은 `03-*` 가 따로 본다.
   * (여기서 `map_not_confirmed` 를 기대했다가 실제로 틀렸다 — 읽고 짐작한 순서였다.)
   */
  expect((await response.json()).detail).toBe('payment_required');
});

test('지도를 확정해도 미결제면 잠기고, 백엔드도 거절한다', async ({ page }) => {
  await page.goto('/onboarding');
  const card = page.locator('.reg-row').filter({ hasText: STORE });

  await card.getByRole('button', { name: '여기가 맞아요' }).first().click();
  await expect.poll(() => probeStore(STORE)?.map_state, { timeout: 15_000 }).toBe(
    'MATCH_CONFIRMED',
  );

  // 🔒 잠근 것만으로는 부족하다 — **해제 조건**을 말해야 한다. 이제 남은 사유는 결제뿐이고,
  //    화면은 지도 사유를 더 이상 말하면 안 된다(그건 틀린 안내다).
  await page.reload();
  await expect(card.getByRole('button', { name: '등록 확정' })).toBeDisabled();
  await expect(card).toContainText('결제를 등록하면 확정됩니다');
  await expect(card).not.toContainText('지도에서 위치를 먼저 확정해 주세요');

  const response = await page.request.post(
    `/api/onboarding/stores/${probeStore(STORE)?.id}/commit`,
  );
  expect(response.status(), '미결제인데 확정이 통과했다 — 게이트가 사라졌다').toBe(409);
  expect((await response.json()).detail).toBe('payment_required');
});

test('거절된 결제 토큰은 게이트를 열지 않는다', async ({ page }) => {
  await page.goto('/onboarding');

  /**
   * 🔒 **성공 + 토큰**이 함께여야 활성이다(`opens_the_gate`). 토큰 없이 활성화하면
   *    다음 청구가 불가능한 유료 구독이 선다.
   *
   * 화면의 모의 결제 버튼은 성공 토큰(`tok_ok_dev_mock`)을 고정으로 보내므로 거절
   * 경로는 UI 로 갈 수 없다. 모의 PG 가 `tok_decline` 접두사를 거절 신호로 쓴다
   * (`onboarding_mock.py`).
   */
  const response = await page.request.post('/api/billing/subscriptions', {
    data: { paymentMethodToken: 'tok_decline_e2e', planRef: 'plan_dev' },
  });
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).state).toBe('PAYMENT_DECLINED');

  expect(probeDatabase().billing).toBe('PAYMENT_DECLINED');

  // 거절 뒤에도 확정은 여전히 막힌다 — 상태가 남았다고 게이트가 열리면 안 된다.
  const commit = await page.request.post(
    `/api/onboarding/stores/${probeStore(STORE)?.id}/commit`,
  );
  expect(commit.status(), '결제가 거절됐는데 확정이 통과했다').toBe(409);
  expect((await commit.json()).detail).toBe('payment_required');
});
