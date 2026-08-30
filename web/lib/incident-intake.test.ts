import { describe, expect, it } from 'vitest';

import {
  INCIDENT_TYPES,
  STAFF_REPORT_CHANNEL,
  incidentDraftIssues,
  intakeBody,
  intakeOutcome,
  isIncidentType,
  staffReportRef,
  summaryOutcome,
  summaryRejectionCopy,
  type IncidentDraft,
} from './incident-intake';

const OK: IncidentDraft = {
  incidentType: 'facility_issue_reported',
  summary: '3번 냉장고에서 물이 새서 바닥에 고였습니다.',
  currentDanger: false,
  majorOperationalImpact: false,
};

describe('F4 — 사고 종류 어휘', () => {
  it('🔒 정본은 백엔드 `IncidentType` 이다 — 지어내지 않는다', () => {
    // 처음에 `safety`·`equipment`·`food_safety`… 를 지어냈고 전부 없는 값이었다.
    expect(INCIDENT_TYPES.map((t) => t.value).sort()).toEqual([
      'agent_connector_failure',
      'critical_staff_absence',
      'facility_issue_reported',
      'payment_system_outage',
      'privacy_or_security',
      'safety_or_medical',
    ]);
  });

  it('모든 종류에 사람이 읽을 힌트가 있다', () => {
    for (const type of INCIDENT_TYPES) {
      expect(type.label.length, type.value).toBeGreaterThan(1);
      expect(type.hint.length, type.value).toBeGreaterThan(3);
    }
  });

  it('모르는 값은 거부한다', () => {
    expect(isIncidentType('safety')).toBe(false);
    expect(isIncidentType('safety_or_medical')).toBe(true);
  });
});

describe('F4 — 제출 가능 판정', () => {
  it('다 채우면 통과', () => {
    expect(incidentDraftIssues(OK)).toEqual([]);
  });

  it('🔴 `currentDanger` 를 묻지 않고 넘기지 않는다', () => {
    // `null`(안 물어봄)을 그대로 보내면 "위험하지 않다" 와 "모른다" 가 같아진다 —
    // 사고 분류에서 그 둘은 전혀 다르다.
    const issues = incidentDraftIssues({ ...OK, currentDanger: null });
    expect(issues.some((issue) => issue.includes('위험'))).toBe(true);
  });

  it('종류·설명이 없으면 막는다', () => {
    expect(incidentDraftIssues({ ...OK, incidentType: '' })[0]).toContain('종류');
    expect(incidentDraftIssues({ ...OK, summary: '   ' })[0]).toContain('적어');
  });

  it('🔒 길이는 **바이트**로 센다 — 저장소 CHECK 가 `octet_length` 다', () => {
    // 한글은 3바이트라 문자 수로 세면 DB 가 받는 것보다 3배를 허용하게 된다.
    const longKorean = '가'.repeat(700); // 2100 bytes
    expect(longKorean.length).toBeLessThan(2000);
    expect(incidentDraftIssues({ ...OK, summary: longKorean })[0]).toContain('깁니다');
  });
});

describe('F4 — 1단계: 요약 저장 결과', () => {
  it('201 + ref 면 저장이다', () => {
    expect(summaryOutcome(201, { id: 'x', ref: 'redacted:x' })).toEqual({
      kind: 'stored',
      ref: 'redacted:x',
    });
  });

  it('🔒 ref 가 없으면 성공으로 읽지 않는다 — 다음 호출에 실을 것이 없다', () => {
    expect(summaryOutcome(201, { id: 'x' }).kind).toBe('failed');
  });

  it('🔴 422 는 거부이고 **사유별로 다른 말**을 한다', () => {
    const rejected = summaryOutcome(422, {
      detail: { code: 'summary_rejected', reason: 'identity_data' },
    });
    expect(rejected).toEqual({ kind: 'rejected', reason: 'identity_data' });
    expect(summaryRejectionCopy('identity_data')).toContain('개인정보');
    expect(summaryRejectionCopy('unsafe_content')).toContain('비밀번호');
  });

  it('🔒 거부 사유 키는 백엔드 `RejectionCode` 값 그대로다', () => {
    // `contains_personal_identifier` 같은 그럴듯한 이름을 지어냈다가 전부 틀렸다.
    for (const code of ['empty', 'too_long', 'identity_data', 'unsafe_content']) {
      expect(summaryRejectionCopy(code), code).not.toContain('그대로 저장할 수 없습니다');
    }
    // 모르는 코드는 일반 문구로 떨어진다 — 빈 문구를 내지 않는다.
    expect(summaryRejectionCopy('nope').length).toBeGreaterThan(10);
  });

  it('기능 게이트는 장애와 다르다', () => {
    expect(summaryOutcome(503, { featureFlag: 'F09_INCIDENTS' }).kind).toBe('gated');
    expect(summaryOutcome(503, {}).kind).toBe('failed');
  });
});

describe('F4 — 2단계: 접수 결과', () => {
  it('응답 정본은 `{ item, deduplicated }` 다', () => {
    expect(intakeOutcome(201, { item: { id: 'inc-1' }, deduplicated: false })).toEqual({
      kind: 'filed',
      id: 'inc-1',
      deduplicated: false,
    });
  });

  it('🔒 중복 접수는 실패가 아니다', () => {
    // 같은 사고를 두 사람이 신고하는 것은 정상이다. 오류로 그리면 두 번째 신고자는
    // 자기 신고가 사라진 줄 안다.
    const outcome = intakeOutcome(201, { item: { id: 'inc-1' }, deduplicated: true });
    expect(outcome.kind).toBe('filed');
    expect(outcome.kind === 'filed' && outcome.deduplicated).toBe(true);
  });

  it('403·503·422 를 구분한다', () => {
    expect(intakeOutcome(403, {}).kind).toBe('denied');
    expect(intakeOutcome(503, { featureFlag: 'F09_INCIDENTS' }).kind).toBe('gated');
    expect(intakeOutcome(422, {}).kind).toBe('invalid');
    expect(intakeOutcome(500, {}).kind).toBe('failed');
  });
});

describe('F4 — 접수 본문', () => {
  const NOW = new Date('2026-08-17T12:00:00.000Z');

  it('참조와 매장을 그대로 싣는다', () => {
    const body = intakeBody(OK, {
      storeId: '33333333-3333-4333-8333-333333333333',
      summaryRef: 'redacted:abc',
      now: NOW,
    });
    expect(body.redactedSummaryRef).toBe('redacted:abc');
    expect(body.storeId).toBe('33333333-3333-4333-8333-333333333333');
    expect(body.incidentType).toBe('facility_issue_reported');
    expect(body.sourceRef).toBe('staff_report:web/abc');
  });

  describe('🔴 `sourceRef` 는 매장당 하나가 아니다 (실측 2026-08-30, e2e:live)', () => {
    // 저장소는 `UNIQUE (tenant_id, store_id, source_ref)` 이고 `create()` 가 그 값을
    // 재시도 키로 읽는다. 상수였을 때 **매장당 직원 접수가 평생 1건**이었고, 두 번째는
    // 409 → `intakeOutcome` 의 `failed` 로 접혀 화면이 이유 없이 폼에 머물렀다.

    it('접수마다 다르다 — 그래야 두 번째 사고가 접수된다', () => {
      const first = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:aaa', now: NOW });
      const second = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:bbb', now: NOW });
      expect(first.sourceRef).not.toBe(second.sourceRef);
    });

    it('🔒 같은 접수를 재시도하면 같다 — 난수였다면 사고가 둘이 된다', () => {
      const once = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:aaa', now: NOW });
      const retry = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:aaa', now: NOW });
      expect(retry.sourceRef).toBe(once.sourceRef);
    });

    it('경로를 여전히 말한다 — 조사에서 "앱에서 직원이 냈다" 를 가른다', () => {
      const body = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:aaa', now: NOW });
      expect(String(body.sourceRef).startsWith(`${STAFF_REPORT_CHANNEL}/`)).toBe(true);
    });

    it('🔒 저장소 CHECK 의 형식을 만족한다 — 어기면 INSERT 가 죽는다', () => {
      // `^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$` (migration 0058)
      const pattern = /^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$/;
      for (const ref of ['redacted:abc', 'redacted:9f9a38b1-e415-4f71-8687-5ae8015bfa5f']) {
        const body = intakeBody(OK, { storeId: 's', summaryRef: ref, now: NOW });
        expect(String(body.sourceRef)).toMatch(pattern);
        expect(String(body.sourceRef).length).toBeGreaterThanOrEqual(4);
        expect(String(body.sourceRef).length).toBeLessThanOrEqual(513);
      }
    });

    it('🔒 양성 대조 — 그 패턴은 실제로 거를 줄 안다', () => {
      // 대조가 없으면 위 검사는 정규식이 망가져도 통과한다.
      const pattern = /^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]+$/;
      expect('Staff_report:web/a').not.toMatch(pattern);
      expect('staff_report:').not.toMatch(pattern);
      expect('staff report:web/a').not.toMatch(pattern);
    });

    it('접두사가 없는 참조도 그대로 이어 붙인다 — 형식은 유지된다', () => {
      expect(staffReportRef('abc')).toBe('staff_report:web/abc');
    });
  });

  it('🔴 `nextCheckAt` 이 `startedAt` 과 같지 않다', () => {
    // 같으면 접수 즉시 기한이 지난 사고가 되어 점주 화면에서 빨갛게 뜬다.
    const body = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:a', now: NOW });
    expect(body.nextCheckAt).not.toBe(body.startedAt);
    expect(Date.parse(body.nextCheckAt as string)).toBeGreaterThan(
      Date.parse(body.startedAt as string),
    );
  });

  it('위험하면 더 빨리 다시 본다', () => {
    const urgent = intakeBody({ ...OK, currentDanger: true }, {
      storeId: 's',
      summaryRef: 'redacted:a',
      now: NOW,
    });
    const calm = intakeBody(OK, { storeId: 's', summaryRef: 'redacted:a', now: NOW });
    expect(Date.parse(urgent.nextCheckAt as string)).toBeLessThan(
      Date.parse(calm.nextCheckAt as string),
    );
  });

  it('🔒 `currentDanger: null` 은 `false` 로 나간다 — 폼이 이미 막았다', () => {
    const body = intakeBody({ ...OK, currentDanger: null }, {
      storeId: 's',
      summaryRef: 'redacted:a',
      now: NOW,
    });
    expect(body.currentDanger).toBe(false);
  });
});
