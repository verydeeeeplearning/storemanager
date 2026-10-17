/**
 * 공통 쓰기 표면 (PLAN_54 x1).
 *
 * 🔒 규칙을 **한 자리로 모았다면, 규칙 검사도 한 자리에서** 해야 의미가 있다. 예전에는
 *    "영구 차단에 '잠시 후' 금지" 를 `incident-closure.test.ts` 와
 *    `inventory-entry.test.ts` 가 각각 자기 함수에 대해서만 확인했고, 그래서 새로 생긴
 *    문장(준비실·고객 응대·홍보)은 **아무도 확인하지 않았다.** 여기서는 등록부 전체를
 *    돈다 — 주어를 추가하면 자동으로 검사 대상이 된다.
 */
import { describe, expect, it } from 'vitest';

import { WRITE_SUBJECTS, writeCopy, writeOutcome, type WriteOutcome } from './write-action';

type SubjectName = keyof typeof WRITE_SUBJECTS;

const NAMES = Object.keys(WRITE_SUBJECTS) as SubjectName[];

const KINDS: WriteOutcome['kind'][] = [
  'applied',
  'conflict',
  'denied',
  'gated',
  'invalid',
  'failed',
];

/**
 * 각 주어의 문장에 **있으면 안 되는** 남의 명사.
 *
 * 🔴 이것이 이 파일의 핵심이다. 화면 6장이 남의 문장을 빌려 쓰고 있었는데, 빌린 문장은
 *    문법적으로 멀쩡해서 렌더도 되고 기존 테스트도 통과했다([[existence-check-is-not-correctness]]).
 *
 * 🔒 `Record<SubjectName, …>` 이라 주어를 추가하면 **컴파일이 막는다** — 표가 낡은 채로
 *    검사만 통과하는 상태가 생기지 않는다.
 */
const FOREIGN: Record<SubjectName, readonly string[]> = {
  forecast: ['사고', '발주', '고객', '홍보', '지원사업'],
  member: ['발주', '사고 상태', '홍보 계획', '지원사업'],
  incident: ['발주', '고객', '홍보', '지원사업'],
  order: ['사고', '고객', '홍보', '지원사업'],
  inventory: ['사고', '고객', '홍보', '지원사업'],
  customer: ['사고', '발주', '홍보', '지원사업'],
  campaign: ['사고', '발주', '고객', '지원사업'],
  dossier: ['사고', '발주', '고객', '홍보'],
  dossierStart: ['사고', '발주', '고객', '홍보'],
  requirementConfirm: ['사고', '발주', '고객', '홍보'],
  manualCheck: ['사고', '발주', '고객', '홍보', '지원사업'],
  standard: ['사고', '발주', '고객', '홍보', '지원사업'],
  autonomy: ['사고', '발주', '고객', '홍보', '지원사업'],
};

describe('영구 차단과 일시 장애를 접지 않는다', () => {
  it.each(NAMES)('%s: 권한·게이트·충돌에 "잠시 후" 를 붙이지 않는다', (name) => {
    for (const kind of ['denied', 'gated', 'conflict'] as const) {
      expect(writeCopy({ kind }, WRITE_SUBJECTS[name])).not.toContain('잠시 후');
    }
  });

  it.each(NAMES)('%s: 진짜 일시 장애에는 붙인다 — 안 붙이면 재시도 안내가 없다', (name) => {
    expect(writeCopy({ kind: 'failed' }, WRITE_SUBJECTS[name])).toContain('잠시 후');
  });

  it.each(NAMES)('%s: 충돌은 새로 고치라고, 게이트는 기다려도 안 된다고 말한다', (name) => {
    expect(writeCopy({ kind: 'conflict' }, WRITE_SUBJECTS[name])).toContain('새로 고쳐');
    expect(writeCopy({ kind: 'gated' }, WRITE_SUBJECTS[name])).toContain('기다린다고');
  });

  it.each(NAMES)('%s: 성공에는 아무 말도 하지 않는다', (name) => {
    expect(writeCopy({ kind: 'applied' }, WRITE_SUBJECTS[name])).toBe('');
  });
});

describe('자기 화면의 말로 한다', () => {
  it.each(NAMES)('%s: 남의 명사가 섞이지 않는다', (name) => {
    const said = KINDS.map((kind) => writeCopy({ kind }, WRITE_SUBJECTS[name])).join(' ');
    for (const foreign of FOREIGN[name]) {
      expect(said).not.toContain(foreign);
    }
  });

  it('🔒 조사가 어절에 붙어 있어 문장이 이어 붙는다', () => {
    expect(writeCopy({ kind: 'conflict' }, WRITE_SUBJECTS.order)).toBe(
      '그 사이에 발주안이 바뀌었습니다. 화면을 새로 고쳐 지금 판을 확인한 뒤 다시 시도해 주세요.',
    );
    expect(writeCopy({ kind: 'denied' }, WRITE_SUBJECTS.customer)).toBe(
      '이 매장의 고객 응대를 변경할 권한이 없습니다.',
    );
  });

  it('🔴 준비실은 준비실 말을 한다 — 예전에는 발주안이라고 했다', () => {
    const said = writeCopy({ kind: 'conflict' }, WRITE_SUBJECTS.dossier);
    expect(said).toContain('준비 상태가');
    expect(said).not.toContain('발주안');
  });
});

describe('봉투가 성공 판정을 정한다', () => {
  it('🔴 같은 응답이 봉투에 따라 성공이기도 실패이기도 하다', () => {
    const feature = { data: { case_id: 'x' }, available_actions: [] };
    expect(writeOutcome(201, feature, 'data')).toEqual({ kind: 'applied' });
    expect(writeOutcome(201, feature, 'item')).toEqual({ kind: 'failed' });

    const mutation = { status: 'created', item: { id: 'x' } };
    expect(writeOutcome(201, mutation, 'item')).toEqual({ kind: 'applied' });
    expect(writeOutcome(201, mutation, 'data')).toEqual({ kind: 'failed' });
  });

  it('🔒 2xx 라도 봉투가 비면 성공이 아니다 — 새로 그릴 근거가 없다', () => {
    expect(writeOutcome(200, { item: null }, 'item')).toEqual({ kind: 'failed' });
    expect(writeOutcome(200, { data: 'not-an-object' }, 'data')).toEqual({ kind: 'failed' });
    expect(writeOutcome(200, null, 'item')).toEqual({ kind: 'failed' });
    expect(writeOutcome(200, [{ item: {} }], 'item')).toEqual({ kind: 'failed' });
  });

  it('🔒 `bare` 는 본문 자체가 결과다 — 그래도 **객체는 요구한다**', () => {
    expect(writeOutcome(201, { planId: 'p1', state: 'draft' }, 'bare')).toEqual({
      kind: 'applied',
    });
    // 🔴 여기를 안 적으면 `bare` 가 "2xx 면 무조건 성공" 으로 무너져도 아무 신호가 없다
    //    (뮤테이션으로 실제 확인했다 — 이 세 줄이 없을 때 스위트가 통째로 초록이었다).
    expect(writeOutcome(200, null, 'bare')).toEqual({ kind: 'failed' });
    expect(writeOutcome(200, [1], 'bare')).toEqual({ kind: 'failed' });
    expect(writeOutcome(200, 'ok', 'bare')).toEqual({ kind: 'failed' });
  });

  it('🔒 영구 차단은 상태 코드에서 갈린다', () => {
    expect(writeOutcome(403, {}, 'item')).toEqual({ kind: 'denied' });
    expect(writeOutcome(409, {}, 'item')).toEqual({ kind: 'conflict' });
    expect(writeOutcome(422, {}, 'item')).toEqual({ kind: 'invalid' });
    expect(writeOutcome(400, {}, 'item')).toEqual({ kind: 'invalid' });
  });

  it('🔒 503 은 기능 플래그가 실려 있을 때만 게이트다 — 아니면 그냥 장애다', () => {
    expect(writeOutcome(503, { featureFlag: 'F06_X' }, 'data')).toEqual({ kind: 'gated' });
    expect(writeOutcome(503, {}, 'data')).toEqual({ kind: 'failed' });
    expect(writeOutcome(503, { featureFlag: 7 }, 'data')).toEqual({ kind: 'failed' });
  });
});
