/**
 * 화면이 만든 본문이 **BFF 검사를 통과하는가** (PLAN_54 C6 Phase 7 · x1 Phase 6 확장).
 *
 * ## 🔴 왜 이 파일이 생겼나 (실측 2026-08-23)
 *
 * C6 Phase 4 가 만든 "초안 만들기" 버튼은 **한 번도 성공한 적이 없었다.**
 * `featureMutation('schedule-draft')` 가 `input_watermark` 를 **필수**로 요구했는데
 * `draftBody()` 는 그것을 만들지 않았다. 화면에는 *"보내지 못했습니다. 입력을 확인한 뒤
 * 다시 시도해 주세요."* 만 떴고, 그 문구는 **사용자 입력을 의심하게** 만든다 — 원인은
 * 입력이 아니라 두 계약이 어긋난 것이었다.
 *
 * 그런데 양쪽 테스트는 **둘 다 초록이었다**:
 *
 *   · `schedule-authoring.test.ts` — `draftBody()` 가 옳은 모양을 만드는지 본다
 *   · `manager-bff.test.ts`        — 검사기가 옳은 모양을 받는지 본다
 *
 * 각자 자기 쪽 *"옳은 모양"* 을 들고 있었고, **그 둘이 같은 모양인지는 아무도 묻지
 * 않았다.** 이 레포가 반복해 겪은 *"이음매만 무검증"* 의 F03 판이다.
 *
 * ## 이 파일이 하는 일
 *
 * 생산자(화면의 본문 빌더)와 소비자(BFF 검사기)를 **한 단언 안에서** 만나게 한다.
 * 어느 한쪽만 바뀌어도 여기서 빨개진다 — 그리고 그 빨강은 브라우저를 켜지 않고 나온다.
 *
 * 🔒 상류(FastAPI) 계약까지 보장하지는 못한다. 그 층은 라이브 스위트
 *    (`e2e/live/tests/08-schedule-and-payroll.spec.ts`)가 실 Postgres 까지 걸어서 본다.
 *
 * ## x1 Phase 6 — 여섯에서 스물여섯으로
 *
 * 🔴 이 파일은 오래 **6쌍**만 덮었다. `featureMutation` 의 kind 는 **64종**이고, 그중
 *    화면이 실제로 본문을 만드는 것이 26종이다. 나머지 20쌍은 *"각자 자기 쪽 옳은 모양을
 *    들고 있고 그 둘이 같은지는 아무도 묻지 않은"* 상태 그대로였다 — C6 Phase 7 이 실제로
 *    끊긴 것을 하나 찾아낸 바로 그 상태다.
 *
 * ⚠️ **CAS·멱등 필드 이름이 네 갈래로 갈려 있다** — 검사기 소스에 `expectedVersion` 24 ·
 *    `expected_version` 12 · `idempotencyKey` 12 · `idempotency_key` 15. 상류가
 *    `populate_by_name=True` 라 백엔드는 둘 다 받지만, **BFF 검사기는 한쪽만 받는다.**
 *    그래서 손으로 적으면 반드시 틀리고, 틀린 결과는 화면에서 *"입력한 내용을 다시 확인해
 *    주세요"* 한 줄이 된다 — 원인이 입력이 아닌데 사용자를 의심하게 만드는 문구다.
 */
import { describe, expect, it } from 'vitest';

import { availabilityBody } from './availability-draft';
import { campaignDraftPayload, planPayload, segmentPayload } from './campaign-plan';
import {
  FACT_REQUEST_TARGETS,
  factRequestBody,
  factResponseBody,
  intakeBody,
} from './customer-intake';
import {
  CUSTOMER_RESOLUTION_CODES,
  MANUAL_RESPONSE_KINDS,
  attestationBody as customerAttestationBody,
  draftBody as customerDraftBody,
  resolveBody,
} from './customer-reply';
import {
  createBody as dossierCreateBody,
  reviewBody,
  submissionBody,
  supplementBody,
  versionBody as dossierVersionBody,
  type DossierActionContext,
  type DossierStartContext,
} from './dossier-actions';
import {
  RESOLUTION_CODES,
  acknowledgeBody,
  closureBody,
  reopenBody,
} from './incident-closure';
import { confirmBody as requirementConfirmBody } from './grant-requirement-confirmation';
import { emptyPolicy, policyBody, snapshotBody } from './inventory-entry';
import { featureMutation } from './manager-bff';
import {
  ARRIVAL_EVENT_TYPES,
  EXPORT_FORMATS,
  arrivalBody,
  attestationBody as orderAttestationBody,
  exportBody,
  recommendationBody,
  versionBody as orderVersionBody,
  type OrderProposalContext,
} from './order-actions';
import { approvalRequestBody } from './schedule-approval';
import { decisionBody } from './standards';
import { cycleBody, draftBody, SCHEDULE_RULESET_VERSION } from './schedule-authoring';

const STORE = '22222222-2222-4222-8222-222222222222';
const STAFF = '00000000-0000-4000-8000-0000000000b1';

describe('화면이 만든 본문 → BFF 검사기', () => {
  it('근무 주기', () => {
    const body = cycleBody({ storeId: STORE, weekStart: '2026-08-24', idempotencyKey: 'cycle-key-1' });
    expect(body, '빌더가 본문을 만들지 못했다').not.toBeNull();
    expect(featureMutation('schedule-cycle', body), 'BFF 가 주기 본문을 거부한다').not.toBeNull();
  });

  it('🔴 근무표 초안 — 이 자리가 실제로 끊겨 있었다', () => {
    const body = draftBody({
      rows: [
        {
          key: 'assign-1-b5358e4c-6781-456f-9edd-873d898ebbfe',
          staffId: STAFF,
          date: '2026-08-19',
          from: '09:00',
          to: '18:00',
          breakMinutes: '60',
        },
      ],
      expectedVersion: 0,
      idempotencyKey: 'draft-key-1',
    });
    expect(body, '빌더가 본문을 만들지 못했다').not.toBeNull();
    expect(body?.ruleset_version).toBe(SCHEDULE_RULESET_VERSION);
    expect(
      featureMutation('schedule-draft', body),
      'BFF 가 초안 본문을 거부한다 — 버튼은 있는데 눌러도 아무 일도 일어나지 않는다',
    ).not.toBeNull();
  });

  it('직원 근무 가능 입력', () => {
    const body = availabilityBody({
      days: [{ date: '2026-08-19', choice: 'available', from: '00:00', to: '23:59' }],
      expectedVersion: 0,
      idempotencyKey: 'availability-key-1',
    });
    expect(body, '빌더가 본문을 만들지 못했다').not.toBeNull();
    expect(featureMutation('schedule-availability', body), 'BFF 가 제출을 거부한다').not.toBeNull();
  });

  it('확정 승인 요청', () => {
    const body = approvalRequestBody({
      now: new Date('2026-08-19T00:00:00Z'),
      idempotencyKey: 'f03:approval-request:draft-1',
    });
    expect(
      featureMutation('schedule-approval-request', body),
      'BFF 가 확정 요청 본문을 거부한다',
    ).not.toBeNull();
  });

  /** PLAN_54 C8 Phase 4 — 재고·발주 규칙 입력. 화면이 만든 본문이 문을 통과하는가. */
  it('재고 스냅샷', () => {
    const body = snapshotBody({
      storeId: STORE,
      observedAt: '2026-08-23T11:00:00+09:00',
      lines: [
        { sku: '원두-1kg', quantity: '4', unit: 'kg', dailyUsageUnits: '0.5', unitCostKrw: '1,000' },
      ],
      idempotencyKey: 'inventory-count-abc12345',
    });
    expect(featureMutation('inventory-snapshot', body), 'BFF 가 재고 본문을 거부한다').not.toBeNull();
  });

  it('🔴 발주 규칙 — 첫 등록(버전 0)이 문을 통과한다', () => {
    // 여기서 막히면 **아무도 첫 규칙을 만들 수 없고**, 화면에는 "입력을 확인해
    // 주세요" 한 줄만 뜬다. 공용 `expectedVersion`(=integer(1))을 쓰면 정확히 그 상태다.
    const body = policyBody(
      { ...emptyPolicy('원두-1kg', 'kg'), supplierId: '동네 유통' },
      STORE,
      'inventory-policy-abc12345',
    );
    expect(body.expectedVersion).toBe(0);
    expect(featureMutation('inventory-policy', body), 'BFF 가 규칙 본문을 거부한다').not.toBeNull();
  });

  it('기준 확인 — ✓/✗/철회가 같은 본문을 쓴다', () => {
    // 🔒 셋이 같은 모양이라 `kind` 가 하나다. 그러니 한 번 통과하면 세 경로가 함께
    //    통과하고, 한 번 어긋나면 세 경로가 함께 막힌다 — 반쪽이 없다.
    const body = decisionBody({
      storeId: STORE,
      target: {
        templateId: '33333333-3333-4333-8333-333333333333',
        templateVersion: 1,
        itemId: 'close_lock',
      },
    });
    expect(body, '빌더가 본문을 만들지 못했다').not.toBeNull();
    expect(featureMutation('standard-decision', body), 'BFF 가 결정 본문을 거부한다').not.toBeNull();
  });

  it('🔒 양성 대조 — 검사기는 아무거나 받지 않는다', () => {
    // 이것이 없으면 위 단언들은 "검사기가 전부 통과시킨다" 로도 초록이다.
    expect(featureMutation('schedule-draft', { expected_version: 0 })).toBeNull();
    expect(featureMutation('schedule-cycle', { store_id: 'not-a-uuid' })).toBeNull();
    expect(featureMutation('inventory-policy', { storeId: STORE })).toBeNull();
    expect(featureMutation('inventory-snapshot', { storeId: STORE })).toBeNull();
    expect(featureMutation('standard-decision', { storeId: STORE })).toBeNull();
  });
});


// ── x1 Phase 6 — 나머지 스무 쌍 ────────────────────────────────────────────────

const CASE = 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
const NOW = new Date('2026-08-23T11:00:00+09:00');

/** 🔒 판 번호가 있어야 어떤 쓰기도 성립한다 — 없으면 화면이 문을 열지 않는다. */
const ORDER: OrderProposalContext = {
  proposalVersion: 2,
  lines: [{ sku: '원두-1kg', unit: 'kg', quantity: 40, unitCostKrw: 1000 }],
  exported: false,
  attested: false,
  arrived: false,
};

const DOSSIER: DossierActionContext = {
  caseId: CASE,
  version: 3,
  actions: ['review', 'cancel'],
  unselectedDocuments: [],
};

const OPPORTUNITY: DossierStartContext = {
  opportunityId: 'bizinfo:PBLN_000000000012345',
  sourceVersion: 'a'.repeat(64),
  deadline: '2099-12-31T23:59:59+09:00',
  preparationAllowed: true,
};

function passes(kind: Parameters<typeof featureMutation>[0], body: unknown, what: string) {
  expect(body, `${what}: 빌더가 본문을 만들지 못했다`).toBeTruthy();
  expect(
    featureMutation(kind, body),
    `${what}: BFF 검사기가 거부한다 — 버튼은 있는데 눌러도 "입력을 확인해 주세요" 만 뜬다`,
  ).not.toBeNull();
}

describe('손님 접점 — 문의·응대', () => {
  it('문의 손 등록', () => {
    passes(
      'customer-intake',
      intakeBody({
        storeId: STORE,
        caseType: 'inquiry',
        channelRef: 'phone:02-000-0000',
        sourceRef: 'manual:abc12345',
        redactedBodyRef: 'redacted:note-1',
        sensitivity: 'normal',
        slaHours: 24,
        now: NOW,
      }),
      '문의 등록',
    );
  });

  it('사실 확인 요청·답변', () => {
    passes(
      'customer-fact-request',
      factRequestBody({
        version: 2,
        requestedFrom: 'staff',
        questionBundleRef: 'redacted:note-1',
        now: NOW,
      }),
      '사실 확인 요청',
    );
    passes(
      'customer-fact-response',
      factResponseBody({
        version: 3,
        factRequestRef: 'fact-request:b',
        redactedValueRef: 'redacted:note-1',
        redactedEvidenceRef: 'redacted:note-2',
        idempotencyKey: 'fact-response-abc12345',
        now: NOW,
      }),
      '사실 확인 답변',
    );
  });

  it('답변 초안 · 게시 진술 · 종결', () => {
    passes(
      'customer-draft',
      customerDraftBody({
        version: 4,
        channel: 'kakao',
        bodyRef: 'redacted:note-3',
        bodySha256: 'a'.repeat(64),
        now: NOW,
      }),
      '답변 초안',
    );
    passes(
      'customer-manual-attestation',
      customerAttestationBody({
        version: 5,
        draft: { version: 1, channel: 'kakao' },
        externalReference: 'kakao:msg-1',
        action: 'publish',
        now: NOW,
      }),
      '게시 진술',
    );
    passes(
      'customer-resolve',
      resolveBody({
        version: 6,
        code: 'answered',
        humanAttestationRef: 'redacted:note-4',
        now: NOW,
      }),
      '문의 종결',
    );
  });
});

describe('사고 — 확인·종결·재개', () => {
  it('확인하고 맡기', () => {
    passes('incident-acknowledge', acknowledgeBody({ version: 2, now: NOW }), '사고 확인');
  });

  it('종결 진술', () => {
    passes(
      'incident-closure',
      closureBody({
        version: 3,
        resolutionCode: 'restored',
        now: NOW,
        evidenceRef: 'redacted:note-1',
        residualRiskRef: 'redacted:note-2',
      }),
      '사고 종결',
    );
  });

  it('다시 열기', () => {
    passes(
      'incident-reopen',
      reopenBody({ version: 4, now: NOW, evidenceRef: 'redacted:note-1' }),
      '사고 재개',
    );
  });
});

describe('발주안 — 네 문', () => {
  it('수량 수정 · 발주서 · 주문 기록 · 도착', () => {
    passes(
      'order-version',
      orderVersionBody(ORDER, { '원두-1kg': '50' }, 'order-version-abc12345'),
      '수량 수정',
    );
    passes('order-export', exportBody(ORDER, 'csv', 'order-export-abc12345'), '발주서 만들기');
    passes(
      'order-manual-attestation',
      orderAttestationBody(
        ORDER,
        {
          reference: 'PO-2026-0823',
          orderedAt: '2026-08-23T10:00',
          expectedArrival: '2026-08-25T10:00',
        },
        'order-attest-abc12345',
      ),
      '주문했다고 적기',
    );
    passes(
      'order-arrival',
      arrivalBody(
        ORDER,
        {
          eventType: 'received',
          arrivedAt: '2026-08-25T10:00',
          received: { '원두-1kg': '40' },
          evidenceRef: 'redacted:note-1',
        },
        'order-arrival-abc12345',
      ),
      '받았다고 적기',
    );
  });

  it('발주안 만들기', () => {
    passes(
      'order-recommendation',
      recommendationBody(
        {
          storeId: STORE,
          sku: '원두-1kg',
          name: '원두-1kg',
          onHandUnits: '4',
          dailyUsageUnits: '0.5',
          unitCostKrw: '1000',
          leadTimeDays: 2,
          targetCoverDays: 3,
          asOf: '2026-08-23',
        },
        'order-recommendation-abc12345',
      ),
      '발주안 만들기',
    );
  });
});

describe('지원사업 준비실 — 생성과 네 조치', () => {
  it('준비 시작', () => {
    passes(
      'dossier-create',
      dossierCreateBody(
        OPPORTUNITY,
        {
          storeId: STORE,
          consentId: 'dddddddd-dddd-4ddd-8ddd-dddddddddddd',
          idempotencyKey: 'dossier-abc12345',
        },
        NOW,
      ),
      '준비 시작',
    );
  });

  it('요건 확인 (P71-F030 후보 3)', () => {
    passes(
      'grant-requirement-confirmation',
      requirementConfirmBody(
        {
          opportunityId: OPPORTUNITY.opportunityId,
          sourceVersion: OPPORTUNITY.sourceVersion,
          revision: 1,
          canConfirm: true,
          current: null,
        },
        { storeId: STORE, outcome: 'met', idempotencyKey: 'grant-confirm-abc12345' },
      ),
      '요건 확인',
    );
  });

  it('중단 · 검토 · 접수 기록 · 보완 기록', () => {
    // 🔒 `cancel` 과 문서 선택이 같은 kind(`dossier-version`)를 쓴다 — 둘 다 판 번호만 싣는다.
    passes('dossier-version', dossierVersionBody(DOSSIER), '준비 중단');
    passes('dossier-review', reviewBody(DOSSIER, NOW), '검토 기록');
    passes(
      'dossier-manual-submission',
      submissionBody(DOSSIER, { portal: '기업마당', reference: 'BZ-2026-0823' }, NOW),
      '접수 기록',
    );
    passes(
      'dossier-supplement',
      supplementBody(DOSSIER, { requestRef: 'SUP-1', fields: [] }, NOW),
      '보완 요청 기록',
    );
  });
});

describe('홍보 — 사슬 세 칸', () => {
  it('세그먼트 → 캠페인 초안 → 발송안', () => {
    passes(
      'customer-segment',
      segmentPayload({ storeId: STORE, name: '단골 손님', minVisits: 3, frequencyCap: 1 }),
      '고객 그룹',
    );
    passes(
      'campaign-draft',
      campaignDraftPayload({
        storeId: STORE,
        segmentId: 'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
        name: '단골 캠페인',
        templateId: 'kakao-template-v1',
        message: '이번 주 단골 혜택 안내드립니다.',
        frequencyCap: 1,
        idempotencyKey: 'campaign-draft-abc12345',
      }),
      '캠페인 초안',
    );
    passes(
      'campaign-plan',
      planPayload(
        {
          campaignId: 'ffffffff-ffff-4fff-8fff-ffffffffffff',
          templateVersion: 'kakao-template-v1',
          messageBody: '이번 주 단골 혜택 안내드립니다.',
          benefitType: 'percent_discount',
          benefitValue: 10,
          menuIds: ['coffee'],
          inventoryCap: 20,
          validFrom: '2026-08-24T08:00:00+09:00',
          validUntil: '2026-08-31T20:00:00+09:00',
          budgetCapKrw: 50_000,
          marginFloorRate: 0.2,
          scheduledAt: '2026-08-24T10:00:00+09:00',
          expectedCostKrw: 10_000,
        },
        'campaign-plan-abc12345',
      ),
      '발송안',
    );
  });
});

describe('🔒 양성 대조 — 스무 쌍이 전부 공허하게 통과하지 않는다', () => {
  it('검사기는 판 번호·멱등키가 빠진 본문을 거부한다', () => {
    // 위 단언들이 "검사기가 아무거나 받는다" 로도 초록이 되는 것을 막는다.
    expect(featureMutation('customer-resolve', { code: 'answered' })).toBeNull();
    expect(featureMutation('incident-closure', { resolutionCode: 'restored' })).toBeNull();
    expect(featureMutation('order-arrival', { proposalVersion: 2 })).toBeNull();
    expect(featureMutation('dossier-review', {})).toBeNull();
    expect(featureMutation('campaign-plan', { campaignId: 'not-a-uuid' })).toBeNull();
  });
});

describe('🔴 화면이 고르게 하는 값이 전부 검사기를 지나는가', () => {
  /**
   * 위 스무 쌍은 **한 값씩만** 확인한다. 그런데 이 화면들은 드롭다운으로 값을 고르게 하고,
   * 그 목록이 검사기의 `literal(...)` 과 어긋나면 **그 한 항목만 100% 실패**한다.
   * 나머지가 되니 결함이 아니라 "가끔 안 된다" 로 보인다 — 가장 오래 사는 모양이다.
   *
   * 🔒 정본을 파싱하지 않고 **값마다 실제로 통과시켜 본다.** 목록이든 검사기든 한쪽이
   *    바뀌면 여기서 빨개진다(양쪽 소스를 대조하는 센서는 표기가 바뀌면 헛맞는다).
   */
  it('사고 종결 사유 4종', () => {
    for (const { value } of RESOLUTION_CODES) {
      const body = closureBody({
        version: 3,
        resolutionCode: value,
        now: NOW,
        evidenceRef: 'redacted:note-1',
        residualRiskRef: 'redacted:note-2',
      });
      expect(featureMutation('incident-closure', body), `사고 종결 사유 '${value}'`).not.toBeNull();
    }
  });

  it('문의 종결 사유 6종', () => {
    for (const { value } of CUSTOMER_RESOLUTION_CODES) {
      const body = resolveBody({
        version: 6,
        code: value,
        humanAttestationRef: 'redacted:note-4',
        now: NOW,
      });
      expect(featureMutation('customer-resolve', body), `문의 종결 사유 '${value}'`).not.toBeNull();
    }
  });

  it('게시 진술 2종', () => {
    for (const { value } of MANUAL_RESPONSE_KINDS) {
      const body = customerAttestationBody({
        version: 5,
        draft: { version: 1, channel: 'kakao' },
        externalReference: 'kakao:msg-1',
        action: value,
        now: NOW,
      });
      expect(
        featureMutation('customer-manual-attestation', body),
        `게시 진술 종류 '${value}'`,
      ).not.toBeNull();
    }
  });

  it('발주서 형식 · 도착 종류', () => {
    for (const { value } of EXPORT_FORMATS) {
      const body = exportBody(ORDER, value, 'order-export-abc12345');
      expect(featureMutation('order-export', body), `발주서 형식 '${value}'`).not.toBeNull();
    }
    for (const { value } of ARRIVAL_EVENT_TYPES) {
      const body = arrivalBody(
        ORDER,
        {
          eventType: value,
          arrivedAt: '2026-08-25T10:00',
          received: { '원두-1kg': '40' },
          evidenceRef: 'redacted:note-1',
        },
        'order-arrival-abc12345',
      );
      expect(featureMutation('order-arrival', body), `도착 종류 '${value}'`).not.toBeNull();
    }
  });

  it('사실 확인 대상 전종', () => {
    for (const { value } of FACT_REQUEST_TARGETS) {
      const body = factRequestBody({
        version: 2,
        requestedFrom: value,
        questionBundleRef: 'redacted:note-1',
        now: NOW,
      });
      expect(featureMutation('customer-fact-request', body), `확인 대상 '${value}'`).not.toBeNull();
    }
  });

  it('🔒 양성 대조 — 목록에 없는 값은 거부된다', () => {
    // 이것이 없으면 위 다섯은 "검사기가 아무 문자열이나 받는다" 로도 초록이다.
    const body = closureBody({
      version: 3,
      resolutionCode: 'resolved',
      now: NOW,
      evidenceRef: 'redacted:note-1',
      residualRiskRef: 'redacted:note-2',
    });
    expect(featureMutation('incident-closure', body)).toBeNull();
  });
});
