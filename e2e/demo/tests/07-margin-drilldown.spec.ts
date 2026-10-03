import { expect, test } from '@playwright/test';
import { actionCell, nameCell, rows } from '../../fixtures/table';

import { DEMO_CASES, ROUTES } from '../harness';

/**
 * **시연 ③단계 — 케이스에서 숫자로 파고든다** (`11_시연_시나리오` §1 ③, 2026-09-15 삭제 · 커밋 `4a171237`).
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
  // 🔒 카드 → 표 (PLAN_55 Phase C1).
  // 🔴 **매장은 키가 아니다**(실측 2026-08-25). 리허설이 만든 캠페인 건(F10)이 같은
  //    칠곡점이라 링크가 둘이 됐고, strict mode 위반이 *"마진 버튼이 사라졌다"* 처럼
  //    읽혔다 — 원인이 증상을 전혀 안 닮았다. 키는 **매장 + 제목**이다.
  const card = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }))
    .filter({ hasText: CHILGOK.store })
    .filter({ hasText: CHILGOK.title });
  await actionCell(card).getByRole('link').click();
  await page.waitForURL(/\/cases\/[0-9a-f-]{36}$/);
  // 🔴 종전에는 `level: 1` 이었다 — 이 화면에 `h1` 이 **둘**이었기 때문이다(셸 제목 +
  //    케이스 제목). 리뷰 Z-03 이 그것을 지적했고 케이스 제목이 `h2` 로 내려갔다.
  //    **화면은 그대로다** — 바뀐 것은 태그뿐이므로 spec 도 그 사실로 다시 적는다.
  await expect(page.getByRole('heading', { level: 2, name: CHILGOK.title })).toBeVisible();
}

/*
  🔴 **주소에 `?from=` 이 붙었다** (PLAN_59 Phase 6 · 리뷰 A-19). 기능 점프가 전역 선택
     매장을 바꾸는데 그것을 아무도 알리지 않아서, 이제 **어디서 왔는지**를 주소에 실어
     보낸다(셸이 그 값을 읽어 되돌리는 길을 준다).
  ⚠️ 그래서 `$` 로 끝을 못박은 패턴 다섯 자리가 한꺼번에 낡았고, 실패는 *"마진 화면이
     안 열린다"* 처럼 보였다(1분 타임아웃). 경로는 여전히 못박되 **질의문자열은 허용**한다.
*/
test('③-① 케이스 상세가 막다른 길이 아니다 — 그 판단을 만든 화면으로 나간다', async ({ page }) => {
  await openChilgokCase(page);

  // 🔒 버튼 문구는 `featureLabel('F05')` + 고정 접미사에서 나온다. 라벨표가 바뀌면 여기서 잡힌다.
  const link = page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' });
  await expect(link, 'F05 케이스에 기능 화면 링크가 없다 — 케이스 상세가 다시 막다른 길이 됐다').toBeVisible();

  await link.click();
  await page.waitForURL(/\/store\/margin(?:\?|$)/);
});

test('③-② 🔴 **그 케이스의 매장**으로 전환된 뒤 열린다 (다른 매장 숫자를 보여주지 않는다)', async ({
  page,
}) => {
  await openChilgokCase(page);
  await page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' }).click();
  await page.waitForURL(/\/store\/margin(?:\?|$)/);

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
  await page.waitForURL(/\/store\/margin(?:\?|$)/);

  /*
    🔒 `.pending-wiring-what` 은 이 화면에서 **4곳**이다 — 기능 패널 헤드라인과
       그 아래 세 절(`최근 추이`·`직접 입력`·`근거로 남기기`)의 제목이다.
       `.pending-wiring` 으로는 안 갈린다 — 셋 중 둘이 같은 패널 클래스를 쓴다.

    ⚠️ 갈리는 것은 **태그**다: 기능 패널의 헤드라인은 상태를 말하는 `<p>` 이고
       나머지는 구획 제목 `<h2>` 다. 그 전제가 깨지면 바로 아래 개수 단언이 잡는다.
  */
  const headline = page.locator('p.pending-wiring-what');

  // 🔒 좁힌 것이 실제로 하나인지 먼저 본다 — 여럿이면 아래 단언이 strict 로 죽는다.
  await expect(headline).toHaveCount(1);

  await test.step('계산이 거부되지 않았다', async () => {
    // 🔴 이 단언이 빨간 것은 **은어 문제도 화면 결함도 아니다** — 매출 영업일이 밀린 것이다.
    //    `scripts/seed/seed_franchise_demo.py` 의 `SEOUL_TODAY` 로 다시 시드하면 풀린다.
    await expect(
      headline,
      '마진이 blocked 다 — 시드 영업일이 오늘(서울)이 아니다. 재시드하라: uv run python scripts/seed/seed_franchise_demo.py',
    ).not.toContainText('아직 마진을 계산할 수 없습니다');
  });

  await test.step('메뉴별 마진 목록이 비어 있지 않다', async () => {
    /*
      🔒 **제목은 표 쪽에 있다.** 요약 카드는 `오늘 마진`, 표는 `메뉴별 마진` 이다 —
         둘 다 `메뉴별 마진` 이던 때는 위 카드가 메뉴 목록인 줄 알고 읽게 됐다
         (실측 2026-08-25). 아래 두 단언이 그 갈림을 함께 고정한다.
    */
    const boardTitle = page.getByRole('heading', { name: '메뉴별 마진' });
    await expect(boardTitle).toBeVisible();
    await expect(headline, '요약 카드와 표가 같은 제목을 쓴다').not.toContainText('메뉴별 마진');
    /*
      🔒 목록 → **표** (PLAN_55 Phase C6). `.gate-list .gate-row` 는 이제
         *계산이 거부됐을 때의 사유 목록*에만 남는다 — 메뉴가 실제로 그려지면
         그 선택자는 **0건**이고, 그 0 은 "메뉴가 없다" 처럼 읽힌다.
    */
    const menu = rows(page.getByRole('table', { name: '메뉴별 마진' }));
    expect(
      await menu.count(),
      '헤드라인은 "메뉴별 마진" 인데 표가 비었다 — 파서가 line 의 이름 필드를 못 읽는다',
    ).toBeGreaterThan(0);
    // 이름 칸이 비면 표는 있는데 읽을 것이 없다 — 파서 결함의 실제 증상이다.
    // 🔒 잡는 것은 **첫 열**이지 굵은 글씨가 아니다(`nameCell` 머리말 참조).
    await expect(nameCell(menu.first())).not.toHaveText('');
  });

  await test.step('대본이 인용하는 마진율이 화면에 있다', async () => {
    // 시연 대사: "표준 67.3%인데 칠곡점은 63.1%입니다". 칠곡점 값이 화면에 뜬다.
    // 🔒 숫자를 하드코딩하지 않는다 — 시드 배합이 바뀌면 값도 바뀐다. **형식**을 고정한다.
    /*
      🔒 문장 → **지표 타일** (PLAN_55 Phase C6). 이 값은 화면에서 가장 먼저 읽혀야
         하는 숫자라 산문 줄에서 `Stat` 으로 올라갔다. `.pending-wiring-owner` 로는
         더 이상 안 잡힌다.
    */
    const note = page.locator('.stat', { hasText: '직접원가 기준 마진' });
    await expect(note, '마진율 타일이 없다 — total 또는 rate 가 null 로 내려왔다').toBeVisible();
    await expect(note).toContainText(/\d+\.\d%/);
  });
});

test('③-④ 🔒 제외된 비용을 감추지 않는다', async ({ page }) => {
  await openChilgokCase(page);
  await page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' }).click();
  await page.waitForURL(/\/store\/margin(?:\?|$)/);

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

test('③-⑤ 🔴 메뉴 한 줄을 펼치면 그 한 잔의 원가 구성이 나온다 (PLAN_56 Phase 2)', async ({
  page,
}) => {
  await openChilgokCase(page);
  await page.getByRole('button', { name: '마진 분석 화면에서 자세히 보기 →' }).click();
  await page.waitForURL(/\/store\/margin(?:\?|$)/);

  const board = page.getByRole('table', { name: '메뉴별 마진' });
  const first = rows(board).first();
  await expect(first).toBeVisible();

  await test.step('열이 열두 개다 — 백엔드가 보내는 것을 화면이 버리지 않는다', async () => {
    /*
      🔴 이 화면은 줄마다 오는 13필드 중 **넷만** 그리고 있었다. 그래서
         *"왜 이 메뉴가 나쁜가"* — 적게 팔려서인지, 개당 원가가 높아서인지,
         판매가가 낮아서인지 — 에 답할 재료가 이미 있는데 없어 보였다.
      🔒 개수를 못박는다. 하나가 조용히 빠지면 `contract-coverage` 는 여전히
         초록이다(그 센서는 *읽는가*를 보지 *그리는가*를 보지 않는다).

      ⚠️ **10 → 12** (PLAN_56 Phase 3). 공헌이익·공헌이익률 두 열이 붙었다.
         Phase 3 은 유닛·통합만 돌리고 이 스위트를 안 돌려서, 이 숫자가 그대로 낡은 채로
         있었다(`[[redesign-goes-stale-in-three-suites]]` — 같은 DOM 을 이름으로 붙잡는
         스위트가 셋인데 하나만 초록으로 만들었다). CI 에 없는 스위트는 손으로 부르지
         않으면 **영원히 조용하다**.
    */
    await expect(board.locator('thead th')).toHaveCount(12);
    for (const header of [
      '판매량',
      '판매가',
      '개당 재료비',
      '매출',
      '재료비',
      '마진',
      '마진율',
      // 🔒 Phase 3 의 두 열도 이름으로 못박는다 — 개수만 세면 이름이 바뀌어도 초록이다.
      '공헌이익',
      '공헌이익률',
    ]) {
      // ⚠️ `exact` 없이는 `재료비` 가 `개당 재료비` 도 잡고 `마진` 이 `마진율` 도 잡는다.
      //    그 실패는 "열이 두 개다" 처럼 읽혀서 원인을 화면 쪽에서 찾게 만든다.
      await expect(board.getByRole('columnheader', { name: header, exact: true })).toBeVisible();
    }
  });

  await test.step('🔒 구역이 **색과 글자 둘 다로** 말한다', async () => {
    /*
      🔒 색만 남기면 색각 이상 사용자에게 구역이 사라지고, 글자만 남기면 표를
         훑는 눈이 나쁜 줄을 못 고른다(눈은 글자보다 색을 먼저 본다). 둘 다 센다.
      ⚠️ 배지 **클래스**를 보는 이유: 글자만 보면 색을 지워도 초록이다.
    */
    const zone = first.locator('.state-badge');
    await expect(zone).toHaveCount(1);
    await expect(zone).not.toHaveText('');
    const cls = (await zone.getAttribute('class')) ?? '';
    expect(cls, '구역 배지에 색 변형 클래스가 없다').toMatch(/state-badge--(done|wait|error)/);
  });

  await test.step('펼치기 전에는 상세가 없다', async () => {
    // 🔒 양성 대조. 항상 떠 있는 것을 "눌러서 나왔다" 로 세면 단언이 공허해진다.
    await expect(page.getByTestId('margin-line-detail')).toHaveCount(0);
  });

  const name = (await nameCell(first).innerText()).trim();
  await first.getByRole('button', { name: '펼치기' }).click();

  await test.step('도넛이 그 메뉴 한 잔을 판매가 기준으로 쪼갠다', async () => {
    const detail = page.getByTestId('margin-line-detail');
    await expect(detail).toBeVisible();
    await expect(detail.getByRole('heading', { name: `${name} 한 잔` })).toBeVisible();

    /*
      🔒 **`Donut` 은 합이 안 맞으면 아무것도 그리지 않는다.** 그래서 "보인다" 가
         곧 "조각의 합 = 판매가" 라는 뜻이다 — 조각 값을 여기서 다시 세지 않는다.

      🔴 **조각이 둘에서 다섯이 됐다** (PLAN_56 Phase 3). 시연 시드가 메뉴별
         부자재·포장비를 넣으면서 마지막 조각의 이름이 `마진` → **`공헌이익`** 으로
         바뀌었다. 그 둘은 다른 숫자다 — 이름이 바뀐 것이 아니라 **뜻이 바뀐 것**이라
         옛 이름을 그대로 찾는 단언은 "화면이 조각을 잃었다" 처럼 빨개졌다.
      ⚠️ Phase 3 은 이 스위트를 안 돌렸다(`[[redesign-goes-stale-in-three-suites]]`).
    */
    await expect(detail.getByText('재료비', { exact: true })).toBeVisible();
    await expect(detail.getByText('포장비', { exact: true })).toBeVisible();
    await expect(detail.getByText('부자재비', { exact: true })).toBeVisible();
    // 🔒 마지막 조각이 **이익**이다. 변동비가 없는 메뉴에서는 `마진`, 있으면 `공헌이익` —
    //    시연 시드는 전 메뉴에 변동비를 넣으므로 여기서는 후자여야 한다. 둘 다 받으면
    //    변동비가 통째로 빠져도 이 줄이 통과한다.
    await expect(detail.getByText('공헌이익', { exact: true })).toBeVisible();
    await expect(detail.getByTestId('donut-center')).toContainText(/\d+\.\d%/);
    // 🔒 가운데 라벨도 함께 바뀐다 — 숫자와 이름이 어긋나면 점주가 다른 것을 읽는다.
    await expect(detail.getByText('공헌이익률', { exact: true })).toBeVisible();

    // 근거를 함께 보인다 — 숫자만 있고 출처가 없으면 점주가 다툴 수 없다.
    await expect(detail).toContainText('원가 기준');
    await expect(detail).toContainText('원가 근거');

    /*
      🔴 여기에 `menu_cost:c93d3fef-…-825b0a7c52dc` 가 **그대로 떠 있었다**
         (실측 2026-08-25 캡처). 유닛·타입체크·데모 68건이 전부 초록인 채로 —
         아무 센서도 화면의 *글자*를 읽지 않았기 때문이다.
      🔒 어휘 유닛(`feature-vocab.test.ts`)은 함수를 검사하고, 이 줄은 **그 함수가
         실제로 화면에 쓰였는지**를 검사한다. 둘 다 있어야 배선까지 닫힌다.
    */
    // ⚠️ `toHaveText` 가 아니라 `toContainText` 다 — 전자는 **전체 문자열**이 정규식과
    //    맞는지 물으므로 `not.toHaveText(/uuid/)` 는 언제나 참이 되어 공허하다.
    await expect(detail, '근거 자리에 원시 행 id 가 떠 있다').not.toContainText(
      /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/,
    );
  });

  await test.step('접으면 닫힌다', async () => {
    await first.getByRole('button', { name: '접기' }).click();
    await expect(page.getByTestId('margin-line-detail')).toHaveCount(0);
  });

  await test.step('🔴 파레토 문구가 관례값(80%)이 아니라 관측값을 말한다', async () => {
    /*
      🔴 화면이 "점선 위까지가 오늘 마진의 80% 입니다" 라고 적었는데 실제 누적은
         87% 였다. 관례값과 관측값은 다른 숫자다 — 그림은 맞고 **문장이 거짓말**을 했다.
    */
    const cutoff = page.locator('[data-testid="pareto-row"][data-cutoff="true"]');
    await expect(cutoff).toHaveCount(1);
    const cumulative = await cutoff.getAttribute('data-cumulative');
    await expect(page.locator('.margin-board-rank .reg-hint')).toContainText(`${cumulative}%`);
  });

  await test.step('사분면의 점이 상자 안에 있다', async () => {
    /*
      🔴 처음엔 0 을 기준으로 폈다. 마진율이 0.53~0.73 이면 점이 전부 위쪽 절반에
         몰리고 아래 절반이 빈다 — 빈 구역은 *"그 구역에 메뉴가 없다"* 로 읽힌다.
      ⚠️ 여기서는 **개수와 가둠**만 본다. 배치 규칙 자체는 유닛(`charts.test.tsx`)이
         고정한다 — 실 데이터로는 값이 바뀌므로 여기서 좌표를 못박으면 시드에 묶인다.
    */
    const plot = page.getByTestId('quadrant-plot');
    await expect(plot).toBeVisible();
    const box = await plot.boundingBox();
    expect(box, '사분면 상자가 그려지지 않았다').not.toBeNull();

    const points = page.getByTestId('quadrant-point');
    expect(await points.count(), '점이 두 개 미만이면 사분면이 아니다').toBeGreaterThan(1);
    for (let index = 0; index < (await points.count()); index += 1) {
      const dot = await points.nth(index).boundingBox();
      expect(dot, `점 ${index} 이 렌더되지 않았다`).not.toBeNull();
      expect(dot!.x, `점 ${index} 이 상자 왼쪽 밖이다`).toBeGreaterThanOrEqual(box!.x - 1);
      expect(dot!.x + dot!.width, `점 ${index} 이 상자 오른쪽 밖이다`).toBeLessThanOrEqual(
        box!.x + box!.width + 1,
      );
    }
  });
});

test.describe('최근 추이 — 막대가 값을 말한다', () => {
  test('🔴 막대 높이의 비가 매출의 비를 따른다 (평평한 막대는 거짓말이다)', async ({ page }) => {
    /*
      🔴 **막대 7개가 값이 1.48배 차이인데 거의 같은 높이로 그려졌다** (실측 2026-08-25 —
         캡처를 눈으로 보고 찾았다). `li` 가 `block-size: 120px` 인 세로 flex 인데 그 안에
         **막대와 글자 라벨이 함께** 들어 있다. 막대의 `block-size: N%` 는 120px 에 대해
         풀리므로 100% 막대는 라벨 자리까지 먹어 컨테이너를 넘고, flex 가 그것을
         `flex-shrink` 로 눌러 버린다. 낮은 막대는 안 눌리고 높은 막대만 눌리니
         **차이가 사라진다.**

      🔒 이것은 모든 기존 센서를 통과한다 — 요소도 있고 값 글자도 맞고 대비도 정상이다.
         틀린 것은 **그림이 말하는 내용**뿐이다. 차트가 값을 표현하지 못하면 없는 것보다
         나쁘다: 점주는 "요 며칠 고른 편" 이라고 **읽어 버린다**.

      🥇 그래서 라벨의 숫자와 막대의 픽셀을 **같이 읽어** 비를 맞춰 본다. 좌표를 못박지
         않으므로 시드 값이 바뀌어도 산다.
    */
    await page.goto('/store/margin');
    await page.waitForLoadState('networkidle');

    const bars = await page
      .locator('.margin-trend-bars li')
      .evaluateAll((items) =>
        items.map((item) => {
          const bar = item.querySelector('.margin-trend-bar');
          const label = item.querySelector('.reg-hint')?.textContent ?? '';
          const digits = label.replace(/[^0-9]/g, '');
          return {
            label: label.trim(),
            // `08-19 1,398,700원` → 앞의 `0819` 를 떼고 금액만 남긴다.
            value: /자료 없음/.test(label) ? null : Number(digits.slice(4)),
            height: bar ? Math.round(bar.getBoundingClientRect().height) : 0,
          };
        }),
      );

    const filled = bars.filter(
      (bar): bar is { label: string; value: number; height: number } =>
        bar.value !== null && Number.isFinite(bar.value) && bar.value > 0,
    );
    // 🔒 양성 대조 — 값이 다른 날이 둘 이상이어야 "비" 라는 것이 존재한다.
    expect(filled.length, '값이 있는 날이 둘 미만이다 — 아래 판정이 공허하다').toBeGreaterThan(1);
    const values = filled.map((bar) => bar.value);
    const valueRatio = Math.max(...values) / Math.min(...values);
    expect(
      valueRatio,
      `7일 매출이 거의 같다(${values.join(', ')}) — 시드가 리듬을 안 줬다면 이 검사가 공허하다`,
    ).toBeGreaterThan(1.2);

    const heights = filled.map((bar) => bar.height);
    const barRatio = Math.max(...heights) / Math.min(...heights);
    const error = Math.abs(barRatio - valueRatio) / valueRatio;
    expect(
      error,
      `막대 비 ${barRatio.toFixed(2)} 가 값 비 ${valueRatio.toFixed(2)} 와 어긋난다 ` +
        `— 높이 ${heights.join('/')}px, 값 ${values.join('/')}. ` +
        '차트가 값을 표현하지 못하고 있다',
    ).toBeLessThan(0.15);
  });
});
