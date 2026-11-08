import { describe, expect, it } from 'vitest';

import { parseObjection, parseObjections } from './schedule-objections';

const BASE = {
  objection_id: 'o1',
  confirmation_id: 'c1',
  cycle_id: 'y1',
  store_id: 's1',
  draft_version: 2,
  staff_id: 'a',
  assignment_id: null,
  reason: '수업이 있습니다',
  created_at: '2026-07-10T01:00:00Z',
  current: true,
  state: 'open',
  response: null,
};

describe('근무표 이견 파서', () => {
  it('열린 이견과 답변이 있는 이견을 읽는다', () => {
    expect(parseObjection(BASE)?.state).toBe('open');
    const answered = parseObjection({
      ...BASE,
      state: 'answered',
      response: {
        response_id: 'r1',
        outcome: 'revision_planned',
        note: '조정하겠습니다',
        created_at: '2026-07-11T01:00:00Z',
      },
    });
    expect(answered?.response?.outcome).toBe('revision_planned');
  });

  it('🔒 상태와 답변이 어긋나면 그리지 않는다', () => {
    expect(parseObjection({ ...BASE, state: 'answered' })).toBeNull();
    expect(
      parseObjection({
        ...BASE,
        response: { response_id: 'r', outcome: 'noted_no_change', note: 'x', created_at: 't' },
      }),
    ).toBeNull();
  });

  it('모르는 답변 종류나 모양은 null', () => {
    expect(
      parseObjection({
        ...BASE,
        state: 'answered',
        response: { response_id: 'r', outcome: 'approved', note: 'x', created_at: 't' },
      }),
    ).toBeNull();
    expect(parseObjections({ items: [BASE, { reason: 1 }] })).toBeNull();
    expect(parseObjections({ items: [BASE] })).toHaveLength(1);
  });
});
