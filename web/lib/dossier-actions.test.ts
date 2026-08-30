import { describe, expect, it } from 'vitest';

import {
  DOSSIER_CONSENT,
  DOSSIER_GOAL_REF,
  SUPPORTED_ACTIONS,
  actionPath,
  consentRef,
  createBody,
  createPath,
  documentSelectPath,
  openActions,
  retentionUntil,
  reviewBody,
  startIssues,
  submissionBody,
  submissionIssues,
  supplementBody,
  supplementIssues,
  versionBody,
  type DossierActionContext,
  type DossierStartContext,
} from './dossier-actions';
import { caseIdOf, consentIdOf } from '@/components/GrantDossierStart';

/** PLAN_54 C9 Phase 6 — 준비실을 여는 문과 바꾸는 손. */

const NOW = new Date('2026-08-23T00:00:00Z');

const START: DossierStartContext = {
  opportunityId: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
  sourceVersion: 'a'.repeat(64),
  deadline: '2026-08-28T00:00:00+00:00',
  preparationAllowed: true,
};

const ROOM: DossierActionContext = {
  caseId: '7c9e6679-7425-40de-944b-e07fc1f90ae7',
  version: 3,
  actions: ['answer_safe_facts', 'select_approved_document', 'cancel'],
  unselectedDocuments: ['document:approved:business-registration'],
};

describe('준비 시작', () => {
  it('🔴 동의의 목적·채널·상태가 계약과 같다 — 하나만 어긋나도 영원히 거부다', () => {
    // 백엔드 대조는 `test_dossier_action_coverage.py` 가 SQL 과 직접 한다. 여기서는
    // 값이 실수로 비거나 기존 동의 화면의 'web' 으로 되돌아가지 않는지만 본다.
    expect(DOSSIER_CONSENT.purpose).toBe('grant_application_preparation');
    expect(DOSSIER_CONSENT.channel).toBe('product');
    expect(DOSSIER_CONSENT.channel).not.toBe('web');
    expect(DOSSIER_CONSENT.status).toBe('granted');
  });

  it('🔒 보존 기한은 마감 뒤까지 가되 1년을 넘지 않는다', () => {
    const near = retentionUntil('2026-08-28T00:00:00Z', NOW)!;
    // 마감 + 180일.
    expect(near.slice(0, 10)).toBe('2027-02-24');

    // 🔴 마감이 아주 멀면 상한에 걸린다 — 안 자르면 백엔드가 `InvalidValue` 로 죽고
    //    그 실패는 "왜인지 안 되는 버튼" 으로만 보인다.
    const far = retentionUntil('2028-01-01T00:00:00Z', NOW)!;
    expect(new Date(far).getTime()).toBeLessThanOrEqual(NOW.getTime() + 365 * 86400000);
    expect(new Date(far).getTime()).toBeGreaterThan(NOW.getTime());
  });

  it('🔒 마감을 못 읽으면 보존 기한을 지어내지 않는다', () => {
    expect(retentionUntil(null, NOW)).toBeNull();
    expect(retentionUntil('상시', NOW)).toBeNull();
  });

  it('🔴 준비할 수 없거나 판 번호를 모르면 시작하지 않는다', () => {
    expect(startIssues(START, NOW)).toEqual([]);
    expect(startIssues({ ...START, preparationAllowed: false }, NOW)).toHaveLength(1);
    expect(startIssues({ ...START, sourceVersion: 'nope' }, NOW)).toHaveLength(1);
    expect(startIssues({ ...START, deadline: null }, NOW)).toHaveLength(1);
  });

  it('생성 본문이 계약 모양을 만족한다', () => {
    const body = createBody(START, { storeId: 's1', consentId: 'c1', idempotencyKey: 'k1' }, NOW);
    expect(body.goal_ref).toBe(DOSSIER_GOAL_REF);
    expect(body.consent_ref).toBe('consent:c1');
    expect(body.expected_source_version).toBe(START.sourceVersion);
    expect(body.retention_until).toBeTruthy();
  });

  it('🔴 질문을 만들지 않는다 — 만들면 준비실이 통째로 멈춘다', () => {
    // `answer_safe_facts` 없이는 미답변 질문을 없앨 수 없고, 조사 착수 조건이
    // "미답변 질문 0건" 이라 그 준비실은 영원히 조사되지 않는다.
    const body = createBody(START, { storeId: 's1', consentId: 'c1', idempotencyKey: 'k1' }, NOW);
    expect(body.missing_fact_fields).toEqual([]);
  });

  it('경로에 식별자가 인코딩된다', () => {
    expect(createPath('A/B')).toBe('/api/grants/A%2FB/dossiers');
    expect(consentRef('c1')).toBe('consent:c1');
  });

  it('응답에서 id 를 읽되 없으면 지어내지 않는다', () => {
    expect(consentIdOf({ item: { id: 'c1' } })).toBe('c1');
    expect(consentIdOf({ id: 'c1' })).toBeNull();
    expect(consentIdOf(null)).toBeNull();
    expect(caseIdOf({ data: { case_id: 'k1' } })).toBe('k1');
    expect(caseIdOf({ case_id: 'k1' })).toBeNull();
  });
});

describe('준비실 조치', () => {
  it('🔴 봉투가 준 것 중 **부를 수 있는 것만** 연다', () => {
    const open = openActions(ROOM);
    expect(open).toContain('select_approved_document');
    expect(open).toContain('cancel');
    // `answer_safe_facts` 는 봉투가 줘도 열지 않는다 — 본문을 만들 수 없다.
    expect(open).not.toContain('answer_safe_facts');
    expect([...SUPPORTED_ACTIONS]).not.toContain('answer_safe_facts');
  });

  it('🔴 판 번호를 모르면 아무것도 열지 않는다 — 눌러 봐야 422 다', () => {
    expect(openActions({ ...ROOM, version: null })).toEqual([]);
  });

  it('🔒 봉투에 없는 조치는 열리지 않는다', () => {
    expect(openActions({ ...ROOM, actions: ['cancel'] })).toEqual(['cancel']);
  });

  it('경로가 계약 경로와 같다', () => {
    expect(actionPath(ROOM, 'cancel')).toBe(`/api/grants/dossiers/${ROOM.caseId}/cancel`);
    expect(actionPath(ROOM, 'review_for_manual_submission')).toContain('/review');
    expect(actionPath(ROOM, 'record_manual_submission')).toContain('/manual-submission');
    expect(actionPath(ROOM, 'record_supplement_request')).toContain('/supplements');
    expect(actionPath(ROOM, 'answer_safe_facts')).toBeNull();
  });

  it('🔴 문서 참조는 인코딩하지 않는다 — BFF 허용목록이 디코드된 모양을 본다', () => {
    const path = documentSelectPath(ROOM, 'document:approved:business-registration');
    expect(path).toContain('/documents/document:approved:business-registration/select');
    expect(path).not.toContain('%3A');
  });

  it('모든 본문이 판 번호를 싣는다 — 낙관적 잠금', () => {
    expect(versionBody(ROOM).expected_version).toBe(3);
    expect(reviewBody(ROOM, NOW).expected_version).toBe(3);
    expect(submissionBody(ROOM, { portal: 'x', reference: 'y' }, NOW).expected_version).toBe(3);
    expect(supplementBody(ROOM, { requestRef: 'r1', fields: [] }, NOW).expected_version).toBe(3);
  });

  it('검토 참조가 이 준비실의 이 판을 가리킨다', () => {
    expect(reviewBody(ROOM, NOW).review_ref).toBe(`review:dossier:${ROOM.caseId}:v3`);
  });

  it('🔒 접수 기록은 빈 값을 받지 않는다', () => {
    expect(submissionIssues({ portal: '  ', reference: 'r' })).toHaveLength(1);
    expect(submissionIssues({ portal: 'p', reference: '  ' })).toHaveLength(1);
    expect(submissionIssues({ portal: 'p', reference: 'r' })).toEqual([]);
    expect(submissionIssues({ portal: 'p'.repeat(201), reference: 'r' })).toHaveLength(1);
  });

  it('🔒 첨부는 비워서 보낸다 — 화면에 승인 문서 참조를 만드는 자리가 없다', () => {
    expect(submissionBody(ROOM, { portal: 'p', reference: 'r' }, NOW).attachment_refs).toEqual([]);
  });

  it('🔴 보완 요청 번호는 계약 문자 클래스를 지킨다', () => {
    expect(supplementIssues({ requestRef: 'SUP-2026-1' })).toEqual([]);
    expect(supplementIssues({ requestRef: '' })).toHaveLength(1);
    // 공백·한글은 백엔드 패턴이 거절한다 — 보내기 전에 막는다.
    expect(supplementIssues({ requestRef: '보완 1' })).toHaveLength(1);
    expect(supplementBody(ROOM, { requestRef: 'SUP-1', fields: [] }, NOW).request_ref).toBe(
      'manual-supplement:SUP-1',
    );
  });
});
