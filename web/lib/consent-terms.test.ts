import { describe, expect, it } from 'vitest';

import {
  CONSENT_TERMS,
  CONSENT_VERSION,
  REQUIRED_PURPOSES,
  canSubmitConsent,
  consentSatisfied,
  consentSubmission,
  isDraftTerms,
  missingRequiredConsents,
  type ConsentRecord,
} from '@/lib/consent-terms';

/** 이 버전에서 `granted` 인 기록. */
const granted = (purpose: string, version = CONSENT_VERSION): ConsentRecord => ({
  purpose,
  version,
  status: 'granted',
});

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
    expect(isDraftTerms(CONSENT_VERSION)).toBe(true);
    expect(isDraftTerms('2026-09-01')).toBe(false);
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

describe('missingRequiredConsents', () => {
  it('아무것도 없으면 필수 전부가 빠진 것이다', () => {
    expect(missingRequiredConsents([])).toEqual(REQUIRED_PURPOSES);
  });

  it('필수를 다 받았으면 없다', () => {
    expect(missingRequiredConsents(REQUIRED_PURPOSES.map((p) => granted(p)))).toEqual([]);
  });

  it('🔒 철회한 기록은 동의로 세지 않는다', () => {
    const records = REQUIRED_PURPOSES.map((p) => granted(p));
    const revoked = [{ ...records[0], status: 'revoked' }, ...records.slice(1)];
    expect(missingRequiredConsents(revoked)).toEqual(['service_terms']);
  });

  it('🔒 거절한 기록도 동의가 아니다', () => {
    const records = REQUIRED_PURPOSES.map((p) => granted(p));
    const objected = [{ ...records[0], status: 'objected' }, ...records.slice(1)];
    expect(missingRequiredConsents(objected)).toEqual(['service_terms']);
  });

  it('🔒 옛 버전 동의는 개정 문안에 대한 동의가 아니다 — 다시 물어야 한다', () => {
    const old = REQUIRED_PURPOSES.map((p) => granted(p, 'draft-2026-01-01'));
    expect(missingRequiredConsents(old)).toEqual(REQUIRED_PURPOSES);
  });

  it('선택 항목 미동의는 진행을 막지 않는다', () => {
    const records = REQUIRED_PURPOSES.map((p) => granted(p));
    expect(consentSatisfied([...records, { purpose: 'marketing_messages', version: CONSENT_VERSION, status: 'objected' }])).toBe(true);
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

describe('consentSubmission', () => {
  it('🔒 필수가 빠지면 아무것도 보내지 않는다 — 반쯤 동의한 사용자를 만들지 않는다', () => {
    expect(consentSubmission(new Set(['service_terms']))).toBeNull();
  });

  it('🔒 미동의한 선택 항목도 `objected` 로 남긴다 — "묻지 않음"과 구분해야 한다', () => {
    const body = consentSubmission(ALL_REQUIRED);
    expect(body).not.toBeNull();
    expect(body).toHaveLength(CONSENT_TERMS.length);
    const marketing = body?.find((item) => item.purpose === 'marketing_messages');
    expect(marketing?.status).toBe('objected');
  });

  it('동의한 항목은 granted 로, 채널·버전이 함께 실린다', () => {
    const body = consentSubmission(new Set([...ALL_REQUIRED, 'marketing_messages']));
    expect(body?.every((item) => item.channel === 'web' && item.version === CONSENT_VERSION)).toBe(
      true,
    );
    expect(body?.every((item) => item.status === 'granted')).toBe(true);
  });

  it('🔒 제출한 그대로가 충족 판정을 통과한다 (왕복 일관성)', () => {
    // 보낸 것과 세는 것이 어긋나면 동의를 마친 사용자가 같은 화면에 다시 갇힌다.
    const body = consentSubmission(ALL_REQUIRED);
    expect(consentSatisfied(body ?? [])).toBe(true);
  });
});
