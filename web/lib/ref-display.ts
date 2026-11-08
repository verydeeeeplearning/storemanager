/**
 * `<종류>:<식별자>` 참조를 **읽히게** 쪼갠다 (PLAN_54 C1 Phase 2).
 *
 * 🔴 케이스 상세의 "확정 사실"·"근거" 칸이 이렇게 떠 있었다 (2026-08-21 실측):
 *
 *        evidence:franchise-demo:margin-store-a
 *
 * 🔒 **ref 를 지우지 않는다.** 추적 가능하다는 것이 이 화면의 주장이다. 따라서 감추면
 *    주장이 사라진다.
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
  /*
    🔴 **아래 넷이 없어서 `확정 사실` 절이 `margin-snapshot:20b00c11-…` 를 통째로
       찍고 있었다** (리뷰 Z-01 · P1 — 26개 화면 중 마지막 은어였다). 종류를 모르면
       원문을 남기는 것이 이 파일의 규칙인데, 그 규칙이 옳으려면 **실제로 도달하는
       종류는 등재돼 있어야** 한다. 넷 다 `src/infrastructure/api/finance.py` 가
       만든다(`canonical_refs` · `evidence_refs`).
  */
  'margin-snapshot': '마진 계산 결과',
  'margin-exception': '마진 예외',
  menu_cost: '메뉴 원가 기록',
  sales: '판매 기록',
  'accepted-intent': '맡긴 업무 기록',
  'intent-command': '업무 접수 기록',
  'manager-agent-case-question': '매니저 질문 기록',
  'manager-run': '매니저 처리 기록',
};

/**
 * 화면에 **몇 글자까지** 보일 것인가.
 *
 * 🔴 36자 UUID 가 그대로 떠 있었고, 같은 참조가 두 패널에 중복돼 화면 하단 절반의
 *    주된 시각 요소였다(리뷰 Z-01).
 * 🔒 **지우지는 않는다.** 토큰이 하는 일은 ① 두 줄이 같은 것을 가리키는지 구별
 *    ② 지원 요청 시 대조 — 둘 다 앞 8자로 된다. 원문은 `full` 로 함께 돌려주고
 *    화면이 `title` 에 싣는다(리뷰가 제시한 처방 그대로).
 * ⚠️ UUID 모양일 때만 줄인다. `franchise-demo:margin-store-a` 처럼 이미 사람이
 *    읽는 토큰을 자르면 뜻이 사라진다.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SHORT = 8;

export type RefDisplay = {
  /** 사람 말로 옮긴 종류. 모르면 `null` — 그때는 `token` 이 원문 전체다. */
  readonly kind: string | null;
  /** 추적용 토큰. 🔒 항상 원문의 일부이거나 원문 그대로다 — 지어내지 않는다. */
  readonly token: string;

  /**
   * 줄이기 **전**의 식별자. 화면은 이것을 `title` 로 내린다 — 지우지 않고 접는다.
   *
   * ⚠️ `token` 과 같을 수도 있다(줄일 필요가 없었던 경우). 두 값을 따로 두는 이유는
   *    화면이 *무엇을 보이고 무엇을 접었는지* 를 스스로 알 필요가 없게 하는 것이다.
   */
  readonly full: string;
};

export function refDisplay(ref: string): RefDisplay {
  const separator = ref.indexOf(':');
  if (separator <= 0) return { kind: null, token: ref, full: ref };

  const kind = ref.slice(0, separator);
  const rest = ref.slice(separator + 1);
  const label = REF_KIND_LABEL[kind];
  // 🔒 모르는 종류일 때 `rest` 만 남기면 **무엇의 식별자인지** 사라진다. 원문을 둔다.
  if (!label || rest.length === 0) return { kind: null, token: ref, full: ref };
  return {
    kind: label,
    token: UUID.test(rest) ? rest.slice(0, SHORT) : rest,
    full: rest,
  };
}

/** 🔒 센서가 대조하는 표면 — 여기서 재구성하지 않고 **위 상수를 그대로** 내보낸다. */
export const REF_KIND_LABEL_FOR_TEST = REF_KIND_LABEL;
