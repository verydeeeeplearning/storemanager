'use client';

import { useCallback, useEffect, useState } from 'react';

import { BOUNDARY } from '@/lib/hint-glyph';
import {
  decisionBody,
  isProvisional,
  loadOutcome,
  observationSentence,
  parseStandardsView,
  PROVISIONAL_BADGE,
  sourceSentence,
  type StandardsView,
  type StandardTarget,
} from '@/lib/standards';
import { useWriteAction } from '@/lib/use-write-action';
import { WRITE_SUBJECTS } from '@/lib/write-action';

/**
 * 기준 확인 — **한 번에 한 문장만 묻는다** (`PLAN_61` P6.4/6.6/6.13).
 *
 * ## 🔴 이것이 빈 폼을 피하는 방법이다
 *
 * 기준이 0인 매장에 *"기준을 입력하세요"* 를 내밀면 그 폼은 안 채워진다. 그래서 우리가
 * 먼저 업종 기본값을 심고 관측으로 다듬은 다음, **한 문장만** 묻는다 —
 * *"지난 30일 동안 24번을 봤습니다. 맞나요?"*
 *
 * 🥇 **다섯 개를 한꺼번에 내면 그것이 곧 빈 폼이다.** 목록은 *"나중에 다 해야 하는 일"*
 *    로 읽히고, 한 장은 *"지금 한 번 누르면 되는 일"* 로 읽힌다. 그래서 카드는 언제나
 *    하나이고, 어느 하나인지는 백엔드(도메인)가 정한다.
 *
 * ## 🔒 세 버튼의 뜻이 서로 다르다
 *
 *     ✓ 맞아요            확인 — M1 → **M2**. 그때부터 제품이 이 기준으로 막을 수 있다
 *     ✗ 우리와 안 맞아요   거절 — 성숙도는 그대로. 한동안 다시 묻지 않는다
 *     나중에               넘김 — 서버에 아무것도 남기지 않는다. 다음에 다시 나온다
 *
 * 🔴 *"나중에"* 를 거절로 보내면 안 된다. 한 번 넘긴 것이 *"우리 매장과 안 맞는다"* 로
 *    기록되면, 점주는 자기가 하지 않은 판단을 자기가 한 것으로 갖게 된다.
 *
 * ## 🔒 확인한 기준을 **되돌릴 수 있어야** 한다
 *
 * 철회가 없으면 잘못 누른 ✓ 하나가 영업을 막고 그것을 풀 방법이 제품에 없다. 그래서
 * 아래 목록은 확인된 줄에 되돌리기를 함께 놓는다.
 */

type Load =
  | { readonly kind: 'loading' }
  | { readonly kind: 'nostore' }
  /** 🔴 문장을 화면이 짓지 않는다 — `loadOutcome` 이 **영구/일시**를 갈라 준다. */
  | { readonly kind: 'blocked'; readonly text: string }
  | { readonly kind: 'ok'; readonly view: StandardsView };

const UNREADABLE = '기준을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';

type Decision = 'confirm' | 'decline' | 'withdraw';

export function StandardConfirmation({ storeId }: { readonly storeId: string | null }) {
  const [load, setLoad] = useState<Load>(storeId ? { kind: 'loading' } : { kind: 'nostore' });
  /** 🔒 *"나중에"* 는 **이 화면 안에서만** 접는다 — 서버에 판단을 남기지 않는다. */
  const [skipped, setSkipped] = useState<readonly string[]>([]);
  const write = useWriteAction({ envelope: 'bare', subject: WRITE_SUBJECTS.standard });

  const reload = useCallback(async (store: string, signal?: AbortSignal) => {
    try {
      const response = await fetch(`/api/standards?storeId=${encodeURIComponent(store)}`, {
        signal,
      });
      const payload: unknown = await response.json().catch(() => null);
      if (signal?.aborted) return;
      const outcome = loadOutcome(response.status, payload);
      if (outcome.kind !== 'ok') {
        setLoad({ kind: 'blocked', text: outcome.message });
        return;
      }
      const view = parseStandardsView(payload);
      // 🔒 모양이 아닌 응답은 **일시 장애**로 말한다 — 빈 목록으로 접으면 "기준이 없다" 와
      //    구별되지 않는다.
      setLoad(view === null ? { kind: 'blocked', text: UNREADABLE } : { kind: 'ok', view });
    } catch {
      // 🔒 네트워크 예외는 유일하게 "잠시 후" 가 옳은 경우다.
      if (!signal?.aborted) setLoad({ kind: 'blocked', text: UNREADABLE });
    }
  }, []);

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void reload(storeId, controller.signal);
    return () => controller.abort();
  }, [reload, storeId]);

  async function decide(target: StandardTarget & { itemId: string }, decision: Decision, said: string) {
    if (!storeId) return;
    const body = decisionBody({ storeId, target });
    if (!body) {
      write.block('이 기준을 가리키는 정보가 온전하지 않습니다. 화면을 새로 고쳐 주세요.');
      return;
    }
    const { outcome } = await write.send({
      url: `/api/standards/${decision}`,
      action: `${decision}:${target.itemId}`,
      body,
    });
    if (outcome.kind !== 'applied') return;
    write.finish(said);
    // 🔒 결정 뒤에는 **다시 읽는다.** 화면이 스스로 상태를 지어내면, 다음 카드가 무엇인지
    //    정하는 규칙이 화면에도 한 벌 생긴다.
    await reload(storeId);
  }

  if (load.kind === 'nostore') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">기준 확인</h2>
        <p className="shell-warn">
          소속된 매장이 없어 기준을 확인할 수 없습니다. 매장에 배정된 뒤 다시 열어 주세요.
        </p>
      </section>
    );
  }
  if (load.kind === 'loading') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">기준 확인</h2>
        {/* 🔒 `aria-busy` 는 **이 문장을 든 요소**가 진다 — 정지한 회색 한 줄은
            "멈췄다" 로도 읽힌다. 조상에만 달면 스크린리더가 그 사실을 못 잇는다. */}
        <p className="reg-hint" role="status" aria-busy="true">
          이 매장의 기준을 불러오는 중입니다.
        </p>
      </section>
    );
  }
  if (load.kind === 'blocked') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">기준 확인</h2>
        {/* 🔒 "비어 있다" 로 접지 않는다 — 불러오지 못한 것과 기준이 없는 것은 다르다.
            그리고 **영구 차단에는 "잠시 후" 가 없다**(`loadOutcome` 이 갈랐다).
            🔒 `role="status"` — 조회 뒤에 **나타나는** 문구다. live 영역 밖이면 화면을
               보지 않는 사용자에게는 아무 일도 일어나지 않은 것이 된다. */}
        <p className="shell-warn" role="status">
          {load.text}
        </p>
      </section>
    );
  }

  const { card, standards } = load.view;
  const asking = card && !skipped.includes(card.itemId) ? card : null;

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">이 기준이 맞나요?</h2>
        {write.notice && (
          <p className="shell-warn" role="status">
            {write.notice}
          </p>
        )}
        {asking === null ? (
          /* 🔴 물을 것이 없는 것은 **정상 상태**다 — 오류처럼 그리면 고장으로 읽힌다. */
          <p className="reg-hint">지금 확인할 기준이 없습니다. 새 기준이 생기면 여기서 묻습니다.</p>
        ) : (
          <div className="support-form" data-standard-card={asking.itemId}>
            <p className="section-title">{asking.label}</p>
            {asking.observation && (
              <p className="reg-hint">{observationSentence(asking.observation)}</p>
            )}
            <p className="reg-hint">
              {sourceSentence({
                defaultSource: asking.defaultSource,
                hasObservation: asking.observation !== null,
              })}
            </p>
            {asking.missCount > 0 && (
              <p className="reg-hint">최근 {asking.missCount}번 빠뜨렸습니다.</p>
            )}
            {/* 🔒 확인이 무엇을 켜는지 먼저 말한다 — ✓ 는 저장이 아니라 권한 발급이다. */}
            <p className="ops-boundary">
              {BOUNDARY} 확인하면 이 기준으로 알림이 가고, 어긋난 회차를 예외로 표시합니다.
            </p>
            <div className="actions">
              <button
                className="button"
                type="button"
                disabled={write.sending}
                onClick={() => void decide(asking, 'confirm', '기준으로 확인했습니다.')}
              >
                맞아요
              </button>
              <button
                className="button secondary"
                type="button"
                disabled={write.sending}
                onClick={() =>
                  void decide(asking, 'decline', '이 기준은 쓰지 않기로 했습니다.')
                }
              >
                우리 매장과 안 맞아요
              </button>
              <button
                className="button secondary"
                type="button"
                disabled={write.sending}
                onClick={() => {
                  setSkipped([...skipped, asking.itemId]);
                  write.reset();
                }}
              >
                나중에
              </button>
            </div>
          </div>
        )}
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">이 매장의 기준</h2>
        {standards.length === 0 ? (
          <p className="reg-hint">아직 이 매장에 기준이 없습니다.</p>
        ) : (
          <ul className="kv-list">
            {standards.map((row) => (
              <li
                key={row.itemId}
                className="kv"
                data-standard-item={row.itemId}
                data-provisional={String(isProvisional(row))}
              >
                <span className="kv-k">
                  {row.label}
                  {/* 🔒 확인 전에만 붙는다. 모든 줄에 붙으면 표시가 장식이 되고, 그러면
                      "우리가 지어낸 값" 과 "점주가 정한 값" 이 화면에서 같아진다. */}
                  {isProvisional(row) && (
                    <span className="state-badge state-badge--wait">{PROVISIONAL_BADGE}</span>
                  )}
                </span>
                <span className="kv-v">
                  {sourceSentence(row)}
                  {row.confirmed && (
                    <button
                      className="button secondary"
                      type="button"
                      disabled={write.sending}
                      onClick={() => void decide(row, 'withdraw', '확인을 되돌렸습니다.')}
                    >
                      되돌리기
                    </button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
