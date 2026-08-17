import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * user-scope 인증(`getUserScopeSession`)을 쓰는 곳은 **초대 수락 하나뿐이다** (`F0`).
 *
 * ## 🔴 왜 코드로 강제하나
 *
 * `getVerifiedIdentity` 는 `app_metadata.tenant_id` 가 없으면 `null` 을 준다 — 그것이
 * 이 레포가 가장 강하게 지키는 불변식이다. `getUserScopeSession` 은 그 요구를 **푼다.**
 * 초대 수락자는 정의상 아직 테넌트가 없으므로 그 문 하나는 열려야 하지만, 완화가 다른
 * 라우트로 번지면 tenant scope 없이 도는 표면이 생긴다.
 *
 * 백엔드에는 이미 같은 센서가 있다(`test/unit/api/test_user_scope_call_sites.py`).
 * 웹 쪽에만 없으면 **BFF 가 그 구멍이 된다** — 백엔드 문은 좁은데 그 앞의 문이 넓은 꼴이다.
 *
 * 🔒 "쓰지 말자" 는 규약은 리뷰가 놓치면 끝이다. 그래서 호출처를 **전수 열거**한다.
 */

const WEB = join(process.cwd());
const SKIP = new Set(['node_modules', '.next', '.turbo', 'coverage', 'test-results']);

const RELAXED = 'getUserScopeSession';

/** 🔒 정의 파일 자신은 세지 않는다 — 거기서 export 하는 것이 정상이다. */
const DEFINITION = 'lib/auth.ts';

const ALLOWED = new Set([
  // 초대 수락 BFF — 백엔드 `invitations.py` 의 user-scope 문과 짝이다.
  'app/api/invitations/accept/route.ts',
  // 초대 화면 — 로그인 여부만 본다(폼을 그릴지 로그인 안내를 그릴지). 쓰기는 하지 않는다.
  'app/invite/[token]/page.tsx',
]);

/**
 * 갈래 쿠키를 심는 것은 **라우트 핸들러 하나뿐**이어야 한다.
 *
 * 🔴 서버 컴포넌트 렌더에서 `cookies().set()` 을 하면 Next 가 런타임에 거부한다 —
 * `next build` 도 `tsc` 도 잡지 못하고, **초대 화면을 여는 순간 터진다.** 실제로 한 번
 * 그렇게 썼다가 자체 검토에서 잡았다.
 *
 * 🔒 그리고 그 핸들러는 **POST** 여야 한다. GET 이면 남의 사이트 `<img>` 하나로 피해자
 * 브라우저에 공격자의 초대 토큰을 심을 수 있다.
 */
const COOKIE_PLANTER = 'app/api/invitations/start/route.ts';

/**
 * 🔒 **켜는 API 를 만들면 끄는 API 도 만든다.** 갈래 쿠키가 남으면 다음 로그인에서도
 * 콜백이 프로비저닝을 건너뛰고, 그 계정은 테넌트 없이 앱에 들어간다. `httpOnly` 라
 * 사용자가 콘솔로 지울 수도 없다([[one-switch-two-concerns]]).
 */
const COOKIE_CLEARER = 'app/api/invitations/accept/route.ts';

function sources(dir: string, found: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    if (SKIP.has(entry)) continue;
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) sources(full, found);
    else if (/\.(ts|tsx)$/.test(entry) && !/\.test\.(ts|tsx)$/.test(entry)) found.push(full);
  }
  return found;
}

function callers(): string[] {
  const hits: string[] = [];
  for (const file of sources(WEB)) {
    const rel = relative(WEB, file).replace(/\\/g, '/');
    if (rel === DEFINITION) continue;
    if (readFileSync(file, 'utf8').includes(RELAXED)) hits.push(rel);
  }
  return hits.sort();
}

describe('user-scope 인증 호출처', () => {
  it('공허한 통과 방지 — 호출처를 실제로 찾는다', () => {
    // 0건이면 아래 비교는 무엇을 허용해도 참이다. 스캐너가 고장난 것이지 안전한 것이 아니다.
    expect(callers().length).toBeGreaterThan(0);
  });

  it('🔒 초대 수락 밖에서 tenant 요구를 풀지 않는다', () => {
    expect(callers()).toEqual([...ALLOWED].sort());
  });

  it('🔒 정의는 `role`·`tenantId` 를 돌려주지 않는다', () => {
    // 담을 자리를 만들면 그 값이 tenant-scope 경로로 흘러갈 통로가 생긴다.
    const source = readFileSync(join(WEB, DEFINITION), 'utf8');
    const type = source.match(/export type UserScopeSession = \{([^}]*)\}/);
    expect(type, 'UserScopeSession 타입을 찾지 못했다').not.toBeNull();
    expect(type![1]).not.toContain('tenantId');
    expect(type![1]).not.toContain('role');
    expect(type![1]).toContain('actorId');
  });

  it('🔴 갈래 쿠키를 건드리는 곳은 **심는 곳 하나 · 지우는 곳 하나** 뿐이다', () => {
    const writers = sources(WEB)
      .map((file) => relative(WEB, file).replace(/\\/g, '/'))
      .filter((rel) => {
        if (rel === 'lib/invite-flow.ts') return false; // 상수 정의 자신
        const source = readFileSync(join(WEB, rel), 'utf8');
        return source.includes('INVITE_COOKIE') && source.includes('.set(');
      });
    expect(writers.sort()).toEqual([COOKIE_CLEARER, COOKIE_PLANTER].sort());
  });

  it('🔒 심는 곳은 POST 다 — GET 이면 남의 사이트가 토큰을 심을 수 있다', () => {
    const source = readFileSync(join(WEB, COOKIE_PLANTER), 'utf8');
    expect(source, 'POST 가 아니다').toContain('export async function POST');
    expect(source, 'GET 을 열어 뒀다').not.toContain('export async function GET');
  });

  it('🔒 지우는 곳은 실제로 **만료시킨다** — 빈 값만 넣으면 쿠키가 남는다', () => {
    const source = readFileSync(join(WEB, COOKIE_CLEARER), 'utf8');
    expect(source).toContain('maxAge: 0');
  });

  it('🔒 토큰 없는 세션을 성공으로 넘기지 않는다', () => {
    // 없는 채로 넘기면 업스트림이 401 을 주고, 사용자에게는 "초대를 수락할 수 없습니다"
    // 로 보인다 — 원인은 우리 쪽 누락인데.
    const source = readFileSync(join(WEB, DEFINITION), 'utf8');
    expect(source).toContain('accessToken ? { actorId, accessToken } : null');
  });
});
