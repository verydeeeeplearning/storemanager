'use client';

import { useCallback, useEffect, useState } from 'react';

import { useDraft } from '@/lib/use-draft';

import { pickDefaultStore } from '@/lib/staff-store';
import {
  MESSAGE_MAX,
  SUBJECT_MAX,
  inquiryDestination,
  inquiryDraftIssues,
  inquiryOutcome,
  inquiryOutcomeCopy,
  parseInquiryList,
  roleLabel,
  type InquiryOutcome,
  type InquiryThread,
} from '@/lib/support-inquiry';

/**
 * `G3` 고객지원·문의 본문 — 점주(`/support`)와 직원(`/work/support`)이 **같은 코드**를 쓴다.
 *
 * 🔒 **두 벌로 쓰지 않는다.** 같은 값을 만드는 경로가 둘이면 테스트는 대개 한쪽만 타고,
 *    그중 하나는 반드시 403 을 빈 목록으로 접는다([[upsert-tests-half-the-code]]).
 *    다른 것은 **매장을 고르는 방식뿐**이라 그것만 주입받는다.
 *
 * 🔒 **수신자 선택 UI 를 만들지 않는다.** 백엔드 `_inquiry_target` 이 역할로 정한다 —
 *    고르게 해 놓고 서버가 무시하면 사용자는 고른 적 없는 곳으로 갔다고 느낀다.
 *    대신 **어디로 가는지 알려만 준다.**
 */

type Load =
  | { kind: 'loading' }
  | { kind: 'nostore' }
  | { kind: 'failed' }
  | { kind: 'denied' }
  | { kind: 'ok'; threads: InquiryThread[] };

export function SupportInquiry({
  role,
  actorId,
  storeId: fixedStoreId = null,
}: {
  role: string;
  /** 검증된 세션의 actor. 🔒 목록에서 "내 것"을 가르는 유일한 근거다. */
  actorId: string | null;
  /** 점주 셸은 `E0` 스위처가 고른 매장을 넘긴다. 직원 셸은 `null` → 스스로 고른다. */
  storeId?: string | null;
}) {
  const [storeId, setStoreId] = useState<string | null>(fixedStoreId);
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  /*
    🔴 **적던 문의가 새로고침·뒤로가기에 아무 경고 없이 사라졌다** (리뷰 A-16).
       본문은 자유 서술이라 길게 적은 것을 통째로 잃는다. 나가기 전 확인도 없었다.
    🔒 묻지 않고 **잃지 않게** 만든다 — `beforeunload` 는 SPA 뒤로가기에 걸리지도 않고,
       띄우는 문구도 브라우저가 정한다.
  */
  const [subject, setSubject, clearSubject] = useDraft('support:subject');
  const [message, setMessage, clearMessage] = useDraft('support:message');
  const [sending, setSending] = useState(false);
  const [outcome, setOutcome] = useState<InquiryOutcome | null>(null);

  const destination = inquiryDestination(role);

  useEffect(() => {
    if (fixedStoreId) return;
    const controller = new AbortController();
    fetch('/api/stores', { cache: 'no-store', signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error('stores');
        return response.json();
      })
      .then((payload) => {
        const preferred = pickDefaultStore(payload);
        // 🔒 매장 0건은 장애가 아니다 — 아래 `catch` 와 다른 상태로 둔다.
        if (!preferred) setLoad({ kind: 'nostore' });
        setStoreId(preferred);
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ kind: 'failed' });
      });
    return () => controller.abort();
  }, [fixedStoreId]);

  const loadThreads = useCallback(
    async (store: string, signal?: AbortSignal) => {
      try {
        const response = await fetch(
          `/api/inquiries?storeId=${encodeURIComponent(store)}`,
          { cache: 'no-store', signal },
        );
        if (signal?.aborted) return;
        // 🔒 403 은 "문의가 없다" 가 아니다 — 이 매장에서 쓸 수 없다는 뜻이다.
        if (response.status === 403) {
          setLoad({ kind: 'denied' });
          return;
        }
        if (!response.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const threads = parseInquiryList(await response.json().catch(() => null), actorId);
        if (signal?.aborted) return;
        setLoad(threads === null ? { kind: 'failed' } : { kind: 'ok', threads });
      } catch {
        if (!signal?.aborted) setLoad({ kind: 'failed' });
      }
    },
    [actorId],
  );

  useEffect(() => {
    if (!storeId) return;
    const controller = new AbortController();
    void loadThreads(storeId, controller.signal);
    return () => controller.abort();
  }, [loadThreads, storeId]);

  const issues = inquiryDraftIssues({ subject, message });
  const canSend = Boolean(storeId) && issues.length === 0 && !sending;

  async function send() {
    if (!storeId || !canSend) return;
    setSending(true);
    setOutcome(null);
    try {
      const response = await fetch('/api/inquiries', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ storeId, subject: subject.trim(), message: message.trim() }),
      });
      const result = inquiryOutcome(
        response.status,
        await response.json().catch(() => null),
      );
      setOutcome(result);
      if (result.kind === 'sent') {
        // 🔒 보낸 글은 임시 보관에서도 지운다 — 안 지우면 다음 방문에 되살아나
        //    두 번 보낸 것처럼 보인다.
        clearSubject();
        clearMessage();
        await loadThreads(storeId);
      }
    } catch {
      setOutcome({ kind: 'failed' });
    } finally {
      setSending(false);
    }
  }

  const copy = outcome ? inquiryOutcomeCopy(outcome) : null;

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">문의하기</h2>
        {destination ? (
          <p className="reg-hint">
            보낸 문의는 <strong>{destination}</strong>에게 전달됩니다.
          </p>
        ) : (
          /* 🔒 목적지를 모를 때는 지어내지 않는다 — 틀린 안내가 안내 없음보다 나쁘다. */
          <p className="reg-hint">문의는 담당자에게 전달됩니다.</p>
        )}

        {load.kind === 'nostore' ? (
          <p className="shell-warn">
            소속된 매장이 없어 문의를 보낼 수 없습니다. 매장에 배정된 뒤 다시 시도해 주세요.
          </p>
        ) : (
          <div className="support-form">
            <label htmlFor="inquiry-subject">제목</label>
            <input
              id="inquiry-subject"
              value={subject}
              maxLength={SUBJECT_MAX}
              onChange={(event) => setSubject(event.target.value)}
              placeholder="예) 근태 정정이 반영되지 않습니다"
            />

            <label htmlFor="inquiry-message">문의 내용</label>
            <textarea
              id="inquiry-message"
              rows={6}
              value={message}
              maxLength={MESSAGE_MAX}
              onChange={(event) => setMessage(event.target.value)}
              placeholder="언제, 어느 화면에서, 무엇을 하려 했는지 적어 주시면 빠르게 확인할 수 있습니다."
            />

            {/*
              🔒 무엇이 부족한지 말한다. 버튼만 잠그면 사용자는 이유를 모른다.
              🔴 **그런데 `subject + message !== ''` 조건이 그 말을 처음에만 감췄다** —
                 폼을 막 연 사람은 버튼이 비활성인 것만 보고 사유는 못 봤다. 리뷰 A-12 가
                 잰 것이 정확히 그 순간이다(*"빈 폼 → disabled, 제목만 → disabled, 두 단계의
                 안내가 동일"*). 사용자가 가장 모르는 시점에 안내가 없었다.
              🔒 그리고 `aria-describedby` 로 **버튼에 잇는다** — 옆에 글자가 있는 것과
                 그 글자가 이 버튼의 설명인 것은 다른 사실이고, 낭독기는 후자만 읽는다.
            */}
            {issues.length > 0 ? (
              <ul className="support-issues" id="support-send-issues">
                {issues.map((issue) => (
                  <li key={issue}>{issue}</li>
                ))}
              </ul>
            ) : null}

            <div className="actions">
              <button
                className="button"
                type="button"
                disabled={!canSend}
                aria-describedby={issues.length > 0 ? 'support-send-issues' : undefined}
                data-busy={sending ? 'true' : undefined}
                onClick={() => void send()}
              >
                {sending ? '보내는 중…' : '문의 보내기'}
              </button>
            </div>

            {copy ? (
              <p className={copy.tone === 'good' ? 'reg-hint' : 'shell-warn'} role="status">
                {copy.text}
              </p>
            ) : null}
          </div>
        )}
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">문의 내역</h2>
        {load.kind === 'loading' ? (
          <p className="surface-state--busy" role="status" aria-busy="true">문의 내역을 불러오는 중입니다.</p>
        ) : load.kind === 'denied' ? (
          <p className="shell-warn">
            이 매장의 문의를 볼 권한이 없습니다. 선택한 매장을 확인해 주세요.
          </p>
        ) : load.kind === 'failed' ? (
          /* 🔒 "못 읽음"과 "없음"을 같게 그리지 않는다 — 보낸 문의가 사라진 것으로 보인다. */
          <p className="shell-warn">
            문의 내역을 불러오지 못했습니다. 내역이 없는 것이 아니라 확인하지 못한 것입니다.
          </p>
        ) : load.kind === 'nostore' ? (
          <p className="reg-hint">매장 배정 후 이용할 수 있습니다.</p>
        ) : load.threads.length === 0 ? (
          <p className="reg-hint">아직 보낸 문의가 없습니다.</p>
        ) : (
          <ul className="gate-list">
            {load.threads.map((thread) => (
              <li className="gate-row" key={thread.id}>
                <div className="support-thread">
                  <b>{thread.subject}</b>
                  {/* 🔒 목록에는 **내 역할 앞으로 온 남의 문의도** 섞여 온다
                      (`list_inquiries` 가 `actor_id=나 OR to_role=내 역할`). 방향을 안
                      적으면 점주가 자기가 쓴 적 없는 문의를 보고 혼란스러워한다. */}
                  <span>
                    {thread.mine
                      ? `내가 보냄 → ${roleLabel(thread.toRole)}`
                      : `${roleLabel(thread.fromRole)} 문의`}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
        {/* 🔒 답변 열람·회신은 아직 없다. 있는 척하지 않는다 — `list_inquiries` 는 스레드
            메타만 주고 단건 조회 엔드포인트가 없다. */}
        <p className="reg-hint">
          답변 내용 보기와 회신은 준비 중입니다. 급한 건은 점주에게 직접 연락해 주세요.
        </p>
      </section>
    </>
  );
}
