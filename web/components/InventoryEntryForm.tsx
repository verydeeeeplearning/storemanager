'use client';

import { NEEDED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { useRef, useState } from 'react';

import type { InventoryEntryContext } from '@/lib/feature-views';
import {
  EMPTY_LINE,
  emptyPolicy,
  INVENTORY_ENVELOPE,
  lineIssues,
  policyBody,
  policyIssues,
  policyPath,
  snapshotBody,
  snapshotIssues,
  type InventoryLineDraft,
  type PolicyDraft,
} from '@/lib/inventory-entry';
import { useWriteAction } from '@/lib/use-write-action';
import { useHydrated } from '@/lib/use-hydrated';
import { WRITE_SUBJECTS } from '@/lib/write-action';
import { InventoryMovementForm } from '@/components/InventoryMovementForm';
import { StockReservationSection } from '@/components/StockReservationSection';
import { InventoryDemandSection } from '@/components/InventoryDemandSection';

/**
 * 재고와 발주 정책을 **넣는** 화면 (PLAN_54 C8 Phase 4 · PLAN_18).
 *
 * 🔴 이 화면이 없을 때 재고 목록은 *"재고 스냅샷이 아직 없습니다"* 와 품목마다
 *    *"발주 정책이 없어 판단하지 못했습니다"* 를 띄우고 있었다. 둘 다 맞는 말인데
 *    **고칠 방법을 주지 않았다** — 그래서 결함이 아니라 정상 안내처럼 보였다.
 *
 * 🔒 **저하 상태에서도 그린다.** 재고가 하나도 없을 때가 입력이 가장 필요한 순간이라,
 *    성공 분기에만 두면 정확히 그때 사라진다.
 */

export function InventoryEntryForm({
  storeId,
  inventory,
}: {
  storeId: string;
  inventory: InventoryEntryContext | undefined;
}) {
  const [tab, setTab] = useState<'none' | 'count' | 'policy'>('none');
  const hydrated = useHydrated();

  return (
    <>
      <section className="pending-wiring">
        <p className="pending-wiring-what">재고와 발주 규칙은 직접 넣어 주셔야 합니다.</p>
        {/* 🔒 POS 연동이 없다는 사실을 숨기지 않는다 — 목록이 비어 있는 진짜 이유다. */}
        <p className="pending-wiring-owner">
          지금은 POS 에서 재고가 자동으로 넘어오지 않습니다. 센 수량을 적어 주시면 소진 예상일과
          발주 수량을 계산합니다.
        </p>
        <div className="actions">
          <button
            className="button secondary"
            type="button"
            disabled={!hydrated}
            onClick={() => setTab(tab === 'count' ? 'none' : 'count')}
          >
            재고 적기
          </button>
          <button
            className="button secondary"
            type="button"
            disabled={!hydrated}
            onClick={() => setTab(tab === 'policy' ? 'none' : 'policy')}
          >
            발주 규칙 정하기
          </button>
        </div>
      </section>
      {tab === 'count' && <CountForm storeId={storeId} ledgerRevision={inventory?.ledgerRevision} />}
      {tab === 'policy' && <PolicyForm storeId={storeId} inventory={inventory} />}
      <InventoryMovementForm storeId={storeId} inventory={inventory} />
      <StockReservationSection key={storeId} storeId={storeId} inventory={inventory} />
      <InventoryDemandSection key={`demand:${storeId}`} storeId={storeId} />
    </>
  );
}

/** 재고 스냅샷 — 여러 품목을 한 번에 보낸다(백엔드가 한 스냅샷을 통째로 받는다). */
function CountForm({ storeId, ledgerRevision }: { storeId: string; ledgerRevision?: number }) {
  const router = useRouter();
  const [lines, setLines] = useState<InventoryLineDraft[]>([EMPTY_LINE]);
  const write = useWriteAction({
    envelope: INVENTORY_ENVELOPE,
    subject: WRITE_SUBJECTS.inventory,
  });
  const issues = snapshotIssues(lines);
  const pending = useRef<{ fingerprint: string; body: Record<string, unknown> } | null>(null);

  function edit(index: number, patch: Partial<InventoryLineDraft>) {
    setLines((current) =>
      current.map((line, position) => (position === index ? { ...line, ...patch } : line)),
    );
  }

  async function submit() {
    const fingerprint = JSON.stringify({ storeId, ledgerRevision, lines });
    if (pending.current?.fingerprint !== fingerprint) {
      pending.current = { fingerprint, body: snapshotBody({
        storeId, ledgerRevision, observedAt: new Date().toISOString(), lines,
        idempotencyKey: `inventory-count-${crypto.randomUUID()}`,
      }) };
    }
    const { outcome } = await write.send({
      url: '/api/inventory/snapshots',
      body: pending.current.body,
    });
    if (outcome.kind !== 'applied') return;
    pending.current = null;
    write.finish('재고를 기록했습니다. 발주 후보를 다시 계산합니다.');
    setLines([EMPTY_LINE]);
    router.refresh();
  }

  const sending = write.sending;
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">재고 적기</p>
      {write.phase.kind === 'done' && (
        <p className="reg-hint" role="status">
          {write.notice}
        </p>
      )}
      {lines.map((line, index) => (
        <div className="support-form" key={`line-${index}`}>
          <label htmlFor={`sku-${index}`}>품목 {index + 1}</label>
          <input
            id={`sku-${index}`}
            type="text"
            value={line.sku}
            onChange={(event) => edit(index, { sku: event.target.value })}
            placeholder="예) 원두 1kg"
          />

          <label htmlFor={`unit-${index}`}>단위</label>
          <input
            id={`unit-${index}`}
            type="text"
            value={line.unit}
            onChange={(event) => edit(index, { unit: event.target.value })}
            placeholder="예) 개, kg, L"
          />
          {/* 🔴 발주 규칙의 단위와 **글자까지 같아야** 한다. 다르면 서버가 환산을
              거부하고, 그 품목은 규칙이 있는데도 판단 불가가 된다. */}
          <p className="reg-hint">발주 규칙에 적을 단위와 똑같이 적어 주세요.</p>

          <label htmlFor={`quantity-${index}`}>지금 남은 수량</label>
          <input
            id={`quantity-${index}`}
            type="text"
            inputMode="decimal"
            value={line.quantity}
            onChange={(event) => edit(index, { quantity: event.target.value })}
          />

          <label htmlFor={`usage-${index}`}>하루에 쓰는 양</label>
          <input
            id={`usage-${index}`}
            type="text"
            inputMode="decimal"
            value={line.dailyUsageUnits}
            onChange={(event) => edit(index, { dailyUsageUnits: event.target.value })}
            placeholder="예) 6 또는 0.5"
          />
          {/* 🔒 이 값이 없으면 소진일이 안 나온다 — 그러면 발주 시점도 안 나온다. */}
          <p className="reg-hint">대략이어도 됩니다. 이 값으로 소진 예상일을 계산합니다.</p>

          <label htmlFor={`cost-${index}`}>단위당 원가 (원)</label>
          <input
            id={`cost-${index}`}
            type="text"
            inputMode="numeric"
            value={line.unitCostKrw}
            onChange={(event) => edit(index, { unitCostKrw: event.target.value })}
          />

          {lines.length > 1 && (
            <div className="actions">
              <button
                className="button secondary"
                type="button"
                onClick={() => setLines((current) => current.filter((_, at) => at !== index))}
              >
                {index + 1}번째 줄 빼기
              </button>
            </div>
          )}
          {lineIssues(line).length > 0 && line.sku.trim() !== '' && (
            <ul className="gate-list">
              {lineIssues(line).map((issue) => (
                <li key={issue} className="gate-row" data-unlocked={false}>
                  <span className="reg-hint">{NEEDED} {issue}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}

      {write.phase.kind === 'blocked' && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      <div className="actions">
        <button
          className="button secondary"
          type="button"
          onClick={() => setLines((current) => [...current, EMPTY_LINE])}
        >
          품목 더 적기
        </button>
        <button
          className="button"
          type="button"
          disabled={sending || issues.length > 0}
          onClick={submit}
        >
          {sending ? '저장 중…' : '재고 기록하기'}
        </button>
      </div>
      {issues.length > 0 && (
        <p className="reg-hint">
          {/* 🔒 무엇이 남았는지 말한다 — 회색 버튼만 두면 왜 못 누르는지 알 수 없다. */}
          {issues[0]}
        </p>
      )}
    </section>
  );
}

/**
 * 발주 규칙(정책) — 품목 하나씩.
 *
 * 🔴 **`expectedVersion` 은 읽기에서 온다.** 화면이 지어내면 두 번째 저장부터 전부
 *    409 이고, 그 409 는 *"다른 사람이 먼저 바꿨습니다"* 로 보인다 — 아무도 안 바꿨는데.
 */
function PolicyForm({
  storeId,
  inventory,
}: {
  storeId: string;
  inventory: InventoryEntryContext | undefined;
}) {
  const router = useRouter();
  const known = inventory?.items ?? [];
  const first = known[0];
  const [draft, setDraft] = useState<PolicyDraft>(() => {
    const base = emptyPolicy(first?.sku ?? '', first?.unit ?? '');
    return { ...base, expectedVersion: first?.policyVersion ?? 0 };
  });
  const write = useWriteAction({
    envelope: INVENTORY_ENVELOPE,
    subject: WRITE_SUBJECTS.inventory,
  });
  const issues = policyIssues(draft);

  function pick(sku: string) {
    const item = known.find((candidate) => candidate.sku === sku);
    setDraft((current) => ({
      ...current,
      sku,
      // 🔒 단위와 버전은 **고른 품목의 것**으로 갈아 끼운다. 앞 품목의 값이 남으면
      //    단위가 어긋나 환산 불가가 되거나 버전이 어긋나 409 가 된다.
      unit: item?.unit ?? current.unit,
      expectedVersion: item?.policyVersion ?? 0,
    }));
  }

  async function submit() {
    const { outcome } = await write.send({
      url: policyPath(draft.sku),
      method: 'PUT',
      body: policyBody(draft, storeId, `inventory-policy-${crypto.randomUUID()}`),
    });
    if (outcome.kind !== 'applied') return;
    write.finish('발주 규칙을 저장했습니다.');
    router.refresh();
  }

  if (known.length === 0) {
    // 🔒 규칙은 **재고에 있는 품목**에만 건다. 없는 품목에 규칙을 걸면 그 규칙은
    //    어떤 계산에도 쓰이지 않고, 화면은 저장에 성공했다고만 말한다.
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">먼저 재고를 한 번 적어 주세요.</p>
        <p className="pending-wiring-owner">
          발주 규칙은 재고에 있는 품목에 겁니다. “재고 적기” 로 품목을 넣으면 여기에서 고를 수
          있습니다.
        </p>
      </section>
    );
  }

  const sending = write.sending;
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">발주 규칙 정하기</p>
      {write.phase.kind === 'done' && (
        <p className="reg-hint" role="status">
          {write.notice}
        </p>
      )}
      <div className="support-form">
        <label htmlFor="policy-sku">어떤 품목</label>
        <select id="policy-sku" value={draft.sku} onChange={(event) => pick(event.target.value)}>
          {known.map((item) => (
            <option key={item.sku} value={item.sku}>
              {item.sku}
              {item.policyVersion > 0 ? ' (규칙 있음)' : ' (규칙 없음)'}
            </option>
          ))}
        </select>

        <label htmlFor="policy-unit">단위</label>
        <input
          id="policy-unit"
          type="text"
          value={draft.unit}
          onChange={(event) => setDraft({ ...draft, unit: event.target.value })}
        />
        <p className="reg-hint">재고에 적은 단위와 똑같아야 계산이 됩니다.</p>

        <label htmlFor="policy-supplier">어디서 받나요</label>
        <input
          id="policy-supplier"
          type="text"
          value={draft.supplierId}
          onChange={(event) => setDraft({ ...draft, supplierId: event.target.value })}
          placeholder="예) 동네 유통, 본사 발주"
        />

        <label htmlFor="policy-lead">주문하고 받기까지 (일)</label>
        <input
          id="policy-lead"
          type="text"
          inputMode="numeric"
          value={draft.leadTimeDays}
          onChange={(event) => setDraft({ ...draft, leadTimeDays: event.target.value })}
        />

        <label htmlFor="policy-cover">받은 뒤 버틸 기간 (일)</label>
        <input
          id="policy-cover"
          type="text"
          inputMode="numeric"
          value={draft.targetCoverDays}
          onChange={(event) => setDraft({ ...draft, targetCoverDays: event.target.value })}
        />

        <label htmlFor="policy-safety">안전 재고</label>
        <input
          id="policy-safety"
          type="text"
          inputMode="numeric"
          value={draft.safetyStockUnits}
          onChange={(event) => setDraft({ ...draft, safetyStockUnits: event.target.value })}
        />

        <label htmlFor="policy-pack">한 묶음 수량</label>
        <input
          id="policy-pack"
          type="text"
          inputMode="numeric"
          value={draft.packSize}
          onChange={(event) => setDraft({ ...draft, packSize: event.target.value })}
        />
        <p className="reg-hint">10개씩 묶음으로 오면 10. 낱개로 오면 1.</p>

        <label htmlFor="policy-minimum">최소 주문 수량</label>
        <input
          id="policy-minimum"
          type="text"
          inputMode="numeric"
          value={draft.minOrderQty}
          onChange={(event) => setDraft({ ...draft, minOrderQty: event.target.value })}
        />

        <label htmlFor="policy-freshness">적어 둔 재고를 몇 시간까지 믿을까요</label>
        <input
          id="policy-freshness"
          type="text"
          inputMode="numeric"
          value={draft.freshnessMaxHours}
          onChange={(event) => setDraft({ ...draft, freshnessMaxHours: event.target.value })}
        />
        {/* 🔒 이 값이 "재고 기록이 오래됐습니다" 의 기준이다 — 숨기면 그 경고가 어디서
            왔는지 알 길이 없다. */}
        <p className="reg-hint">
          이 시간이 지나면 “재고 기록이 오래됐습니다” 로 판단을 멈춥니다.
        </p>
      </div>

      {write.phase.kind === 'blocked' && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      {issues.length > 0 && <p className="reg-hint">{NEEDED} {issues[0]}</p>}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={sending || issues.length > 0}
          onClick={submit}
        >
          {sending ? '저장 중…' : '발주 규칙 저장'}
        </button>
      </div>
    </section>
  );
}
