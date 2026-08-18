import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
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

/** 라우트 핸들러 — fixture 를 내보내는 자리. 갈래를 **함께** 봐야 한다. */
const FIXTURE_ROUTES = [
  '../app/api/attendance/route.ts',
  '../app/api/attendance/today/route.ts',
  '../app/api/attendance/corrections/[[...operation]]/route.ts',
  '../app/api/actions/route.ts',
  '../app/api/approvals/route.ts',
  '../app/api/consents/route.ts',
  '../app/api/dashboard/route.ts',
  '../app/api/inquiries/route.ts',
  '../app/api/memberships/route.ts',
  '../app/api/stores/route.ts',
];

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
  for (const path of [...LIB_CONSUMERS, ...FIXTURE_ROUTES]) {
    const source = read(path);
    assert.match(source, /isE2EMockEnabled\(\)|shouldServeFixture\(/, path);
    // 🔒 원시 env 를 직접 읽으면 prod 가드를 우회한다. 스위치 자체인 `/api/test/*` 만 예외다.
    assert.doesNotMatch(source, /process\.env\.E2E_MOCK/, path);
  }
});

test('fixture routes gate on the branch, not the switch alone', () => {
  for (const path of FIXTURE_ROUTES) {
    const source = read(path);
    assert.match(source, /shouldServeFixture\(/, `${path}: 갈래 없이 fixture 를 내보낸다`);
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
