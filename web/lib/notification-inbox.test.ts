import { describe, expect, it } from 'vitest';

import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';
import { normalSummary, type NormalSummary } from '@/lib/normal-summary';
import {
  CATEGORY_ORDER,
  hasNoDuplicates,
  inboxInfo,
  inboxSections,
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
    normal_summary: normalSummary(summary),
    connection_warnings: warnings,
    next_refresh_at: '2026-08-16T10:00:00+09:00',
  };
}

describe('분류 순서', () => {
  it('긴급 → 결정 → 대기 → 정보', () => {
    expect([...CATEGORY_ORDER]).toEqual(['urgent', 'decision', 'waiting', 'info']);
  });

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
    const info = inboxInfo(briefingOf([], [], { store_count: 3, metric_count: 12 }));
    expect(info).toEqual({ storeCount: 3, metricCount: 12, connectionWarnings: [] });
  });

  it('🔒 모르면 null 이다 — 0 은 "매장이 없다"는 주장이 된다', () => {
    // 🔒 **"없음" 을 만들려면 캐스트가 필요하다.** 백엔드 계약이 이 필드들을 **필수**로
    //    선언하므로(PLAN_53 Phase 2) 빈 요약은 tsc 를 통과하지 못하고, 빌더 기본값을
    //    쓰면 `0` 이 들어가 이 테스트의 전제가 사라진다. 그러나 저하된 BFF·구버전 서버는
    //    **여전히 이 본문을 보낼 수 있고**, 그때 화면이 "매장 0곳" 이라고 말하면 그건
    //    모른다는 사실이 아니라 **없다는 주장**이 된다. 그 경로를 일부러 밟는다.
    const absent = {} as NormalSummary;

    expect(inboxInfo({ ...briefingOf([]), normal_summary: absent })).toEqual({
      storeCount: null,
      metricCount: null,
      connectionWarnings: [],
    });
    expect(inboxInfo(null).storeCount).toBeNull();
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
