import { describe, expect, it } from 'vitest';

import { parseLiveFeature } from './live-feature-types';
import { TASK_STATUS_LABEL } from './staff-tasks';

/**
 * `staff`(오늘 할 일) 표면의 live 배선 — PLAN_47 Phase 3.
 *
 *   backend `/v1/operations/daily-status` (operations.py:2860, `FeatureEnvelopeDTO`)
 *   BFF     `/api/operations/daily-status` (이미 존재)
 *
 * PLAN_47 §5.1은 이 표면을 "근태 read model 23개 중 무엇을 쓸지 선택이 먼저"로 미뤄 뒀지만,
 * 실측하니 **선택할 것이 없었다** — `daily-status`가 이미 표준 봉투(`FeatureEnvelopeDTO`)로
 * 오늘 업무·수동 점검을 함께 돌려주고, **모바일이 이미 그 계약을 파싱하고 있다**
 * (`archive/mobile/lib/daily-operations.ts:125`). 웹만 안 쓰고 있었다.
 *
 * 🔒 이 표면의 값은 "몇 개 했나"가 아니라 **"무엇이 남았고 증빙이 있나"** 다.
 * 증빙 없는 완료를 완료로 그리면 사진 체크의 의미가 사라진다.
 */

const task = (over: Record<string, unknown> = {}) => ({
  id: 't1', title: '오픈 청소 사진', status: 'done', due_at: '2026-08-16T01:00:00Z',
  evidence_ref: 'storage:photo/1', ...over,
});

const envelope = (data: Record<string, unknown>, evidence: unknown[] = []) => ({
  data: { business_date: '2026-08-16', tasks: [task()], manual_checks: [], ...data },
  data_source_mode: 'LIVE',
  delivery_evidence_level: 'LOCAL_INTEGRATED',
  effect_capability: 'PROPOSAL_ONLY',
  source_evidence: evidence,
  projection_as_of: '2026-08-16T02:00:00Z',
  available_actions: ['complete_task'],
});

describe('staff surface (오늘 할 일)', () => {
  it('projects today tasks into cards', () => {
    const view = parseLiveFeature('staff', envelope({}));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(1);
    expect(view!.cards[0].id).toBe('t1');
  });

  it('counts what is left, not only what is done', () => {
    const view = parseLiveFeature('staff', envelope({
      tasks: [task(), task({ id: 't2', status: 'pending', evidence_ref: null })],
    }));
    const left = view!.metrics.find((m) => m.label === '남은 업무');
    expect(left!.value).toBe('1');
    expect(left!.tone).toBe('warn');
  });

  it('🔒 marks a completed task that has no evidence', () => {
    // 증빙 없는 완료를 완료로 그리면 사진 체크의 의미가 사라진다.
    const view = parseLiveFeature('staff', envelope({
      tasks: [task({ status: 'done', evidence_ref: null })],
    }));
    expect(JSON.stringify(view!.cards[0])).toContain('증빙 없음');
  });

  it('refuses a task without an id or title', () => {
    expect(parseLiveFeature('staff', envelope({ tasks: [task({ id: null })] }))).toBeNull();
    expect(parseLiveFeature('staff', envelope({ tasks: [task({ title: null })] }))).toBeNull();
  });

  it('refuses a response with no business date — an undated checklist is meaningless', () => {
    expect(parseLiveFeature('staff', envelope({ business_date: null }))).toBeNull();
  });

  it('accepts a day with no tasks', () => {
    const view = parseLiveFeature('staff', envelope({ tasks: [] }));
    expect(view).not.toBeNull();
    expect(view!.cards).toHaveLength(0);
  });

  it('carries the envelope provenance through instead of inventing it', () => {
    const view = parseLiveFeature('staff', envelope({}));
    expect(view!.sourceMode).toBe('LIVE');
    expect(view!.effectCapability).toBe('PROPOSAL_ONLY');
  });

  it('reports staleness from the envelope source evidence', () => {
    const view = parseLiveFeature('staff', envelope({}, [{ freshness: { is_stale: true } }]));
    expect(view!.stale).toBe(true);
  });

  it('refuses prototype payloads', () => {
    expect(parseLiveFeature('staff', envelope({ static_prototype: true }))).toBeNull();
  });
});

describe('직원이 읽을 수 있는 말로 그린다', () => {
  const cardOf = (over: Record<string, unknown> = {}) =>
    parseLiveFeature('staff', envelope({ tasks: [task(over)] }))!.cards[0];

  it('🔴 마감을 ISO 원문으로 보여주지 않는다 — 그리고 UTC 로 읽히면 안 된다', () => {
    // `2026-08-24T14:59:00Z` 는 서울 24일 23:59 다. 원문을 그대로 두면 직원은
    // **오후 2시 59분 마감**으로 읽는다. 9시간짜리 오해다.
    const body = cardOf({ due_at: '2026-08-24T14:59:00Z' }).body;
    expect(body, 'ISO 원문이 그대로 노출됐다').not.toContain('T14:59');
    expect(body).not.toContain('Z');
    expect(body).toContain('23:59');
  });

  it('마감이 없으면 없다고 말한다', () => {
    expect(cardOf({ due_at: null }).body).toContain('미정');
  });

  it('🔴 상태를 영문 코드로 보여주지 않는다', () => {
    expect(cardOf({ status: 'todo' }).status).toBe(TASK_STATUS_LABEL.todo);
    expect(cardOf({ status: 'in_progress' }).status).toBe(TASK_STATUS_LABEL.in_progress);
    expect(cardOf({ status: 'todo' }).status).not.toBe('todo');
  });

  it('증빙 없는 완료는 우리말 상태에 사유가 붙는다', () => {
    expect(cardOf({ status: 'done', evidence_ref: null }).status).toBe(
      `${TASK_STATUS_LABEL.done} · 증빙 없음`,
    );
  });

  it('모르는 상태는 그 값이라도 보인다 — 빈 칸을 남기지 않는다', () => {
    expect(cardOf({ status: 'future_state' }).status).toBe('future_state');
  });
});

describe('P71-F022 완료 기록을 요청과 구별해 그린다', () => {
  const cardOf = (over: Record<string, unknown> = {}) =>
    parseLiveFeature('staff', envelope({ tasks: [task(over)] }))!.cards[0];

  it('원본 상태 코드를 카드에 싣는다 — 완료 버튼은 우리말 라벨이 아니라 이 값으로 판단한다', () => {
    expect(cardOf({ status: 'todo', evidence_ref: null }).taskStatus).toBe('todo');
    expect(cardOf({ status: 'in_progress', evidence_ref: null }).taskStatus).toBe('in_progress');
    expect(cardOf({ status: 'done' }).taskStatus).toBe('done');
  });

  it('담당자가 직접 완료로 표시했으면 서울 시각과 함께 그렇게 말한다', () => {
    const body = cardOf({
      status: 'done', assignee_id: 'staff-1', completed_by: 'staff-1',
      completed_at: '2026-08-16T05:05:00Z',
    }).body;
    expect(body).toContain('담당자가 14:05에 완료 표시');
    expect(body).not.toContain('Z');
  });

  it('🔒 다른 사람이 대신 표시했으면 직접 완료와 구별해 말한다', () => {
    const body = cardOf({
      status: 'done', assignee_id: 'staff-1', completed_by: 'owner-1',
      completed_at: '2026-08-16T05:05:00Z',
    }).body;
    expect(body).toContain('관리자가 14:05에 대신 완료 표시');
    expect(body).not.toContain('담당자가 14:05에 완료 표시');
  });

  it('완료 기록이 없는 과거 완료는 지어낸 문장을 붙이지 않는다', () => {
    const body = cardOf({ status: 'done', completed_by: null, completed_at: null }).body;
    expect(body).not.toContain('완료 표시');
  });

  it('완료되지 않은 업무에는 완료 문장이 붙지 않는다', () => {
    const body = cardOf({
      status: 'todo', evidence_ref: null, completed_by: 'staff-1',
      completed_at: '2026-08-16T05:05:00Z',
    }).body;
    expect(body).not.toContain('완료 표시');
  });
});
