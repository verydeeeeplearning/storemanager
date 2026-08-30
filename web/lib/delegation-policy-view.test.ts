/**
 * 자동 처리 권한 — **기능 10종을 한 눈에** (PLAN_56 Phase 4).
 *
 * ## 🔴 무엇이 없었나
 *
 * 화면은 `<select>` 로 기능을 **한 번에 하나씩** 보여 줬다. 그런데 점주가 이 화면에서
 * 물어보는 것은 *"이 에이전트가 내 가게에서 **어디까지** 맘대로 하나"* 이고, 그 답은
 * 기능 열 개를 **나란히 놓아야** 나온다. 하나씩 열어 열 번 기억하는 것은 답이 아니다.
 *
 * 그리고 백엔드는 줄마다 17필드를 보내는데 화면은 10필드만 읽었다 — 한도(`thresholds`)·
 * 묶음 상한(`a1_bundle_limits`)·보고 주기(`digest_schedule`)·보관 기간은 **저장 payload 를
 * 만들 때만** 읽히고 화면에는 한 번도 안 떴다(실측 2026-08-25).
 *
 * ## 🔒 빈칸을 통과로 읽지 않는다
 *
 * 이 파일에서 가장 중요한 단언이다. `effective` 에 없는 기능을 *"제한 없음"* 으로 그리면
 * **정반대**를 말하게 된다 — 정책이 없다는 것은 자동 실행이 열려 있다는 뜻이 아니라
 * 아무것도 정해지지 않았다는 뜻이다.
 */

import { ROLE_LABEL } from './role-label';
import { describe, expect, it } from 'vitest';

import {
  POLICY_FEATURES,
  policyChain,
  policyHistory,
  policyMatrix,
  policyRow,
} from '@/lib/delegation-policy-view';
import type { DelegationPolicyList } from '@/lib/manager-types';

function effective(overrides: Record<string, unknown> = {}) {
  return {
    store_id: null,
    feature_id: 'F01',
    goal: '확인 먼저 하고 움직인다',
    thresholds: {},
    digest_schedule: [],
    escalation_chain: ['owner'],
    allowed_a0_actions: [],
    a1_bundle_limits: {},
    forbidden_actions: [],
    retention_days: null,
    policy_refs: [],
    delegation_policy_ref: 'delegation-policy:11111111-1111-4111-8111-111111111111',
    delegation_policy_version: 1,
    delegation_policy_hash: 'a'.repeat(64),
    compiled_authorization_digest: `sha256:${'b'.repeat(64)}`,
    revocation_epoch: 0,
    compiled_diff: {},
    ...overrides,
  };
}

function version(overrides: Record<string, unknown> = {}) {
  return {
    policy_id: '39f1c885-795b-5c15-8865-c24c7a991c21',
    scope_kind: 'FEATURE',
    store_id: null,
    feature_id: 'F02',
    version: 1,
    goal: '체크리스트 이상은 담당자에게만 알린다',
    thresholds: {},
    digest_schedule: [],
    escalation_chain: [],
    allowed_a0_actions: ['조회'],
    a1_bundle_limits: {},
    forbidden_actions: [],
    retention_days: null,
    canonical_hash: 'c'.repeat(64),
    effective_from: '2026-08-25T00:50:11.029940Z',
    expires_at: null,
    created_by: '00000000-0000-4000-8000-0000000000a1',
    approved_by: '00000000-0000-4000-8000-0000000000a1',
    supersedes_version: null,
    ...overrides,
  };
}

function list(overrides: Record<string, unknown> = {}): DelegationPolicyList {
  return {
    as_of: '2026-08-25T09:00:00+09:00',
    store_id: null,
    feature_ids: ['F01'],
    versions: [],
    effective: [effective()],
    ...overrides,
  } as unknown as DelegationPolicyList;
}

describe('policyMatrix — 기능 10종을 나란히', () => {
  it('응답에 하나만 있어도 **열 줄**을 만든다', () => {
    const rows = policyMatrix(list());
    expect(rows).toHaveLength(10);
    expect(rows.map((row) => row.featureId)).toEqual([...POLICY_FEATURES]);
  });

  it('🔒 없는 기능은 "미설정" 이다 — 허용이 아니다', () => {
    /*
      🔴 여기가 이 파일의 요점이다. 빈칸을 통과로 읽으면 **정반대**를 말한다.
         화면은 이 줄을 "제한 없음" 이 아니라 "정해진 것이 없음" 으로 그려야 한다.
    */
    const rows = policyMatrix(list());
    const missing = rows.find((row) => row.featureId === 'F07');
    expect(missing?.autonomy).toBe('unset');
    expect(missing?.allowed).toEqual([]);
    expect(missing?.autonomyLabel).not.toContain('허용');
    expect(missing?.autonomyLabel).toMatch(/[가-힣]/);
  });

  it('자동 허용 항목이 있으면 그 **개수**를 말한다', () => {
    const rows = policyMatrix(
      list({ effective: [effective({ allowed_a0_actions: ['조회', '요약 작성'] })] }),
    );
    const row = rows.find((item) => item.featureId === 'F01');
    expect(row?.autonomy).toBe('auto');
    expect(row?.autonomyLabel).toContain('2');
  });

  it('자동 허용이 비면 "모두 승인 필요" 다 (미설정과 다르다)', () => {
    const rows = policyMatrix(list());
    const row = rows.find((item) => item.featureId === 'F01');
    expect(row?.autonomy).toBe('approval');
    expect(row?.autonomyLabel).not.toBe(
      rows.find((item) => item.featureId === 'F07')?.autonomyLabel,
    );
  });

  it('🔒 이 기능 **전용** 정책이 있는지를 이력에서 판정한다', () => {
    const rows = policyMatrix(
      list({
        effective: [effective(), effective({ feature_id: 'F02' })],
        versions: [version(), version({ scope_kind: 'TENANT', feature_id: null, version: 1 })],
      }),
    );
    expect(rows.find((row) => row.featureId === 'F02')?.own).toBe(true);
    // F01 은 유효 정책이 있지만 **전용** 정책은 없다 — 테넌트 기본값을 물려받았다.
    expect(rows.find((row) => row.featureId === 'F01')?.own).toBe(false);
  });
});

describe('한도 — 내부 키를 화면에 내보내지 않는다', () => {
  it('한도와 묶음 상한이 한 목록으로 한글 라벨과 함께 나온다', () => {
    const rows = policyMatrix(
      list({
        effective: [
          effective({
            thresholds: { margin_drop_pp: 3 },
            a1_bundle_limits: { order_amount_krw: 300000 },
          }),
        ],
      }),
    );
    const limits = rows.find((row) => row.featureId === 'F01')?.limits ?? [];
    expect(limits).toHaveLength(2);
    for (const limit of limits) {
      expect(limit.label).toMatch(/[가-힣]/);
      expect(limit.label).not.toContain('_');
    }
    // 금액은 자릿수 구분이 있어야 읽힌다.
    expect(limits.find((limit) => limit.key === 'order_amount_krw')?.value).toContain(',');
  });

  it('🔒 모르는 키는 **버리지 않는다** — 원문을 남긴다', () => {
    // 조용히 사라지면 "한도가 없다" 로 잘못 읽힌다. 사전에 없다는 것과 값이 없다는 것은 다르다.
    const rows = policyMatrix(
      list({ effective: [effective({ thresholds: { brand_new_key: 7 } })] }),
    );
    const limits = rows.find((row) => row.featureId === 'F01')?.limits ?? [];
    expect(limits).toHaveLength(1);
    expect(limits[0].label).toContain('brand_new_key');
  });

  it('보고 주기와 보고 순서도 한글이다', () => {
    const rows = policyMatrix(
      list({
        effective: [effective({ digest_schedule: ['daily_09'], escalation_chain: ['manager', 'owner'] })],
      }),
    );
    const row = rows.find((item) => item.featureId === 'F01');
    expect(row?.digest.join(' ')).toMatch(/[가-힣]/);
    expect(row?.digest.join(' ')).not.toContain('daily_09');
    // 🔒 `담당자` 는 보고 순서 전용 어휘고, `owner` 는 멤버십 역할이라 단일 출처가 정한다.
    expect(row?.escalation).toEqual(['담당자', ROLE_LABEL.owner]);
  });
});

describe('policyChain — 근거 사슬이 범위를 말한다', () => {
  const REF_TENANT = 'delegation-policy:34f56f0e-f177-5ba2-9b31-3ebd78fcd9b7:v2';
  const REF_FEATURE = 'delegation-policy:39f1c885-795b-5c15-8865-c24c7a991c21:v1';

  const chained = () =>
    list({
      effective: [effective({ feature_id: 'F02', policy_refs: [REF_TENANT, REF_FEATURE] })],
      versions: [
        version({
          policy_id: '34f56f0e-f177-5ba2-9b31-3ebd78fcd9b7',
          scope_kind: 'TENANT',
          feature_id: null,
          version: 2,
        }),
        version({ policy_id: '39f1c885-795b-5c15-8865-c24c7a991c21' }),
      ],
    });

  it('🔴 두 링크가 **같은 이름**이 아니다', () => {
    /*
      🔴 종전에는 `위임 정책 v2 → 위임 정책 v1` 이었다(실측 2026-08-25 캡처).
         무엇이 전체 기본값이고 무엇이 이 기능 전용인지 알 수 없었다 — 이 화면의
         요점이 바로 그 상속 관계인데.
    */
    const links = policyChain(chained(), 'F02');
    expect(links).toHaveLength(2);
    expect(links[0].text).not.toBe(links[1].text);
    expect(links[0].text).toContain('전체');
    expect(links[1].text).toContain('이 기능');
    // 버전은 그대로 옮긴다 — v1 과 v2 는 다른 정책이다.
    expect(links[0].text).toContain('v2');
    expect(links[1].text).toContain('v1');
  });

  it('🔒 원문을 버리지 않는다 — 감사에서 지목할 것이 사라진다', () => {
    expect(policyChain(chained(), 'F02').map((link) => link.full)).toEqual([
      REF_TENANT,
      REF_FEATURE,
    ]);
  });

  it('🔒 범위를 못 찾으면 **지어내지 않는다**', () => {
    // 틀린 범위를 말하는 것이 모르는 것보다 나쁘다 — 짧은 형태로 떨어진다.
    const orphan = list({
      effective: [effective({ policy_refs: [REF_TENANT] })],
      versions: [],
    });
    const [link] = policyChain(orphan, 'F01');
    expect(link.text).not.toContain('전체 매장');
    expect(link.text).toContain('v2');
    expect(link.full).toBe(REF_TENANT);
  });

  it('근거가 없으면 빈 목록이다 (화면이 "서버 기본값" 이라 말한다)', () => {
    expect(policyChain(list(), 'F01')).toEqual([]);
  });
});

describe('policyRow · policyHistory', () => {
  it('policyRow 는 매트릭스와 **같은 줄**을 준다', () => {
    const source = list();
    expect(policyRow(source, 'F01')).toEqual(
      policyMatrix(source).find((row) => row.featureId === 'F01'),
    );
  });

  it('🔒 이력은 **행 id 를 싣지 않고** 누가·언제·무엇이 달라졌나만 말한다', () => {
    /*
      🔴 `created_by`·`approved_by` 는 actor UUID 다. 그대로 그리면 마진 화면에서 막
         고친 그 결함(`원가 근거 — menu_cost:c93d3fef-…`)을 여기서 되풀이한다.
      🥇 대신 **만든 사람과 승인한 사람이 같은가**를 말한다 — 그것이 이 화면에서
         실제로 뜻이 있는 통제다(자기 결재인지 아닌지).
    */
    const entries = policyHistory(list({ versions: [version()] }), 'F02');
    expect(entries).toHaveLength(1);
    const text = JSON.stringify(entries[0]);
    expect(text).not.toContain('0000000000a1');
    expect(entries[0].approval).toMatch(/[가-힣]/);
    expect(entries[0].scope).toMatch(/[가-힣]/);
    expect(entries[0].supersedes).toMatch(/[가-힣]/);
  });

  it('만든 사람과 승인한 사람이 다르면 다르게 말한다', () => {
    const same = policyHistory(list({ versions: [version()] }), 'F02')[0];
    const other = policyHistory(
      list({ versions: [version({ approved_by: '00000000-0000-4000-8000-0000000000b2' })] }),
      'F02',
    )[0];
    expect(other.approval).not.toBe(same.approval);
  });

  it('🔒 다른 기능의 이력이 섞이지 않는다', () => {
    const entries = policyHistory(
      list({ versions: [version(), version({ feature_id: 'F05', version: 2 })] }),
      'F02',
    );
    expect(entries).toHaveLength(1);
  });

  it('최신이 위다 — 이력은 쌓이는 순서의 반대로 읽는다', () => {
    const entries = policyHistory(
      list({ versions: [version({ version: 1 }), version({ version: 2, supersedes_version: 1 })] }),
      'F02',
    );
    expect(entries.map((entry) => entry.version)).toEqual([2, 1]);
    expect(entries[0].supersedes).toContain('1');
  });
});
