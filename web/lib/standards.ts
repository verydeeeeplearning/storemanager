/**
 * 확인 카드 화면이 읽는 것과 **말하는 문장** (`PLAN_61` P6.4/6.6/6.13).
 *
 * ## 🔴 문장이 백엔드에 없는 이유
 *
 * API 는 사실만 준다(범위·표본 수·창·출처). 카피가 백엔드에 박히면 기획이 문구를 바꿀
 * 때마다 배포가 필요하고, 같은 사실이 화면마다 다른 말을 하게 된다.
 *
 * ## 🔒 *"임시"* 는 장식이 아니라 **성숙도 경계**다
 *
 * 확인 전(`confirmed=false`)은 M1 — 우리가 업종 기본값이나 관측에서 **추정한** 값이다.
 * 확인은 그것을 M2 로 올리고, 그때부터 제품이 그 기준으로 막을 수 있다. 그래서 표시는
 * 확인 전에만 붙는다 — 모든 줄에 붙으면 아무도 읽지 않는다(6.6 의 두 번째 단언).
 */

export type StandardObservation = {
  readonly lo: number;
  readonly hi: number;
  readonly samples: number;
  readonly windowDays: number;
  readonly metric: string;
};

/** 목록 한 줄 — 카드의 상위 집합이 아니라 **공통부**다. */
export type StandardRow = {
  readonly templateId: string;
  readonly templateVersion: number;
  readonly itemId: string;
  readonly label: string;
  readonly severityOnMiss: string;
  readonly defaultSource: string | null;
  readonly confirmed: boolean;
  readonly hasObservation: boolean;
};

export type StandardCard = {
  readonly templateId: string;
  readonly templateVersion: number;
  readonly itemId: string;
  readonly label: string;
  readonly severityOnMiss: string;
  readonly defaultSource: string | null;
  readonly missCount: number;
  readonly observation: StandardObservation | null;
};

export type StandardsView = {
  /** 🔴 `null` 은 **정상 상태**다 — 전부 확인했거나 아직 아무것도 없다. */
  readonly card: StandardCard | null;
  readonly standards: readonly StandardRow[];
};

export const PROVISIONAL_BADGE = '임시';

/** 🔒 표시가 붙는 조건은 하나뿐이다 — 아직 사람이 확인하지 않았다. */
export function isProvisional(row: { readonly confirmed: boolean }): boolean {
  return !row.confirmed;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function observation(value: unknown): StandardObservation | null {
  const body = record(value);
  if (!body) return null;
  const lo = count(body.lo);
  const hi = count(body.hi);
  const samples = count(body.samples);
  const windowDays = count(body.windowDays);
  const metric = text(body.metric);
  // 🔒 반쯤 온 관측은 **버린다.** 빠진 칸을 0 으로 메우면 화면이 "0~0분" 이라고 말하고,
  //    그 문장은 관측이 없다는 사실과 구별되지 않는다.
  if (lo === null || hi === null || samples === null || windowDays === null || !metric) {
    return null;
  }
  return { lo, hi, samples, windowDays, metric };
}

function row(value: unknown): StandardRow | null {
  const body = record(value);
  if (!body) return null;
  const templateId = text(body.templateId);
  const itemId = text(body.itemId);
  const label = text(body.label);
  const templateVersion = count(body.templateVersion);
  if (!templateId || !itemId || !label || templateVersion === null) return null;
  return {
    templateId,
    templateVersion,
    itemId,
    label,
    severityOnMiss: text(body.severityOnMiss) ?? 'info',
    defaultSource: text(body.defaultSource),
    confirmed: body.confirmed === true,
    hasObservation: body.hasObservation === true,
  };
}

function card(value: unknown): StandardCard | null {
  const body = record(value);
  if (!body) return null;
  const base = row(body);
  if (!base) return null;
  return {
    templateId: base.templateId,
    templateVersion: base.templateVersion,
    itemId: base.itemId,
    label: base.label,
    severityOnMiss: base.severityOnMiss,
    defaultSource: base.defaultSource,
    missCount: count(body.missCount) ?? 0,
    observation: observation(body.observation),
  };
}

/**
 * 응답 → 화면이 읽는 모양. 모양이 아니면 `null` 이고, 화면은 그것을 **일시 장애**로
 * 말한다 — 빈 목록으로 접으면 *"기준이 없다"* 와 구별되지 않는다.
 */
export function parseStandardsView(payload: unknown): StandardsView | null {
  const body = record(payload);
  if (!body || !Array.isArray(body.standards)) return null;
  // 🔒 한 줄이라도 모양이 아니면 통째로 버린다. 조용히 빼면 목록이 짧아진 것을
  //    아무도 모르고, 그 짧아짐이 곧 *"확인할 것이 없다"* 로 읽힌다.
  const standards: StandardRow[] = [];
  for (const item of body.standards) {
    const parsed = row(item);
    if (!parsed) return null;
    standards.push(parsed);
  }
  const absent = body.card === null || body.card === undefined;
  const parsedCard = absent ? null : card(body.card);
  // 🔴 **카드가 온 것과 카드가 없는 것은 다른 사실이다.** 모양이 아닌 카드를 `null` 로
  //    접으면 화면이 *"지금은 확인할 것이 없어요"* 라고 말하는데, 그 문장은 참이 아니다.
  if (!absent && parsedCard === null) return null;
  return { card: parsedCard, standards };
}

export type LoadOutcome =
  | { readonly kind: 'ok' }
  /** 🔴 **영구 차단** — 기다려서 열리지 않는다. "잠시 후" 를 붙이면 안 된다. */
  | { readonly kind: 'gated'; readonly message: string }
  | { readonly kind: 'denied'; readonly message: string }
  | { readonly kind: 'invalid'; readonly message: string }
  | { readonly kind: 'failed'; readonly message: string };

/**
 * 조회 한 번의 결과.
 *
 * 🔴 **영구 차단과 일시 장애를 접지 않는다.** 기능 플래그가 꺼진 503 에 *"잠시 후 다시"* 를
 *    붙이면 점주는 될 때까지 누른다 — 그 잠시 후는 오지 않는다
 *    ([[permanent-block-vs-transient-failure]]). 쓰기 쪽은 `useWriteAction` 이 이 판단을
 *    이미 하는데, 읽기 쪽에는 그 문이 없어 같은 실수를 다시 할 뻔했다.
 *
 * 🔒 선례는 `attendance-history.correctionOutcome` 이다 — 새 규칙이 아니라 같은 규칙이다.
 */
export function loadOutcome(status: number, payload: unknown): LoadOutcome {
  if (status >= 200 && status < 300) return { kind: 'ok' };
  const body = record(payload);
  if (status === 503 && body !== null && Object.hasOwn(body, 'featureFlag')) {
    return {
      kind: 'gated',
      message: '기준 확인 기능이 아직 열리지 않았습니다. 지금은 다른 기능을 이용해 주세요.',
    };
  }
  if (status === 403) {
    return { kind: 'denied', message: '이 매장의 기준을 볼 권한이 없습니다.' };
  }
  if (status === 400 || status === 422) {
    return { kind: 'invalid', message: '먼저 매장을 선택해 주세요.' };
  }
  return { kind: 'failed', message: '기준을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.' };
}

/** 확인 카드의 결정이 가리키는 **그 항목**. 셋(확인·거절·철회)이 같은 모양이다. */
export type StandardTarget = {
  readonly templateId: string;
  readonly templateVersion: number;
  readonly itemId: string;
};

/**
 * ✓/✗/철회가 보내는 본문.
 *
 * 🔴 **화면 안에서 손으로 조립하지 않는다.** 그러면 생산자(화면)와 소비자(BFF 검사기)가
 *    각자 자기 쪽 *"옳은 모양"* 을 들게 되고, 둘이 같은지는 아무도 묻지 않는다 — 이
 *    레포에서 근무표 초안 버튼이 실제로 그렇게 **한 번도 성공한 적이 없었다.**
 *    `bff-seam.test.ts` 가 이 함수와 검사기를 한 단언에서 만나게 한다.
 */
export function decisionBody(input: {
  readonly storeId: string;
  readonly target: StandardTarget;
}): Record<string, unknown> | null {
  const { storeId, target } = input;
  if (!storeId.trim() || !target.templateId.trim() || !target.itemId.trim()) return null;
  if (!Number.isInteger(target.templateVersion) || target.templateVersion < 1) return null;
  return {
    storeId,
    templateId: target.templateId,
    templateVersion: target.templateVersion,
    itemId: target.itemId,
  };
}

const MINUTES = 'minutes_from_due';
const CELSIUS = 'degrees_celsius';

/** `-12` → `12분 일찍` · `8` → `8분 늦게` · `0` → `제시간` */
function minuteWord(value: number): string {
  const rounded = Math.round(value);
  if (rounded === 0) return '제시간';
  return rounded < 0 ? `${-rounded}분 일찍` : `${rounded}분 늦게`;
}

function trim(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

/**
 * *"지난 30일 동안 24번을 봤습니다 …"* — 빈 폼 대신 내미는 그 한 문장.
 *
 * ⚠️ 모르는 단위는 **숨기지 않고** 숫자만 말한다. 조용히 빈 문장을 돌려주면 새 지표가
 *    생긴 날 화면에서 관측이 통째로 사라지고, 그것은 오류가 아니라 침묵으로 보인다.
 */
export function observationSentence(seen: StandardObservation): string {
  const lead = `지난 ${seen.windowDays}일 동안 ${seen.samples}번을 봤습니다.`;
  if (seen.metric === MINUTES) {
    return `${lead} 대부분 ${minuteWord(seen.lo)} ~ ${minuteWord(seen.hi)} 사이에 끝났습니다.`;
  }
  if (seen.metric === CELSIUS) {
    return `${lead} 대부분 ${trim(seen.lo)}~${trim(seen.hi)}℃ 사이였습니다.`;
  }
  return `${lead} 대부분 ${trim(seen.lo)}~${trim(seen.hi)} 사이였습니다.`;
}

/**
 * 이 기준이 **어디서 왔는지**.
 *
 * 🔒 업종 이름(`industry:cafe` → "카페")을 여기서 번역하지 않는다. 번역표를 웹에 두면
 *    카탈로그와 두 출처가 되고, 업종을 늘린 날 한쪽만 자라 화면이 슬러그를 그대로
 *    보여 준다([[list-agreement-is-not-correctness]]).
 */
export function sourceSentence(row: {
  readonly defaultSource: string | null;
  readonly hasObservation: boolean;
}): string {
  if (row.defaultSource && row.hasObservation) {
    return '업종 기본값으로 시작해, 이 매장 기록으로 다듬은 값입니다.';
  }
  if (row.defaultSource) {
    return '업종 기본값입니다. 아직 이 매장 기록으로 확인하지 않았습니다.';
  }
  if (row.hasObservation) {
    return '이 매장 기록에서 나온 값입니다.';
  }
  // 🔒 도달할 수 없는 상태다(둘 다 없으면 후보가 되지 않는다). 그래도 문장을 준다 —
  //    빈 문자열은 화면에서 **줄이 사라진 것**으로 보인다.
  return '어디서 왔는지 기록이 없습니다.';
}
