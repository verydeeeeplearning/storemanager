import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { basename, join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { entryDestination } from './entry-routing';
import { primaryNav } from './nav';
import { surfaceRender } from './surface-render';
import { surfaces, type SurfaceKey } from './surfaces';

/**
 * 정적 표면이 **지어낸 수치를 실측처럼** 보여주지 않는지 고정한다 (2026-08-16 진단).
 *
 * 무엇이 있었나: `tax` 는 파킹 적립 `₩1,240,000`, `ops` 는 성공률 `98.6%` · p95 `1.8s` ·
 * 오늘 비용 `₩18,420`, `reports` 는 주간 활성 `86%` 와 **"청춘로 커피 · 사진 체크 누락 -37%"**
 * 를 보여주고 있었다. 셋 다 백엔드 read model 이 없는 순수 하드코딩인데, 화면에서는 live
 * 표면과 **똑같은 지표 카드**로 렌더된다 — "샘플"·"데모" 표시가 코드 어디에도 없었다.
 *
 * 왜 위험한가:
 * - 점주는 `₩1,240,000` 을 자기 적립금으로 읽는다. 숫자가 그럴듯할수록 더 그렇다.
 * - `청춘로 커피` 는 `AGENTS.md` 가 **실제 파일럿 현장**으로 적어 둔 업체다. 실존 업체에
 *   지어낸 개선률을 붙이면 그건 목업이 아니라 **허위 실적**이 된다.
 *
 * 레포는 이미 옳은 원칙을 안다 — `SurfaceClient.tsx` 에 *"🔒 실패를 정적 mockup 으로 덮지
 * 않는다"* 가 적혀 있다. 이 셋이 그 원칙을 빠져나가 있었을 뿐이다.
 */

/**
 * 🔒 2026-10-07 (PLAN_70 Phase 2 GS): 정적 표면 셋(`tax`·`reports`·`agent-ops`)을 레지스트리에서
 *    걷어냈다. 여기 있던 *"지표에 숫자가 없다"* 검사(`STATIC_ONLY`)는 그 셋만 대상이었으므로
 *    함께 지웠다. 아래 검사는 남은 레지스트리 전체를 본다.
 */
describe('정적 표면은 지어낸 실적을 붙이지 않는다', () => {
  it('실존 파일럿 매장 이름에 지어낸 실적을 붙이지 않는다', () => {
    // 🔒 이름을 쓰지 말라는 게 아니라, **정적 정의 안에서** 성과와 묶지 말라는 것이다.
    const serialized = JSON.stringify(surfaces);
    expect(serialized).not.toContain('청춘로');
  });
});

/**
 * 레지스트리에서 **걷어낸** 구 표면 키 (PLAN_70 Phase 2 GS, 2026-10-07).
 *
 * 🔴 키를 지우면 아래 *"새 셸은 구 표면으로 새지 않는다"* 센서가 **그 키를 더는 모른다**
 *    (`Object.keys(surfaces)` 를 순회하므로). 새 셸 어딘가에 `/approvals` 링크가 남아 있어도
 *    센서는 초록이고, 사용자는 404 를 만난다 — 리팩터가 센서를 실명시키는 전형이다
 *    (`[[refactor-blinds-the-sensor]]`). 그래서 걷어낸 키를 여기 적어 두고, 누수 검사가 현재 키와
 *    **이 목록을 함께** 본다.
 *
 * 🔒 걷어낸 키는 레지스트리로 되돌아오지 않는다(아래 첫 시험). 되돌릴 이유가 생기면 이 목록과
 *    롤백 표(`PLAN_60` P6, `PLAN_49` 섀도잉 절)를 함께 고친다.
 */
const REMOVED_SURFACE_KEYS = [
  // GS-1 — SurfaceClient 계열
  'consent', 'staff', 'approvals', 'store-onboarding', 'inquiries', 'tax', 'reports', 'agent-ops',
  // GS-2 — IncidentOwnerSurface 계열
  'incidents',
  // GS-3 — LiveFeatureSurface 6개 키와 DelegationPolicySurface 키(`policies`).
  //        컴포넌트 `DelegationPolicySurface` 는 새 셸 `/settings/policy` 가 계속 쓴다 — 지운 것은 키뿐이다.
  'schedule', 'margin', 'grants', 'orders', 'reviews', 'campaigns', 'policies',
  // p8e2(2026-10-11, 사용자 결정) - `/today` 와 `/manager` 가 같은 브리핑을 보여 주므로 `owner` 키를 걷어냈다.
  //        `hq` 는 별도 제품 화면이 없어 유지한다.
  'owner',
] as const;

describe('걷어낸 구 표면 키', () => {
  it('🔒 레지스트리로 되돌아오지 않는다', () => {
    const back = REMOVED_SURFACE_KEYS.filter((key) => Object.hasOwn(surfaces, key));
    expect(back, '걷어낸 구 표면 키가 레지스트리에 있다 — 지운 렌더러와 BFF 가 없다').toEqual([]);
  });

  it('공허한 통과 방지 — 남은 키는 실제로 읽힌다', () => {
    // 목록이 한쪽으로만 비어도 위 검사는 초록이다. 남아야 할 키로 대조한다.
    expect(Object.keys(surfaces)).toContain('labor');
    expect(Object.keys(surfaces)).toContain('hq');
  });

  it('🔒 남은 키는 정확히 일곱이다 — 라이브 여섯과 브리핑 하나', () => {
    // 목록으로 못박는 이유: 키를 하나 더하면 [surface] 가 렌더러를 정하고(`surface-render.ts`),
    // 허브 탭과 e2e 목록과 이 파일의 누수 검사가 함께 움직여야 하기 때문이다.
    expect(Object.keys(surfaces).sort()).toEqual(
      ['forecast', 'franchise', 'hq', 'labor', 'location', 'monitoring', 'social'],
    );
  });
});

/**
 * 🔒 레지스트리의 모든 키에는 `[surface]` 가 그릴 **렌더러**가 있다.
 *
 * 🔴 예전에는 `[surface]/page.tsx` 의 마지막 분기가 `SurfaceClient` 였고, 어느 분기에도 안 걸린
 *    키는 거기로 떨어졌다. 그래서 *"키는 있는데 그릴 곳이 없다"* 가 **존재할 수 없었다.** 그 폴백을
 *    걷어내면 새 실패 모양이 생긴다 — 키를 더하고 렌더러를 안 달면 `404` 가 나고, 빌드·타입체크·
 *    렌더 시험은 모두 초록이다. 이 시험이 그 자리를 지킨다.
 */
describe('모든 표면 키에는 렌더러가 있다', () => {
  it('🔒 렌더러가 없는 키가 없다', () => {
    const orphans = Object.keys(surfaces).filter((key) => surfaceRender(key as SurfaceKey) === null);
    expect(orphans, '레지스트리에는 있는데 [surface] 가 그리지 못하는 키').toEqual([]);
  });

  it('공허한 통과 방지 — 렌더러 선택이 실제로 갈린다', () => {
    expect(surfaceRender('hq')).toEqual({ kind: 'manager' });
    // 걷어낸 `owner` 키는 렌더러도 없다. 키가 되살아나도 빈 화면이 아니라 404 로 떨어진다.
    expect(surfaceRender('owner' as SurfaceKey)).toBeNull();
    expect(surfaceRender('labor')).toEqual({ kind: 'live', surface: 'labor' });
    expect(surfaceRender('no-such-surface' as SurfaceKey)).toBeNull();
  });
});

/**
 * 🔒 정적 라우트가 `[surface]` 표면을 **가리지 않는지** 고정한다.
 *
 * 무엇이 있었나(2026-08-16): PLAN_49 가 `app/ops/page.tsx` 와 `app/onboarding/page.tsx` 를
 * 새로 만들었는데, `surfaces` 에는 이미 `ops`(AgentOps 제어면)와 `onboarding`(연결 요청
 * 폼)이 있었다. Next 는 정적 라우트를 동적 `[surface]` 보다 우선하므로 **기존 두 표면이
 * 조용히 도달 불가**가 됐다. 빌드도 타입체크도 통과했고, 새 화면이 정상 렌더되므로
 * 눈으로도 안 보였다 — E2E 를 처음 돌리고서야 드러났다.
 *
 * 같은 계열: 목적지가 실재하는지만 보는 검사는 **가려졌는지**를 묻지 않는다.
 */
describe('라우트 섀도잉', () => {
  const appDir = join(process.cwd(), 'app');
  const keys = Object.keys(surfaces);

  it('공허한 통과 방지 — 표면 목록과 app 디렉터리가 실재한다', () => {
    // 🔒 2026-10-07: 구 표면 16개 키를 걷어내 레지스트리가 8개로 줄었다. 2026-10-11(p8e2)에 `owner` 를
    //    걷어내 7개가 됐다(`labor`·`monitoring`·`forecast`·`franchise`·`social`·`location`·`hq`).
    //    하한(5)은 그대로 둔다. 7개도 하한을 넘고, 정확한 키 목록은 위 '남은 키는 정확히 일곱이다' 가 지킨다.
    //    이 하한은 빈 목록을 통과로 읽지 않기 위한 값이므로 키 수와 같게 맞추지 않는다.
    expect(keys.length).toBeGreaterThan(5);
    expect(existsSync(appDir)).toBe(true);
    // positive control: 새 MyPAISO 라우트는 실제로 정적 라우트로 존재한다.
    expect(existsSync(join(appDir, 'ops', 'page.tsx'))).toBe(true);
  });

  it('🔒 표면 키와 같은 이름의 정적 라우트가 없다', () => {
    for (const key of keys) {
      expect(
        existsSync(join(appDir, key, 'page.tsx')),
        `/${key} 정적 라우트가 [surface] 표면 "${key}" 를 가린다 — 둘 중 하나를 옮겨야 한다`,
      ).toBe(false);
    }
  });
});

/**
 * 🔒 **새 셸이 구 표면으로 새지 않는지** 고정한다 (2026-08-17 진단).
 *
 * 무엇이 있었나: 점주 일일 루프의 **모든 출구가 구 셸로 떨어지고 있었다.**
 * - `app/page.tsx` 가 도메인 루트를 `/owner`(구 표면)로 보냈다 — 루트로 들어온 사용자는
 *   새 셸을 아예 못 본다.
 * - `/today` 에서 브리핑 케이스를 열면 `/cases/{id}` 가 **구 `AppNav`** 로 렌더되고,
 *   "오늘의 운영으로" 가 다시 `/owner` 로 되돌렸다.
 * - 브리핑의 "승인 검토" 가 `/approvals`(구 표면)로 나갔다.
 *
 * 왜 아무도 못 잡았나: 링크 무결성 검사는 **목적지가 실재하는지**만 물었고 `/owner`·
 * `/approvals` 는 실재한다. E2E 는 `/today` 로 **직접 진입**하므로 루트를 지나지 않는다.
 * 두 셸 다 정상 렌더되니 눈으로도 안 보인다 — 존재 검사는 정확성 검사가 아니다.
 */
describe('새 셸은 구 표면으로 새지 않는다', () => {
  const webRoot = process.cwd();
  // 🔒 현재 키만 보면 키를 지우는 순간 센서가 실명한다 — 걷어낸 키도 함께 본다.
  const legacyKeys = [...Object.keys(surfaces), ...REMOVED_SURFACE_KEYS];
  const navHrefs = new Set(primaryNav.map((item) => item.href as string));

  /**
   * `[surface]` **전용** 렌더러. 여기서 구 표면 키를 가리키는 것은 정상이다.
   *
   * ⚠️ 2026-10-07: `SurfaceClient.tsx`(GS-1)와 `IncidentOwnerSurface.tsx`(GS-2)는 삭제됐다(PLAN_70).
   *    `DelegationPolicySurface.tsx` 는 GS-3 에서 `[surface]` 키(`policies`)를 걷어낸 뒤 새 셸
   *    `/settings/policy` 만 쓴다. 남은 `LiveFeatureSurface`·`ManagerBriefingSurface` 둘만 적는다.
   * ⚠️ 2026-08-29 (P6.2) 이후 이 다섯은 **`AppShell` 안에서** 그려진다 — 더는 "구 셸"이
   *    아니다. 제외 사유가 바뀌었다: *셸이 낡아서*가 아니라 **이 파일들만이 구 표면 키를
   *    합법적으로 참조하기 때문**이다.
   */
  const LEGACY_ONLY = new Set([
    'LiveFeatureSurface.tsx',
    'ManagerBriefingSurface.tsx',
  ]);

  /**
   * 🔒 **주석을 걷어낸 뒤에 본다.** 첫 판에서 5건이 걸렸는데 2건이 주석이었다 —
   * `// 목적지는 /today 다, /owner 는 폐기 예정` 처럼 **옳은 설명**이 위반으로 잡혔다.
   * 오탐이 섞인 센서는 결국 무시되거나 꺼진다.
   *
   * 줄 주석은 **줄 첫머리**인 것만 지운다. `//` 를 무조건 지우면 `'https://…'` 의 URL 이
   * 잘려 남은 조각이 새 오탐을 만든다.
   */
  const stripComments = (source: string) =>
    source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^[ \t]*\/\/.*$/gm, '');

  const walk = (dir: string, out: string[] = []): string[] => {
    for (const entry of readdirSync(dir)) {
      const path = join(dir, entry);
      if (statSync(path).isDirectory()) walk(path, out);
      else if (/\.tsx?$/.test(entry) && !entry.includes('.test.')) out.push(path);
    }
    return out;
  };

  const newShellFiles = () =>
    [...walk(join(webRoot, 'app')), ...walk(join(webRoot, 'components'))].filter(
      (path) => !path.includes(`[surface]`) && !LEGACY_ONLY.has(basename(path)),
    );

  it('공허한 통과 방지 — 검사 대상과 탐지 정규식이 실제로 동작한다', () => {
    const files = newShellFiles();
    expect(files.length).toBeGreaterThan(20);
    expect(legacyKeys.length).toBeGreaterThan(10);
    // 🔒 걷어낸 키가 실제로 스캔 목록에 들어 있다 — 레지스트리만 보던 시절의 센서로 돌아가지 않았다.
    expect(legacyKeys).toContain('approvals');
    expect(Object.keys(surfaces)).not.toContain('approvals');
    // positive control: 걷어낸 원래 값들이 실제로 탐지된다.
    for (const sample of [`redirect('/owner')`, `href="/approvals"`, 'href={`/hq`}']) {
      const key = /\/([a-z-]+)/.exec(sample)?.[1] ?? '';
      expect(legacyKeys).toContain(key);
      expect(sample).toMatch(new RegExp(`['"\`]/${key}(?=['"\`/?#])`));
    }
    // 구 표면 전용 렌더러는 제외 대상이라 검사 목록에 없다. 이 단언이 공허해지지
    // 않도록 **실재하는** LEGACY_ONLY 원소로 확인한다 (AppNav.tsx 는 소비자가 0건이라
    // 삭제됐다 — 없는 파일로 제외를 검사하면 언제나 통과한다).
    expect(existsSync(join(webRoot, 'components', 'LiveFeatureSurface.tsx'))).toBe(true);
    expect(files.some((path) => basename(path) === 'LiveFeatureSurface.tsx')).toBe(false);

    // 🔒 주석 제거가 **실제로 연결돼 있는지** 확인한다. 헬퍼를 만들어 두고 호출부에
    //    꽂지 않아 오탐 2건이 그대로 남았던 적이 있다 — 정의는 검증이 아니다.
    expect(stripComments("  // href='/owner'\nconst a = 1;")).not.toContain('/owner');
    expect(stripComments('/** `/labor` 화면 */\nconst b = 2;')).not.toContain('/labor');
    // 그러면서 코드는 남긴다. URL 의 `//` 도 자르지 않는다.
    expect(stripComments("const c = 'https://x.test/owner';")).toContain('https://x.test');
  });

  /**
   * ⚠️ **아직 남아 있는 구 표면 링크** — 지우지 말고 **줄여야 할 목록**이다.
   *
   * 여기 있는 항목은 실수가 아니라 **기능이 아직 새 셸에 없어서** 남은 것이다. 링크만
   * 새 셸로 돌리면 화면 연속성은 좋아지고 사용자는 그 기능을 잃는다. 셸 연속성보다
   * 기능이 먼저다.
   *
   * ✅ **2026-08-17 로 목록이 비었다.** 마지막 항목이던
   * `BriefingBoard.tsx → /approvals` 는 새 셸에 승인 표면
   * (`/notifications/approvals` · `components/ApprovalQueue.tsx`)을 **먼저 만든 뒤**
   * 옮겼다. 한 번은 순서를 뒤집어 고쳤다가 되돌린 적이 있다 — 그때는 `/notifications`
   * 에 승인 액션이 없어 점주가 승인 수단을 잃을 뻔했다.
   *
   * 🔴 키는 **POSIX 구분자**로 적는다 (2026-08-17 정정). 원래
   * `'components\\BriefingBoard.tsx → …'` 로 적혀 있었고, 그러면 예외가 **Windows 에서만
   * 매칭**되어 리눅스 CI 에서는 면제가 안 걸린 채 **항상 RED** 였다. 실제로 main 의
   * `web-quality` 가 그 상태로 계속 실패했고 그 뒤 단계(mobile 테스트·production build)는
   * **한 번도 실행되지 않았다.**
   */
  const KNOWN_LEGACY_LINKS: Record<string, string> = {};

  /** 키 규칙 — 목록이 비어도 규칙 자체는 살아 있어야 한다. */
  const posixKey = (key: string) => !key.includes('\\');

  it('🔒 예외 키 규칙이 실제로 역슬래시를 잡는다 — 목록이 비어도 공허하지 않게', () => {
    expect(posixKey('components/BriefingBoard.tsx → /approvals')).toBe(true);
    expect(posixKey('components\\BriefingBoard.tsx → /approvals')).toBe(false);
  });

  it('🔒 예외 키가 플랫폼 독립적이다 — 역슬래시는 Windows 에서만 맞는다', () => {
    for (const key of Object.keys(KNOWN_LEGACY_LINKS)) {
      expect(posixKey(key), `${key}: POSIX 구분자로 적어라`).toBe(true);
    }
  });

  it('🔒 새 셸 라우트·컴포넌트가 구 표면 키로 링크하지 않는다', () => {
    const leaks: string[] = [];
    for (const path of newShellFiles()) {
      const source = stripComments(readFileSync(path, 'utf8'));
      for (const key of legacyKeys) {
        if (new RegExp(`['"\`]/${key}(?=['"\`/?#])`).test(source)) {
          // 🔒 구분자를 정규화한다 — 이 문자열이 예외 목록의 키와 대조되기 때문이다.
          const relative = path.slice(webRoot.length + 1).replace(/\\/g, '/');
          leaks.push(`${relative} → /${key}`);
        }
      }
    }
    const known = Object.keys(KNOWN_LEGACY_LINKS);
    expect(leaks.filter((leak) => !known.includes(leak)), '새 셸에서 구 표면으로 나가는 링크').toEqual([]);

    // 🔒 예외 목록이 **낡지 않게** 한다. 링크를 옮기고 목록을 안 지우면 다음 위반이
    //    조용히 면제된다 — 면제는 그 링크가 실재할 때만 유효하다.
    expect(known.filter((entry) => !leaks.includes(entry)), '이미 해소된 예외 — 목록에서 지워라').toEqual([]);
  });

  /**
   * 🔴 이 검사는 원래 `app/page.tsx` 의 `redirect('...')` **리터럴**을 정규식으로 읽었다.
   *    2026-08-17 에 분기를 `lib/entry-routing.ts` 로 떼자 정규식이 아무것도 못 찾아
   *    **실패했다.** 실패한 것은 다행이다 — 조용히 통과했다면 루트 목적지가 무검증으로
   *    남았을 것이다([[refactor-blinds-the-sensor]] 와 같은 자리, 이번엔 소리가 났다).
   *
   *    그래서 **위치·문법이 아니라 실제 반환값**을 본다. 분기 함수를 직접 호출한다.
   */
  it('🔒 도메인 루트가 실제로 부르는 분기 함수를 쓴다', () => {
    const home = stripComments(readFileSync(join(webRoot, 'app', 'page.tsx'), 'utf8'));
    expect(home, '루트가 분기 함수를 쓰지 않는다 — 목적지가 하드코딩됐을 수 있다')
      .toMatch(/redirect\(\s*entryDestination\(/);
  });

  it('🔒 진입 분기의 모든 목적지가 실재하는 화면이다', () => {
    const owner = { workspaceState: 'ONBOARDING_ACTIVE', stores: [{}] };
    const fresh = { workspaceState: 'WORKSPACE_TRIAL', stores: [] };
    const unpaid = { workspaceState: 'PAYMENT_REQUIRED', stores: [{}] };
    const targets = new Set([
      entryDestination(null, null),
      entryDestination('staff', null),
      entryDestination('owner', null),
      entryDestination('owner', owner),
      entryDestination('owner', fresh),
      entryDestination('owner', unpaid),
    ]);
    expect(targets.size, '분기가 한 곳으로만 간다 — 역할·상태를 안 보고 있다')
      .toBeGreaterThan(3);
    for (const target of targets) {
      expect(
        existsSync(join(webRoot, 'app', ...target.slice(1).split('/'), 'page.tsx')),
        `${target}: 진입 분기가 실재하지 않는 화면으로 보낸다`,
      ).toBe(true);
    }
  });

  it('🔒 점주 진입 목적지는 새 셸의 nav 안에 있다', () => {
    // 직원 홈(`/work`)은 점주 nav 에 없는 것이 **정상**이다 — `_설계브리프` §6-1 이
    // 점주↔직원 직접 이동을 금지한다. 그래서 점주 계열만 대조한다.
    const ownerTarget = entryDestination('owner', { workspaceState: 'ONBOARDING_ACTIVE', stores: [{}] });
    expect(navHrefs, `루트가 ${ownerTarget} 로 간다 — nav 에 없는 목적지다`).toContain(ownerTarget);
  });

  it('🔒 새 셸이 링크하는 케이스 상세도 새 셸로 렌더된다', () => {
    // 브리핑에서 케이스를 열었는데 내비가 바뀌면 사용자는 셸 밖으로 나간 것을 모른다.
    // 🔒 여기도 주석을 걷어낸다 — "이전에는 AppNav 였다"는 **설명**이 위반으로 잡혔었다.
    const casePage = stripComments(
      readFileSync(join(webRoot, 'app', 'cases', '[caseId]', 'page.tsx'), 'utf8'),
    );

    expect(casePage).toContain('AppShell');
    expect(casePage).not.toContain('AppNav');
  });

  it('🔒 심화 화면 22장도 제품 셸로 렌더된다', () => {
    /*
      🔴 **2026-08-29 (PLAN_60 P6.2) 까지 여기가 마지막 예외였다.** 24개 페이지가
         `AppShell` 을 쓰는 동안 `[surface]` 만 구 셸이라, 여기 사는 22장에는 **매장
         전환기가 없었다** — 다점포 점주에게 `/labor`(인건비)는 늘 1호점이었고 오류는
         나지 않았다.

      🔒 위 케이스 상세 검사와 같은 모양으로 고정한다. 되돌리면 22장이 한꺼번에 셸 밖으로
         나가는데, 그 증상은 "빈 화면" 이 아니라 **조용히 다른 매장 데이터**다.
    */
    const surfacePage = stripComments(
      readFileSync(join(webRoot, 'app', '[surface]', 'page.tsx'), 'utf8'),
    );

    expect(surfacePage).toContain('AppShell');
    expect(surfacePage).not.toContain('AppNav');
  });
});
