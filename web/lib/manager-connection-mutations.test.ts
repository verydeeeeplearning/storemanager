import { describe, expect, it } from 'vitest';

import {
  CONNECTION_UPSTREAM_DETAILS,
  PROVIDERS_BY_CONNECTOR,
  connectionAddMutation,
  connectionEditMutation,
  connectionPathIds,
  connectionRevokeMutation,
  externalRefValue,
} from './manager-connection-mutations';

/**
 * 연결 설정 BFF 검증 (P71-F049 L2). 알려진 칸만 통과하고 사용자 조각은 경로가 되지 못한다.
 */

const STORE = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
const ADD = {
  store_id: STORE,
  connector: 'pos',
  provider: 'tossplace',
  external_ref: 'M-1',
  consent_acknowledged: true,
};

describe('connectionAddMutation', () => {
  it('정상 본문은 그대로 통과한다', () => {
    expect(connectionAddMutation(ADD)).toEqual(ADD);
  });

  it('번호가 비어 있으면 null 이다', () => {
    expect(connectionAddMutation({ ...ADD, external_ref: '  ' })?.external_ref).toBeNull();
    expect(connectionAddMutation({ ...ADD, external_ref: null })?.external_ref).toBeNull();
  });

  it.each([
    ['null', null],
    ['배열', []],
    ['키 누락', { ...ADD, external_ref: undefined }],
    ['알 수 없는 키 credential', { ...ADD, credential: 'sk-1' }],
    ['알 수 없는 키 api_key', { ...ADD, api_key: 'sk-1' }],
    ['알 수 없는 키 credential_ref', { ...ADD, credential_ref: 'cred://x' }],
    ['store_id 가 UUID 가 아님', { ...ADD, store_id: '../x' }],
    ['종류가 모름', { ...ADD, connector: 'sms' }],
    ['POS 종류에 리뷰 공급자', { ...ADD, provider: 'google' }],
    ['리뷰 종류에 POS 공급자', { ...ADD, connector: 'review', provider: 'tossplace' }],
    ['동의가 거짓', { ...ADD, consent_acknowledged: false }],
    ['동의가 문자열', { ...ADD, consent_acknowledged: 'true' }],
    ['번호에 공백', { ...ADD, external_ref: 'a b' }],
    ['번호가 비밀 참조', { ...ADD, external_ref: 'cred://pos/secret' }],
    ['번호가 주소', { ...ADD, external_ref: 'https://x.test' }],
    ['번호가 너무 김', { ...ADD, external_ref: 'x'.repeat(121) }],
    ['번호가 숫자', { ...ADD, external_ref: 12345 }],
  ])('%s 이면 거절한다', (_name, body) => {
    expect(connectionAddMutation(body)).toBeNull();
  });

  it('리뷰 연결도 정본 공급자만 통과한다', () => {
    expect(connectionAddMutation({ ...ADD, connector: 'review', provider: 'baemin' })).not.toBeNull();
    expect(connectionAddMutation({ ...ADD, connector: 'review', provider: 'coupang' })).toBeNull();
  });
});

describe('수정, 해제 본문', () => {
  it('수정은 external_ref 한 칸만 받는다', () => {
    expect(connectionEditMutation({ external_ref: 'M-2' })).toEqual({ external_ref: 'M-2' });
    expect(connectionEditMutation({ external_ref: null })).toEqual({ external_ref: null });
    expect(connectionEditMutation({})).toBeNull();
    expect(connectionEditMutation({ external_ref: 'M-2', status: 'active' })).toBeNull();
    expect(connectionEditMutation({ status: 'active' })).toBeNull();
    expect(connectionEditMutation({ external_ref: 'a b' })).toBeNull();
  });

  it('해제는 confirmed true 한 칸만 받는다', () => {
    expect(connectionRevokeMutation({ confirmed: true })).toEqual({ confirmed: true });
    for (const body of [{}, { confirmed: false }, { confirmed: 'yes' }, { confirmed: true, x: 1 }, null]) {
      expect(connectionRevokeMutation(body)).toBeNull();
    }
  });
});

describe('경로 조각', () => {
  it('종류와 UUID 만 경로가 된다', () => {
    expect(connectionPathIds('pos', STORE.toUpperCase())).toEqual({
      connector: 'pos',
      connectionId: STORE,
    });
    expect(connectionPathIds('review', STORE)?.connector).toBe('review');
    expect(connectionPathIds('sms', STORE)).toBeNull();
    expect(connectionPathIds('pos', '../cases')).toBeNull();
    expect(connectionPathIds('pos', `${STORE}/revoke`)).toBeNull();
  });
});

describe('externalRefValue', () => {
  it('정상 값은 앞뒤 공백만 지운다', () => {
    expect(externalRefValue(' accounts/1/locations/2 ')).toBe('accounts/1/locations/2');
    expect(externalRefValue('가맹점-001')).toBe('가맹점-001');
  });
});

describe('공급자 목록과 허용 detail', () => {
  it('종류별 정본 공급자 목록', () => {
    expect(PROVIDERS_BY_CONNECTOR.pos).toEqual(['tossplace', 'codef', 'pos_partner']);
    expect(PROVIDERS_BY_CONNECTOR.review).toEqual(['google', 'naver', 'kakao', 'baemin']);
  });

  it('BFF 가 화면에 알리는 거절 이유는 고정 세 가지다', () => {
    expect([...CONNECTION_UPSTREAM_DETAILS].sort()).toEqual([
      'connection_already_exists',
      'connection_state_conflict',
      'external_ref_in_use',
    ]);
  });
});
