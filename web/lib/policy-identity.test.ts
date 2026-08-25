/**
 * 정책 화면 식별자 어휘 (PLAN_55 Phase D).
 *
 * 🔒 **감추기와 줄이기를 가르는 것이 이 파일의 일이다.** 식별자를 지우면 문제가 생겼을
 *    때 지목할 것이 사라지고, 그대로 두면 점주가 화면을 자기 것으로 여기지 않는다.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { digestLabel, policyRefLabel, revocationLabel } from './policy-identity';

describe('policyRefLabel — 근거 정책', () => {
  it('🔴 UUID 를 사람 말로 접는다', () => {
    const short = policyRefLabel('delegation-policy:34f56f0e-f177-5ba2-9b31-3ebd78fcd9b7:v1');
    expect(short.text).toBe('자동 처리 권한 v1');
    // 🔒 원문은 사라지지 않는다 — 문의·감사·재현에서 지목할 것이 필요하다.
    expect(short.full).toContain('34f56f0e');
  });

  it('버전을 그대로 옮긴다 — v1 과 v7 은 다른 정책이다', () => {
    expect(policyRefLabel('delegation-policy:34f56f0e-f177-5ba2-9b31-3ebd78fcd9b7:v7').text).toBe(
      '자동 처리 권한 v7',
    );
  });

  it('🔒 모르는 접두사는 원문을 그대로 낸다 — 지어낸 이름보다 낫다', () => {
    const ref = 'brand-new-kind:34f56f0e-f177-5ba2-9b31-3ebd78fcd9b7:v1';
    expect(policyRefLabel(ref)).toEqual({ text: ref, full: null });
  });

  it('🔒 모양이 다르면 손대지 않는다 — 빈 칸은 "근거가 없다"로 읽힌다', () => {
    expect(policyRefLabel('서버 기본값').text).toBe('서버 기본값');
    expect(policyRefLabel('').text).toBe('');
  });
});

describe('digestLabel — 정책 지문', () => {
  it('🔴 64자 해시를 앞 8자리로 줄인다', () => {
    const short = digestLabel(
      'sha256:064ab8959522a3ab434f6eb13a0507ff49222a8cb7ab0b4e24333ab953091a46',
    );
    expect(short.text).toBe('064ab895…');
    expect(short.full).toContain('sha256:');
  });

  it('🔒 자른 값은 잘랐다고 보인다 — 말줄임이 없으면 전체인 줄 안다', () => {
    expect(digestLabel('sha256:' + 'a'.repeat(64)).text.endsWith('…')).toBe(true);
  });

  it('접두사가 없어도 16진수면 줄인다', () => {
    expect(digestLabel('0'.repeat(64)).text).toBe('00000000…');
  });

  it('🔒 16진수가 아니면 손대지 않는다', () => {
    expect(digestLabel('아직 없음')).toEqual({ text: '아직 없음', full: null });
    // 너무 짧으면 줄일 것이 없다 — 자르면 오히려 정보가 준다.
    expect(digestLabel('sha256:abc')).toEqual({ text: 'sha256:abc', full: null });
  });
});

describe('revocationLabel — 권한 회수', () => {
  it('🔴 "권한 회수 차수: 0" 은 은어다', () => {
    expect(revocationLabel(0)).toBe('되돌린 적 없음');
  });

  it('되돌린 적이 있으면 횟수를 말한다', () => {
    expect(revocationLabel(2)).toBe('2번 되돌림');
  });

  it('🔒 음수·NaN 도 "되돌린 적 없음" 으로 떨어뜨린다 — 숫자를 그대로 내지 않는다', () => {
    expect(revocationLabel(-1)).toBe('되돌린 적 없음');
    expect(revocationLabel(Number.NaN)).toBe('되돌린 적 없음');
  });
});

describe('배선 — 화면이 실제로 이 어휘를 지난다', () => {
  /**
   * 🔴 **`no-jargon.test.ts` 는 이것을 못 잡는다** (뮤테이션으로 확인, 2026-08-25).
   *    그 센서는 JSX **텍스트 노드**를 보는데, 해시·UUID 는 `{expr}` 로 들어오므로 코드로
   *    분류돼 걸러진다. `digestLabel(...)` 을 원문으로 되돌리는 변이가 `NO SIGNAL` 이었다.
   *
   * 🔒 그래서 **배선을 직접 센다.** 값이 데이터에서 오는 노출은 문자열 검사로는 못 막고,
   *    "그 값이 어휘 함수를 지나는가"로만 막을 수 있다.
   */
  /*
    🔴 **한 파일만 보던 센서가 리팩터에 눈을 감았다** (실측 2026-08-25). 이력 렌더가
       `lib/delegation-policy-view.ts` 로 내려가자 `canonical_hash` 가 화면 파일에서
       사라져 *"화면에서 사라졌다"* 로 빨개졌다 — 값은 멀쩡히 어휘 함수를 지나고 있었다.
    🥇 배선은 **한 파일이 아니라 한 화면**이 소유한다. 그 화면을 이루는 파일을 모두
       읽는다. 여기 목록이 낡으면 위 양성 대조(길이·이름)가 먼저 빨개진다.
  */
  const SOURCE = [
    join(process.cwd(), 'components', 'DelegationPolicySurface.tsx'),
    join(process.cwd(), 'lib', 'delegation-policy-view.ts'),
  ]
    .map((path) => readFileSync(path, 'utf8'))
    .join('\n')
    // 🔒 주석을 걷어낸다 — 이 레포는 주석이 결함 설명을 길게 인용해서, 그러지 않으면
    //    "고쳤다"고 적은 문장이 센서를 통과시킨다(`grep-shaped-conclusions`).
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1 ');

  it('🔒 양성 대조 — 주석 제거 후에도 소스를 실제로 읽고 있다', () => {
    expect(SOURCE.length).toBeGreaterThan(2000);
    expect(SOURCE).toContain('DelegationPolicySurface');
  });

  it.each([
    // ⚠️ 괄호를 붙이지 마라 — `revocationLabel(` 은 **호출에만** 맞아 import 를
    //    세지 못하고, 그러면 하한 2 가 항상 깨진다. 맨이름이어야 import 1 + 사용 1 이다.
    ['정책 지문', 'compiled_authorization_digest', 'digestLabel'],
    ['이력 해시', 'canonical_hash', 'digestLabel'],
    ['근거 정책', 'policy_refs', 'policyRefLabel'],
    ['권한 회수', 'revocation_epoch', 'revocationLabel'],
  ])('%s 는 어휘 함수를 지난다', (_label, field, helper) => {
    // 필드를 아직 그리고 있다는 것부터 확인한다 — 지워 놓고 통과하면 안 된다.
    expect(SOURCE, `${field} 가 화면에서 사라졌다`).toContain(field);
    /*
     * ⚠️ **`toContain` 하나로는 못 잡는다** (뮤테이션 실측 2026-08-25). `.map(policyRefLabel)`
     *    을 항등 함수로 바꿔도 **import 줄에 이름이 남아** 통과했다 — `in` 은 "어딘가에
     *    있다"만 묻는다(`grep-shaped-conclusions`). 그래서 **개수로 못박는다**:
     *    import 1회 + 실제 사용 1회 이상 = 최소 2회.
     */
    const uses = SOURCE.split(helper).length - 1;
    expect(uses, `${field} 가 ${helper} 를 지나지 않는다 (등장 ${uses}회)`).toBeGreaterThanOrEqual(
      2,
    );
  });

  it('🔒 원문을 그대로 렌더하지 않는다', () => {
    // `{effective.compiled_authorization_digest}` 처럼 **함수를 안 거친 채** JSX 로 나가는
    // 형태를 막는다. 뮤테이션이 정확히 이 모양으로 되돌렸다.
    //
    // ⚠️ 이 정규식은 한 번 **공허하게 통과**했다. heredoc 으로 파일에 쓰면서 `\\{` 가
    //    `\{` 로 접혔고, 템플릿 리터럴에서 그것은 그냥 `{` 도 아닌 리터럴 `{` 이지만
    //    `\\s` → `\s` → `s` 가 되어 패턴이 아무것도 안 맞았다. 그래서 문자열 조립을
    //    버리고 **리터럴 정규식**으로 못박는다(`heredoc-eats-backslashes`).
    const RAW_RENDER = [
      /\{\s*[\w.]*\.compiled_authorization_digest\s*\}/,
      /\{\s*[\w.]*\.canonical_hash\s*\}/,
    ];
    for (const pattern of RAW_RENDER) {
      expect(pattern.test(SOURCE), `${pattern} 형태로 원문이 렌더된다`).toBe(false);
    }
    // 🔒 양성 대조 — 이 패턴이 **맞을 수는 있다**. 안 그러면 위가 공허하다.
    expect(RAW_RENDER[0].test('<dd>{effective.compiled_authorization_digest}</dd>')).toBe(true);
    expect(RAW_RENDER[1].test('<small>{version.canonical_hash}</small>')).toBe(true);
  });
});

describe('달라진 항목 — 같은 값을 그리는 두 번째 자리', () => {
  /**
   * 🔴 **요약 목록만 고쳤더니 이 목록이 같은 UUID 를 다시 냈다** (실측 2026-08-25).
   *    화면을 고친 뒤 라이브에서 되읽어야 드러났다 — 한 값을 그리는 자리가 둘인데
   *    한쪽만 고친 모양이다(`upsert-tests-half-the-code`).
   */
  const SOURCE = readFileSync(
    join(process.cwd(), 'components', 'DelegationPolicySurface.tsx'),
    'utf8',
  )
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1 ');

  it('🔒 diff 값도 어휘 함수를 지난다', () => {
    expect(SOURCE, 'diff 값 변환 함수가 없다').toContain('function diffText');
    expect(SOURCE, 'diff 목록이 diffText 를 안 쓴다').toContain('diffText(key, value)');
  });

  it('🔒 원문 join 이 diff 목록에 남아 있지 않다', () => {
    // 양성 대조 — 이 패턴은 맞을 수 있다.
    const RAW = /\{Array\.isArray\(value\) \? value\.join\(', '\) : String\(value\)\}/;
    expect(RAW.test("<li>{Array.isArray(value) ? value.join(', ') : String(value)}</li>")).toBe(true);
    expect(RAW.test(SOURCE), 'diff 목록이 원문을 그대로 낸다').toBe(false);
  });
});
