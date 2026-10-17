import { describe, expect, it } from 'vitest';

import { grantRequirementOutcomeLabel } from './feature-vocab';
import {
  CONFIRM_ACTION,
  REQUIREMENT_OUTCOMES,
  REQUIREMENT_OUTCOME_HINT,
  confirmBody,
  confirmIssues,
  confirmPath,
  confirmationSummary,
  parseRecordedConfirmation,
  type RequirementConfirmContext,
} from './grant-requirement-confirmation';
import { featureMutation } from './manager-bff';

/**
 * 공고 요건 확인 (PLAN_71 P71-F030 후보 3).
 *
 * 픽스처의 모양은 `grants.py` 의 `RequirementConfirmationDTO` 에서 가져왔다.
 */

const CONTEXT: RequirementConfirmContext = {
  opportunityId: '2f7f0b3c-0f2f-4a3a-8c6f-1a2b3c4d5e6f',
  sourceVersion: 'a'.repeat(64),
  revision: 2,
  canConfirm: true,
  current: null,
};

const STORE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';

const RECORDED = {
  outcome: 'met',
  covered_axes: ['biz_type', 'region'],
  opportunity_revision: 2,
  confirmed_by: 'owner-1',
  confirmed_role: 'owner',
  confirmed_at: '2026-10-10T05:00:00+00:00',
  applies_to_current_revision: true,
};

describe('기록 본문', () => {
  it('🔒 BFF 본문 검증기를 통과한다 - 화면이 만든 본문이 그대로 상류에 닿는다', () => {
    for (const outcome of REQUIREMENT_OUTCOMES) {
      const body = confirmBody(CONTEXT, {
        storeId: STORE,
        outcome,
        idempotencyKey: 'grant-confirm-abcdef12',
      });
      expect(featureMutation('grant-requirement-confirmation', body)).toEqual(body);
    }
  });

  it('🔒 브라우저가 권한이나 개정 번호를 정하지 못한다 - 모르는 키는 거절된다', () => {
    const body = confirmBody(CONTEXT, {
      storeId: STORE,
      outcome: 'met',
      idempotencyKey: 'grant-confirm-abcdef12',
    });
    expect(featureMutation('grant-requirement-confirmation', { ...body, role: 'owner' })).toBeNull();
    expect(featureMutation('grant-requirement-confirmation', { ...body, opportunity_revision: 9 })).toBeNull();
    expect(featureMutation('grant-requirement-confirmation', { ...body, outcome: 'maybe' })).toBeNull();
    expect(featureMutation('grant-requirement-confirmation', { ...body, expected_source_version: 'x' })).toBeNull();
  });

  it('점주가 본 공고 버전을 본문에 싣는다 - 그 사이 개정되면 백엔드가 거절한다', () => {
    const body = confirmBody(CONTEXT, { storeId: STORE, outcome: 'met', idempotencyKey: 'k-12345678' });
    expect(body.expected_source_version).toBe('a'.repeat(64));
    expect(body.store_id).toBe(STORE);
  });

  it('경로는 공고 id 를 인코딩한다', () => {
    expect(confirmPath('bizinfo:PBLN 1')).toBe('/api/grants/bizinfo%3APBLN%201/requirement-confirmations');
  });
});

describe('열 수 있는 조건', () => {
  it('봉투가 열어 준 동작이 있을 때만 기록할 수 있다', () => {
    expect(confirmIssues(CONTEXT)).toEqual([]);
    expect(confirmIssues({ ...CONTEXT, canConfirm: false })).not.toEqual([]);
    expect(CONFIRM_ACTION).toBe('confirm_grant_requirements');
  });

  it('판 번호가 없으면 열지 않는다', () => {
    expect(confirmIssues({ ...CONTEXT, sourceVersion: '' })).not.toEqual([]);
  });
});

describe('기록된 확인 읽기', () => {
  it('계약의 모양을 읽는다', () => {
    const recorded = parseRecordedConfirmation(RECORDED);
    expect(recorded).toMatchObject({
      outcome: 'met',
      applies: true,
      revision: 2,
      coveredAxes: ['biz_type', 'region'],
    });
  });

  it('🔒 모양이 틀리면 null 이다 - 없는 확인을 지어내지 않는다', () => {
    expect(parseRecordedConfirmation(null)).toBeNull();
    expect(parseRecordedConfirmation({ ...RECORDED, outcome: 'maybe' })).toBeNull();
    expect(parseRecordedConfirmation({ ...RECORDED, opportunity_revision: 0 })).toBeNull();
    expect(parseRecordedConfirmation({ ...RECORDED, opportunity_revision: '2' })).toBeNull();
  });

  it('🔒 쓰인다는 표시가 참이 아니면 쓰이지 않는 것으로 읽는다', () => {
    const { applies_to_current_revision: _drop, ...older } = RECORDED;
    expect(parseRecordedConfirmation(older)?.applies).toBe(false);
  });
});

describe('요약 문구', () => {
  it('기록이 없으면 직접 확인하라고 말한다', () => {
    expect(confirmationSummary(CONTEXT, null)).toContain('기록 없음');
  });

  it('지금 개정에 쓰이는 확인은 결과와 개정을 함께 말한다', () => {
    const text = confirmationSummary(CONTEXT, parseRecordedConfirmation(RECORDED));
    expect(text).toContain('점주가 원문으로 확인');
    expect(text).toContain('충족');
    expect(text).toContain('공고 개정 2');
  });

  it('🔴 이전 개정의 확인은 쓰이지 않는다고 말한다 - 현재 확인처럼 보이면 원문을 다시 읽지 않는다', () => {
    const stale = parseRecordedConfirmation({
      ...RECORDED,
      opportunity_revision: 1,
      applies_to_current_revision: false,
    });
    const text = confirmationSummary(CONTEXT, stale);
    expect(text).toContain('쓰지 않습니다');
    expect(text).toContain('공고 개정 1');
    expect(text).toContain('다시 확인');
    expect(text).not.toContain('점주가 원문으로 확인:');
  });
});

describe('어휘', () => {
  it('🔒 세 결과가 모두 사람 말이다 - 영문 값이 화면에 나가지 않는다', () => {
    for (const outcome of REQUIREMENT_OUTCOMES) {
      expect(grantRequirementOutcomeLabel(outcome)).not.toMatch(/[a-z_]{3,}/);
      expect(REQUIREMENT_OUTCOME_HINT[outcome]).not.toMatch(/[a-z_]{3,}/);
    }
    expect(REQUIREMENT_OUTCOMES).toHaveLength(3);
  });
});
