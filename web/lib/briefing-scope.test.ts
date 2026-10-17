import { describe, expect, it } from 'vitest';

import {
  briefingScope,
  foldedSentence,
  objectParticle,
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
    deadline_notices: [],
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

describe('objectParticle — 받침을 보고 조사를 고른다', () => {
  it('🔴 `9곳를` 이라고 말하지 않는다', () => {
    // 실측 화면(2026-08-25): *"정상 매장 9곳를 접어 뒀습니다"*.
    // 렌더는 성공하고 **문장만 틀렸다** — 구조 센서는 이런 것을 못 본다.
    expect(objectParticle('정상 매장 9곳')).toBe('을');
    expect(objectParticle('덜 급한 결정 2건')).toBe('을');
    expect(objectParticle('관측 지표 3개')).toBe('를');
  });

  it('🔒 한글이 아닌 끝은 `를` 로 둔다', () => {
    // 숫자·영문 뒤의 조사는 읽는 법에 따라 달라져서 규칙으로 정할 수 없다.
    expect(objectParticle('F05')).toBe('를');
    expect(objectParticle('')).toBe('를');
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

  it('🔴 문장 **끝까지** 본다 — 조사가 틀려도 앞부분은 맞다', () => {
    /*
      🔴 `toContain('덜 급한 결정 5건')` 은 뒤에 무엇이 붙든 통과한다. 그래서
         `…9곳를 접어 뒀습니다` 가 화면에 그대로 떠 있었다(실측 2026-08-25).
         앞부분이 참이면 검증자도 넘어간다 — 문장은 끝까지 봐야 한다.
    */
    const scope = briefingScope(
      briefing({
        store_scope: ['s1', 's2', 's3'],
        decision_items: [item('a', 's1')],
        normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 2 }),
      }),
    )!;
    expect(foldedSentence(scope)).toBe('덜 급한 결정 2건 · 정상 매장 2곳을 접어 뒀습니다');
  });

  it('🔒 받침 없는 항목으로 끝나면 `를` 이다', () => {
    const scope = briefingScope(
      briefing({
        store_scope: ['s1'],
        decision_items: [item('a', 's1')],
        normal_summary: normalSummary({ metric_count: 3 }),
      }),
    )!;
    expect(foldedSentence(scope)).toBe('관측 지표 3개를 접어 뒀습니다');
  });

  it('🔒 "접었다"(아직 남아 있다)를 "끝났다"(더 볼 것이 없다)로 말하지 않는다', () => {
    // ⚠️ 자동 종결 건수는 **이 파일의 것이 아니다.** 한 번 넣었다가 뺐다 —
    //    `briefing-triage.autoClosedCount()` 가 임자이고 `/today` 가 전용 구획으로
    //    그린다. 둘로 두면 "모름"의 처리가 갈렸다(임자는 null, 여기는 0).
    const scope = briefingScope(
      briefing({ normal_summary: normalSummary({ suppressed_nonurgent_decision_count: 2 }) }),
    )!;
    expect(foldedSentence(scope)).toContain('접어 뒀습니다');
    expect(foldedSentence(scope)).not.toContain('끝난');
  });
});
