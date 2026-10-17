/**
 * 쓰기 응답을 읽는 **한 자리** (PLAN_54 x1).
 *
 * ## 왜 이 모듈인가
 *
 * 🔴 이 레포의 쓰기 응답은 **봉투가 두 종류**다. 대부분은 `{item: …}` 인데 기능 봉투
 *    (`FeatureEnvelopeDTO` 계열 — 준비실 7경로·점검 세션 8경로)는 `{data: …}` 다.
 *    그런데 성공 판정 함수는 하나였고 그것이 `item` 만 봤다.
 *
 * 🔴 그 결과가 나쁜 이유는 **성공이 실패로 보이기 때문**이다. 백엔드는 201 로 만들어
 *    놓고, 화면은 "기록하지 못했습니다. 잠시 후 다시 시도해 주세요." 를 띄운다. 그리고
 *    그 "잠시 후" 는 오지 않는다 — 생성은 `request_hash` 로 멱등이라 다시 눌러도 같은
 *    200 이 오고, 화면은 또 실패라고 말한다. 준비실은 만들어지는데 아무도 들어갈 수
 *    없는 상태가 된다(실측 2026-08-23, C9 Phase 6 에서 내가 만든 결함).
 *
 * 🔒 그래서 봉투를 **인자로 받는다.** 기본값을 주지 않는 것이 요점이다 — 기본값이 있으면
 *    새 호출자는 아무것도 고르지 않고도 컴파일되고, 고르지 않은 것과 맞게 고른 것이
 *    코드에서 구별되지 않는다([[hard-fail-default-needs-a-supplier]]).
 *
 * 🔒 상태 코드 해석은 [[permanent-block-vs-transient-failure]] 를 따른다 — 영구 차단
 *    (403·503 게이트·409)과 일시 장애를 접지 않는다. 접으면 점주는 될 때까지 누른다.
 */

/**
 * 실패를 **그 화면의 말로** 하기 위한 주어 서술자.
 *
 * 🔴 이것이 없을 때 무슨 일이 났나: 화면 6장이 남의 문장을 빌려 썼다. 고객 응대·홍보
 *    계획 4장이 `incidentActionCopy` 를 불러 *"이 매장의 **사고를** 변경할 권한이
 *    없습니다"* 라고 했고, 준비실 2장이 `orderActionCopy` 를 불러 *"그 사이에
 *    **발주안이** 바뀌었습니다"* 라고 했다. 문장은 문법적으로 멀쩡해서 렌더도 되고
 *    테스트도 통과한다 — 점주만 자기가 무엇을 하다 막혔는지 알 수 없다.
 *
 * 🔒 조사를 계산하지 않고 **어절째** 싣는다(`'발주안이'` · `'발주안을'`). 받침으로
 *    조사를 고르는 트릭은 한글이 아닌 꼬리(영문·숫자·기호)에서 조용히 틀린다.
 */
export type WriteSubject = {
  /** "그 사이에 __ 바뀌었습니다" — 조사까지. */
  readonly changed: string;
  /** "화면을 새로 고쳐 __ 확인한 뒤" — 조사까지. */
  readonly recheck: string;
  /** "다시 __해 주세요" — `'시도'` · `'저장'`. */
  readonly retry: string;
  /** "이 매장의 __ 변경할 권한이 없습니다" — 조사까지. */
  readonly object: string;
  /** "__ 기능이 아직 열리지 않았습니다". */
  readonly feature: string;
  /** "__하지 못했습니다" — `'기록'` · `'저장'` · `'처리'`. */
  readonly failedVerb: string;
};

/**
 * 이 제품의 쓰기 주어 전부. 🔒 **여기 밖에서 서술자를 만들지 않는다** — 등록부를
 * 우회하면 아래 규칙(영구 차단에 "잠시 후" 금지)을 도는 문장이 생긴다.
 * `test/harness/test_write_envelope_parity.py` 가 그 우회를 막는다.
 */
export const WRITE_SUBJECTS = {
  forecast: {
    changed: '예측 평가가', recheck: '현재 평가를', retry: '저장',
    object: '예측 평가를', feature: '수요 예측', failedVerb: '저장',
  },
  member: {
    changed: '구성원 소속이',
    recheck: '현재 소속을',
    retry: '시도',
    object: '구성원 소속을',
    feature: '구성원 관리',
    failedVerb: '처리',
  },
  // 🔴 PLAN_57 Phase 4 — 점검 사진 판정. 409 는 대개 *"누가 먼저 판정했다"* 이므로
  //    다시 읽으라고 말하는 것이 맞다(재시도가 아니라).
  manualCheck: {
    changed: '점검 판정이',
    recheck: '지금 판정을',
    retry: '판정',
    object: '점검을',
    feature: '점검 판정',
    failedVerb: '판정',
  },
  incident: {
    changed: '사고 상태가',
    recheck: '지금 상태를',
    retry: '시도',
    object: '사고를',
    feature: '사고 처리',
    failedVerb: '처리',
  },
  order: {
    changed: '발주안이',
    recheck: '지금 판을',
    retry: '시도',
    object: '발주안을',
    feature: '발주',
    failedVerb: '기록',
  },
  // 🔴 이 화면에서 409 는 대개 **정책 버전**이다 — 새로 고치면 지금 버전을 다시 읽는다.
  inventory: {
    changed: '발주 정책이',
    recheck: '지금 값을',
    retry: '저장',
    object: '재고를',
    feature: '재고·발주',
    failedVerb: '저장',
  },
  customer: {
    changed: '응대 상태가',
    recheck: '지금 상태를',
    retry: '시도',
    object: '고객 응대를',
    feature: '고객 응대',
    failedVerb: '기록',
  },
  campaign: {
    changed: '홍보 계획이',
    recheck: '지금 계획을',
    retry: '시도',
    object: '홍보 계획을',
    feature: '홍보',
    failedVerb: '기록',
  },
  dossier: {
    changed: '준비 상태가',
    recheck: '지금 상태를',
    retry: '시도',
    object: '지원사업 준비를',
    feature: '지원사업 서류 준비',
    failedVerb: '기록',
  },
  dossierStart: {
    changed: '공고가',
    recheck: '지금 공고를',
    retry: '시도',
    object: '지원사업 준비를',
    feature: '지원사업 서류 준비',
    failedVerb: '시작',
  },
  // PLAN_71 P71-F030 후보 3 - 공고 요건 확인. 409 는 대개 *"그 사이 공고가 개정됐다"* 이므로
  // 새 원문을 다시 읽고 확인하라고 말하는 것이 맞다. 403 은 역할이라 기다려도 풀리지 않는다.
  requirementConfirm: {
    changed: '공고가',
    recheck: '지금 공고 원문을',
    retry: '확인',
    object: '공고 요건 확인을',
    feature: '지원사업 요건 확인',
    failedVerb: '기록',
  },
  // 🔴 PLAN_61 P6.13 — 운영 기준 확인·철회. 여기서 403 은 **역할**이다(감사자·직원은
  //    기준을 세울 수 없다) — ✓ 하나가 차단 권한을 만들기 때문이다. 기다려서 풀리지
  //    않으므로 "잠시 후" 를 붙이면 안 되는 대표적인 자리다.
  standard: {
    changed: '기준이',
    recheck: '지금 기준을',
    retry: '시도',
    object: '기준을',
    feature: '기준 확인',
    failedVerb: '기록',
  },
  // 🔴 PLAN_61 P8.4 — 자율도 승급. 409 는 대개 *"누가 먼저 정했다"* 이므로 다시 읽으라고
  //    말하는 것이 맞다. 그리고 이것은 저장이 아니라 **권한 위임**이다.
  autonomy: {
    changed: '맡기는 범위가',
    recheck: '지금 상태를',
    retry: '시도',
    object: '맡기는 범위를',
    feature: '자율도 조절',
    failedVerb: '기록',
  },
} as const satisfies Record<string, WriteSubject>;

/**
 * 결과 → 점주에게 할 말.
 *
 * 🔒 **영구 차단에 "잠시 후" 를 붙이지 않는다.** 권한 없음·기능 미개방·판 충돌은 기다려서
 *    풀리지 않는다 — 그렇게 말하면 점주는 될 때까지 누른다
 *    ([[permanent-block-vs-transient-failure]]). 이 규칙이 한 자리에 있는 것이 이 함수의
 *    존재 이유다. 문장을 화면마다 손으로 쓰면 규칙도 화면마다 다시 지켜야 한다.
 */
export function writeCopy(outcome: WriteOutcome, subject: WriteSubject): string {
  switch (outcome.kind) {
    case 'applied':
      return '';
    case 'conflict':
      return (
        `그 사이에 ${subject.changed} 바뀌었습니다. `
        + `화면을 새로 고쳐 ${subject.recheck} 확인한 뒤 다시 ${subject.retry}해 주세요.`
      );
    case 'denied':
      return `이 매장의 ${subject.object} 변경할 권한이 없습니다.`;
    case 'gated':
      return `${subject.feature} 기능이 아직 열리지 않았습니다. 기다린다고 열리지는 않습니다.`;
    case 'invalid':
      return '입력한 내용을 다시 확인해 주세요.';
    case 'failed':
      return `${subject.failedVerb}하지 못했습니다. 잠시 후 다시 시도해 주세요.`;
  }
}

/**
 * 성공한 결과가 응답 봉투의 **어느 칸**에 들어 있는가.
 *
 * - `item` — `{"status": …, "item": …}`. 이 제품의 다수.
 * - `data` — 기능 봉투(`FeatureEnvelopeDTO` 파생). 준비실·점검 세션.
 * - `bare` — **칸이 없다.** DTO 가 곧 응답이다(`CampaignPlanDTO`·`FactResponseMutationDTO`).
 *
 * 🔴 `bare` 를 뒤늦게 알았다. 그전에는 발송안 화면이 `|| response.status === 201` 로
 *    판정을 우회하고 있었고 — 그 한 줄이 *"여기 봉투가 다르다"* 는 사실을 코드에서
 *    지웠다 — 사실 확인 답변 화면은 우회조차 없어서 **성공할 때마다 실패라고** 말했다.
 */
export type WriteEnvelope = 'item' | 'data' | 'bare';

export type WriteOutcome =
  | { readonly kind: 'applied' }
  | { readonly kind: 'conflict' }
  | { readonly kind: 'denied' }
  | { readonly kind: 'gated' }
  | { readonly kind: 'invalid' }
  | { readonly kind: 'failed' };

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/**
 * 쓰기 한 번의 결과.
 *
 * 🔒 2xx 라도 봉투에 **바뀐 것이 없으면** 성공으로 읽지 않는다 — 화면을 새로 그릴 근거가
 *    없기 때문이다. 그 판정의 열쇠가 `envelope` 다.
 */
export function writeOutcome(
  status: number,
  payload: unknown,
  envelope: WriteEnvelope,
): WriteOutcome {
  const body = record(payload);
  if (status === 200 || status === 201) {
    // 🔒 `bare` 는 본문 자체가 결과다. 그래도 **객체는 요구한다** — 빈 본문·배열·null 을
    //    성공으로 읽으면 화면을 새로 그릴 근거 없이 성공이라고 말하게 된다.
    const result = envelope === 'bare' ? body : body?.[envelope];
    return record(result) ? { kind: 'applied' } : { kind: 'failed' };
  }
  if (status === 403) return { kind: 'denied' };
  if (status === 503 && typeof body?.featureFlag === 'string') return { kind: 'gated' };
  if (status === 409) return { kind: 'conflict' };
  if (status === 400 || status === 422) return { kind: 'invalid' };
  return { kind: 'failed' };
}
