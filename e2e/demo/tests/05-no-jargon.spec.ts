import { expect, test } from '@playwright/test';

import { ROUTE_CONTENT_MARKER, ROUTES } from '../harness';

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

/** 내부 capability 코드 — 사용자에게 아무 의미가 없다. */
const INTERNAL_CODE = /\b(F\d{2}|MON-\d{2}|PEO-\d{2}|LAB-\d{2}|INT-\d{2}|EXE-\d{2}|GRO-\d{2}|INC-\d{2})\b/;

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

    // 🔴 **길이가 아니라 내용을 묻는다.** 길이 하한(>80)만 두었을 때, 백엔드를 죽여도
    //    이 검사 4건이 전부 통과했다(뮤테이션 실측) — 셸만으로 하한을 넘겼기 때문이다.
    //    화면이 실제로 그려졌다는 증거를 먼저 세우고 나서 부재를 묻는다.
    await expect(
      page.getByText(ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES]).first(),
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
});

test('브리핑에 영문 라벨이 남지 않았다', async ({ page }) => {
  await page.goto(ROUTES.today);
  // 같은 이유로 여기서도 먼저 렌더를 확인한다.
  await expect(page.getByText(ROUTE_CONTENT_MARKER.today).first()).toBeVisible();
  for (const jargon of ['Manager briefing', 'Live control plane', 'LIVE BFF', 'AGENT']) {
    await expect(page.getByText(jargon, { exact: false }), `영문 라벨: ${jargon}`).toHaveCount(0);
  }
});
