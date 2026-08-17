import { describe, expect, it } from 'vitest';

import { classifyFailure, failureCopy, traceLabel, type FailureKind } from '@/lib/error-surface';

/**
 * `G2` 판정 (`SPEC_화면_배선` §5.6·§7.6).
 *
 * 🔒 이 파일의 요점은 개별 문구가 아니라 **문구와 `retryable` 이 서로 반대를 가리키지
 *    않는가** 다. 그 어긋남이 실제로 있었다 — 403 에 "잠시 후 다시 시도"를 붙이고 있었다.
 */

const ALL: FailureKind[] = [
  'gated',
  'signed_out',
  'denied',
  'stale',
  'conflict',
  'invalid',
  'transient',
];

describe('classifyFailure', () => {
  it('403 은 권한 없음이다 — 일시 장애가 아니다', () => {
    expect(classifyFailure(403)).toBe('denied');
  });

  it('401 은 재로그인이다', () => {
    expect(classifyFailure(401)).toBe('signed_out');
  });

  it('409 는 실패가 아니라 이미 접수된 상태다', () => {
    expect(classifyFailure(409)).toBe('conflict');
  });

  it('422 는 시간이 고쳐 주지 않는다', () => {
    expect(classifyFailure(422)).toBe('invalid');
  });

  it.each([404, 410])('%i 는 사라진 자원이다', (status) => {
    expect(classifyFailure(status)).toBe('stale');
  });

  it.each([429, 500, 502, 503, 504])('%i 는 재시도로 열릴 수 있다', (status) => {
    expect(classifyFailure(status)).toBe('transient');
  });

  it('게이트는 상태코드보다 우선한다 — 503 이 아니어도 게이트일 수 있다', () => {
    expect(classifyFailure(503, true)).toBe('gated');
    expect(classifyFailure(500, true)).toBe('gated');
  });

  it('🔒 모르는 상태는 영구 차단이 아니라 일시 장애로 떨어진다', () => {
    // 영구로 접으면 곧 복구될 장애에 "다시 시도할 수 없다"고 말하게 된다.
    expect(classifyFailure(418)).toBe('transient');
    expect(classifyFailure(0)).toBe('transient');
  });
});

describe('failureCopy', () => {
  it('🔒 재시도할 수 없는 실패는 본문에서도 재시도를 권하지 않는다', () => {
    // 이것이 이 파일이 지키는 핵심 불변식이다 — 두 신호가 어긋나면 사용자는 문구를 믿는다.
    for (const kind of ALL) {
      const copy = failureCopy(kind);
      if (!copy.retryable) {
        expect(`${copy.title} ${copy.what}`).not.toMatch(/다시 시도|잠시 후/);
      }
    }
  });

  it('🔒 어떤 실패도 막다른 곳에 두지 않는다 — 항상 갈 곳이 있다', () => {
    for (const kind of ALL) {
      expect(failureCopy(kind).actions.length).toBeGreaterThan(0);
    }
  });

  it('🔒 홈은 역할별로 갈린다 — `/today` 로 고정하면 직원이 못 여는 화면에 떨어진다', () => {
    const homes = ALL.flatMap((kind) => failureCopy(kind).actions).filter(
      (action) => action.label === '홈으로 가기',
    );
    expect(homes.length).toBeGreaterThan(0);
    for (const home of homes) expect(home.href).toBe('/');
  });

  it('게이트는 해제 조건을 말하는 화면으로 안내한다', () => {
    const gated = failureCopy('gated');
    expect(gated.retryable).toBe(false);
    expect(gated.actions.map((a) => a.href)).toContain('/store');
  });

  it('게이트 문구가 주어지면 그것을 제목으로 쓴다', () => {
    expect(failureCopy('gated', '마진 기능은 아직 준비 중입니다.').title).toBe(
      '마진 기능은 아직 준비 중입니다.',
    );
  });

  it('세션 만료는 로그인으로만 안내한다 — 홈으로 보내면 다시 401 이다', () => {
    const copy = failureCopy('signed_out');
    expect(copy.actions).toEqual([{ label: '로그인 화면으로', href: '/login' }]);
  });

  it('403 은 정상 동작이라고 말한다 — "오류"로 그리지 않는다', () => {
    const copy = failureCopy('denied');
    expect(copy.retryable).toBe(false);
    expect(copy.what).toContain('서버에서 권한을 다시 확인');
  });

  it('🔒 [D10]·웹 전환으로 소멸한 개념을 문구로 되살리지 않는다', () => {
    // 잘못된 문구는 **렌더에 성공**하므로 렌더 테스트가 못 잡는다. 문구 자체를 센서로 둔다.
    const 금지 = [/명의자/, /명의 관계/, /오프라인/, /저장해 뒀다가/, /마지막 동기화/, /캐시/];
    for (const kind of ALL) {
      const copy = failureCopy(kind);
      const text = `${copy.title} ${copy.what} ${copy.actions.map((a) => a.label).join(' ')}`;
      for (const 패턴 of 금지) expect(text).not.toMatch(패턴);
    }
  });

  it('일시 장애만 재시도를 허용한다', () => {
    const retryable = ALL.filter((kind) => failureCopy(kind).retryable);
    expect(retryable).toEqual(['transient']);
  });
});

describe('traceLabel', () => {
  it('참조가 있으면 사용자가 읽어 줄 수 있는 형태로 보여 준다', () => {
    expect(traceLabel('abc123')).toBe('오류 참조 abc123');
  });

  it('🔒 없으면 아무것도 그리지 않는다 — 빈 라벨은 "참조가 있는데 비었다"로 읽힌다', () => {
    expect(traceLabel(null)).toBeNull();
    expect(traceLabel(undefined)).toBeNull();
    expect(traceLabel('')).toBeNull();
  });
});
