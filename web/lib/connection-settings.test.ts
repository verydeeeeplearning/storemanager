import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  FAILURE_TEXT,
  addConnection,
  classifyFailure,
  editConnection,
  revokeConnection,
  successText,
} from './connection-settings';

/**
 * 연결 설정 호출 (P71-F049 L2).
 *
 * 🔒 실패를 한 문장으로 접지 않는다. 분류 규칙과 보내는 본문을 고정한다.
 */

afterEach(() => vi.unstubAllGlobals());

type Seen = { url: string; init: RequestInit };

function stub(status: number, body: unknown) {
  const seen: Seen[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    seen.push({ url, init });
    return { ok: status < 400, status, json: async () => body } as Response;
  });
  return seen;
}

describe('classifyFailure', () => {
  it.each([
    [401, null, 'denied'],
    [403, null, 'denied'],
    [404, null, 'not_found'],
    [400, null, 'invalid'],
    [422, null, 'invalid'],
    [409, { detail: 'connection_already_exists' }, 'already_exists'],
    [409, { detail: 'external_ref_in_use' }, 'ref_in_use'],
    [409, { detail: 'connection_state_conflict' }, 'state_conflict'],
    [409, { detail: 'something_else' }, 'state_conflict'],
    [409, null, 'state_conflict'],
    [500, null, 'unavailable'],
    [503, { code: 'manager_upstream_feature_disabled' }, 'unavailable'],
    [502, null, 'unavailable'],
  ])('%i %j -> %s', (status, payload, expected) => {
    expect(classifyFailure(status, payload)).toBe(expected);
  });

  it('모든 실패 분류에 서로 다른 한국어 문장이 있다', () => {
    const texts = Object.values(FAILURE_TEXT);
    expect(new Set(texts).size).toBe(texts.length);
    for (const text of texts) expect(text).toMatch(/[가-힣]/);
  });
});

describe('보내는 요청', () => {
  it('추가는 snake_case 본문이고 자격 증명 칸이 없다', async () => {
    const seen = stub(201, { outcome: 'created' });

    const result = await addConnection({
      storeId: 's1',
      connector: 'pos',
      provider: 'tossplace',
      externalRef: '  M-1 ',
      consentAcknowledged: true,
    });

    expect(result).toEqual({ ok: true, outcome: 'created' });
    expect(seen[0].url).toBe('/api/manager/connections');
    expect(seen[0].init.method).toBe('POST');
    const body = JSON.parse(String(seen[0].init.body));
    expect(body).toEqual({
      store_id: 's1',
      connector: 'pos',
      provider: 'tossplace',
      external_ref: 'M-1',
      consent_acknowledged: true,
    });
    expect(Object.keys(body).join(' ')).not.toMatch(/secret|token|password|credential|key/i);
  });

  it('빈 번호는 null 이다', async () => {
    const seen = stub(201, { outcome: 'created' });
    await addConnection({
      storeId: 's1',
      connector: 'review',
      provider: 'google',
      externalRef: '   ',
      consentAcknowledged: true,
    });
    expect(JSON.parse(String(seen[0].init.body)).external_ref).toBeNull();
  });

  it('수정은 PATCH 이고 해제는 confirmed 본문 POST 다', async () => {
    const seen = stub(200, { outcome: 'updated' });
    await editConnection('review', 'c-1', 'acct');
    await revokeConnection('pos', 'c-2');

    expect(seen[0].url).toBe('/api/manager/connections/review/c-1');
    expect(seen[0].init.method).toBe('PATCH');
    expect(JSON.parse(String(seen[0].init.body))).toEqual({ external_ref: 'acct' });
    expect(seen[1].url).toBe('/api/manager/connections/pos/c-2/revoke');
    expect(seen[1].init.method).toBe('POST');
    expect(JSON.parse(String(seen[1].init.body))).toEqual({ confirmed: true });
  });
});

describe('결과', () => {
  it('성공 응답에 outcome 이 없으면 성공이라고 말하지 않는다', async () => {
    stub(200, { status: 'pending' });
    expect(await revokeConnection('pos', 'c')).toEqual({ ok: false, reason: 'unavailable' });
  });

  it('네트워크 오류는 처리하지 못했다로 접는다', async () => {
    vi.stubGlobal('fetch', async () => {
      throw new Error('offline');
    });
    expect(await revokeConnection('pos', 'c')).toEqual({ ok: false, reason: 'unavailable' });
  });

  it('본문을 읽지 못한 오류 응답도 상태 코드로 분류한다', async () => {
    vi.stubGlobal('fetch', async () => ({
      ok: false,
      status: 409,
      json: async () => {
        throw new Error('not json');
      },
    }));
    expect(await addConnection({
      storeId: 's',
      connector: 'pos',
      provider: 'tossplace',
      externalRef: '',
      consentAcknowledged: true,
    })).toEqual({ ok: false, reason: 'state_conflict' });
  });

  it('성공 문장은 해제 뒤에도 기록이 남는다는 사실과 대기 중 자료를 받지 않는다는 사실을 말한다', () => {
    expect(successText('created')).toMatch(/아직 자료를 받지 않습니다/);
    expect(successText('reconnected')).toMatch(/다시 확인하기 전에는 자료를 받지 않습니다/);
    expect(successText('revoked')).toMatch(/이미 받은 자료와 기록은 남습니다/);
    expect(successText('unknown-outcome')).toBe('처리했습니다.');
  });
});
