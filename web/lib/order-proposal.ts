/**
 * 발주안 **목록·상세**의 순수 판정 (PLAN_54 C8 Phase 5 · PLAN_18 Ph1).
 *
 * ## 🔴 무엇이 있었나 (실측 2026-08-23)
 *
 * 목록(`GET /v1/ops/order-recommendations`)과 상세(`GET /v1/order-proposals/{id}`)가
 * 백엔드에도 BFF(`/api/orders` · `/api/order-proposals/{id}`)에도 **둘 다 있었다.**
 * 그런데 **부르는 화면이 0장**이라, 재고 화면이 계산해 준 발주 수량을 눌러 확정하거나
 * 지난 발주안을 다시 볼 방법이 없었다.
 *
 * ## 🔒 이 화면이 말하지 않는 것
 *
 * **아무것도 주문하지 않는다.** `effect_capability` 는 언제나 `PROPOSAL_ONLY` 이고
 * `provider_receipt` 는 언제나 `false` 다 — 공급사에 나가는 경로가 이 제품에 없다.
 * *"사람이 직접 주문하고 기록함"* 과 *"주문됨"* 을 같은 말로 적으면, 점주는 오지 않을
 * 물건을 기다린다.
 */

import { displayDate } from './display-date';
import { inventorySupplyTimingLines } from './inventory-supply-timing';
import type { CaseDetail, DetailFact } from '@/lib/case-detail';
import { moment } from '@/lib/case-detail';
import {
  arrivalEventLabel,
  exportFormatLabel,
  formulaInputLabel,
  inventoryWarningLabel,
  orderSourceModeLabel,
  proposalBasisLabel,
  proposalExecutionLabel,
  roundingReasonLabel,
} from '@/lib/feature-vocab';
import type { FeatureView, FeatureViewItem } from '@/lib/feature-views';
import type { OrderLine, OrderProposalContext } from '@/lib/order-actions';

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function rows(value: unknown): Record<string, unknown>[] {
  // ⚠️ `flatMap(… ?? [])` 는 `unknown[]` 으로 추론된다 — 분기를 나눠 적는다.
  if (!Array.isArray(value)) return [];
  const out: Record<string, unknown>[] = [];
  for (const item of value) {
    const row = record(item);
    if (row) out.push(row);
  }
  return out;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null;
}

function won(value: unknown): string | null {
  return typeof value === 'number' ? `${Math.round(value).toLocaleString('ko-KR')}원` : null;
}

function day(iso: unknown): string | null {
  return displayDate(text(iso));
}

function fact(label: string, value: string | null): DetailFact[] {
  return value ? [{ label, value }] : [];
}

/** 발주안 목록 — `{status:'ok', items:[orders 행 …]}`. */
export function parseOrderProposalsView(payload: unknown): FeatureView | null {
  const data = record(payload);
  if (!data || !Array.isArray(data.items)) return null;
  const items = rows(data.items).flatMap(proposalRow);
  return {
    status: items.length === 0 ? 'empty' : 'ready',
    headline: items.length === 0 ? '아직 만든 발주안이 없습니다.' : '발주안',
    reasons: [],
    // 🔒 **제안 전용이라는 사실을 목록에도 남긴다.** 상세까지 들어가야 알 수 있으면
    //    훑어보는 사람은 "주문됐다" 로 읽는다.
    notes: [{ label: '실행 범위', value: '제안만 — 공급사에 아무것도 보내지 않습니다' }],
    items,
  };
}

function proposalRow(row: Record<string, unknown>): FeatureViewItem[] {
  const id = text(row.id);
  const item = text(row.item);
  if (!id || !item) return [];
  const proposal = record(row.proposal) ?? {};
  const unit = text(proposal.unit) ?? '';
  const lines: { label: string; value: string }[] = [];

  if (typeof row.qty === 'number') {
    lines.push({
      label: '제안 수량',
      value: `${row.qty.toLocaleString('ko-KR')}${unit ? ` ${unit}` : ''}`,
    });
  }
  const amount = won(row.amount_krw);
  if (amount) lines.push({ label: '예상 금액', value: amount });
  const supplier = text(proposal.supplier_id);
  if (supplier) lines.push({ label: '공급처', value: supplier });
  // 🔴 **버전이 없으면 근거 기록이 없다.** 그 사실을 적지 않으면 옛 제안과 근거가 남은
  //    제안이 목록에서 똑같이 보이고, 둘의 신뢰도는 전혀 다르다.
  if (typeof row.proposal_version !== 'number') {
    lines.push({ label: '근거', value: '기록 없음 — 옛 방식으로 만든 제안입니다' });
  }
  for (const warning of Array.isArray(proposal.warnings) ? proposal.warnings : []) {
    if (typeof warning === 'string') {
      lines.push({ label: '주의', value: inventoryWarningLabel(warning) });
    }
  }

  return [
    {
      id,
      title: item,
      meta: day(row.recommended_at) ?? undefined,
      // 🔒 초록("완료")으로 그리지 않는다 — 아직 아무도 주문하지 않았다.
      detail: '주문 전 — 확인 필요',
      tone: 'waiting',
      href: `/store/orders/${encodeURIComponent(id)}`,
      lines,
    },
  ];
}

/**
 * 발주안 상세 — `{status:'ok', item:{…}}`.
 *
 * ⚠️ **봉투가 목록과 다르다.** 상세 라우트는 `item` 하나로 감싸고, 사고·문의 상세는
 *    감싸지 않는다(각 파서가 자기 봉투를 안다).
 */
export function parseOrderProposalDetail(payload: unknown): CaseDetail | null {
  const data = record(record(payload)?.item);
  if (!data) return null;
  const id = text(data.proposal_id);
  if (!id) return null;

  const versions = rows(data.versions);
  const latest = versions.at(-1) ?? null;
  const exports = rows(data.exports);
  const attestations = rows(data.manual_order_attestations);
  const arrivals = rows(data.arrival_events);
  const execution = text(data.execution_status);

  const facts: DetailFact[] = [
    ...fact('지금 상태', proposalExecutionLabel(execution)),
    ...fact('그 근거', proposalBasisLabel(data.status_basis)),
    ...fact('숫자의 출처', orderSourceModeLabel(data.data_source_mode)),
    ...fact('발주안 판', latest ? `${latest.version}판` : null),
    ...fact('공급처', latest ? text(latest.supplier_id) : null),
    ...fact('예상 금액', latest ? won(latest.expected_cost_krw) : null),
    ...itemLineFacts(latest),
  ];

  const timeline: DetailFact[] = [
    ...versions.flatMap((version) =>
      fact(`${version.version}판 만듦`, moment(version.created_at)),
    ),
    ...exports.flatMap((entry) =>
      fact(
        `발주서 내보냄 — ${exportFormatLabel(text(entry.format) ?? '')}`,
        moment(entry.created_at),
      ),
    ),
    ...attestations.flatMap((entry) =>
      fact(`사람이 주문했다고 기록 (${text(entry.reference) ?? '참조 없음'})`, moment(entry.ordered_at)),
    ),
    ...arrivals.flatMap((entry) =>
      fact(`도착 — ${arrivalEventLabel(text(entry.event_type) ?? '')}`, moment(entry.arrived_at)),
    ),
  ];

  return {
    id,
    kind: '발주안',
    state: proposalExecutionLabel(execution) ?? '상태를 읽지 못했습니다',
    stateCode: execution ?? '',
    // 🔒 쓰기가 요구하는 것은 **발주안 판 번호**다(`proposal_version`), 케이스 버전이 아니다.
    version: typeof latest?.version === 'number' ? latest.version : null,
    facts,
    timeline,
    limits: PROPOSAL_LIMITS,
    order: {
      proposalVersion: typeof latest?.version === 'number' ? latest.version : null,
      lines: latest ? orderLines(latest) : [],
      exported: exports.length > 0,
      attested: attestations.length > 0,
      arrived: arrivals.length > 0,
    },
  };
}

/**
 * 판의 줄 — 쓰기 폼이 **고르게만 할** 목록 (PLAN_54 C8 Phase 6).
 *
 * 🔴 주문·도착 기록은 줄마다 단위가 판의 것과 **글자까지 같아야** 하고, 판에 없는 sku 는
 *    `None != unit` 이라 역시 422 다. 손으로 적게 두면 그 422 는 *"입력을 확인해
 *    주세요"* 한 줄이 되어 원인이 전혀 보이지 않는다.
 */
function orderLines(version: Record<string, unknown>): OrderLine[] {
  const out: OrderLine[] = [];
  for (const line of rows(version.item_lines)) {
    const sku = text(line.sku);
    const unit = text(line.unit);
    if (!sku || !unit || typeof line.quantity !== 'number') continue;
    out.push({
      sku,
      unit,
      quantity: line.quantity,
      unitCostKrw: typeof line.unit_cost_krw === 'number' ? line.unit_cost_krw : 0,
    });
  }
  return out;
}

/**
 * 이 화면이 **하지 않는 일**.
 *
 * 🔴 세 줄 다 스키마가 못박은 사실이다 — `effect_capability = 'PROPOSAL_ONLY'`,
 *    `provider_receipt = false`, `external_order_performed = false` 는 전부 CHECK 제약이라
 *    다른 값이 들어갈 수 없다. 장식이 아니라 **제품의 경계**다.
 */
const PROPOSAL_LIMITS: readonly string[] = [
  '공급사에 주문을 대신 넣지 않습니다 — 주문은 직접 하셔야 합니다',
  '공급사 접수증을 받아 오지 않습니다 — 도착 여부는 적어 주신 기록으로만 압니다',
  '재고를 자동으로 차감하지 않습니다',
];

function itemLineFacts(version: Record<string, unknown> | null): DetailFact[] {
  const line = version ? (rows(version.item_lines)[0] ?? null) : null;
  if (!line) return [];
  const unit = text(line.unit) ?? '';
  const facts: DetailFact[] = [];
  if (typeof line.quantity === 'number') {
    facts.push({
      label: '수량',
      value: `${line.quantity.toLocaleString('ko-KR')}${unit ? ` ${unit}` : ''}`,
    });
  }
  const rounding = text(line.rounding_reason);
  if (rounding) facts.push({ label: '수량을 올린 기준', value: roundingReasonLabel(rounding) });
  const inputs = record(line.formula_inputs);
  facts.push(...inventorySupplyTimingLines(line.supply_timing, unit));
  for (const warning of Array.isArray(line.warnings) ? line.warnings : []) {
    if (typeof warning === 'string') facts.push({ label: '주의', value: inventoryWarningLabel(warning) });
  }
  for (const [key, value] of Object.entries(inputs ?? {})) {
    if (key === 'confirmed_inbound' && inputs && Object.hasOwn(inputs, 'supplier_confirmed_inbound')) continue;
    // 🔒 0 도 싣는다 — 넷이 서로 더하고 빼서 수량이 되는 산식이다.
    if (typeof value === 'number' || (typeof value === 'string' && /^\d+(?:\.\d{1,21})?$/.test(value))) {
      facts.push({
        label: key === 'uncovered_without_potential_inbound' && inputs && Object.hasOwn(inputs, 'other_period_inbound_quantity')
          ? '이번 기간의 가용 재고·수락 미입고로 부족한 양' : formulaInputLabel(key),
        value: `${typeof value === 'number' ? value.toLocaleString('ko-KR') : value}${unit ? ` ${unit}` : ''}`,
      });
    }
  }
  return facts;
}
