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
 * 코드를 읽어 확인하는 검사다. 약하지만, 없는 것보다 낫고 — 무엇보다 **`consents` 의
 * 본문 spread 가 되살아나는 것**을 막는다. 그것은 `SPEC` §5 절차 5 가 명시적으로 금지한
 * 패턴인데 한 번 통과했었다.
 */
describe('BFF 취약 4개가 검증을 쓴다', () => {
  const ROUTES = [
    'app/api/actions/route.ts',
    'app/api/inquiries/route.ts',
    'app/api/approvals/route.ts',
    'app/api/consents/route.ts',
  ];

  it('넷 다 공용 프리미티브를 import 한다', () => {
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
});
