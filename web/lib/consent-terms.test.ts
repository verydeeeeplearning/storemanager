import { describe, expect, it } from 'vitest';

import {
  CONSENT_TERMS,
  CONSENT_VERSION,
  REQUIRED_PURPOSES,
  canSubmitConsent,
} from '@/lib/consent-terms';

const ALL_REQUIRED = new Set(REQUIRED_PURPOSES);

describe('약관 정의', () => {
  it('필수 3종과 선택 1종이다 (설계 `B1a`)', () => {
    expect(REQUIRED_PURPOSES).toEqual(['service_terms', 'privacy_collection', 'age_14_or_over']);
    expect(CONSENT_TERMS.filter((term) => !term.required).map((term) => term.purpose)).toEqual([
      'marketing_messages',
    ]);
  });

  it('🔒 purpose 가 중복되지 않는다 — 겹치면 한쪽 동의가 다른 쪽을 덮는다', () => {
    const purposes = CONSENT_TERMS.map((term) => term.purpose);
    expect(new Set(purposes).size).toBe(purposes.length);
  });

  it('🔒 확정 문안을 받기 전에는 버전이 스스로 초안임을 말한다', () => {
    // `1.0` 처럼 적으면 감사 기록에 "확정 약관에 동의했다" 고 남는데 그런 약관은 없다.
    // ⚠️ 확정 문안이 와서 버전의 `draft-` 접두사를 떼면 이 단언도 함께 바꾼다.
    expect(CONSENT_VERSION.startsWith('draft-')).toBe(true);
  });

  it('🔒 [D10] 이 지운 개념을 문구로 되살리지 않는다', () => {
    const text = CONSENT_TERMS.map((term) => `${term.label} ${term.detail}`).join(' ');
    for (const 패턴 of [/PASS/, /본인인증/, /사업자/, /사업체/, /명의/]) {
      expect(text).not.toMatch(패턴);
    }
  });

  it('선택 항목은 무엇을 막지 않는지 말한다', () => {
    const optional = CONSENT_TERMS.find((term) => !term.required);
    expect(optional?.detail).toContain('동의하지 않아도');
  });
});

describe('canSubmitConsent', () => {
  it('필수가 하나라도 빠지면 제출할 수 없다', () => {
    for (const purpose of REQUIRED_PURPOSES) {
      const partial = new Set(REQUIRED_PURPOSES.filter((p) => p !== purpose));
      expect(canSubmitConsent(partial), `${purpose} 없이 제출됨`).toBe(false);
    }
  });

  it('선택 항목 없이도 제출할 수 있다', () => {
    expect(canSubmitConsent(ALL_REQUIRED)).toBe(true);
  });
});
