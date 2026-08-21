/**
 * 기능 5+ 상세 화면의 **정규화 뷰** (PLAN_49 M4).
 *
 * 여섯 기능의 응답 봉투가 서로 다르다(2026-08-17 실측): `{data:{…}}` · `{items:[…]}` ·
 * `{status,…,items}`. 화면마다 각자 풀면 여섯 벌의 방어 코드가 생기고, 그중 하나는 반드시
 * "없음"과 "못 읽음"을 섞는다. 그래서 **하나의 모양**으로 모은다.
 *
 * 🔴 **셋을 절대 섞지 않는다** — 처방이 다르기 때문이다:
 *
 * | 상태 | 뜻 | 사용자가 할 일 |
 * |---|---|---|
 * | `ready` | 계산·조회됨 | 읽는다 |
 * | `insufficient` | 백엔드가 **근거 부족으로 판단을 거부**함 | **무엇이 없는지** 채운다 |
 * | `empty` | 근거는 충분한데 대상이 0건 | 기다린다 |
 *
 * 🔒 `insufficient` 를 `empty` 로 접으면 *"아직 아무것도 없네"* 로 읽히고, 점주는 영원히
 *    기다린다 — 실제로는 **입력을 채워야** 열린다. 반대로 `empty` 를 `insufficient` 로
 *    접으면 멀쩡한 상태를 결함으로 오해한다.
 *
 * 🔒 **F05 는 숫자가 없을 때 0 을 그리지 않는다.** 백엔드가 `calculation_status:'blocked'` 로
 *    거부한 마진을 화면이 `0원` 으로 그리면, 그건 계산 실패가 아니라 **틀린 계산**이 된다.
 */

import {
  campaignReasonLabel,
  excludedCostLabel,
  marginFieldLabel,
  storeFactLabel,
} from '@/lib/feature-vocab';

export type FeatureStatus = 'ready' | 'insufficient' | 'empty';

export type FeatureView = {
  status: FeatureStatus;
  /** 한 줄 요약 — 상태를 사람 말로. */
  headline: string;
  /** `insufficient` 일 때 **무엇이 없는지**. 비어 있으면 안 된다. */
  reasons: string[];
  /** 이 숫자가 무엇인지 오해하지 않게 하는 정의·범위 설명. */
  notes: { label: string; value: string }[];
  items: { title: string; detail: string }[];
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function won(value: unknown): string | null {
  return typeof value === 'number' ? `${Math.round(value).toLocaleString('ko-KR')}원` : null;
}

/** F05 마진 — 데모 `W-MARGIN`. M2 Exit *"마진 열람 완주"* 가 도달하는 화면이다. */
export function parseMarginView(payload: unknown): FeatureView | null {
  const data = record(record(payload)?.data);
  if (!data) return null;

  const notes: { label: string; value: string }[] = [];
  if (typeof data.metric_label === 'string') notes.push({ label: '지표', value: data.metric_label });
  // 🔒 **뺀 비용을 반드시 보여준다.** 인건비·임대료가 빠진 값을 "마진"으로만 읽으면
  //    점주는 실제보다 남는다고 오해한다.
  const excluded = strings(data.excluded_costs);
  if (excluded.length > 0) {
    notes.push({ label: '제외된 비용', value: excluded.map(excludedCostLabel).join(' · ') });
  }

  const blocked = data.calculation_status !== 'calculated';
  if (blocked) {
    return {
      status: 'insufficient',
      headline: '아직 마진을 계산할 수 없습니다.',
      reasons: strings(data.missing_fields).map(marginFieldLabel),
      notes,
      items: [],
    };
  }

  const total = won(data.total_direct_cost_margin_krw);
  const rate =
    typeof data.direct_cost_margin_rate === 'number'
      ? `${(data.direct_cost_margin_rate * 100).toFixed(1)}%`
      : null;
  if (total) notes.unshift({ label: '직접원가 기준 마진', value: rate ? `${total} (${rate})` : total });

  const lines = Array.isArray(data.lines) ? data.lines : [];
  return {
    status: lines.length === 0 ? 'empty' : 'ready',
    headline: lines.length === 0 ? '계산은 됐지만 표시할 메뉴가 없습니다.' : '메뉴별 마진',
    reasons: [],
    notes,
    items: lines.flatMap((line) => {
      const row = record(line);
      if (!row || typeof row.menu_name !== 'string') return [];
      return [{ title: row.menu_name, detail: won(row.direct_cost_margin_krw) ?? '금액 없음' }];
    }),
  };
}

/** F06 지원사업 매칭 — 데모 `W-GRANT`. */
export function parseGrantView(payload: unknown): FeatureView | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const missing = strings(data.missing_profile_facts);
  const items = Array.isArray(data.items) ? data.items : [];
  if (items.length === 0 && missing.length > 0) {
    return {
      status: 'insufficient',
      headline: '매장 정보가 부족해 매칭할 수 없습니다.',
      reasons: missing.map((fact) => `매장 정보가 없습니다 — ${storeFactLabel(fact)}`),
      notes: [],
      items: [],
    };
  }
  return {
    status: items.length === 0 ? 'empty' : 'ready',
    headline: items.length === 0 ? '지금 맞는 공고가 없습니다.' : '적합 공고',
    reasons: [],
    notes:
      missing.length > 0
        ? [{ label: '보완하면 더 정확해집니다', value: missing.map(storeFactLabel).join(' · ') }]
        : [],
    items: items.flatMap((item) => {
      const row = record(item);
      if (!row || typeof row.title !== 'string') return [];
      return [{ title: row.title, detail: typeof row.status === 'string' ? row.status : '' }];
    }),
  };
}

/** F07 재고·발주 — 데모 `W-INV`. */
export function parseInventoryView(payload: unknown): FeatureView | null {
  const data = record(payload);
  if (!data || !Array.isArray(data.items)) return null;
  const notes: { label: string; value: string }[] = [];
  // 🔒 제안 전용이라는 사실을 화면에 남긴다 — 발주가 자동 전송된다고 오해하면 안 된다.
  if (typeof data.effect_capability === 'string') {
    notes.push({ label: '실행 범위', value: data.effect_capability });
  }
  if (data.snapshot === null) {
    return {
      status: 'insufficient',
      headline: '재고 스냅샷이 아직 없습니다.',
      reasons: ['POS 또는 수기 재고 입력이 필요합니다.'],
      notes,
      items: [],
    };
  }
  return {
    status: data.items.length === 0 ? 'empty' : 'ready',
    headline: data.items.length === 0 ? '발주가 필요한 품목이 없습니다.' : '발주 후보',
    reasons: [],
    notes,
    items: data.items.flatMap((item) => {
      const row = record(item);
      if (!row || typeof row.sku !== 'string') return [];
      return [{ title: row.sku, detail: typeof row.state === 'string' ? row.state : '' }];
    }),
  };
}

/** F08·F09 처럼 `{items:[…]}` 만 오는 목록형. */
export function parseListView(
  payload: unknown,
  labels: { empty: string; ready: string },
): FeatureView | null {
  const data = record(payload);
  if (!data || !Array.isArray(data.items)) return null;
  return {
    status: data.items.length === 0 ? 'empty' : 'ready',
    headline: data.items.length === 0 ? labels.empty : labels.ready,
    reasons: [],
    notes: [],
    items: data.items.flatMap((item) => {
      const row = record(item);
      if (!row) return [];
      const title = [row.title, row.subject, row.summary, row.id].find(
        (value): value is string => typeof value === 'string',
      );
      if (!title) return [];
      const detail = [row.state, row.status, row.severity].find(
        (value): value is string => typeof value === 'string',
      );
      return [{ title, detail: detail ?? '' }];
    }),
  };
}

/** F10 캠페인 기회 — 데모 `W-CAMP`. */
export function parseCampaignView(payload: unknown): FeatureView | null {
  const data = record(record(payload)?.data);
  if (!data) return null;
  const notes: { label: string; value: string }[] = [];
  if (typeof data.candidate_window === 'string') {
    notes.push({ label: '후보 시간대', value: data.candidate_window });
  }
  // 🔒 인과 주장 허용 여부를 감춘 채 "이걸 하면 매출이 오른다"로 읽히게 두지 않는다.
  if (data.causal_claim_allowed === false) {
    notes.push({ label: '해석 한계', value: '상관만 관찰됨 — 인과로 읽지 마세요' });
  }
  if (data.outcome !== 'recommended') {
    return {
      status: 'insufficient',
      headline: '지금은 캠페인을 추천할 근거가 부족합니다.',
      reasons: strings(data.reasons).map(campaignReasonLabel),
      notes,
      items: [],
    };
  }
  return {
    status: 'ready',
    headline: '추천 가능한 캠페인 기회',
    reasons: [],
    notes,
    items: strings(data.limitations).map((limit) => ({ title: limit, detail: '' })),
  };
}
