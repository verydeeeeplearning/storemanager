import { describe, expect, it } from 'vitest';

import { parseDossier, parseLiveFeature } from './live-feature-types';

const envelope = (data: Record<string, unknown>, effect = 'PROPOSAL_ONLY') => ({
  data, data_source_mode: 'LIVE', delivery_evidence_level: 'LOCAL_INTEGRATED',
  effect_capability: effect, source_evidence: [],
});

describe('live feature projections', () => {
  it('normalizes all seven live product surfaces without fixture facts', () => {
    expect(parseLiveFeature('schedule', envelope({
      external_effect_count: 0, static_prototype: false, cycles: [], current_drafts: [], confirmed_shifts: [],
    }))).not.toBeNull();
    expect(parseLiveFeature('labor', envelope({
      external_effect: false, payment_or_filing_performed: false, state: 'blocked_pending_independent_review',
      drafts: [], blockers: ['independent_lab01_ed25519_review_missing_or_invalid'],
    }, 'BLOCKED'))).not.toBeNull();
    expect(parseLiveFeature('margin', envelope({
      external_effect_count: 0, lines: [], metric_label: '상품 직접 원재료비 기준 마진',
      total_direct_cost_margin_krw: null, direct_cost_margin_rate: null, input_completeness_ratio: 0,
      accuracy_warnings: [], forbidden_claims: ['settlement_completed'],
    }, 'READ_ONLY'))).not.toBeNull();
    expect(parseLiveFeature('grants', envelope({
      external_effect_count: 0, preparation_boundary: 'draft_only_no_external_submission',
      items: [], missing_profile_facts: [], forbidden_claims: ['eligibility_confirmed'],
    }))).not.toBeNull();
    expect(parseLiveFeature('orders', {
      snapshot: null, items: [], data_source_mode: null,
      delivery_evidence_level: 'LOCAL_INTEGRATED', effect_capability: 'PROPOSAL_ONLY',
    })).not.toBeNull();
    expect(parseLiveFeature('reviews', { items: [] })).not.toBeNull();
    expect(parseLiveFeature('campaigns', envelope({
      id: 'opportunity-1', outcome: 'do_not_campaign', reasons: ['inventory_blocked'],
      confidence: 1, candidate_window: '14:00-17:00 Asia/Seoul', limitations: ['no_causal_claim'],
      source_freshness: {}, causal_claim_allowed: false, external_effect_count: 0,
    }))).not.toBeNull();
  });

  it('rejects prototype drift and preserves dossier manual-submission boundaries', () => {
    expect(parseLiveFeature('orders', {
      snapshot: null, items: [], fixture: true,
      delivery_evidence_level: 'LOCAL_INTEGRATED', effect_capability: 'PROPOSAL_ONLY',
    })).toBeNull();
    const dossier = parseDossier(envelope({
      case_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', state: 'questions_pending', version: 2,
      source_changed: false, deadline_passed: false,
      questions: [{ field: 'region', answered: false, reason_ref: 'reason:missing' }],
      artifacts: [{ version: 1, content_ref: 'artifact:dossier:1', citations: ['notice:1'], conflict_refs: [] }],
      manual_submission: null, submission_capability: 'USER_MANUAL_ONLY', external_effect_count: 0,
    }));
    expect(dossier?.questions[0].answered).toBe(false);
    expect(dossier?.manualSubmission).toBe(false);
    expect(dossier?.externalEffectCount).toBe(0);
  });
});
