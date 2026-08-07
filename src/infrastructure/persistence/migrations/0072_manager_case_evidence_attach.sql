-- 진단 #21 A등급: 이미 목표 상태인 케이스에 실은 증거가 조용히 버려지는 결함 수정.
-- manager_case_projector.transition(target=current)은 _transition_path가 ()를 반환해
-- 증거 병합 루프가 돌지 않았고, restrict_manager_case_update 트리거는 lifecycle self-loop
-- (예: executing→executing)을 거부해 증거 전용 append도 막혀 있었다.
--
-- 이 마이그레이션은 트리거에 "증거 전용 self-transition" 통로 하나만 좁게 연다:
--   • lifecycle 불변(NEW = OLD) 이고
--   • canonical_refs 불변(계획 교체는 여전히 planned→planned 경로로만) 이며
--   • 종결 상태(cancelled)가 아니다.
-- 식별자·출처 불변(위), 모든 authority/evidence 배열의 append-only(위), version CAS(위)는
-- 이 통로에서도 그대로 선행 검사된다. 결과적으로 이 self-loop는 이미 허용된 planned→planned
-- revise-plan(canonical_refs를 교체하기까지 한다)보다 **더 좁은** 연산이라 append-only·상태머신
-- 보안 자산을 약화시키지 않는다. 도메인 attach_case_evidence가 "새 증거 1건 이상"을 강제한다.

CREATE OR REPLACE FUNCTION app.restrict_manager_case_update()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public, app
AS $$
BEGIN
  IF NEW.case_id IS DISTINCT FROM OLD.case_id
     OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
     OR NEW.store_id IS DISTINCT FROM OLD.store_id
     OR NEW.kind IS DISTINCT FROM OLD.kind
     OR NEW.feature_id IS DISTINCT FROM OLD.feature_id
     OR NEW.primary_capability_id IS DISTINCT FROM OLD.primary_capability_id
     OR NEW.source_type IS DISTINCT FROM OLD.source_type
     OR NEW.source_ref IS DISTINCT FROM OLD.source_ref
     OR NEW.source_fingerprint IS DISTINCT FROM OLD.source_fingerprint
     OR NEW.goal_ref IS DISTINCT FROM OLD.goal_ref
     OR NEW.opened_at IS DISTINCT FROM OLD.opened_at
  THEN
    RAISE EXCEPTION 'manager case identity and source are immutable' USING ERRCODE='42501';
  END IF;
  IF NEW.version <> OLD.version + 1 THEN
    RAISE EXCEPTION 'manager case update requires version CAS' USING ERRCODE='40001';
  END IF;
  -- canonical_refs is the *current* plan/fact set, not an audit link: revise-plan
  -- swaps a superseded plan ref out (and preserves it in evidence_refs), so it is
  -- deliberately excluded from the append-only guarantee below.
  IF NOT OLD.run_refs <@ NEW.run_refs
     OR NOT OLD.approval_refs <@ NEW.approval_refs
     OR NOT OLD.outbox_refs <@ NEW.outbox_refs
     OR NOT OLD.receipt_refs <@ NEW.receipt_refs
     OR NOT OLD.evidence_refs <@ NEW.evidence_refs
  THEN
    RAISE EXCEPTION 'manager case authority and evidence links are append-only'
      USING ERRCODE='42501';
  END IF;
  -- Evidence-only append at the current state (case.evidence_attached): lifecycle is
  -- invariant and canonical_refs is untouched, so this is strictly narrower than the
  -- planned->planned revise-plan self-transition allowed by the matrix below (which
  -- additionally swaps canonical_refs). Identity/source immutability and append-only
  -- growth of every authority/evidence array are already enforced above, and version
  -- CAS still applies, so no new mutation surface is introduced. Terminal 'cancelled'
  -- takes no further evidence.
  IF NEW.lifecycle = OLD.lifecycle
     AND OLD.lifecycle <> 'cancelled'
     AND NEW.canonical_refs = OLD.canonical_refs
  THEN
    RETURN NEW;
  END IF;
  IF NOT (CASE OLD.lifecycle
    WHEN 'detected' THEN NEW.lifecycle IN ('assessing','cancelled')
    WHEN 'assessing' THEN NEW.lifecycle IN ('planned','cancelled','failed','needs_takeover')
    -- 'planned' self-transition is revise-plan superseding the current plan.
    WHEN 'planned' THEN NEW.lifecycle IN (
      'planned','awaiting_approval','executing','monitoring','cancelled','failed',
      'needs_takeover'
    )
    WHEN 'awaiting_approval' THEN NEW.lifecycle IN (
      'executing','cancelled','failed','needs_takeover'
    )
    WHEN 'executing' THEN NEW.lifecycle IN ('monitoring','resolved','failed','needs_takeover')
    WHEN 'monitoring' THEN NEW.lifecycle IN ('executing','resolved','failed','needs_takeover')
    -- After a takeover stopped automation the owner may either resume read-only
    -- monitoring ('monitoring', no external effect) or supersede the remaining
    -- plan via revise-plan ('planned'); both are exposed by _available_actions.
    WHEN 'needs_takeover' THEN NEW.lifecycle IN (
      'assessing','cancelled','monitoring','planned'
    )
    WHEN 'failed' THEN NEW.lifecycle = 'needs_takeover'
    WHEN 'resolved' THEN NEW.lifecycle = 'assessing'
    WHEN 'cancelled' THEN false
    ELSE false
  END) THEN
    RAISE EXCEPTION 'invalid manager case lifecycle transition' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END
$$;
