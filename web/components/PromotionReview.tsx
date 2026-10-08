'use client';

import { useCallback, useEffect, useState } from 'react';

import {
  decisionBody,
  loadOutcome,
  parsePromotions,
  promotionSentence,
  RECORD_ONLY_NOTE,
  STATUS_LABELS,
  type PromotionRow,
  type PromotionsView,
} from '@/lib/promotions';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 자율도 승급 검토함 — *"이 일을 에이전트에게 더 맡길까요?"* (`PLAN_61` P8.3/8.4).
 *
 * ## 🔴 이 숫자에 갈 곳이 없었다
 *
 * 대시보드가 **승급 대기 N** 을 두 곳에서 보여 줬다(`SurfaceClient.tsx` — 2026-10-07 PLAN_70 GS-1 에서 삭제). 그 숫자는 진짜다
 * — 백엔드가 `promotion_proposals` 를 실제로 센다. 그런데 목록도, 결정 표면도 **0건**이라
 * 점주는 *"N 건이 당신을 기다립니다"* 를 읽고 아무 데도 갈 수 없었다.
 *
 * ## 🔒 점주가 정하는 것은 하나다
 *
 * 백엔드 DTO 는 `candidate_version`·`known_good_version`·`mutability_tier` 를 함께 준다.
 * 그것은 **우리가 무엇을 바꾸는지**의 이름이지 점주가 정하는 것의 이름이 아니다. 점주가
 * 정하는 것은 *"매번 확인할까, 맡길까"* 뿐이므로 화면은 그 한 가지만 묻는다.
 *
 * ⚠️ **레벨 숫자를 보여 주지 않는다.** `L2 → L3` 는 우리 어휘다. 문장을 짓는 것은
 *    `promotions.promotionSentence` 이고, 그 함수의 테스트가 `L[0-4]` 가 새어 나오지
 *    않는지를 지킨다.
 *
 * ## 🔴 지금은 승인이 기록만 된다고 **먼저** 말한다 (2026-10-08 PLAN_70 D-42)
 *
 * 승인이 쓰는 `autonomy_state` 를 읽는 코드가 없어서, 맡기기로 해도 에이전트가 사람 확인 없이
 * 판단하는 범위는 바뀌지 않는다. 화면이 "맡깁니다", "켠 뒤에도 되돌릴 수 있습니다" 라고 말하면
 * 점주는 이미 위임이 시작된 줄 안다. 그래서 행마다 `RECORD_ONLY_NOTE` 를 함께 보여 준다.
 * 종전에 이 자리에 있던 "되돌릴 수 있다" 는 안심은 켜지는 것이 없으므로 근거가 없어 뺐다.
 */

type Load =
  | { readonly kind: 'loading' }
  /** 🔴 문장을 화면이 짓지 않는다 — `loadOutcome` 이 **영구/일시**를 갈라 준다. */
  | { readonly kind: 'blocked'; readonly text: string }
  | { readonly kind: 'ok'; readonly view: PromotionsView };

const UNREADABLE = '불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
const TITLE = '에이전트에게 맡기기';

export function PromotionReview() {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const write = useWriteAction({ envelope: 'bare', subject: WRITE_SUBJECTS.autonomy });

  const reload = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await fetch('/api/promotions', { signal });
      const payload: unknown = await response.json().catch(() => null);
      if (signal?.aborted) return;
      const outcome = loadOutcome(response.status, payload);
      if (outcome.kind !== 'ok') {
        setLoad({ kind: 'blocked', text: outcome.message });
        return;
      }
      setLoad({ kind: 'ok', view: parsePromotions(payload) });
    } catch {
      // 🔒 네트워크 예외는 유일하게 "잠시 후" 가 옳은 경우다.
      if (!signal?.aborted) setLoad({ kind: 'blocked', text: UNREADABLE });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void reload(controller.signal);
    return () => controller.abort();
  }, [reload]);

  async function decide(row: PromotionRow, decision: 'approve' | 'reject', said: string) {
    const { outcome } = await write.send({
      url: `/api/promotions/${row.id}/decision`,
      action: `${decision}:${row.id}`,
      body: decisionBody(
        decision,
        decision === 'approve'
          ? `${row.capabilityLabel} 을 더 맡기기로 했습니다.`
          : `${row.capabilityLabel} 은 아직 매번 확인하겠습니다.`,
      ),
    });
    if (outcome.kind !== 'applied') return;
    write.finish(said);
    // 🔒 결정 뒤에는 **다시 읽는다.** 화면이 스스로 상태를 지어내면 무엇이 기다리는
    //    중인지 정하는 규칙이 화면에도 한 벌 생긴다.
    await reload();
  }

  if (load.kind === 'loading') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">{TITLE}</h2>
        {/* 🔒 `aria-busy` 는 **이 문장을 든 요소**가 진다 — 조상에만 달면 스크린리더가
            그 사실을 못 잇는다(`live-region.test.ts` 가 그것을 잡는다). */}
        <p className="reg-hint" role="status" aria-busy="true">
          맡기는 범위를 불러오는 중입니다.
        </p>
      </section>
    );
  }
  if (load.kind === 'blocked') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">{TITLE}</h2>
        {/* 🔒 **영구 차단에는 "잠시 후" 가 없다** — `loadOutcome` 이 갈랐다.
            `role="status"` — 조회 뒤에 나타나는 문구다. */}
        <p className="shell-warn" role="status">
          {load.text}
        </p>
      </section>
    );
  }

  const { pending, decided } = load.view;

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">{TITLE}</h2>
        {write.notice && (
          <p className="shell-warn" role="status">
            {write.notice}
          </p>
        )}
        {pending.length === 0 ? (
          /* 🔴 물을 것이 없는 것은 **정상 상태**다 — 오류처럼 그리면 고장으로 읽힌다. */
          <p className="reg-hint">
            지금 정할 것이 없습니다. 에이전트가 충분히 잘하게 되면 여기서 물어봅니다.
          </p>
        ) : (
          <ul className="kv-list">
            {pending.map((row) => (
              <li key={row.id} className="support-form" data-promotion={row.id}>
                <p className="section-title">{row.capabilityLabel}</p>
                <p className="reg-hint">{promotionSentence(row)}</p>
                <p className="reg-hint">{RECORD_ONLY_NOTE}</p>
                <div className="actions">
                  <button
                    type="button"
                    className="button"
                    disabled={write.sending}
                    onClick={() => void decide(row, 'approve', '맡기기로 했습니다.')}
                  >
                    맡길게요
                  </button>
                  <button
                    type="button"
                    className="button secondary"
                    disabled={write.sending}
                    onClick={() => void decide(row, 'reject', '계속 확인하기로 했습니다.')}
                  >
                    계속 확인할게요
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">지금까지 정한 것</h2>
        {decided.length === 0 ? (
          <p className="reg-hint">아직 정한 것이 없습니다.</p>
        ) : (
          <>
            <p className="reg-hint">{RECORD_ONLY_NOTE}</p>
            <ul className="kv-list">
              {decided.map((row) => (
                <li key={row.id} data-promotion-decided={row.id}>
                  <span>{row.capabilityLabel}</span>
                  {' — '}
                  <span>{STATUS_LABELS[row.status]}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </>
  );
}
