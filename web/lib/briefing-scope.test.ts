import { describe, expect, it } from 'vitest';

import {
  autoClosedSentence,
  briefingScope,
  foldedSentence,
  scopeSentence,
} from '@/lib/briefing-scope';
import type { ManagerBriefing, ManagerBriefingItem } from '@/lib/manager-types';
import { normalSummary } from '@/lib/normal-summary';

/**
 * 매장 수의 **단일 출처** (PLAN_54 C1 Phase 1).
 *
 * 🔴 두 화면이 정상 매장 수를 9와 12로 다르게 말하고 있었다 — `/today` 는
 *    `store_scope.length` 에서 빼서, `/notifications` 는 `normal_summary.store_count` 를
 *    그대로 읽어서. 뒤엣것은 *정상* 매장 수가 아니라 **전체** 매장 수다.
 */

function item(id: string, storeId: string | null): ManagerBriefingItem {
  return {
    id,
    case_id: `case-${id}`,
    title: `항목 ${id}`,
    feature_id: 'F01',
    store: storeId ? { id: storeId, name: `매장 ${storeId}` } : null,
    user_attention: 'decision',
    severity: 'normal',
    lifecycle: 'detected',
    execution_status: 'not_executed',
    status_basis: 'INTERNAL_STATE',
    impact_summary: null,
    agent_work_summary: null,
    next_action_kind: 'REVIEW',
    next_action_label: null,
  } as unknown as ManagerBriefingItem;
}

function briefing(overrides: Partial<ManagerBriefing> = {}): ManagerBriefing {
  return {
    as_of: '2026-08-21T09:00:00+09:00',
    source_freshness: 'fresh',
    store_scope: ['s1', 's2', 's3'],
    decision_items: [],
    in_progress_items: [],
    connection_warnings: [],
    normal_summary: normalSummary(),
    ...overrides,
  } as unknown as ManagerBriefing;
}

describe('briefingScope — 세는 자리를 하나로 모은다', () => {
  it('브리핑이 없으면 null 이다 — 0 을 지어내지 않는다', () => {
    expect(briefingScope(null)).toBeNull();
  });

  it('확인할 매장은 **서로 다른** 매장 수다 — 같은 매장의 두 항목을 두 번 세지 않는다', () => {
    const scope = briefingScope(
      briefing({ decision_items: [item('a', 's1'), item('b', 's1'), item('c', 's2')] }),
    );
    expect(scope?.attentionStoreCount).toBe(2);
    expect(scope?.normalStoreCount).toBe(1);
  });

  it('진행 중 항목의 매장도 "확인할 곳" 에 든다', () => {
    const scope = briefingScope(
      briefing({ decision_items: [item('a', 's1')], in_progress_items: [item('b', 's2')] }),
    );
    expect(scope?.attentionStoreCount).toBe(2);
  });

  it('매장 없는 항목은 세지 않는다 — 매장 미지정은 매장이 아니다', () => {
    const scope = briefingScope(briefing({ decision_items: [item('a', null)] }));
    expect(scope?.attentionStoreCount).toBe(0);
    expect(scope?.normalStoreCount).toBe(3);
  });

  it('🔒 범위 밖 매장을 가리켜도 "정상 -1곳" 이 나가지 않는다', () => {
    const scope = briefingScope(
      briefing({
        store_scope: ['s1'],
        decision_items: [item('a', 's1'), item('b', 's9'), item('c', 's8')],
      }),
    );
    expect(scope?.normalStoreCount).toBe(0);
  });

  it('🔴 접힌 결정 수를 백엔드 필드에서 읽는다 — 이 값은 렌더된 적이 없었다', () => {
    const scope = briefingScope(
      briefing({ normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 5 }) }),
    );
    expect(scope?.suppressedCount).toBe(5);
  });

  it('숫자가 아닌 값은 0 으로 떨어진다 — NaN 이 화면에 나가면 안 된다', () => {
    const scope = briefingScope(
      briefing({
        normal_summary: normalSummary({
          metric_count: undefined as unknown as number,
          suppressed_nonurgent_decision_count: -3,
        }),
      }),
    );
    expect(scope?.metricCount).toBe(0);
    expect(scope?.suppressedCount).toBe(0);
  });
});

describe('문장 — 분자와 분모가 같을 때 우스워지지 않는다', () => {
  const scope = (attention: number, total: number) =>
    briefingScope(
      briefing({
        store_scope: Array.from({ length: total }, (_, index) => `s${index}`),
        decision_items: Array.from({ length: attention }, (_, index) => item(`i${index}`, `s${index}`)),
      }),
    )!;

  it('0곳이면 "모두 정상"', () => {
    expect(scopeSentence(scope(0, 3))).toBe('매장 3곳 모두 정상입니다.');
  });

  it('전부면 "전부 확인이 필요" — "3곳 중 3곳만" 이라 말하지 않는다', () => {
    expect(scopeSentence(scope(3, 3))).toBe('매장 3곳 전부 확인이 필요합니다.');
  });

  it('일부면 분자와 분모를 함께 말한다', () => {
    expect(scopeSentence(scope(1, 3))).toBe('매장 3곳 중 1곳만 확인하면 됩니다.');
  });
});

describe('접힘 문장 — 얼마나 줄였는지', () => {
  it('접은 것이 없으면 null 이다 — 0건을 말하면 소음이다', () => {
    const scope = briefingScope(
      briefing({
        store_scope: ['s1'],
        decision_items: [item('a', 's1')],
        normal_summary: normalSummary(),
      }),
    )!;
    expect(foldedSentence(scope)).toBeNull();
  });

  it('접힌 결정 수를 문장으로 낸다', () => {
    const scope = briefingScope(
      briefing({ normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 5 }) }),
    )!;
    expect(foldedSentence(scope)).toContain('덜 급한 결정 5건');
  });

  it('🔒 "접었다" 와 "끝났다" 를 한 문장에 뭉개지 않는다', () => {
    const scope = briefingScope(
      briefing({
        normal_summary: normalSummary({
          suppressed_nonurgent_decision_count: 2,
          auto_closed_count: 4,
        }),
      }),
    )!;
    expect(foldedSentence(scope)).not.toContain('끝난');
    expect(autoClosedSentence(scope)).toBe('손대지 않아도 끝난 일 4건');
  });

  it('자동 종결이 0이면 그 줄은 나오지 않는다', () => {
    const scope = briefingScope(briefing())!;
    expect(autoClosedSentence(scope)).toBeNull();
  });
});
