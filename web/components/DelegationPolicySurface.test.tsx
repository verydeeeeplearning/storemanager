/**
 * 자동 처리 권한 화면의 **세 상태 렌더** (PLAN_54 C3 Phase 1 · x4 하네스).
 *
 * 🔴 이 화면은 게이트·권한·장애를 한 문장으로 접었고, 실패한 뒤에도 본문은 *"정책을
 *    불러오는 중입니다"* 를 유지했다. 그 둘은 **렌더에 성공하는 결함**이라 빌드도 유닛도
 *    잡지 못한다 — 화면을 실제로 그려 봐야 보인다.
 */
import { ROLE_LABEL } from '@/lib/role-label';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DelegationPolicySurface } from './DelegationPolicySurface';

afterEach(() => {
  vi.unstubAllGlobals();
});

/*
  🔴 **픽스처가 백엔드보다 얇았다.** 10필드만 담고 있어서, 화면이 나머지 일곱을
     그리기 시작해도 이 테스트는 아무 말도 하지 않았을 것이다 — 픽스처에 없는 필드는
     화면에서도 없으니까. 계약이 17필드면 픽스처도 17필드다.
*/
const EFFECTIVE = {
  store_id: null,
  feature_id: 'F01',
  delegation_policy_ref: 'delegation-policy:11111111-1111-4111-8111-111111111111',
  delegation_policy_version: 3,
  delegation_policy_hash: 'a'.repeat(64),
  compiled_authorization_digest: `sha256:${'b'.repeat(64)}`,
  revocation_epoch: 0,
  /* 🔴 여기를 빈 객체로 두면 "달라진 항목" 목록이 안 그려지고, **값 쪽 원문 노출**을
     아무도 못 본다 — 실제로 그렇게 `daily_09` 가 화면에 떴다(실측 2026-08-25). */
  compiled_diff: {
    digest_schedule: ['daily_09'],
    escalation_chain: ['manager', 'owner'],
    thresholds: { margin_drop_pp: 3 },
  },
  goal: '확인 먼저 하고 움직인다',
  policy_refs: [],
  thresholds: { margin_drop_pp: 3 },
  a1_bundle_limits: { order_amount_krw: 300000 },
  digest_schedule: ['daily_09'],
  escalation_chain: ['manager', 'owner'],
  retention_days: 180,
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

describe('🔴 기능 10종 매트릭스 (PLAN_56 Phase 4)', () => {
  /*
    🔴 이 화면은 `<select>` 로 **한 번에 한 기능**만 보여 줬다. 점주가 여기서 묻는
       것은 *"어디까지 맘대로 하나"* 이고 그 답은 열 개를 나란히 놓아야 나온다.
    ⚠️ `contract-coverage` 래칫은 이것을 못 잡는다 — 화면이 `thresholds` 를 *저장
       payload 를 만들 때* 읽고 있어서 이미 "읽음" 이었다. **그리는지**는 여기서 본다.
  */

  it('응답에 한 기능만 있어도 **열 줄**이 나온다', async () => {
    stubFetch(200, LIST);
    render(<DelegationPolicySurface />);

    const table = await waitFor(() => screen.getByRole('table', { name: '기능별 자동 처리 권한' }));
    expect(table.querySelectorAll('tbody tr')).toHaveLength(10);
  });

  it('🔒 정책이 없는 기능은 "허용" 이 아니라 "아직 정해지지 않음" 이다', async () => {
    // 빈칸을 통과로 읽으면 화면이 **정반대**를 말한다.
    stubFetch(200, LIST);
    render(<DelegationPolicySurface />);

    await waitFor(() => screen.getByRole('table', { name: '기능별 자동 처리 권한' }));
    expect(screen.getAllByText('아직 정해지지 않음').length).toBe(9);
  });

  it('🔴 화면에 처음 뜨는 네 값 — 한도 · 묶음 상한 · 보고 주기 · 보관 기간', async () => {
    /*
      🔴 넷 다 백엔드가 계속 보내고 있었고 화면은 *저장 payload 를 되돌려 보낼 때만*
         읽었다(`latest?.thresholds ?? {}`). 점주가 *"어디까지 맘대로 하나"* 를 판단하는
         데 가장 필요한 숫자가 그것이다.
    */
    stubFetch(200, LIST);
    render(<DelegationPolicySurface />);

    await waitFor(() => screen.getByText('지금 적용 중인 정책'));
    /*
      🔴 **처음엔 `screen.getAllByText` 로 화면 전체에서 찾았다. 뮤테이션이 잡았다** —
         상세에서 한도를 통째로 지워도 초록이었다. 같은 값이 **매트릭스에도** 있어서
         단언이 그쪽에 걸렸기 때문이다(`NO SIGNAL`). 두 자리를 각각 지키려면 단언도
         각각의 자리를 봐야 한다.
    */
    const detail = document.querySelector('.canary-summary');
    expect(detail, '상세 정의 목록이 없다').toBeTruthy();
    const text = detail?.textContent ?? '';
    expect(text).toContain('표준 대비 마진율 하락 3%p');
    expect(text).toContain('1회 발주 금액 300,000원');
    expect(text).toContain('매일 오전 9시');
    expect(text).toContain('180일');
    expect(text).toContain(`담당자 → ${ROLE_LABEL.owner}`);
  });

  it('🔒 내부 키가 화면에 새지 않는다', async () => {
    stubFetch(200, LIST);
    render(<DelegationPolicySurface />);

    await waitFor(() => screen.getByText('지금 적용 중인 정책'));
    for (const key of ['margin_drop_pp', 'order_amount_krw', 'daily_09', 'manager']) {
      expect(document.body.textContent).not.toContain(key);
    }
  });
});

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
