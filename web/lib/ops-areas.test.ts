import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';
import { normalSummary } from '@/lib/normal-summary';
import { groupByArea, OPS_AREAS } from '@/lib/ops-areas';

/**
 * 운영 영역과 **승인 경계** (PLAN_49 M4 · `_설계브리프` §6-3).
 *
 * 🔒 승인 경계가 사라지거나 "자동 실행됨"으로 바뀌면, 점주는 자기가 결정한 적 없는 일을
 *    자기가 한 것으로 믿는다. 렌더에는 성공하므로 문구를 센서로 고정한다.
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
): ManagerBriefing {
  return {
    as_of: '2026-08-16T09:00:00+09:00',
    tenant_id: 't1',
    store_scope: ['s1'],
    source_freshness: 'fresh',
    decision_items: decision,
    in_progress_items: inProgress,
    deadline_notices: [],
    normal_summary: normalSummary(),
    connection_warnings: [],
    next_refresh_at: '2026-08-16T10:00:00+09:00',
  };
}

describe('영역 정의', () => {
  it('F02 · F03 · F04 셋이다', () => {
    expect(OPS_AREAS.map((a) => a.id)).toEqual(['F02', 'F03', 'F04']);
  });

  it('🔒 모든 영역이 승인 경계를 갖는다', () => {
    for (const area of OPS_AREAS) {
      expect(area.approvalBoundary, `${area.id} 에 승인 경계가 없다`).toBeTruthy();
      expect(area.approvalBoundary).toMatch(/승인/);
    }
  });

  it('🔒 승인 경계를 "자동 실행"으로 말하지 않는다', () => {
    for (const area of OPS_AREAS) {
      for (const wrong of ['자동 실행', '자동으로 처리', '자동 확정']) {
        expect(area.approvalBoundary, `${area.id}: ${wrong}`).not.toContain(wrong);
      }
    }
  });

  /**
   * 🔒 목적지가 **존재하고 그 기능의 화면인지** 고정한다.
   *
   * 한 번 F02 가 `/monitoring`(매장 매출 대시보드)을 가리키고 있었다. 두 화면 다 정상
   * 렌더되므로 눌러 봐도 오류가 없고, 링크 존재만 검사하는 테스트는 통과한다.
   */
  const DEEP_ROUTE: Record<string, { path: string; mustMention: string }> = {
    F02: { path: 'app/ops/checklist-status/page.tsx', mustMention: '체크리스트' },
    F03: { path: 'app/ops/schedule/page.tsx', mustMention: '근무표' },
    F04: { path: 'app/ops/attendance/page.tsx', mustMention: '근태' },
  };

  it('🔒 심화 링크는 그 기능의 실제 라우트를 가리킨다', () => {
    for (const area of OPS_AREAS) {
      const expected = DEEP_ROUTE[area.id];
      // href → 파일 경로가 실제로 대응하는지 (app router 규약).
      expect(expected.path).toBe(`app${area.href}/page.tsx`);
      const source = readFileSync(join(process.cwd(), expected.path), 'utf8');
      // 🔒 파일이 있는 것만으로는 부족하다 — 그 화면이 이 기능을 다루는지까지 본다.
      expect(source, `${area.id} 라우트가 ${expected.mustMention} 화면이 아니다`).toContain(
        expected.mustMention,
      );
    }
  });

  it('🔒 공허한 통과 방지 — 엉뚱한 라우트는 실제로 걸린다', () => {
    // positive control: 매출 대시보드는 "체크리스트" 화면이 아니다.
    const monitoring = readFileSync(join(process.cwd(), 'lib/surfaces.ts'), 'utf8');
    expect(monitoring).toContain('매장 모니터링');
    expect(readFileSync(join(process.cwd(), 'app/ops/checklist-status/page.tsx'), 'utf8'))
      .not.toContain('매장 모니터링');
  });
});

describe('groupByArea', () => {
  it('🔒 공허한 통과 방지 — 항목이 실제로 자기 영역에 들어간다', () => {
    const groups = groupByArea(briefingOf([item({ feature_id: 'F03' })]));
    expect(groups.find((g) => g.area.id === 'F03')!.items).toHaveLength(1);
    expect(groups.find((g) => g.area.id === 'F02')!.items).toHaveLength(0);
  });

  it('운영 영역이 아닌 기능은 어디에도 들어가지 않는다', () => {
    const groups = groupByArea(briefingOf([item({ feature_id: 'F05' })]));
    expect(groups.every((g) => g.items.length === 0)).toBe(true);
  });

  it('🔒 긴급은 빼고 묶는다 — 배너가 이미 소유한다', () => {
    const urgent = item({ id: 'urgent', feature_id: 'F04', severity: 'critical' });
    const normal = item({ id: 'normal', feature_id: 'F04' });
    const groups = groupByArea(briefingOf([urgent, normal]));

    expect(groups.find((g) => g.area.id === 'F04')!.items.map((i) => i.id)).toEqual(['normal']);
  });

  it('브리핑이 없어도 영역 셋은 그대로 있다 (칸이 사라지지 않는다)', () => {
    const groups = groupByArea(null);
    expect(groups).toHaveLength(3);
    expect(groups.every((g) => g.items.length === 0)).toBe(true);
  });
});

describe('운영 화면 문구', () => {
  const source = readFileSync(join(process.cwd(), 'app/ops/page.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '');

  it('🔒 공허한 통과 방지 — 주석은 걷히고 코드는 남는다', () => {
    expect(source).toContain('ops-boundary');
    expect(source).not.toContain('자기가 한 것으로 믿는다');
  });

  it('🔒 승인 경계를 화면에 실제로 렌더한다', () => {
    expect(source).toContain('area.approvalBoundary');
  });

  it('🔒 자료를 못 읽으면 "없다"고 말하지 않는다', () => {
    expect(source).toContain('불러오지 못했습니다');
  });
});

describe('심화 화면 링크 무결성', () => {
  /**
   * ⚠️ 이 검사는 원래 `surfaces` 레지스트리에 키가 **있는지만** 봤다. `/monitoring` 은
   *    실재하는 키였으므로 F02 가 매출 대시보드를 가리켜도 통과했다 —
   *    **존재 검사는 목적지가 맞는지 묻지 않는다.** 지금은 파일 실재 + 그 화면이
   *    해당 기능을 다루는지까지 본다(위 `영역 정의`).
   */
  it('🔒 모든 영역의 목적지 파일이 실재한다', () => {
    expect(OPS_AREAS.length).toBeGreaterThan(0);
    for (const area of OPS_AREAS) {
      const path = join(process.cwd(), `app${area.href}/page.tsx`);
      expect(existsSync(path), `${area.href} 가 실재하지 않는다`).toBe(true);
    }
  });

  it('🔒 공허한 통과 방지 — 없는 라우트는 실제로 없다고 나온다', () => {
    expect(existsSync(join(process.cwd(), 'app/ops/no-such-surface/page.tsx'))).toBe(false);
  });
});
