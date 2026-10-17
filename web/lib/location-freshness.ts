import { displayDate } from './display-date';

/**
 * 입지 브리프의 자료 기준일·출처 표시 (P71-F042).
 *
 * 🔒 기준일은 서버가 입력 자료 행(observedOn)에서 계산해 보낸 값만 쓴다. 여기서 현재 시각이나
 *    생성 시각으로 채우지 않는다. 기준일이 없으면 '기준일 없음'으로 구분해 보이며, 날짜를 지어
 *    '최신처럼' 읽히게 하지 않는다.
 */

/** 자료 행 중 기준일이 있는 비율 — 정본은 `LocationDateCoverage`(phase2_growth.py). */
export const LOCATION_DATE_COVERAGE_LABEL: Record<string, string> = {
  all: '모든 자료에 기준일 있음',
  partial: '일부 자료에만 기준일 있음',
  none: '기준일 없음',
};

export type LocationFreshnessTone = 'current' | 'stale' | 'partial' | 'undated' | 'unknown';

export type LocationFreshnessView = {
  tone: LocationFreshnessTone;
  /** 카드 상태 칸에 쓰는 짧은 말. */
  status: string;
  /** 자료 기준일과 경과 일수 한 줄. */
  asOfLine: string;
  /** 출처별 기준일 한 줄. 출처가 없으면 빈 문자열. */
  sourcesLine: string;
};

type Source = { source: string; observedOn: string | null };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function dayLabel(iso: string): string {
  return displayDate(iso, { year: 'always' }) ?? iso;
}

function readSources(payload: Record<string, unknown>): Source[] {
  if (!Array.isArray(payload.sources)) return [];
  const sources: Source[] = [];
  for (const entry of payload.sources) {
    if (!isRecord(entry) || typeof entry.source !== 'string') continue;
    sources.push({
      source: entry.source,
      observedOn: typeof entry.observed_on === 'string' ? entry.observed_on : null,
    });
  }
  return sources;
}

/**
 * 서버가 보낸 `freshness` 블록과 `payload.sources` 로 표시 문구를 만든다.
 * `freshness` 가 없는 응답(이 필드가 생기기 전 서버)은 기준일 없음으로 읽는다.
 */
export function locationFreshnessView(item: Record<string, unknown>): LocationFreshnessView {
  const payload = isRecord(item.payload) ? item.payload : {};
  const freshness = isRecord(item.freshness) ? item.freshness : null;
  const coverage = freshness && typeof freshness.date_coverage === 'string' ? freshness.date_coverage : 'none';
  const dataAsOf = freshness && typeof freshness.data_as_of === 'string' ? freshness.data_as_of : null;
  const ageDays = freshness && typeof freshness.age_days === 'number' ? freshness.age_days : null;
  const stale = freshness && typeof freshness.stale === 'boolean' ? freshness.stale : null;

  const known = Object.hasOwn(LOCATION_DATE_COVERAGE_LABEL, coverage);
  let tone: LocationFreshnessTone;
  let status: string;
  if (!known) {
    tone = 'unknown';
    status = '기준일 상태 미상';
  } else if (coverage === 'none' || dataAsOf === null) {
    tone = 'undated';
    status = '기준일 없음';
  } else if (stale === true) {
    tone = 'stale';
    status = '오래된 자료';
  } else if (coverage === 'partial') {
    tone = 'partial';
    status = '일부 기준일 없음';
  } else {
    tone = 'current';
    status = '기준일 확인됨';
  }

  const partialNote = coverage === 'partial' && known
    ? ` · ${LOCATION_DATE_COVERAGE_LABEL[coverage]}`
    : '';
  const asOfLine =
    dataAsOf === null
      ? '자료 기준일 없음'
      : `자료 기준일 ${dayLabel(dataAsOf)}${ageDays === null ? '' : `(${ageDays}일 전)`}${partialNote}`;
  const sourcesLine = readSources(payload)
    .map((entry) => `${entry.source}(${entry.observedOn === null ? '기준일 없음' : dayLabel(entry.observedOn)})`)
    .join(', ');
  return { tone, status, asOfLine, sourcesLine };
}
