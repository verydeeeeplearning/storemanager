import { describe, expect, it } from 'vitest';

import {
  customerKeyMatches,
  isTossClientKey,
  parseTossReturn,
  TOSS_RETURN_PATH,
  tossFailureMessage,
  tossReturnUrls,
} from './toss-billing';

/**
 * 토스 결제창 연동의 순수 부분 (B1 결정 2026-09-04).
 *
 * 토스가 되돌려 주는 쿼리 모양은 문서 그대로다 — 성공 `?customerKey=…&authKey=…`,
 * 실패 `?code=…&message=…` (`guides/v2/billing/integration`, 09-04 확인).
 */

describe('되돌아온 URL 해석', () => {
  it('authKey 와 customerKey 가 함께 있으면 성공이다', () => {
    const params = new URLSearchParams('customerKey=storeos-abc&authKey=bln_123');
    expect(parseTossReturn(params)).toEqual({
      kind: 'success',
      authKey: 'bln_123',
      customerKey: 'storeos-abc',
    });
  });

  it('code 가 있으면 실패이고 message 는 있는 그대로 싣는다', () => {
    const params = new URLSearchParams('code=PAY_PROCESS_CANCELED&message=취소');
    expect(parseTossReturn(params)).toEqual({
      kind: 'fail',
      code: 'PAY_PROCESS_CANCELED',
      message: '취소',
    });
  });

  it.each([
    ['빈 쿼리', ''],
    ['authKey 만', 'authKey=bln_123'],
    ['customerKey 만', 'customerKey=storeos-abc'],
    ['공백 authKey', 'customerKey=storeos-abc&authKey=%20%20'],
  ])('%s 은 알 수 없음이다 — 성공으로도 실패로도 접지 않는다', (_label, query) => {
    // 🔒 반쪽 성공을 성공으로 읽으면 빈 authKey 가 서버로 나가 거절을 받고, 그 거절은
    //    화면에서 카드 문제로 읽힌다.
    expect(parseTossReturn(new URLSearchParams(query))).toEqual({ kind: 'invalid' });
  });

  it('성공과 실패 쿼리가 같이 오면 성공을 먼저 본다', () => {
    const params = new URLSearchParams('customerKey=c&authKey=a&code=X');
    expect(parseTossReturn(params).kind).toBe('success');
  });
});

describe('customerKey 대조', () => {
  it('서버가 준 값과 같을 때만 통과한다', () => {
    expect(customerKeyMatches('storeos-abc', 'storeos-abc')).toBe(true);
    expect(customerKeyMatches(' storeos-abc ', 'storeos-abc')).toBe(true);
  });

  it.each([
    ['다른 값', 'storeos-xyz', 'storeos-abc'],
    ['빈 값', '', 'storeos-abc'],
    ['둘 다 빈 값', '', ''],
  ])('%s 은 막는다', (_label, returned, expected) => {
    // 🔒 둘 다 비어 "같다" 로 통과하면 서버 값을 못 받은 상태에서 authKey 가 나간다.
    expect(customerKeyMatches(returned, expected)).toBe(false);
  });
});

describe('실패 문장', () => {
  it('문서의 세 코드에 각각 다른 문장을 준다', () => {
    const sentences = ['PAY_PROCESS_CANCELED', 'PAY_PROCESS_ABORTED', 'REJECT_CARD_COMPANY'].map(
      tossFailureMessage,
    );
    expect(new Set(sentences).size).toBe(3);
  });

  it('모르는 코드에도 문장이 있고, 토스 원문을 싣지 않는다', () => {
    expect(tossFailureMessage('SOMETHING_NEW')).toContain('다시 시도');
  });
});

describe('클라이언트 키 모양', () => {
  it.each(['test_ck_D5GePWvyJnrK0W0k6q8gLzN97Eoq', 'live_ck_abcdefghijklmnop'])(
    '%s 는 API 개별 연동 클라이언트 키다',
    (key) => {
      expect(isTossClientKey(key)).toBe(true);
    },
  );

  it.each([
    ['시크릿 키', 'test_sk_zXLkKEypNArWmo50nX3lmeaxYG5R'],
    ['위젯 클라이언트 키', 'test_gck_docs_Ovk5rk1EwkEbP0W43n07xlzm'],
    ['위젯 시크릿 키', 'live_gsk_abcdefghijklmnop'],
    ['빈 값', ''],
  ])('%s 은 거른다', (_label, key) => {
    // 🔒 시크릿 키는 브라우저 번들에 들어가면 안 되고, 위젯 키는 자동결제 결제창을 못 연다.
    expect(isTossClientKey(key)).toBe(false);
  });
});

describe('되돌아올 주소', () => {
  it('origin 을 붙인 절대 URL 이고 성공·실패가 같은 자리로 온다', () => {
    const urls = tossReturnUrls('https://app.example.com/');
    expect(urls.successUrl).toBe(`https://app.example.com${TOSS_RETURN_PATH}`);
    expect(urls.failUrl).toBe(urls.successUrl);
  });
});
