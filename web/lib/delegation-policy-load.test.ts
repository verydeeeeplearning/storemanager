import { describe, expect, it } from 'vitest';

import { decidePolicyLoad, policyWriteMessage } from '@/lib/delegation-policy-load';

/**
 * 자동 처리 권한 화면의 **세 상태** (PLAN_54 C3 Phase 1).
 *
 * 🔴 이 화면은 로드 실패를 종류와 무관하게 한 문장으로 접었다 —
 *    *"정책을 불러오지 못했습니다. owner 또는 HQ 권한을 확인해 주세요."*
 *    기능 게이트(503)에도, 상류 장애(502)에도 **권한을 확인하라**고 말했다. 게이트는
 *    권한을 아무리 확인해도 열리지 않고, 장애는 권한 문제가 아니다.
 *
 * 🔴 그리고 실패한 뒤에도 본문은 *"정책을 불러오는 중입니다"* 를 **영원히** 유지했다 —
 *    `effective` 가 없으면 로딩으로 그렸기 때문이다. 오류 문구는 옆 패널 토스트에만 떠서,
 *    본문과 토스트가 서로 다른 사실을 말했다.
 */

const VERSION = {
  policy_id: 'p1',
  scope_kind: 'FEATURE',
  version: 3,
  goal: '확인 먼저',
  canonical_hash: 'a'.repeat(64),
  feature_id: 'F01',
  store_id: null,
  effective_from: '2026-08-22T00:00:00+09:00',
  allowed_a0_actions: [],
  forbidden_actions: [],
};

const EFFECTIVE = {
  feature_id: 'F01',
  delegation_policy_version: 3,
  compiled_authorization_digest: `sha256:${'b'.repeat(64)}`,
  revocation_epoch: 0,
  compiled_diff: {},
  goal: '확인 먼저',
  policy_refs: [],
  allowed_a0_actions: [],
  forbidden_actions: [],
};

const LIST = {
  as_of: '2026-08-22T00:00:00+09:00',
  store_id: null,
  feature_ids: ['F01'],
  versions: [VERSION],
  effective: [EFFECTIVE],
};

describe('decidePolicyLoad', () => {
  it('정상 응답은 ok 다', () => {
    expect(decidePolicyLoad(200, true, LIST, 'F01')).toEqual({ kind: 'ok', data: LIST });
  });

  it('🔴 기능 게이트는 **권한 문제가 아니다** — 명시 신호로만 게이트로 읽는다', () => {
    const load = decidePolicyLoad(
      503,
      false,
      { code: 'manager_upstream_feature_disabled', featureFlag: 'DELEGATION_POLICY_EDIT' },
      'F01',
    );
    expect(load).toEqual({ kind: 'gated', flag: 'DELEGATION_POLICY_EDIT' });
  });

  it('🔒 명시 신호 없는 503 은 게이트가 아니라 일시 장애다', () => {
    expect(decidePolicyLoad(503, false, { code: 'manager_upstream_503' }, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('🔴 403 과 401 과 502 는 서로 다른 다음 행동이다', () => {
    expect(decidePolicyLoad(403, false, {}, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'denied',
    });
    expect(decidePolicyLoad(401, false, {}, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'signed_out',
    });
    expect(decidePolicyLoad(502, false, {}, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('모양이 아니면 일시 장애 — 서버가 형식을 고치면 열린다', () => {
    expect(decidePolicyLoad(200, true, { versions: [] }, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('🔴 200 인데 그 기능의 유효 정책이 없으면 **로딩이 아니다**', () => {
    // 이것이 화면을 영원히 "불러오는 중" 으로 만들던 갈래다.
    expect(decidePolicyLoad(200, true, { ...LIST, effective: [] }, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });

  it('🔒 다른 기능의 유효 정책은 이 기능의 답이 아니다', () => {
    const other = { ...EFFECTIVE, feature_id: 'F02' };
    expect(decidePolicyLoad(200, true, { ...LIST, effective: [other] }, 'F01')).toEqual({
      kind: 'unavailable',
      reason: 'transient',
    });
  });
});

describe('policyWriteMessage', () => {
  it('🔒 CAS 충돌은 **저장과 되돌리기가 다른 문장**이다 — 무엇이 먼저 바뀌었는지가 다르다', () => {
    expect(policyWriteMessage('save', 409, {})).toContain('다른 사용자가 먼저 바꿨습니다');
    expect(policyWriteMessage('activate', 409, {})).toContain('정책 이력이 먼저 변경되었습니다');
  });

  it('🔴 게이트에 "권한을 확인" 을 붙이지 않는다 — 권한은 그것을 열지 못한다', () => {
    const message = policyWriteMessage('save', 503, {
      code: 'manager_upstream_feature_disabled',
      featureFlag: 'DELEGATION_POLICY_EDIT',
    });
    expect(message).toContain('아직 열리지 않았습니다');
    expect(message).not.toContain('권한');
    expect(message).not.toContain('잠시 후');
  });

  it('403 은 권한, 401 은 재로그인이다', () => {
    expect(policyWriteMessage('save', 403, {})).toContain('권한');
    expect(policyWriteMessage('save', 401, {})).toContain('로그인');
  });

  it('422 는 입력이고, 시간이 고쳐 주지 않는다', () => {
    const message = policyWriteMessage('save', 422, {});
    expect(message).toContain('입력');
    expect(message).not.toContain('잠시 후');
  });

  it('알 수 없는 실패만 재시도를 권한다', () => {
    expect(policyWriteMessage('activate', 500, {})).toContain('잠시 후');
  });
});
