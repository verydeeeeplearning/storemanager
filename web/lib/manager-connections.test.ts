import { describe, expect, it } from 'vitest';

import {
  alternativePath,
  canManageConnections,
  connectionStatusLabel,
  connectorLabel,
  nextActionLabel,
  parseConnections,
  providerLabel,
  providerOptions,
} from './manager-connections';

/**
 * 연결 목록 파서 (P71-F049 · `GET /v1/manager/connections`).
 *
 * 🔒 서버가 증명하지 않은 것은 화면도 말하지 않는다. 그래서 파서는 ① 모양이 틀리면 전체를 버리고
 *    ② 전달·효과 근거가 `none` 이 아니면 **모르는 계약**으로 보고 버린다.
 */

const AT = '2026-10-10T03:00:00Z';

function item(overrides: Record<string, unknown> = {}) {
  return {
    connection_id: 'c1',
    connector: 'pos',
    store_id: 's1',
    provider: 'tossplace',
    status: 'active',
    configured_at: '2026-09-10T03:00:00Z',
    credential_configured: null,
    data_evidence: 'connection_record_only',
    delivery_evidence: 'none',
    effect_evidence: 'none',
    last_received_at: null,
    received_event_count: 0,
    quarantined_event_count: 0,
    external_ref_set: true,
    status_changed_at: '2026-09-10T03:00:00Z',
    revoked_at: null,
    status_reason: null,
    next_action: 'none',
    ...overrides,
  };
}

describe('parseConnections', () => {
  it('수신이 없는 연결은 시각 null 과 건수 0 으로 읽는다', () => {
    const parsed = parseConnections({ as_of: AT, items: [item()] });

    expect(parsed?.asOf).toBe(AT);
    expect(parsed?.rows).toEqual([
      {
        connectionId: 'c1',
        connector: 'pos',
        storeId: 's1',
        provider: 'tossplace',
        status: 'active',
        configuredAt: '2026-09-10T03:00:00Z',
        externalRefSet: true,
        statusChangedAt: '2026-09-10T03:00:00Z',
        revokedAt: null,
        statusReason: null,
        nextAction: 'none',
        lastReceivedAt: null,
        receivedEventCount: 0,
        quarantinedEventCount: 0,
      },
    ]);
  });

  it('수신 사실을 그대로 옮긴다', () => {
    const parsed = parseConnections({
      as_of: AT,
      items: [
        item({
          data_evidence: 'webhook_event_ledger',
          last_received_at: '2026-10-10T01:00:00Z',
          received_event_count: 5,
          quarantined_event_count: 2,
        }),
      ],
    });

    expect(parsed?.rows[0]).toMatchObject({
      lastReceivedAt: '2026-10-10T01:00:00Z',
      receivedEventCount: 5,
      quarantinedEventCount: 2,
    });
  });

  it('연결이 없으면 빈 목록이다(실패와 구별된다)', () => {
    expect(parseConnections({ as_of: AT, items: [] })?.rows).toEqual([]);
  });

  it.each([
    ['null', null],
    ['as_of 없음', { items: [] }],
    ['items 가 배열이 아님', { as_of: AT, items: {} }],
    ['connector 가 pos, review 가 아님', { as_of: AT, items: [item({ connector: 'erp' })] }],
    ['next_action 이 모르는 값', { as_of: AT, items: [item({ next_action: 'auto_fix' })] }],
    ['next_action 이 없음', { as_of: AT, items: [item({ next_action: undefined })] }],
    ['external_ref_set 이 불리언이 아님', { as_of: AT, items: [item({ external_ref_set: 'yes' })] }],
    ['status_changed_at 이 없음', { as_of: AT, items: [item({ status_changed_at: undefined })] }],
    ['revoked_at 이 빈 문자열', { as_of: AT, items: [item({ revoked_at: '' })] }],
    ['status_reason 이 빈 문자열', { as_of: AT, items: [item({ status_reason: '' })] }],
    ['전달 근거가 none 이 아님', { as_of: AT, items: [item({ delivery_evidence: 'receipt' })] }],
    ['효과 근거가 none 이 아님', { as_of: AT, items: [item({ effect_evidence: 'confirmed' })] }],
    ['건수가 음수', { as_of: AT, items: [item({ received_event_count: -1 })] }],
    ['건수가 정수가 아님', { as_of: AT, items: [item({ received_event_count: 1.5 })] }],
    [
      '격리가 수신보다 많음',
      { as_of: AT, items: [item({ received_event_count: 1, quarantined_event_count: 2 })] },
    ],
    [
      '건수는 있는데 시각이 없음',
      { as_of: AT, items: [item({ received_event_count: 1 })] },
    ],
    [
      '시각은 있는데 건수가 0',
      { as_of: AT, items: [item({ last_received_at: '2026-10-10T01:00:00Z' })] },
    ],
    ['하나라도 틀리면 전체', { as_of: AT, items: [item(), item({ provider: '' })] }],
  ])('%s 이면 null 이다', (_name, payload) => {
    expect(parseConnections(payload)).toBeNull();
  });

  it('리뷰 연결과 대기, 해제 상태를 읽는다', () => {
    const parsed = parseConnections({
      as_of: AT,
      items: [
        item({
          connection_id: 'r1',
          connector: 'review',
          provider: 'google',
          status: 'pending',
          external_ref_set: false,
          next_action: 'wait_for_provider',
        }),
        item({
          connection_id: 'p2',
          status: 'revoked',
          revoked_at: '2026-10-09T01:00:00Z',
          next_action: 'reconnect',
        }),
        item({
          connection_id: 'p3',
          status: 'error',
          status_reason: 'credential_rejected',
          next_action: 'fix_or_use_alternative',
        }),
      ],
    });

    expect(parsed?.rows.map((r) => [r.connector, r.status, r.nextAction])).toEqual([
      ['review', 'pending', 'wait_for_provider'],
      ['pos', 'revoked', 'reconnect'],
      ['pos', 'error', 'fix_or_use_alternative'],
    ]);
    expect(parsed?.rows[0].externalRefSet).toBe(false);
    expect(parsed?.rows[1].revokedAt).toBe('2026-10-09T01:00:00Z');
    expect(parsed?.rows[2].statusReason).toBe('credential_rejected');
  });

  it('공급자 계정이 연결되어 있다고 주장하는 값은 읽지 않는다', () => {
    // credential_configured 가 true 로 오는 계약은 아직 없다. 모르는 값이므로 버린다.
    expect(
      parseConnections({ as_of: AT, items: [item({ credential_configured: true })] }),
    ).toBeNull();
  });
});

describe('라벨', () => {
  it('알려진 공급자는 한국어 이름이고 모르는 공급자는 원문이다', () => {
    expect(providerLabel('tossplace')).toBe('토스플레이스');
    expect(providerLabel('codef')).toBe('코드에프(CODEF)');
    expect(providerLabel('pos_partner')).toBe('POS 제휴사');
    expect(providerLabel('new-pos')).toBe('new-pos');
  });

  it('네 가지 상태에 각각 이름이 있고 모르는 상태는 원문을 함께 적는다', () => {
    expect(connectionStatusLabel('pending')).toBe('연결 대기');
    expect(connectionStatusLabel('active')).toBe('사용 중');
    expect(connectionStatusLabel('error')).toBe('오류');
    expect(connectionStatusLabel('revoked')).toBe('해제됨');
    expect(connectionStatusLabel('inactive')).toBe('사용 안 함 (inactive)');
  });

  it('리뷰 플랫폼과 연결 종류의 이름', () => {
    expect(providerLabel('google', 'review')).toBe('구글');
    expect(providerLabel('baemin', 'review')).toBe('배달의민족');
    // 같은 키라도 종류가 다르면 다른 표를 본다. 리뷰 키를 POS 표에서 찾지 않는다.
    expect(providerLabel('google')).toBe('google');
    expect(connectorLabel('pos')).toBe('POS 판매 자료');
    expect(connectorLabel('review')).toBe('리뷰');
  });

  it('추가 화면의 공급자 선택지는 종류마다 백엔드 정본 순서다', () => {
    expect(providerOptions('pos').map((o) => o.value)).toEqual(['tossplace', 'codef', 'pos_partner']);
    expect(providerOptions('review').map((o) => o.value)).toEqual([
      'google',
      'naver',
      'kakao',
      'baemin',
    ]);
  });

  it('상태별 다음 행동 문장은 모든 값에 있다', () => {
    for (const action of ['wait_for_provider', 'none', 'fix_or_use_alternative', 'reconnect'] as const) {
      expect(nextActionLabel(action).length).toBeGreaterThan(0);
    }
    expect(nextActionLabel('wait_for_provider')).toMatch(/자료를 받지 않습니다/);
  });

  it('파일 가져오기 링크가 정해지기 전에는 링크 없이 준비 중이라고만 말한다', () => {
    const pos = alternativePath('pos');
    expect(pos?.href).toBeNull();
    expect(pos?.text).toMatch(/준비 중/);
    // 리뷰 연결에는 화면에서 쓸 수 있는 대체 방법이 아직 없다. 있다고 쓰지 않는다.
    expect(alternativePath('review')).toBeNull();
  });

  it('점주와 본사 관리자만 연결을 바꿀 수 있다', () => {
    expect(canManageConnections('owner')).toBe(true);
    expect(canManageConnections('hq_admin')).toBe(true);
    for (const role of ['store_manager', 'staff', 'auditor', '']) {
      expect(canManageConnections(role)).toBe(false);
    }
  });
});
