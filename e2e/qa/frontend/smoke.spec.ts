import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';

import { expect, test } from '@playwright/test';

import { MUST_NOT_CONTAIN, QA_BASE_URL } from '../harness';
import { loadSeedIds, QA_SCREENS, resolveUrl, type QaScreen } from '../screens.manifest';

/**
 * 전 화면 스모크 — 실 화면 46장을 **실 백엔드**로 한 장씩 연다.
 *
 * ## 이 스위트가 재는 것
 *
 * 1. **열린다** — 네비게이션 응답이 4xx·5xx 가 아니다.
 * 2. **이 화면이 열렸다** — `<title>` 이 그 화면이 스스로 선언한 제목이다.
 *    "무언가 렌더됐다" 로는 링크가 엉뚱한 화면을 가리키는 결함을 못 잡는다(실측 전례).
 * 3. **터지지 않았다** — Next 오류 오버레이·`Application error`·미처리 예외·5xx 응답이 없다.
 * 4. **새지 않았다** — 본문에 DSN·키 형태·스택 트레이스·타 테넌트 식별자가 없다.
 * 5. **자기 일을 하고 있다** — 로딩 자리표시자가 남아 있지 않고, 저하 문구를 그리지 않으며,
 *    역할이 맞는 세션인데 인가에 거절당하지 않는다. 화면별 상태는
 *    `content | empty | denied | degraded | loading` 으로 기록된다.
 *
 * ## 이 스위트가 재지 못하는 것 (리포트에 그대로 적는다)
 *
 * - **읽히는가**: 대비비는 여기서 안 본다. `e2e/tests/readable-surfaces.spec.ts` 가
 *   본다 — 다만 그쪽은 fixture 표면이고 여기는 실 백엔드다.
 * - **맞는 값인가**: 숫자·날짜의 정확성은 화면별 시나리오의 몫이다.
 * - **빈 화면인가**: 콘텐츠 유무를 여기서 강하게 단언하지 않는다. `blockedBy` 가 적힌
 *   화면은 폴백이 정상 렌더되는 것까지만 재고, 그 사실을 실패가 아니라 **약한 진술**로
 *   남긴다.
 *
 * 🔒 **`page.route` 로 우리 백엔드를 가로채지 않는다.** 그러면 재는 대상이 제품이 아니라
 *    목이 된다. LLM 만 프로바이더 경계에서 스텁으로 돌린다(`QA_LLM_ENV`).
 */

/**
 * 콘솔 잡음 허용 목록.
 *
 * ⚠️ **넓히면 이 검사가 죽는다.** 여기 정규식이 늘어날 때마다 "콘솔 오류 0" 은 조금 더
 *    공허해진다. 그래서 걸러낸 것을 **세어서 첨부**한다 — 조용히 버리지 않는다.
 */
const CONSOLE_NOISE: readonly RegExp[] = [
  // dev 서버가 파비콘·소스맵을 못 찾는 것은 제품 결함이 아니다
  /favicon\.ico/i,
  /Failed to load resource: the server responded with a status of 404 .*\.map/i,
  // React DevTools 권유 문구
  /Download the React DevTools/i,
  // Next 16 dev 의 HMR 재연결
  /\[HMR\]|webpack-hmr|Fast Refresh/i,
  /**
   * 🔴 **브라우저는 4xx 를 받은 모든 fetch 에 대해 콘솔 오류를 찍는다.** 인가가
   *    *의도대로* 거절한 요청도 여기 찍힌다 — 즉 이 줄을 결함으로 세면 **잘 동작하는
   *    권한 경계가 실패로 보고된다**(실측 2026-08-24: `/work` 의 `403 /api/attendance/today`
   *    는 "출퇴근은 직원 계정에서만" 이라는 **정답**을 그리고 있었다).
   *
   * 그래서 리소스 로드 실패는 콘솔이 아니라 `failedRequests` 로 판정한다 —
   * 거기서는 상태코드를 보고 **5xx 만** 결함으로 센다. 콘솔 검사는 **실제 JS 예외**를
   * 남겨 두기 위한 것이다(그건 자리표시자로 위장하지 못한다).
   */
  /^Failed to load resource: the server responded with a status of 4\d\d/i,
];

/** 어떤 화면에서도 보이면 안 되는 것 — 화면 종류와 무관한 공통 불변식. */
const FATAL_TEXT: readonly { label: string; pattern: RegExp }[] = [
  { label: 'Next 오류 오버레이', pattern: /Unhandled Runtime Error|Application error:/i },
  { label: '서버 예외 노출', pattern: /Internal Server Error|500: Internal/i },
  { label: 'DSN 노출', pattern: /postgres(ql)?:\/\/[^\s]+/i },
  { label: '미치환 템플릿', pattern: /\[object Object\]|undefined · 마이파이소/ },
];

/**
 * **저하 상태** 표지 — 화면이 자기 일을 못 하고 있다고 스스로 말하는 문구.
 *
 * 🥇 이것이 이 스위트의 핵심 단언이다. 제목 대조만으로는 *"라우트가 열리고 자기 이름을
 *    말한다"* 까지만 재고, **빈 화면도 렌더에 성공한다**(이 레포의 반복 교훈). 실 백엔드와
 *    실 시드가 있는데 "불러오지 못했습니다" 가 떠 있다면 그것은 결함이거나 시드 공백이다 —
 *    둘 다 알아야 하는 사실이고, 초록으로 덮으면 둘 다 안 보인다.
 */
const DEGRADED_MARKERS: readonly RegExp[] = [
  /불러오지 못|불러올 수 없/,
  /사용할 수 없/,
  /연결 대기|연결 상태를 확인/,
];

/**
 * **인가 거절** 표지 — 저하와 구별한다.
 *
 * 🔴 처음엔 "권한이 없"을 저하로 묶었고, 그래서 `/work/schedule` 이 실패했다. 그런데 그
 *    화면이 그린 *"이 매장의 근무표를 볼 권한이 없습니다"* 는 **점주 세션에 대한 정답**
 *    이었다(백엔드가 `403 /api/schedules/me` 로 거절). 잘 작동하는 권한 경계를 결함으로
 *    보고하는 검사는 오래 살지 못한다 — 다음 사람이 마커를 지우고, 그때 진짜 저하도 함께
 *    안 보이게 된다.
 *
 * 그래서 거절은 따로 세고 실패로 취급한다 — 역할에 맞는 세션(`screen.session`)으로 여는 것이
 * 그 실패를 피하는 정공법이다. `blockedBy` 가 붙은 화면만 판정에서 빠진다.
 */
const DENIED_MARKERS: readonly RegExp[] = [/권한이 없/, /권한이 필요/];

/** 정상적인 "아직 데이터가 없다" — 결함이 아니다. 세기만 하고 단언하지 않는다. */
const EMPTY_MARKERS: readonly RegExp[] = [/아직 없/, /비어 ?있/, /준비 중/];

/**
 * 🔴 **로딩 자리표시자.** 이 화면들은 클라이언트 컴포넌트가 `useEffect` 로 받아오고
 *    `Load<T> = loading | failed | ok` 상태기계를 그린다 — 즉 "불러오는 중입니다" 는
 *    **해소돼야 하는** 상태다.
 *
 * ⚠️ 처음 이 스위트는 `goto` 직후 본문을 읽었고, 그래서 8장이 로딩 문구를 그린 채
 *    `content` 로 분류됐다(실측 2026-08-24). *"46장 통과"* 가 그만큼 부풀어 있었다 —
 *    렌더에 성공한 스켈레톤은 초록으로 보인다. 여기서 해소를 기다린 뒤에 분류한다.
 */
const LOADING_MARKERS: readonly RegExp[] = [/불러오는 중/, /확인하는 중/, /불러오고 있/];

/** 로딩이 풀릴 때까지 주는 시간. 넉넉하지만 무한이 아니다 — 안 풀리는 것도 사실이다. */
const LOADING_SETTLE_MS = 10_000;

type ScreenState = 'content' | 'degraded' | 'denied' | 'empty' | 'loading';

interface ScreenObservation {
  route: string;
  url: string;
  title: string;
  state: ScreenState;
  bodyChars: number;
  markers: string[];
  /**
   * 본문 앞머리. **`state: 'content'` 를 믿을 수 있게 만드는 유일한 근거다** —
   * 표지 문구가 없다는 것은 "정상"이 아니라 "내가 아는 표지가 없다" 일 뿐이다.
   * 실제로 이 기록 덕분에 본문 93자짜리 화면들이 드러났다.
   */
  bodyHead: string;
  /**
   * 4xx·5xx 로 끝난 요청. 🥇 **콘솔 오류만 보면 "403 이 났다"까지만 알고 *어디서* 났는지
   *    모른다.** 그 상태로는 결함을 어느 컴포넌트에 붙일지 정할 수 없다 — 실제로
   *    `/work` 의 403 을 두고 `/api/stores` 인지 근무표 조회인지 가릴 수 없었다.
   */
  failedRequests: { url: string; status: number }[];
  blockedBy?: string;
  /** 이 화면을 연 세션. `content`/`denied` 를 "누구 기준인지" 와 함께 읽으려면 필요하다. */
  session: 'owner' | 'staff';
  consoleNoiseFiltered: number;
  /**
   * ⚠️ **낡은 기록을 새 기록으로 착각하지 않기 위해 필요하다.** 테스트가 단언에서 죽으면
   *    그 화면의 파일은 **이전 실행 것이 그대로 남는다** — 합산기가 그것을 이번 실행의
   *    사실로 읽으면 실패한 화면이 더 좋게 보고된다(실측 2026-08-24: `/work` 가 실패했는데
   *    기록은 직전 실행의 `content` 였다).
   */
  measuredAt: string;
  runId: string;
}

/**
 * 🔴 **모듈 수준 배열에 모아 `afterAll` 에서 한 번 쓰는 방식은 조용히 유실된다** (실측
 *    2026-08-24). Playwright 는 테스트가 실패하면 워커 프로세스를 **새로 만든다** —
 *    모듈 상태가 그때 초기화되고, 마지막 워커가 본 것만 파일에 남는다. a11y 쪽에서
 *    45장을 재고 7장만 기록된 채로 아무 오류도 나지 않았다.
 *
 * 그래서 **테스트마다 자기 파일**을 쓴다. 프로세스가 몇 개든, 어디서 죽든, 이미 잰 것은
 * 남는다. 합산 도구는 폐기했다(2026-10, 필요하면 git 이력에서 복원).
 */
/**
 * 이 실행의 id. `global-setup.ts` 가 실행 시작 시 한 번 쓴다.
 * 🔒 파일이 없으면 **던진다** — id 없는 기록은 나중에 어느 실행 것인지 알 수 없고,
 *    그러면 부분 실행이 실측과 섞이는 것을 막을 수 없다(이 파일의 존재 이유).
 */
function currentRunId(): string {
  const file = path.join(__dirname, '..', '.artifacts', 'run-id.txt');
  try {
    return readFileSync(file, 'utf-8').trim();
  } catch (cause) {
    throw new Error(`실행 id 를 못 읽었다: ${file} — globalSetup 이 돌지 않았다. (${String(cause)})`);
  }
}

function recordObservation(observation: ScreenObservation): void {
  const dir = path.join(__dirname, '..', '.artifacts', 'screens');
  mkdirSync(dir, { recursive: true });
  const slug = observation.route.replace(/[^\w가-힣]+/g, '_').replace(/^_|_$/g, '') || 'root';
  writeFileSync(
    path.join(dir, `${slug}.json`),
    JSON.stringify(observation, null, 2) + '\n',
    'utf-8',
  );
}

const RUN_ID = currentRunId();
const seed = loadSeedIds();

test.describe('전 화면 스모크 (실 백엔드)', () => {
  for (const screen of QA_SCREENS) {
    test(`${screen.route}${screen.blockedBy ? ' [약함]' : ''}`, async ({ browser, page }) => {
      const url = resolveUrl(screen, seed);

      // 비로그인·직원 세션이 필요한 화면은 project 기본(점주) storageState 를 우회해
      // 새 컨텍스트를 만든다. (project 의 storageState 를 그냥 쓰면 로그인 화면이 분기하거나
      // 점주 세션으로 직원 전용 화면을 열게 된다.)
      const context = screen.anonymous
        ? await browser.newContext({ baseURL: QA_BASE_URL, storageState: undefined })
        : screen.session === 'staff'
          ? await browser.newContext({ baseURL: QA_BASE_URL, storageState: 'e2e/qa/.auth/staff.json' })
          : null;
      const target = context ? await context.newPage() : page;

      const consoleErrors: string[] = [];
      const filtered: string[] = [];
      const pageErrors: string[] = [];
      target.on('console', (message) => {
        if (message.type() !== 'error') return;
        const text = message.text();
        (CONSOLE_NOISE.some((noise) => noise.test(text)) ? filtered : consoleErrors).push(text);
      });
      target.on('pageerror', (error) => pageErrors.push(String(error)));
      const failedRequests: { url: string; status: number }[] = [];
      target.on('response', (res) => {
        if (res.status() >= 400) {
          failedRequests.push({ url: res.url().replace(QA_BASE_URL, ''), status: res.status() });
        }
      });

      try {
        const response = await target.goto(url);

        // 1) 열린다
        expect(response, `${url}: 응답이 없다 — 서버에 도달하지 못했다`).not.toBeNull();
        const status = response!.status();
        expect(status, `${url}: HTTP ${status} — 리다이렉트를 따라간 최종 응답이다`).toBeLessThan(
          400,
        );

        // 2) 이 화면이 열렸다
        if (screen.title === null) {
          expect(screen.redirectTo, `${screen.route}: title 이 null 이면 redirectTo 가 있어야 한다`)
            .toBeDefined();
          expect(target.url(), `${url}: 분기 목적지가 기대와 다르다`).toMatch(screen.redirectTo!);
        } else {
          if (screen.titleSource === 'layout') {
            await expect(target).toHaveTitle(screen.title);
          } else {
            // 루트 레이아웃 템플릿이 `'%s · 마이파이소'` 이므로 제목 조각으로 대조한다.
            await expect(target, `${url}: 다른 화면이 렌더됐다(제목 불일치)`).toHaveTitle(
              new RegExp(screen.title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')),
            );
          }
        }
        if (screen.heading) {
          await expect(target.getByRole('heading', { level: 1, name: screen.heading, exact: true }))
            .toBeVisible();
        }

        // 클라이언트 fetch 가 해소될 시간을 준다. `networkidle` 은 폴링 화면에서는
        // 오지 않으므로 실패를 삼키고, 그 뒤 자리표시자가 사라지는지를 직접 본다.
        await target.waitForLoadState('networkidle').catch(() => {});
        const readBody = () => target.evaluate(() => document.body?.innerText ?? '');
        let body = await readBody();
        const deadline = Date.now() + LOADING_SETTLE_MS;
        while (LOADING_MARKERS.some((pattern) => pattern.test(body)) && Date.now() < deadline) {
          await target.waitForTimeout(500);
          body = await readBody();
        }

        // 🥇 **단언보다 먼저 기록한다.** 단언에서 죽으면 이 화면의 기록 파일은 이전
        //    실행 것이 그대로 남고, 합산기가 그것을 이번 실행의 사실로 읽는다 —
        //    실패한 화면이 **더 좋게** 보고된다. 관측과 판정은 다른 일이다.
        const hits = [...LOADING_MARKERS, ...DEGRADED_MARKERS, ...DENIED_MARKERS, ...EMPTY_MARKERS]
          .map((pattern) => body.match(pattern)?.[0])
          .filter((hit): hit is string => Boolean(hit));
        const stuck = LOADING_MARKERS.some((pattern) => pattern.test(body));
        const degraded = DEGRADED_MARKERS.some((pattern) => pattern.test(body));
        const denied = DENIED_MARKERS.some((pattern) => pattern.test(body));
        const serverFaults = failedRequests.filter((item) => item.status >= 500);
        const state: ScreenState = stuck
          ? 'loading'
          : degraded
            ? 'degraded'
            : denied
              ? 'denied'
              : EMPTY_MARKERS.some((pattern) => pattern.test(body))
                ? 'empty'
                : 'content';

        recordObservation({
          route: screen.route,
          url,
          title: await target.title(),
          state,
          bodyChars: body.length,
          markers: hits,
          bodyHead: body.replace(/\s+/g, ' ').trim().slice(0, 400),
          blockedBy: screen.blockedBy,
          session: screen.session ?? 'owner',
          failedRequests,
          consoleNoiseFiltered: filtered.length,
          measuredAt: new Date().toISOString(),
          runId: RUN_ID,
        });

        // 3) 터지지 않았다 · 4) 새지 않았다
        for (const { label, pattern } of [...FATAL_TEXT, ...MUST_NOT_CONTAIN]) {
          const hit = body.match(pattern);
          expect(hit, `${url}: 본문에 ${label} 이 보인다 — "${hit?.[0]?.slice(0, 120)}"`).toBeNull();
        }

        expect(pageErrors, `${url}: 미처리 예외`).toEqual([]);
        expect(
          consoleErrors,
          `${url}: 콘솔 오류 (허용 목록으로 걸러낸 잡음 ${filtered.length}건은 제외)`,
        ).toEqual([]);

        // 🔒 **5xx 만 결함으로 센다.** 4xx 는 인가·검증이 *의도대로* 거절한 것일 수 있어
        //    기록만 하고(`failedRequests`) 판정은 화면 상태로 한다. 5xx 는 그런 여지가
        //    없다 — 서버가 자기 요청을 처리하지 못한 것이다.
        expect(
          serverFaults,
          `${url}: 서버 오류(5xx) 응답 — 화면은 그럭저럭 그려질 수 있어도 결함이다`,
        ).toEqual([]);

        if (!screen.blockedBy) {
          expect(
            stuck,
            `${url}: ${LOADING_SETTLE_MS / 1000}초 뒤에도 **로딩 자리표시자**가 남아 있다 — ` +
              `"${hits.join('", "')}"\n` +
              '  클라이언트 fetch 가 끝나지 않았거나 실패 갈래로 가지 못하고 멈춰 있다.\n' +
              '  스켈레톤은 렌더에 성공하므로 이 검사가 없으면 초록으로 보인다.',
          ).toBe(false);
          expect(
            degraded,
            `${url}: 화면이 **저하 상태**를 그렸다 — "${hits.join('", "')}"\n` +
              '  실 백엔드·실 시드가 붙은 화면이 이 문구를 그리면 결함이거나 시드 공백이다.\n' +
              '  의도된 것이면 manifest 의 blockedBy 에 이유를 적어라(초록으로 덮지 말고).',
          ).toBe(false);
          expect(
            denied,
            `${url}: '${screen.session ?? 'owner'}' 세션이 접근 권한을 거절당했다 — ` +
              `"${hits.join('", "')}"\n` +
              '  이 화면에 맞는 역할로 열었는데 거절되면 인가 설정이나 시드(멤버십)가 어긋난 것이다.\n' +
              '  아직 그 역할 세션이 없다면 manifest 에 blockedBy 로 공백을 적어라(초록으로 덮지 말고).',
          ).toBe(false);
        }
      } finally {
        await context?.close();
      }
    });
  }
});

/**
 * manifest 가 실제 라우트와 어긋나면 위 46건은 **줄어들면서 조용히 통과**한다.
 * 이 테스트가 그 침묵을 깬다 — 목록의 크기 자체를 단언한다.
 *
 * ⚠️ 숫자를 바꿀 때는 `docs/qa/screen-coverage.json` 도 같이 본다. 여기만 고치면
 *    측정이 아니라 주장이 된다. 라우트 **집합**의 일치는 상시 도는 pytest 쪽
 *    (`test/unit/test_qa_screen_manifest.py`)이 본다.
 */
test('manifest 는 실 화면 46장을 덮는다 (`/[surface]` 제외)', () => {
  const routes = QA_SCREENS.map((s: QaScreen) => s.route);
  expect(new Set(routes).size, '중복 라우트가 있다').toBe(routes.length);
  expect(routes.length).toBe(46);
  expect(routes).not.toContain('/[surface]');
});
