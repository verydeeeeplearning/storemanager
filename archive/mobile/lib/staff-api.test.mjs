import assert from 'node:assert/strict';
import test from 'node:test';
import {
  ApiRequestError,
  MISSING_BASE_URL,
  apiRequest,
  normalizeBaseUrl,
} from './staff-api.ts';

const okResponse = (body = {}) => ({
  ok: true, status: 200, json: async () => body,
});
const errResponse = (status, body = {}) => ({
  ok: false, status, json: async () => body,
});

const deps = (over = {}) => ({
  baseUrl: 'https://api.example.test',
  accessToken: 'TOKEN-123',
  toMessage: (detail, status) => detail ?? `HTTP ${status}`,
  ...over,
});

function recorder(response = okResponse()) {
  const calls = [];
  return {
    calls,
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return response;
    },
  };
}

test('🔒 refuses to build a request when the base url is unset', async () => {
  // 상대 경로로 떨어지면 앱 번들 호스트로 토큰이 실려 나간다.
  const spy = recorder();
  await assert.rejects(
    () => apiRequest(deps({ baseUrl: '', fetchImpl: spy.fetchImpl }), '/v1/x'),
    (error) => error.message === MISSING_BASE_URL,
  );
  assert.equal(spy.calls.length, 0, 'base url 이 없는데 fetch 를 불렀다');
});

test('🔒 sends the bearer token and json content type', async () => {
  const spy = recorder();
  await apiRequest(deps({ fetchImpl: spy.fetchImpl }), '/v1/tasks');
  assert.equal(spy.calls[0].url, 'https://api.example.test/v1/tasks');
  assert.equal(spy.calls[0].init.headers.authorization, 'Bearer TOKEN-123');
  assert.equal(spy.calls[0].init.headers['content-type'], 'application/json');
});

test('keeps caller options such as method and body', async () => {
  const spy = recorder();
  await apiRequest(deps({ fetchImpl: spy.fetchImpl }), '/v1/tasks', {
    method: 'POST', body: '{"a":1}',
  });
  assert.equal(spy.calls[0].init.method, 'POST');
  assert.equal(spy.calls[0].init.body, '{"a":1}');
});

test('caller headers merge — and they CAN override authorization (documented, not endorsed)', async () => {
  // ⚠️ 원본 동작 그대로다(호출자 헤더가 뒤에 온다). 현재 호출자 중 이러는 곳은 없지만
  // 구조적으로 가능하다는 사실을 여기서 드러낸다. 고칠지는 별도 판단이다.
  const spy = recorder();
  await apiRequest(deps({ fetchImpl: spy.fetchImpl }), '/v1/x', {
    headers: { authorization: 'Bearer OTHER', 'x-trace': '1' },
  });
  assert.equal(spy.calls[0].init.headers.authorization, 'Bearer OTHER');
  assert.equal(spy.calls[0].init.headers['x-trace'], '1');
});

test('returns the parsed payload on success', async () => {
  const spy = recorder(okResponse({ items: [1, 2] }));
  const payload = await apiRequest(deps({ fetchImpl: spy.fetchImpl }), '/v1/x');
  assert.deepEqual(payload, { items: [1, 2] });
});

test('throws ApiRequestError carrying the status', async () => {
  const spy = recorder(errResponse(422, { detail: 'invalid_or_incomplete_input' }));
  await assert.rejects(
    () => apiRequest(deps({ fetchImpl: spy.fetchImpl }), '/v1/x'),
    (error) => error instanceof ApiRequestError && error.status === 422,
  );
});

test('routes the server detail through the injected message mapper', async () => {
  const spy = recorder(errResponse(422, { detail: 'invalid_or_incomplete_input' }));
  await assert.rejects(
    () => apiRequest(
      deps({ fetchImpl: spy.fetchImpl, toMessage: () => '사유를 입력해 주세요.' }),
      '/v1/x',
    ),
    (error) => error.message === '사유를 입력해 주세요.',
  );
});

test('survives a non-json error body instead of throwing a parse error', async () => {
  const broken = { ok: false, status: 502, json: async () => { throw new Error('not json'); } };
  await assert.rejects(
    () => apiRequest(deps({ fetchImpl: async () => broken }), '/v1/x'),
    (error) => error instanceof ApiRequestError && error.status === 502,
  );
});

test('normalizeBaseUrl strips one trailing slash and treats nullish as unset', () => {
  assert.equal(normalizeBaseUrl('https://a.test/'), 'https://a.test');
  assert.equal(normalizeBaseUrl('https://a.test'), 'https://a.test');
  assert.equal(normalizeBaseUrl(undefined), '');
  assert.equal(normalizeBaseUrl(null), '');
});
