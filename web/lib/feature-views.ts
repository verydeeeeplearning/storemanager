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
  campaignLimitationLabel,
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

  // 🔴 **`'calculated'` 는 백엔드가 한 번도 내보내지 않는 값이었다** (2026-08-21 실측).
  //    계약은 `complete | partial | blocked`(`finance.py:119`) 인데 여기서 `'calculated'`
  //    와 비교하고 있었다 — 즉 `blocked` 가 **항상 참**이라, 매출·원가를 아무리 넣어도
  //    이 화면은 영원히 *"아직 마진을 계산할 수 없습니다"* 였다.
  //    하필 이 화면이 "가입 → 등록 → 마진 열람 완주"의 종착지다.
  //
  // 🔒 **틀린 값이 조용히 통과하지 않게** 렌더 가능한 상태를 허용목록으로 적는다.
  //    `!== 'blocked'` 로 쓰면 계약에 새 상태가 생겼을 때 그것이 자동으로 "렌더 가능"이
  //    되어, 검증되지 않은 숫자를 화면에 올린다. 모르는 값은 막는 쪽이 맞다.
  const RENDERABLE = ['complete', 'partial'];
  const blocked = !RENDERABLE.includes(String(data.calculation_status));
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
      // 🔴 **세 번째 어긋남.** 백엔드 line 의 메뉴 이름 필드는 `name` 이다 — `menu_name` 이
      //    아니다(실측 키: menu_id·name·units_sold·…). 그래서 헤드라인은 "메뉴별 마진"
      //    이라 말하면서 **목록은 비어 있었다.** 앞의 두 건과 달리 이건 화면이 절반만
      //    맞아서 더 눈에 안 띈다.
      if (!row || typeof row.name !== 'string') return [];
      return [{ title: row.name, detail: won(row.direct_cost_margin_krw) ?? '금액 없음' }];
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
      // 🔴 `row.status` 는 없는 키다 — 실제로는 `eligibility_status`(pass/fail) 다.
      //    그래서 제목만 뜨고 **상세가 조용히 비어** 있었다. 값이 영문 enum 이라
      //    그대로 흘리면 은어가 되므로 사람 말로 옮긴다.
      if (!row || typeof row.title !== 'string') return [];
      const eligible = row.eligibility_status;
      const label =
        eligible === 'pass' ? '요건 충족' : eligible === 'fail' ? '요건 미충족' : '판정 불가';
      return [{ title: row.title, detail: label }];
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
    // 🔴 `PROPOSAL_ONLY` 가 화면에 그대로 떴다. 하필 이 값이 **"제안만 하고 실행하지
    //    않는다"** 라는 이 제품의 핵심 주장인데, 대문자 영문으로 두면 그 주장이 전달되지
    //    않는다 — 설명해야 할 것을 은어로 적어 둔 셈이다.
    notes.push({ label: '실행 범위', value: EFFECT_LABEL[data.effect_capability] ?? data.effect_capability });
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
      // 🔴 `row.state` 도 없는 키다 — 실제로는 `status` 다(blocked/…). 같은 파일에서
      //    다섯 번째 어긋남이라, 원인은 오타가 아니라 **어휘를 손으로 옮겨 적은 것**이다.
      if (!row || typeof row.sku !== 'string') return [];
      const state = row.status;
      return [
        {
          title: row.sku,
          detail: typeof state === 'string' ? (INVENTORY_STATE_LABEL[state] ?? state) : '',
        },
      ];
    }),
  };
}

/** 재고 품목 상태 (계약값 2종). */
const INVENTORY_STATE_LABEL: Record<string, string> = {
  blocked: '판단 불가 — 발주 정책 없음',
  proposal_ready: '발주 제안 가능',
};

/** `EffectCapability` — 이 기능이 **어디까지 할 수 있는가**. */
const EFFECT_LABEL: Record<string, string> = {
  READ_ONLY: '조회만',
  PROPOSAL_ONLY: '제안만 — 실행하지 않음',
  INTERNAL_WRITE: '내부 기록까지',
  EXTERNAL_EFFECT: '외부 발송까지',
  BLOCKED: '차단됨',
};

/**
 * 사고·문의 종류 → 사람 말. 출처는 계약 enum(`IncidentType`·`CustomerCaseType`).
 *
 * 🔒 매핑에 없으면 **원문을 그대로** 돌려준다 — 빈칸이 되면 계약에 새 값이 생겼을 때
 *    항목이 조용히 이름 없이 뜬다. `case-labels.ts` 가 쓰는 것과 같은 규칙이다.
 */
const LIST_KIND_LABEL: Record<string, string> = {
  // IncidentType
  payment_system_outage: '결제 시스템 장애',
  critical_staff_absence: '핵심 인력 결원',
  agent_connector_failure: '연동 실패',
  facility_issue_reported: '시설 이상',
  safety_or_medical: '안전·의료',
  privacy_or_security: '개인정보·보안',
  // CustomerCaseType
  inquiry: '고객 문의',
  review_issue: '리뷰 이슈',
};

/** 사고 상태·문의 중요도 → 사람 말. */
const LIST_STATE_LABEL: Record<string, string> = {
  reported: '접수됨',
  acknowledged: '확인함',
  mitigating: '조치 중',
  resolved: '종결',
  received: '접수됨',
  normal: '보통',
  info: '참고',
  attention: '확인 필요',
  urgent: '긴급',
  critical: '심각',
};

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
      // 🔴 **키가 하나도 안 맞아 항목이 전부 버려지고 있었다** (2026-08-21 실측).
      //    사고는 `incidentId`·`incidentType`, 문의는 `caseId`·`caseType` 라 **카멜케이스**인데
      //    여기서는 `title|subject|summary|id` 를 찾고 있었다. 그래서 `items.length` 는
      //    1 이라 헤드라인은 "있음"으로 뜨는데 **목록은 비어** 보였다 —
      //    "데이터가 없다"가 아니라 "읽지 못했다"인데 화면상 구별이 안 된다.
      const kind = [row.incidentType, row.caseType].find(
        (value): value is string => typeof value === 'string',
      );
      const title =
        (kind && (LIST_KIND_LABEL[kind] ?? kind)) ??
        [row.title, row.subject, row.summary, row.id].find(
          (value): value is string => typeof value === 'string',
        );
      if (!title) return [];
      const raw = [row.state, row.status, row.severity].find(
        (value): value is string => typeof value === 'string',
      );
      return [{ title, detail: raw ? (LIST_STATE_LABEL[raw] ?? raw) : '' }];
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
  // 🔴 **같은 병이 여기에도 있었다.** 계약값은
  //    `recommend_campaign | observe_only | do_not_campaign | insufficient_data`
  //    (`campaign_opportunity.py:10`) 인데 `'recommended'` 와 비교하고 있었다 —
  //    존재하지 않는 값이라 이 화면도 **영원히** "근거가 부족합니다" 였다.
  //    한 파일에서 두 번 나왔다는 건 우연이 아니라 **어휘를 손으로 옮겨 적었다**는 뜻이다.
  if (data.outcome !== 'recommend_campaign') {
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
    items: strings(data.limitations).map((limit) => ({ title: campaignLimitationLabel(limit), detail: '' })),
  };
}
