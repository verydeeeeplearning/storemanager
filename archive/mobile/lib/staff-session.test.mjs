import assert from 'node:assert/strict';
import test from 'node:test';
import { SCOPE_FAILURE_REASON, verifiedStaffScope } from './staff-session.ts';

const UUID_A = '11111111-1111-4111-8111-111111111111';
const UUID_B = '22222222-2222-4222-9222-222222222222';
const UUID_C = '33333333-3333-4333-a333-333333333333';

const session = (over = {}, metaOver = {}) => ({
  user: {
    id: UUID_C,
    app_metadata: { role: 'staff', tenant_id: UUID_A, store_id: UUID_B, ...metaOver },
    ...over,
  },
});

test('approves a fully-formed staff session', () => {
  assert.deepEqual(verifiedStaffScope(session()), {
    ok: true, tenantId: UUID_A, storeId: UUID_B, actorId: UUID_C,
  });
});

test('rejects a non-staff role — an owner session must not unlock staff surfaces', () => {
  for (const role of ['owner', 'store_manager', 'hq_admin', 'STAFF', '']) {
    assert.equal(verifiedStaffScope(session({}, { role })).ok, false, `role=${role}`);
  }
});

test('rejects a malformed tenant, store, or actor id', () => {
  assert.equal(verifiedStaffScope(session({}, { tenant_id: 'not-a-uuid' })).ok, false);
  assert.equal(verifiedStaffScope(session({}, { store_id: '' })).ok, false);
  assert.equal(verifiedStaffScope(session({ id: 'abc' })).ok, false);
});

test('rejects non-string metadata instead of coercing it', () => {
  assert.equal(verifiedStaffScope(session({}, { tenant_id: 12345 })).ok, false);
  assert.equal(verifiedStaffScope(session({}, { role: { name: 'staff' } })).ok, false);
});

test('🔒 a value that only *stringifies* to a uuid is still rejected', () => {
  // 이 케이스가 없으면 `String(value)` 강제 변환으로 바꿔도 테스트가 통과한다 — 실제로
  // 뮤테이션이 살아남는 것을 보고 추가했다. typeof 검사가 무엇을 지키는지 여기서 고정한다.
  const stringifiesToUuid = { toString: () => UUID_A };
  assert.equal(verifiedStaffScope(session({}, { tenant_id: stringifiesToUuid })).ok, false);
  const stringifiesToStaff = { toString: () => 'staff' };
  assert.equal(verifiedStaffScope(session({}, { role: stringifiesToStaff })).ok, false);
});

test('rejects a session with no app_metadata at all', () => {
  assert.equal(verifiedStaffScope({ user: { id: UUID_C } }).ok, false);
  assert.equal(verifiedStaffScope({ user: { id: UUID_C, app_metadata: null } }).ok, false);
});

test('does not leak the offending values in the failure reason', () => {
  // 🔒 실패 사유가 화면에 뜬다. 잘못된 tenant/store 값을 그대로 실으면 안 된다.
  const failure = verifiedStaffScope(session({}, { tenant_id: 'leaked-tenant-value' }));
  assert.equal(failure.ok, false);
  assert.equal(failure.reason, SCOPE_FAILURE_REASON);
  assert.ok(!failure.reason.includes('leaked-tenant-value'));
});

test('accepts uppercase uuids — Supabase is case-insensitive here', () => {
  assert.equal(verifiedStaffScope(session({}, { tenant_id: UUID_A.toUpperCase() })).ok, true);
});
