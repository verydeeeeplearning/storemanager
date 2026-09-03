import { expect, test } from '@playwright/test';

import { probeCampaigns, seedCampaignOpportunity, seedStore } from '../harness';

/**
 * F10 캠페인 발송안 완주 — 세그먼트 → 캠페인 초안 → 발송안, 실 PG (PLAN_54 M3 잔여 · C7).
 *
 * ## 왜 세 걸음을 따로 만들지 않았나
 *
 * `CampaignPlanForm.submit()` 이 **한 번의 클릭**으로 세 문을 순서대로 두드린다
 * (세그먼트 → 캠페인 초안 → 발송안 — `web/components/CampaignPlanForm.tsx`). 화면에
 * 별도의 세그먼트/캠페인 생성 폼이 없다 — 이 폼 하나가 사슬 전체다. 그래서 이 스위트도
 * "발송안 만들기" 를 한 번 누르는 것으로 세 표(`customer_segments`·`campaigns`·
 * `campaign_plan_versions`)가 함께 채워지는지를 본다.
 *
 * ## 시드 값은 왜 `test_campaign_opportunity_api_pg.py` 를 그대로 베꼈나
 *
 * `recommend_campaign` 판정과 그 뒤 발송안 검증(마진 하한·재고 상한)은 오퍼튜니티의
 * `facts`(margin_rate·inventory_total_units)로 결정되고, 그 값은 원시 시드 숫자에서
 * 파생된다 — 숫자를 새로 지어내면 통과 여부를 다시 추측해야 한다. 이미 그 pytest 가
 * **정확히 같은 값 조합**으로 `outcome='recommend_campaign'` 과 `inventory_cap=20`·
 * `margin_floor_rate=0.2`(=화면 기본값과 동일) 통과를 증명해 뒀으므로
 * (`scripts/seed/live_e2e_seed_campaign_opportunity.py` 의 docstring 참조) 그대로 재사용한다.
 *
 * 🔴 **유일한 차이는 날짜다.** pytest 는 고정된 과거 날짜에 앵커링돼 있지만, 이 화면이
 *    여는 조회는 `businessDate = seoulToday()` 를 쓴다(`FeatureScreenShell`) — 그래서
 *    시드도 서울 "오늘" 로, 그리고 신선도 창(24h) 안에 들도록 심는다.
 *
 * ## 🔒 판정은 화면이 아니라 컬럼으로
 *
 * "발송안을 만들었습니다" 는 화면 문구다. `probeCampaigns()` 가 실 Postgres 를 되읽는다.
 * `plans >= 1` 이면 앞의 두 걸음(세그먼트·캠페인)도 이미 성공했다는 뜻이다 — FK 가
 * 존재하는 캠페인·세그먼트 없이는 발송안을 못 만든다.
 *
 * ## 왜 시드 매장인가
 *
 * `04-margin-completion.spec.ts` 와 같은 이유다 — 이 흐름은 관찰 기록 트리거를 타지
 * 않지만(마진 근거가 아니라 캠페인 사슬이라 `margin_snapshots` 를 건드리지 않는다),
 * `main`/`second` 는 `02`/`03` 이 먼저 돌아야 하는 순서 의존이 생긴다. 시드 매장은
 * 이 스위트 안에서 독립적으로 돈다 — `sales`/`menu_costs` 는 수기 입력이라 반복 실행이
 * 누적돼도 무해하다(`reset_live_e2e.py` 가 그 두 표를 일부러 지우지 않는다).
 */

/** 서울 기준 내일(YYYY-MM-DD). 🔴 26시간을 더해 KST 자정 부근에서 실행해도 확실히
 *  다음 날짜로 넘어가게 한다 — 유효기간·발송 시각은 "오늘" 과 무관해 정확한 날짜
 *  경계가 필요 없고, 확실히 미래이기만 하면 된다. */
function seoulTomorrow(): string {
  const ahead = new Date(Date.now() + 26 * 3600 * 1000);
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(ahead);
}

test('발송안 완주 — 세그먼트·캠페인·발송안이 실 PG 에 함께 남는다 [M3 C7]', async ({ page }) => {
  const store = seedStore();
  expect(
    store.onboarding_state,
    '전제 위반: 시드 매장이 STORE_ACTIVE 가 아니다 — 캠페인 화면이 열리지 않는다',
  ).toBe('STORE_ACTIVE');

  seedCampaignOpportunity(store.id);

  const selected = await page.request.post('/api/stores/select', { data: { storeId: store.id } });
  expect(selected.status(), await selected.text()).toBe(200);

  await page.goto('/store/campaigns');

  // 🔒 이 문구가 뜨는 것 자체가 `outcome==='recommend_campaign'` 의 증거다 — 아니면
  //    `CampaignPlanForm` 은 "지금은 발송안을 만들 수 없습니다." 만 그린다.
  await expect(page.getByText('발송안을 만들 수 있습니다.')).toBeVisible({ timeout: 15_000 });
  await page.getByRole('button', { name: '발송안 만들기' }).click();

  // ── 폼 채우기. benefitType(퍼센트 할인 10%)·inventoryCap(20)·marginFloorRate(0.2)
  //    는 전부 기본값을 그대로 쓴다 — 시드가 그 기본값을 통과하도록 맞춰져 있다.
  await expect(page.locator('#plan-menus')).toBeVisible({ timeout: 15_000 });
  await page.locator('#plan-menus').selectOption({ index: 0 });

  const tomorrow = seoulTomorrow();
  await page.locator('#plan-valid-from').fill(`${tomorrow}T08:00`);
  await page.locator('#plan-valid-until').fill(`${tomorrow}T20:00`);
  await page.locator('#plan-scheduled-at').fill(`${tomorrow}T14:00`);
  // 🔒 "10%" 를 문자에 그대로 적어야 한다(`messageIssues`) — 기본 benefitValue=10 과
  //    반드시 일치해야 하므로 화면이 보여 주는 placeholder 문구를 그대로 쓴다.
  await page.locator('#plan-message').fill('오늘 10% 혜택을 확인하세요.');

  await page.getByRole('button', { name: '발송안 만들기' }).click();
  await expect(page.getByText(/발송안을 만들었습니다/)).toBeVisible({ timeout: 15_000 });

  const campaigns = probeCampaigns(store.id);
  expect(campaigns.segments, 'customer_segments 가 DB 에 남지 않았다').toBeGreaterThanOrEqual(1);
  expect(campaigns.campaigns, 'campaigns 가 DB 에 남지 않았다').toBeGreaterThanOrEqual(1);
  expect(campaigns.plans, 'campaign_plan_versions 가 DB 에 남지 않았다').toBeGreaterThanOrEqual(1);
});
