import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';
import { isE2EMockEnabled, shouldServeFixture } from './e2e-mock.ts';

/**
 * E2E mock 이 prod 로 새지 않는가 — `node --test` 전용 가드(vitest 가 `.mjs` 를 안 집는다).
 *
 * 🔴 2026-08-17: 이 파일이 `dccee4c` 이후 **낡아 있었다.** 그 커밋이 스위치를 둘로 쪼개
 *    라우트 핸들러를 `isE2EMockEnabled()` → `shouldServeFixture(branch)` 로 옮겼는데
 *    가드는 옛 이름만 찾았다. 그래서 main 의 e2e 워크플로가 계속 RED 였고, **그 뒤의
 *    typecheck·production build·Playwright 31건이 통째로 실행되지 않았다** —
 *    "통과 못 함"이 아니라 "본 적 없음"이다.
 *
 *    고치면서 **넓히지 않고 좁혔다**: 라우트 핸들러에는 `shouldServeFixture` 를 **요구**한다.
 *    그것이 `dccee4c` 의 요지이기 때문이다 — `E2E_MOCK=1` 하나로 fixture 가 나가면 실
 *    백엔드를 붙여도 하드코딩 데이터가 조용히 이긴다.
 */

/** lib 계층 — 갈래를 각자 보거나(브리핑·노무) 세션/프록시 판정에 쓴다. */
const LIB_CONSUMERS = ['./auth.ts', './labor-e2e.ts', './manager-briefing-e2e.ts', './supabase/proxy.ts'];

/**
 * 🔴 **손으로 적던 목록을 파생으로 바꿨다** (PLAN_53 Phase 3).
 *
 * 예전에는 라우트 10개를 여기 나열했다. 그런데 실제 소비자는 **21개**였고 7개가 목록 밖에
 * 있었다 — 그중 `onboarding-status-e2e.ts` 는 F3 에서 fixture 매장을 실제로 내보낸 바로
 * 그 파일이다. 🔒 **손으로 관리하는 목록은 표류한다.** 파일이 늘어도 아무도 실패하지 않으니까.
 *
 * 이제 트리를 걸어서 **갈래 쿠키를 읽는 파일을 전부 찾는다.** 새 소비자가 생기면 목록을
 * 갱신할 필요 없이 자동으로 검사 대상이 된다.
 */
const WEB_ROOT = new URL('../', import.meta.url);

/** 갈래 쿠키를 **쓰거나 지우는** 쪽 — 검사 대상이 아니다(스위치 자체). */
const BRANCH_OWNERS = ['lib/e2e-branch.ts', 'lib/e2e-mock.ts', 'app/api/test/seed/route.ts'];

function walk(dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '.next') continue;
    const child = new URL(`${entry.name}${entry.isDirectory() ? '/' : ''}`, dir);
    if (entry.isDirectory()) walk(child, out);
    else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) out.push(child);
  }
  return out;
}

/** 갈래 쿠키를 **읽는** 파일(소유자 제외). 이들은 반드시 안전 게이트를 거쳐야 한다. */
function branchReaders() {
  const rel = (u) => decodeURIComponent(u.pathname.slice(WEB_ROOT.pathname.length));
  return walk(WEB_ROOT)
    .filter((u) => !BRANCH_OWNERS.includes(rel(u)))
    // 🔒 **이름이 아니라 읽는 모양을 찾는다.** 처음엔 `storeos_e2e_branch` 문자열만 봤는데,
    //    쿠키 이름을 **주석에서 언급**하는 파일(`stores/select`·`ApprovalQueue`)까지 걸려서
    //    빨개졌다 — 그 파일들은 그 쿠키를 읽지 않는다. 설명은 대상 안에 살기 때문에
    //    문자열 센서는 주석 밀도가 높을수록 헛맞는다.
    .filter((u) => {
      const source = readFileSync(u, 'utf8');
      return (
        /get\(\s*['"`]storeos_e2e_branch['"`]\s*\)/.test(source) ||
        /from '@\/lib\/e2e-branch'/.test(source)
      );
    })
    .map((u) => ({ url: u, rel: rel(u) }));
}

/**
 * 🔒 주석을 걷어낸다. **설명은 대상 안에 산다** — 이 레포는 주석 밀도가 높아서
 * 문자열 센서가 *"그것을 하지 말라"* 고 적어 둔 주석에 헛맞는 일이 반복됐다.
 */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

function read(path) {
  return readFileSync(new URL(path, import.meta.url), 'utf8');
}

test('production never enables the E2E mock', () => {
  assert.equal(isE2EMockEnabled({ NODE_ENV: 'production', E2E_MOCK: '1' }), false);
  assert.equal(isE2EMockEnabled({ NODE_ENV: 'development', E2E_MOCK: '1' }), true);
});

test('fixtures need the branch cookie as well as the mock switch', () => {
  const dev = { NODE_ENV: 'development', E2E_MOCK: '1' };
  // 🔒 스위치만으로는 부족하다 — 갈래가 없으면 실 백엔드가 이겨야 한다.
  assert.equal(shouldServeFixture(undefined, dev), false);
  assert.equal(shouldServeFixture(null, dev), false);
  assert.equal(shouldServeFixture('', dev), false);
  assert.equal(shouldServeFixture('briefing:urgent', dev), true);
  // 🔒 그리고 prod 에서는 갈래가 있어도 안 나간다.
  assert.equal(shouldServeFixture('briefing:urgent', { NODE_ENV: 'production', E2E_MOCK: '1' }), false);
});

test('mock consumers use the production-safe gate', () => {
  for (const path of LIB_CONSUMERS) {
    const source = read(path);
    assert.match(source, /isE2EMockEnabled\(\)|shouldServeFixture\(/, path);
    // 🔒 원시 env 를 직접 읽으면 prod 가드를 우회한다. 스위치 자체인 `/api/test/*` 만 예외다.
    assert.doesNotMatch(source, /process\.env\.E2E_MOCK/, path);
  }
});

test('🔒 갈래 쿠키를 읽는 모든 곳이 안전 게이트를 거친다 (파생 열거)', () => {
  const readers = branchReaders();

  // 🔒 양성 대조 — 트리 워크나 패턴이 깨지면 "위반 없음" 과 "아무것도 못 읽음" 이 같은
  //    초록이 된다. 2026-08-20 실측 기준 소비자는 10곳 이상이었다.
  assert.ok(readers.length >= 8, `갈래 소비자를 ${readers.length}개만 찾았다 — 열거가 깨졌다`);

  for (const { url, rel } of readers) {
    const source = readFileSync(url, 'utf8');
    assert.match(
      source,
      /shouldServeFixture\(/,
      `${rel}: 갈래 쿠키를 읽는데 shouldServeFixture 를 안 거친다 — ` +
        '상류가 붙어 있을 때 fixture 신원과 실 권한이 섞인다(PLAN_53 F3)',
    );
    assert.doesNotMatch(source, /process\.env\.E2E_MOCK/, rel);
  }
});

test('🔒 상류가 붙어 있으면 fixture 를 내보내지 않는다 (PLAN_53 Phase 3)', () => {
  const dev = { NODE_ENV: 'development', E2E_MOCK: '1' };

  assert.equal(shouldServeFixture('briefing:urgent', { ...dev, STOREOS_API_URL: 'http://x' }), false);
  // 상류가 없으면 종전대로 fixture 가 이긴다 — E2E·CI 의 정상 상태.
  assert.equal(shouldServeFixture('briefing:urgent', dev), true);

  // 🔒 개별 소비자가 자기만의 사본 가드를 갖고 있으면 규칙이 다시 갈라진다.
  //    `onboarding/stores` 가 원조였고, 공용 술어로 올린 뒤 그 사본은 지웠다.
  //
  // 🔴 **첫 판은 아무것도 검사하지 않았다** (2026-08-20). 패턴이
  //    `/shouldServeFixture\([^)]*\)\s*&&\s*!process\.env…/` 였는데,
  //    실제 코드가 `shouldServeFixture(await e2eBranch())` 라 **중첩 괄호**에서 `[^)]*` 가
  //    첫 `)` 에 걸려 멈춘다 — 정규식이 영원히 false 였고 그래서 이 단언은 **통과가 곧
  //    무검증**이었다. 뮤테이션을 돌리지 않았으면 못 봤다.
  //
  //    ⚠️ 전면 금지는 틀린다: `app/api/manager/briefing/route.ts` 의
  //    `!process.env.STOREOS_API_URL` 은 *상류가 구성됐는가* 를 묻는 정당한 검사다.
  //    금지되는 것은 **fixture 게이트에 사본을 덧붙이는 것**뿐이다.
  for (const { url, rel } of branchReaders()) {
    assert.doesNotMatch(
      stripComments(readFileSync(url, 'utf8')),
      /&&\s*!process\.env\.STOREOS_API_URL/,
      `${rel}: 공용 술어가 이미 보는 조건을 또 본다 — 사본이 생기면 나중에 갈라진다`,
    );
  }
});

test('web action payload matches the strict backend contract', () => {
  const source = read('../app/api/actions/route.ts');
  // 진단 #14: 클라이언트 body 전체 passthrough 금지 — 허용 필드만 재구성해 전달한다.
  // (백엔드 strict 계약이 보는 payload에 임의 필드·tenantId가 섞이지 않음을 고정)
  //
  // ⚠️ 2026-08-18: 예전에는 `forwarded` 의 **정확한 철자**를 고정했다. 그런데 이 라우트가
  //    `allPresent`/`boundedText`/`isUuid` 로 강화되면서(커밋 8a9f964) 철자가 바뀌었고,
  //    이 단언은 **더 안전해진 코드를 보고 빨개졌다.** 6번의 push 동안 e2e 가 계속 빨갰다.
  //    → 철자가 아니라 **속성**을 고정한다. 지키려던 것은 "원시 body 를 흘리지 않는다" 다.
  assert.match(source, /const fields = allPresent\(\{/, '허용 필드 목록으로 재구성해야 한다');
  for (const field of ['surface', 'action', 'idempotencyKey']) {
    assert.match(source, new RegExp(`${field}: boundedText\\(body\\?\\.${field},`), `${field} 상한`);
  }
  assert.match(source, /isUuid\(body\.storeId\)/, 'storeId 는 있으면 UUID 여야 한다');
  assert.match(source, /const forwarded = \{ \.\.\.fields, storeId \}/);
  assert.match(source, /body: JSON\.stringify\(forwarded\)/);

  // 🔒 여기가 이 테스트의 본체다 — 원시 body 가 어떤 형태로도 업스트림에 닿지 않는다.
  assert.doesNotMatch(source, /body: JSON\.stringify\(body\)/);
  assert.doesNotMatch(source, /\.\.\.body/, 'body 를 spread 하면 임의 필드가 함께 나간다');
  assert.doesNotMatch(source, /tenantId/);
});

test('inquiry mock supports the caller-visible read path', () => {
  const source = read('../app/api/inquiries/route.ts');
  assert.match(source, /export async function GET/);
  assert.match(source, /shouldServeFixture\(/);
});
