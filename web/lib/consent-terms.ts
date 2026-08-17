/**
 * `B1a` 약관·개인정보 동의 — 항목 정의와 충족 판정
 * (스토리보드 `B1a` · `SPEC_화면_배선` §7.7 · `71` B7 · `51` §2).
 *
 * ## ⚠️ 문구는 개발 결정사항이 아니다
 *
 * `PLAN_25` W0.4 가 못박았다 — 동의 문구·범위는 외부 입력이다. 그래서 여기 있는 본문은
 * **초안**이고 그 사실이 `CONSENT_VERSION` 에 그대로 박혀 있다(`draft-` 접두사). 확정
 * 문안이 오면 이 파일 하나를 갈아 끼우고 버전을 올리면 된다 — 버전이 바뀌면 기존
 * 사용자에게 **자동으로 다시 노출**된다(아래 `missingRequiredConsents`).
 *
 * 🔒 **버전을 `1.0` 처럼 확정형으로 쓰지 않는다.** 그렇게 적으면 감사 기록에는 사용자가
 *    *확정된 약관에 동의했다*고 남는데 그 약관은 존재하지 않았다. 기록 자체가 자기
 *    상태를 말해야 한다.
 *
 * ## [D10] 이 지운 것
 *
 * 스토리보드는 *"본인인증(PASS)·사업자 정보는 매장 인증 단계에서 별도로 안내"* 를 달고
 * 있었다. PASS 본인인증·사업체 인증은 [D10] 으로 **전부 소멸**했으므로 옮기지 않는다.
 * 그 문구를 남기면 폐기한 흐름을 사용자에게 예고하게 된다.
 */

/**
 * 🔒 `draft-` 접두사는 장식이 아니다 — `isDraftTerms` 가 이것으로 판정하고 화면이 미확정
 *    배지를 띄운다. 확정 문안이 오면 `2026-09-01` 처럼 접두사 없이 바꾼다.
 */
export const CONSENT_VERSION = 'draft-2026-08-17';

/** 동의를 받은 경로. 백엔드 `channel` 로 그대로 간다. */
export const CONSENT_CHANNEL = 'web';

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

/** 확정 문안을 아직 받지 못한 상태인가. 화면이 이것으로 미확정 배지를 띄운다. */
export function isDraftTerms(version: string = CONSENT_VERSION): boolean {
  return version.startsWith('draft-');
}

export type ConsentRecord = {
  readonly purpose: string;
  readonly version: string;
  readonly status: string;
};

/**
 * 아직 받지 못한 **필수** 동의.
 *
 * 🔒 **`granted` 만 인정한다.** `objected`·`revoked` 는 "본 적 있다"이지 "동의했다"가
 *    아니다. 상태를 보지 않고 존재만 세면 철회한 사람이 동의한 것으로 남는다.
 *
 * 🔒 **버전이 같아야 한다.** 옛 버전 동의는 개정 문안에 대한 동의가 아니다. 이 한 줄이
 *    *"기존 사용자는 문구 개정 시에만 재노출"*(설계 entry)을 성립시킨다.
 */
export function missingRequiredConsents(
  records: readonly ConsentRecord[],
  version: string = CONSENT_VERSION,
): readonly string[] {
  const satisfied = new Set(
    records
      .filter((record) => record.status === 'granted' && record.version === version)
      .map((record) => record.purpose),
  );
  return REQUIRED_PURPOSES.filter((purpose) => !satisfied.has(purpose));
}

export function consentSatisfied(
  records: readonly ConsentRecord[],
  version: string = CONSENT_VERSION,
): boolean {
  return missingRequiredConsents(records, version).length === 0;
}

/** 체크 상태로 제출이 가능한가 — 필수가 전부 켜져야 한다. */
export function canSubmitConsent(accepted: ReadonlySet<string>): boolean {
  return REQUIRED_PURPOSES.every((purpose) => accepted.has(purpose));
}

export type ConsentSubmissionItem = {
  readonly purpose: string;
  readonly channel: string;
  readonly version: string;
  readonly status: 'granted' | 'objected';
};

/**
 * 제출 본문 — 화면의 체크 상태를 백엔드 계약으로 옮긴다.
 *
 * 🔒 **미동의한 선택 항목도 `objected` 로 기록한다.** 빼 버리면 "보고 거절했다"와 "묻지
 *    않았다"가 구분되지 않는다. 그 구분이 없으면 나중에 문안이 바뀌었을 때 누구에게 다시
 *    물어야 하는지 알 수 없고, 설정 화면(`E5c`)에도 켤 대상이 나타나지 않는다.
 *
 * 🔒 **필수가 하나라도 빠지면 아무것도 보내지 않는다.** 일부만 보내면 서버에는 "필수 2개만
 *    동의한 사용자"가 남고, 그 상태는 어느 화면도 해석하지 못한다.
 */
export function consentSubmission(
  accepted: ReadonlySet<string>,
  version: string = CONSENT_VERSION,
): readonly ConsentSubmissionItem[] | null {
  if (!canSubmitConsent(accepted)) return null;
  return CONSENT_TERMS.map((term) => ({
    purpose: term.purpose,
    channel: CONSENT_CHANNEL,
    version,
    status: accepted.has(term.purpose) ? ('granted' as const) : ('objected' as const),
  }));
}
