import { mkdirSync } from 'node:fs';

import { expect, test, type Page } from '@playwright/test';

/**
 * 시연 문서용 화면 캡처.
 *
 * 🔒 **리허설(`e2e/demo/rehearsal/relay.spec.ts`)과 같은 길을 걷는다.** 거기서 여섯 자리를
 *    고쳤고, 문서의 그림이 그 고친 순서를 그대로 보여줘야 한다. 다른 길로 찍으면 문서가
 *    대본과 어긋난다.
 */

test.describe.configure({ mode: 'serial' });

/**
 * 캡처 출력 디렉터리.
 *
 * 고객사 미팅 자료로 남기려면 `DEMO_CAPTURE_DIR` 에 그 고객사 기록 폴더를 준다
 * (예: `docs/biz/<고객사_미팅>/21_화면캡처`). 비우면 추적되지 않는 `test-results-demo-capture/` 에 쓴다.
 * 🔒 `test-results-demo/` 는 Playwright 가 실행을 시작할 때 비우므로, 캡처를 그 아래에 두지 않는다.
 */
const OUT = process.env.DEMO_CAPTURE_DIR || 'test-results-demo-capture';
const SECRET = 'local-only';
const INVITEE_ACCESS_TOKEN = 'e2e-mock-invitee-token';
const DEV_STORE_ID = '22222222-2222-4222-8222-222222222222'; // 수성점
const INVITEE_NAME = '김지훈';

/**
 * 캡처를 돌려도 되는 **서울 시간대**.
 *
 * 🔴 **밤에 찍으면 문서가 빠뜨림으로 거짓말한다** (실측 2026-08-26, 00:2x KST).
 *    이 화면들은 상당수가 *"오늘 아직 안 된 일"* 을 보여주는데, 시드의 가장 이른 미완
 *    업무가 09:00(서울) 기한이라 그 전에는 `확인이 필요한 것` 도 `기한이 지난 업무` 도
 *    **정말로 비어 있다.** 그림은 참인데 **제품을 실제보다 못하게** 그린다 — 그리고
 *    빈 구획은 오류처럼 보이지 않으므로 아무 센서도 말하지 않는다
 *    ([[rendered-output-needs-human-eyes]] · [[demo-data-is-mine-to-author]]).
 *
 * ⚠️ 새로고침·해시·mtime 검사는 이것을 못 잡는다. 파일은 멀쩡히 새것이고 DOM 도 정상이다.
 *    **그림이 무슨 말을 하는지**는 그 검사들의 사정거리 밖이다.
 *
 * 🔒 그래서 무르게 경고하지 않고 **막는다.** 경고는 로그에 묻히고, 묻힌 채로 찍힌 그림이
 *    회의 자료가 된다. 정말 밤에 찍어야 한다면 이 상수를 잠시 넓히되, 그때는 무엇이
 *    비어 나오는지 알고 넓히는 것이다.
 */
const CAPTURE_SEOUL_HOURS = { from: 9, to: 23 } as const;

function seoulHour(): number {
  return Number(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Seoul',
      hour: '2-digit',
      hour12: false,
    }).format(new Date()),
  );
}

test.beforeAll(() => {
  // 🔒 우회는 **있어야 한다** — 없으면 급할 때 가드를 지우게 되고, 지워진 가드는
  //    돌아오지 않는다. 다만 **손으로 적어야** 지나가므로 모르고 지나칠 수는 없다.
  if (process.env.DEMO_CAPTURE_ANY_HOUR === '1') {
    console.log('[capture] DEMO_CAPTURE_ANY_HOUR=1 — 시간대 가드를 넘긴다');
    mkdirSync(OUT, { recursive: true });
    return;
  }
  const hour = seoulHour();
  expect(
    hour,
    `서울 ${hour}시에는 캡처하지 않는다 — 이 시각에는 \`확인이 필요한 것\`·` +
      '`기한이 지난 업무` 가 **정말로 비어** 있어서, 찍힌 그림이 제품을 실제보다 ' +
      `못하게 보여준다. ${CAPTURE_SEOUL_HOURS.from}~${CAPTURE_SEOUL_HOURS.to}시 사이에 ` +
      '다시 돌려라(시드를 먼저 새로 돌리는 것도 잊지 말 것).',
  ).toBeGreaterThanOrEqual(CAPTURE_SEOUL_HOURS.from);
  expect(hour).toBeLessThanOrEqual(CAPTURE_SEOUL_HOURS.to);
  mkdirSync(OUT, { recursive: true });
});

function seoulToday(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());
}

function seoulMonday(): string {
  const anchor = Date.parse(`${seoulToday()}T00:00:00Z`);
  const weekday = (new Date(anchor).getUTCDay() + 6) % 7;
  return new Date(anchor - weekday * 86_400_000).toISOString().slice(0, 10);
}

/**
 * 릴레이가 쓰는 첫 주 — **이번 주가 아니라 다음 주**다 (PLAN_56 Phase 7).
 *
 * 🔴 시연 시드가 이번 주에 주간 근무표(배정 20건·위반 1건·공석)를 만든다. 주기가 이미
 *    있는 주는 작성 화면의 "어느 주를 만들까요" 에 **나오지 않으므로**, 이번 주를 쓰면
 *    릴레이가 `did not find some options` 로 멈춘다 — 그 실패는 제품 결함처럼 보인다.
 *
 * 🔒 릴레이의 이야기는 *"직원이 근무 가능을 내고 점주가 확정을 요청한다"* 이고 **어느
 *    주인지는 이야기의 일부가 아니다.** 이번 주는 시드가 갖고, 릴레이는 그 다음 두 주를
 *    쓴다 — 두 자산이 서로를 덮지 않는다.
 */
const WEEK = new Date(Date.parse(`${seoulMonday()}T00:00:00Z`) + 7 * 86_400_000)
  .toISOString()
  .slice(0, 10);
const SHIFT_DAY = new Date(Date.parse(`${WEEK}T00:00:00Z`) + 2 * 86_400_000)
  .toISOString()
  .slice(0, 10);
const NEXT_WEEK = new Date(Date.parse(`${WEEK}T00:00:00Z`) + 7 * 86_400_000)
  .toISOString()
  .slice(0, 10);
const NEXT_SHIFT_DAY = new Date(Date.parse(`${NEXT_WEEK}T00:00:00Z`) + 2 * 86_400_000)
  .toISOString()
  .slice(0, 10);

/** 캡처 폭 — 시연 문서에 넣는 그림의 기준. 🔒 화면마다 바꾸지 않는다(비교가 깨진다). */
const SHOT_WIDTH = 1440;
const SHOT_MIN_HEIGHT = 900;
/**
 * 🔒 상한. 무한 스크롤이나 렌더 사고로 높이가 폭주하면 수십 MB 짜리 PNG 가 남는다.
 *
 * ⚠️ **4000 은 좁았다** — 마진 화면 셋이 32~50px 씩 넘겨 아래가 잘렸다(실측 2026-08-25).
 *    이 값은 "화면이 이만큼 길 리 없다" 는 폭주 방지선이지 **디자인 상한이 아니다.**
 *    넘는 화면이 나오면 그 사실이 로그로 나오므로 여기서 조용히 잘리지는 않는다.
 */
const SHOT_MAX_HEIGHT = 5000;

/**
 * 다 재고 난 **뒤에** 늦게 오는 내용을 몇 번까지 따라가 줄 것인가.
 *
 * ⚠️ 무한 루프로 두지 않는다 — 매 틱 조금씩 자라는 화면이 있으면 캡처가 영영 안 끝난다.
 *    따라가지 못한 만큼은 아래 `leftover` 단언이 **실패로** 말한다(조용히 자르지 않는다).
 */
const SETTLE_TRIES = 3;

/**
 * 화면을 **잘리지 않게** 찍는다 (PLAN_56 Phase 8 항목 8.3).
 *
 * 🔴 종전에는 `fullPage: false` 라 뷰포트만 찍혔다 — 마진 표 7행 중 아래가 조용히
 *    잘려 나갔다. **그리고 `fullPage: true` 로 바꿔도 안 낫는다**: 이 셸은
 *    `.pos-content` 가 **내부 스크롤러**라 document 높이가 늘 뷰포트와 같다.
 *    Playwright 는 document 를 기준으로 늘리므로 첫 화면만 찍고 끝난다.
 *
 * 🥇 그래서 **내용 높이를 재서 뷰포트를 그만큼 키운 뒤** 찍는다(2026-08-25 실측으로
 *    확인한 방법). 찍고 나면 되돌린다 — 다음 화면이 거대한 뷰포트를 물려받으면
 *    레이아웃이 시연 화면과 달라진다.
 */
/**
 * 지금 이 뷰포트에서 내용을 다 담으려면 몇 px 이 필요한가.
 *
 * 🔴 **셸마다 재는 법이 다르다.** 점주 셸은 `.pos-content` 가 내부 스크롤러라 그
 *    `scrollHeight` 가 곧 내용이다. 그런데 직원 셸은 `min-height: 100dvh` + 고정 탭바라
 *    `documentElement.scrollHeight` 가 **늘 뷰포트보다 144px 크다** — 뷰포트를 키우면
 *    내용도 같이 커져서 루프가 영원히 수렴하지 않는다(실측 2026-08-25: 1476 → 1764,
 *    부족분은 매번 그대로 144px).
 *
 * 🥇 그래서 직원 셸에서는 **내용의 가장 아래 모서리**를 잰다. 뷰포트에 매인 컨테이너가
 *    아니라 그 안에 실제로 그려진 것들의 바닥이라, 뷰포트를 키워도 움직이지 않는다.
 */
async function neededHeight(page: Page): Promise<number> {
  return page.evaluate(() => {
    const content = document.querySelector('.pos-content');
    if (content) {
      /*
        🔴 **위에 있는 것을 상단바 하나로만 셌다** (실측 2026-08-26, 운영 허브).
           종전엔 `.pos-topbar` 높이 + `content.scrollHeight` 였는데, 이 화면에는 둘
           사이에 **긴급 배너**가 하나 더 있다(`긴급 — 지금 확인이 필요합니다`, 약 130px).
           배너는 어느 쪽에도 안 세어져서 계산이 그만큼 작았고, 루프는 900px 에서
           멈췄으며, 마지막 근태 카드가 **한가운데서 잘렸다.**

        ⚠️ 아래 `leftover` 단언은 같은 함수로 재기 때문에 **같이 속는다** — 0 을 보고
           통과한다. 잘린 그림은 오류처럼 보이지 않으므로(카드가 하나 덜 보일 뿐이다)
           회의 자료를 만든 사람만 그것을 모른다.

        🥇 그래서 높이를 **더하지 말고 위치를 읽는다.** `.pos-content` 의 뷰포트 좌표
           `top` 은 *위에 무엇이 몇 개 있든* 그 전부를 이미 포함한 값이다. 앞으로 배너가
           하나 더 늘어도 이 식은 손댈 필요가 없다([[sync-list-cannot-count-itself]] —
           위에 있는 것들을 열거하지 않는다).
      */
      const top = document.querySelector('.pos-topbar, header');
      const chrome = top ? top.getBoundingClientRect().height : 0;
      return Math.ceil(chrome + content.scrollHeight + 24);
    }

    const main = document.querySelector('.staff-main');
    if (main) {
      const head = document.querySelector('.staff-head');
      const tabs = document.querySelector('.staff-tabs');
      let bottom = main.getBoundingClientRect().top;
      for (const child of Array.from(main.children)) {
        bottom = Math.max(bottom, child.getBoundingClientRect().bottom);
      }
      const tabsHeight = tabs ? tabs.getBoundingClientRect().height : 0;
      const headHeight = head ? head.getBoundingClientRect().height : 0;
      // `bottom` 은 뷰포트 좌표라 스크롤 위치를 더해야 문서 기준이 된다.
      // 🔒 머리는 `bottom` 안에 이미 포함돼 있다(문서 좌표) — 다시 더하면 매번 커진다.
      void headHeight;
      return Math.ceil(bottom + window.scrollY + tabsHeight + 24);
    }

    /*
      🔴 **여기서는 여백을 더하지 않는다.** 세 번째 셸(합류 폼 등)은 `body` 가
         `min-height: 100vh` 라 `scrollHeight` 가 늘 뷰포트와 같다 — 거기에 `+24` 를
         더하면 **부족분이 영원히 24px** 이고 루프가 수렴하지 않는다(실측 2026-08-25:
         수렴 가드가 정확히 그 24 를 잡았다). 넘치는 만큼만 자란다.
    */
    return Math.ceil(
      Math.max(document.documentElement.scrollHeight, document.body.scrollHeight),
    );
  });
}

async function shot(page: Page, name: string) {
  // 재기 전에 늦게 오는 것을 기다린다. 이것 자체는 옳지만 아래 미해결 건은 **못 고쳤다.**
  await page.waitForLoadState('networkidle');

  /*
    🔴 **미해결 — `10_운영_허브` 는 지금도 아래가 잘린다** (2026-08-26).
       숫자를 그대로 남긴다. 다시 파는 사람이 처음부터 재현하지 않아도 되도록.

       · `.pos-content` 는 `top=64 bot=843 scrollHeight=779 clientHeight=779` 라고 답한다
         — 즉 *"900px 뷰포트에 121px 남기고 다 들어간다"*.
       · 그런데 같은 순간 찍힌 그림에는 상단바와 내용 사이에 **긴급 배너**(약 130px)가
         있고, 마지막 근태 카드가 y=900 에서 **한가운데 잘려** 있다.
       · 찍기 직전에 DOM 을 떠 보면 배너가 **없다**(`.pos-content top=64`). 그림에는
         있다. `networkidle` 을 기다려도, 재기를 세 번 반복해도 달라지지 않았다.

    ⚠️ 그래서 아래 `leftover` 단언은 **0 을 보고 통과한다** — 단언이 무른 게 아니라
       측정 대상이 그 시점에 거짓을 말한다.

    🔒 시도했다가 **되돌린 것 셋** (전부 다른 화면에서 수렴 가드가 발화했다):
       ① `chrome` 대신 `.pos-content` 의 실제 `top` 을 더하기 → `08_본사_알림함` 25px
       ② 자손들의 최하단 `bottom` 으로 재기 → 값이 그대로(그 시점엔 배너가 없으니까)
       ③ ②+`+24` 여백 → `05_마진_원가_채운_폼` 24px
       원인은 이 셸의 `.pos-content` 높이가 **뷰포트에 매여** 있다는 것이다 — 재는 식에
       무엇을 더하든 뷰포트를 키우면 그 값도 같이 커져 루프가 수렴하지 않는다.

    🥇 다음 사람에게: 배너를 **언제 누가** 붙이는지부터 보라(`AppShell` 의 긴급 배너).
       측정식을 고치는 길은 세 번 다 막혔다.
  */

  await page.waitForLoadState('networkidle').catch(() => {});
  await page.waitForTimeout(700); // 로딩 문구가 지나간 뒤를 찍는다

  /*
    🔴 **한 번만 재고 늘리면 여전히 잘린다** (실측 2026-08-25: `08_본사_알림함_새카드.png`
       맨 아래 `정보` 구획이 반쯤 잘려 나갔다). 뷰포트를 키우면 **반응형 레이아웃이 다시
       잡히면서 내용 높이가 달라진다** — 처음 잰 값은 그 전의 값이다.

    🔒 그래서 **다시 재고, 자라면 다시 늘린다.** 몇 번이면 잦아든다(보통 1~2회).
    🥇 그리고 마지막에 **남은 넘침을 단언한다.** 종전에는 재고 늘리고 무조건 찍었으므로
       잘린 그림이 조용히 문서로 들어갔다 — 정책 화면의 세 겹 침묵과 같은 모양이다
       (`[[red-gate-hides-defects]]`: 확인 없는 다음 단계는 늘 성공한 것처럼 보인다).
  */
  /*
    🔴 **폭을 먼저 못박는다.** 루프는 *자랄 때만* `setViewportSize` 를 부르므로, 내용이
       900px 안에 들어가는 짧은 화면은 리사이즈를 **한 번도 거치지 않는다** — 그러면
       프로젝트 기본 뷰포트(1280×720)로 찍히고, 문서에 폭이 다른 그림이 섞인다
       (실측 2026-08-25: 30장 중 5장이 1280×720 이었다). 폭이 섞이면 그림끼리 비교가
       깨지는데, **그 사실이 파일 목록을 열어 보기 전에는 안 보인다.**
  */
  await page.setViewportSize({ width: SHOT_WIDTH, height: SHOT_MIN_HEIGHT });
  await page.waitForTimeout(400);

  let height = SHOT_MIN_HEIGHT;
  let gap = Number.POSITIVE_INFINITY;
  for (let attempt = 0; attempt < 6; attempt += 1) {
    /*
      🔴 **재는 시점이 리사이즈 직후면 안 된다** (실측 2026-08-25: `15_직원_홈_합류직후`
         가 1476px 에서 멈췄는데 실제로는 144px 이 더 필요했다). 방금 바꾼 뷰포트의
         레이아웃이 아직 안 잡힌 상태에서 재면 **작은 값**이 나오고, 루프는 그것을
         "다 잡혔다" 로 읽고 빠져나온다. 그래서 재기 **전에** 기다린다.
    */
    if (attempt > 0) await page.waitForTimeout(400);
    const next = Math.min(Math.max(await neededHeight(page), SHOT_MIN_HEIGHT), SHOT_MAX_HEIGHT);
    if (next <= height) break;
    /*
      🔒 **부족분이 안 줄면 수렴하지 않는 것이다.** 뷰포트에 매인 높이(`100dvh` 등)를
         재고 있다는 뜻이고, 계속 돌면 상한까지 올라가 거대한 PNG 만 남는다. 조용히
         받아들이지 말고 여기서 터뜨린다 — 재는 법을 고쳐야 하는 신호다.
    */
    if (attempt > 0 && next - height >= gap) {
      throw new Error(
        `${name}: 뷰포트를 키워도 부족분이 ${gap}px 그대로다 — ` +
          '뷰포트에 매인 높이를 재고 있다. `neededHeight` 를 이 셸에 맞춰라',
      );
    }
    gap = next - height;
    height = next;
    await page.setViewportSize({ width: SHOT_WIDTH, height });
  }
  await page.waitForTimeout(400); // 마지막 리사이즈도 잡힐 시간을 준다

  /*
    🔴 **재고 나서 내용이 더 왔다** (실측 2026-08-26, 운영 허브 `10_운영_허브`).
       화면을 찍기 직전에 DOM 을 떠 봤더니 `ops-areas` 가 819px 에서 끝나 있었는데,
       바로 그 다음 순간 찍힌 그림에는 **긴급 배너**(약 130px)가 맨 위에 붙어 있었다.
       배너는 하이드레이션 뒤에 붙으므로, 위 루프는 배너 **없는** 페이지를 재고
       *"900px 이면 충분하다"* 로 끝냈고, 배너가 붙으면서 마지막 근태 카드가
       화면 밖으로 밀려 **한가운데서 잘렸다.**

    ⚠️ 그래서 아래 `leftover` 단언이 **0 을 보고 통과했다** — 단언이 틀린 게 아니라
       **너무 일찍 잰 것**이다. 잘린 그림은 오류처럼 보이지 않으므로
       (카드가 하나 덜 보일 뿐이다) 회의 자료를 만든 사람만 그것을 모른다
       ([[rendered-output-needs-human-eyes]]).

    🥇 그래서 *"들어간다"* 가 아니라 **"두 번 재서 같다"** 를 기다린다. 값이 흔들리는
       동안은 페이지가 아직 자라는 중이고, 그때 찍은 그림은 무엇이든 될 수 있다.
  */
  for (let settle = 0; settle < SETTLE_TRIES; settle += 1) {
    const again = await neededHeight(page);
    if (again <= height) break;
    height = Math.min(again, SHOT_MAX_HEIGHT);
    await page.setViewportSize({ width: SHOT_WIDTH, height });
    await page.waitForTimeout(400);
  }

  const leftover = (await neededHeight(page)) - height;
  // ⚠️ 상한에 걸린 것은 **다른 사실**이다 — 실패가 아니라 알려야 할 일이다.
  if (height >= SHOT_MAX_HEIGHT) {
    if (leftover > 1) {
      console.log(`[shot] ${name}: 내용이 ${SHOT_MAX_HEIGHT}px 상한을 ${leftover}px 넘는다`);
    }
  } else {
    expect(
      leftover,
      `${name}: 뷰포트 ${height}px 에 내용이 ${leftover}px 남는다 — 그림 아래가 잘린다`,
    ).toBeLessThanOrEqual(1);
  }

  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: false });
  await page.setViewportSize({ width: SHOT_WIDTH, height: SHOT_MIN_HEIGHT });
}

async function ownerSession(page: Page) {
  const response = await page.request.post('/api/test/session', {
    data: { email: 'demo-owner@local.test', secret: SECRET, role: 'owner' },
  });
  expect(response.ok(), `본사 세션 발급 실패 (${response.status()})`).toBeTruthy();
}

async function staffSession(page: Page) {
  const response = await page.request.post('/api/test/session', {
    data: {
      email: 'staff@local.test',
      secret: SECRET,
      role: 'staff',
      accessToken: INVITEE_ACCESS_TOKEN,
    },
  });
  expect(response.ok(), `직원 세션 발급 실패 (${response.status()})`).toBeTruthy();
}

async function selectStore(page: Page, storeId: string) {
  const response = await page.request.post('/api/stores/select', { data: { storeId } });
  expect(response.status(), await response.text()).toBe(200);
}

// ── 막 1 · 본사 ──────────────────────────────────────────────────────────────

test('막1 본사 — 브리핑 · 케이스 상세 · 마진', async ({ page }) => {
  await ownerSession(page);

  await page.goto('/today');
  await expect(page.getByText('매장 12곳')).toBeVisible({ timeout: 20_000 });
  await shot(page, '01_today_브리핑');

  await page.getByRole('link', { name: '자세히 보기' }).first().click();
  await expect(page).toHaveURL(/\/cases\//, { timeout: 20_000 });
  await shot(page, '02_케이스_상세');

  // ⚠️ **링크가 아니라 버튼이다.** 그냥 이동하는 게 아니라 **케이스의 매장으로 전환한 뒤**
  //    이동하기 때문이다 — 링크로 만들면 지금 선택된 다른 매장의 마진이 뜬다.
  await page.getByRole('button', { name: /마진 분석 화면에서 자세히 보기/ }).click();
  await expect(page.locator('.pos-head-title')).toContainText('칠곡점', { timeout: 20_000 });
  await shot(page, '03_마진_칠곡점');
});

// ── 막 2 · 점주 (수성점) ─────────────────────────────────────────────────────

test('막2 점주 — 원가 입력과 근거 남기기', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/store/margin');
  await expect(page.locator('.pos-head-title')).toContainText('수성점', { timeout: 20_000 });
  await shot(page, '04_마진_수성점_입력전');

  await page.getByLabel('메뉴 코드').fill('DEMO-LATTE');
  await page.getByLabel('메뉴 이름').fill('시즌 라떼');
  await page.getByLabel('판매가 (원)').fill('4500');
  await page.getByLabel('한 개당 재료비 (원)').fill('5200');
  await page.getByLabel('오늘 판매 수량').fill('18');
  await shot(page, '05_마진_원가_채운_폼');

  await page.getByRole('button', { name: '저장하고 마진 다시 계산' }).click();
  await expect(page.getByRole('status')).toContainText('기록했습니다', { timeout: 20_000 });
  await shot(page, '06_마진_저장_완료');

  // 🔴 새로고침이 필요하다 — 곧바로 누르면 화면이 아무 말도 하지 않는다.
  await page.reload();
  await expect(page.getByText('시즌 라떼').first()).toBeVisible({ timeout: 20_000 });

  await page.getByRole('button', { name: '이 계산을 근거로 남기기' }).click();
  const observe = page.locator('section[aria-labelledby="margin-observe-title"]');
  await expect(observe.getByRole('status')).toContainText('근거를 남겼습니다', { timeout: 30_000 });
  await shot(page, '07_근거로_남기기_결과');

  await page.goto('/notifications');
  await expect(page.getByText('수성점').first()).toBeVisible({ timeout: 20_000 });
  await shot(page, '08_본사_알림함_새카드');
});

test('막2 점주 — 재고와 발주안', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/store/inventory');
  await page.waitForLoadState('networkidle');
  await shot(page, '09_재고_발주');
});

test('막2 점주 — 마감 점검', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops');
  await page.waitForLoadState('networkidle');
  await shot(page, '10_운영_허브');

  /*
    🔴 **여기서 찍어야 한다** (PLAN_56 Phase 7). 아래 막3 이 같은 주에 자기 초안을
       만들어 시연용 주간 근무표(배정 20건·위반 1건·공석 1자리)를 덮는다 — 뒤에서
       찍으면 문서에 **배정 한 줄짜리** 근무표가 실린다. 순서가 곧 내용이다.
  */
  await page.goto('/ops/schedule');
  await page.waitForLoadState('networkidle');
  await shot(page, '10b_근무표_주간');

  await page.goto('/ops/checklist-status');
  await page.waitForLoadState('networkidle');
  await shot(page, '11_점검_현황_목록');
});

test('막2 점주 — 직원 초대', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/settings/members');
  await expect(page.locator('#invite-label')).toBeVisible({ timeout: 20_000 });
  await page.locator('#invite-label').fill(INVITEE_NAME);
  await page.locator('#invite-role').selectOption('staff');
  await shot(page, '12_초대_폼');

  await page.getByRole('button', { name: '초대 링크 만들기' }).click();
  const linkField = page.locator('input[readonly]');
  await expect(linkField).toBeVisible({ timeout: 20_000 });
  await shot(page, '13_초대_링크');

  const link = await linkField.inputValue();
  process.env.CAPTURE_INVITE_PATH = new URL(link).pathname;
});

// ── 막 3 · 직원 ──────────────────────────────────────────────────────────────

test('막3 직원 — 합류', async ({ page }) => {
  const path = process.env.CAPTURE_INVITE_PATH;
  expect(path, '앞 단계가 초대 링크를 넘기지 못했다').toBeTruthy();

  await page.goto('/login');
  await staffSession(page);
  await page.goto(path!);
  await expect(page.getByRole('heading', { name: '합류 정보를 확인해 주세요' })).toBeVisible({
    timeout: 20_000,
  });
  await page.locator('#join-name').fill(INVITEE_NAME);
  await page.locator('#join-birth').fill('1998-03-12');
  await page.locator('#join-hire').fill(seoulToday());
  await page.getByRole('checkbox').check();
  await shot(page, '14_합류_폼');

  await page.getByRole('button', { name: '합류하기' }).click();
  await expect(page).not.toHaveURL(/\/invite\//, { timeout: 20_000 });
  await shot(page, '15_직원_홈_합류직후');
});

test('막3 점주 — 업무 지시 (언제까지 칸)', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/tasks');
  const assignee = page.getByLabel('누구에게');
  await expect(assignee).toBeVisible({ timeout: 20_000 });
  const target = assignee.locator('option', { hasText: INVITEE_NAME });
  await assignee.selectOption((await target.getAttribute('value')) ?? '');
  await page.getByLabel('무엇을 할지').fill('마감 청소 확인 후 사진 남기기');
  await shot(page, '16_업무지시_폼');

  await page.getByRole('button', { name: '업무 지시하기' }).click();
  await expect(page.getByText('마감 청소 확인 후 사진 남기기')).toBeVisible({ timeout: 20_000 });
  await shot(page, '17_업무지시_완료');
});

test('막3 직원 — 오늘 할 일과 출근', async ({ page }) => {
  await page.goto('/login');
  await staffSession(page);
  await page.goto('/work');
  await expect(page.getByText('마감 청소 확인 후 사진 남기기')).toBeVisible({ timeout: 20_000 });
  await shot(page, '18_직원_오늘할일');

  await page.getByRole('button', { name: '출근 찍기' }).click();
  await page.waitForTimeout(1500);
  await shot(page, '19_직원_출근_완료');
});

// ── 막 3-3 · 근무표 (두 주) ──────────────────────────────────────────────────

test('막3 근무표 — 막힌 쪽 (둘째 주)', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/schedule');
  await expect(page.getByRole('heading', { name: '근무표 작성' })).toBeVisible({ timeout: 20_000 });
  await page.getByLabel('어느 주를 만들까요').selectOption(NEXT_WEEK);
  await page.getByRole('button', { name: '근무 주기 만들기' }).click();
  await expect(page.getByText(`${NEXT_WEEK} 주`).first()).toBeVisible({ timeout: 20_000 });

  await page.getByRole('button', { name: '배정 한 줄 추가' }).click();
  const row = page.locator('li.sched-assign-row').first();
  const assignee = row.locator('select');
  const target = assignee.locator('option', { hasText: INVITEE_NAME });
  await assignee.selectOption((await target.getAttribute('value')) ?? '');
  await row.getByPlaceholder('날짜').fill(NEXT_SHIFT_DAY);
  await row.getByPlaceholder('시작').fill('09:00');
  await row.getByPlaceholder('끝').fill('18:00');
  await row.getByPlaceholder('휴게(분)').fill('60');
  await page.getByRole('button', { name: '초안 만들기' }).click();
  await expect(page.getByRole('heading', { name: /초안 v1/ })).toBeVisible({ timeout: 20_000 });
  await shot(page, '20_근무표_확정요청_없음');
});

test('막3 근무표 — 직원이 낸다 (첫 주)', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/schedule');
  await page.getByLabel('어느 주를 만들까요').selectOption(WEEK);
  await page.getByRole('button', { name: '근무 주기 만들기' }).click();
  await expect(page.getByText(`${WEEK} 주`).first()).toBeVisible({ timeout: 20_000 });

  await page.goto('/login');
  await staffSession(page);
  await page.goto('/work/schedule');
  await expect(page.getByRole('heading', { name: '근무 가능 입력' })).toBeVisible({
    timeout: 20_000,
  });
  await shot(page, '21_직원_근무가능_입력');
  await page.getByLabel(`${SHIFT_DAY} 근무 가능 여부`).selectOption('available');
  await page.getByRole('button', { name: '근무 가능 입력 내기' }).click();
  await expect(page.getByText('근무 가능 입력을 냈습니다')).toBeVisible({ timeout: 20_000 });
  await shot(page, '22_직원_근무가능_제출');
});

test('막3 근무표 — 열린 쪽 (첫 주) 과 확정 요청', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/ops/schedule');
  await page.getByRole('button', { name: '배정 한 줄 추가' }).click();
  const row = page.locator('li.sched-assign-row').first();
  const assignee = row.locator('select');
  const target = assignee.locator('option', { hasText: INVITEE_NAME });
  await assignee.selectOption((await target.getAttribute('value')) ?? '');
  await row.getByPlaceholder('날짜').fill(SHIFT_DAY);
  await row.getByPlaceholder('시작').fill('09:00');
  await row.getByPlaceholder('끝').fill('18:00');
  await row.getByPlaceholder('휴게(분)').fill('60');
  await page.getByRole('button', { name: '초안 만들기' }).click();
  await expect(page.getByText('확정 가능')).toBeVisible({ timeout: 20_000 });
  await shot(page, '23_근무표_확정가능');

  await page.getByRole('button', { name: '확정 승인 요청 보내기' }).click();
  await expect(page.getByText('아직 승인 검토함에는 올라가지 않았습니다')).toBeVisible({
    timeout: 20_000,
  });
  await shot(page, '24_확정요청_정직한_문구');
});

// ── 막 4 · 본사 ──────────────────────────────────────────────────────────────

test('막4 본사 — 승인 검토함과 자동 처리 권한', async ({ page }) => {
  await ownerSession(page);
  await page.goto('/notifications/approvals');
  await page.waitForLoadState('networkidle');
  await shot(page, '25_승인_검토함');

  await page.goto('/settings/policy');
  await page.waitForLoadState('networkidle');
  await shot(page, '26_자동처리_권한_기본');

  /*
    🔴 **이 자리가 같은 그림을 두 번 찍고 있었다** (실측 2026-08-25: 26·27 이 바이트까지
       동일 — sha256 이 같았다). 원래 코드는 침묵이 **세 겹**이었다:

           if (await feature.isVisible().catch(() => false)) {   // ① 없으면 건너뛴다
             await feature.selectOption(...).catch(() => undefined);  // ② 실패해도 조용
           }
           await shot(page, '27_…');                              // ③ 아무 일 없어도 찍는다

       세 겹 다 "안 일어났다" 를 "괜찮다" 로 바꾼다. 그래서 캡처는 늘 초록이고 시연
       문서만 같은 그림을 다른 설명으로 두 번 실었다(`[[red-gate-hides-defects]]`).

    🔒 그래서 **엄격하게** 고른다. 못 고르면 여기서 죽는 것이 맞다 — 문서의 그림이
       거짓말하는 것보다 스위트가 빨간 것이 낫다.
    🥇 그리고 **바뀌었는지를 확인한다.** `selectOption` 이 성공해도 화면이 그대로면
       그림은 여전히 같다 — 고른 것이 아니라 **보이는 것**을 단언한다.
  */
  const feature = page.getByLabel('기능', { exact: true });
  await expect(feature).toBeVisible();
  await feature.selectOption({ label: '체크리스트' });
  await expect(feature).toHaveValue('F02');
  await page.waitForLoadState('networkidle');
  await shot(page, '27_자동처리_권한_체크리스트');
});

test('예비 — 지원사업과 등록 진행', async ({ page }) => {
  await ownerSession(page);
  await selectStore(page, DEV_STORE_ID);
  await page.goto('/store/grants');
  await page.waitForLoadState('networkidle');
  await shot(page, '28_지원사업');

  await page.goto('/onboarding');
  await page.waitForLoadState('networkidle');
  await shot(page, '29_등록_진행');
});
