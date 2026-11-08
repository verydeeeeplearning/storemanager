import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * 온보딩 **문구** 회귀 센서 (PLAN_49 M1.3 · [D10]·[D1]·[P3]·[C3-a]).
 *
 * 왜 문구까지 테스트하나: 데모의 배너는 *"명의 인증을 마치면 마진·재고·지원사업 기능이
 * 열려요"* 다. 그건 [D10] **이전** 문구이고, 그대로 옮기면 삭제한 인증 절차가 화면에서
 * 되살아난다(PLAN_49 §0.1 — 이 플랜의 최대 위험). 렌더 테스트로는 못 잡는다 — 문구는
 * 렌더에 성공하기 때문이다.
 *
 * 🔒 [P3] 자동 삭제·이전 금지 — 삭제를 암시하는 문구는 사실이 아닌 압박이다.
 */

const FILES = {
  banner: 'components/GraceBanner.tsx',
  intro: 'app/onboarding/intro/page.tsx',
  // PLAN_74 — 첫 진입 단계형 안내. intro 화면의 문구 대부분이 여기로 옮겨 갔다.
  guide: 'components/FirstRunGuide.tsx',
  dday: 'app/onboarding/dday/page.tsx',
  board: 'components/StoreRegistrationBoard.tsx',
  billing: 'components/BillingPanel.tsx',
} as const;

/** 주석을 걷어낸 소스. 금지어 설명이 주석에 있으므로 반드시 걷어야 한다. */
function withoutComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

/**
 * 🔒 공백을 접는다 — JSX 는 줄바꿈+들여쓰기를 렌더 시 한 칸으로 접는다. 소스 그대로
 * 검사하면 문장이 줄바꿈으로 잘렸다는 이유만으로 "문구가 없다"고 나온다(실제로 겪었다).
 */
function copyOf(key: keyof typeof FILES): string {
  return withoutComments(readFileSync(join(process.cwd(), FILES[key]), 'utf8'))
    .replace(/\s+/g, ' ')
    .trim();
}

const surfaces = Object.keys(FILES) as (keyof typeof FILES)[];

describe('공허한 통과 방지', () => {
  it('주석은 걷히고 실제 문구는 남는다', () => {
    // 금지어 검사가 "주석까지 지워버려서 통과"하는 것이 아님을 확인한다.
    expect(copyOf('banner')).toContain('결제를 등록하면 다시 열립니다');
    expect(copyOf('banner')).not.toContain('데모 배너는');
    expect(copyOf('intro')).toContain('법적 명의나 관리 권한');
    expect(copyOf('intro')).not.toContain('UI 노출');
  });

  it('금지어 검사기가 실제로 동작한다 (양성 대조)', () => {
    const planted = withoutComments('const x = <p>본인인증을 마치면 삭제됩니다</p>;');
    expect(planted).toContain('본인인증');
    expect(planted).toContain('삭제');
  });
});

describe.each(surfaces)('%s 문구', (key) => {
  it('🔒 [D10] 삭제된 인증 개념을 다시 말하지 않는다', () => {
    for (const gone of ['본인인증', '명의 인증', '사업체 인증', '사업자등록증', 'PASS', '진위확인']) {
      expect(copyOf(key), `[D10] 으로 사라진 개념이 남아 있다: ${gone}`).not.toContain(gone);
    }
  });

  it('🔒 [P3] 삭제를 암시하지 않는다', () => {
    for (const scary of ['삭제', '사라집니다', '파기', '초기화']) {
      expect(copyOf(key), `잠금은 삭제가 아니다 — 문구에서 제거하라: ${scary}`).not.toContain(scary);
    }
  });
});

describe('[P3] 보존 명시', () => {
  it.each(['banner', 'dday', 'billing'] as const)('%s 는 데이터 보존을 말한다', (key) => {
    expect(copyOf(key), '잠금 문구가 데이터 보존을 말하지 않는다').toContain('보관');
  });
});

describe('결제 패널 (PLAN_49 M3)', () => {
  const billing = copyOf('billing');

  it('🔒 결제창이 없는 동안 결제한 것처럼 보이지 않는다', () => {
    // 받는 시늉을 하면 점주는 결제한 줄 안다.
    expect(billing).toContain('결제 연동 준비 중');
  });

  it('🔒 모의 결제 버튼은 개발용임을 문구로 밝힌다', () => {
    expect(billing).toContain('개발용 모의 결제');
  });

  it('과금 단위를 정확히 말한다 [D1]', () => {
    // 2026-10-29 점주의 말로 바꿨다. 뜻(매장 단위 과금, 계정 단위 청구)은 그대로다.
    expect(billing).toContain('요금은 매장 1곳마다 계산되고, 계정 하나로 청구됩니다');
  });

  it('🔒 결제만으로 등록이 확정된다고 말하지 않는다 — 결제 뒤 등록 확정을 따로 누른다', () => {
    expect(billing).not.toContain('결제를 등록하면 매장 등록이 확정');
    expect(billing).toContain('결제를 등록한 뒤 등록 진행 화면에서 등록을 확정하면');
  });
});

describe('[D1] 게이트는 결제다', () => {
  it.each(surfaces)('%s 가 결제를 게이트로 말한다', (key) => {
    expect(copyOf(key)).toContain('결제');
  });
});

describe('[D3] 유사 매장은 차단이 아니라 질문이다 (PLAN_49 M2)', () => {
  const board = copyOf('board');

  it('🔒 "이미 등록한 매장인가요?" 로 **묻는다**', () => {
    expect(board).toContain('이미 등록한 매장인가요?');
    expect(board).toContain('별도 매장입니다');
  });

  it('🔒 분점·양수도가 정상 경로임을 안내한다', () => {
    // 이 안내가 없으면 사용자는 "별도 매장"이 예외 상황이라고 읽고 되돌아간다.
    expect(board).toMatch(/분점.*양수도/);
  });

  it('🔒 차단 어휘를 쓰지 않는다', () => {
    for (const blocking of ['중복입니다', '등록할 수 없습니다', '이미 존재하는 매장']) {
      expect(board, `유사 매장을 차단으로 표현했다: ${blocking}`).not.toContain(blocking);
    }
  });

  it('🔒 잠긴 확정 버튼은 해제 조건을 함께 말한다 (`42` §3)', () => {
    // 버튼만 흐리면 점주는 "왜 안 되는지"를 알 방법이 없다.
    expect(board).toContain('지도에서 위치를 먼저 확정해 주세요');
    expect(board).toContain('결제를 등록한 뒤 확정할 수 있습니다');
  });

  it('🔒 서류를 요구하지 않는다고 말한다 [D10]', () => {
    expect(board).toContain('서류는 필요하지 않습니다');
  });

  it('🔒 첫 진입 안내도 같은 질문을 같은 말로 묻는다 (PLAN_74)', () => {
    const guide = copyOf('guide');
    expect(guide).toContain('이미 등록한 매장인가요?');
    expect(guide).toContain('별도 매장입니다');
    expect(guide).toMatch(/분점.*양수도/);
    expect(guide).toContain('서류는 필요하지 않습니다');
    for (const blocking of ['중복입니다', '등록할 수 없습니다', '이미 존재하는 매장']) {
      expect(guide, `유사 매장을 차단으로 표현했다: ${blocking}`).not.toContain(blocking);
    }
  });
});

describe('[C3-a] 임시 워크스페이스 고지', () => {
  it('🔒 intro 가 법적 권한 없음을 실제로 고지한다', () => {
    // rev3 가 설계 문서 내부 원칙이던 것을 **UI 노출 의무로 승격**시켰다.
    const intro = copyOf('intro');
    expect(intro).toContain('임시');
    expect(intro).toMatch(/법적 명의(나|·)?\s*관리 ?권한/);
    expect(intro).toContain('부여하지는 않습니다');
  });
});
