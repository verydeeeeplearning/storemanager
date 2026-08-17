'use client';

import { useCallback, useEffect, useState } from 'react';

import { roleLabel } from '@/lib/support-inquiry';

/**
 * `E5b` 구성원·초대 중 **초대** 부분 (`F0` 발급 측 · 결정 D-D·D-H).
 *
 * 🔒 **명부는 여기 없다.** `/v1/control/memberships` 는 호출자 자신의 멤버십만 준다 —
 *    그 위에 "구성원 1명" 을 그리면 명부가 있다는 거짓말이 된다. 이 컴포넌트가 다루는
 *    것은 **초대장**뿐이고, 화면이 그 경계를 문구로 말한다.
 *
 * 🔒 **토큰은 발급 응답에만 있다.** 저장된 것은 sha256 이라 다시 만들 수 없다. 그래서
 *    발급 직후 **복사할 기회를 한 번** 주고, 놓치면 재발급하라고 말한다. "나중에 다시
 *    볼 수 있다" 고 암시하면 사용자는 창을 닫고 잃어버린다.
 */

type Invitation = {
  readonly id: string;
  readonly role: string;
  readonly inviteeLabel: string | null;
  readonly status: string;
  readonly expiresAt: string | null;
};

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'denied' }
  | { kind: 'ok'; items: Invitation[] };

const STATUS_LABEL: Readonly<Record<string, string>> = {
  pending: '대기 중',
  accepted: '수락됨',
  revoked: '취소됨',
};

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function parse(payload: unknown): Invitation[] | null {
  const envelope = record(payload);
  if (!envelope || !Array.isArray(envelope.items)) return null;
  const items: Invitation[] = [];
  for (const raw of envelope.items) {
    const item = record(raw);
    if (!item || typeof item.id !== 'string' || typeof item.role !== 'string') continue;
    items.push({
      id: item.id,
      role: item.role,
      inviteeLabel: typeof item.inviteeLabel === 'string' ? item.inviteeLabel : null,
      status: typeof item.status === 'string' ? item.status : 'pending',
      expiresAt: typeof item.expiresAt === 'string' ? item.expiresAt : null,
    });
  }
  return items;
}

function expiryLabel(value: string | null): string {
  if (!value) return '';
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return '';
  return `${new Intl.DateTimeFormat('ko-KR', {
    timeZone: 'Asia/Seoul',
    month: 'long',
    day: 'numeric',
  }).format(new Date(parsed))}까지`;
}

export function MemberInvites({
  storeId,
  storeName,
  canInviteManagers,
}: {
  storeId: string | null;
  storeName: string | null;
  /** 🔒 매니저는 매니저를 만들 수 없다 — 그 권한이 점주를 거치지 않고 번식한다. */
  canInviteManagers: boolean;
}) {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [label, setLabel] = useState('');
  const [role, setRole] = useState('staff');
  const [issuing, setIssuing] = useState(false);
  const [link, setLink] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      if (!storeId) return;
      try {
        const response = await fetch(
          `/api/invitations?storeId=${encodeURIComponent(storeId)}`,
          { cache: 'no-store', signal },
        );
        if (signal?.aborted) return;
        if (response.status === 403) {
          setLoad({ kind: 'denied' });
          return;
        }
        if (!response.ok) {
          setLoad({ kind: 'failed' });
          return;
        }
        const items = parse(await response.json().catch(() => null));
        if (signal?.aborted) return;
        setLoad(items === null ? { kind: 'failed' } : { kind: 'ok', items });
      } catch {
        if (!signal?.aborted) setLoad({ kind: 'failed' });
      }
    },
    [storeId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);

  async function issue() {
    if (!storeId || issuing) return;
    setIssuing(true);
    setError(null);
    setLink(null);
    try {
      const response = await fetch('/api/invitations', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ storeId, role, inviteeLabel: label.trim() || undefined }),
      });
      const payload = record(await response.json().catch(() => null));
      if (response.status !== 201 || typeof payload?.token !== 'string') {
        setError(
          response.status === 403
            ? '이 매장에 초대를 보낼 권한이 없습니다.'
            : '초대장을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.',
        );
        return;
      }
      setLink(`${window.location.origin}/invite/${payload.token}`);
      setLabel('');
      await refresh();
    } catch {
      setError('초대장을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.');
    } finally {
      setIssuing(false);
    }
  }

  async function revoke(id: string) {
    try {
      const response = await fetch(`/api/invitations/${encodeURIComponent(id)}/revoke`, {
        method: 'POST',
      });
      if (response.status === 409) {
        // 🔒 이미 수락된 초대는 취소되지 않는다 — 취소해도 그 사람은 이미 들어와 있다.
        setError('이미 수락된 초대는 취소할 수 없습니다. 내보내기는 별도 절차입니다.');
        return;
      }
      if (!response.ok) {
        setError('초대를 취소하지 못했습니다.');
        return;
      }
      setError(null);
      await refresh();
    } catch {
      setError('초대를 취소하지 못했습니다.');
    }
  }

  if (!storeId) {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">직원 초대</h2>
        <p className="shell-warn">먼저 매장을 등록해야 직원을 초대할 수 있습니다.</p>
      </section>
    );
  }

  return (
    <>
      <section className="staff-card">
        <h2 className="staff-card-title">
          직원 초대{storeName ? ` — ${storeName}` : ''}
        </h2>
        <div className="support-form">
          <label htmlFor="invite-label">누구를 초대하나요 (선택)</label>
          <input
            id="invite-label"
            value={label}
            maxLength={40}
            onChange={(event) => setLabel(event.target.value)}
            placeholder="예) 김민수 — 초대장을 구분하는 데만 씁니다"
          />

          {canInviteManagers ? (
            <>
              <label htmlFor="invite-role">역할</label>
              <select
                id="invite-role"
                value={role}
                onChange={(event) => setRole(event.target.value)}
              >
                <option value="staff">직원</option>
                <option value="store_manager">매장 관리자</option>
              </select>
            </>
          ) : (
            /* 🔒 매니저에게는 선택지를 **보여 주지 않는다.** 고르게 해 놓고 서버가 403 을
                주면 사용자는 자기가 뭘 잘못했다고 생각한다. */
            <p className="reg-hint">
              매장 관리자 지정은 점주만 할 수 있습니다. 여기서는 직원을 초대합니다.
            </p>
          )}

          <div className="actions">
            <button className="button" type="button" disabled={issuing} onClick={() => void issue()}>
              {issuing ? '만드는 중…' : '초대 링크 만들기'}
            </button>
          </div>

          {link ? (
            <>
              {/* 🔒 **한 번만 볼 수 있다.** 저장된 것은 해시라 다시 만들 수 없다. */}
              <p className="reg-hint">
                아래 링크를 카카오톡 등으로 전달해 주세요. <b>이 링크는 지금만 볼 수 있습니다</b> —
                닫으면 다시 볼 수 없고, 필요하면 새로 만들면 됩니다.
              </p>
              <input readOnly value={link} onFocus={(event) => event.target.select()} />
            </>
          ) : null}
          {error ? <p className="shell-warn">{error}</p> : null}
        </div>
      </section>

      <section className="staff-card">
        <h2 className="staff-card-title">보낸 초대</h2>
        {load.kind === 'loading' ? (
          <p className="reg-hint" role="status">초대 목록을 불러오는 중입니다.</p>
        ) : load.kind === 'denied' ? (
          <p className="shell-warn">이 매장의 초대를 볼 권한이 없습니다.</p>
        ) : load.kind === 'failed' ? (
          <p className="shell-warn">
            초대 목록을 불러오지 못했습니다. 초대가 없는 것이 아니라 확인하지 못한 것입니다.
          </p>
        ) : load.items.length === 0 ? (
          <p className="reg-hint">아직 보낸 초대가 없습니다.</p>
        ) : (
          <ul className="gate-list">
            {load.items.map((item) => (
              <li className="gate-row" key={item.id}>
                <div className="support-thread">
                  <b>{item.inviteeLabel ?? roleLabel(item.role)}</b>
                  <span>
                    {roleLabel(item.role)} · {STATUS_LABEL[item.status] ?? item.status}
                    {item.status === 'pending' && item.expiresAt
                      ? ` · ${expiryLabel(item.expiresAt)}`
                      : ''}
                  </span>
                </div>
                {item.status === 'pending' ? (
                  <button
                    className="button secondary"
                    type="button"
                    onClick={() => void revoke(item.id)}
                  >
                    취소
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
