import assert from 'node:assert/strict';
import test from 'node:test';
import { parseAuthUrl } from './auth-url.ts';

test('keeps query errors and lets fragment tokens override query tokens', () => {
  assert.deepEqual(
    parseAuthUrl('store-os://auth?errorCode=denied&access_token=query-a&refresh_token=query-r#access_token=hash-a&refresh_token=hash-r'),
    { errorCode: 'denied', accessToken: 'hash-a', refreshToken: 'hash-r' },
  );
});
