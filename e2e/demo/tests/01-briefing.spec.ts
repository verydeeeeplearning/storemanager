import { expect, test } from '@playwright/test';

import {
  DEMO_ATTENTION_STORE_COUNT,
  DEMO_CASES,
  DEMO_STORE_COUNT,
  ROUTES,
} from '../harness';
import { actionCell, nameCell, rows } from '../../fixtures/table';

/**
 * **S1 — 오늘 (`/today`). 이 데모의 핵심 1분** (`11_시연_시나리오` §1 S1, 2026-09-15 삭제 · 커밋 `4a171237`).
 *
 * 여기서 지키는 것은 DB 불변식이 아니라 **대표에게 무엇이 보이는가** 다.
 * 시연 문서가 "이 세 가지를 순서대로 보여준다" 고 적은 그 세 가지를 그대로 단언한다 —
 * 문서와 화면이 갈라지면 시연 당일에 알게 되는 대신 여기서 알게 된다.
 */

test('S1-① 상단 한 줄이 제품의 주장을 말한다', async ({ page }) => {
  await page.goto(ROUTES.today);

  // 🔴 이 문장은 원래 화면 **맨 아래 작은 글씨**였다(`정상 운영은 한 줄로 접었습니다`).
  //    제품이 파는 주장이라 헤더 바로 아래로 올렸다. 다시 내려가면 여기서 잡힌다.
  await expect(
    page.getByText(
      `매장 ${DEMO_STORE_COUNT}곳 중 ${DEMO_ATTENTION_STORE_COUNT}곳만 확인하면 됩니다.`,
    ),
  ).toBeVisible();

  await test.step('그 줄이 카드보다 위에 있다', async () => {
    const banner = page.locator('.briefing-normal');
    const firstCard = rows(page.getByRole('region', { name: '내 결정이 필요한 일' })).first();
    const bannerBox = await banner.boundingBox();
    const cardBox = await firstCard.boundingBox();
    expect(bannerBox, '정상 요약 줄이 없다').not.toBeNull();
    expect(cardBox, '카드가 없다').not.toBeNull();
    expect(bannerBox!.y, '정상 요약이 카드 아래로 내려갔다').toBeLessThan(cardBox!.y);
  });
});

test('S1-② 헤더 숫자가 질문형 라벨로 읽힌다', async ({ page }) => {
  await page.goto(ROUTES.today);
  // 🔒 `dl.briefing-counts` → `.stats .stat` (PLAN_55 Phase 3 · 프리미티브 이사).
  const counts = page.locator('.stats .stat');

  // 종전 라벨(`결정`·`진행 중`·`매장 범위`)은 무엇을 세는지 말하지 않았다.
  await expect(counts.filter({ hasText: /^지금 볼 일/ })).toBeVisible();
  await expect(counts.filter({ hasText: /^자동 처리 중/ })).toBeVisible();
  await expect(counts.filter({ hasText: /^관리 매장/ })).toBeVisible();

  await expect(page.getByText('매장 범위'), '구 라벨이 남아 있다').toHaveCount(0);
});

test('S1-③ 카드 3장이 매장명 · 무슨 일 · 근거 건수를 말한다', async ({ page }) => {
  await page.goto(ROUTES.today);

  const decisions = page.getByRole('region', { name: '내 결정이 필요한 일' });
  const cards = rows(decisions);
  await expect(cards).toHaveCount(DEMO_CASES.length);

  for (const demo of DEMO_CASES) {
    await test.step(`${demo.store} — ${demo.title}`, async () => {
      /*
        🔴 **`nth(index)` 는 표시 순서가 픽스처 배열 순서와 같다고 가정했다.**
           시드에 케이스가 하나 끼어들자(리허설이 만든 캠페인 건) 첫 행이
           광안점이 되면서 *"칠곡점 칸이 없다"* 로 빨개졌다 — 진짜 원인인
           *"수성점 건이 밀려났다"* 를 전혀 가리키지 않는 문장이다.

        🔒 매장으로 집으면 실패가 원인을 말한다: 없는 매장이 곧 밀려난 건이다.

        🔴 **그런데 매장도 키가 아니었다**(실측 2026-08-25). 리허설이 만든 캠페인 건
           (`캠페인 기회 검토 필요` · F10)이 **칠곡점 것**이라, 같은 매장 행이 둘이 되며
           `toHaveCount(1)` 이 깨졌다. 밀려난 것이 없는데도 밀려난 것처럼 읽힌다.
        🔒 **매장 + 제목**으로 집는다 — `00-preflight` 이 이미 쓰던 관용구다.
           시연 시드가 보장하는 유일한 키가 그 둘의 조합이다.
      */
      const card = cards.filter({ hasText: demo.store }).filter({ hasText: demo.title });
      await expect(card, `${demo.store} · ${demo.title} 행이 없다 — 시드가 밀려났는지 확인하라`).toHaveCount(1);
      // 🔒 **매장명이 맨 앞이다.** 본사는 12곳을 한 목록에서 본다 — 매장명이 없으면
      //    목록이 읽히지 않는다. 시연에서 손가락으로 짚는 지점이기도 하다.
      // 🔒 보조줄 하나였던 매장·기능이 **각각 열**이 됐다 (PLAN_55 Phase C1).
      //    칸으로 잡아야 둘을 붙여 적어 둔 문자열에 의존하지 않는다.
      await expect(card.getByRole('cell', { name: demo.store, exact: true })).toBeVisible();
      await expect(card.getByRole('cell', { name: demo.feature, exact: true })).toBeVisible();
      // 🔒 **이름 칸으로 좁힌다** — 결정 칸 링크도 접근 이름에 제목을 담는다(리뷰 A-21).
      await expect(nameCell(card).getByRole('link', { name: demo.title })).toBeVisible();
      // 근거가 붙는다는 것이 "그냥 알림이 아니다" 의 증거다.
      await expect(card.getByRole('cell', { name: /^\d+건$/ })).toBeVisible();
    });
  }
});

test('S1-④ 카드마다 다음 행동이 있다', async ({ page }) => {
  await page.goto(ROUTES.today);

  // 🔴 여기엔 원래 버튼이 하나도 없었다. `APPROVE` 일 때만 그려지는데 실 데이터가
  //    전부 `REVIEW` 였기 때문이다 — `오늘 확인할 운영` 화면에 확인할 방법이 없었다.
  const cards = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }));
  const count = await cards.count();
  expect(count).toBeGreaterThan(0);

  for (let index = 0; index < count; index += 1) {
    await expect(
      actionCell(cards.nth(index)).getByRole('link'),
      `${index + 1}번 카드에 누를 것이 없다`,
    ).toBeVisible();
  }
});

test('S1-⑤ 자동 처리 중 섹션은 비어 있어도 정직하게 말한다', async ({ page }) => {
  await page.goto(ROUTES.today);

  const inProgress = page.getByRole('region', { name: '자동으로 처리 중' });
  await expect(inProgress).toBeVisible();
  // 🔒 없는 것을 있는 것처럼 그리지 않는다. 숫자를 지어내면 시연에서 물었을 때 막힌다.
  await expect(inProgress.getByText('지금 처리 중인 일은 없습니다.')).toBeVisible();
});
