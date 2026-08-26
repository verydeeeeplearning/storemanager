import { expect, test } from '../fixtures/seed-state';

/**
 * **실패를 한 벌로 말한다** — 500 과 503(게이트)이 다른 사실이라는 것 (PLAN_59 Phase 5).
 *
 * ## 🔴 무엇이 있었나 (리뷰 실측 2026-08-26)
 *
 * | | 실측 |
 * |---|---|
 * | 게이트(503)와 장애(500)가 **글자 하나 다르지 않은** 화면 | **11곳 중 9곳** (B-02) |
 * | 실패 시 live region 개수 | 로딩 1 → 실패 **0** (B-03) |
 * | 실패를 그리는 색 | `--st-wait-*`(🟠 대기) 7화면 (B-04) |
 * | 같은 500 에 대한 시각 처리 / 가능한 행동 | **4가지 / 3가지** (B-05) |
 *
 * 🔒 **옳은 형태가 이 레포에 이미 있다.** `error-surface.ts` 가 실패를 7종으로 나누고
 *    `retryable` 까지 계산하는데 — **그 값으로 재시도 버튼을 그리는 곳이 0곳이었다.**
 *    `[[readers-without-a-writer]]` 의 거울상이다: 생산자는 있는데 소비자가 없다.
 *
 * ## 🔒 왜 fixture 스위트인가
 *
 * 응답을 **우리가 만들어 준다**(`page.route`). 실 데이터가 필요 없고, 오히려 실패를
 * 강제하는 것이 목적이라 시드 상태에 의존하지 않는 편이 낫다. CI 에서도 돈다.
 */

/** BFF 가 실제로 내는 게이트 응답 — `code` 라는 **명시 신호**만 게이트다(`feature-flags.ts`). */
const GATE_BODY = JSON.stringify({
  code: 'manager_upstream_feature_disabled',
  featureFlag: 'F09_CONSENT_LEDGER',
  retryable: false,
});
const ERROR_BODY = JSON.stringify({ code: 'manager_upstream_error', retryable: true });

type Target = {
  readonly name: string;
  readonly route: string;
  /** 이 화면이 **클라이언트에서** 부르는 경로. 서버 렌더 경로는 `page.route` 로 못 막는다. */
  readonly api: string;
  /**
   * 🔒 이 자리에 **문구**를 적었다가 한 번 속았다 — `/ops/tasks` 의 `업무` 는 셸 제목에도
   *    있어서 매장이 없어 본문이 통째로 없는 화면에서도 전제가 통과했다. 그래서 전제는
   *    문구가 아니라 **"주입하면 화면이 바뀌는가"** 로 잰다(아래 describe).
   */
};

const TARGETS: readonly Target[] = [
  { name: '검토함', route: '/notifications/approvals', api: '**/api/approvals**' },
  { name: '동의 기록', route: '/settings/consents', api: '**/api/consents**' },
  { name: '구성원 명부', route: '/settings/members', api: '**/api/members**' },
  {
    name: '알림 설정',
    route: '/settings/notifications',
    api: '**/api/notification-preferences**',
  },
  { name: '업무 지시', route: '/ops/tasks', api: '**/api/staff-tasks**' },
];

/**
 * 🔴 **갈래를 안 심으면 `/ops/tasks` 는 주입이 닿지 않는 화면이 된다** (실측 2026-08-26).
 *    매장이 없으면 그 페이지는 `StaffTaskBoard` 대신 *"아직 등록한 매장이 없습니다"*
 *    패널을 그린다 — 그러면 500 과 503 이 같은 화면인 것이 **당연하고**, 그 초록/빨강은
 *    제품이 아니라 시드 상태에 대한 진술이 된다.
 * ⚠️ **아무 갈래나 되는 것이 아니다.** 서버측 온보딩 fixture 는 `onboarding:` 과 `error:`
 *    로 시작하는 갈래에만 응답한다(`onboarding-status-e2e.ts`) — 다른 이름은 조용히
 *    실 API 경로로 떨어지고, 상류가 없으니 매장도 없다. 처음에 `capabilities-ready` 를
 *    골랐다가 그 침묵에 걸렸다.
 */
const BRANCH = 'onboarding:active';

async function inject(
  page: import('@playwright/test').Page,
  target: Target,
  status: number,
  body: string,
) {
  await page.route(target.api, (route) =>
    route.fulfill({ status, contentType: 'application/json', body }),
  );
  await page.goto(target.route);
  // 🔒 화면이 실패 상태에 **도달했는지** 먼저 본다. 아직 로딩 중인 화면을 재면
  //    "실패 표시가 없다" 가 로딩에 대한 진술이 된다.
  await page.waitForLoadState('networkidle');
}

/**
 * 🔒 **주입이 이 화면에 실제로 닿는가** — 나머지 검사 전체의 전제다.
 *
 * 이 대조가 없으면, 그 API 를 아예 부르지 않는 화면에서도 *"게이트와 장애가 같다"* 가
 * 참이 되어 **제품 결함처럼 보이는 시드 결함**이 된다. 실제로 한 번 그렇게 읽었다.
 */
/** 본문(셸 제외)의 눈에 보이는 글자 — 두 상태를 비교하는 대상. */
async function bodyText(page: import('@playwright/test').Page): Promise<string> {
  const main = page.locator('.pos-content');
  return ((await main.count()) > 0 ? await main.innerText() : await page.locator('body').innerText())
    .replace(/\s+/g, ' ')
    .trim();
}

test.describe('주입이 그 화면에 닿는다 (전제)', () => {
  for (const target of TARGETS) {
    test(`${target.name} (${target.route})`, async ({ page, seedTo }) => {
      await seedTo(BRANCH);
      /*
        🔴 처음엔 *"주입하면 글자가 바뀌는가"* 로 적었는데 그것으로는 부족했다 — fixture
           세계에는 상류가 없어 **정상 상태도 이미 같은 종류의 실패**(503 → `transient`)라,
           500 을 주입해도 문구가 한 글자도 안 바뀐다. 그 침묵이 *"주입이 안 닿았다"* 와
           구별되지 않았다.
        🔒 그래서 **요청이 실제로 나갔는지**를 센다. 이것은 화면 상태와 무관한 사실이다.
      */
      let hits = 0;
      await page.route(target.api, (route) => {
        hits += 1;
        return route.fulfill({ status: 500, contentType: 'application/json', body: ERROR_BODY });
      });
      await page.goto(target.route);
      await page.waitForLoadState('networkidle');
      expect(
        hits,
        `${target.route}: ${target.api} 로 나간 요청이 0건이다 — 이 화면은 지금 시드에서 그 `
          + '경로를 부르지 않는다. 그 상태에서 아래 검사들은 화면이 아니라 시드를 재고, '
          + '실패하면 제품 결함처럼 보인다',
      ).toBeGreaterThan(0);
    });
  }
});

test.describe('게이트와 장애가 같은 화면을 내지 않는다', () => {
  for (const target of TARGETS) {
    test(`${target.name} (${target.route})`, async ({ page, seedTo }) => {
      await seedTo(BRANCH);
      await inject(page, target, 500, ERROR_BODY);
      const failed = await bodyText(page);
      await page.unrouteAll();

      await inject(page, target, 503, GATE_BODY);
      const gated = await bodyText(page);

      // 🔒 양성 대조 — 둘 다 빈 문자열이면 아래 `not.toBe` 는 통과하지 못하지만,
      //    둘 다 같은 로딩 문구여도 통과하지 못한다. 길이 하한으로 "화면이 무언가는
      //    그렸다" 를 먼저 세운다.
      expect(failed.length, `${target.route}: 500 화면이 비어 있다 — 주입이 안 먹었을 수 있다`)
        .toBeGreaterThan(10);
      expect(gated.length, `${target.route}: 503 화면이 비어 있다`).toBeGreaterThan(10);

      expect(
        gated,
        `${target.route}: 게이트(503)와 장애(500)가 **같은 화면**이다 — `
          + '게이트는 다시 시도해도 열리지 않고 장애는 열릴 수 있다. 같은 문구면 그 차이가 사라진다',
      ).not.toBe(failed);

    });
  }
});

test.describe('실패는 스크린리더에도 도달한다', () => {
  for (const target of TARGETS) {
    test(`${target.name} (${target.route})`, async ({ page, seedTo }) => {
      await seedTo(BRANCH);
      await inject(page, target, 500, ERROR_BODY);
      const live = await page
        .locator('.pos-content [role="alert"], .pos-content [role="status"], .pos-content [aria-live]')
        .count();
      expect(
        live,
        `${target.route}: 실패 상태에 live region 이 0개다 — 로딩은 알리고 실패는 알리지 않는다 `
          + '(WCAG 2.2 AA 4.1.3). 화면을 보지 않는 사용자는 "불러오는 중" 을 들은 뒤 영원히 기다린다',
      ).toBeGreaterThan(0);
    });
  }
});

test.describe('실패를 대기색으로 그리지 않는다', () => {
  for (const target of TARGETS) {
    test(`${target.name} (${target.route})`, async ({ page, seedTo }) => {
      await seedTo(BRANCH);
      await inject(page, target, 500, ERROR_BODY);
      const tinted = await page.evaluate(() => {
        /* `--st-wait-*` = 🟠 대기, `--st-error-*` = 🔴 예외. 실패에 대기색을 쓰면 같은
           사고가 화면에 따라 "기다리는 중" 으로도 "예외" 로도 보인다. */
        const wait = getComputedStyle(document.documentElement)
          .getPropertyValue('--st-wait-fg').trim();
        const toRgb = (hex: string) => {
          const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
          return m ? `rgb(${parseInt(m[1], 16)}, ${parseInt(m[2], 16)}, ${parseInt(m[3], 16)})` : hex;
        };
        const waitRgb = toRgb(wait);
        const out: string[] = [];
        const scope = document.querySelector('.pos-content') ?? document.body;
        for (const node of Array.from(scope.querySelectorAll('*'))) {
          const own = Array.from(node.childNodes)
            .filter((c) => c.nodeType === Node.TEXT_NODE)
            .map((c) => (c.textContent ?? '').trim())
            .join(' ')
            .trim();
          if (!own) continue;
          if (!/불러오지|실패|열리지|오류|없습니다/.test(own)) continue;
          if (getComputedStyle(node).color === waitRgb) out.push(own.slice(0, 40));
        }
        return out;
      });
      expect(
        tinted,
        `${target.route}: 실패 문구가 대기색(--st-wait-fg)으로 그려진다 — 실패는 --st-error-* 다`,
      ).toEqual([]);
    });
  }
});

test.describe('되는 실패에는 다시 시도할 길이, 안 되는 실패에는 출구가 있다', () => {
  for (const target of TARGETS) {
    test(`${target.name} (${target.route})`, async ({ page, seedTo }) => {
      await seedTo(BRANCH);
      await inject(page, target, 500, ERROR_BODY);
      /* 🔒 `retryable` 은 `failureCopy` 가 이미 계산한다 — 없던 것은 **그 값을 그리는 곳**
         이다. 그래서 "재시도 버튼이 있는가" 로 그 배선을 잰다. */
      const retry = page.locator('.pos-content button', { hasText: /다시 (시도|불러)/ });
      await expect(
        retry.first(),
        `${target.route}: 다시 시도하면 열릴 수 있는 실패인데 다시 시도할 길이 화면에 없다`,
      ).toBeVisible();

      await page.unrouteAll();
      await inject(page, target, 503, GATE_BODY);
      /*
        🔴 **판정을 화면 전체로 하면 옆 패널을 센다.** `/settings/members` 는 명부와 초대
           두 구획이 각자 자기 경로를 읽는데, 하나만 게이트로 주입하면 나머지는 여전히
           **진짜 장애**다 — 그 패널이 재시도 버튼과 "잠시 후" 를 그리는 것은 **옳다**.
           한 번 그것을 제품 결함으로 읽었다(리뷰 B-13 이 말한 부분 실패가 바로 이 모양이다).
        🔒 그래서 게이트 단언은 **게이트 뼈대 안쪽**으로 좁힌다.
      */
      const gate = page.locator('[data-surface-state="gated"]').first();
      await expect(gate, `${target.route}: 게이트 응답인데 게이트 뼈대가 없다`).toBeVisible();
      expect(
        await gate.locator('button, a', { hasText: /다시 (시도|불러)/ }).count(),
        `${target.route}: 게이트 화면이 재시도를 준다 — 눌러도 플래그가 열릴 때까지 같은 화면이다`,
      ).toBe(0);
      expect(
        (await gate.innerText()).replace(/\s+/g, ' '),
        `${target.route}: 게이트 안내가 "잠시 후 다시" 를 말한다 — 오지 않을 잠시 후다`,
      ).not.toContain('잠시 후');
      // 🔒 막힌 사용자에게는 출구를 준다(막다른 곳에 두지 않는다).
      expect(
        await gate.locator('a[href]').count(),
        `${target.route}: 게이트 안내에 나갈 길이 하나도 없다`,
      ).toBeGreaterThan(0);
    });
  }
});

test('🔒 실패 화면의 뼈대가 화면마다 다르지 않다', async ({ page, seedTo }) => {
  /*
    🔴 리뷰 실측: 같은 500 에 대해 시각 처리 **4가지** · 가능한 행동 **3가지**.
       하나는 `.pending-wiring`(= *"아직 만들어지지 않았다"*)이라 **잠깐 죽은 API 가
       미구현으로 읽혔다.**
    🔒 그래서 클래스 이름의 **집합**을 잰다 — 문구는 화면마다 달라도 되고 달라야 한다.
  */
  await seedTo(BRANCH);
  const skeletons = new Set<string>();
  for (const target of TARGETS) {
    await page.unrouteAll();
    await inject(page, target, 500, ERROR_BODY);
    const cls = await page.evaluate(() => {
      const scope = document.querySelector('.pos-content') ?? document.body;
      const node = scope.querySelector('[data-surface-state]');
      return node?.getAttribute('data-surface-state') ?? '(없음)';
    });
    skeletons.add(cls);
  }
  expect(
    [...skeletons].sort(),
    '실패 화면의 뼈대가 하나가 아니다 — 같은 사고가 화면마다 다른 물건으로 보인다',
  ).toEqual(['failed']);
});
