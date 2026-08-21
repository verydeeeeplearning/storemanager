import { describe, expect, it } from 'vitest';

import { GOAL_LABEL_FOR_TEST, goalLabel } from '@/lib/goal-labels';
import { refDisplay } from '@/lib/ref-display';

/**
 * 케이스 상세가 **읽히는가** (PLAN_54 C1 Phase 2).
 *
 * 🔴 상세의 첫 줄이 `goal:daily-store-operations` 였고, 확정 사실·근거는
 *    `evidence:cheongsolro9-demo:…` 였다. 값은 옳고 렌더도 성공한다 — 읽을 수 없다는
 *    것만이 문제라 어떤 기존 검사도 걸리지 않았다.
 *
 * 백엔드 어휘와의 동기화는 `test/harness/test_goal_ref_parity.py` 가 파이썬 원본을
 * 읽어 강제한다. 여기서는 **화면에 나가는 문자열의 규칙**을 본다.
 */

describe('goalLabel', () => {
  it('알려진 목표는 한국어 문장이 된다', () => {
    expect(goalLabel('goal:daily-store-operations')).toBe('매장 하루 운영을 정상으로 유지합니다');
  });

  it('🔒 모르는 목표는 감추지 않고 원문을 남긴다', () => {
    // `grants.py` 는 호출자가 준 `goal_ref` 를 패턴만 검사하고 그대로 저장한다 —
    // 어휘 밖의 값이 화면에 도달할 수 있다. 빈칸으로 두면 *목표가 없는 케이스*처럼 보인다.
    expect(goalLabel('goal:something-new')).toContain('goal:something-new');
  });

  it('값이 없으면 "없다"고 말한다 — 빈칸을 남기지 않는다', () => {
    expect(goalLabel(null)).toBe('목표가 지정되지 않았습니다');
    expect(goalLabel('')).toBe('목표가 지정되지 않았습니다');
  });

  it('라벨에 영문 slug 를 그대로 옮겨 적지 않았다', () => {
    for (const [ref, label] of Object.entries(GOAL_LABEL_FOR_TEST)) {
      expect(label, `${ref}`).toMatch(/[가-힣]/);
      expect(label, `${ref}`).not.toContain('goal:');
    }
  });
});

describe('refDisplay — 지우지 말고 쪼갠다', () => {
  it('종류는 사람 말로, 식별자는 그대로', () => {
    expect(refDisplay('evidence:cheongsolro9-demo:margin-chilgok')).toEqual({
      kind: '근거',
      token: 'cheongsolro9-demo:margin-chilgok',
    });
  });

  it('🔒 모르는 종류는 원문을 통째로 남긴다 — 무엇의 식별자인지 잃지 않는다', () => {
    expect(refDisplay('quantum-thing:abc')).toEqual({ kind: null, token: 'quantum-thing:abc' });
  });

  it('구분자가 없으면 그대로 둔다', () => {
    expect(refDisplay('bare-token')).toEqual({ kind: null, token: 'bare-token' });
  });

  it('종류만 있고 뒤가 비면 쪼개지 않는다', () => {
    expect(refDisplay('evidence:')).toEqual({ kind: null, token: 'evidence:' });
  });

  it('🔒 토큰은 항상 원문에서 나온다 — 지어내지 않는다', () => {
    for (const ref of [
      'evidence:a',
      'decision:b:c',
      'unknown:d',
      'nocolon',
      'audit:x/y.z',
    ]) {
      expect(ref, ref).toContain(refDisplay(ref).token);
    }
  });
});
