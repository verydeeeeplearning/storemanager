/**
 * **고객 동의 기록의 추림과 쪽 나눔** (PLAN_59 Phase 7 · 리뷰 A-01 · DC-03 ①).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-26)
 *
 * `/settings/consents` 는 **99행**을 한 화면에 통째로 쏟아 냈고 필터·검색·페이지 나눔이
 * 하나도 없었다. 화면과 허브 카드는 *"수집 목적별 동의와 **철회**"* 를 약속하는데
 * 백엔드는 `subject_id == actor_id` 를 요구하므로 본사는 고객 99행 중 **하나도** 철회할
 * 수 없다 — 화면이 스스로 선언한 흐름을 완료할 수 없었다(BRIEF §6 P0).
 *
 * ## 🔒 왜 클라이언트에서 추리는가
 *
 * **백엔드가 목적·기간 필터를 받지 않는다** — `GET /v1/control/consents` 의 질의 파라미터는
 * `subjectId` 하나뿐이고(2026-08-26 `/openapi.json` 실측) 응답에 커서도 없다. 대신 **테넌트
 * 전체 행을 한 번에** 돌려준다(`SELECT * … ORDER BY recorded_at, id`, LIMIT 없음).
 * 즉 화면이 이미 전부 들고 있으므로, 여기서 추리는 것은 **자료를 감추는 것이 아니라
 * 보여 주는 순서를 정하는 것**이다.
 *
 * ⚠️ **서버 필터가 생기면 이 모듈이 아니라 상류를 바꿔야 한다.** 그때까지 여기서 추린
 *    결과는 *"받은 것 전부 중"* 이라는 뜻이고, 화면도 그렇게 적어야 한다("99건 중 20건").
 */

export type ConsentRecord = {
  readonly id: string;
  readonly subject_id?: string;
  readonly purpose: string;
  readonly channel: string;
  readonly version: string;
  readonly status: string;
  readonly recorded_at: string;
};

/** 기간 선택지. `all` 은 자르지 않는다. */
export type ConsentPeriod = 'all' | '7d' | '30d' | '90d';

export const CONSENT_PERIOD_LABEL: Record<ConsentPeriod, string> = {
  all: '전체 기간',
  '7d': '최근 7일',
  '30d': '최근 30일',
  '90d': '최근 90일',
};

const PERIOD_DAYS: Record<Exclude<ConsentPeriod, 'all'>, number> = {
  '7d': 7,
  '30d': 30,
  '90d': 90,
};

export type ConsentFilter = {
  readonly purpose: string | 'all';
  readonly period: ConsentPeriod;
  /** `all` · `granted`(철회 안 된 것) · `revoked`. */
  readonly status: 'all' | 'granted' | 'revoked';
};

export const CONSENT_PAGE_SIZE = 20;

/**
 * 목록에 실제로 있는 목적만 돌려준다 — **선택지를 지어내지 않는다.**
 *
 * 🔒 우리가 아는 목적 8종을 그대로 나열하면 0건짜리 선택지가 생기고, 사용자는 그것을
 *    골라 본 뒤 *"기록이 없다"* 를 **필터 고장**으로 읽는다.
 */
export function purposesIn(records: readonly ConsentRecord[]): string[] {
  return [...new Set(records.map((record) => record.purpose))].sort();
}

/**
 * 추린다. **`now` 를 받는다** — 안에서 `new Date()` 를 부르면 테스트가 시계에 매달린다.
 *
 * ⚠️ 기간은 **서울 기준 날짜**가 아니라 경과 시간으로 자른다. "최근 7일" 은 달력 경계가
 *    아니라 168시간이라는 뜻이고, 그렇게 적었다([[timezone-boundary-defects]] 가
 *    경고하는 자리는 *달력 날짜로 비교하면서 UTC 를 쓰는 것*이다).
 */
export function filterConsents(
  records: readonly ConsentRecord[],
  filter: ConsentFilter,
  now: Date,
): ConsentRecord[] {
  const cutoff =
    filter.period === 'all'
      ? null
      : now.getTime() - PERIOD_DAYS[filter.period] * 24 * 60 * 60 * 1000;

  return records.filter((record) => {
    if (filter.purpose !== 'all' && record.purpose !== filter.purpose) return false;
    if (filter.status === 'revoked' && record.status !== 'revoked') return false;
    if (filter.status === 'granted' && record.status === 'revoked') return false;
    if (cutoff === null) return true;
    const at = Date.parse(record.recorded_at);
    // 🔒 시각을 못 읽으면 **버리지 않는다.** 버리면 그 기록이 화면에서 사라지고, 사라진
    //    것은 아무 신호도 내지 않는다([[parser-discards-what-backend-sends]]).
    return Number.isNaN(at) ? true : at >= cutoff;
  });
}

export type ConsentPage<T> = {
  readonly items: readonly T[];
  /** 1부터 센다. 범위를 벗어나면 마지막 쪽으로 접힌다. */
  readonly page: number;
  readonly pageCount: number;
  /** 사람이 읽는 범위 — 1건이면 `1`, 여러 건이면 `1–20`. 0건이면 `null`. */
  readonly range: string | null;
  readonly total: number;
};

export function pageOf<T>(items: readonly T[], page: number, size = CONSENT_PAGE_SIZE): ConsentPage<T> {
  const pageCount = Math.max(1, Math.ceil(items.length / size));
  // 🔒 필터를 좁히면 지금 쪽이 범위를 벗어난다 — 빈 화면을 내는 대신 마지막 쪽으로 접는다.
  const current = Math.min(Math.max(1, Math.trunc(page) || 1), pageCount);
  const start = (current - 1) * size;
  const slice = items.slice(start, start + size);
  return {
    items: slice,
    page: current,
    pageCount,
    range: slice.length === 0 ? null : slice.length === 1 ? `${start + 1}` : `${start + 1}–${start + slice.length}`,
    total: items.length,
  };
}
