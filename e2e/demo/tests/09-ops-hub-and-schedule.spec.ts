import { expect, test, type Page } from '@playwright/test';

import { OPS_AREA_LINK, ROUTES, selectDemoStore } from '../harness';
import { rows } from '../../fixtures/table';

/**
 * **운영 허브의 실 지표와 근무표 히트맵** (PLAN_56 Phase 7 항목 7.4 · 피드백 P5).
 *
 * ## 🔴 무엇이 없었나
 *
 * 허브(`/ops`)는 영역마다 *"N건"* 하나만 말했고, 근무표 화면은 배정을 통째로 받아
 * 놓고도 *"배정 27건"* 만 말했다. 점주가 근무표를 확정하기 전에 답을 원하는 질문 —
 * *누가 몇 명인가 · 법에 걸리나 · 총 몇 시간인가 · 얼마인가 · 어느 날이 비었나* —
 * 에 아무것도 답하지 않았다.
 *
 * ## 🔒 왜 숫자를 **박아서** 검사하지 않는가
 *
 * 시드는 매주 이번 주 월요일로 주기를 만들고 근무일 수는 요일 배치에 따라 고정이지만,
 * 금액·시간 합계를 리터럴로 적으면 그것은 **시드의 사본**이 된다. 사본은 시드가
 * 바뀌면 함께 틀리는 것이 아니라 **함께 맞는다** — 검사가 아무 말도 하지 않게 된다.
 * 그래서 여기서는 *"규칙 엔진이 실제로 판정했는가"* 와 *"화면이 그 판정을 말하는가"* 를
 * 본다: 위반의 **조문**, 인건비의 **자릿수 있는 원화**, 공석이 **어느 요일인지**.
 *
 * ## ⚠️ 이 spec 은 수성점을 전제한다
 *
 * 직원·근무표·근태 시드는 수성점 한 곳이다(`seed_cheongsolro9_demo.DEMO_STORE_ID`).
 * 다른 매장이 선택돼 있으면 카드가 비는데, 그 빈 화면은 **결함처럼 보이지 않는다** —
 * 그래서 매 테스트가 먼저 매장을 고정한다.
 *
 * ## ⚠️ 리허설을 돌린 뒤에는 시드를 다시 넣는다
 *
 * `e2e/demo/rehearsal/relay.spec.ts` 는 **같은 주(이번 주)** 에 자기 초안을 만든다 —
 * 배정 한 줄짜리 v2 가 최신이 되어 시연용 주간 근무표(20건)를 덮는다. 데모 리셋은
 * 시드 주기를 **보존**하지만, 보존하는 것은 그 위에 얹힌 v2 다.
 *
 * 🔒 시드를 다시 돌리면 낫는다 — `seed_schedule` 은 현재 버전 위에 새 초안을 얹는다.
 *    아래 단언 메시지가 그 명령을 지목한다(`[[red-gate-hides-defects]]`: 실패 메시지가
 *    다음 단계를 말하지 않으면 사람은 원인을 다른 곳에서 찾는다).
 */

const RESEED = 'uv run python scripts/seed/seed_cheongsolro9_demo.py 로 시드를 다시 넣어라';

async function openOps(page: Page) {
  await page.goto(ROUTES.today);
  // 🔒 선택 매장은 쿠키가 정하고 그 쿠키는 `POST /api/stores/select` 로만 바뀐다.
  //    주소만 바꾸면 **다른 매장의 숫자**를 보게 된다. 헬퍼가 실패를 던지므로
  //    전환이 안 된 채로 이어 가지 않는다.
  await selectDemoStore(page);
  await page.goto(ROUTES.ops);
}

function area(page: Page, name: string) {
  return page.getByRole('region', { name });
}

test('허브 근무표 카드가 **초안·위반·공석**을 말한다 (예전엔 "N건" 하나였다)', async ({ page }) => {
  await openOps(page);
  const schedule = area(page, '근무표');

  await expect(schedule.getByText('검토 대기 초안', { exact: true })).toBeVisible();
  // 🔒 위반이 **0건이 아님**을 확인한다. 시드는 연속근무 7일을 일부러 심는다 —
  //    0이면 규칙 엔진이 안 돌았거나 시드가 의도한 그림이 아니다.
  await expect(
    schedule.getByText(/1건 위반/),
    `법정 제약이 통과로 보인다 — 시드가 심은 연속근무 7일이 없다. 리허설이 이 주의 초안을 덮었을 수 있다: ${RESEED}`,
  ).toBeVisible();
  // ⚠️ `공석` 은 이 카드에 **두 번** 나온다(지표 칸 + 7칸의 배지) — 범위를 좁히지
  //    않으면 strict mode 위반이 *"공석이 사라졌다"* 처럼 읽힌다.
  await expect(schedule.getByText('공석', { exact: true }).first()).toBeVisible();
});

test('🔴 허브에서 **어느 날이 비었는지**가 보인다 — 7칸 요약', async ({ page }) => {
  await openOps(page);
  const strip = area(page, '근무표').getByRole('list', { name: '이번 주 근무 인원' });

  // 🔒 항상 7칸이다. 근무가 있는 날만 그리면 짧은 줄이 "이번 주가 짧다" 로 읽힌다.
  await expect(strip.getByRole('listitem')).toHaveCount(7);
  // 시드는 일요일에 홀 1자리를 비워 둔다.
  await expect(
    strip.getByRole('listitem').filter({ hasText: '공석' }),
    `7칸 어디에도 공석 표시가 없다 — 비어 있는 날이 채워진 날과 같게 보인다. ${RESEED}`,
  ).toHaveCount(1);
});

test('허브 근태 카드가 **급여에 영향 있는 건수**를 따로 센다', async ({ page }) => {
  await openOps(page);
  const attendance = area(page, '근태');
  await expect(attendance.getByText('확인 필요', { exact: true })).toBeVisible();
  await expect(attendance.getByText('급여 영향', { exact: true })).toBeVisible();
});

test('🔴 세 영역이 **각자** 자기 숫자를 그린다 (하나가 죽어도 나머지가 산다)', async ({ page }) => {
  await openOps(page);
  // 🔒 `Promise.all` 로 묶으면 하나가 던질 때 셋이 함께 빈다. 그 빈 화면은 오류가
  //    아니라 **정상처럼 보인다** — 그래서 세 영역의 **고유** 지표를 각각 확인한다.
  //
  // ⚠️ 처음엔 `getByRole('list')` 로 셋을 한 번에 물었는데, 그것은 이 주장을 검사하지
  //    않는다 — `StatGrid` 는 `<div>` 라 목록이 아니고, 근태 영역에는 목록이 **아예
  //    없다**(브리핑 항목이 0건이면 문장 하나만 남는다). 세는 대상이 주장과 달랐다.
  const own: Record<string, string> = {
    체크리스트: '오늘 이행률',
    근무표: '검토 대기 초안',
    근태: '급여 영향',
  };
  for (const [name, metric] of Object.entries(own)) {
    await expect(
      area(page, name).getByText(metric, { exact: true }),
      `${name} 카드가 자기 지표를 잃었다 — 한 영역의 실패가 나머지를 죽였을 수 있다`,
    ).toBeVisible();
  }
});

test('🔴 한 줄에 선 영역 카드의 **밑변이 같다**', async ({ page }) => {
  /*
    🔴 실측(2026-08-26 · 1440px): 체크리스트 445 · 근무표 355 · 근태 292px 로 밑변이 세
       군데였다. `.ops-areas { align-items: start }` 탓에 카드가 각자 제 내용 높이로만 섰다.

    🔒 **자료가 있어야 드러난다.** 카드 높이는 내용이 정한다 — 세 영역의 내용이 같으면
       밑변은 저절로 맞고, 그때 이 검사는 아무 말도 안 한다. 그래서 실 자료 스위트가
       소유하고, **자연 높이가 실제로 다른지**를 양성 대조로 먼저 센다.

    ⚠️ 고칠 때 짝이 필요했다 — `align-items` 만 되돌리면 카드 *안쪽* 행까지 늘어나
       내용이 적은 카드는 항목 사이가 벌어진다(`align-content: start` 가 그것을 막는다).
       그래서 밑변만 보지 않고 **안쪽이 위로 모여 있는지**도 함께 본다.
  */
  await openOps(page);
  for (const width of [1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(ROUTES.ops);
    const cards = await page.evaluate(() =>
      [...document.querySelectorAll('[data-ops-area]')].map((el) => {
        const r = el.getBoundingClientRect();
        const kids = [...el.children].map((c) => c.getBoundingClientRect());
        return {
          name: el.querySelector('h2')?.textContent?.trim() ?? '?',
          top: Math.round(r.top),
          bottom: Math.round(r.bottom),
          // 내용이 실제로 차지하는 높이 — 카드 높이와 다를 수 있다(그게 요점이다).
          contentBottom: kids.length ? Math.round(Math.max(...kids.map((k) => k.bottom))) : Math.round(r.bottom),
        };
      }),
    );
    expect(cards.length, `${width}px: 영역 카드를 못 찾았다`).toBe(3);
    // 🔒 한 줄에 선 것들끼리만 비교한다 — 좁은 프리셋에서는 카드가 줄바꿈한다.
    const sameRow = cards.filter((c) => c.top === cards[0].top);
    expect(sameRow.length, `${width}px: 카드가 한 줄에 서지 않았다`).toBe(3);

    // 🔒 **양성 대조** — 내용 높이가 전부 같으면 아래 단언은 공허하다.
    const contentHeights = new Set(sameRow.map((c) => c.contentBottom));
    expect(
      contentHeights.size,
      `${width}px: 세 카드의 내용 높이가 같다 — 밑변이 맞은 것이 규칙 덕인지 우연인지 ` +
        '구별되지 않는다(시드가 바뀌었는지 확인하라)',
    ).toBeGreaterThan(1);

    const bottoms = [...new Set(sameRow.map((c) => c.bottom))];
    expect(
      bottoms.length,
      `${width}px: 밑변이 갈렸다 — ${sameRow.map((c) => `${c.name} ${c.bottom}`).join(' · ')}`,
    ).toBe(1);

    // 안쪽이 위로 모여 있다 — 늘어난 만큼은 **아래 여백**이지 항목 사이가 아니다.
    const spread = sameRow.filter((c) => c.contentBottom > c.bottom - 8);
    expect(
      spread.length,
      `${width}px: 카드 안쪽이 늘어나 내용이 벌어졌다 — align-content: start 가 빠졌나 ` +
        `(${spread.map((c) => c.name).join(', ')})`,
    ).toBeLessThan(3);
  }
});

test('근무표 화면 — KPI 5종이 뜨고 **예상 인건비가 원화**로 나온다', async ({ page }) => {
  await openOps(page);
  await page.getByRole('link', { name: OPS_AREA_LINK.schedule }).click();
  await page.waitForURL(/\/ops\/schedule$/);

  for (const label of ['배정 인원', '법정 제약', '주간 총 시간', '공석', '예상 인건비']) {
    await expect(page.getByText(label, { exact: true }).first()).toBeVisible();
  }
  // 🔒 **`null` 이 0원으로 그려지는 것**이 이 자리의 결함 모드다. 시드는 5명 전원에게
  //    시급을 준다 — 자릿수 구분된 원화가 아니면 합계가 성립하지 않은 것이다.
  await expect(
    page.getByText(/[0-9],[0-9]{3},[0-9]{3}원/),
    `예상 인건비가 원화 합계로 안 보인다 — 시급을 못 읽었거나 0원으로 접혔다. ${RESEED}`,
  ).toBeVisible();
  await expect(page.getByText('시급 미입력')).toHaveCount(0);
});

test('🔴 근무표가 **이름**으로 말한다 — `staff_id` 를 그리지 않는다', async ({ page }) => {
  await openOps(page);
  await page.getByRole('link', { name: OPS_AREA_LINK.schedule }).click();
  await page.waitForURL(/\/ops\/schedule$/);

  const table = page.getByRole('table', { name: '직원별 근무표' });
  // 시드 직원 5명. 🔒 이름이 아니라 UUID 가 뜨면 이 단언이 먼저 죽는다.
  for (const name of ['이서연', '박준호', '최민지', '김도윤', '정하늘']) {
    await expect(table.getByText(name, { exact: true })).toBeVisible();
  }
  await expect(
    table.getByText(/[0-9a-f]{8}-[0-9a-f]{4}-/),
    '표에 UUID 가 보인다 — 이름 조인이 화면까지 닿지 않았다',
  ).toHaveCount(0);
});

test('야간·연소자·연속근무가 **글자로도** 표시된다 (색만으로 말하지 않는다)', async ({ page }) => {
  await openOps(page);
  await page.getByRole('link', { name: OPS_AREA_LINK.schedule }).click();
  await page.waitForURL(/\/ops\/schedule$/);

  const table = page.getByRole('table', { name: '직원별 근무표' });
  // 🔒 색각 이상·흑백 인쇄에서 색은 사라진다. 시드의 마감조(17:00–23:00)는 야간이고
  //    김도윤은 연소자이며 박준호는 7일 연속이다 — 셋 다 글자가 붙어야 한다.
  await expect(table.getByText('야간').first()).toBeVisible();
  await expect(table.getByText('연소자')).toBeVisible();
  await expect(table.getByText(/연속 7일/)).toBeVisible();
  await expect(page.getByRole('list', { name: '근무표 표시 설명' })).toBeVisible();
});

test('🔴 범례의 견본 다섯이 **서로 다르게 보인다** (빈 견본은 옆 것을 훔친다)', async ({ page }) => {
  /*
    🔴 `휴무` 견본이 `&nbsp;` 였고 `.heat--off` 는 배경·테두리가 `transparent` 라 상자가
       **통째로 안 보였다.** `flex` 간격 때문에 눈은 `휴무` 를 그 다음 견본(분홍 = 공석)과
       짝지었고, 범례는 *"분홍은 휴무"* 라는 **틀린 말**을 했다 — 없는 것보다 나쁘다.

    🔒 위 테스트는 이것을 못 잡는다. `toBeVisible()` 은 요소가 있고 크기가 있으면 참이다
       (`[[existence-check-is-not-correctness]]`). 그래서 여기서는 **계산된 스타일**을
       브라우저에게 직접 물어 *"사람 눈에 무엇이 다른가"* 를 잰다.

    🥇 판정이 둘이다 — ① 아무 표시도 없는 견본이 있으면 안 된다 ② 두 견본이 같은 모습이면
       안 된다. ②가 없으면 다섯 개를 전부 같은 회색으로 만들어도 통과한다.
  */
  await openOps(page);
  await page.getByRole('link', { name: OPS_AREA_LINK.schedule }).click();
  await page.waitForURL(/\/ops\/schedule$/);

  const marks = await page
    .getByRole('list', { name: '근무표 표시 설명' })
    .locator('li')
    .evaluateAll((items) =>
      items.map((item) => {
        const swatch = item.querySelector('.heat');
        const style = swatch ? getComputedStyle(swatch) : null;
        return {
          label: (item.textContent ?? '').trim(),
          background: style?.backgroundColor ?? '',
          border: style?.borderColor ?? '',
          borderWidth: style?.borderWidth ?? '',
          // 🔒 색이 없으면 **글자**로 말해야 한다(흑백 인쇄·색각 이상).
          glyph: (swatch?.textContent ?? '').replace(/ /g, '').trim(),
        };
      }),
    );

  expect(marks, '범례 항목이 다섯이 아니다 — 아래 판정이 대상을 잃었다').toHaveLength(5);

  const invisible = marks.filter(
    (mark) =>
      mark.glyph === '' &&
      (mark.background === 'rgba(0, 0, 0, 0)' || mark.background === 'transparent') &&
      (mark.border === 'rgba(0, 0, 0, 0)' || mark.border === 'transparent'),
  );
  expect(
    invisible.map((mark) => mark.label),
    '견본이 보이지 않는 범례 항목이 있다 — 옆 항목의 색이 이것의 뜻으로 읽힌다',
  ).toEqual([]);

  const looks = marks.map(
    (mark) => `${mark.background}|${mark.border}|${mark.borderWidth}|${mark.glyph}`,
  );
  expect(
    new Set(looks).size,
    `두 견본이 같은 모습이다 — 범례가 구별하지 못하는 것을 구별한다고 말한다:\n${looks.join('\n')}`,
  ).toBe(marks.length);
});

test('🔴 확정을 막는 사유가 **우리말**이고 조문을 단다', async ({ page }) => {
  await openOps(page);
  await page.getByRole('link', { name: OPS_AREA_LINK.schedule }).click();
  await page.waitForURL(/\/ops\/schedule$/);

  const blockers = page.getByRole('table', { name: '확정을 막고 있는 것' });
  // 🔴 이 자리에 `입력 대기 · uncovered_slots` 가 떠 있었다 (PLAN_56 Phase 7 실측).
  //    같은 표의 옆 열은 이미 번역돼 있었는데 이 목록만 원문이었다.
  await expect(
    blockers.getByText(/uncovered_slots|hard_constraint_violations|staff_availability/),
    '확정을 막는 사유가 영문 코드로 보인다 — 점주는 무엇을 고쳐야 할지 알 수 없다',
  ).toHaveCount(0);
  await expect(blockers.getByText('연속근무일 초과')).toBeVisible();
  // 🔒 **누구인지**와 **왜인지**를 함께 말한다. 조문이 없으면 "왜 못 하나" 에 답이 없다.
  const violation = rows(blockers).filter({ hasText: '연속근무일 초과' });
  await expect(violation).toContainText('박준호');
  await expect(violation).toContainText('근로기준법 제55조');
});

test('🔴 점검 현황의 `담당` 이 **이름**이다 — 빈 이름표는 정상처럼 보인다', async ({ page }) => {
  /*
    🔴 이 열이 **UUID 원문**을 23줄 찍고 있었다(실측 2026-08-25, 시연 캡처를 눈으로 보고
       찾았다). 이름을 붙이러 갔더니 이번엔 이름표 파서가 봉투를 잘못 읽어
       (`data` vs `items`) 전부 `확인 필요` 가 됐다 — **오류가 아니라 정상적인 빈 결과로
       보이는** 실패다. 그래서 `확인 필요` 가 아니라 **이름이 있는지**를 묻는다.

    🔒 이름을 **못 얻었을 때 id 로 되돌아가지 않는 것**도 함께 지킨다. 셋은 서로 다른
       사실이다: 이름 · 이름 모름(`확인 필요`) · 담당 없음(`미지정`).
  */
  await page.goto('/ops/checklist-status');
  await selectDemoStore(page);
  await page.goto('/ops/checklist-status');
  await page.waitForLoadState('networkidle');

  // ⚠️ 캡션 이름은 `PLAN_57` Phase 1 에서 바뀌었다 — 구획이 자동 처리를 주장하지
  //    않게 되면서 `자동으로 처리된 항목` → `기한이 지난 업무`.
  const auto = page.getByRole('table', { name: '기한이 지난 업무' });

  /*
    🔴 **이 표는 시각에 따라 있기도 없기도 하다.** 시드의 가장 이른 미완 업무가
       09:00(서울) 기한이라, 그 전에는 기한 지난 업무가 **정말로 없고** 표도 없는 것이
       맞다. 예전 단언은 `toBeVisible()` 하나뿐이어서 00:11 에 돌리자 빨개졌는데,
       그것은 제품 결함이 아니라 **하루 중 언제 돌렸는가**였다
       ([[clock-dependent-defects]] — 낮에만 초록인 검사는 밤에 거짓말을 한다).

    🥇 그래서 **양방향으로** 단언한다. 없어야 할 시간대에 표가 *있으면* 그것도 결함이다
       (기한이 안 지난 업무를 지났다고 그리는 것). 한쪽만 재면 그 절반을 못 본다.
  */
  const seoulHour = Number(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Seoul',
      hour: '2-digit',
      hour12: false,
    }).format(new Date()),
  );
  const EARLIEST_UNFINISHED_DUE_HOUR = 9;

  if (seoulHour < EARLIEST_UNFINISHED_DUE_HOUR) {
    await expect(
      auto,
      `서울 ${seoulHour}시 — 아직 기한이 지난 업무가 없어야 한다(가장 이른 미완 기한은 ` +
        `${EARLIEST_UNFINISHED_DUE_HOUR}시). 표가 보인다면 기한 계산이 틀린 것이다`,
    ).toHaveCount(0);
    return;
  }

  await expect(
    auto,
    `서울 ${seoulHour}시 — ${EARLIEST_UNFINISHED_DUE_HOUR}시 기한 업무가 미완이므로 ` +
      '이 표가 있어야 한다. 없다면 시드가 그 업무를 못 만들었거나 기한 계산이 틀렸다',
  ).toBeVisible();

  // 🔒 시드가 담당을 실재하는 직원에게 건다 — 이름이 하나도 없으면 이름표가 죽은 것이다.
  await expect(
    auto.getByText('확인 필요'),
    '담당 이름을 하나도 못 얻었다 — `loadAssigneeNames` 가 빈 표를 돌려주고 있다',
  ).toHaveCount(0);
  await expect(
    auto.getByText(/[0-9a-f]{8}-[0-9a-f]{4}-/),
    '담당 열에 UUID 가 보인다',
  ).toHaveCount(0);
  // 🔒 그리고 영문 상태가 아니라 우리말이어야 한다.
  await expect(auto.getByText(/^(todo|in_progress|done)$/)).toHaveCount(0);
});

test('🔴 점검 현황의 `체크 판정`·`정시 출퇴근` 이 비어 있지 않다', async ({ page }) => {
  /*
    🔴 이 화면의 네 자리 중 **둘이 늘 비어 있었다** (실측 2026-08-25).
       `체크 판정` 은 *"제출된 체크가 없습니다"*, `정시 출퇴근` 은 `0` 이었다.
       둘 다 **오류가 아니라 정상 갈래**라 어떤 센서도 말하지 않았다 —
       빈 칸은 *"정상"* 이 아니라 **"모름"** 이다([[demo-data-is-mine-to-author]]).

    🔴 그리고 그 표를 채우자 **숨어 있던 결함 셋**이 한꺼번에 드러났다. 파서가 판정에
       한글 라벨을 넣는데 소비자 셋은 원본 코드를 기대해서, 모든 행이 ① 대기 색 ②
       "확인 필요" ③ 잠긴 것으로 그려졌다. 컴포넌트 테스트는 픽스처에 `judgment: 'PASS'`
       를 손으로 적어 초록이었다 — **빈 표가 그 거짓 초록을 가려 주고 있었다.**

    🥇 그래서 여기서는 *"표가 있는가"* 가 아니라 **판정 셋이 서로 다르게 보이는가**를
       묻는다. 한 종류만 뜨면 그 구분은 시연에서 한 번도 발화하지 않는다.
  */
  await page.goto('/ops/checklist-status');
  await selectDemoStore(page);
  await page.goto('/ops/checklist-status');
  await page.waitForLoadState('networkidle');

  // ① 지표 — `정시 출퇴근` 은 **오늘** work_date 만 읽는다(합계가 맞아도 0일 수 있다).
  const onTime = page.locator('.stat', { hasText: '정시 출퇴근' });
  await expect(onTime).toBeVisible();
  await expect(onTime, '정시 출퇴근이 0이다 — 시드가 오늘 근태를 안 만들었다').not.toContainText(
    /(^|\D)0($|\D)/,
  );

  // ② 판정 표 — 통과·재확인·미이행이 **함께** 보여야 색 구분이 발화한다.
  const judgments = page.getByRole('table', { name: '제출된 체크의 판정' });
  await expect(judgments, '체크 판정 표가 없다 — 시드가 오늘 점검 사진을 안 만들었다').toBeVisible();
  for (const label of ['통과', '재확인', '미이행']) {
    await expect(
      judgments.getByText(label, { exact: true }).first(),
      `판정 "${label}" 이 화면에 없다`,
    ).toBeVisible();
  }
  // 🔒 이중 번역이 되살아나면 전부 이 글자가 된다.
  await expect(
    judgments.getByText('확인 필요'),
    '판정이 "확인 필요"로 뭉개졌다 — 파서와 화면의 어휘가 다시 갈렸다',
  ).toHaveCount(0);

  // ③ 제출한 사람이 UUID 가 아니다 — `담당` 열과 같은 결함이 여기에도 있었다.
  await expect(
    judgments.getByText(/[0-9a-f]{8}-[0-9a-f]{4}-/),
    '제출 열에 UUID 가 보인다',
  ).toHaveCount(0);

  // 🔒 통과만 "열림"이다. 셋이 전부 잠기면 판정이 화면에서 아무 일도 하지 않는다.
  await expect(
    rows(judgments).filter({ hasText: '통과' }).first(),
  ).toHaveAttribute('data-unlocked', 'true');
});

test('🔴 점검 현황이 **없는 기능**을 말하지 않는다 (자동 처리 · 사진 판독)', async ({ page }) => {
  /*
    🔴 이 화면이 둘을 주장하고 있었다 (PLAN_57 §0 · 실측 2026-08-25):

    | 화면이 말한 것 | 실제 |
    |---|---|
    | `자동 처리된 것` | `tasks.filter(t => t.overdue)` — 봉투에 자동처리 신호가 **없다** |
    | `사진 판독이 모호한 항목은…` | `manual_checks` 를 쓰는 production 코드가 **0건** |

    🔒 하필 이 제품의 서사가 *"제안만 하고 실행하지 않는다"* 다. 시연에서 그 문장을
       설명하려는 순간 뒷받침할 것이 없다 — 그래서 **없는 말을 하지 않는 것**이 먼저다.

    🔵 **PLAN_57 Phase 3·5 가 둘 다 실물을 만들었다** (2026-08-25). 그래서 이 검사는
       사라지지 않고 **조건부**가 됐다 — 등재한 공백을 채울 때 단언을 지우면 그 자리는
       다시 아무도 보지 않는 곳이 된다([[register-gaps-as-sensors]]).

       | 주장 | 지금 |
       |---|---|
       | `자동 처리` | 자동배정 행이 **있을 때만** 그 구획이 말한다 |
       | `사진 판독` | 여전히 **없다** — 사람이 판정한다. 제출 경로가 생긴 것과 별개다 |
  */
  await page.goto('/ops/checklist-status');
  await selectDemoStore(page);
  await page.goto('/ops/checklist-status');
  await page.waitForLoadState('networkidle');

  // 🥇 양성 대조 먼저 — 화면이 안 그려졌으면 아래 "없다" 는 빈 것에 대한 진술이다.
  await expect(page.getByRole('heading', { name: '기한이 지난 업무' })).toBeVisible();

  /*
    ⚠️ **본문 전체를 훑지 않는다.** 새 문구 *"자동으로 처리하지 않고 여기에 그대로
       올립니다"* 는 **부정문**이라 문자열 검사에 걸린다 — 그런데 그 문장은 참이고
       유용하다. 거짓 주장이 살던 자리는 **자료에 이름을 붙이는 곳**이었다.
  */
  /*
    🔴 처음엔 `page.locator('main')` 으로 잡았는데 **이 셸에는 `<main>` 이 없다** —
       `AppShell` 은 `<div className="pos-content">` 를 쓴다. 그래서 이름표를 **0개**
       골랐고, 양성 대조가 없었다면 이 검사는 *조용히 통과*했을 것이다
       ([[register-gaps-as-sensors]] — 열거 0건이면 전부 공허하다).
  */
  const main = page.locator('.pos-content');
  const labels = main.locator('h2, h3, caption, th');
  // 🥇 양성 대조 — 이름표를 못 고르면 아래 "없다" 는 빈 것에 대한 진술이다.
  expect(await labels.count(), '검사할 이름표를 못 골랐다').toBeGreaterThan(4);

  /*
    🔒 **자동을 말해도 되는 자리는 하나뿐이다** — `자동으로 배정된 업무` 구획.
       그 구획은 `assignment_origin='auto'` 인 행이 있을 때만 서므로, 그 이름표가 보이는
       것 자체가 근거가 있다는 뜻이다. 다른 이름표가 자동을 말하면 그것은 근거 없는
       주장이고, 그 모양이 바로 이 검사가 처음 만들어진 이유다.
  */
  const allowed = '자동으로 배정된 업무';
  const claims = await labels.filter({ hasText: '자동' }).allTextContents();
  expect(
    claims.filter((text) => text.trim() !== allowed),
    `근거 없이 자동 처리를 주장하는 이름표: ${JSON.stringify(claims)}`,
  ).toEqual([]);

  /*
    ⚠️ **제출 경로가 생긴 것과 자동 판독은 다른 사실이다** (PLAN_57 Phase 3 이후에도 유효).
       직원이 사진을 올리는 문은 열렸지만, 그 사진을 **읽어서 판정하는 것은 사람**이다.
       모델이 판정한다고 말하는 순간 그것은 다시 없는 기능이 된다.
  */
  await expect(
    main.getByText('사진 판독'),
    '사진을 자동으로 읽는 것은 없다 — 판정은 사람이 한다',
  ).toHaveCount(0);
});

test('🔵 자동으로 배정된 업무가 **근거와 함께** 보인다 (PLAN_57 Phase 5)', async ({ page }) => {
  /*
    🔴 이 화면은 오래 *"자동 처리된 것"* 이라는 제목으로 **그냥 기한 지난 업무**를 그렸다.
       Phase 1 이 그 말을 지웠고, Phase 5 가 근거를 만들었다 — 이제 그 근거가 화면까지
       닿는지를 여기서 센다.

    🔒 **위 검사(`없는 기능을 말하지 않는다`)만으로는 부족하다.** 그것은 *"허용되지 않은
       이름표가 없다"* 를 보므로, 구획이 아예 안 그려져도 통과한다 — 등재한 공백을 채울
       때는 양방향으로 세야 한다([[register-gaps-as-sensors]]).

    ⚠️ 시드가 이 행을 **보장**한다(`verify()` 의 `오늘 자동배정` 1행). 없으면 시드가 먼저
       빨개진다.
  */
  await page.goto('/ops/checklist-status');
  await selectDemoStore(page);
  await page.goto('/ops/checklist-status');
  await page.waitForLoadState('networkidle');

  const table = page.getByRole('table', { name: '자동으로 배정된 업무' });
  await expect(table).toBeVisible();
  await expect(rows(table)).toHaveCount(1);

  /*
    🔒 **근거가 서울 시간으로 읽혀야 한다.** 저장은 UTC 이고, 그대로 그리면 마감 근무가
       오전으로 보인다 — 그 오류는 화면상 완전히 정상으로 읽힌다.
    ⚠️ 시각을 못 읽으면 화면이 `근거 확인 필요` 로 떨어진다. 그 문구가 보이면 그것은
       "자동배정을 설명하지 못하는" 화면이다.
  */
  await expect(table.getByText(/^근무 \d{2}:\d{2}–\d{2}:\d{2}$/)).toBeVisible();
  await expect(table.getByText('근거 확인 필요')).toHaveCount(0);
});
