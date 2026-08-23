import { describe, expect, it } from 'vitest';

import {
  RESOLUTION_CODES,
  acknowledgeBody,
  closureBody,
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

/**
 * ⚠️ **결과 판정·문구 테스트는 여기 없다** (2026-08-23, PLAN_54 x1). 그 규칙은
 *    `write-action.test.ts` 가 **주어 등록부 전체를 돌며** 확인한다 — 예전에는 파일마다
 *    자기 함수만 봤고, 그래서 나중에 생긴 문장 4벌은 아무도 확인하지 않았다. 함수 자체도
 *    없앴다(잘못된 문은 표시하지 않고 **없앤다**).
 */
