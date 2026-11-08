import { describe, expect, it } from 'vitest';

import { operationsGetTarget, operationsPostTarget } from '@/lib/operation-routes';

/**
 * 운영(F02) BFF 허용목록 (PLAN_54 C5 Phase 3).
 *
 * 🔴 이 판정은 라우트 핸들러 **안**에 있었고 테스트가 **0건**이었다. 같은 레포의 매장 등록
 *    BFF 는 정확히 반대로 하고 그 이유까지 적어 뒀다 — *"허용목록은 테스트가 가장 쉬운
 *    방어다"*. 보안 표면인데 그 방어만 검증 밖이었다.
 */

const SESSION = '2f1c9b7a-3d4e-4f5a-8b6c-7d8e9f0a1b2c';

describe('운영 읽기 경로', () => {
  it('허용된 경로를 해소한다', () => {
    // 🔴 목록 — C5 Phase 2 가 연 문. 이것이 없으면 화면은 세션 id 를 이미 알아야 한다.
    expect(operationsGetTarget(['sessions'])).toBe('/v1/operations/sessions');
    expect(operationsGetTarget(['sessions', SESSION])).toBe(
      `/v1/operations/sessions/${SESSION}`,
    );
    expect(operationsGetTarget(['templates', 'open', 'versions'])).toBe(
      '/v1/operations/templates/open/versions',
    );
    expect(operationsGetTarget(['templates', 'close', 'versions'])).toBe(
      '/v1/operations/templates/close/versions',
    );
  });

  it.each([
    [['session'], '단수형 오타'],
    [['sessions', 'not-a-uuid'], 'UUID 아님'],
    [['sessions', '..'], '경로 탈출'],
    [['sessions', SESSION, 'extra'], '조각 초과'],
    [['templates', 'reopen', 'versions'], '허용목록 밖 운영 종류'],
    [['templates', '../../v1/admin', 'versions'], '경로 주입'],
    [[], '빈 경로'],
  ])('%s 를 막는다 (%s)', (parts) => {
    expect(operationsGetTarget(parts as string[])).toBeNull();
  });
});

describe('운영 쓰기 경로', () => {
  it('세션 수명주기 문 셋을 연다', () => {
    // 🔴 C5 Phase 1 — 서비스에는 있었는데 문이 없어 점검이 시작될 수 없었다.
    expect(operationsPostTarget(['sessions'])?.path).toBe('/v1/operations/sessions');
    expect(operationsPostTarget(['sessions', SESSION, 'open'])?.path).toBe(
      `/v1/operations/sessions/${SESSION}/open`,
    );
    expect(operationsPostTarget(['sessions', SESSION, 'close'])?.path).toBe(
      `/v1/operations/sessions/${SESSION}/close`,
    );
  });

  it('기존 항목 조작 경로를 그대로 유지한다', () => {
    // 🔒 꺼내면서 **좁히지도 넓히지도** 않았음을 고정한다.
    expect(operationsPostTarget(['templates'])?.path).toBe('/v1/operations/templates');
    expect(operationsPostTarget(['sessions', SESSION, 'reassign'])?.path).toBe(
      `/v1/operations/sessions/${SESSION}/reassign`,
    );
    expect(operationsPostTarget(['sessions', SESSION, 'notification-previews'])?.path).toBe(
      `/v1/operations/sessions/${SESSION}/notification-previews`,
    );
    expect(
      operationsPostTarget(['sessions', SESSION, 'items', 'fridge-temperature', 'evidence'])?.path,
    ).toBe(`/v1/operations/sessions/${SESSION}/items/fridge-temperature/evidence`);
    expect(
      operationsPostTarget(['sessions', SESSION, 'items', 'fridge-temperature', 'waive'])?.path,
    ).toBe(`/v1/operations/sessions/${SESSION}/items/fridge-temperature/waive`);
    expect(
      operationsPostTarget(['sessions', SESSION, 'items', 'fridge-temperature', 'evidence-decisions']),
    ).toEqual({
      path: `/v1/operations/sessions/${SESSION}/items/fridge-temperature/evidence-decisions`,
      feature: 'operation-evidence-decision',
      needsStoreId: true,
    });
  });

  it('매장 범위가 질의로 필요한 경로를 구별한다', () => {
    // 🔒 템플릿·세션 생성은 매장을 **본문**에 담는다. 여기서 틀리면 400 이 뜨고 화면은
    //    "매장을 다시 선택해 주세요" 라고 말하는데, 사용자는 이미 골라 놓았다.
    expect(operationsPostTarget(['templates'])?.needsStoreId).toBe(false);
    expect(operationsPostTarget(['sessions'])?.needsStoreId).toBe(false);
    expect(operationsPostTarget(['sessions', SESSION, 'open'])?.needsStoreId).toBe(true);
  });

  it.each([
    [['sessions', SESSION, 'delete'], '허용목록 밖 동작'],
    [['sessions', 'not-a-uuid', 'open'], 'UUID 아님'],
    [['sessions', SESSION, 'items', 'x', 'purge'], '항목 동작 밖'],
    [['sessions', SESSION, 'items', '../../etc', 'waive'], '항목 id 경로 주입'],
    [['sessions', SESSION, 'items', 'x'], '조각 부족'],
    [['templates', 'open'], '템플릿 하위 쓰기 없음'],
    [['tick'], '다른 라우터로의 우회'],
    [[], '빈 경로'],
  ])('%s 를 막는다 (%s)', (parts) => {
    expect(operationsPostTarget(parts as string[])).toBeNull();
  });

  it('🔒 해소된 경로에는 경로 탈출 문자가 남지 않는다', () => {
    const resolved = operationsPostTarget([
      'sessions',
      SESSION,
      'items',
      'fridge-temperature',
      'waive',
    ]);
    expect(resolved).not.toBeNull();
    expect(resolved!.path).not.toContain('..');
    expect(resolved!.path.startsWith('/v1/operations/sessions/')).toBe(true);
  });
});
