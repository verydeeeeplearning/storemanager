'use client';

import { useCallback, useEffect, useState } from 'react';

import { canRevokeConsent, subjectLabel } from '@/lib/consent-scope';

/**
 * 동의 관리 — 데모 `W-CONSENT` 의 본문 (PLAN_49 M3).
 *
 * 🔒 **철회는 되돌릴 수 없는 방향으로만 그린다.** 이 화면에서 다시 "동의"를 만들 수 있게
 *    하면, 점주가 **직원 대신** 동의를 켜는 경로가 열린다. 목적별 동의의 주체는 본인이다.
 *    (BFF 의 `POST /api/consents` 는 본인 동의 기록용이며 여기서는 부르지 않는다.)
 *
 * 🔒 **실패를 빈 목록으로 떨어뜨리지 않는다.** "동의가 하나도 없다"로 읽히면 철회할 것이
 *    없는 상태와 구분되지 않는다 — 로드 실패는 별도 상태다.
 */

export type ConsentItem = {
  id: string;
  subject_id?: string;
  purpose: string;
  channel: string;
  version: string;
  status: string;
  recorded_at: string;
};

type Load =
  | { kind: 'loading' }
  | { kind: 'ok'; items: ConsentItem[] }
  | { kind: 'failed'; message: string };

/**
 * 🔒 **`B1a` 가입 동의 4종도 여기에 있어야 한다.** 빠지면 fallback 이 `purpose` 코드를
 *    그대로 내보내고(`service_terms`), 그것은 오류가 아니라 **누락**이라 어떤 테스트도
 *    잡지 못한다 — `/store` 가 점주에게 "F01" 을 보여 주던 것과 같은 형태다.
 */
const PURPOSE_LABEL: Record<string, string> = {
  attendance_tracking: '근무시간 · 출퇴근',
  location_verification: '위치 확인',
  photo_evidence: '사진 증빙',
  work_notifications: '근무 · 업무지시 알림',
  service_terms: '서비스 이용약관',
  privacy_collection: '개인정보 수집 · 이용',
  age_14_or_over: '만 14세 이상 확인',
  marketing_messages: '마케팅 정보 수신',
};

function isItem(value: unknown): value is ConsentItem {
  if (typeof value !== 'object' || value === null) return false;
  const item = value as Record<string, unknown>;
  if (item.subject_id !== undefined && typeof item.subject_id !== 'string') return false;
  return ['id', 'purpose', 'channel', 'version', 'status', 'recorded_at'].every(
    (key) => typeof item[key] === 'string',
  );
}

function parseItems(payload: unknown): ConsentItem[] | null {
  if (typeof payload !== 'object' || payload === null) return null;
  const items = (payload as { items?: unknown }).items;
  if (!Array.isArray(items) || !items.every(isItem)) return null;
  return items;
}

export function ConsentSurface({ viewerId }: { viewerId: string | null }) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [pending, setPending] = useState<string | null>(null);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    let response: Response;
    try {
      response = await fetch('/api/consents', { cache: 'no-store', signal });
    } catch {
      setLoad({ kind: 'failed', message: '동의 기록을 불러오지 못했습니다.' });
      return;
    }
    const items = parseItems(await response.json().catch(() => null));
    if (!response.ok || items === null) {
      setLoad({ kind: 'failed', message: '동의 기록을 불러오지 못했습니다.' });
      return;
    }
    setLoad({ kind: 'ok', items });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  async function revoke(consentId: string) {
    setPending(consentId);
    try {
      const response = await fetch('/api/consents', {
        method: 'DELETE',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ consentId }),
      });
      if (!response.ok) {
        setLoad({ kind: 'failed', message: '철회를 처리하지 못했습니다.' });
        return;
      }
      await refresh();
    } catch {
      setLoad({ kind: 'failed', message: '철회를 처리하지 못했습니다.' });
    } finally {
      setPending(null);
    }
  }

  if (load.kind === 'loading') {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">동의 기록을 불러오는 중입니다.</p>
      </section>
    );
  }

  if (load.kind === 'failed') {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">{load.message}</p>
        <p className="pending-wiring-owner">잠시 후 다시 시도해 주세요.</p>
      </section>
    );
  }

  if (load.items.length === 0) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">기록된 동의가 없습니다.</p>
        <p className="pending-wiring-owner">동의는 각자 본인이 남깁니다.</p>
      </section>
    );
  }

  return (
    <ul className="gate-list">
      {load.items.map((item) => {
        const revoked = item.status === 'revoked';
        const subject = subjectLabel(item, viewerId);
        return (
          <li key={item.id} className="gate-row" data-unlocked={!revoked}>
            <div>
              <b>{PURPOSE_LABEL[item.purpose] ?? item.purpose}</b>
              <span className="reg-hint">
                {item.channel} · {item.version} · {item.recorded_at.slice(0, 10)}
              </span>
              {subject && <span className="reg-hint">주체: {subject}</span>}
            </div>
            {/* 🔒 철회는 **주체 본인만** 가능하다(백엔드 계약). 남의 기록에 버튼을 달면
                누를 때마다 403 이고, 사용자는 자기가 뭘 잘못했다고 생각한다. */}
            {canRevokeConsent(item, viewerId) ? (
              <button
                type="button"
                className="button secondary"
                disabled={pending === item.id}
                onClick={() => void revoke(item.id)}
              >
                {pending === item.id ? '철회 중…' : '철회'}
              </button>
            ) : (
              <span className={`state-badge state-badge--${revoked ? 'wait' : 'done'}`}>
                {revoked ? '철회됨' : '동의함'}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
