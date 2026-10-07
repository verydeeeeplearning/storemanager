/**
 * 승급 검토함 픽스처 (`PLAN_61` P8.4).
 *
 * 🔒 **라이브가 주는 필드는 픽스처도 준다.** 한쪽만 비면 그 칸이 mock 에서만 비어 보이고,
 *    빈 칸은 *"아직 안 썼다"* 와 구별되지 않는다(구 `api/dashboard/route.ts` 의 같은 주석 — 2026-10-07 PLAN_70 GS-1 에서 삭제, git 이력에 있다).
 *
 * ⚠️ 값은 백엔드의 `_proposal_item()` 모양을 그대로 따른다 — 스네이크 케이스다.
 */
export const PROMOTIONS_FIXTURE = {
  items: [
    {
      id: 'aaaaaaaa-1111-4111-8111-111111111111',
      proposal_key: 'promo-exe01-1',
      capability: 'EXE-01',
      eval_run_id: 'bbbbbbbb-1111-4111-8111-111111111111',
      from_level: 'L2',
      to_level: 'L3',
      mutability_tier: 'T2',
      candidate_version: 'candidate:private-v18',
      known_good_version: 'model:private-v17',
      status: 'pending',
      proposed_by: 'agent',
      decided_by: null,
      audit_ref: 'audit:promo-1',
      experiment_evidence_ref: null,
      created_at: '2026-08-31T01:00:00Z',
      decided_at: null,
    },
    {
      id: 'aaaaaaaa-2222-4222-8222-222222222222',
      proposal_key: 'promo-mon03-1',
      capability: 'MON-03',
      eval_run_id: 'bbbbbbbb-2222-4222-8222-222222222222',
      from_level: 'L1',
      to_level: 'L2',
      mutability_tier: 'T2',
      candidate_version: 'candidate:private-v9',
      known_good_version: 'model:private-v8',
      status: 'approved',
      proposed_by: 'agent',
      decided_by: 'owner',
      audit_ref: 'audit:promo-2',
      experiment_evidence_ref: null,
      created_at: '2026-08-30T01:00:00Z',
      decided_at: '2026-08-30T02:00:00Z',
    },
  ],
} as const;
