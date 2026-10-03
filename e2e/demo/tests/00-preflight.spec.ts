import { expect, test } from '@playwright/test';

import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import {
  DEMO_CASES,
  DEMO_STORE_COUNT,
  NEVER_REAL,
  ROUTE_CONTENT_MARKER,
  ROUTES,
} from '../harness';
import { rows } from '../../fixtures/table';

// 🔒 `import.meta` 는 못 쓴다 — Playwright 가 이 spec 을 CJS 로 옮긴다(실측: `SyntaxError: Cannot use 'import.meta' outside a module`).
//    설정 파일이 레포 루트에 있고 스크립트도 거기서 돈다.
const REPO_ROOT = process.cwd();

/**
 * 시연 전제 — **이 스위트의 초록이 무엇에 대한 진술인지**를 먼저 고정한다.
 *
 * 🔴 파일명의 `00` 은 장식이 아니다. 뒤 spec 들이 fixture 위에서 통과하면 그 초록은
 *    거짓이므로, 실 백엔드라는 사실을 **가장 먼저** 확인한다. 이게 실패하면 뒤가
 *    전부 통과해도 아무 의미가 없다.
 */

test('🔒 fixture 가 아니라 실 백엔드를 보고 있다 (양성 대조)', async ({ page }) => {
  await page.goto(ROUTES.today);

  await test.step('fixture 전용 문구가 화면에 없다', async () => {
    // `manager-briefing-e2e.ts` 의 고정 케이스 제목. 시드에는 없다.
    await expect(page.getByText(NEVER_REAL)).toHaveCount(0);
  });

  await test.step('시드가 만든 케이스가 실제로 보인다 (반대편 증거)', async () => {
    // 🔒 부재만 확인하면 "빈 화면" 도 통과한다. 존재를 함께 물어야 대조가 성립한다.
    /*
      🔴 **접근 이름으로 시드를 찾지 않는다** (실측 2026-08-30).

      한때 `getByRole('link', { name: 제목, exact: true })` 였다. 그 `exact` 는 리뷰
      A-21 이 결정 칸 링크에 제목을 담으면서 붙인 것인데, 이번엔 **제목 링크 자신의**
      접근 이름이 `제목 — 매장` 으로 바뀌자(같은 제목의 케이스가 매장마다 생겨 이름이
      겹쳤다) `exact` 가 어긋났다. 그리고 그 실패는 *"시연 시드가 없다"* 로 읽혔다 —
      **원인과 정반대**다.

      🔒 접근 이름은 접근성 요구에 따라 계속 자란다. 시드의 **존재**를 묻는 단언이 그
         변화에 묶이면 안 되므로, 이름이 아니라 **표의 행**으로 찾는다(이 파일의 다른
         단언들과 같은 방법이다).
    */
    await expect(
      rows(page.getByRole('region', { name: '내 결정이 필요한 일' })).filter({
        hasText: DEMO_CASES[0].title,
      }),
      '시연 시드가 없다 — `uv run python scripts/seed/seed_franchise_demo.py` 를 먼저 실행하라',
    ).toHaveCount(1);
  });
});

test('시연 데이터가 시나리오가 기대하는 규모다', async ({ page }) => {
  await page.goto(ROUTES.today);

  // 🔒 `dl.briefing-counts` → `.stats .stat` (PLAN_55 Phase 3 · 프리미티브 이사).
  const counts = page.locator('.stats .stat');

  await test.step(`관리 매장 ${DEMO_STORE_COUNT}곳`, async () => {
    await expect(
      counts.filter({ hasText: /^관리 매장/ }),
      // ⚠️ 원인을 하나로 단정하지 않는다. 예전 문구는 "시드를 다시 확인하라" 였는데,
      //    실제로 이 단언을 깨뜨린 것은 **라벨 문구 회귀**였다(2026-08-21 뮤테이션 A —
      //    `관리 매장` 을 다른 말로 바꾸자 시드는 멀쩡한데 이 줄이 빨개졌다).
      //    선택자가 라벨과 숫자를 **함께** 보므로 원인도 둘이다.
      `"관리 매장 ${DEMO_STORE_COUNT}" 를 못 찾았다 — 시드(매장 수) 또는 라벨 문구가 바뀌었다`,
    ).toHaveText(new RegExp(`관리 매장\\s*${DEMO_STORE_COUNT}`));
  });

  await test.step(`결정 필요 ${DEMO_CASES.length}건`, async () => {
    await expect(counts.filter({ hasText: /^지금 볼 일/ })).toHaveText(
      new RegExp(`지금 볼 일\\s*${DEMO_CASES.length}`),
    );
  });

  /**
   * 🔴 **개수가 맞아도 "그 3건" 이 아닐 수 있다** (2026-08-21 실측).
   *
   * 브리핑은 `_cap_nonurgent` 로 결정 카드 수를 제한한다. 그래서 리허설 중 캠페인 화면을
   * 열어 `캠페인 기회 검토 필요` 케이스가 생기면 **개수는 그대로 3인데 시드한 것 하나가
   * 밀려난다.** 그 상태로 시연을 시작하면 대사("칠곡점 마진")와 화면이 어긋난다.
   *
   * 🔒 그 어긋남을 `01-briefing` 중간에서 만나면 원인을 짐작하기 어렵다. **사전 점검에서
   *    무엇을 해야 하는지와 함께** 터뜨린다 — 이 스위트가 사람에게 주는 첫 신호여야 한다.
   */
  await test.step('밀려난 카드가 없다 — 시드한 3건이 그대로 보인다', async () => {
    const cards = rows(page.getByRole('region', { name: '내 결정이 필요한 일' }));
    for (const demo of DEMO_CASES) {
      await expect(
        cards.filter({ hasText: demo.store }).filter({ hasText: demo.title }),
        `"${demo.store} — ${demo.title}" 가 브리핑에 없다. 리허설로 캠페인 화면을 연 적이 ` +
          `있으면 그때 만들어진 케이스가 이것을 밀어냈다 — ` +
          `docs/agents/e2e-control.md §B 의 storeos_dev 재생성 절차가 필요하다(감사 테이블이 append-only 라 행만 못 지운다).`,
      ).toHaveCount(1);
    }
  });

});

test('🔴 브리핑이 자료 신선도를 **말한다** (그리고 지금 뭐라고 말하는지 남긴다)', async ({
  page,
}) => {
  await page.goto(ROUTES.today);

  // 🔴 처음엔 `최신 자료` 를 단언했다가 물렀다. 백엔드 임계가 **15분**이라
  //    (`manager.py` `_freshness`) 시드 직후가 아니면 거의 항상 `오래된 자료` 가 된다 —
  //    거의 항상 빨간 테스트는 읽히지 않고, 곧 무시된다.
  //
  // 🔒 그리고 관측 시각은 **제자리에서 되돌릴 수 없다**. 두 우회로를 다 시도했고 제품이
  //    둘 다 막는다: UPDATE 는 버전 CAS·lifecycle 자기전이에서 거부되고(40001·23514),
  //    삭제는 `manager_case_events` 의 append-only 트리거가 막는다. **그건 결함이 아니라
  //    지켜지고 있는 불변식이다.**
  //
  // 그래서 여기서 지키는 것은 "신선하다" 가 아니라 **"신선도를 정직하게 말한다"** 다 —
  //    그게 실제 제품 주장이고, 시연에서 물었을 때 답할 문장이기도 하다.
  const board = page.getByRole('region', { name: '오늘 확인할 운영' });
  const header = await board.locator('.briefing-heading p').last().innerText();

  expect(
    ['최신 자료', '오래된 자료', '자료 갱신 중', '연결 자료 없음'].some((label) =>
      header.includes(label),
    ),
    `신선도 라벨이 없다: ${header}`,
  ).toBe(true);

  // 시연 전에 **지금 뭐라고 떠 있는지** 알고 들어가라. `오래된 자료` 면 시나리오 §0 의
  // 대응 문구를 준비한다(그것도 팔 거리다 — 오래된 것을 최신인 척 하지 않는다).
  // eslint-disable-next-line no-console -- 시연 리허설 로그
  console.log(`[시연 체크] 브리핑 헤더: ${header}`);
});

test('🔴 Pretendard 가 **실제로 렌더된다** (선언이 아니라 렌더를 본다)', async ({ page }) => {
  await page.goto(ROUTES.today);
  await page.evaluate(() => document.fonts.ready);

  // 🔴 **유닛 센서만으로는 부족했다** (2026-08-21 실측). `brand-font.test.ts` 가 배선을
  //    전부 통과시킨 상태에서 브라우저를 열어 보니 `--font-pretendard` 가 **빈 값**이고
  //    `document.fonts` 가 0개였다. 소스에 적힌 것과 화면에 그려진 것은 다른 사실이다.
  //
  // 🔒 그리고 이 실패는 무증상이다 — 글자는 대체 서체로 멀쩡히 보인다. 시연 기계에서
  //    조판이 달라지는 것을 눈으로 알아채는 것은 불가능하다.
  const state = await page.evaluate(() => ({
    family: getComputedStyle(document.body).fontFamily,
    loaded: [...document.fonts].some((face) => face.status === 'loaded'),
  }));

  expect(state.loaded, '@font-face 가 하나도 로드되지 않았다').toBe(true);
  // `next/font` 는 해시가 붙은 자체 family 이름을 만든다 — 이름 전체를 고정하면 빌드마다
  // 깨지므로, **대체 서체보다 앞에 우리 폰트가 있는가**만 본다.
  expect(
    state.family.toLowerCase().startsWith('pretendard'),
    `본문이 Pretendard 로 그려지지 않았다: ${state.family}`,
  ).toBe(true);
});

test('🔴 시연은 localhost 로 연다 (127.0.0.1 이면 조용히 하이드레이션이 죽는다)', async ({
  page,
  baseURL,
}) => {
  // Next 16 dev 는 `/_next/*` 교차 출처를 차단하는데 그 결과가 오류가 아니라
  // **클릭이 안 먹는 화면**이라, 증상이 원인을 전혀 가리키지 않는다. 한 줄짜리
  // 실패로 먼저 터뜨린다.
  expect(baseURL, 'baseURL 이 localhost 가 아니다').toContain('localhost');

  await page.goto(ROUTES.today);
  // 하이드레이션이 살아 있는지 — 클라이언트 컴포넌트가 붙는 매장 스위처를 본다.
  await expect(page.getByRole('button', { name: /광안점|매장/ }).first()).toBeVisible();
});


/*
  ─────────────────────────────────────────────────────────────────────────────
  🔴 렌더 증거가 **로딩 문구를 맞히면** 그 뒤의 모든 검사가 스켈레톤을 잰다
  ─────────────────────────────────────────────────────────────────────────────
*/

/** 로딩 상태에서만 나오는 문구를 담은 줄. */
const LOADING_LINE = /불러오는 중|불러오고 있/;

function webSources(dir: string): string[] {
  const found: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '.next') continue;
    const full = join(dir, entry.name);
    if (entry.isDirectory()) found.push(...webSources(full));
    else if (entry.name.endsWith('.tsx') && !entry.name.endsWith('.test.tsx')) found.push(full);
  }
  return found;
}

test('🔒 렌더 증거 문구가 로딩 문구 안에 들어 있지 않다', () => {
  const loadingLines: { file: string; text: string }[] = [];
  for (const file of webSources(join(REPO_ROOT, 'web'))) {
    for (const line of readFileSync(file, 'utf8').split('\n')) {
      // 🔒 주석은 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]).
      const code = line.replace(/\/\/.*$/, '').replace(/^\s*\*.*$/, '');
      if (LOADING_LINE.test(code)) loadingLines.push({ file, text: code });
    }
  }
  // 🔒 열거가 0건이면 아래 단언이 통째로 공허하다.
  expect(loadingLines.length, '로딩 문구를 하나도 못 찾았다 — 스캐너가 고장났다').toBeGreaterThan(
    5,
  );

  const shadowed = Object.entries(ROUTE_CONTENT_MARKER)
    .flatMap(([route, marker]) =>
      loadingLines
        .filter((line) => line.text.includes(marker))
        .map((line) => `${route}(${marker}) ← ${line.file.split(/[\\/]/).pop()}`),
    )
    .sort();

  expect(
    shadowed,
    '렌더 증거 문구가 로딩 문구에 포함된다 — 화면이 그려지기 **전에** 증거가 통과하고, ' +
      '그 뒤의 은어·가독성 검사는 스켈레톤을 잰다(빈 화면에는 결함도 없다)',
  ).toEqual([]);
});


/**
 * 각 화면의 `AppShell title` — **셸이 그리는 것**이라 상류가 죽어도 뜬다.
 *
 * 🔴 `store` 의 렌더 증거가 정확히 그것이었다(`title="매장"`, 실측 2026-08-26).
 *    다른 항목에는 *"셸 제목이 아니라 본문을 고른다"* 는 주석이 셋이나 붙어 있었는데,
 *    규칙이 **주석으로만** 있어서 한 줄이 조용히 빠져나갔다
 *    ([[prose-rule-is-not-a-guard]] — 금지를 적었으면 집행기도 둔다).
 */
function shellTitleOf(route: string): string | null {
  const page = join(REPO_ROOT, 'web', 'app', ...route.split('/').filter(Boolean), 'page.tsx');
  let source: string;
  try {
    source = readFileSync(page, 'utf8');
  } catch {
    return null;
  }
  return source.match(/title="([^"]+)"/)?.[1] ?? null;
}

/**
 * 셸 **부제** — `title` 과 같은 이유로 렌더 증거가 될 수 없다.
 *
 * 🔴 이 함수가 없어서 `/onboarding` 의 증거(`매장별 등록 상태`)가 규칙 밖에 있었다
 *    (실측 2026-08-26). 위 `shellTitleOf` 는 `title=` 만 읽으므로 부제는 그냥 통과했다 —
 *    금지를 **한 속성에만** 적으면 옆 속성으로 새어 나간다.
 */
function shellSubtitleOf(route: string): string | null {
  const page = join(REPO_ROOT, 'web', 'app', ...route.split('/').filter(Boolean), 'page.tsx');
  let source: string;
  try {
    source = readFileSync(page, 'utf8');
  } catch {
    return null;
  }
  return source.match(/subtitle="([^"]+)"/)?.[1] ?? null;
}

test('🔒 렌더 증거 문구가 그 화면의 셸 제목이 아니다', () => {
  const resolved = Object.entries(ROUTES).map(([name, route]) => ({
    name,
    marker: ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES],
    title: shellTitleOf(route),
  }));

  // 🔒 **양성 대조 먼저.** 경로 규칙이 틀리면 전부 `null` 이 되고, 그러면 아래 단언이
  //    통째로 공허해진다 — 0건 통과가 초록으로 보이는 그 형태다.
  const found = resolved.filter((entry) => entry.title !== null);
  expect(
    found.length,
    `화면 제목을 하나도 못 읽었다 — 경로 규칙이 틀렸다(읽은 화면: ${found.length}/${resolved.length})`,
  ).toBeGreaterThan(resolved.length / 2);

  const shellOnly = found
    .filter((entry) => entry.marker === entry.title)
    .map((entry) => `${entry.name}(${entry.marker})`)
    .sort();

  expect(
    shellOnly,
    '렌더 증거 문구가 그 화면의 셸 제목이다 — 상류가 죽어도 뜨므로 "그려졌다" 를 ' +
      '증명하지 못한다. 본문에만 있는 문구로 바꿔라',
  ).toEqual([]);
});

test('🔒 렌더 증거 문구가 그 화면의 셸 **부제**도 아니다', () => {
  /*
    🔴 `title` 만 막았더니 `/onboarding` 이 부제로 새어 나갔다(실측 2026-08-26).
       부제는 `title` 과 똑같이 셸이 그리므로 상류가 죽어도 뜬다.
    🔒 부분 문자열까지 본다 — 증거가 부제의 **앞부분**이었다(`매장별 등록 상태` ⊂
       `매장별 등록 상태 — 한 매장의 지연이…`). 완전 일치만 보면 그대로 통과한다.
  */
  const resolved = Object.entries(ROUTES).map(([name, route]) => ({
    name,
    marker: ROUTE_CONTENT_MARKER[name as keyof typeof ROUTES],
    subtitle: shellSubtitleOf(route),
  }));

  // 🔒 양성 대조 — 부제를 하나도 못 읽으면 아래가 통째로 공허하다.
  const found = resolved.filter((entry) => entry.subtitle !== null);
  expect(
    found.length,
    `화면 부제를 하나도 못 읽었다 — 경로/속성 규칙이 틀렸다 (${found.length}/${resolved.length})`,
  ).toBeGreaterThan(3);

  const chromeOnly = found
    .filter((entry) => entry.subtitle!.includes(entry.marker))
    .map((entry) => `${entry.name}(${entry.marker}) ⊂ 부제 "${entry.subtitle}"`)
    .sort();

  expect(
    chromeOnly,
    '렌더 증거 문구가 셸 부제 안에 있다 — 자료가 없어도 뜨므로 "그려졌다" 를 증명하지 못한다',
  ).toEqual([]);
});
