import { describe, expect, it } from 'vitest';

import {
  INCIDENT_FACT_STATUS_LABEL,
  INCIDENT_MANAGE_ROLES,
  RESOLUTION_CODES,
  acknowledgeBody,
  canManageIncident,
  closureBody,
  factBody,
  factSourceRef,
  incidentSideActions,
  incidentStage,
  nextCheckAt,
  reopenBody,
  takeoverBody,
} from './incident-closure';
import { featureMutation } from './manager-bff';

/**
 * 사고 종결 판정 (PLAN_54 C7 Phase 3).
 *
 * 🔴 여기서 가장 중요한 것은 **만드는 본문이 BFF 검증을 통과하는가** 다. 이 레포는
 *    생산자와 소비자를 따로 테스트해 이음매만 무검증으로 남긴 적이 있다 — C6 Phase 7
 *    에서 `input_watermark` 하나 때문에 근무표 초안이 라이브에서 전부 거절됐다.
 */

const NOW = new Date('2026-08-23T01:00:00Z');
const REF = 'redacted:8f2c1a90-0000-4000-8000-000000000001';

describe('incidentStage — 상태기계가 허락하는 걸음 하나', () => {
  it('접수된 사고는 먼저 확인해야 한다', () => {
    expect(incidentStage('reported')).toEqual({ kind: 'acknowledge' });
  });

  it('사람이 맡은 사고는 종결할 수 있다', () => {
    for (const state of ['acknowledged', 'active', 'needs_takeover', 'reopened']) {
      expect(incidentStage(state).kind).toBe('close');
    }
  });

  it('종결된 사고는 다시 열 수 있다', () => {
    expect(incidentStage('resolved')).toEqual({ kind: 'reopen' });
  });

  it('🔒 모르는 상태에서는 아무 조치도 열지 않는다 — 눌러 봐야 422 다', () => {
    const stage = incidentStage('mitigating');
    expect(stage.kind).toBe('none');
    expect(incidentStage(undefined).kind).toBe('none');
  });
});

describe('종결 사유', () => {
  it('네 가지이고 전부 설명이 붙는다', () => {
    // 정본은 `IncidentResolutionCode` 4종 — 개수는 파이썬 센서가 따로 고정한다.
    expect(RESOLUTION_CODES).toHaveLength(4);
    expect(RESOLUTION_CODES.every((code) => code.hint.length > 0)).toBe(true);
  });
});

describe('본문이 BFF 검증을 통과한다', () => {
  it('🔴 확인 본문 — expectedVersion·occurredAt·nextCheckAt', () => {
    const body = acknowledgeBody({ version: 3, now: NOW });
    expect(featureMutation('incident-acknowledge', body)).not.toBeNull();
    expect(body.expectedVersion).toBe(3);
  });

  it('🔴 종결 본문 — 근거와 잔여 위험을 각각 싣는다', () => {
    const body = closureBody({
      version: 4,
      resolutionCode: 'contained',
      now: NOW,
      evidenceRef: REF,
      residualRiskRef: 'redacted:8f2c1a90-0000-4000-8000-000000000002',
    });
    expect(featureMutation('incident-closure', body)).not.toBeNull();
    // 🔒 두 필드가 같은 참조를 가리키면 둘 중 하나가 거짓이 된다.
    expect(body.evidenceRefs).toEqual([REF]);
    expect(body.residualRiskRef).not.toBe(REF);
  });

  it('🔴 재개 본문 — evidenceRef 하나', () => {
    const body = reopenBody({ version: 5, now: NOW, evidenceRef: REF });
    expect(featureMutation('incident-reopen', body)).not.toBeNull();
  });

  it('🔒 양성 대조 — 검증기는 아무 본문이나 받지 않는다', () => {
    expect(featureMutation('incident-closure', { expectedVersion: 1 })).toBeNull();
    // 계약에 없는 종결 사유는 거절된다.
    expect(
      featureMutation('incident-closure', {
        ...closureBody({
          version: 1,
          resolutionCode: 'fixed',
          now: NOW,
          evidenceRef: REF,
          residualRiskRef: REF,
        }),
      }),
    ).toBeNull();
  });
});

describe('nextCheckAt', () => {
  it('지금부터 앞으로 잡는다 — 과거로 잡으면 이미 지난 약속이 된다', () => {
    expect(new Date(nextCheckAt(NOW, 4)).getTime()).toBeGreaterThan(NOW.getTime());
  });
});

/**
 * ⚠️ **결과 판정·문구 테스트는 여기 없다** (2026-08-23, PLAN_54 x1). 그 규칙은
 *    `write-action.test.ts` 가 **주어 등록부 전체를 돌며** 확인한다 — 예전에는 파일마다
 *    자기 함수만 봤고, 그래서 나중에 생긴 문장 4벌은 아무도 확인하지 않았다. 함수 자체도
 *    없앴다(잘못된 문은 표시하지 않고 **없앤다**).
 */

/**
 * 점주 화면의 사실 추가·인수 (P71-F017 후보 2).
 *
 * 🔴 여기서 가장 중요한 것도 **만드는 본문이 BFF 검증을 통과하는가** 다. 두 경로는
 *    BFF 허용목록과 `featureMutation` 검증이 이미 있었지만 본문을 만드는 코드가 없었다.
 */
describe('canManageIncident — 백엔드 쓰기 권한과 같은 판정', () => {
  it('점주 계열 셋만 쓸 수 있다', () => {
    expect([...INCIDENT_MANAGE_ROLES].sort()).toEqual(['hq_admin', 'owner', 'store_manager']);
    for (const role of ['owner', 'hq_admin', 'store_manager']) {
      expect(canManageIncident(role)).toBe(true);
    }
  });

  it('🔒 직원·감사·모르는 역할·신원 없음에는 쓰기 버튼을 열지 않는다', () => {
    for (const role of ['staff', 'auditor', 'intern', '', null, undefined]) {
      expect(canManageIncident(role)).toBe(false);
    }
  });
});

describe('incidentSideActions — 상태기계가 허락하는 곁가지 조치', () => {
  it('사실은 종결 전 어느 상태에서나 더할 수 있다', () => {
    for (const state of ['reported', 'acknowledged', 'active', 'needs_takeover', 'reopened']) {
      expect(incidentSideActions(state).fact).toBe(true);
    }
  });

  it('인수는 이미 담당이 있는 상태에서만 연다 — 접수 직후에는 확인이 그 일이다', () => {
    for (const state of ['acknowledged', 'active', 'needs_takeover', 'reopened']) {
      expect(incidentSideActions(state).takeOver).toBe(true);
    }
    expect(incidentSideActions('reported').takeOver).toBe(false);
  });

  it('🔒 종결된 사고와 모르는 상태에는 아무것도 열지 않는다 — 눌러 봐야 422 다', () => {
    for (const state of ['resolved', 'mitigating', undefined, null, 3]) {
      expect(incidentSideActions(state)).toEqual({ fact: false, takeOver: false });
    }
  });
});

describe('사실 추가·인수 본문이 BFF 검증을 통과한다', () => {
  it('🔴 사실 본문 — 상태마다 확신도가 정해지고 참조는 같은 기록을 가리킨다', () => {
    for (const status of Object.keys(INCIDENT_FACT_STATUS_LABEL)) {
      const body = factBody({ version: 3, now: NOW, valueRef: REF, status });
      expect(featureMutation('incident-fact', body)).not.toBeNull();
      expect(body.expectedVersion).toBe(3);
      expect(body.status).toBe(status);
      expect(body.valueRef).toBe(REF);
      expect(body.sourceRef).toBe(factSourceRef(REF));
      expect(body.observedAt).toBe(NOW.toISOString());
    }
    expect(factBody({ version: 1, now: NOW, valueRef: REF, status: 'known' }).confidence).toBe(1);
    expect(factBody({ version: 1, now: NOW, valueRef: REF, status: 'unknown' }).confidence).toBe(0);
  });

  it('🔒 출처 참조는 요약 참조에서 파생한다 — 같은 입력의 재시도가 같은 값을 만든다', () => {
    expect(factSourceRef(REF)).toBe(factSourceRef(REF));
    expect(factSourceRef(REF)).toMatch(/^manager_report:/);
    expect(factSourceRef('redacted:a')).not.toBe(factSourceRef('redacted:b'));
  });

  it('🔴 인수 본문 — 사유 참조와 다음 확인 시각을 싣는다', () => {
    const body = takeoverBody({ version: 6, now: NOW, reasonRef: REF });
    expect(featureMutation('incident-takeover', body)).not.toBeNull();
    expect(body.expectedVersion).toBe(6);
    expect(body.reasonRef).toBe(REF);
    expect(new Date(String(body.nextCheckAt)).getTime()).toBeGreaterThan(NOW.getTime());
  });

  it('🔒 양성 대조 — 모르는 사실 상태나 사유 없는 인수는 검증기가 거절한다', () => {
    expect(featureMutation('incident-fact', { ...factBody({ version: 1, now: NOW, valueRef: REF, status: 'known' }), status: 'confirmed' })).toBeNull();
    expect(featureMutation('incident-takeover', { expectedVersion: 1 })).toBeNull();
  });
});

describe('사실 상태 라벨', () => {
  it('네 상태 모두 한글 설명이 있다', () => {
    expect(Object.keys(INCIDENT_FACT_STATUS_LABEL).sort()).toEqual(['disputed', 'known', 'reported', 'unknown']);
    expect(Object.values(INCIDENT_FACT_STATUS_LABEL).every((label) => /[가-힣]/.test(label))).toBe(true);
  });
});
