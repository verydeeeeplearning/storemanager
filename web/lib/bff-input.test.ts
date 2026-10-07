import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { allPresent, boundedText, isUuid, oneOf } from './bff-input';

const UUID = '33333333-3333-4333-8333-333333333333';

describe('BFF 입력 프리미티브', () => {
  it('🔴 느슨한 UUID 정규식이 통과시키던 것을 막는다', () => {
    // 예전 `consents` 는 `^[0-9a-f-]{36}$` 였다 — 하이픈 36개도 통과했다.
    expect(isUuid('-'.repeat(36))).toBe(false);
    expect(isUuid('0'.repeat(36))).toBe(false);
    expect(isUuid(UUID)).toBe(true);
    expect(isUuid(null)).toBe(false);
  });

  it('공백만 있는 문자열은 빈 것이다', () => {
    expect(boundedText('   ', 10)).toBeNull();
    expect(boundedText(' 값 ', 10)).toBe('값');
  });

  it('🔒 상한을 넘으면 **자르지 않고 거절**한다', () => {
    // 조용히 자르면 사용자가 쓴 것과 저장된 것이 달라지고, 나중에 "왜 잘렸지" 로만 보인다.
    expect(boundedText('a'.repeat(11), 10)).toBeNull();
    expect(boundedText('a'.repeat(10), 10)).toBe('a'.repeat(10));
  });

  it('문자열이 아닌 값은 거절한다', () => {
    for (const value of [null, undefined, 5, {}, []]) {
      expect(boundedText(value, 10)).toBeNull();
    }
  });

  it('어휘 밖 값은 `null`', () => {
    expect(oneOf('granted', ['granted', 'objected'] as const)).toBe('granted');
    expect(oneOf('revoked', ['granted', 'objected'] as const)).toBeNull();
    expect(oneOf(1, ['granted'] as const)).toBeNull();
  });

  it('🔒 하나라도 없으면 전체가 `null` — 필드별 `if` 는 빠뜨린다', () => {
    expect(allPresent({ a: 'x', b: 'y' })).toEqual({ a: 'x', b: 'y' });
    expect(allPresent({ a: 'x', b: null })).toBeNull();
    expect(allPresent({ a: undefined })).toBeNull();
    // 빈 문자열·0·false 는 "없음" 이 아니다 — 존재 검사를 값 진리성으로 하지 않는다.
    expect(allPresent({ a: '', b: 0, c: false })).toEqual({ a: '', b: 0, c: false });
  });
});

/**
 * 🔴 **진단이 지목한 4개가 실제로 강화됐는가** (`AUDIT_remaining_plan_20260817` §9.2).
 *
 * ⚠️ 2026-10-07 (PLAN_70 Phase 2 GS-1): 넷 중 `/api/actions` 는 호출처(`SurfaceClient`)와 함께
 *    지웠다. 남은 셋만 본다.
 *
 * 코드를 읽어 확인하는 검사다. 약하지만, 없는 것보다 낫고 — 무엇보다 **`consents` 의
 * 본문 spread 가 되살아나는 것**을 막는다. 그것은 `SPEC` §5 절차 5 가 명시적으로 금지한
 * 패턴인데 한 번 통과했었다.
 */
describe('BFF 취약 3개가 검증을 쓴다', () => {
  const ROUTES = [
    'app/api/inquiries/route.ts',
    'app/api/approvals/route.ts',
    'app/api/consents/route.ts',
  ];

  it('셋 다 공용 프리미티브를 import 한다', () => {
    for (const route of ROUTES) {
      const source = readFileSync(join(process.cwd(), route), 'utf8');
      expect(source, `${route}: bff-input 을 쓰지 않는다`).toContain("from '@/lib/bff-input'");
    }
  });

  it('🔒 클라이언트 본문을 통째로 spread 해 업스트림에 보내지 않는다', () => {
    for (const route of ROUTES) {
      const source = readFileSync(join(process.cwd(), route), 'utf8');
      // `JSON.stringify({ ...body ... })` 형태를 잡는다.
      expect(source, `${route}: 본문 spread 가 살아 있다`).not.toMatch(
        /JSON\.stringify\(\s*\{\s*\.\.\.body/,
      );
    }
  });

  /**
   * 🔴 **대역이 자기 라우트의 검증을 통과하지 못했다** (실측 2026-08-18).
   *
   * `consents` 픽스처 id 가 `1111-1111-1111-1111` 이었는데 `isUuid` 는 RFC 4122 variant
   * (`[89ab]`)를 요구한다. 클라이언트는 목록에서 받은 id 를 그대로 `DELETE` 로 돌려보내므로
   * **픽스처가 자기 라우트에서 422 로 거절**됐고, E2E 3건이 이것 하나로 실패했다.
   *
   * ⚠️ 그런데 그 실패는 **6번의 push 동안 아무도 못 봤다** — e2e 잡의 가드 스텝이 먼저
   * 죽어서 Playwright 가 실행조차 되지 않았기 때문이다. 그래서 여기, **가드보다 앞서
   * 도는 유닛 레이어**에 같은 사실을 심는다.
   */
  it('🔒 픽스처 id 는 자기 라우트의 UUID 검증을 통과한다', () => {
    const source = readFileSync(join(process.cwd(), 'app/api/consents/route.ts'), 'utf8');
    const ids = [...source.matchAll(/'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})'/gi)]
      .map((match) => match[1]);

    // 양성 대조 — 하나도 못 뽑았으면 아래 루프가 공허하다.
    expect(ids.length, 'consents 라우트에서 UUID 픽스처를 하나도 못 찾았다').toBeGreaterThanOrEqual(5);
    for (const id of ids) {
      expect(isUuid(id), `픽스처 ${id} 가 이 라우트의 DELETE 검증에서 거절된다`).toBe(true);
    }
  });
});
