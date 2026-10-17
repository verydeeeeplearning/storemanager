import { describe, expect, it } from 'vitest';

import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';
import { normalSummary, type NormalSummary } from '@/lib/normal-summary';
import {
  inboxInfo,
  inboxSections,
  type InboxSection,
} from '@/lib/notification-inbox';

/**
 * 알림함 4분류 (PLAN_49 M4 · `42` §5).
 *
 * 🔒 **동일 사건 1카드.** 같은 사건이 두 칸에 나타나면 점주는 하나의 일을 둘로 세고,
 *    하나를 처리한 뒤 나머지를 찾아 헤맨다. 이 파일의 핵심 단언이다.
 *
 * 🔒 **정보 칸을 카드로 펼치지 않는다.** 정상 운영이 개별 알림이 되면 그건 알림이
 *    아니라 소음이고, 소음 속에서 긴급이 묻힌다.
 */

/**
 * 🔒 **같은 사건이 두 칸에 나타나지 않는다.** 이 술어가 거짓이면 점주는 하나의 일을
 * 두 개로 세고, 하나를 처리한 뒤 나머지를 찾아 헤맨다. 제품 코드는 이 술어를 부르지
 * 않아 시험 파일의 지역 술어로 옮겼다(PLAN_70 Phase 2 W6).
 */
function hasNoDuplicates(sections: readonly InboxSection[]): boolean {
  const seen = new Set<string>();
  for (const section of sections) {
    for (const entry of section.items) {
      if (seen.has(entry.id)) return false;
      seen.add(entry.id);
    }
  }
  return true;
}

function item(overrides: Partial<ManagerBriefingItem> = {}): ManagerBriefingItem {
  return {
    id: 'i1',
    case_id: 'c1',
    case_version: 1,
    feature_id: 'F03',
    primary_capability_id: 'PEO-01',
    confidence: 0.9,
    confidence_basis: '',
    store: { id: 's1', name: '성수점' },
    severity: 'attention',
    user_attention: 'decision',
    state: 'awaiting_approval',
    title: '근무표 확정',
    one_line_impact: '',
    agent_work_summary: '',
    freshness: {} as ManagerBriefingItem['freshness'],
    delivery_evidence_level: 'LOCAL_INTEGRATED' as ManagerBriefingItem['delivery_evidence_level'],
    data_source_mode: 'LIVE' as ManagerBriefingItem['data_source_mode'],
    effect_capability: 'READ_ONLY_SURFACE' as ManagerBriefingItem['effect_capability'],
    execution_status: 'not_executed' as ManagerBriefingItem['execution_status'],
    status_basis: 'APPROVAL' as ManagerBriefingItem['status_basis'],
    retry_state: 'none' as ManagerBriefingItem['retry_state'],
    evidence_count: 1,
    updated_at: '2026-08-16T00:00:00+09:00',
    ...overrides,
  };
}

function briefingOf(
  decision: ManagerBriefingItem[],
  inProgress: ManagerBriefingItem[] = [],
  summary: Partial<NormalSummary> = {},
  warnings: string[] = [],
): ManagerBriefing {
  return {
    as_of: '2026-08-16T09:00:00+09:00',
    tenant_id: 't1',
    store_scope: ['s1'],
    source_freshness: 'fresh',
    decision_items: decision,
    in_progress_items: inProgress,
    deadline_notices: [],
    normal_summary: normalSummary(summary),
    connection_warnings: warnings,
    next_refresh_at: '2026-08-16T10:00:00+09:00',
  };
}

describe('분류 순서', () => {

  it('🔒 공허한 통과 방지 — 항목 칸 셋이 실제로 만들어진다', () => {
    const sections = inboxSections(briefingOf([item()]));
    expect(sections.map((s) => s.category)).toEqual(['urgent', 'decision', 'waiting']);
    expect(sections.every((s) => s.empty.length > 0)).toBe(true);
  });
});

describe('동일 사건 1카드', () => {
  it('🔒 긴급 항목이 결정 칸에도 나타나지 않는다', () => {
    const incident = item({ id: 'incident', severity: 'critical' });
    const sections = inboxSections(briefingOf([incident, item({ id: 'normal' })]));

    expect(sections[0].items.map((i) => i.id)).toEqual(['incident']);
    expect(sections[1].items.map((i) => i.id)).toEqual(['normal']);
    expect(hasNoDuplicates(sections)).toBe(true);
  });

  it('🔒 진행 중 긴급도 대기 칸에서 빠진다', () => {
    const incident = item({ id: 'incident', user_attention: 'immediate' });
    const sections = inboxSections(briefingOf([], [incident, item({ id: 'running' })]));

    expect(sections[0].items.map((i) => i.id)).toEqual(['incident']);
    expect(sections[2].items.map((i) => i.id)).toEqual(['running']);
    expect(hasNoDuplicates(sections)).toBe(true);
  });

  it('승인 대기와 결정 카드는 같은 칸이다 — 둘 다 사람 판단이다', () => {
    const approve = item({
      id: 'approve',
      next_user_action: { kind: 'APPROVE', label: '승인 검토' } as never,
    });
    const sections = inboxSections(briefingOf([approve, item({ id: 'decide' })]));

    expect(sections[1].items.map((i) => i.id)).toEqual(['approve', 'decide']);
    expect(hasNoDuplicates(sections)).toBe(true);
  });

  it('🔒 공허한 통과 방지 — 중복 검사기가 실제로 중복을 잡는다', () => {
    const duplicated = [
      { category: 'urgent' as const, label: '긴급', items: [item({ id: 'x' })], empty: '' },
      { category: 'decision' as const, label: '결정', items: [item({ id: 'x' })], empty: '' },
    ];
    expect(hasNoDuplicates(duplicated)).toBe(false);
  });
});

describe('정보 칸', () => {
  it('요약만 준다 — 개별 카드가 아니다', () => {
    // 🔒 매장 수는 더 이상 여기서 나오지 않는다 — `briefing-scope.ts` 가 소유한다.
    const info = inboxInfo(briefingOf([], [], { store_count: 3, metric_count: 12 }));
    expect(info).toEqual({ connectionWarnings: [] });
  });

  it('🔒 저하된 요약이 와도 정보 칸이 숫자를 지어내지 않는다', () => {
    // 🔒 **"없음" 을 만들려면 캐스트가 필요하다.** 백엔드 계약이 이 필드들을 **필수**로
    //    선언하므로(PLAN_53 Phase 2) 빈 요약은 tsc 를 통과하지 못한다. 그러나 저하된
    //    BFF·구버전 서버는 **여전히 이 본문을 보낼 수 있다.**
    //
    //    옛 코드는 이때 `storeCount: null` 을 내고 화면이 "확인하지 못했습니다" 로
    //    떨어졌다. 지금은 매장 수 자체가 이 함수의 것이 아니다 — 숫자를 만들 자리가
    //    없으니 지어낼 수도 없다. "0 은 매장이 없다는 주장이 된다" 라는 원래 걱정은
    //    `briefing-scope.test.ts` 로 옮겨 갔다.
    const absent = {} as NormalSummary;

    expect(inboxInfo({ ...briefingOf([]), normal_summary: absent })).toEqual({
      connectionWarnings: [],
    });
    expect(inboxInfo(null)).toEqual({ connectionWarnings: [] });
  });

  it('연결 경고를 그대로 전달한다', () => {
    expect(inboxInfo(briefingOf([], [], {}, ['pos'])).connectionWarnings).toEqual(['pos']);
  });
});

describe('브리핑이 없을 때', () => {
  it('모든 칸이 비고, 그것이 오류는 아니다', () => {
    const sections = inboxSections(null);
    expect(sections.every((s) => s.items.length === 0)).toBe(true);
    expect(hasNoDuplicates(sections)).toBe(true);
  });
});
