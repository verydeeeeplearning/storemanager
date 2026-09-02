import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';

import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

import { QA_BASE_URL } from '../harness';
import { loadSeedIds, QA_SCREENS, resolveUrl } from '../screens.manifest';

/**
 * 접근성 — 실 화면 46장을 axe-core 로 잰다.
 *
 * ## 왜 axe 인가 (그리고 axe 로 못 잡는 것)
 *
 * 이 레포에는 근태 화면 면책 문구가 **대비비 1.34:1** 이었는데 타입체크·유닛 911·E2E 89 가
 * 전부 초록이던 실측이 있다(`AGENTS.md`). `toBeVisible()` 은 대비를 보지 않는다.
 * axe 의 `color-contrast` 규칙이 그 층을 덮는다.
 *
 * ⚠️ **axe 는 렌더된 DOM 만 본다.** 실행 가능한 마크업(`<script>` 이스케이프 실패),
 *    잘린 레이아웃(뷰포트 밖으로 밀린 요소), 한국어 문구의 정확성은 못 잡는다 —
 *    그 셋은 각각 `EXECUTABLE_MARKUP` 검사, 뷰포트 대조, 문구 센서의 몫이다.
 *
 * ## 단언 기준
 *
 * `critical` · `serious` 는 **0** 이어야 한다. `moderate` · `minor` 는 세어서 파일로
 * 남긴다 — 지금 그것까지 게이트로 걸면 첫날부터 전부 빨개져 게이트가 죽는다.
 *
 * 🔒 **임계치를 초록이 나오도록 조정하지 않는다.** 빨간 것은 빨간 대로 리포트에
 *    결함으로 올린다. 임계치를 대상에 맞추면 그 순간부터 이 스위트는 아무 말도 하지 않는다.
 */

const RUN_ID = currentRunId();
const seed = loadSeedIds();

interface AxeFinding {
  route: string;
  ruleId: string;
  impact: string;
  nodes: number;
  help: string;
  sample: string;
  /**
   * 🥇 **위반의 근거를 같이 남긴다.** "color-contrast 위반 9곳" 만으로는 고칠 수 없고,
   *    무엇보다 *정말 위반인지* 확인할 수 없다. axe 는 각 노드에 판정 근거를
   *    (대비비·전경색·배경색·요구치) 담아 주는데 그것을 버리면 리포트가 "도구가 그렇다고
   *    했다" 가 된다. 선택자까지 있어야 소스에서 찾을 수 있다.
   */
  evidence: { selector: string; reason: string }[];
}

/**
 * 이 실행의 id. `global-setup.ts` 가 실행 시작 시 한 번 쓴다.
 * 🔒 파일이 없으면 **던진다** — id 없는 기록은 나중에 어느 실행 것인지 알 수 없고,
 *    그러면 부분 실행이 실측과 섞이는 것을 막을 수 없다(그 배선의 존재 이유).
 */
function currentRunId(): string {
  const file = path.join(__dirname, '..', '.artifacts', 'run-id.txt');
  try {
    return readFileSync(file, 'utf-8').trim();
  } catch (cause) {
    throw new Error(`실행 id 를 못 읽었다: ${file} — globalSetup 이 돌지 않았다. (${String(cause)})`);
  }
}

/**
 * 🔴 화면 하나를 재면 **바로 자기 파일에 쓴다.** 모듈 배열 + `afterAll` 로 모으면
 *    실패 때 워커가 재시작하면서 앞서 잰 것이 통째로 사라진다 — 그 방식으로 45장 중
 *    7장만 남은 것을 실측했다(2026-08-24). 합산은 `scripts/e2e/qa_collect_artifacts.py`.
 */
function recordAxe(route: string, counts: Record<string, number>, items: AxeFinding[]): void {
  const dir = path.join(__dirname, '..', '.artifacts', 'a11y');
  mkdirSync(dir, { recursive: true });
  const slug = route.replace(/[^\w가-힣]+/g, '_').replace(/^_|_$/g, '') || 'root';
  writeFileSync(
    path.join(dir, `${slug}.json`),
    JSON.stringify(
      { route, counts, findings: items, measuredAt: new Date().toISOString(), runId: RUN_ID },
      null,
      2,
    ) + '\n',
    'utf-8',
  );
}

test.describe('접근성 (axe-core · WCAG 2 A/AA)', () => {
  for (const screen of QA_SCREENS) {
    // 리다이렉트 화면은 도착지에서 이미 검사된다 — 같은 DOM 을 두 번 재지 않는다.
    if (screen.title === null) continue;

    test(`${screen.route}`, async ({ browser, page }) => {
      const url = resolveUrl(screen, seed);
      const context = screen.anonymous
        ? await browser.newContext({ baseURL: QA_BASE_URL, storageState: undefined })
        : screen.session === 'staff'
          ? await browser.newContext({ baseURL: QA_BASE_URL, storageState: 'e2e/qa/.auth/staff.json' })
          : null;
      const target = context ? await context.newPage() : page;

      try {
        await target.goto(url);
        // 서버 컴포넌트가 데이터를 채운 뒤를 잰다. `load` 만으로는 스켈레톤을 재기 쉽다.
        await target.waitForLoadState('networkidle').catch(() => {
          /* networkidle 은 폴링 화면에서 오지 않을 수 있다 — 그때는 현재 DOM 을 잰다 */
        });

        const result = await new AxeBuilder({ page: target })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
          .analyze();

        const counts: Record<string, number> = {};
        const items: AxeFinding[] = [];
        for (const violation of result.violations) {
          const impact = violation.impact ?? 'unknown';
          counts[impact] = (counts[impact] ?? 0) + violation.nodes.length;
          items.push({
            route: screen.route,
            ruleId: violation.id,
            impact,
            nodes: violation.nodes.length,
            help: violation.help,
            sample: violation.nodes[0]?.html?.slice(0, 160) ?? '',
            evidence: violation.nodes.slice(0, 12).map((node) => ({
              selector: (Array.isArray(node.target) ? node.target : [node.target])
                .map((part) => String(part))
                .join(' '),
              // `failureSummary` 에 대비비·색상·요구치가 문장으로 들어 있다.
              reason: (node.failureSummary ?? '').replace(/\s+/g, ' ').trim().slice(0, 300),
            })),
          });
        }
        recordAxe(screen.route, counts, items);

        const blocking = result.violations.filter(
          (violation) => violation.impact === 'critical' || violation.impact === 'serious',
        );
        expect(
          blocking.map((violation) => `${violation.impact}:${violation.id}(${violation.nodes.length}곳)`),
          `${url}: critical·serious 접근성 위반`,
        ).toEqual([]);
      } finally {
        await context?.close();
      }
    });
  }
});
