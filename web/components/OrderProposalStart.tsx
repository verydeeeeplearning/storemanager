'use client';

import { NEEDED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { useState } from 'react';

import type { InventoryEntryContext } from '@/lib/feature-views';
import { ORDER_ENVELOPE, recommendationBody, recommendationIssues } from '@/lib/order-actions';
import { useWriteAction } from '@/lib/use-write-action';
import { useHydrated } from '@/lib/use-hydrated';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 발주안을 **만드는** 화면 (PLAN_54 C8 Phase 6).
 *
 * 🔴 이 화면이 없을 때 발주안 목록은 영원히 비어 있었다. 빈 목록은 *"발주할 것이 없다"*
 *    로 읽히지만 실제로는 **만들 문이 없었다** — 백엔드
 *    `POST /v1/ops/order-recommendations` 는 처음부터 있었고 BFF 만 비어 있었다.
 *
 * ⚠️ **하루 사용량과 원가를 다시 여쭙는다.** 재고 조회는 그 둘을 내려 주지 않는다
 *    (수량과 단위만 싣는다). 조용히 0 으로 채우면 소진일이 안 나오고, 그러면 발주
 *    시점도 안 나온다 — 숨기지 않고 묻는다.
 */

export function OrderProposalStart({
  storeId,
  businessDate,
  inventory,
}: {
  storeId: string;
  businessDate: string;
  inventory: InventoryEntryContext | undefined;
}) {
  const router = useRouter();
  const hydrated = useHydrated();
  const known = inventory?.items ?? [];
  const [open, setOpen] = useState(false);
  const [sku, setSku] = useState('');
  const [name, setName] = useState('');
  const [onHandUnits, setOnHandUnits] = useState('');
  const [dailyUsageUnits, setDailyUsageUnits] = useState('');
  const [unitCostKrw, setUnitCostKrw] = useState('');
  const write = useWriteAction({ envelope: ORDER_ENVELOPE, subject: WRITE_SUBJECTS.order });

  if (known.length === 0) {
    // 🔒 발주안은 **재고에 있는 품목**으로만 만든다 — 없는 품목의 제안은 어떤 판단에도
    //    쓰이지 않고, 화면은 만들었다고만 말한다.
    return null;
  }

  // 🔴 `known[0]?.sku` 를 `useState` 초기값으로 직접 넣으면, 이 화면이 재고가 하나도
  //    없을 때 먼저 마운트된 경우(=재고를 막 적은 직후) 그 빈 문자열에 영원히 갇힌다 —
  //    `router.refresh()` 로 `known` 이 나중에 채워져도 `useState` 초기화는 다시 돌지
  //    않는다. `<select>` 는 옵션이 하나뿐이면 그 옵션을 화면에 그냥 보여줘서 고른
  //    것처럼 보이지만, 실제 `sku` state 는 비어 있어 저장 버튼이 영영 비활성이었다
  //    (2026-08-24 실측). 매 렌더 값으로 다시 계산해 이 함정을 없앤다.
  const effectiveSku = sku || known[0]?.sku || '';
  const effectiveName = name || known[0]?.sku || '';
  const issues = recommendationIssues({
    sku: effectiveSku,
    name: effectiveName,
    onHandUnits,
    dailyUsageUnits,
    unitCostKrw,
  });

  async function submit() {
    const { outcome } = await write.send({
      url: '/api/orders',
      body: recommendationBody(
        {
          storeId,
          sku: effectiveSku,
          name: effectiveName,
          onHandUnits,
          dailyUsageUnits,
          unitCostKrw,
          // 🔒 **발주 규칙이 있으면 규칙이 이긴다**(백엔드가 정책을 먼저 읽는다).
          //    여기 값은 규칙이 없는 품목에만 쓰인다.
          leadTimeDays: 2,
          targetCoverDays: 3,
          asOf: businessDate,
        },
        `order-recommendation-${crypto.randomUUID()}`,
      ),
    });
    if (outcome.kind !== 'applied') return;
    write.finish('발주안을 만들었습니다. 아직 아무 곳에도 주문하지 않았습니다.');
    setOnHandUnits('');
    setDailyUsageUnits('');
    setUnitCostKrw('');
    router.refresh();
  }

  if (!open) {
    return (
      <div className="actions">
        <button className="button secondary" type="button" disabled={!hydrated} onClick={() => setOpen(true)}>
          발주안 만들기
        </button>
      </div>
    );
  }

  const sending = write.sending;
  return (
    <section className="pending-wiring">
      <p className="pending-wiring-what">발주안 만들기</p>
      {write.phase.kind === 'done' && (
        <p className="reg-hint" role="status">
          {write.notice}
        </p>
      )}
      {write.phase.kind === 'blocked' && (
        <p className="shell-warn" role="status">
          {write.notice}
        </p>
      )}
      <div className="support-form">
        <label htmlFor="start-sku">어떤 품목</label>
        <select
          id="start-sku"
          value={effectiveSku}
          onChange={(event) => {
            setSku(event.target.value);
            setName(event.target.value);
          }}
        >
          {known.map((item) => (
            <option key={item.sku} value={item.sku}>
              {item.sku}
            </option>
          ))}
        </select>

        <label htmlFor="start-name">발주안에 적을 이름</label>
        <input
          id="start-name"
          type="text"
          value={effectiveName}
          onChange={(event) => setName(event.target.value)}
        />

        <label htmlFor="start-onhand">지금 남은 수량</label>
        <input
          id="start-onhand"
          type="text"
          inputMode="numeric"
          value={onHandUnits}
          onChange={(event) => setOnHandUnits(event.target.value)}
        />

        <label htmlFor="start-usage">하루에 쓰는 양</label>
        <input
          id="start-usage"
          type="text"
          inputMode="decimal"
          value={dailyUsageUnits}
          onChange={(event) => setDailyUsageUnits(event.target.value)}
          placeholder="예) 6 또는 0.5"
        />

        <label htmlFor="start-cost">단위당 원가 (원)</label>
        <input
          id="start-cost"
          type="text"
          inputMode="numeric"
          value={unitCostKrw}
          onChange={(event) => setUnitCostKrw(event.target.value)}
        />
        {/* ⚠️ 재고 조회가 이 둘을 안 내려 준다는 사실을 숨기지 않는다. */}
        <p className="reg-hint">
          하루 사용량과 원가는 재고 조회에 담기지 않아 다시 여쭙습니다. 발주 규칙이 있는
          품목이면 묶음·최소 수량은 그 규칙을 따릅니다.
        </p>
      </div>
      {issues.length > 0 && <p className="reg-hint">{NEEDED} {issues[0]}</p>}
      <div className="actions">
        <button
          className="button"
          type="button"
          disabled={sending || issues.length > 0}
          onClick={submit}
        >
          {sending ? '만드는 중…' : '발주안 만들기'}
        </button>
      </div>
    </section>
  );
}
