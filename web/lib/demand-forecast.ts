/**
 * 수요 예측을 재고 옆에 **나란히** 놓는 판정 (PLAN_54 C8 Phase 7 · PLAN_16).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 이 제품은 발주 수량을 **두 번** 계산한다. 하나는 재고 화면이 쓰는
 * `recommend_order_with_policy`(점주가 적은 하루 사용량 × 정책 기간), 다른 하나는
 * 수요 예측의 `order_units`(표본 평균 × `order_days`). **둘을 나란히 본 적이 없다** —
 * 예측은 구 프로토타입 표면(`/[surface]`)에서만 그려졌고, 재고 화면은 예측을 모른다.
 *
 * ## 🔒 나란히 놓되 **빼지 않는다**
 *
 * ⚠️ 두 숫자를 옆에 두면 사람은 **뺀다.** 그런데 예측의 `order_units` 는 **매장 전체**
 *    수요이고 발주 제안은 **품목 하나**의 수량이다 — 단위도 대상도 다르다. 화면이
 *    "차이 12" 같은 숫자를 만들어 주면 그것은 근거 없는 숫자이고, 이 레포가 캠페인
 *    문자에서 막았던 것과 같은 종류의 거짓이 된다. 그래서 **차이를 계산하지 않고**,
 *    비교 가능한 것이 아니라는 사실을 화면이 말한다.
 *
 * ## 🔒 신선도를 같이 싣는 이유
 *
 * 재고 판단이 막히는 사유 셋 중 하나가 *"기록이 오래됐다"* 인데, 예측도 같은 병을
 * 앓는다 — `degraded` 는 **POS 품질이 기준에 못 미쳐 손으로 넣은 표본으로 계산했다**
 * 는 뜻이다. 둘 다 "언제 것이고 얼마나 믿을 수 있나" 를 함께 말해야 한다.
 */

import { forecastReasonLabel, forecastSourceLabel } from '@/lib/feature-vocab';

export type LatestForecast = {
  readonly id: string;
  readonly horizon: string | null;
  readonly targetStart: string | null;
  readonly targetEnd: string | null;
  readonly trainingCutoff: string | null;
  readonly dateCoverage: string | null;
  readonly evaluationMode: string | null;
  readonly expectedUnits: number | null;
  readonly peakUnits: number | null;
  readonly orderUnits: number | null;
  readonly staffingHeadcount: number | null;
  readonly dataQuality: number | null;
  readonly qualityBasis: string | null;
  readonly forecastError: number | null;
  readonly absoluteErrorUnits: number | null;
  readonly actualUnits: number | null;
  readonly degraded: boolean;
  /** 사람 말로 옮긴 저하 사유. 저하가 아니면 `null`. */
  readonly degradedReason: string | null;
  readonly source: string | null;
  readonly createdAt: string | null;
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function count(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/**
 * 가장 최근 예측 하나.
 *
 * ⚠️ 목록은 `created_at DESC` 로 온다 — **첫 줄이 최신**이다. 마지막 줄을 집으면 100건
 *    중 가장 오래된 것을 "지금 예측" 이라고 말하게 된다.
 * 🔒 `payload` 가 없으면 판단 근거가 통째로 없다 — 숫자만 그리지 않고 `null` 을 준다.
 */
export function latestForecast(payload: unknown): LatestForecast | null {
  const data = record(payload);
  if (!data || !Array.isArray(data.items)) return null;
  for (const item of data.items) {
    const row = record(item);
    const inner = row ? record(row.payload) : null;
    const id = row ? text(row.id) : null;
    if (!row || !inner || !id) continue;
    const degraded = inner.degraded === true;
    return {
      id,
      horizon: text(row.horizon),
      targetStart: text(inner.target_start),
      targetEnd: text(inner.target_end),
      trainingCutoff: text(inner.training_cutoff),
      dateCoverage: text(inner.date_coverage),
      evaluationMode: text(inner.evaluation_mode),
      expectedUnits: count(inner.expected_units),
      peakUnits: count(inner.peak_units),
      orderUnits: count(inner.order_units),
      staffingHeadcount: count(inner.staffing_headcount),
      dataQuality: count(inner.data_quality) ?? (count(inner.payload_version) === null ? count(inner.confidence) : null),
      qualityBasis: text(inner.quality_basis) ?? (count(inner.payload_version) === null ? 'legacy_input_quality' : null),
      forecastError: count(inner.forecast_error),
      absoluteErrorUnits: count(inner.absolute_error_units),
      actualUnits: count(inner.actual_units),
      degraded,
      degradedReason: degraded ? degradationReason(inner) : null,
      source: text(inner.source) ?? text(row.data_source),
      createdAt: text(row.created_at),
    };
  }
  return null;
}

/**
 * 왜 품질이 낮은가.
 *
 * 🔴 백엔드의 `reason` 은 **표본이 아예 없을 때만** 채워진다(그것도 영문 한 문장이다).
 *    POS 품질이 기준에 못 미쳐 손 입력으로 떨어진 경우는 `reason` 이 **빈 문자열**이라,
 *    화면에는 *"품질 미달"* 네 글자만 뜬다 — 점주가 무엇을 고쳐야 할지 알 수 없다.
 *
 * 🔒 그 경우의 사유는 **지어내는 것이 아니라 계약 분기에서 읽는 것**이다:
 *    `source === 'user_input'` 은 곧 *"POS 표본이 기준 미달이라 손 입력으로 계산했다"*
 *    이다(`calculate_demand_forecast` 의 두 번째 분기).
 */
function degradationReason(payload: Record<string, unknown>): string {
  const raw = text(payload.reason);
  if (raw) return forecastReasonLabel(raw);
  return payload.source === 'user_input'
    ? 'POS 기록의 품질이 기준에 못 미쳐, 직접 입력한 표본으로 계산했습니다.'
    : '품질 근거를 읽지 못했습니다.';
}

export function ratioPercent(confidence: number | null): string | null {
  if (confidence === null) return null;
  return `${Math.round(confidence * 100)}%`;
}

/**
 * `7d` → `7일` (PLAN_56 Phase 8).
 *
 * 🔴 상류가 주는 값을 **그대로** 찍고 있었다 — 시연 캡처의 재고 화면에 `보는 기간 7d`
 *    가 떠 있었다(실측 2026-08-25, 눈으로 찾았다). 점주에게 `d` 는 아무 뜻이 없다.
 * 🔒 **모르는 형식은 그대로 둔다.** 지어내서 바꾸면 상류가 형식을 바꿨을 때 화면이
 *    조용히 틀린 말을 한다 — 낯선 글자가 뜨는 편이 낫다.
 */
export function horizonLabel(value: string): string {
  const days = /^(\d+)\s*d$/i.exec(value.trim());
  if (days) return `${Number(days[1]).toLocaleString('ko-KR')}일`;
  const weeks = /^(\d+)\s*w$/i.exec(value.trim());
  if (weeks) return `${Number(weeks[1]).toLocaleString('ko-KR')}주`;
  return value;
}

/** 예측과 그 실제값은 대조하되 품목별 발주 수량과는 빼지 않는다. */
export function forecastFacts(
  forecast: LatestForecast,
): readonly { readonly label: string; readonly value: string }[] {
  const facts: { label: string; value: string }[] = [];
  if (forecast.horizon) facts.push({ label: '보는 기간', value: horizonLabel(forecast.horizon) });
  if (forecast.targetStart && forecast.targetEnd) {
    facts.push({ label: '예측 대상', value: `${forecast.targetStart} ~ ${forecast.targetEnd}` });
  }
  if (forecast.trainingCutoff) facts.push({ label: '학습 자료 마감일', value: forecast.trainingCutoff });
  if (forecast.evaluationMode) facts.push({ label: '비교 유형', value: forecast.evaluationMode === 'prospective'
    ? '사전 예측 대조' : '과거 자료 대조' });
  if (forecast.expectedUnits !== null) {
    facts.push({ label: forecast.dateCoverage === 'all' ? '하루 예상 판매' : '표본 평균 수요', value: `${forecast.expectedUnits.toLocaleString('ko-KR')}개` });
  }
  if (forecast.peakUnits !== null) {
    facts.push({ label: forecast.dateCoverage === 'all' ? '가장 많이 팔린 날' : '최대 표본 수요', value: `${forecast.peakUnits.toLocaleString('ko-KR')}개` });
  }
  if (forecast.orderUnits !== null) {
    facts.push({
      // 🔒 **"매장 전체"** 를 라벨에 박는다. 이것이 없으면 옆의 품목별 제안 수량과
      //    같은 종류로 읽힌다.
      label: '매장 전체 기간 수요',
      value: `${forecast.orderUnits.toLocaleString('ko-KR')}개`,
    });
  }
  const quality = ratioPercent(forecast.dataQuality);
  if (quality) {
    const label = forecast.qualityBasis === 'assumed_for_user_input'
      ? '자료 품질(가정)'
      : forecast.qualityBasis === 'legacy_input_quality' ? '자료 품질(이전 기록)' : '자료 품질';
    facts.push({ label, value: quality });
  }
  facts.push({ label: '실제값 대비 오차', value: ratioPercent(forecast.forecastError)
    ?? (forecast.actualUnits === 0 ? '실제값이 0이므로 비율을 계산하지 않습니다' : '아직 비교하지 않았습니다') });
  if (forecast.absoluteErrorUnits !== null) {
    facts.push({ label: '실제값과 수량 차이', value: `${forecast.absoluteErrorUnits.toLocaleString('ko-KR')}개` });
  }
  const source = forecastSourceLabel(forecast.source);
  if (source) facts.push({ label: '무엇으로 계산했나', value: source });
  return facts;
}

/**
 * 두 숫자를 나란히 두기 전에 **반드시** 하는 말.
 *
 * 🔴 이 한 줄이 없으면 점주는 매장 전체 수요와 품목 하나의 발주 수량을 뺀다.
 */
export const FORECAST_SCOPE_NOTE =
  '수요 예측은 매장 전체 기준입니다. 위의 품목별 발주 수량과 더하거나 빼지 마세요 — 세는 대상이 다릅니다.';

export function forecastTargetDays(forecast: LatestForecast): readonly string[] {
  const { targetStart, targetEnd } = forecast;
  if (!targetStart || !targetEnd) return [];
  const start = Date.parse(`${targetStart}T00:00:00Z`);
  const end = Date.parse(`${targetEnd}T00:00:00Z`);
  if (!Number.isFinite(start) || !Number.isFinite(end)
    || new Date(start).toISOString().slice(0, 10) !== targetStart
    || new Date(end).toISOString().slice(0, 10) !== targetEnd) return [];
  const count = (end - start) / 86400000 + 1;
  if (!Number.isInteger(count) || count < 1 || count > 366) return [];
  return Array.from({ length: count }, (_, day) => new Date(start + day * 86400000).toISOString().slice(0, 10));
}
