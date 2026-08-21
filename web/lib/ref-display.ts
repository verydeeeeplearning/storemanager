/**
 * `<종류>:<식별자>` 참조를 **읽히게** 쪼갠다 (PLAN_54 C1 Phase 2).
 *
 * 🔴 케이스 상세의 "확정 사실"·"근거" 칸이 이렇게 떠 있었다 (2026-08-21 실측):
 *
 *        evidence:cheongsolro9-demo:margin-chilgok
 *
 * 🔒 **ref 를 지우지 않는다.** 추적 가능하다는 것이 이 화면의 주장이고, 시연 시나리오
 *    S2 가 그것을 가리킨다. 감추면 주장이 사라진다.
 *
 * ⇒ 그래서 **지우지 말고 쪼갠다.** 앞의 종류만 사람 말로 옮기고 뒤의 식별자는 그대로
 *    남긴다 — 읽을 문장과 추적할 토큰을 둘 다 준다.
 *
 * 🔒 **모르는 종류는 원문을 통째로 남긴다.** 종류 어휘는 계약이 넓어(`src/` 에만 30종
 *    이상) 전수 번역이 현실적이지 않고, 전수를 시도하면 목록이 곧 낡아 **틀린 번역**이
 *    붙는다. 틀린 한글은 읽히지 않는 영문보다 나쁘다.
 */

/** 케이스 상세에 실제로 도달하는 종류들. 🔒 넓히려면 도달 근거를 함께 확인한다. */
const REF_KIND_LABEL: Record<string, string> = {
  evidence: '근거',
  decision: '결정 기록',
  fact: '확인된 사실',
  audit: '감사 기록',
  event: '사건',
  execution: '실행 기록',
  attestation: '사람 확인',
  incident: '사고',
  'customer-case': '고객 문의',
  'manual-check': '수기 점검',
  'attendance-correction': '근태 정정',
  'delegation-policy': '위임 정책',
  'campaign-opportunity': '캠페인 기회',
  'grant-dossier': '지원사업 준비 서류',
  'order-proposal': '발주안',
  seed: '초기 데이터',
};

export type RefDisplay = {
  /** 사람 말로 옮긴 종류. 모르면 `null` — 그때는 `token` 이 원문 전체다. */
  readonly kind: string | null;
  /** 추적용 토큰. 🔒 항상 원문의 일부이거나 원문 그대로다 — 지어내지 않는다. */
  readonly token: string;
};

export function refDisplay(ref: string): RefDisplay {
  const separator = ref.indexOf(':');
  if (separator <= 0) return { kind: null, token: ref };

  const kind = ref.slice(0, separator);
  const rest = ref.slice(separator + 1);
  const label = REF_KIND_LABEL[kind];
  // 🔒 모르는 종류일 때 `rest` 만 남기면 **무엇의 식별자인지** 사라진다. 원문을 둔다.
  if (!label || rest.length === 0) return { kind: null, token: ref };
  return { kind: label, token: rest };
}

/** 🔒 센서가 대조하는 표면 — 여기서 재구성하지 않고 **위 상수를 그대로** 내보낸다. */
export const REF_KIND_LABEL_FOR_TEST = REF_KIND_LABEL;
