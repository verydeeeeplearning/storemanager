'use client';

import { useEffect, useState } from 'react';

import {
  NOTIFICATION_CHANNELS,
  NOTIFICATION_TOPICS,
  isSubscribed,
  optOutWarning,
  parseOptOuts,
  preferenceKey,
  type OptOutMap,
} from '@/lib/notification-preferences';

/**
 * `E5e` 알림 설정.
 *
 * 🔒 **없는 기록 = 수신.** 서버는 수신거부만 돌려준다 — 아무것도 안 건드린 사용자에게
 *    전부 켜진 것으로 보여야 한다.
 *
 * 🔒 **안전 알림을 끄는 것을 막지 않는다.** 결정은 사용자 것이고, 우리 일은 그 결정의
 *    결과를 정확히 말해 주는 것뿐이다.
 *
 * ⚠️ **카카오는 아직 실제로 나가지 않는다.** 채널 개설·템플릿 심사가 끝나야 열린다.
 *    설정은 미리 받아 둔다 — 나중에 켤 때 사용자가 다시 정하지 않아도 되도록. 화면이
 *    그 사실을 **말한다**(설정만 받고 안 보내는 것을 숨기면 "껐는데 왜 와요" 의 반대,
 *    "켰는데 왜 안 와요" 가 된다).
 */

type Load =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'ok'; optOuts: OptOutMap };

export function NotificationPreferences() {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/notification-preferences', { cache: 'no-store', signal: controller.signal })
      .then(async (response) => (response.ok ? response.json() : null))
      .then((payload) => {
        const optOuts = parseOptOuts(payload);
        setLoad(optOuts ? { kind: 'ok', optOuts } : { kind: 'failed' });
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoad({ kind: 'failed' });
      });
    return () => controller.abort();
  }, []);

  async function toggle(topic: string, channel: string, nextSubscribed: boolean) {
    if (load.kind !== 'ok') return;
    const key = preferenceKey(topic, channel);
    setSaving(key);
    setError(null);
    try {
      const response = await fetch('/api/notification-preferences', {
        method: 'PUT',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ topic, channel, optedOut: !nextSubscribed }),
      });
      if (!response.ok) {
        // 🔒 **낙관적 갱신을 하지 않는다.** 실패했는데 토글이 움직여 있으면 사용자는
        //    껐다고 믿고, 알림은 계속 온다. 서버가 받아들인 뒤에만 화면이 바뀐다.
        setError('설정을 저장하지 못했습니다. 화면의 상태는 아직 바뀌지 않았습니다.');
        return;
      }
      const next = new Map(load.optOuts);
      next.set(key, !nextSubscribed);
      setLoad({ kind: 'ok', optOuts: next });
    } catch {
      setError('설정을 저장하지 못했습니다. 화면의 상태는 아직 바뀌지 않았습니다.');
    } finally {
      setSaving(null);
    }
  }

  if (load.kind === 'loading') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">알림</h2>
        <p className="reg-hint" role="status">설정을 불러오는 중입니다.</p>
      </section>
    );
  }
  if (load.kind === 'failed') {
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">알림</h2>
        {/* 🔒 "전부 켜짐" 으로 그리지 않는다 — 껐던 설정이 되살아난 것처럼 보인다. */}
        <p className="shell-warn">
          알림 설정을 불러오지 못했습니다. 지금 보이는 것이 없다고 설정이 사라진 것은 아닙니다.
        </p>
      </section>
    );
  }

  return (
    <>
      {NOTIFICATION_TOPICS.map((topic) => (
        <section className="staff-card" key={topic.key}>
          <h2 className="staff-card-title">{topic.label}</h2>
          <p className="reg-hint">{topic.why}</p>
          <div className="support-form">
            {NOTIFICATION_CHANNELS.map((channel) => {
              const key = preferenceKey(topic.key, channel.key);
              const subscribed = isSubscribed(load.optOuts, topic.key, channel.key);
              return (
                <label className="support-consent" key={key}>
                  <input
                    type="checkbox"
                    checked={subscribed}
                    disabled={saving === key}
                    onChange={(event) => void toggle(topic.key, channel.key, event.target.checked)}
                  />
                  <span>
                    {channel.label}
                    {channel.key === 'kakao' ? ' (준비 중 — 아직 발송되지 않습니다)' : ''}
                  </span>
                </label>
              );
            })}
            {/* 🔒 끄기 직전이 아니라 **항상** 보여 준다. 끄고 나서 알려 주면 늦다. */}
            {optOutWarning(topic.key) && !isSubscribed(load.optOuts, topic.key, 'inapp') ? (
              <p className="shell-warn">{optOutWarning(topic.key)}</p>
            ) : null}
          </div>
        </section>
      ))}
      {error ? (
        <p className="shell-warn" role="status">
          {error}
        </p>
      ) : null}
    </>
  );
}
