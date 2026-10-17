import { describe, expect, it } from 'vitest';

import { GOAL_LABEL_FOR_TEST, GOAL_PREFIX_LABEL_FOR_TEST, goalLabel } from '@/lib/goal-labels';
import { refDisplay } from '@/lib/ref-display';

/**
 * 케이스 상세가 **읽히는가** (PLAN_54 C1 Phase 2).
 *
 * 🔴 상세의 첫 줄이 `goal:daily-store-operations` 였고, 확정 사실·근거는
 *    `evidence:<시드 식별자>:…` 원문이었다. 값은 옳고 렌더도 성공한다. 반면 읽을 수 없다는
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

  it('원천 ID가 붙는 목표는 접두어로 한국어 문장이 된다 (PLAN_70 6.9)', () => {
    // native 마감 Case 는 `goal:grant-deadline:<원천 UUID>` 를 세운다. 정확한 키 표에는
    // 들어갈 수 없으므로, 접두어 표가 없으면 상세 첫 줄에 UUID 원문이 나간다.
    expect(goalLabel('goal:grant-deadline:62000000-0000-0000-0000-000000000001')).toBe(
      '지원사업 신청 마감을 놓치지 않습니다',
    );
    // 접두어만 있고 ID가 없는 값은 완성된 목표가 아니다.
    expect(goalLabel('goal:grant-deadline:')).toContain('goal:grant-deadline:');
  });

  it('라벨에 영문 slug 를 그대로 옮겨 적지 않았다', () => {
    for (const [ref, label] of Object.entries({ ...GOAL_LABEL_FOR_TEST, ...GOAL_PREFIX_LABEL_FOR_TEST })) {
      expect(label, `${ref}`).toMatch(/[가-힣]/);
      expect(label, `${ref}`).not.toContain('goal:');
    }
  });
});

describe('refDisplay — 지우지 말고 쪼갠다', () => {
  /*
    🔴 **계약이 넓어졌다** (PLAN_59 Phase 8 · 리뷰 Z-01). 종전에는 `{kind, token}` 둘뿐이라
       36자 UUID 가 화면에 그대로 나갔다. 이제 `full` 이 함께 나오고, 화면은 `token` 을
       보이고 `full` 을 `title` 로 내린다 — **지우지 않고 접는다.**
  */
  it('종류는 사람 말로, 식별자는 그대로', () => {
    expect(refDisplay('evidence:franchise-demo:margin-store-a')).toEqual({
      kind: '근거',
      token: 'franchise-demo:margin-store-a',
      full: 'franchise-demo:margin-store-a',
    });
  });

  it('🔒 UUID 식별자만 앞 8자로 접는다 — 원문은 `full` 에 남는다', () => {
    expect(refDisplay('margin-snapshot:20b00c11-bebd-5c04-8cc7-0e35cc2e5f41')).toEqual({
      kind: '마진 계산 결과',
      token: '20b00c11',
      full: '20b00c11-bebd-5c04-8cc7-0e35cc2e5f41',
    });
  });

  it('🔒 같은 기록은 같은 8자를 갖고, 다른 기록은 갈린다', () => {
    const a = refDisplay('menu_cost:c8a5aa00-1111-4111-8111-111111111111').token;
    const b = refDisplay('menu_cost:c8a5aa00-1111-4111-8111-111111111111').token;
    const c = refDisplay('menu_cost:7270ecb2-1111-4111-8111-111111111111').token;
    expect(a).toBe(b);
    expect(a).not.toBe(c);
  });

  it('🔒 사람이 읽는 토큰은 자르지 않는다 (음성 대조)', () => {
    // 이것까지 자르면 뜻이 사라진다 — 자르는 근거는 *길이*가 아니라 *UUID 모양*이다.
    expect(refDisplay('evidence:franchise-demo:margin-store-a').token).toBe(
      'franchise-demo:margin-store-a',
    );
  });

  it('🔒 모르는 종류는 원문을 통째로 남긴다 — 무엇의 식별자인지 잃지 않는다', () => {
    expect(refDisplay('quantum-thing:abc')).toEqual({
      kind: null,
      token: 'quantum-thing:abc',
      full: 'quantum-thing:abc',
    });
  });

  it('구분자가 없으면 그대로 둔다', () => {
    expect(refDisplay('bare-token')).toEqual({
      kind: null,
      token: 'bare-token',
      full: 'bare-token',
    });
  });

  it('종류만 있고 뒤가 비면 쪼개지 않는다', () => {
    expect(refDisplay('evidence:')).toEqual({
      kind: null,
      token: 'evidence:',
      full: 'evidence:',
    });
  });

  it('🔒 토큰은 항상 원문에서 나온다 — 지어내지 않는다', () => {
    for (const ref of [
      'evidence:a',
      'decision:b:c',
      'unknown:d',
      'nocolon',
      'audit:x/y.z',
    ]) {
      // ⚠️ `token` 은 접힐 수 있으므로 **`full`** 로 묻는다. 지키려는 사실은 그대로다 —
      //    식별자를 지어내지 않는다.
      expect(ref, ref).toContain(refDisplay(ref).full);
    }
  });
});
