'use client';

import { useRouter } from 'next/navigation';
import { type FormEvent, useState } from 'react';

import {
  type Blocker,
  entryFailureMessage,
  menuCostBlockers,
  menuCostBody,
  mergeBlockers,
  salesBlockers,
  salesBody,
  salesIdempotencyKey,
} from '@/lib/margin-entry';

/**
 * 매출·원가 **직접 입력** (PLAN_54 C2 Phase 4 · `W-MARGIN` 보조).
 *
 * 🔴 마진 화면의 빈 상태는 오래 *"POS 연동 또는 직접 입력"* 이라 말했는데, **직접
 *    입력하는 경로가 제품에 없었다.** 백엔드에도 없었다(C2 Phase 3 에서 만들었다).
 *    빈 상태가 권하는 길이 막혀 있으면 그건 안내가 아니라 막다른 길이다.
 *
 * 🔒 **원가와 판매량을 한 화면에서 받는다.** 둘 중 하나만 있으면 마진은 여전히
 *    계산되지 않는다 — 나눠 두면 점주는 하나를 넣고 화면이 안 열리는 것을 본다.
 *
 * 🔒 **막힌 이유를 글자로 말한다.** 버튼만 비활성으로 두면 무엇이 모자란지 모른 채
 *    화면을 떠난다(`ConsentTermsForm` 이 쓰는 것과 같은 규칙).
 */

type Submit =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'done'; message: string }
  | { kind: 'failed'; message: string };

function BlockerList({ blockers }: { blockers: Blocker[] }) {
  if (blockers.length === 0) return null;
  return (
    <ul className="gate-list">
      {blockers.map((blocker) => (
        <li key={blocker.field} className="gate-row" data-unlocked={false}>
          <span className="reg-hint">🔒 {blocker.reason}</span>
        </li>
      ))}
    </ul>
  );
}

export function MarginEntryForm({
  storeId,
  businessDate,
}: {
  storeId: string;
  businessDate: string;
}) {
  const router = useRouter();
  const [menuId, setMenuId] = useState('');
  const [name, setName] = useState('');
  const [unitCost, setUnitCost] = useState('');
  const [sellPrice, setSellPrice] = useState('');
  const [units, setUnits] = useState('');
  const [submit, setSubmit] = useState<Submit>({ kind: 'idle' });

  const costDraft = { menuId, name, unitCost, sellPrice };
  const salesDraft = { menuId, units };
  // 🔒 두 판정이 **둘 다** `menuId` 를 본다. 이어 붙이면 같은 칸을 두 번 지적한다.
  const blockers = mergeBlockers(menuCostBlockers(costDraft), salesBlockers(salesDraft));
  const sending = submit.kind === 'sending';

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cost = menuCostBody(costDraft, storeId, businessDate);
    const sale = salesBody(
      salesDraft,
      storeId,
      businessDate,
      salesIdempotencyKey(storeId, businessDate, menuId),
    );
    if (!cost || !sale || sending) return;

    setSubmit({ kind: 'sending' });
    try {
      // 🔒 **원가를 먼저 보낸다.** 판매량만 들어가면 그 메뉴는 `요건 미충족`(원가 없음)
      //    으로 목록에서 빠지고, 점주는 자기가 방금 넣은 메뉴가 사라진 것을 본다.
      const costResponse = await fetch('/api/finance/menu-costs', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(cost),
      });
      if (!costResponse.ok) {
        setSubmit({ kind: 'failed', message: entryFailureMessage(costResponse.status) });
        return;
      }
      const salesResponse = await fetch('/api/finance/sales-entries', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(sale),
      });
      if (!salesResponse.ok) {
        setSubmit({ kind: 'failed', message: entryFailureMessage(salesResponse.status) });
        return;
      }
      setSubmit({ kind: 'done', message: `${name} 판매 ${units}개를 기록했습니다.` });
      setMenuId('');
      setName('');
      setUnitCost('');
      setSellPrice('');
      setUnits('');
      // 🔒 저장했으면 **숫자가 바뀐 화면**을 보여준다. 저장만 알리고 옛 화면을 두면
      //    반영됐는지 확인하려고 한 번 더 누르게 된다.
      router.refresh();
    } catch {
      setSubmit({ kind: 'failed', message: '저장하지 못했습니다. 연결을 확인해 주세요.' });
    }
  }

  return (
    <section className="pending-wiring" aria-labelledby="margin-entry-title">
      <h2 id="margin-entry-title" className="pending-wiring-what">
        직접 입력
      </h2>
      <p className="reg-hint">
        POS 를 연결하지 않았다면 여기에 오늘 판매를 적어 주세요. 적는 즉시 마진이 계산됩니다.
      </p>
      <form onSubmit={send}>
        <div className="field">
          <label htmlFor="entry-menu-id">메뉴 코드</label>
          <input
            id="entry-menu-id"
            value={menuId}
            maxLength={200}
            onChange={(event) => setMenuId(event.target.value)}
            disabled={sending}
          />
        </div>
        <div className="field">
          <label htmlFor="entry-name">메뉴 이름</label>
          <input
            id="entry-name"
            value={name}
            maxLength={200}
            onChange={(event) => setName(event.target.value)}
            disabled={sending}
          />
        </div>
        <div className="field">
          <label htmlFor="entry-sell-price">판매가 (원)</label>
          <input
            id="entry-sell-price"
            inputMode="numeric"
            value={sellPrice}
            onChange={(event) => setSellPrice(event.target.value)}
            disabled={sending}
          />
        </div>
        <div className="field">
          <label htmlFor="entry-unit-cost">한 개당 재료비 (원)</label>
          <input
            id="entry-unit-cost"
            inputMode="numeric"
            value={unitCost}
            onChange={(event) => setUnitCost(event.target.value)}
            disabled={sending}
          />
        </div>
        <div className="field">
          <label htmlFor="entry-units">오늘 판매 수량</label>
          <input
            id="entry-units"
            inputMode="numeric"
            value={units}
            onChange={(event) => setUnits(event.target.value)}
            disabled={sending}
          />
        </div>

        {/* 🔒 무엇이 모자란지 말한다 — 버튼만 잠그면 사용자는 이유를 모른다. */}
        <BlockerList blockers={blockers} />

        <button type="submit" disabled={blockers.length > 0 || sending}>
          {sending ? '저장하는 중…' : '저장하고 마진 다시 계산'}
        </button>
        {submit.kind === 'done' && (
          <p className="reg-hint" role="status">
            {submit.message}
          </p>
        )}
        {submit.kind === 'failed' && (
          <p className="reg-hint" role="alert">
            {submit.message}
          </p>
        )}
      </form>
      <p className="reg-hint">
        직접 입력한 자료는 POS 자료와 구분해 기록되고, 화면의 자료 충실도에 그대로 반영됩니다.
      </p>
    </section>
  );
}
