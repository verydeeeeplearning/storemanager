/**
 * readable-surfaces — **모든 표면의 글자가 배경 위에서 읽히는가** (PLAN_54 C6 Phase 2).
 *
 * 🔴 왜 이 스위트가 따로 생겼나 (실측 2026-08-23). 밝은 배경 위의 밝은 글자는 **어떤
 *    게이트에도 안 걸린다** — 요소는 존재하고, 텍스트도 DOM 에 있고, `toBeVisible()` 도
 *    통과하고, Playwright 는 클릭까지 한다. 근태 정정 화면의 면책 문구가 **1.34:1** 로
 *    있었는데(어두운 프로토타입 셸에서 들고 온 `#f0d2bf`) 타입체크·유닛 911·E2E 89 가
 *    전부 초록이었다.
 *
 * 🔒 **화면을 한 번 여는 것이 전부다.** 상호작용 없이 첫 페인트만 본다 — 그래서 싸고,
 *    표면을 늘리는 비용이 한 줄이다. 상호작용 뒤에만 나타나는 글자(폼·토스트)는 그
 *    흐름을 아는 spec 이 자기 자리에서 잰다(`labor-correction` 이 그 예다).
 *
 * ⚠️ **여기 없는 화면은 검사되지 않는다.** 새 표면을 만들면 이 목록에 한 줄 더한다.
 */
import { measureReadability } from '../fixtures/readable';
import { expect, test } from '../fixtures/seed-state';
import { clippedContent } from '../fixtures/clipping';
import { MIN_READABLE_CELL_PX, squashedCells } from '../fixtures/table-geometry';

const SURFACES = [
  '/login', '/consent',
  '/today', '/manager', '/manager/work', '/manager/context', '/ops', '/margin', '/labor', '/schedule', '/staff', '/orders',
  '/ops/schedule', '/ops/attendance', '/ops/tasks', '/ops/checklist-status',
  '/ops/standards', '/ops/standards/rechecks', '/settings/data-return', '/ops/distributions', '/notifications/standards', '/work/standards',
  '/grants', '/inquiries', '/approvals', '/notifications', '/settings',
  '/hq', '/owner', '/agent-ops', '/store-onboarding',
  '/work', '/work/attendance',
  '/work/inspections/00000000-0000-4000-8000-000000000001',
  /*
   * 🔴 **여덟 화면이 목록 밖에 있었다** (PLAN_55 Phase 6.1 · 실측 2026-08-25).
   *    위 목록의 `/margin`·`/labor`·`/orders` 등은 구 `[surface]` 프로토타입이고,
   *    점주가 실제로 여는 제품 화면은 `/store/margin`·`/ops/attendance` 처럼 **다른
   *    주소**다. 이름이 닮아서 "이미 있다"로 읽히기 쉬웠다(`existence-check-is-not-correctness`).
   *
   * 🔒 Phase C 가 이 여덟 화면에 **표·타일·스텝퍼·진행바**를 새로 얹었다. 새 관용구는
   *    새 색을 쓰므로, 목록에 없으면 그 색은 아무도 재지 않는다.
   */
  '/store', '/store/margin', '/store/inventory', '/store/grants',
  '/notifications/approvals', '/settings/members', '/settings/policy', '/settings/stores',
  /*
   * 🔴 **다섯 화면이 도달 가능해지면서 목록에 들어왔다** (PLAN_60 P6.1 · A8).
   *    백엔드·BFF·화면이 다 있는데 내비에 링크가 없어 점주가 갈 수 없었고, 그래서
   *    **대비를 한 번도 재지 않았다.** 이제 `/ops`·`/store` 에서 눌리므로 제품 표면이다.
   *
   * ⚠️ `/labor` 은 이미 위에 있다 — 그쪽만 `e2e/live` 가 실 PG 로 밟고 있었기 때문이다.
   *    나머지 다섯은 같은 `[surface]` 라우트인데도 아무도 열지 않아 빠져 있었다.
   */
  '/monitoring', '/forecast', '/franchise', '/social', '/location',
  /*
   * 🔴 **남은 여섯이 R3 의 "미확인" 이었다** (PLAN_60 P6.5 · 실측 2026-08-29).
   *    `[surface]` 22장 중 이 여섯만 어떤 스위트도 열지 않았다 — 즉 *"렌더되는가"* 조차
   *    아무도 묻지 않았다. 진단이 이것을 **URL 실측 숙제**로 남겼는데, 한 번 손으로 여는
   *    것은 그 시점에 대한 진술일 뿐이라 다음 변경에 다시 모른다. 목록에 넣어 **매번**
   *    묻게 한다([[register-gaps-as-sensors]]).
   *
   * ⚠️ `/tax`·`/reports` 는 openapi 경로가 **0건**인 정적 껍데기라 허브에서 링크하지
   *    않았다(P6.1). 링크하지 않는 것과 **렌더를 확인하지 않는 것**은 다른 일이다 —
   *    주소는 살아 있고 누구든 칠 수 있다.
   */
  '/policies', '/incidents', '/reviews', '/campaigns', '/tax', '/reports',
  /*
   * 🔴 **기준 확인**(PLAN_61 P6.13).
   * ⚠️ 여기서 재는 것은 **매장 없는 껍데기**다 — 위 목록은 시드 없이 열기 때문이다.
   *    카드와 `state-badge--wait` 배지는 자료가 있어야 그려지므로, 그쪽은 갈래를 심는
   *    `provisional-standard.spec.ts` 가 자기 자리에서 잰다(위 §"상호작용 뒤에만
   *    나타나는 글자" 와 같은 이유다).
   */
  '/standards',
  '/promotions',
] as const;

for (const surface of SURFACES) {
  test(`${surface} 의 글자가 배경 위에서 읽힌다`, async ({ page }) => {
    await page.goto(surface);
    const { checked, unreadable } = await measureReadability(page);
    // 🔒 양성 대조 — 렌더가 실패하면 검사 대상이 0건이고, 그때의 "위반 없음" 은
    //    화면이 아니라 **빈 것**에 대한 진술이다.
    expect(checked, `${surface} 에서 검사할 글자를 못 찾았다`).toBeGreaterThan(5);
    expect(
      unreadable,
      unreadable
        .map((row) => `${row.selector} "${row.text}" ${row.color} on ${row.background} = ${row.ratio}:1`)
        .join(' | '),
    ).toEqual([]);
  });
}

/*
  🔴 **글자가 있어도 못 읽는 두 번째 방식: 짓눌린 열** (실측 2026-08-25).

  승인 검토함의 `항목` 열이 **한 글자 폭**으로 눌려 제목이 세로로 800px 넘게 흘렀다.
  고정 폭 6개의 합(748px)이 표 컨테이너(759px)를 거의 다 먹었고, 남은 열이 최소 내용
  폭까지 눌린 것이다 — 한글은 아무 데서나 줄바꿈되므로 그 최소가 한 글자다.

  🔒 위의 대비 검사도, `toBeVisible()` 도, `scrollWidth` 넘침 검사도 전부 통과한다.
     셀은 좁아진 만큼 **세로로 길어질 뿐** 넘치지 않는다. 그래서 기하를 직접 잰다.

  ⚠️ **자료가 있어야 드러난다.** 위 32화면은 시드 없이 열어 표가 대개 비어 있다 —
     행이 0이면 셀도 0이고, 그때의 "이상 없음" 은 빈 것에 대한 진술이다. 그래서
     여기서는 표에 행이 실제로 차는 갈래를 심고 연다.
*/
const TABLE_SURFACES = [
  { seed: 'briefing:approval-pending', route: '/today' },
  { seed: 'runtime-approval', route: '/notifications/approvals' },
  { seed: 'labor:correction-review', route: '/labor' },
] as const;

for (const { seed, route } of TABLE_SURFACES) {
  test(`${route} 의 표가 짓눌리지 않는다`, async ({ page, seedTo }) => {
    await seedTo(seed);
    await page.goto(route);
    // ⚠️ 승인함·근태는 **클라이언트에서 받아 그린다** — 이동 직후에 재면
    //    본문 행이 0이라 양성 대조가 먼저 빨개진다(실측). 행이 생긴 뒤에 쟴다.
    await expect(page.locator('table.tbl tbody tr').first()).toBeVisible();

    const { checked, squashed } = await squashedCells(page);
    // 🔒 양성 대조 — 잰 셀이 없으면 아래 단언은 공허하다.
    expect(checked, `${route} 에 본문 셀이 없다 — 시드가 표를 채우지 못했다`).toBeGreaterThan(3);
    expect(
      squashed,
      squashed
        .map(
          (cell) =>
            `[${cell.table}] ${cell.column} = ${cell.width}x${cell.height}px ` +
            `(< ${MIN_READABLE_CELL_PX}px) "${cell.text}"`,
        )
        .join(' | '),
    ).toEqual([]);
  });

  test(`${route} 의 내용이 잘려 사라지지 않는다`, async ({ page, seedTo }) => {
    /*
      🔴 **읽을 수 없는 세 번째 방식: 잘려서 도달 못 함** (실측 2026-08-25 · 실 데이터).
         `/today` 의 브리핑 보드가 `overflow: hidden` 인 채 그리드 트랙(461px)에 눌려
         내용 777px 중 **352px 을 잘랐고 스크롤바도 없었다.** 잘린 것이 그 화면의 요점인
         결정 표 세 줄 전부였는데, 대비 검사도 `toBeVisible()` 도 전부 통과했다 —
         행은 DOM 에 있고 높이도 정상(73px)이다. **부모가 그리지 않을 뿐이다.**

      🔒 **뷰포트를 낮춰서 잰다.** 이 결함은 *"내용이 그릇보다 크다"* 일 때만 나타나는데
         픽스처의 행 수는 언제든 줄 수 있다. 데이터 양에 기대면 센서가 조용히 무력해진다 —
         실측으로 확인했다: 시드 없이 재면 이 뮤테이션을 **못 잡는다**. 조건 쪽을 고정한다.
    */
    await seedTo(seed);
    await page.setViewportSize({ width: 1280, height: 520 });
    await page.goto(route);
    await expect(page.locator('table.tbl tbody tr').first()).toBeVisible();

    const { checked, clipped } = await clippedContent(page);
    expect(checked, `${route} 에서 잘림을 잴 대상을 못 찾았다`).toBeGreaterThan(0);
    expect(
      clipped,
      clipped
        .map((box) => `[${box.kind}] ${box.selector} ${box.clientHeight}px 안에 ${box.scrollHeight}px — ${box.lost}px`)
        .join(' | '),
    ).toEqual([]);
  });
}
