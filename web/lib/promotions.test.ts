import { describe, expect, it } from 'vitest';

import {
  RECORD_ONLY_NOTE,
  SELF_JUDGING_FROM,
  capabilityLabel,
  decisionBody,
  loadOutcome,
  parsePromotions,
  promotionSentence,
} from './promotions';

const ROW = {
  id: '11111111-1111-4111-8111-111111111111',
  capability: 'EXE-01',
  from_level: 'L2',
  to_level: 'L3',
  status: 'pending',
  decided_by: null,
  created_at: '2026-08-31T01:00:00Z',
};

function view(...items: unknown[]) {
  return parsePromotions({ status: 'ok', items });
}

describe('승급 검토함 — 파서', () => {
  it('🔒 양성 대조 — 온전한 행은 그대로 읽힌다', () => {
    // 열거가 공허하면 아래 "버린다" 단언들이 전부 무의미하다.
    const { pending } = view(ROW);
    expect(pending).toHaveLength(1);
    expect(pending[0].capabilityLabel).toBe('점검');
    expect(pending[0].fromLevel).toBe(2);
    expect(pending[0].toLevel).toBe(3);
  });

  it('🔴 기다리는 것과 결정된 것을 가른다', () => {
    // 섞으면 점주가 이미 정한 것을 다시 정하려 하고, 백엔드가 거부하므로
    // "버튼이 안 먹는다" 로 보인다.
    const { pending, decided } = view(ROW, { ...ROW, id: 'b', status: 'approved' });
    expect(pending.map((r) => r.id)).toEqual([ROW.id]);
    expect(decided.map((r) => r.status)).toEqual(['approved']);
  });

  it('🔴 레벨을 못 읽으면 그 행을 버린다 — 부분적으로 그린 행은 아무 말도 못 한다', () => {
    expect(view({ ...ROW, to_level: 'Lx' }).pending).toEqual([]);
    expect(view({ ...ROW, to_level: 9 }).pending).toEqual([]);
    expect(view({ ...ROW, status: 'weird' }).pending).toEqual([]);
  });

  it('⚠️ 모르는 capability 는 **코드 그대로** 보여 준다', () => {
    // 그럴듯한 이름을 붙이면 점주가 엉뚱한 기능의 자율도를 올린다.
    expect(capabilityLabel('ZZZ-99')).toBe('ZZZ-99');
    expect(capabilityLabel('MON-03')).toBe('지원사업');
  });

  it('🔒 빈 목록은 오류가 아니다', () => {
    expect(parsePromotions({ status: 'ok', items: [] })).toEqual({ pending: [], decided: [] });
    expect(parsePromotions(null)).toEqual({ pending: [], decided: [] });
  });
});

describe('승급 검토함 — 문장', () => {
  const row = (from: number, to: number) => ({
    ...view({ ...ROW, from_level: `L${from}`, to_level: `L${to}` }).pending[0],
  });

  it('🥇 레벨 숫자를 화면 문장에 넣지 않는다', () => {
    // `L2 → L3` 는 우리 어휘지 점주의 것이 아니다.
    for (const [from, to] of [
      [0, 1],
      [2, 3],
      [3, 4],
    ] as const) {
      expect(promotionSentence(row(from, to))).not.toMatch(/L[0-4]/);
    }
  });

  it('🔴 경계를 넘는 승급은 매번 확인하지 않는 쪽을 **고르는 것**이라고 말한다', () => {
    // 🔴 2026-10-08 (PLAN_70 D-42): 예전에는 "맡깁니다" 라고 일이 벌어진 것처럼 말했다.
    //    승인이 쓰는 `autonomy_state` 를 읽는 코드가 없어서 그 말은 사실이 아니었다.
    const sentence = promotionSentence(row(SELF_JUDGING_FROM - 1, SELF_JUDGING_FROM));
    expect(sentence).toContain('맡기는 쪽을 고릅니다');
    expect(sentence).toContain('확신이 낮을 때');
  });

  it('🔒 경계 아래의 승급은 매번 확인이 **유지된다**고 말한다', () => {
    // 이것을 구별 못 하면 점주는 범위만 넓히는 승인을 "이제 안 봐도 된다" 로 읽는다.
    expect(promotionSentence(row(0, 1))).toContain('계속 매번 확인');
  });

  // 승인이 판단 방식을 바꾼다고 말하는 표현. 🔒 정규식이 아니라 **사실**이 기준이다:
  // `autonomy_state` 를 읽는 코드가 없으므로 승인은 기록만 되고 판정 자율도는 그대로다.
  const EFFECT_CLAIMS = /맡깁니다|맡겨집니다|넓어집니다|켜져|켠 뒤|빠집니다|사라집니다/;

  it('🔴 어떤 승급 문장도 승인이 판단 방식을 바꾼다고 말하지 않는다', () => {
    for (const [from, to] of [
      [0, 1],
      [1, 2],
      [2, 3],
      [3, 4],
    ] as const) {
      expect(promotionSentence(row(from, to))).not.toMatch(EFFECT_CLAIMS);
    }
  });

  it('🔒 위 검사가 공허하지 않다 — 거짓 문장은 잡는다 (대조)', () => {
    expect(EFFECT_CLAIMS.test('점검 판단을 매번 확인하지 않고 에이전트에게 맡깁니다.')).toBe(true);
    expect(EFFECT_CLAIMS.test('점검 판단을 매번 확인하지 않고 에이전트에게 맡기는 쪽을 고릅니다.')).toBe(false);
  });

  it('🔴 승인이 기록만 된다는 사실을 화면 문장으로 말한다', () => {
    expect(RECORD_ONLY_NOTE).toContain('기록만');
    expect(RECORD_ONLY_NOTE).toContain('바뀌지 않습니다');
    // 🔒 점주 어휘로 말한다 — 내부 이름과 레벨 숫자는 화면에 내지 않는다.
    expect(RECORD_ONLY_NOTE).not.toMatch(/autonomy|L[0-4]/);
  });
});

describe('승급 검토함 — 저하', () => {
  it('🔴 기능 꺼짐(503+featureFlag)에 "잠시 후" 를 말하지 않는다', () => {
    const outcome = loadOutcome(503, { detail: 'feature_disabled', featureFlag: 'F0X' });
    expect(outcome.kind).toBe('gated');
    expect(outcome.kind !== 'ok' && outcome.message).not.toContain('잠시');
  });

  it('🔒 권한 없음은 재로그인을 안내한다', () => {
    for (const status of [401, 403]) {
      const outcome = loadOutcome(status, {});
      expect(outcome.kind).toBe('denied');
    }
  });

  it('🔒 그 밖의 실패만 재시도를 말한다', () => {
    const outcome = loadOutcome(502, {});
    expect(outcome.kind).toBe('failed');
    expect(outcome.kind !== 'ok' && outcome.message).toContain('잠시 후');
  });

  it('🔒 2xx 는 통과', () => {
    expect(loadOutcome(200, {})).toEqual({ kind: 'ok' });
  });
});

describe('승급 검토함 — 결정 본문', () => {
  it('🔒 백엔드 계약과 같은 모양이다 (decision + reason)', () => {
    // 정본: `PromotionDecisionBody{decision: Literal['approve','reject'], reason: 1..500}`
    expect(decisionBody('reject', '아직 이르다')).toEqual({
      decision: 'reject',
      reason: '아직 이르다',
    });
  });
});
