'use client';

import { useCallback, useEffect, useState } from 'react';

import { SurfaceState } from '@/components/SurfaceState';
import {
  NOTIFICATION_CHANNELS,
  NOTIFICATION_TOPICS,
  isSubscribed,
  optOutWarning,
  parseOptOuts,
  preferenceKey,
  type OptOutMap,
} from '@/lib/notification-preferences';
import type { OpsLoad } from '@/lib/ops-deep';
import { loadSurface } from '@/lib/surface-load';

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

/*
  🔴 종전 `Load` 는 `{loading|failed|ok}` 였고 응답 **status 를 버렸다.** 그래서 기능
     게이트(503)와 일시 장애(500)가 같은 값이 됐고, 화면은 둘에 같은 문구를 냈다.
  🔒 이제 3상태(`OpsLoad`)를 그대로 들고 다닌다 — 판정은 `loadSurface` 한 곳이 한다.
*/
type Load = { kind: 'loading' } | OpsLoad<OptOutMap>;

export function NotificationPreferences() {
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async (signal?: AbortSignal) => {
    setLoad({ kind: 'loading' });
    const next = await loadSurface('/api/notification-preferences', parseOptOuts, signal);
    // 🔒 `null` = 중단. 화면을 떠난 요청을 오류로 그리지 않는다.
    if (next) setLoad(next);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void reload(controller.signal);
    return () => controller.abort();
  }, [reload]);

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
      const next = new Map(load.data);
      next.set(key, !nextSubscribed);
      setLoad({ kind: 'ok', data: next });
    } catch {
      setError('설정을 저장하지 못했습니다. 화면의 상태는 아직 바뀌지 않았습니다.');
    } finally {
      setSaving(null);
    }
  }

  if (load.kind !== 'ok') {
    /* 🔒 **"전부 켜짐" 으로 그리지 않는다** — 껐던 설정이 되살아난 것처럼 보인다.
       그 판단은 그대로고, 바뀐 것은 *어떻게 말하는가* 다: 게이트와 장애를 가르고,
       실패에도 live region 을 남기고, 되는 실패에는 다시 시도할 길을 준다. */
    return (
      <section className="staff-card">
        <h2 className="staff-card-title">알림</h2>
        <SurfaceState
          load={load}
          busyLabel="설정을 불러오는 중입니다."
          onRetry={() => void reload()}
        />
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
              const subscribed = isSubscribed(load.data, topic.key, channel.key);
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
            {optOutWarning(topic.key) && !isSubscribed(load.data, topic.key, 'inapp') ? (
              <p className="shell-warn" role="status">{optOutWarning(topic.key)}</p>
            ) : null}
          </div>
        </section>
      ))}
      {/* 🔒 저장 실패는 `role="status"` 가 아니라 `role="alert"` 다 — 사용자가 조작한 결과로
          나타나는 오류이고, status 는 낭독기가 하던 말을 끊지 않아 다음 조작 뒤에야 읽힌다
          (리뷰 D-11 · WCAG 2.2 AA 4.1.3). */}
      {error ? (
        <p className="shell-warn" role="alert">
          {error}
        </p>
      ) : null}
    </>
  );
}
