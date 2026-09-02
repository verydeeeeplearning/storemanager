import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MISSING_API_BASE_REASON,
  UNKNOWN_SCOPE_REASON,
  accessBlockedReason,
} from './staff-gate.ts';

const okScope = { ok: true, tenantId: 't', storeId: 's', actorId: 'a' };

test('does not block when the api base and scope are both fine', () => {
  assert.equal(accessBlockedReason({ hasApiBase: true, scopeResult: okScope }), null);
});

test('🔒 reports the configuration problem before the permission problem', () => {
  // API 주소가 없으면 권한을 논할 수 없다. 여기서 "권한 없음"이라 하면 사용자가
  // 계정 문제로 오해하고 엉뚱한 곳을 고친다.
  const reason = accessBlockedReason({
    hasApiBase: false,
    scopeResult: { ok: false, reason: '권한이 없습니다' },
  });
  assert.equal(reason, MISSING_API_BASE_REASON);
});

test('passes the scope failure reason through instead of inventing one', () => {
  const reason = accessBlockedReason({
    hasApiBase: true,
    scopeResult: { ok: false, reason: '승인된 직원 정보가 필요합니다' },
  });
  assert.equal(reason, '승인된 직원 정보가 필요합니다');
});

test('falls back when the scope has not been evaluated yet', () => {
  assert.equal(
    accessBlockedReason({ hasApiBase: true, scopeResult: null }),
    UNKNOWN_SCOPE_REASON,
  );
  assert.equal(
    accessBlockedReason({ hasApiBase: true, scopeResult: undefined }),
    UNKNOWN_SCOPE_REASON,
  );
});

test('never returns an empty reason — a blank blocked screen tells the user nothing', () => {
  const reason = accessBlockedReason({ hasApiBase: true, scopeResult: { ok: false, reason: '' } });
  assert.ok(reason && reason.length > 0, JSON.stringify(reason));
});
