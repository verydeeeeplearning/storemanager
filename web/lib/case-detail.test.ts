import { describe, expect, it } from 'vitest';

import { moment, parseCustomerCaseDetail, parseIncidentDetail } from './case-detail';

/**
 * 사고·문의 상세 판정 (PLAN_54 C7 Phase 2).
 *
 * 🔴 여기서 지키는 것은 **모르는 모양을 기본값으로 접지 않는 것**이다. 상세에서 빈 값을
 *    "아무 일 없음" 으로 그리면 사고 화면에서 가장 비싼 거짓말이 된다.
 */

const INCIDENT = {
  incidentId: 'inc-1',
  incidentType: 'safety_or_medical',
  severity: 'S1',
  state: 'acknowledged',
  ownerRef: null,
  startedAt: '2026-08-22T01:00:00Z',
  nextCheckAt: '2026-08-22T02:00:00Z',
  resolvedAt: null,
  humanFirstRequired: true,
  humanFirstCta: '즉시 119에 연락하세요',
  runbookStatus: 'blocked_unreviewed',
  facts: [{ factRef: 'f1' }, { factRef: 'f2' }],
  timeline: [{ eventType: 'runbook_step_attested', occurredAt: '2026-08-22T01:05:00Z' }],
  limitations: ['no_physical_device_control'],
};

const CASE = {
  caseId: 'case-1',
  caseType: 'inquiry',
  state: 'draft_ready',
  sensitivity: 'sensitive',
  openedAt: '2026-08-22T01:00:00Z',
  slaDueAt: '2026-08-23T01:00:00Z',
  updatedAt: '2026-08-22T03:00:00Z',
  interactionCount: 3,
  draftCount: 1,
  connectorState: 'not_configured',
};

describe('moment', () => {
  it('서울 기준으로 그린다 — 보는 사람의 시간대를 따르지 않는다', () => {
    // 🔒 UTC 01:00 은 서울 10:00 이다. 브라우저 기본 시간대로 그리면 이 값이 사람마다 다르다.
    expect(moment('2026-08-22T01:00:00Z')).toContain('10:00');
  });

  it('읽을 수 없으면 null 이다', () => {
    expect(moment('어제')).toBeNull();
    expect(moment(null)).toBeNull();
    expect(moment('')).toBeNull();
  });
});

describe('parseIncidentDetail', () => {
  it('사실과 기록을 우리말로 옮긴다', () => {
    const detail = parseIncidentDetail(INCIDENT);
    expect(detail).not.toBeNull();
    expect(detail?.id).toBe('inc-1');
    expect(detail?.kind).toBe('안전·의료');
    const labels = detail?.facts.map((item) => item.label) ?? [];
    expect(labels).toContain('심각도');
    expect(detail?.facts.find((item) => item.label === '심각도')?.value).toContain('급함');
    expect(detail?.timeline).toHaveLength(1);
    // 🔴 사건 종류가 상태 표에 없는 값이다 — 상태 표로 번역하면 여기가 영문으로 샌다.
    expect(detail?.timeline[0]?.value).toBe('대응 절차 한 단계를 사람이 기록함');
  });

  it('🔴 사람이 먼저 해야 하는 사고는 그 사실을 싣는다', () => {
    const detail = parseIncidentDetail(INCIDENT);
    expect(detail?.facts.find((item) => item.label === '사람이 먼저')?.value).toBe(
      '즉시 119에 연락하세요',
    );
  });

  it('🔴 그렇지 않은 사고에는 그 줄이 없다 — 있으면 경고가 값을 잃는다', () => {
    const detail = parseIncidentDetail({ ...INCIDENT, humanFirstRequired: false });
    expect(detail?.facts.some((item) => item.label === '사람이 먼저')).toBe(false);
  });

  it('🔴 백엔드가 실어 보낸 한계를 읽어 우리말로 옮긴다', () => {
    const detail = parseIncidentDetail(INCIDENT);
    expect(detail?.limits[0]).toBe('장비를 끄거나 조작하지 않습니다');
    // 화면 자신의 한계도 함께 남는다 — 백엔드 목록이 비어도 사라지면 안 된다.
    expect(parseIncidentDetail({ ...INCIDENT, limitations: [] })?.limits.length).toBeGreaterThan(0);
  });

  it('🔒 모르는 모양은 null 이다 — 기본값으로 접지 않는다', () => {
    expect(parseIncidentDetail(null)).toBeNull();
    expect(parseIncidentDetail([INCIDENT])).toBeNull();
    expect(parseIncidentDetail({ ...INCIDENT, state: undefined })).toBeNull();
    expect(parseIncidentDetail({ ...INCIDENT, incidentId: '' })).toBeNull();
  });

  it('🔒 계약에 없는 코드는 원문으로 남긴다 — 지어내지 않는다', () => {
    const detail = parseIncidentDetail({ ...INCIDENT, severity: 'S9' });
    expect(detail?.facts.find((item) => item.label === '심각도')?.value).toBe('S9');
  });
});

describe('parseCustomerCaseDetail', () => {
  it('접수 사실을 우리말로 옮긴다', () => {
    const detail = parseCustomerCaseDetail(CASE);
    expect(detail?.id).toBe('case-1');
    expect(detail?.kind).toBe('고객 문의');
    expect(detail?.facts.find((item) => item.label === '민감도')?.value).toContain('민감');
    expect(detail?.facts.find((item) => item.label === '주고받은 기록')?.value).toBe('3건');
  });

  it('🔴 커넥터가 없으면 사람이 직접 게시해야 한다고 말한다', () => {
    expect(parseCustomerCaseDetail(CASE)?.facts.find((item) => item.label === '게시 연결')?.value).toContain(
      '사람이 직접',
    );
    expect(
      parseCustomerCaseDetail({ ...CASE, connectorState: 'configured' })?.facts.find(
        (item) => item.label === '게시 연결',
      )?.value,
    ).toBe('연결됨');
  });

  it('🔒 모르는 모양은 null 이다', () => {
    expect(parseCustomerCaseDetail(null)).toBeNull();
    expect(parseCustomerCaseDetail({ ...CASE, caseId: undefined })).toBeNull();
  });

  it('🔒 한계 목록이 비지 않는다 — 비면 이 화면은 자기가 뭘 안 하는지 말하지 않는다', () => {
    expect(parseCustomerCaseDetail(CASE)?.limits.length).toBeGreaterThan(0);
  });
});
