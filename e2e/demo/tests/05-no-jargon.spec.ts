import { expect, test } from '@playwright/test';

import { ROUTE_CONTENT_MARKER, ROUTES, selectDemoStore } from '../harness';

/**
 * **전 구간 — 내부 어휘가 사용자 표면으로 올라오지 않는다** (`10_UIUX_진단_개선계획` §2).
 *
 * 🔒 **프로즈를 지키는 센서가 아니다.** 특정 문구가 *있는지* 가 아니라, **내부 식별자
 *    형태**가 화면에 노출되는지를 본다. 문구는 바뀌어도 되고 바뀌어야 한다 — 내부
 *    capability 코드가 보이는 것만 결함이다.
 *
 * ⚠️ 허용 예외는 목록으로 명시한다. 추적성의 증거로 **일부러 남긴 것**이 있고,
 *    그것을 구별하지 않으면 이 센서가 진짜 결함과 의도된 노출을 같은 것으로 만든다.
 */

/**
 * 내부 capability 코드 — 사용자에게 아무 의미가 없다.
 *
 * 🔴 **등급 축 3종(`T`·`L`·`R`)이 빠져 있었다**(2026-08-21 실측). 그래서 승인 검토함이
 *    배지에 `R3` 를 그대로 찍고 있었는데도 이 검사가 **구조적으로 통과**했다 — 패턴에
 *    없는 것은 아무리 화면에 떠도 잡히지 않는다. 하필 승인함은 *"제안만 하고 실행하지
 *    않는다"* 를 설명하는 차별점 화면이라, 설명 못 할 글자가 가장 나쁜 자리였다.
 *
 * 세 축의 정본: `docs/specs/TECH_SPEC.md` §4.1 —
 * `MutabilityTier(T0~T3)` · `AutonomyLevel(L0~L4)` · `ActionRiskTier(R0~R4)`.
 */
const INTERNAL_CODE =
  /\b(F\d{2}|MON-\d{2}|PEO-\d{2}|LAB-\d{2}|INT-\d{2}|EXE-\d{2}|GRO-\d{2}|INC-\d{2}|T[0-3]|L[0-4]|R[0-4])\b/;

/** 화면에 남아 있어도 되는 것 — 근거·추적성의 증거다(`10_UIUX_진단_개선계획` §11.5). */
const ALLOWED = [
  /delegation-policy:[0-9a-f-]+:v\d+/, // 정책 참조 — 어느 정책이 적용됐는지의 증거
  /sha256:[0-9a-f]+/, // 정책 지문
  /goal:[a-z-]+/, // 목표 ref — 계약 형식
  /decision:[a-z0-9-]+:[a-z0-9-]+/, // 확정 사실 ref
];

async function visibleText(page: import('@playwright/test').Page): Promise<string> {
  return (await page.locator('body').innerText())
    .split('\n')
    .filter((line) => !ALLOWED.some((allowed) => allowed.test(line)))
    .join('\n');
}

for (const [name, route] of Object.entries(ROUTES)) {
  test(`${name} 화면에 내부 capability 코드가 없다`, async ({ page }) => {
    await page.goto(route);

    // 🔒 **매장을 먼저 고정한다** (PLAN_56 Phase 7). 직원·근무표·근태 시드는 시연 매장
    //    한 곳에 붙어 있어서, 기본 매장으로 열면 `/ops/schedule` 이 빈 화면이 된다 —
    //    그리고 그 빈 화면에는 은어가 없으므로 이 검사가 **통과**한다.
    await selectDemoStore(page);
    await page.goto(route);

    // 🔴 **길이가 아니라 내용을 묻는다.** 길이 하한(>80)만 두었을 때, 백엔드를 죽여도
    //    이 검사 4건이 전부 통과했다(뮤테이션 실측) — 셸만으로 하한을 넘겼기 때문이다.
    //    화면이 실제로 그려졌다는 증거를 먼저 세우고 나서 부재를 묻는다.
    // 🔴 **아이콘 스프라이트의 `<title>` 이 이 단언을 가로챘다**(실측 2026-08-25).
    //    스프라이트는 셸에 한 번 주입되므로 DOM 순서상 늘 앞이고, 그 안의
    //    `<title>체크리스트</title>` 가 `.first()` 로 잡혀 **항상 hidden** 이었다.
    //    화면은 멀쩡한데 렌더 증거가 실패한다 — 원인이 증상을 전혀 안 닮았다.
    await expect(
      page
        .getByText(ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES])
        .filter({ visible: true })
        .first(),
      `${route} 가 그려지지 않았다 — 렌더 실패를 "은어 없음" 으로 세지 마라`,
    ).toBeVisible();

    const text = await visibleText(page);
    const hit = text.match(INTERNAL_CODE);
    expect(hit?.[0] ?? null, `${route} 에 내부 코드 노출: ${hit?.[0]}`).toBeNull();
  });
}

test('🔒 위 검사가 실제로 잡는지 (양성 대조)', () => {
  expect(INTERNAL_CODE.test('지원사업 매칭 MON-03')).toBe(true);
  expect(INTERNAL_CODE.test('마진 분석 · 확인 필요')).toBe(false);

  // 🔴 이 두 줄이 없어서 `R3` 노출이 통과했다. **고치기 전 화면 문자열 그대로**를 넣는다 —
  //    지어낸 예시를 넣으면 정규식이 실제로 무엇을 만났는지 증명하지 못한다.
  expect(INTERNAL_CODE.test('재방문 쿠폰 발송 제안 수성점 R3')).toBe(true);
  expect(INTERNAL_CODE.test('재방문 쿠폰 발송 제안 수성점 외부에 나가는 작업')).toBe(false);

  // 🔒 나머지 두 축도 함께 고정한다 — 셋은 같은 종류의 내부 어휘다(TECH_SPEC §4.1).
  expect(INTERNAL_CODE.test('변경 불가 등급 T0')).toBe(true);
  expect(INTERNAL_CODE.test('자율성 L4 오토파일럿')).toBe(true);
});

test('브리핑에 영문 라벨이 남지 않았다', async ({ page }) => {
  await page.goto(ROUTES.today);
  // 같은 이유로 여기서도 먼저 렌더를 확인한다.
  await expect(page.getByText(ROUTE_CONTENT_MARKER.today).first()).toBeVisible();
  for (const jargon of ['Manager briefing', 'Live control plane', 'LIVE BFF', 'AGENT']) {
    await expect(page.getByText(jargon, { exact: false }), `영문 라벨: ${jargon}`).toHaveCount(0);
  }
});

/**
 * 🔴 **내부 식별자 원문** — 위 검사가 보는 것과 다른 종류다 (PLAN_56 Phase 8).
 *
 * 위 `INTERNAL_CODE` 는 capability 코드(`F02`·`R3`)만 본다. 그런데 시연 캡처를 열어 보니
 * 점검 현황의 `담당` 열이 **UUID 원문을 23줄** 찍고 있었다 — 그것은 그 패턴에 없다.
 *
 * 🥇 UUID 는 **어휘 목록이 필요 없다.** 형식이 곧 판정이라, 새 화면이 생겨도 자동으로
 *    검사된다(`[[sync-list-cannot-count-itself]]` 를 피한다).
 * 🔒 근거·추적성의 증거로 남는 참조(`delegation-policy:<uuid>:v3` 등)는 위 `ALLOWED` 가
 *    이미 걸러낸다 — 같은 필터를 쓴다.
 */
for (const [name, route] of Object.entries(ROUTES)) {
  test(`${name} 화면에 UUID 원문이 없다`, async ({ page }) => {
    await page.goto(route);
    await selectDemoStore(page);
    await page.goto(route);
    await expect(
      page.getByText(ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES]).filter({ visible: true }).first(),
      `${route} 가 그려지지 않았다 — 빈 화면에는 UUID 도 없다`,
    ).toBeVisible();

    const text = await visibleText(page);
    const hits = text.match(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/g);
    expect(
      hits ? Array.from(new Set(hits)) : [],
      `${route} 에 내부 식별자가 그대로 보인다 — 점주에게 아무 뜻이 없는 글자다`,
    ).toEqual([]);
  });
}
