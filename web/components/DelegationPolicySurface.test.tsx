/**
 * 자동 처리 권한 화면의 **세 상태 렌더** (PLAN_54 C3 Phase 1 · x4 하네스).
 *
 * 🔴 이 화면은 게이트·권한·장애를 한 문장으로 접었고, 실패한 뒤에도 본문은 *"정책을
 *    불러오는 중입니다"* 를 유지했다. 그 둘은 **렌더에 성공하는 결함**이라 빌드도 유닛도
 *    잡지 못한다 — 화면을 실제로 그려 봐야 보인다.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DelegationPolicySurface } from './DelegationPolicySurface';

afterEach(() => {
  vi.unstubAllGlobals();
});

const EFFECTIVE = {
  feature_id: 'F01',
  delegation_policy_version: 3,
  compiled_authorization_digest: `sha256:${'b'.repeat(64)}`,
  revocation_epoch: 0,
  compiled_diff: {},
  goal: '확인 먼저 하고 움직인다',
  policy_refs: [],
  allowed_a0_actions: [],
  forbidden_actions: [],
};

const LIST = {
  as_of: '2026-08-22T00:00:00+09:00',
  store_id: null,
  feature_ids: ['F01'],
  versions: [],
  effective: [EFFECTIVE],
};

/**
 * 🔴 `waitFor(() => document.querySelector(...)!)` 로는 못 기다린다 — 콜백이 `null` 을
 *    돌려주는 것은 실패가 아니라서 **즉시** resolve 되고, 단언은 `null.textContent` 로
 *    터진다. 기다리는 조건은 반드시 **던지는 단언**이어야 한다.
 */
async function deepState(): Promise<HTMLElement> {
  await waitFor(() => expect(document.querySelector('.deep-state')).toBeTruthy());
  return document.querySelector('.deep-state') as HTMLElement;
}

function stubFetch(status: number, body: unknown) {
  vi.stubGlobal('fetch', async () => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }));
}

describe('DelegationPolicySurface — 게이트 ≠ 장애 ≠ 권한', () => {
  it('정상이면 지금 적용 중인 정책을 그린다', async () => {
    stubFetch(200, LIST);
    render(<DelegationPolicySurface />);

    // ⚠️ 목표 문구는 본문 `<p>` 와 편집 `textarea` 두 곳에 나온다 — `getByText` 는
    //    복수 일치를 실패로 본다. 여기서 확인할 것은 **본문이 그려졌는가** 다.
    await waitFor(() => expect(screen.getByText('지금 적용 중인 정책')).toBeTruthy());
    expect(screen.getAllByText('확인 먼저 하고 움직인다').length).toBeGreaterThan(0);
    // 편집 패널은 정상일 때만 나온다.
    expect(screen.getByRole('button', { name: '새 정책 저장' })).toBeTruthy();
  });

  it('🔴 기능 게이트는 "준비 중" 이다 — 권한을 확인하라고 하지 않는다', async () => {
    stubFetch(503, {
      code: 'manager_upstream_feature_disabled',
      featureFlag: 'DELEGATION_POLICY_EDIT',
    });
    render(<DelegationPolicySurface />);

    const state = await deepState();
    expect(state.textContent).toContain('아직 열리지 않았습니다');
    expect(state.textContent).not.toContain('잠시 후');
    // 🔒 잠긴 화면에 저장 버튼을 보이는 것은 안내가 아니라 함정이다.
    expect(screen.queryByRole('button', { name: '새 정책 저장' })).toBeNull();
  });

  it('🔴 403 은 권한이고 재시도를 권하지 않는다', async () => {
    stubFetch(403, {});
    render(<DelegationPolicySurface />);

    const state = await deepState();
    expect(state.textContent).toContain('이 기능을 사용할 수 없습니다');
    expect(state.textContent).not.toContain('잠시 후');
  });

  it('502 는 일시 장애다 — 여기서만 재시도를 권한다', async () => {
    stubFetch(502, {});
    render(<DelegationPolicySurface />);

    const state = await deepState();
    expect(state.textContent).toContain('잠시 후');
  });

  it('🔴 실패한 뒤에 "불러오는 중" 이라고 말하지 않는다', async () => {
    stubFetch(403, {});
    render(<DelegationPolicySurface />);

    await deepState();
    // 이것이 원래 결함이다 — 실패해도 본문이 영원히 로딩이었다.
    expect(screen.queryByText('정책을 불러오는 중입니다.')).toBeNull();
  });

  it('🔒 막혀도 다른 기능을 볼 길은 남긴다 — 막다른 길을 만들지 않는다', async () => {
    stubFetch(403, {});
    render(<DelegationPolicySurface />);

    await deepState();
    expect(screen.getByLabelText('기능')).toBeTruthy();
  });
});
