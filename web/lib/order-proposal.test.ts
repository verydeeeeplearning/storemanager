import { describe, expect, it } from 'vitest';

import { EXECUTION_LABEL } from './case-labels';
import { parseOrderProposalDetail, parseOrderProposalsView } from './order-proposal';

/**
 * 발주안 목록·상세 (PLAN_54 C8 Phase 5).
 *
 * 픽스처의 모양은 `internal_operations.py` 의 `list_order_recommendations`(orders 행 +
 * 최신 버전 LEFT JOIN)와 `get_order_proposal`(네 컬렉션 + 스칼라 다섯)에서 가져왔다.
 */

const ROW = {
  id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  tenant_id: 'tenant-1',
  store_id: 'store-1',
  item: '원두-1kg',
  qty: 40,
  amount_krw: 40000,
  recommended_at: '2026-08-23T00:00:00+00:00',
  status: 'recommended',
  proposal: {
    unit: 'kg',
    supplier_id: '동네 유통',
    warnings: [],
    formula_inputs: { target_period_demand: 30 },
    rounding_reason: 'pack_size=10;min_order_qty=20',
  },
  proposal_version: 1,
  payload_hash: 'f'.repeat(64),
};

describe('발주안 목록', () => {
  it('🔴 초록으로 그리지 않는다 — 아직 아무도 주문하지 않았다', () => {
    const view = parseOrderProposalsView({ status: 'ok', items: [ROW] });
    expect(view?.items[0].tone).toBe('waiting');
    expect(view?.items[0].detail).toContain('주문 전');
  });

  it('🔒 제안 전용이라는 사실을 목록에도 남긴다', () => {
    const view = parseOrderProposalsView({ status: 'ok', items: [ROW] });
    expect(view?.notes.some((note) => note.value.includes('제안만'))).toBe(true);
  });

  it('수량·금액·공급처를 근거 줄로 싣는다', () => {
    const said = (parseOrderProposalsView({ status: 'ok', items: [ROW] })?.items[0].lines ?? []).map(
      (line) => `${line.label}=${line.value}`,
    );
    expect(said).toContain('제안 수량=40 kg');
    expect(said).toContain('예상 금액=40,000원');
    expect(said).toContain('공급처=동네 유통');
  });

  it('🔴 근거 기록이 없는 옛 제안을 같은 모양으로 그리지 않는다', () => {
    const legacy = { ...ROW, proposal_version: null, payload_hash: null };
    const said = (
      parseOrderProposalsView({ status: 'ok', items: [legacy] })?.items[0].lines ?? []
    ).map((line) => line.value);
    expect(said.some((line) => line.includes('기록 없음'))).toBe(true);
  });

  it('행마다 상세로 가는 길이 있다', () => {
    const view = parseOrderProposalsView({ status: 'ok', items: [ROW] });
    expect(view?.items[0].href).toBe(`/store/orders/${ROW.id}`);
  });

  it('비어 있으면 empty — "못 읽음" 과 섞지 않는다', () => {
    expect(parseOrderProposalsView({ status: 'ok', items: [] })?.status).toBe('empty');
    expect(parseOrderProposalsView({ status: 'ok' })).toBeNull();
  });
});

const DETAIL = {
  status: 'ok',
  item: {
    proposal_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    versions: [
      {
        version: 1,
        supplier_id: '동네 유통',
        expected_cost_krw: 40000,
        item_lines: [
          {
            sku: '원두-1kg',
            unit: 'kg',
            quantity: 40,
            formula_inputs: { target_period_demand: 30, confirmed_inbound: 0 },
            rounding_reason: 'pack_size=10;min_order_qty=20',
          },
        ],
        data_source_mode: 'USER_INPUT',
        created_at: '2026-08-23T01:00:00+00:00',
      },
    ],
    exports: [{ format: 'csv', created_at: '2026-08-23T02:00:00+00:00' }],
    manual_order_attestations: [],
    arrival_events: [],
    delivery_evidence_level: 'LOCAL_INTEGRATED',
    data_source_mode: 'USER_INPUT',
    effect_capability: 'PROPOSAL_ONLY',
    execution_status: 'proposal_ready',
    status_basis: 'proposal_only',
    provider_receipt: false,
    external_order_performed: false,
  },
};

describe('발주안 상세', () => {
  it('저장된 발주안의 계산 기간과 납기 가정을 그대로 표시한다', () => {
    const current = structuredClone(DETAIL);
    Object.assign(current.item.versions[0].item_lines[0], { supply_timing: {
      period_start: '2026-10-16', period_end_exclusive: '2026-10-23',
      confirmed_in_period_quantity: '0', scheduled_after_period_quantity: '5',
      arrival_unknown_quantity: '0', overdue_quantity: '0',
      uncovered_within_period_quantity: '7', delivery_guaranteed: false,
    } });
    const view = parseOrderProposalDetail(current);
    expect(view?.facts).toContainEqual({ label: '이번 기간 뒤에 올 예정인 물량', value: '5 kg' });
    expect(view?.facts).toContainEqual({ label: '이번 기간에 아직 확보하지 못한 양', value: '7 kg' });
    expect(view?.facts.some(fact => fact.label === '발주 계산 기간')).toBe(true);
    expect(view?.facts.some(fact => fact.value.includes('도착 보장'))).toBe(true);
  });

  it('저장한 발주안도 다른 기간 배분량과 이번 계산의 점유를 구별한다', () => {
    const current = structuredClone(DETAIL);
    Object.assign(current.item.versions[0].item_lines[0].formula_inputs, {
      supplier_confirmed_inbound: 1, potential_inbound: 4, recorded_order_balance_quantity: 5,
      other_period_inbound_quantity: 5, period_occupied_inbound_quantity: 0,
      period_confirmed_inbound_quantity: 0, period_potential_inbound_quantity: 0,
      uncovered_without_potential_inbound: 5,
    });
    const view = parseOrderProposalDetail(current);
    expect(view?.facts).toContainEqual({ label: '다른 기간 수요에 배분한 미입고 물량', value: '5 kg' });
    expect(view?.facts).toContainEqual({ label: '이번 계산의 새 발주를 막는 미입고 물량', value: '0 kg' });
    expect(view?.facts).toContainEqual({ label: '이번 기간의 가용 재고·수락 미입고로 부족한 양', value: '5 kg' });
  });

  it('수락·확인 전 잔량의 소수를 보존하고 옛 합계 필드는 중복 표시하지 않는다', () => {
    const current = structuredClone(DETAIL);
    const version = current.item.versions[0];
    version.expected_cost_krw = 0;
    version.item_lines[0].quantity = 0;
    Object.assign(version.item_lines[0].formula_inputs, {
      target_period_demand: 7, safety_stock: 0, usable_on_hand: 2, confirmed_inbound: 5,
      supplier_confirmed_inbound: '1.000000001', potential_inbound: '3.999999999',
      recorded_order_balance_quantity: 5, uncovered_without_potential_inbound: '3.999999999',
    });
    Object.assign(version.item_lines[0], { warnings: ['supplier_delivery_discrepancy'] });
    const view = parseOrderProposalDetail(current);
    expect(view?.facts).toContainEqual({ label: '수락한 미입고 물량', value: '1.000000001 kg' });
    expect(view?.facts).toContainEqual({ label: '확인 전 미입고 물량', value: '3.999999999 kg' });
    expect(view?.facts.some(fact => fact.label === '기록된 주문의 남은 물량')).toBe(false);
    expect(view?.facts.some(fact => fact.label === '주의' && fact.value.includes('입고 수량에 차이'))).toBe(true);
  });
  it('🔴 봉투를 벗긴다 — 상세는 `item` 하나로 감싸 온다', () => {
    expect(parseOrderProposalDetail(DETAIL)?.id).toBe(DETAIL.item.proposal_id);
    // 감싸지 않은 것을 넘기면 못 읽는다(사고·문의 상세와 봉투가 다르다).
    expect(parseOrderProposalDetail(DETAIL.item)).toBeNull();
  });

  it('🔴 진행 상태가 영문으로 새지 않는다 — 케이스 어휘와 값이 겹치지 않는다', () => {
    const detail = parseOrderProposalDetail(DETAIL);
    expect(detail?.state).toMatch(/[가-힣]/);
    expect(detail?.state).not.toBe('proposal_ready');
    // 🔒 재활용했다면 어땠는지: 케이스 표에는 이 값이 아예 없다.
    expect(EXECUTION_LABEL.proposal_ready).toBeUndefined();
  });

  it('🔒 상태 원문은 따로 싣는다 — 조치 판단을 문구로 하지 않는다', () => {
    expect(parseOrderProposalDetail(DETAIL)?.stateCode).toBe('proposal_ready');
  });

  it('🔴 사실 목록에도 계약 코드가 새지 않는다', () => {
    // 🔒 `state` 만 검사하면 **같은 값을 사실로도 싣는 자리**가 무검증으로 남는다 —
    //    뮤테이션(라벨 우회)이 그 구멍을 통과했다.
    const facts = parseOrderProposalDetail(DETAIL)?.facts ?? [];
    for (const code of ['proposal_ready', 'proposal_only', 'USER_INPUT']) {
      expect(facts.some((item) => item.value === code)).toBe(false);
    }
    for (const label of ['지금 상태', '그 근거', '숫자의 출처']) {
      const said = facts.find((item) => item.label === label);
      expect(said, `${label} 이 없다`).toBeTruthy();
      expect(said?.value).toMatch(/[가-힣]/);
    }
  });

  it('🔴 판 번호를 버전으로 싣는다 — 쓰기가 요구하는 것은 그것이다', () => {
    expect(parseOrderProposalDetail(DETAIL)?.version).toBe(1);
  });

  it('계산 근거를 사실로 펼친다', () => {
    const said = (parseOrderProposalDetail(DETAIL)?.facts ?? []).map(
      (item) => `${item.label}=${item.value}`,
    );
    expect(said).toContain('수량=40 kg');
    expect(said).toContain('예상 금액=40,000원');
    expect(said.some((line) => line.startsWith('수량을 올린 기준=한 묶음 수량 10'))).toBe(true);
    // 🔒 0 인 입력도 싣는다 — 넷이 서로 더하고 빼서 수량이 된다.
    expect(said.some((line) => line.endsWith('=0 kg'))).toBe(true);
    expect(JSON.stringify(said)).not.toContain('target_period_demand');
  });

  it('이력은 시간과 함께 사람 말로', () => {
    const said = (parseOrderProposalDetail(DETAIL)?.timeline ?? []).map((item) => item.label);
    expect(said).toContain('1판 만듦');
    expect(said.some((line) => line.includes('표 파일'))).toBe(true);
    expect(said.join(' ')).not.toContain('csv,');
  });

  it('🔴 하지 않는 일을 반드시 말한다 — "주문됨" 으로 읽히면 오지 않을 물건을 기다린다', () => {
    const limits = parseOrderProposalDetail(DETAIL)?.limits ?? [];
    expect(limits.length).toBeGreaterThanOrEqual(3);
    expect(limits.some((line) => line.includes('직접'))).toBe(true);
  });

  it('사람이 주문했다고 적은 경우에도 "주문됨" 이라고 말하지 않는다', () => {
    const tracked = {
      ...DETAIL,
      item: {
        ...DETAIL.item,
        execution_status: 'manual_tracking',
        status_basis: 'manual_attestation',
        data_source_mode: 'MANUAL_ATTESTATION',
        manual_order_attestations: [
          { reference: '카톡 주문', ordered_at: '2026-08-23T03:00:00+00:00', proposal_version: 1 },
        ],
      },
    };
    const detail = parseOrderProposalDetail(tracked);
    expect(detail?.state).toContain('사람이');
    expect(detail?.timeline.some((item) => item.label.includes('카톡 주문'))).toBe(true);
  });

  it('버전이 하나도 없어도 읽는다 — 옛 제안이 그렇다', () => {
    const legacy = {
      ...DETAIL,
      item: {
        ...DETAIL.item,
        versions: [],
        exports: [],
        execution_status: 'legacy_unversioned',
        status_basis: 'legacy_unversioned',
        data_source_mode: null,
      },
    };
    const detail = parseOrderProposalDetail(legacy);
    expect(detail?.version).toBeNull();
    expect(detail?.state).toMatch(/[가-힣]/);
  });
});
