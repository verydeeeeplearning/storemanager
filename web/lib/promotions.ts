/**
 * 승급 검토함 — *"이 일을 에이전트에게 더 맡길까요?"* (`PLAN_61` P8.3/8.4).
 *
 * ## 🔴 이 화면이 실제로 무엇인가
 *
 * 백엔드 표는 `promotion_proposals` 이고 그 승인이 쓰는 것은 `autonomy_state(tenant_id,
 * capability, level)` 다 — **그 표에 쓰는 코드는 이것 하나뿐이다**(전 트리 확인).
 *
 * ⚠️ **그런데 그 표를 읽는 코드가 없다** (2026-10-08 PLAN_70 D-42, `src` 전체 확인).
 *    판정의 자율도는 `parts._autonomy_for` 가 정하는데, 그 함수가 읽는 `PolicySnapshot` 에는
 *    `autonomy_level` 필드 자체가 없어서 승인과 무관하게 언제나 기본값 `L3` 이다. 즉 승인은
 *    **기록만 되고 에이전트가 사람 확인 없이 판단하는 범위를 바꾸지 않는다.** 이전에 이 자리는
 *    "승급 승인이 곧 자율도 조절" 이라고 적었는데 그것은 쓰는 쪽만 보고 한 말이었다.
 *    읽는 쪽을 만들지는 PLAN_70 Phase 5 설계에서 다시 정한다(매니저는 레벨을 쓰지 않는다 —
 *    PLAN_70 §0.4 A8). 그때까지 화면은 `RECORD_ONLY_NOTE` 로 그 사실을 말한다.
 *
 * ## 🔒 내부 어휘를 화면에 내지 않는다
 *
 * DTO 는 `candidate_version`·`known_good_version`·`mutability_tier` 를 함께 준다. 그것은
 * **우리가 무엇을 바꾸는지**의 이름이지 점주가 정하는 것의 이름이 아니다. 점주가 정하는
 * 것은 하나다 — *"매번 확인할까, 맡길까."* 나머지는 화면에 내지 않는다.
 *
 * ⚠️ **자율성 사다리의 중간 이름을 짓지 않는다.** SPEC 이 이름을 준 것은 `L0(관찰)` 과
 *    `L4(오토파일럿)` 뿐이다(`TECH_SPEC.md:150`). L1·L2·L3 에 그럴듯한 한국어를 붙이면
 *    그것이 곧 제품 어휘가 되는데, 그건 코딩 에이전트가 정할 자리가 아니다
 *    ([[stale-design-artifact-trap]] — 코드가 어휘의 정본이다).
 *    대신 **경계 하나**만 말한다: `L3` 부터 확신이 높으면 스스로 판단하는 쪽이다
 *    (`judge_against_standard._MIN_AUTONOMY = L3` — 판정 코드가 이 값으로 분기한다).
 *    다만 지금은 승인이 그 레벨에 닿지 않으므로 문장은 **고르는 것**만 말하고 일이
 *    벌어졌다고 말하지 않는다.
 */

/**
 * 문장을 고르는 경계. 이 값부터 사람 확인 없이 판단하는 쪽이다.
 * 🔒 정본은 `judge_against_standard._MIN_AUTONOMY`. 승인이 이 경계를 실제로 움직이지는
 * 않는다(위 머리말 — `autonomy_state` 를 읽는 코드가 없다).
 */
export const SELF_JUDGING_FROM = 3;

export type PromotionStatus = 'pending' | 'approved' | 'rejected';

export interface PromotionRow {
  readonly id: string;
  readonly capability: string;
  readonly capabilityLabel: string;
  readonly fromLevel: number;
  readonly toLevel: number;
  readonly status: PromotionStatus;
  readonly decidedBy: string | null;
  readonly createdAt: string | null;
}

export interface PromotionsView {
  readonly pending: readonly PromotionRow[];
  readonly decided: readonly PromotionRow[];
}

/**
 * capability 코드 → 점주가 아는 이름.
 *
 * 🔒 **지어내지 않고 인용한다.** 각 줄의 출처는 `AGENTS.md`·`PLAN_00` 의 capability 표다.
 * ⚠️ 모르는 코드는 **코드 그대로** 보여 준다 — 그럴듯한 이름을 붙이면 점주가 엉뚱한
 *    기능의 자율도를 올린다. 빈칸보다 코드가 낫고, 코드보다 틀린 이름이 나쁘다.
 */
const CAPABILITY_LABELS: Readonly<Record<string, string>> = {
  'EXE-01': '점검',
  'MON-02': '마진',
  'MON-03': '지원사업',
  'PEO-01': '근무표',
  'PEO-02': '근태',
  'LAB-01': '노무',
};

export function capabilityLabel(capability: string): string {
  return CAPABILITY_LABELS[capability] ?? capability;
}

/**
 * 이 승급이 무엇을 바꾸는가 — **한 문장.**
 *
 * 🥇 레벨 숫자를 보여 주지 않는다. `L2 → L3` 는 우리 어휘지 점주의 것이 아니다.
 *    점주가 아는 것은 *"매번 내가 봐야 하나"* 뿐이다.
 *
 * 🔴 **일이 벌어졌다고 말하지 않고 점주가 무엇을 고르는지만 말한다** (2026-10-08 PLAN_70 D-42).
 *    종전 문장은 "맡깁니다", "범위가 넓어집니다", "이미 켜져 있습니다" 였는데 승인은 기록만
 *    되므로(`RECORD_ONLY_NOTE`) 그 문장들은 사실이 아니었다.
 */
export function promotionSentence(row: PromotionRow): string {
  const crossesLine = row.fromLevel < SELF_JUDGING_FROM && row.toLevel >= SELF_JUDGING_FROM;
  if (crossesLine) {
    return `${row.capabilityLabel} 판단을 매번 확인하지 않고 에이전트에게 맡기는 쪽을 고릅니다. 확신이 낮을 때 물어보는 것은 그대로입니다.`;
  }
  if (row.toLevel < SELF_JUDGING_FROM) {
    return `${row.capabilityLabel} 은 계속 매번 확인합니다. 에이전트가 맡는 범위만 넓히는 선택입니다.`;
  }
  return `${row.capabilityLabel} 에서 에이전트가 맡는 범위를 더 넓히는 선택입니다.`;
}

/**
 * 🔴 승인이 지금은 **기록만 된다**고 말한다 (2026-10-08 PLAN_70 D-42).
 *
 * 승인이 쓰는 `autonomy_state` 를 읽는 코드가 없어서, 맡기기로 해도 에이전트가 사람 확인 없이
 * 판단하는 범위는 바뀌지 않는다. 종전에는 이 자리에 *"켠 뒤에도 언제든 되돌릴 수 있습니다"* 가
 * 있었는데, 켜지는 것이 없으므로 그 안심도 근거가 없었다. 읽는 쪽이 생기면(PLAN_70 Phase 5)
 * 이 문장과 `promotions.test.ts` 의 대응 시험을 함께 고친다.
 */
export const RECORD_ONLY_NOTE =
  '지금은 이 선택이 기록만 됩니다. 맡기기로 해도 에이전트가 사람 확인 없이 판단하는 범위는 바뀌지 않습니다.';

export const STATUS_LABELS: Readonly<Record<PromotionStatus, string>> = {
  pending: '기다리는 중',
  approved: '맡기기로 함',
  rejected: '맡기지 않기로 함',
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function levelOf(value: unknown): number | null {
  // 백엔드는 `"L2"` 로 준다. 🔒 숫자만 뽑되 **모양이 아니면 버린다** — `parseInt` 로
  //    느슨하게 읽으면 `"Lx"` 가 `NaN` 이 되어 비교가 조용히 언제나 거짓이 된다.
  if (typeof value !== 'string' || !/^L[0-4]$/.test(value)) return null;
  return Number(value.slice(1));
}

function statusOf(value: unknown): PromotionStatus | null {
  return value === 'pending' || value === 'approved' || value === 'rejected' ? value : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function toRow(value: unknown): PromotionRow | null {
  const body = record(value);
  if (body === null) return null;
  const id = text(body.id);
  const capability = text(body.capability);
  const fromLevel = levelOf(body.from_level);
  const toLevel = levelOf(body.to_level);
  const status = statusOf(body.status);
  // 🔴 하나라도 없으면 **그 행을 버린다.** 부분적으로 그린 행은 *"어느 일을 얼마나
  //    맡길지"* 를 말하지 못하는데, 화면에서는 다른 행과 똑같이 생겼다.
  if (id === null || capability === null || fromLevel === null || toLevel === null) return null;
  if (status === null) return null;
  return {
    id,
    capability,
    capabilityLabel: capabilityLabel(capability),
    fromLevel,
    toLevel,
    status,
    decidedBy: text(body.decided_by),
    createdAt: text(body.created_at),
  };
}

/**
 * 백엔드 응답 → 화면이 읽는 모양.
 *
 * ⚠️ **기다리는 것과 결정된 것을 가른다.** 한 목록에 섞으면 점주가 이미 정한 것을 다시
 *    보고 또 정하려 한다 — 그리고 그 재결정은 백엔드가 거부하므로 *"버튼이 안 먹는다"* 로
 *    보인다.
 */
export function parsePromotions(payload: unknown): PromotionsView {
  const body = record(payload);
  const items = Array.isArray(body?.items) ? body.items : [];
  const rows = items.map(toRow).filter((row): row is PromotionRow => row !== null);
  return {
    pending: rows.filter((row) => row.status === 'pending'),
    decided: rows.filter((row) => row.status !== 'pending'),
  };
}

export type LoadOutcome =
  | { kind: 'ok' }
  | { kind: 'gated'; message: string }
  | { kind: 'denied'; message: string }
  | { kind: 'failed'; message: string };

/**
 * 🔴 **영구 차단과 일시 장애를 가른다.** 이 레포가 이미 겪은 결함이다 — 기능이 꺼져
 * 있는데 *"잠시 후 다시"* 를 말하면 그 잠시 후는 오지 않는다
 * ([[permanent-block-vs-transient-failure]]).
 */
export function loadOutcome(status: number, payload: unknown): LoadOutcome {
  if (status >= 200 && status < 300) return { kind: 'ok' };
  const body = record(payload);
  if (status === 503 && body !== null && Object.hasOwn(body, 'featureFlag')) {
    return { kind: 'gated', message: '이 기능이 아직 열리지 않았습니다.' };
  }
  if (status === 401 || status === 403) {
    return { kind: 'denied', message: '이 결정을 볼 권한이 없습니다. 점주 계정으로 로그인해 주세요.' };
  }
  return { kind: 'failed', message: '불러오지 못했습니다. 잠시 후 다시 시도해 주세요.' };
}

/** 결정 본문. 🔒 `reason` 은 거절할 때 특히 중요하다 — 왜 아닌지가 다음 판단의 재료다. */
export function decisionBody(decision: 'approve' | 'reject', reason: string) {
  return { decision, reason };
}
