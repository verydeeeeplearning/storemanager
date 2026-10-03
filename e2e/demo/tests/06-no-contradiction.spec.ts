import { type Locator, expect, test } from '@playwright/test';

import { rows } from '../../fixtures/table';
import {
  DEMO_ATTENTION_STORE_COUNT,
  DEMO_CASES,
  DEMO_STORE_COUNT,
  ROUTES,
  SELF_CORRUPTING_ROUTES,
} from '../harness';

/**
 * **화면끼리 서로를 반박하지 않는다** (`12_기능_전체목록_및_시연범위.md` §3, 2026-09-15 삭제 · 커밋 `4a171237`).
 *
 * 🔴 2026-08-21 실측으로 세 군데를 찾았고, 셋 다 *"눌러 보기 전에는 정상으로 보이는"*
 *    형태였다 — 각 화면은 자기 안에서 일관됐고, **두 화면을 나란히 놓아야만** 어긋났다.
 *    그래서 유닛도 기존 E2E 도 잡지 못했다.
 *
 * | 어디 | 무엇이 어긋났나 | 원인 |
 * |---|---|---|
 * | `/store` ↔ 기능 상세 | "사용 가능" 인데 눌러 들어가면 "사용할 수 없습니다" | 로컬 점주 신원이 **매장 하나에 못박혀** 있었다 |
 * | `/settings/stores` | 12곳 전부 "지도 확인 전" 인데 DB 는 확정 | 시드가 **제품이 만들 수 없는 행**을 심었다 |
 * | `/settings/billing` ↔ `/settings/stores` | 과금 3곳 ↔ 매장 12곳 | 저장 컬럼을 갱신하는 문(`commit_store`)을 시드가 우회했다 |
 *
 * 🔒 **이 검사는 브라우저에서만 가능하다.** 셋 다 "한 화면의 값이 틀렸다" 가 아니라
 *    **"두 화면이 다른 답을 낸다"** 이고, 그것은 두 화면을 실제로 열어야 보인다.
 */

/** 잠금·게이트 문구 — 허브가 "사용 가능" 이라 말한 화면에서는 나오면 안 된다. */
const LOCKED_COPY = [
  '이 기능을 사용할 수 없습니다',
  '아직 열리지 않았습니다',
  '로그인이 필요합니다',
];

test('🔴 허브가 "사용 가능" 이라 한 기능은 눌러도 잠겨 있지 않다', async ({ page }) => {
  await page.goto(ROUTES.store);

  // 열려 있다고 표시된 항목 중 **갈 곳이 있는 것**만 고른다.
  // 🔴 2026-08-26: `li.gate-row` → `li.hub-card`. 매장 허브가 평면 목록에서 카드 격자로
  //    바뀌었다. 사실(열림 표시 · 링크 · `data-unlocked`)은 그대로이고 **DOM 이름만**
  //    바뀌었으므로 spec 을 따라 옮긴다 — 앱이 사실을 잃은 것이 아니다.
  //    ⚠️ 이 스위트는 CI 에 없어서, 손으로 부르지 않으면 이 어긋남이 조용히 남는다
  //       ([[redesign-goes-stale-in-three-suites]]).
  const openLinks = page.locator('li.hub-card[data-unlocked="true"] a');
  const count = await openLinks.count();

  // 🔒 양성 대조 — 링크가 0개면 아래 루프가 통째로 공허하다.
  expect(count, '허브에 진입 가능한 기능 링크가 없다 — 검사가 공허해졌다').toBeGreaterThanOrEqual(4);

  const targets: { label: string; href: string }[] = [];
  for (let index = 0; index < count; index += 1) {
    const link = openLinks.nth(index);
    targets.push({
      label: (await link.innerText()).trim(),
      href: (await link.getAttribute('href')) ?? '',
    });
  }

  /**
   * 🔴 **캠페인만 뺀다 — 여기를 열면 이 스위트가 자기 다음 실행을 깨뜨린다** (2026-08-21 실측).
   *
   * `/store/campaigns` 가 `recommend_campaign` 을 내면 제품이 곧바로
   * `캠페인 기회 검토 필요` 케이스를 만든다(설계다 — 추천은 검토 대상이니까). 그런데
   * 브리핑은 `_cap_nonurgent` 로 결정 카드 수를 제한하므로, 그 케이스가 들어오면
   * 시드한 3건 중 하나가 밀려난다. 결과: **연달아 두 번 돌리면 두 번째 실행의
   * `01-briefing` 이 실패한다.** 한 실행 안에서는 브리핑이 먼저 도니 통과한다 —
   * 그래서 이 결함은 "가끔 빨간" 것처럼 보인다.
   *
   * ⚠️ 이 함정은 **POS 수요 표본을 넣어 캠페인을 연 뒤에 생겼다**. 그전에는
   *    `insufficient_data` 라 케이스가 만들어지지 않았다.
   *
   * 🔒 **덮어 두지 않고 여기 적는다.** 잃는 것은 "허브가 사용 가능이라 한 캠페인이
   *    실제로 안 잠겼다"는 확인 하나다. 그 확인은 `05-no-jargon` 이 캠페인 라우트를
   *    등재하면 되살아난다 — 다만 그러면 같은 함정이 그쪽으로 옮겨간다. 되살릴 때는
   *    스위트 시작 시점의 **상태 리셋**(`e2e:live` 의 `reset_live_e2e.py` 같은 것)을
   *    함께 만들어야 한다.
   */
  // 🔒 목록의 주인은 `harness.ts` 다 — 여기 손으로 적어 두었더니 `ROUTES` 에 같은
  //    라우트가 등재될 때(`4836764`) 이쪽만 알고 `05-no-jargon` 은 몰랐다. 그래서 이
  //    파일은 통과하면서 **같은 파일의 뒷 테스트**가 빨개졌다(실측 2026-08-30).
  const SELF_CORRUPTING: readonly string[] = SELF_CORRUPTING_ROUTES.map((name) => ROUTES[name]);
  const visitable = targets.filter((target) => !SELF_CORRUPTING.includes(target.href));
  expect(
    targets.length - visitable.length,
    '제외 대상이 허브에서 사라졌다 — 목록이 낡았으니 위 주석과 함께 갱신하라',
  ).toBe(1);

  for (const target of visitable) {
    await test.step(`${target.label} → ${target.href}`, async () => {
      await page.goto(target.href);
      for (const copy of LOCKED_COPY) {
        await expect(
          page.getByText(copy),
          `허브는 "${target.label}" 을 사용 가능이라 했는데 ${target.href} 는 "${copy}" 라고 말한다`,
        ).toHaveCount(0);
      }
    });
  }
});

test('🔴 과금 대상 매장 수를 두 화면이 같은 값으로 말한다', async ({ page }) => {
  await page.goto(ROUTES.stores);
  const storesSubtitle = await page.locator('header p, .shell-subtitle').first().innerText();
  const onStores = storesSubtitle.match(/과금 대상\s*(\d+)/)?.[1];

  await page.goto(ROUTES.billing);
  const billingBody = await page.locator('body').innerText();
  const onBilling = billingBody.match(/과금 대상 매장\s*(\d+)/)?.[1];

  // 🔒 양성 대조 — 둘 중 하나라도 못 읽었으면 `undefined === undefined` 로 통과한다.
  expect(onStores, '업장 관리에서 과금 대상 수를 못 읽었다').toBeTruthy();
  expect(onBilling, '결제 화면에서 과금 대상 수를 못 읽었다').toBeTruthy();

  expect(
    onBilling,
    `과금 대상 수가 화면마다 다르다 — 업장 관리 ${onStores}곳 · 결제 ${onBilling}곳`,
  ).toBe(onStores);
  expect(Number(onBilling), '시연 시드는 12곳 전부를 과금 대상으로 만든다').toBe(DEMO_STORE_COUNT);
});

test('🔴 DB 가 지도 확정인 매장을 "지도 확인 전" 이라 하지 않는다', async ({ page }) => {
  await page.goto(ROUTES.stores);

  const rows = page.locator('li.gate-row');
  // 🔒 먼저 목록이 실제로 그려졌음을 세운다. 빈 목록이면 아래 부재 검사는 공허하다.
  await expect(rows, '매장 목록이 그려지지 않았다').toHaveCount(DEMO_STORE_COUNT);

  await expect(
    page.getByText('지도 확인 전'),
    '시드는 12곳 모두 지도를 확정했다 — 화면이 DB 와 다른 말을 한다',
  ).toHaveCount(0);

  // 🔒 그리고 **내부 enum 을 그대로 그리지 않는다.** 전에는 배지가 `STORE_ACTIVE` 였다.
  await expect(page.getByText('STORE_ACTIVE')).toHaveCount(0);
  await expect(page.getByText('운영 중').first()).toBeVisible();
});

/**
 * 알림함 카드의 `dt` **한 칸**을 정확히 집는다.
 *
 * ⚠️ `hasText: '근거'` 로는 안 된다 — 그 문자열은 **`상태 근거`** 안에도 있어서
 *    두 칸이 잡히고 `strict mode violation` 이 난다. 앞머리로 못박는다.
 */
function meta(card: Locator, term: string): Locator {
  return card
    .locator('.inbox-card-meta > div')
    .filter({ hasText: new RegExp(`^${term}`) })
    .locator('dd');
}

test('🔴 `/today` 와 알림함이 같은 항목에 대해 같은 사실을 말한다', async ({ page }) => {
  /*
    🔴 **알림함은 세 가지만 그렸다** — 제목 · 매장 · 기능. 같은 항목을 `/today` 는
       근거 건수 · 갱신 시각 · 분류 · 실행 상태까지 그렸다. 두 화면이 같은 사건에 대해
       다른 두께로 말하면 대표는 *"알림함은 왜 비어 보이나"* 를 묻는다.

    🔒 **소비 센서(`contract-coverage`)로는 여기까지 못 온다.** 그쪽은 계약 필드에
       접근하는지만 세지 그 값이 화면에 오르는지는 모른다 — 카드에서 `<dd>` 를 지워도
       초록이었다(뮤테이션 실측 2026-08-25). 그래서 이 확인은 브라우저 몫이다.
  */
  const target = DEMO_CASES[0];

  await page.goto(ROUTES.today);
  const board = page.locator('table').first();

  /*
    🔒 **열 번호를 손으로 적지 않는다.** 머리글에서 찾는다 — 열이 하나 늘거나
       순서가 바뀌면 위치는 조용히 다른 값을 가리키고, 그 실패는 데이터 결함처럼 보인다.
  */
  const headers = (await board.locator('thead th').allInnerTexts()).map((text) => text.trim());
  const evidenceColumn = headers.indexOf('근거');
  const updatedColumn = headers.indexOf('갱신');
  expect(evidenceColumn, `/today 표에 근거 열이 없다: ${headers.join(' · ')}`).toBeGreaterThanOrEqual(0);
  expect(updatedColumn, `/today 표에 갱신 열이 없다: ${headers.join(' · ')}`).toBeGreaterThanOrEqual(0);

  const row = rows(board).filter({ hasText: target.title });
  await expect(row, `/today 에 "${target.title}" 행이 없다 — 시드를 확인하라`).toHaveCount(1);
  const evidenceOnBoard = (await row.locator('td').nth(evidenceColumn).innerText()).trim();
  const updatedOnBoard = (await row.locator('td').nth(updatedColumn).innerText()).trim();

  // 🔒 양성 대조 — 빈 칸을 읽고 왔으면 아래 비교가 `'' === ''` 로 통과한다.
  expect(evidenceOnBoard, '/today 행의 근거 칸이 비었다').toMatch(/\d+건/);
  expect(updatedOnBoard, '/today 행의 갱신 칸이 비었다').toMatch(/\d/);

  await page.goto(ROUTES.notifications);
  const card = page.locator('.inbox-card').filter({ hasText: target.title });
  await expect(card, `알림함에 "${target.title}" 카드가 없다`).toHaveCount(1);

  await expect(
    meta(card, '근거'),
    `근거 건수가 화면마다 다르다 — /today 는 ${evidenceOnBoard}`,
  ).toHaveText(evidenceOnBoard);
  await expect(
    meta(card, '갱신'),
    `갱신 시각이 화면마다 다르다 — /today 는 ${updatedOnBoard}`,
  ).toHaveText(updatedOnBoard);
  await expect(meta(card, '매장')).toHaveText(target.store);
  await expect(meta(card, '기능')).toHaveText(target.feature);
});

test('🔴 알림함 카드가 결정에 필요한 사실을 그린다', async ({ page }) => {
  /*
    🔴 계약은 줄마다 32필드를 싣는데 **26개가 화면에 한 번도 안 떴다**(실측
       2026-08-25). 그중 이것들은 대표가 *지금 결정할 때* 쓰는 사실이다 —
       무엇부터 볼지(중요도) · 얼마나 믿을지(자료 출처) · 무엇을 근거로 한 상태인지 ·
       에이전트가 어디까지 할 수 있는지.
  */
  await page.goto(ROUTES.notifications);
  const card = page.locator('.inbox-card').filter({ hasText: DEMO_CASES[0].title });
  await expect(card).toHaveCount(1);

  // 🔒 `예시 값 · 실제 아님` 이 뜨면 시연이 실 DB 를 보고 있지 않다는 뜻이다.
  await expect(meta(card, '자료')).not.toContainText('예시 값');
  await expect(meta(card, '자료')).toContainText(/[가-힣]/);
  // 원시 enum 이 그대로 뜨면 안 된다 — 그것이 이 층의 실패 모양이다.
  await expect(meta(card, '상태 근거')).not.toContainText(/[A-Z]{4,}/);
  await expect(meta(card, '권한')).not.toContainText(/[A-Z]{4,}/);
  // 🔒 이 문장이 제품의 안전 주장이다 — *"아직 아무것도 실행하지 않았다"*.
  await expect(meta(card, '실행')).toHaveText('아직 실행 안 함');

  // 중요도 배지 — 시드 3건은 전부 `attention` 이라 `주의` 다.
  await expect(card.locator('.state-badge--wait')).toHaveText('주의');
});

test('🔴 기한이 지난 항목을 알림함이 말해 준다', async ({ page }) => {
  /*
    🔴 `due_at` 은 컬럼도 계약도 있는데 **시드가 한 번도 넣지 않았고**(3건 전부
       `None`) 웹 타입도 그 필드를 빼고 있었다. 그래서 *"오늘 안에 정해야 하는 일"* 을
       이 제품이 구조적으로 말할 수 없었다.

    🔒 시드는 기한을 **`NOW` 기준 오프셋**으로 심는다(지남 −2h · 임박 +20h · 여유 +72h).
       절대 시각을 박으면 서울 자정~오전 9시에 시드할 때 하루가 밀린다.

    ⚠️ **이 검사는 시드 후 20시간까지 유효하다.** 그 뒤에는 `+20h` 가 지남으로
       넘어가 개수가 달라진다 — 그때는 시드를 다시 돌린다(실패 메시지가 그렇게 말한다).
  */
  await page.goto(ROUTES.notifications);

  const overdue = page.locator('.inbox-card-due[data-state="overdue"]');
  await expect(overdue, '기한이 지난 항목이 없다 — 시드를 다시 돌려라').toHaveCount(1);
  await expect(overdue).toContainText('기한 지남');

  await expect(
    page.locator('.inbox-card-due[data-state="soon"]'),
    '기한이 임박한 항목이 없다 — 시드를 다시 돌려라',
  ).toHaveCount(1);

  // 🔒 여유 있는 것은 **눈에 띄지 않아야** 한다. 전부 빨가면 아무것도 안 급하다.
  await expect(page.locator('.inbox-card-due[data-state="later"]')).toHaveCount(1);

  /*
    섹션 머리의 셈은 **지남 + 임박**이다. 섹션이 갈리면 배지도 갈리므로 합으로 센다.
    🔒 지난 것을 빼면 가장 급한 것이 세어지지 않는다.
  */
  const badges = page.getByText(/^기한 \d+건$/);
  await expect(badges.first(), '기한 배지가 하나도 없다').toBeVisible();
  const counted = (await badges.allInnerTexts()).reduce(
    (sum, text) => sum + Number(text.replace(/[^0-9]/g, '')),
    0,
  );
  expect(counted, '기한 배지의 합이 지남 1 + 임박 1 과 다르다').toBe(2);
});

test('🔴 알림함 정보 칸이 매장 구성을 그림으로도 말한다', async ({ page }) => {
  await page.goto(ROUTES.notifications);

  const bar = page.getByRole('group', { name: '매장 확인 구성' });
  await expect(bar, '구성 막대가 없다').toBeVisible();
  // 🔒 그림만 두지 않는다 — 같은 값이 텍스트로도 읽혀야 한다.
  await expect(bar).toContainText('확인 필요');
  await expect(bar).toContainText('정상');
  // 🔒 금액이 아닌 구성에 `원` 이 붙으면 렌더에 성공하고 거짓말만 한다.
  await expect(bar).not.toContainText(/\d원/);
  await expect(bar).toContainText(`${DEMO_STORE_COUNT - DEMO_ATTENTION_STORE_COUNT}곳`);
});
