/**
 * 정산 상태 어휘 (PLAN_54 C4 Phase 4).
 *
 * ## 🔴 무엇이 있었나 (C4 Phase 1 측정, 2026-08-22)
 *
 * `BillingState` 는 계약에 5개인데 결제 화면이 가르는 것은 `PAYMENT_ACTIVE` **하나**였다.
 * 나머지 넷이 `active ? … : …` 한 갈래로 접혀, **연체·해지·카드거절** 상태의 점주가
 * *한 번도 결제한 적 없는 신규 점주와 같은 안내*를 받았다:
 *
 *     "결제를 등록하면 매장 등록이 확정되고 마진·재고·지원사업 기능이 열립니다."
 *
 * 연체 점주에게 이 문장은 **이미 한 일을 하라는 말**이고, 정작 알려야 할 것(곧 잠긴다 ·
 * 카드가 거절됐다 · 재개해야 한다)은 한 글자도 나오지 않는다. C3 Phase 1 의
 * *게이트 ≠ 장애 ≠ 권한* 과 같은 병이다.
 *
 * ## 이 파일이 나누는 두 축
 *
 * | | 뜻 |
 * |---|---|
 * | `what` | **지금 무슨 상태인가** — 점주가 읽고 자기 처지를 아는 문장 |
 * | `canRegister` | **점주가 지금 할 수 있는 일이 있는가** |
 *
 * 🔒 둘을 뭉치면 *기다리면 되는 상태*에 버튼이 붙는다. 누른 사람은 두 번 낸 줄 안다.
 */

export const BILLING_STATES = [
  'PAYMENT_PENDING',
  'PAYMENT_ACTIVE',
  'PAYMENT_DECLINED',
  'PAST_DUE',
  'CANCELLED',
] as const;

export type BillingTone = 'done' | 'warn' | 'error' | 'sys';

export type BillingView = {
  readonly label: string;
  readonly tone: BillingTone;
  /** 지금 무슨 상태인지. 점주가 읽고 **자기 처지를** 아는 문장. */
  readonly what: string;
  /** 결제수단을 등록·교체하는 행동이 지금 의미가 있는가. */
  readonly canRegister: boolean;
  /**
   * 지금 구독을 해지할 수 있는가.
   *
   * 🔴 **`canRegister` 를 이 자리에 빌려 쓰고 있었다** (2026-08-27 리메디에이션).
   *    두 질문은 정반대다 — 등록할 일이 있다는 것은 *구독이 성치 않다*는 뜻이고,
   *    해지할 일이 있다는 것은 *구독이 살아 있다*는 뜻이다. 하나로 묶은 결과
   *    `PAYMENT_ACTIVE` 점주에게 해지 버튼이 **한 번도 보이지 않았다**. 거절·연체
   *    상태에서만 보였으니, 정작 필요한 자리에서만 없었던 셈이다.
   */
  readonly canCancel: boolean;
  /**
   * 결제수단(카드)만 바꿀 수 있는가. 결제가 활성인 점주에게만 열린다.
   *
   * 🔒 활성이 아닌 상태의 점주는 '결제수단 변경'이 아니라 구독 등록(가입·재개)을 한다.
   *    활성 구독의 카드 교체를 구독 등록으로 보내면 구독 revision이 계약 변경으로 올라가
   *    이미 승인된 청구 주기가 전송되지 못하므로, 두 요청을 화면에서 가른다.
   */
  readonly canChangeMethod: boolean;
  /**
   * 다음 청구 일정이 의미 있는 상태인가. `active`는 일정이 있을 수 있고, `ended`는 해지되어
   * 청구 예정이 없으며, `inactive`는 결제가 활성이 아니라 일정이 해당 없다.
   */
  readonly schedule: 'active' | 'ended' | 'inactive';
};

/**
 * 해지를 받을 수 있는 상태 — **여집합으로** 센다.
 *
 * 🔒 정본은 도메인 전이표다(`src/domain/entities/onboarding.py` 의 `_BILLING`):
 *    `CANCEL_SUBSCRIPTION` 은 `CANCELLED` 를 뺀 넷에서 받고, `CANCELLED` 는 종단이라
 *    되살리려면 새 구독을 만든다. 그 표와 이 목록의 일치는
 *    `test/harness/test_contract_enum_label_parity.py` 가 상시 대조한다 —
 *    경계를 넘는 계약이므로 양쪽에 닿는 언어(Python)가 잰다.
 *
 * 🔒 **관측한 값을 적어 두지 않는다.** 넷을 손으로 나열하면 여섯 번째 상태가 생겼을 때
 *    조용히 빠지고, 그 누락은 "해지가 안 된다" 로만 보인다([[sync-list-cannot-count-itself]]).
 */
export const CANCELLABLE_STATES: readonly string[] = BILLING_STATES.filter(
  (state) => state !== 'CANCELLED',
);

/** 상태별 어휘 — 해지 가능 여부는 여기 적지 않는다(위 여집합이 소유한다). */
type BillingVocabulary = Omit<BillingView, 'canCancel' | 'canChangeMethod' | 'schedule'>;

const UNKNOWN: BillingVocabulary = {
  label: '상태 미확인',
  tone: 'sys',
  what: '결제 상태를 확인하지 못했습니다. 잠시 뒤 다시 열어 주세요.',
  // 🔒 모르는 상태에서 결제를 권하지 않는다 — 이미 낸 사람일 수 있다.
  canRegister: false,
};

/**
 * 상태 → 화면 어휘.
 *
 * 🔒 **`switch` 가 아니라 표다.** 백엔드 `BillingState` 와의 대조를
 *    `test/harness/test_contract_enum_label_parity.py` 가 상시 수행하는데, 그 센서는
 *    `Record<string, …>` 를 읽는다. 표로 두면 계약이 늘 때 **여기가 먼저 빨개진다.**
 */
const BILLING_VIEW: Record<string, BillingVocabulary> = {
  PAYMENT_ACTIVE: {
    label: '결제 등록됨',
    tone: 'done',
    what: '결제가 등록돼 있습니다.',
    canRegister: false,
  },
  PAYMENT_PENDING: {
    // 🔒 이 상태는 처음 등록 전에도, 카드 등록 요청을 처리하거나 결제사 응답을 받지 못한 동안에도 유지된다
    //    (백엔드 onboarding.py). 그래서 등록 여부를 단정하지 않고, 진행 중이라고도 말하지 않는다(F14, R7, R10).
    //    카드 등록 결과를 확인하는 중이면 BillingPanel이 따로 알린다.
    label: '결제 대기',
    tone: 'sys',
    what: '결제 등록이 아직 확인되지 않았습니다. 확인되면 이 화면에 반영됩니다.',
    // ⚠️ 기다리면 되는 상태에 버튼을 주면, 누른 사람은 두 번 낸 줄 안다.
    canRegister: false,
  },
  PAYMENT_DECLINED: {
    label: '결제 거절됨',
    tone: 'error',
    // 🔒 거절과 장애는 다르다. 거절은 **점주가 고칠 수 있다** — 그 사실을 말한다.
    what: '카드가 거절됐습니다. 다른 카드로 다시 등록해 주세요.',
    canRegister: true,
  },
  PAST_DUE: {
    label: '결제 연체',
    tone: 'warn',
    // 🔴 이 사람은 **이미 등록했다.** "등록하면 열립니다" 는 이미 한 일을 하라는 말이다.
    // 🔒 [P3] 잠금이지 삭제가 아니다 — 무엇이 어떻게 되는지 그대로 말한다.
    what: '결제가 밀렸습니다. 결제수단을 갱신하지 않으면 기능이 잠깁니다. 기록은 지워지지 않습니다.',
    canRegister: true,
  },
  CANCELLED: {
    label: '해지됨',
    tone: 'warn',
    what: '구독이 해지됐습니다. 기록은 그대로 보관돼 있고, 다시 등록하면 이어서 쓸 수 있습니다.',
    canRegister: true,
  },
};

/**
 * 상태 하나를 화면이 쓸 수 있는 형태로.
 *
 * 🔒 **모르는 상태를 한쪽으로 접지 않는다.** 새 값이 생겼을 때 "결제됨" 으로 떨어뜨리면
 *    잠긴 사람이 열린 줄 알고, "미결제" 로 떨어뜨리면 낸 사람이 또 내려 한다. 모르면
 *    모른다고 말한다 — 못생겼지만 거짓말은 아니다(`store-detail.stageOf` 와 같은 규칙).
 */
export function billingView(state: string, billableStores: number): BillingView {
  const vocabulary = BILLING_VIEW[state] ?? { ...UNKNOWN, label: state || UNKNOWN.label };
  // 🔒 **모르는 상태는 해지도 권하지 않는다.** `CANCELLABLE_STATES` 가 계약의 다섯에서만
  //    나오므로, 처음 보는 값은 자동으로 `false` 다 — 지어낸 예외가 없다.
  const base: BillingView = {
    ...vocabulary,
    canCancel: CANCELLABLE_STATES.includes(state),
    canChangeMethod: state === 'PAYMENT_ACTIVE',
    schedule: state === 'PAYMENT_ACTIVE' ? 'active' : state === 'CANCELLED' ? 'ended' : 'inactive',
  };
  // 🔒 0곳을 "0곳" 이라 적지 않는다 — 아직 과금 대상이 없다는 것과 12곳은 다른 사실이다.
  if (state !== 'PAYMENT_ACTIVE' || billableStores <= 0) return base;
  return { ...base, what: `${base.what} 과금 대상 매장 ${billableStores}곳.` };
}

/** 아직 한 번도 등록한 적이 없는가 — 신규 안내(무엇이 열리는지)를 쓸 자리. */
export function isFirstRegistration(state: string): boolean {
  return state === 'PAYMENT_PENDING' || !BILLING_STATES.includes(state as never);
}
