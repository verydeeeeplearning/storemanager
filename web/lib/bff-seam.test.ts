/**
 * 화면이 만든 본문이 **BFF 검사를 통과하는가** (PLAN_54 C6 Phase 7).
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
 */
import { describe, expect, it } from 'vitest';

import { availabilityBody } from './availability-draft';
import { emptyPolicy, policyBody, snapshotBody } from './inventory-entry';
import { featureMutation } from './manager-bff';
import { approvalRequestBody } from './schedule-approval';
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

  it('🔒 양성 대조 — 검사기는 아무거나 받지 않는다', () => {
    // 이것이 없으면 위 단언들은 "검사기가 전부 통과시킨다" 로도 초록이다.
    expect(featureMutation('schedule-draft', { expected_version: 0 })).toBeNull();
    expect(featureMutation('schedule-cycle', { store_id: 'not-a-uuid' })).toBeNull();
    expect(featureMutation('inventory-policy', { storeId: STORE })).toBeNull();
    expect(featureMutation('inventory-snapshot', { storeId: STORE })).toBeNull();
  });
});
