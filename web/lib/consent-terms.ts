/**
 * 가입 동의의 목적 식별자와 화면 라벨. 아래 설명은 초안이며 승인 문안이 아니다.
 * 실제 동의 폼과 진입 게이트는 backend consent_term_revisions의 승인된 문안,
 * version, digest와 immutable event를 대조한다(`consent-contract.ts`).
 * 이 파일의 legacy `CONSENT_VERSION` 은 승인 문안의 공급원이 아니다.
 */

/**
 * 🔒 `draft-` 접두사는 장식이 아니다 — 확정 약관이 아직 없다는 사실을 버전 문자열이 스스로
 *    말한다(`consent-terms.test.ts` 가 고정한다). 확정 문안이 오면 `2026-09-01` 처럼
 *    접두사 없이 바꾸고 그 시험도 함께 바꾼다.
 */
export const CONSENT_VERSION = 'draft-2026-08-17';

export type ConsentTerm = {
  /** 백엔드 `purpose`. 🔒 한 번 쓰면 바꾸지 않는다 — 과거 기록과 짝이 어긋난다. */
  readonly purpose: string;
  readonly label: string;
  readonly required: boolean;
  readonly detail: string;
};

export const CONSENT_TERMS: readonly ConsentTerm[] = [
  {
    purpose: 'service_terms',
    label: '서비스 이용약관',
    required: true,
    detail: '서비스 이용 조건과 회원의 권리·의무',
  },
  {
    purpose: 'privacy_collection',
    label: '개인정보 수집·이용 동의',
    required: true,
    detail: '이름 · 연락처 · 가입 채널 식별자 — 목적: 계정 관리와 서비스 제공',
  },
  {
    purpose: 'age_14_or_over',
    label: '만 14세 이상입니다',
    required: true,
    detail: '만 14세 미만은 가입할 수 없습니다',
  },
  {
    purpose: 'marketing_messages',
    label: '마케팅 정보 수신',
    required: false,
    // 🔒 선택 항목이 무엇을 막지 **않는지** 말한다. 말하지 않으면 사용자는 필요해서
    //    묻는 줄 알고 동의한다 — 그것은 동의가 아니라 오해다.
    detail: '동의하지 않아도 모든 기능을 사용할 수 있습니다 · 설정에서 언제든 변경',
  },
];

export const REQUIRED_PURPOSES: readonly string[] = CONSENT_TERMS.filter(
  (term) => term.required,
).map((term) => term.purpose);

export type ConsentRecord = {
  readonly purpose: string;
  readonly version: string;
  readonly status: string;
};

/** 체크 상태로 제출이 가능한가 — 필수가 전부 켜져야 한다. */
export function canSubmitConsent(accepted: ReadonlySet<string>): boolean {
  return REQUIRED_PURPOSES.every((purpose) => accepted.has(purpose));
}
