import { expect, test } from '@playwright/test';

import { DEMO_CASES, ROUTES } from '../harness';

/**
 * **시연 ③단계 — 케이스에서 숫자로 파고든다** (`11_시연_시나리오` §1 ③).
 *
 * ## 왜 이 파일이 뒤늦게 생겼나 (2026-08-21)
 *
 * ③은 시연 6단계 중 **유일하게 자동 검증이 0건**이던 자리였다. spec 이 6개(00~06) 있었고
 * 그중 마진 화면을 여는 것이 하나도 없었다. 그래서 두 결함이 나란히 살아 있었다:
 *
 * 1. **케이스 → 마진 링크가 미커밋 55줄**이었다 — 유닛 픽스처가 `feature_id:'F01'` 이라
 *    버튼이 **구조적으로 렌더되지 않고**(F01 은 매핑 없음), E2E 도 백업 PDF 도 이 경로를
 *    밟지 않았다. 시연이 그 코드의 첫 실행이 될 뻔했다.
 * 2. 🔴 **시드 영업일이 UTC 날짜라 날짜가 넘어가면 화면이 통째로 빈다.** 실행 중인 API 에
 *    직접 물어 확인했다 — `date=2026-08-21 → complete` / `date=2026-08-22 → blocked`.
 *    시드의 `verify()` 는 `sales`·`menu_costs` 를 한 번도 세지 않으므로 ✅ 6줄이 전부
 *    초록인 채로 이 화면만 죽어 있다.
 *
 * 🔒 **그래서 이 파일은 "링크가 도달한다" 로 끝내지 않는다.** 도달은 결함 ②에 대해
 *    아무 말도 하지 않는다(라우트는 200 이고 URL 도 맞다). **숫자가 그려지는지**까지 본다.
 *
 * ⚠️ 이 spec 은 선택 매장 쿠키를 칠곡점으로 바꾼다. Playwright 는 테스트마다 새 컨텍스트를
 *    주므로 다른 spec 으로 새지 않는다 — 다만 **사람이 리허설로 같은 클릭을 하면 브라우저에
 *    남는다**(180일). 리허설 뒤에는 좌측 상단에서 매장을 되돌린다.
 */

const CHILGOK = DEMO_CASES[0]; // 칠곡점 · 마진이 표준 대비 4.2%p 낮습니다 (F05)

/** 케이스 상세까지 가는 공통 경로 — `02-case-detail` 과 같은 관용구. */
async function openChilgokCase(page: import('@playwright/test').Page) {
  await page.goto(ROUTES.today);
  const card = page
    .getByRole('region', { name: '내 결정이 필요한 일' })
    .getByRole('article')
    .filter({ hasText: CHILGOK.store });
  await card.locator('.briefing-state').getByRole('link').click();
  await page.waitForURL(/\/cases\/[0-9a-f-]{36}$/);
  await expect(page.getByRole('heading', { level: 1, name: CHILGOK.title })).toBeVisible();
}

test('③-① 케이스 상세가 막다른 길이 아니다 — 그 판단을 만든 화면으로 나간다', async ({ page }) => {
  await openChilgokCase(page);

  // 🔒 버튼 문구는 `featureLabel('F05')` + 고정 접미사에서 나온다. 라벨표가 바뀌면 여기서 잡힌다.
  const link = page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' });
  await expect(link, 'F05 케이스에 기능 화면 링크가 없다 — 케이스 상세가 다시 막다른 길이 됐다').toBeVisible();

  await link.click();
  await page.waitForURL(/\/store\/margin$/);
});

test('③-② 🔴 **그 케이스의 매장**으로 전환된 뒤 열린다 (다른 매장 숫자를 보여주지 않는다)', async ({
  page,
}) => {
  await openChilgokCase(page);
  await page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' }).click();
  await page.waitForURL(/\/store\/margin$/);

  // 🔴 평범한 `<Link>` 로는 여기서 **광안점**(이름순 첫 매장) 마진이 떴다 — 실측 2026-08-21.
  //    기능 화면은 선택 매장 쿠키로 대상을 정하고 그 쿠키는 `POST /api/stores/select` 로만
  //    바뀐다. 틀린 매장의 숫자를 보여주는 링크는 없느니만 못하다.
  await expect(
    page.getByText(`${CHILGOK.store} · 직접원가 기준 · 오늘`),
    '셸 부제가 칠곡점이 아니다 — 매장 전환이 안 됐거나 다른 매장이 열렸다',
  ).toBeVisible();
});

test('③-③ 🔴 숫자가 실제로 그려진다 (날짜 롤오버 감지기)', async ({ page }) => {
  await openChilgokCase(page);
  await page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' }).click();
  await page.waitForURL(/\/store\/margin$/);

  const headline = page.locator('.pending-wiring-what');

  await test.step('계산이 거부되지 않았다', async () => {
    // 🔴 이 단언이 빨간 것은 **은어 문제도 화면 결함도 아니다** — 매출 영업일이 밀린 것이다.
    //    `scripts/seed_cheongsolro9_demo.py` 의 `SEOUL_TODAY` 로 다시 시드하면 풀린다.
    await expect(
      headline,
      '마진이 blocked 다 — 시드 영업일이 오늘(서울)이 아니다. 재시드하라: uv run python scripts/seed_cheongsolro9_demo.py',
    ).not.toContainText('아직 마진을 계산할 수 없습니다');
  });

  await test.step('메뉴별 마진 목록이 비어 있지 않다', async () => {
    await expect(headline).toContainText('메뉴별 마진');
    const rows = page.locator('.gate-list .gate-row[data-unlocked] b');
    expect(
      await rows.count(),
      '헤드라인은 "메뉴별 마진" 인데 목록이 비었다 — 파서가 line 의 이름 필드를 못 읽는다',
    ).toBeGreaterThan(0);
  });

  await test.step('대본이 인용하는 마진율이 화면에 있다', async () => {
    // 시연 대사: "표준 67.3%인데 칠곡점은 63.1%입니다". 칠곡점 값이 화면에 뜬다.
    // 🔒 숫자를 하드코딩하지 않는다 — 시드 배합이 바뀌면 값도 바뀐다. **형식**을 고정한다.
    const note = page.locator('.pending-wiring-owner', { hasText: '직접원가 기준 마진' });
    await expect(note, '마진율 노트가 없다 — total 또는 rate 가 null 로 내려왔다').toBeVisible();
    await expect(note).toContainText(/\d+\.\d%/);
  });
});

test('③-④ 🔒 제외된 비용을 감추지 않는다', async ({ page }) => {
  await openChilgokCase(page);
  await page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' }).click();
  await page.waitForURL(/\/store\/margin$/);

  // 인건비·임대료가 빠진 값을 "마진"으로만 읽으면 점주는 실제보다 남는다고 오해한다.
  // 대표가 "이게 순이익인가요?" 라고 물었을 때 화면이 먼저 답해야 하는 자리다.
  const excluded = page.locator('.pending-wiring-owner', { hasText: '제외된 비용' });
  await expect(excluded).toBeVisible();
  await expect(excluded).toContainText('인건비');

  // 🔒 영문 계약값이 그대로 새지 않는다 (`labor`·`rent` 는 백엔드 원문이다).
  for (const raw of ['labor', 'rent', 'payment_fees']) {
    await expect(excluded, `제외 비용 어휘가 번역되지 않았다: ${raw}`).not.toContainText(raw);
  }
});
