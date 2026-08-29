import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { primaryNav } from '@/lib/nav';

/**
 * **하위 화면에는 상위로 돌아가는 길이 있다** (PLAN_59 Phase 6 · 리뷰 A-05).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * `← <상위 이름>` 이 하위 화면 **20장 중 11장**에만 있었다. `/settings` 한 허브 안에서만
 * 봐도 8개 항목 중 **4개만** 있고 4개는 없다 — 같은 깊이, 같은 진입 경로인데 다르다.
 * 가장 자주 밟는 `/cases/<id>` 에도 없었다.
 *
 * ## 🔒 왜 파일 목록에서 출발하나
 *
 * 손으로 적은 화면 목록은 **새 화면이 생겨도 아무 말을 안 한다** — 목록에 없는 화면은
 * 검사되지 않는다([[register-gaps-as-sensors]]). Next 에서 라우트의 정본은 파일
 * 시스템(`app/**\/page.tsx`)이므로 거기서 뽑는다. 화면을 하나 더하면 이 검사가 **그
 * 화면에 대해서도** 즉시 돌기 시작한다.
 *
 * ⚠️ **`←` 글자를 세지 않는다.** 그 화살표는 본문 산문에도 나올 수 있고, 반대로 되돌아가기
 *    링크가 다른 모양으로 바뀌면 조용히 빗나간다. 세는 것은 **`BackLink` 를 그리는가**다 —
 *    직접 그리거나, 그것을 대신 그려 주는 셸(`FeatureScreenShell`·`CaseDetailShell`)에
 *    본문을 맡기거나 둘 중 하나다.
 */

const ROOT = join(process.cwd(), '..');
const APP = join(ROOT, 'web', 'app');

/** 🔒 주석을 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]). */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

/** `app/**\/page.tsx` → 라우트 경로. 그룹 폴더(`(...)`)는 URL 에 안 나타난다. */
function routes(): { route: string; file: string }[] {
  const out: { route: string; file: string }[] = [];
  const walk = (dir: string, segments: string[]) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = join(dir, entry.name);
      if (entry.isDirectory()) {
        const isGroup = entry.name.startsWith('(') && entry.name.endsWith(')');
        walk(full, isGroup ? segments : [...segments, entry.name]);
      } else if (entry.name === 'page.tsx') {
        out.push({ route: `/${segments.join('/')}`, file: full });
      }
    }
  };
  walk(APP, []);
  return out;
}

/**
 * 되돌아가기 링크를 **대신 그려 주는** 셸들.
 *
 * 🔒 이름이 아니라 사실을 지킨다 — 아래 단언이 *"이 셸들은 실제로 `BackLink` 를 쓴다"*
 *    를 함께 잰다. 셸에서 링크가 빠지면 그 셸을 쓰는 화면 전부가 이 검사에서 빨개진다.
 */
const SHELLS = ['FeatureScreenShell', 'CaseDetailShell'] as const;

/**
 * 되돌아갈 상위가 **없는** 화면 = 레일이 직접 가리키는 **허브**들.
 *
 * 🔒 **손으로 적지 않는다.** 레일 목록(`primaryNav`)이 이미 무엇이 허브인지 안다 —
 *    따로 적으면 레일에 항목이 하나 늘 때 두 곳을 고쳐야 하고, 한 곳만 고치면 새 허브가
 *    *"되돌아가는 길이 없다"* 로 빨개진다([[sync-list-cannot-count-itself]]).
 */
const HUBS = new Set<string>(primaryNav.map((item) => item.href));

describe('되돌아가기 링크 (리뷰 A-05)', () => {
  const all = routes();
  /*
    🔒 **셸 안에 사는 화면만 대상이다.** `/login`·`/invite/<token>`·`/onboarding/intro`·
       `/consent-terms` 는 레일 없이 단독으로 서므로 돌아갈 허브가 없다. 그 사실을 손으로
       적은 면제 목록이 아니라 **`<AppShell` 을 그리는가**로 판별한다 — 목록은 새 화면에
       대해 아무 말을 못 하지만 이 조건은 한다.
  */
  const scanned = all
    .map((entry) => ({ ...entry, source: stripComments(readFileSync(entry.file, 'utf8')) }))
    .filter((entry) => entry.source.includes('<AppShell'));

  it('전제 — 라우트를 실제로 열거한다', () => {
    // 🔒 열거가 0건이면 아래 단언이 전부 공허하다([[register-gaps-as-sensors]]).
    expect(all.length).toBeGreaterThan(20);
    expect(all.map((entry) => entry.route)).toContain('/settings/billing');
    // 🔒 셸 안 화면이 하나도 안 걸리면 아래가 전부 공허하다.
    expect(scanned.length).toBeGreaterThan(15);
  });

  it('셸 둘은 실제로 BackLink 를 그린다 (양성 대조)', () => {
    for (const shell of SHELLS) {
      const source = stripComments(
        readFileSync(join(ROOT, 'web', 'components', `${shell}.tsx`), 'utf8'),
      );
      expect(source, `${shell} 이 BackLink 를 그리지 않는다`).toContain('<BackLink');
    }
  });

  it('허브가 아닌 화면은 전부 상위로 돌아갈 수 있다', () => {
    const missing: string[] = [];
    for (const { route, source } of scanned) {
      if (HUBS.has(route)) continue;
      const direct = source.includes('<BackLink');
      const viaShell = SHELLS.some((shell) => source.includes(`<${shell}`));
      if (!direct && !viaShell) missing.push(route);
    }
    expect(missing, `되돌아가는 길이 없는 화면: ${missing.join(', ')}`).toEqual([]);
  });

  it('🔒 검사 대상이 실제로 하위 화면들이다 (음성 대조)', () => {
    /*
      🔒 위 단언이 **아무것도 안 세면서 초록**일 수 있다 — 셸 검사가 전부를 걸러 내면
         `missing` 은 자동으로 `[]` 다. 그래서 대상 수를 함께 잰다.
      ⚠️ 셸 밖 화면(`/login`·`/onboarding/intro` 등)은 애초에 대상이 아니다.
         그것들이 대상에 섞이면 여기서 먼저 빨개진다.

      🔴 **`/[surface]` 는 2026-08-29 에 이쪽으로 넘어왔다** (PLAN_60 P6.2). 그전까지
         제품 셸의 마지막 예외였고 이 줄이 *"대상이 아니다"* 라고 적고 있었다. 이제
         `AppShell` 을 쓰므로 허브 아래 화면이고, 되돌아가는 길을 가져야 한다 — 위
         검사가 그것을 먼저 빨갛게 만들어 알려 줬다.
    */
    const subScreens = scanned.filter((entry) => !HUBS.has(entry.route)).map((e) => e.route);
    expect(subScreens.length).toBeGreaterThan(12);
    expect(subScreens).toContain('/settings/billing');
    expect(subScreens).toContain('/cases/[caseId]');
    expect(subScreens).toContain('/[surface]');
    expect(subScreens).not.toContain('/login');
  });
});
