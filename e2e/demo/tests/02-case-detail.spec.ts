import { expect, test } from '@playwright/test';

import { DEMO_CASES, ROUTES } from '../harness';
import { actionCell, rows } from '../../fixtures/table';

/** **S2 — 케이스 상세** (`11_시연_시나리오` §1 S2, 2026-09-15 삭제 · 커밋 `4a171237`). "판단 과정이 남아 있다" 를 지킨다. */

test('S2-① 자세히 보기로 상세에 도달한다', async ({ page }) => {
  await page.goto(ROUTES.today);

  // 🔒 카드 → 표 (PLAN_55 Phase C1). 행을 집고 결정 칸에서 링크를 누른다.
  // 🔴 **매장만으로는 집히지 않는다**(실측 2026-08-25) — 리허설이 만든 캠페인 건이
  //    같은 칠곡점이라 링크가 둘이 되고, strict mode 위반이 *"버튼이 사라졌다"* 처럼
  //    읽힌다. 시연 시드가 보장하는 키는 **매장 + 제목**이다.
  const card = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }))
    .filter({ hasText: DEMO_CASES[0].store })
    .filter({ hasText: DEMO_CASES[0].title });

  await actionCell(card).getByRole('link').click();
  await expect(page).toHaveURL(/\/cases\/[0-9a-f-]{36}$/);
  // 🔴 종전에는 `level: 1` 이었다 — 이 화면에 `h1` 이 **둘**이었기 때문이다(셸 제목 +
  //    케이스 제목). 리뷰 Z-03 이 그것을 지적했고 케이스 제목이 `h2` 로 내려갔다.
  //    **화면은 그대로다** — 바뀐 것은 태그뿐이므로 spec 도 그 사실로 다시 적는다.
  await expect(
    page.getByRole('heading', { level: 2, name: DEMO_CASES[0].title }),
  ).toBeVisible();
});

test('S2-② 판단 근거와 다음 작업이 함께 보인다', async ({ page }) => {
  await page.goto(ROUTES.today);
  await actionCell(rows(page.getByRole('region', { name: '내 결정이 필요한 일' })).first()).getByRole('link').click();
  await page.waitForURL(/\/cases\//);

  await test.step('목표와 현재 판단', async () => {
    await expect(page.getByRole('heading', { name: '목표와 현재 판단' })).toBeVisible();
    await expect(page.getByText('상태 근거')).toBeVisible();
  });

  await test.step('사람이 개입할 수단이 있다', async () => {
    await expect(page.getByRole('heading', { name: '다음 작업' })).toBeVisible();
    // ⚠️ `exact` 없이는 `aside[aria-labelledby="다음 작업"]` 까지 잡혀 strict mode 위반이 난다.
    await expect(page.getByLabel('작업', { exact: true })).toBeVisible();
    // 🔒 라벨이 `담당자 식별자`·`작업 의도` 로 돌아가면 여기서 잡힌다.
    await expect(page.getByLabel('지시 내용')).toBeVisible();
  });
});

test('S2-③ 🔒 같은 문장을 두 번 그리지 않는다', async ({ page }) => {
  await page.goto(ROUTES.today);
  await actionCell(rows(page.getByRole('region', { name: '내 결정이 필요한 일' })).first()).getByRole('link').click();
  await page.waitForURL(/\/cases\//);

  // 실 백엔드에서 `summary` 가 제목과 동일하게 내려오는 경우가 있었다. 그때 히어로가
  // 같은 말을 두 줄로 반복했다 — 시연에서 가장 먼저 눈에 띄는 결함이다.
  // 🔴 **이 주석이 결함을 문서로 굳혀 두고 있었다.** 종전 문장은 *"이 페이지에는 `<h1>` 이
  //    둘이다 — a11y 로는 개선 여지가 있지만 셸 구조라 시연 범위 밖이다"* 였다. 리뷰 Z-03 이
  //    바로 그것을 지적했고(WCAG 2.2 A 1.3.1), 케이스 제목이 `h2` 로 내려갔다.
  //    이제 문서의 `h1` 은 셸 제목 하나다. 여기서 히어로로 좁히는 이유는 남아 있다 —
  //    같은 문장이 두 줄로 반복되는지는 **히어로 안에서만** 물어야 하기 때문이다.
  const title = await page.locator('.case-hero .case-hero-title').innerText();
  await expect(page.locator('.case-hero').getByText(title, { exact: true })).toHaveCount(1);
});

test('S2-④ 🔒 내부 개발자 문자열이 없다', async ({ page }) => {
  await page.goto(ROUTES.today);
  await actionCell(rows(page.getByRole('region', { name: '내 결정이 필요한 일' })).first()).getByRole('link').click();
  await page.waitForURL(/\/cases\//);

  // 🔴 **부재만 묻는 검사는 빈 화면에서도 통과한다.** 뮤테이션으로 실증했다(2026-08-21):
  //    `ManagerCaseDetailSurface` 가 본문 대신 한 줄만 그리게 바꾸자 형제 4건은 전부
  //    빨개졌는데 **이 테스트만 초록**이었다 — 라우트는 여전히 200 이고 URL 도 맞아서다.
  //    `waitForURL` 은 "도달"만 증명하지 "그려짐"을 증명하지 않는다.
  // 🔒 그래서 부재를 묻기 **전에** 본문이 실재함을 먼저 세운다. `05-no-jargon` 이
  //    `ROUTE_CONTENT_MARKER` 로 쓰는 것과 같은 처방이다.
  await expect(page.locator('.case-hero .case-hero-title')).toBeVisible();
  await expect(page.getByRole('heading', { name: '목표와 현재 판단' })).toBeVisible();

  for (const jargon of ['durable ManagerCase', 'snapshot version', '근거에 따라 상태를 표시']) {
    await expect(page.getByText(jargon), `개발자 문자열 노출: ${jargon}`).toHaveCount(0);
  }
  // `Version 4` 는 사용자에게 의미가 없어 상태 그리드에서 뺐다.
  await expect(page.locator('.case-status-grid').getByText('Version')).toHaveCount(0);
});

test('S2-⑤ 🔴 속 빈 카드를 세워 두지 않는다 (그러나 부재는 말한다)', async ({ page }) => {
  await page.goto(ROUTES.today);
  await actionCell(rows(page.getByRole('region', { name: '내 결정이 필요한 일' })).first()).getByRole('link').click();
  await page.waitForURL(/\/cases\//);

  await test.step('빈 구역이 카드로 서지 않는다', async () => {
    // 🔴 종전에는 항목 0개여도 카드를 그리고 안에 이 문구를 넣었다. 그래서 속 빈 상자가
    //    나란히 서서 제품이 비어 보였다.
    await expect(page.getByText('기록된 항목이 없습니다.')).toHaveCount(0);
  });

  await test.step('🔒 대신 무엇이 비었는지 한 줄로 말한다', async () => {
    // 감추는 것이 아니다 — 시연 데이터에는 `계획` 이 아직 없다.
    await expect(page.locator('.case-missing')).toContainText('아직 기록되지 않았습니다');
    await expect(page.locator('.case-missing')).toContainText('계획');
  });

  await test.step('ref 는 목록으로 그린다 — `1. ref` 같은 원시 키가 없다', async () => {
    const refs = page.locator('.case-refs code');
    expect(await refs.count(), 'ref 목록이 비었다 — 양성 대조가 성립하지 않는다').toBeGreaterThan(0);
    /*
      🔴 **`:` 는 추적성의 대리 지표일 뿐이다.** 종류(`근거`)가 별도 `<span>` 으로
         앞서고 `<code>` 에는 뒤쪽 식별자만 남으므로, 식별자가 UUID 한 덩어리인
         참조(`fact:5bb3…`)에서는 `:` 이 아예 없다. 그때 이 단언은 **옳은 화면을**
         빨갛게 만든다.

      🔒 묻고 싶은 것은 *"눌러 추적할 수 있는 토큰이 남았는가"* 다 — 종류 라벨이
         앞서고 토큰이 식별자 모양인지를 직접 본다(`1.` 같은 순번이면 빨개진다).
    */
    await expect(page.locator('.case-refs .case-ref-kind').first()).toBeVisible();
    await expect(refs.first()).toHaveText(/[0-9a-z][0-9a-z:-]{7,}/i);
    // 단일 키 객체를 dt/dd 표로 그리던 흔적.
    await expect(page.locator('.case-records dt', { hasText: /^ref$/ })).toHaveCount(0);
  });

  await test.step('변경 이력이 원문 enum 을 노출하지 않는다', async () => {
    for (const raw of ['case.lifecycle_transitioned', 'case.opened', 'platform_service_account', 'audit_safe_v1']) {
      await expect(page.getByText(raw), `원문 enum 노출: ${raw}`).toHaveCount(0);
    }
    await expect(page.locator('.case-timeline strong').first()).toBeVisible();
  });
});
