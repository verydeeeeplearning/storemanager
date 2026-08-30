import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import { REF_KIND_LABEL_FOR_TEST, refDisplay } from '@/lib/ref-display';

/**
 * **참조 토큰의 이음매** (PLAN_59 Phase 8 · 리뷰 Z-01 P1).
 *
 * ## 🔴 왜 이 파일이 따로 필요한가
 *
 * `refDisplay` 자체의 계약은 `goal-labels.test.ts` 가 지킨다. 그런데 **화면이 그 결과를
 * 어떻게 쓰는지**는 아무도 세지 않았다 — `token`(접힌 값) 대신 `full`(원문)을 그리면
 * 계약은 그대로인 채 결함만 되돌아온다([[hard-fail-default-needs-a-supplier]]: 이음매가
 * 무검증인 전형].
 *
 * ## ⚠️ 브라우저 스위트가 이것을 못 본다 (실측 2026-08-26)
 *
 * 데모 스위트의 케이스 상세 검사를 **마진 케이스로 지목한 뒤 뮤테이션**을 걸었다 —
 * `refDisplay` 가 접지 않도록 되돌려도 **초록이었다**(NO SIGNAL). 시연 테넌트의 그 케이스는
 * ref-only `canonical_facts` 를 갖고 있지 않아서, 그 화면에는 애초에 UUID 가 없다.
 *
 * 🔒 **그러므로 그 초록을 Z-01 의 증거로 세지 마라.** 리뷰가 본 화면은 로컬 개발 시드
 *    (`storeos_dev`)의 다른 케이스다. 관측 가능한 자리에 센서를 둔다 — 여기다.
 */

const SURFACE = join(process.cwd(), 'components', 'ManagerCaseDetailSurface.tsx');

describe('참조 토큰이 화면에 닿는 자리 (리뷰 Z-01)', () => {
  it('리뷰가 본 참조 넷이 전부 사람 말 종류를 갖는다', () => {
    /*
      🔒 **어휘를 전수 번역하지 않는다**(`ref-display.ts` 머리말) — 틀린 한글은 읽히지
         않는 영문보다 나쁘다. 대신 **화면에 실제로 도달한 것**만 등재한다. 이 넷은
         리뷰가 `/cases/<id>` 에서 눈으로 본 값이다.
    */
    for (const kind of ['margin-snapshot', 'margin-exception', 'menu_cost', 'sales']) {
      expect(REF_KIND_LABEL_FOR_TEST[kind], `${kind} 종류 이름이 없다`).toBeTruthy();
    }
  });

  it('리뷰가 본 문자열 그대로 넣으면 36자 식별자가 화면 값에서 사라진다', () => {
    // 지어낸 예시가 아니라 진단서 `Z-01` 의 원문이다.
    const shown = refDisplay('margin-snapshot:20b00c11-bebd-5c04-8cc7-0e35cc2e5f41');
    expect(shown.kind).toBe('마진 계산 결과');
    expect(shown.token).not.toMatch(
      /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i,
    );
    // 🔒 지운 것이 아니라 접은 것이다 — 추적 가능성이 이 화면의 주장이다(시연 S2).
    expect(shown.full).toBe('20b00c11-bebd-5c04-8cc7-0e35cc2e5f41');
  });

  it('🔒 화면이 접힌 값을 그리고 원문은 `title` 로 내린다', () => {
    const source = readFileSync(SURFACE, 'utf8');
    /*
      ⚠️ 소스 모양을 세는 검사다 — 렌더를 재는 것보다 약하다. 그래도 두는 이유는 위에
         적은 그대로다: **브라우저 스위트가 이 자리를 관측하지 못한다.** 렌더 센서가
         생기면 이 줄은 지운다.
    */
    expect(source).toContain('<code title={shown.full}>{shown.token}</code>');
    // 음성 대조 — 원문을 본문에 그리면 그것이 곧 Z-01 의 재발이다.
    expect(source).not.toContain('<code>{shown.full}</code>');
    expect(source).not.toContain('<code>{ref}</code>');
  });
});
