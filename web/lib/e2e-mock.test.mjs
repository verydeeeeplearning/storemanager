import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { isE2EMockEnabled } from './e2e-mock.ts';

test('production never enables the E2E mock', () => {
  assert.equal(isE2EMockEnabled({ NODE_ENV: 'production', E2E_MOCK: '1' }), false);
  assert.equal(isE2EMockEnabled({ NODE_ENV: 'development', E2E_MOCK: '1' }), true);
});

test('mock consumers use the production-safe gate', () => {
  for (const path of ['./auth.ts', './labor-e2e.ts', './manager-briefing-e2e.ts', './supabase/proxy.ts', '../app/api/actions/route.ts', '../app/api/approvals/route.ts', '../app/api/consents/route.ts', '../app/api/dashboard/route.ts', '../app/api/inquiries/route.ts', '../app/api/stores/route.ts']) {
    const source = readFileSync(new URL(path, import.meta.url), 'utf8');
    assert.match(source, /isE2EMockEnabled\(\)/, path);
    assert.doesNotMatch(source, /process\.env\.E2E_MOCK/, path);
  }
});

test('web action payload matches the strict backend contract', () => {
  const source = readFileSync(new URL('../app/api/actions/route.ts', import.meta.url), 'utf8');
  assert.match(source, /body: JSON\.stringify\(body\)/);
  assert.doesNotMatch(source, /tenantId/);
});

test('inquiry mock supports the caller-visible read path', () => {
  const source = readFileSync(new URL('../app/api/inquiries/route.ts', import.meta.url), 'utf8');
  assert.match(source, /export async function GET/);
  assert.match(source, /isE2EMockEnabled\(\)/);
});
