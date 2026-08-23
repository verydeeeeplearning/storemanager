import { describe, expect, it } from 'vitest';

import {
  RESOLUTION_CODES,
  acknowledgeBody,
  closureBody,
  incidentActionCopy,
  incidentActionOutcome,
  incidentStage,
  nextCheckAt,
  reopenBody,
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

describe('incidentActionOutcome', () => {
  it('바뀐 사고가 돌아와야 성공이다', () => {
    expect(incidentActionOutcome(200, { item: { incidentId: 'a' } })).toEqual({ kind: 'applied' });
    // 🔒 200 인데 item 이 없으면 화면을 새로 그릴 근거가 없다 — 성공으로 읽지 않는다.
    expect(incidentActionOutcome(200, { deduplicated: false })).toEqual({ kind: 'failed' });
  });

  it('🔴 409 는 실패가 아니라 상태 변화다', () => {
    expect(incidentActionOutcome(409, { code: 'manager_upstream_409' })).toEqual({
      kind: 'conflict',
    });
    // 같은 요청을 다시 보내면 같은 409 다 — "잠시 후 다시" 를 권하면 영원히 누른다.
    expect(incidentActionCopy({ kind: 'conflict' })).not.toContain('잠시 후');
    expect(incidentActionCopy({ kind: 'conflict' })).toContain('새로 고쳐');
  });

  it('🔴 기능 게이트는 기다려도 열리지 않는다', () => {
    expect(incidentActionOutcome(503, { featureFlag: 'incident_ops' })).toEqual({ kind: 'gated' });
    // 플래그 신호가 없는 503 은 일반 장애다 — 그때는 기다리면 열릴 수 있다.
    expect(incidentActionOutcome(503, { code: 'manager_upstream_503' })).toEqual({ kind: 'failed' });
    expect(incidentActionCopy({ kind: 'gated' })).toContain('기다린다고');
  });

  it('권한과 형식은 다른 실패다', () => {
    expect(incidentActionOutcome(403, null)).toEqual({ kind: 'denied' });
    expect(incidentActionOutcome(422, null)).toEqual({ kind: 'invalid' });
    expect(incidentActionOutcome(400, null)).toEqual({ kind: 'invalid' });
    expect(incidentActionOutcome(500, null)).toEqual({ kind: 'failed' });
  });

  it('성공에는 할 말이 없다', () => {
    expect(incidentActionCopy({ kind: 'applied' })).toBe('');
  });
});
