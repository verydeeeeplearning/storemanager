'use client';

import { NEEDED } from '@/lib/hint-glyph';
import { useRouter } from 'next/navigation';
import { type FormEvent, useState } from 'react';

import { useUnsavedGuard } from '@/lib/use-unsaved-guard';

import {
  type Blocker,
  entryFailureMessage,
  type FixedCostDraft,
  fixedCostBlockers,
  fixedCostBody,
  menuCostBlockers,
  menuCostBody,
  mergeBlockers,
  salesBlockers,
  salesBody,
  salesIdempotencyKey,
  variableCostBlockers,
  variableCostBody,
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
 *
 * 🔴 **변동비 세 칸은 선택이다** (PLAN_56 Phase 3). 비워 두면 아무것도 보내지 않는다 —
 *    0으로 채워 보내면 *"포장비가 안 드는 메뉴"* 라는 없는 사실이 저장되고, 그 화면의
 *    공헌이익은 실제보다 커진다. 하나라도 적으면 나머지도 요구한다(안 드는 항목은 `0`).
 */

type Submit =
  | { kind: 'idle' }
  | { kind: 'sending' }
  | { kind: 'done'; message: string }
  | { kind: 'failed'; message: string };

function BlockerList({ blockers, id }: { blockers: Blocker[]; id: string }) {
  if (blockers.length === 0) return null;
  return (
    /* 🔒 id 를 달아 버튼이 `aria-describedby` 로 가리킬 수 있게 한다 — 옆에 글자가 있는
       것과 그 글자가 이 버튼의 설명인 것은 다른 사실이다(리뷰 B-09·A-13). */
    <ul className="gate-list" id={id}>
      {blockers.map((blocker) => (
        <li key={blocker.field} className="gate-row" data-unlocked={false}>
          <span className="reg-hint">{NEEDED} {blocker.reason}</span>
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
  const [packaging, setPackaging] = useState('');
  const [supplies, setSupplies] = useState('');
  const [other, setOther] = useState('');
  const [submit, setSubmit] = useState<Submit>({ kind: 'idle' });

  const costDraft = { menuId, name, unitCost, sellPrice };
  const salesDraft = { menuId, units };
  const variableDraft = { packaging, supplies, other };
  // 🔒 두 판정이 **둘 다** `menuId` 를 본다. 이어 붙이면 같은 칸을 두 번 지적한다.
  const blockers = mergeBlockers(
    menuCostBlockers(costDraft),
    salesBlockers(salesDraft),
    variableCostBlockers(variableDraft),
  );
  const sending = submit.kind === 'sending';
  /*
    🔴 **채운 것이 새로고침에 아무 경고 없이 사라졌다** (리뷰 A-16).
    🔒 여기서는 **보관하지 않고 묻는다** — 되살아난 금액은 오늘 값처럼 보이고, 그대로
       제출하면 틀린 마진이 기록된다. 다시 쓰는 비용보다 조용히 틀리는 비용이 크다.
  */
  useUnsavedGuard(
    !sending
      && Boolean(menuId || name || unitCost || sellPrice || units || packaging || supplies || other),
  );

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
      /*
        🔴 **안 적었으면 안 보낸다.** `variableCostBody` 가 `null` 을 내는 것이
           *"이번엔 변동비를 안 적었다"* 이고, 그때 0원 행을 심으면 그 메뉴는 영영
           "포장비가 안 드는 메뉴" 가 된다.
      */
      const variable = variableCostBody(variableDraft, menuId, storeId, businessDate);
      if (variable) {
        const variableResponse = await fetch('/api/finance/menu-variable-costs', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(variable),
        });
        if (!variableResponse.ok) {
          setSubmit({ kind: 'failed', message: entryFailureMessage(variableResponse.status) });
          return;
        }
      }
      setSubmit({ kind: 'done', message: `${name} 판매 ${units}개를 기록했습니다.` });
      setMenuId('');
      setName('');
      setUnitCost('');
      setSellPrice('');
      setUnits('');
      setPackaging('');
      setSupplies('');
      setOther('');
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

        {/*
          🔴 **선택이라는 것을 화면이 말한다.** 필수 칸들 사이에 섞어 두면 점주는
             셋을 다 채워야 저장되는 줄 알고 멈춘다.
        */}
        <fieldset className="entry-optional">
          <legend>재료비 말고 더 나가는 돈 (선택)</legend>
          <p className="reg-hint">
            컵·뚜껑·홀더 같은 것을 적으면 공헌이익과 손익분기를 함께 계산합니다. 안 드는
            항목에는 0 을 적어 주세요.
          </p>
          <div className="field">
            <label htmlFor="entry-packaging">한 개당 포장비 (원)</label>
            <input
              id="entry-packaging"
              inputMode="numeric"
              value={packaging}
              onChange={(event) => setPackaging(event.target.value)}
              disabled={sending}
            />
          </div>
          <div className="field">
            <label htmlFor="entry-supplies">한 개당 부자재비 (원)</label>
            <input
              id="entry-supplies"
              inputMode="numeric"
              value={supplies}
              onChange={(event) => setSupplies(event.target.value)}
              disabled={sending}
            />
          </div>
          <div className="field">
            <label htmlFor="entry-other">한 개당 기타 변동비 (원)</label>
            <input
              id="entry-other"
              inputMode="numeric"
              value={other}
              onChange={(event) => setOther(event.target.value)}
              disabled={sending}
            />
          </div>
        </fieldset>

        {/* 🔒 무엇이 모자란지 말한다 — 버튼만 잠그면 사용자는 이유를 모른다. */}
        <BlockerList blockers={blockers} id="margin-entry-blockers" />

        <button
          className="button primary"
          type="submit"
          disabled={blockers.length > 0 || sending}
          aria-describedby={blockers.length > 0 ? 'margin-entry-blockers' : undefined}
          data-busy={sending ? 'true' : undefined}
        >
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
      <FixedCostForm storeId={storeId} businessDate={businessDate} />
    </section>
  );
}

/**
 * 매장 **월 고정비** 한 칸 (PLAN_56 Phase 3 · 항목 3.10).
 *
 * 🔴 이것이 없으면 *"얼마를 팔아야 남나"* 를 계산할 수 없다. 그리고 **0원으로
 *    대신하지 않는다** — 미신고를 0으로 그리면 손익분기가 0원이 되어 *"이미 흑자"* 다.
 *
 * 🔒 **메뉴 폼과 폼을 나눈다.** 고정비는 메뉴마다가 아니라 매장에 한 번 적는 값이라,
 *    같은 `<form>` 에 두면 메뉴를 적을 때마다 고정비가 새 이력으로 쌓인다.
 */
function FixedCostForm({
  storeId,
  businessDate,
}: {
  storeId: string;
  businessDate: string;
}) {
  const router = useRouter();
  const [monthly, setMonthly] = useState('');
  const [operatingDays, setOperatingDays] = useState('');
  const [submit, setSubmit] = useState<Submit>({ kind: 'idle' });

  const draft: FixedCostDraft = { monthly, operatingDays };
  const blockers = fixedCostBlockers(draft);
  const sending = submit.kind === 'sending';
  // 🔒 같은 이유로 여기도 보관이 아니라 경고다 (리뷰 A-16).
  useUnsavedGuard(!sending && Boolean(monthly || operatingDays));

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = fixedCostBody(draft, storeId, businessDate);
    if (!body || sending) return;

    setSubmit({ kind: 'sending' });
    try {
      const response = await fetch('/api/finance/store-fixed-costs', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        setSubmit({ kind: 'failed', message: entryFailureMessage(response.status) });
        return;
      }
      setSubmit({ kind: 'done', message: '월 고정비를 기록했습니다.' });
      setMonthly('');
      setOperatingDays('');
      router.refresh();
    } catch {
      setSubmit({ kind: 'failed', message: '저장하지 못했습니다. 연결을 확인해 주세요.' });
    }
  }

  return (
    <div className="entry-optional">
      <h3 id="fixed-cost-title" className="pending-wiring-what">
        월 고정비
      </h3>
      <p className="reg-hint">
        임대료·인건비·공과금을 합쳐 한 달에 얼마가 나가는지 적어 주세요. 하루 얼마를 팔면
        고정비까지 채우는지 계산합니다.
      </p>
      <form onSubmit={send} aria-labelledby="fixed-cost-title">
        <div className="field">
          <label htmlFor="entry-fixed-monthly">월 고정비 합계 (원)</label>
          <input
            id="entry-fixed-monthly"
            inputMode="numeric"
            value={monthly}
            onChange={(event) => setMonthly(event.target.value)}
            disabled={sending}
          />
        </div>
        <div className="field">
          <label htmlFor="entry-operating-days">한 달 영업일수 (선택)</label>
          <input
            id="entry-operating-days"
            inputMode="numeric"
            value={operatingDays}
            onChange={(event) => setOperatingDays(event.target.value)}
            disabled={sending}
          />
        </div>
        {/* 🔒 id 는 폼마다 달라야 한다 — 같은 화면에 둘이 그려지면 중복 id 가 되고,
            `aria-describedby` 는 **먼저 나온 것 하나**만 찾아 다른 폼의 사유를 읽는다. */}
        <BlockerList blockers={blockers} id="margin-fixed-blockers" />
        <button
          className="button primary"
          type="submit"
          disabled={blockers.length > 0 || sending}
          aria-describedby={blockers.length > 0 ? 'margin-fixed-blockers' : undefined}
          data-busy={sending ? 'true' : undefined}
        >
          {sending ? '저장하는 중…' : '고정비 저장'}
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
    </div>
  );
}
