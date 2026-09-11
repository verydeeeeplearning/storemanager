'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { canRevokeConsent, subjectLabel } from '@/lib/consent-scope';
import {
  CONSENT_PERIOD_LABEL,
  filterConsents,
  pageOf,
  purposesIn,
  type ConsentFilter,
  type ConsentPeriod,
} from '@/lib/consent-filter';
import { displayDate } from '@/lib/display-date';
import { SurfaceState } from '@/components/SurfaceState';
import type { OpsLoad } from '@/lib/ops-deep';
import { loadSurface } from '@/lib/surface-load';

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
  event_id?: string | null;
  purpose: string;
  channel: string;
  version: string;
  status: string;
  recorded_at: string;
};

/*
  🔴 종전 `failed` 는 **문구를 자기가 지어냈고**(`message: string`) 응답 status 를 버렸다.
     그래서 기능 게이트(503)에도 *"잠시 후 다시 시도해 주세요"* 가 붙었다 — 리뷰 B-02 가
     *"그 잠시 후는 오지 않는다"* 로 지목한 바로 그 자리다.
  🔒 문구는 `failureCopy` 가 소유한다. 화면은 **무엇을 불러오는지**만 말한다.
*/
type Load = { kind: 'loading' } | OpsLoad<ConsentItem[]>;

type ConsentHistoryItem = {
  eventId: string; purpose: string; termsVersion: string; eventType: string;
  occurredAt: string; actorId: string; contentDigest: string | null;
};

function MyConsentHistory() {
  const [history, setHistory] = useState<ConsentHistoryItem[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  async function show() {
    setLoading(true);
    setFailed(false);
    try {
      const response = await fetch('/api/consents?view=history', { cache: 'no-store' });
      const payload: unknown = await response.json();
      const items = (payload as { items?: unknown } | null)?.items;
      if (!response.ok || !Array.isArray(items) || !items.every((row) => row &&
        ['eventId', 'purpose', 'termsVersion', 'eventType', 'occurredAt', 'actorId'].every((key) => typeof row[key] === 'string'))) throw new Error('invalid history');
      setHistory(items as ConsentHistoryItem[]);
    } catch { setFailed(true); } finally { setLoading(false); }
  }
  return (
    <section aria-label="내 동의 변경 이력">
      <button className="button secondary" disabled={loading} onClick={() => void show()}>
        {loading ? '이력 확인 중…' : '내 동의 변경 이력 보기'}
      </button>
      {failed && <p role="alert">동의 변경 이력을 불러오지 못했습니다.</p>}
      {history !== null && (
        <>
          <p className="reg-hint">보관된 변경 사건만 표시합니다. 이전에 저장하지 않은 과거 이력은 복원하지 않습니다.</p>
          {history.length === 0 ? <p>보관된 동의 변경 사건이 없습니다.</p> : (
            <ol aria-label="보관된 동의 사건">
              {history.map((event) => <li key={event.eventId}>
                {displayDate(event.occurredAt)} · {PURPOSE_LABEL[event.purpose] ?? event.purpose} · 문안 {event.termsVersion} · {event.eventType === 'granted' ? '동의' : event.eventType === 'revoked' ? '철회' : '미동의'}
                {event.contentDigest === null && ' · 과거 문안 근거 없음'}
              </li>)}
            </ol>
          )}
        </>
      )}
    </section>
  );
}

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
  // 🔴 백엔드는 이 값을 **`marketing`** 으로도 보낸다(실측 2026-08-26 — 화면에
  //    영문 그대로 떠 있었다). 위 `marketing_messages` 와 같은 뜻이라 같은 이름을
  //    준다. 하나만 적어 두면 나머지가 fallback 으로 새어 나간다.
  marketing: '마케팅 정보 수신',
};

/**
 * 동의를 **어디서** 받았는가 (리뷰 A-11).
 *
 * 🔴 `kakao_friendtalk` 이 그대로 떠 있었다 — 같은 열의 다른 행은 한글이라 한 칸에
 *    두 어휘가 섞였다.
 * ⚠️ **모르는 값은 원문 그대로 낸다.** 이름을 지어내면 틀린 이름이 조용히 굳는다.
 *    그 fallback 이 새어 나가는 것은 `05-no-jargon` 이 잡는다 — 그러려면 이 화면이
 *    `ROUTES` 에 있어야 하고, 없어서 한 번도 안 돌았던 것이 A-11 의 요점이다.
 */
const CHANNEL_LABEL: Record<string, string> = {
  web: '웹',
  inapp: '앱 알림',
  kakao: '카카오톡',
  kakao_friendtalk: '카카오톡 친구톡',
  sms: '문자',
  email: '이메일',
  paper: '서면',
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
  const revokeKeys = useRef(new Map<string, string>());
  const [pending, setPending] = useState<string | null>(null);
  /** 🔒 **철회 실패는 목록 실패가 아니다.** 따로 들고 있어야 둘이 서로를 지우지 않는다. */
  const [revokeError, setRevokeError] = useState<string | null>(null);
  /*
    🔴 **99행이 한 화면에 통째로 쏟아졌다** (리뷰 A-01). 필터도 검색도 쪽 나눔도
       없어서, 이 목록으로 무엇을 확인하려 해도 눈으로 훑는 수밖에 없었다.
    ⚠️ 백엔드는 목적·기간 필터를 **받지 않는다**(`subjectId` 하나뿐, 2026-08-26
       `/openapi.json` 실측). 대신 테넌트 전체 행을 한 번에 주므로 화면이 이미
       전부 들고 있다 — 여기서 추리는 것은 감추는 것이 아니라 순서를 정하는 것이다.
  */
  const [filter, setFilter] = useState<ConsentFilter>({
    purpose: 'all',
    period: 'all',
    status: 'all',
  });
  const [page, setPage] = useState(1);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    setLoad({ kind: 'loading' });
    const next = await loadSurface('/api/consents', parseItems, signal);
    if (next) setLoad(next);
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
        body: JSON.stringify({ consentId,
          expectedEventId: load.kind === 'ok' ? load.data.find((item) => item.id === consentId)?.event_id ?? null : null,
          idempotencyKey: revokeKeys.current.get(consentId) ?? (() => { const key = crypto.randomUUID(); revokeKeys.current.set(consentId, key); return key; })(),
        }),
      });
      if (!response.ok) {
        if (response.status === 409) {
          revokeKeys.current.delete(consentId);
          await refresh();
        }
        // 🔴 종전에는 이 실패가 **목록을 통째로 지웠다** — 한 건의 철회가 안 됐을 뿐인데
        //    화면에서 동의 기록 전체가 사라졌다. 실패한 것만 실패로 말한다.
        setRevokeError('철회를 처리하지 못했습니다. 기록은 그대로입니다.');
        return;
      }
      revokeKeys.current.delete(consentId);
      setRevokeError(null);
      await refresh();
    } catch {
      setRevokeError('철회를 처리하지 못했습니다. 기록은 그대로입니다.');
    } finally {
      setPending(null);
    }
  }

  const records = load.kind === 'ok' ? load.data : [];
  /*
    🔒 **선택지는 자료에서 뽑는다.** 우리가 아는 목적 8종을 그대로 나열하면 0건짜리
       선택지가 생기고, 그것을 고른 사용자는 빈 결과를 **필터 고장**으로 읽는다.
  */
  const purposes = useMemo(() => purposesIn(records), [records]);
  /*
    ⚠️ 기준 시각을 **렌더마다 새로 만들지 않는다** — 그러면 같은 목록이 스크롤 한 번에
       다시 걸러진다. 자료가 바뀔 때만 갱신한다.
  */
  const now = useMemo(() => new Date(), [records]);
  const matched = useMemo(
    () => filterConsents(records, filter, now),
    [records, filter, now],
  );
  const shown = pageOf(matched, page);

  if (load.kind !== 'ok') {
    /* 🔴 종전에는 실패를 `.pending-wiring`(= *"이 기능은 아직 만들어지지 않았다"*) 안에
       그렸다. **잠깐 죽은 API 가 미구현으로 읽혔다**(리뷰 B-05). 런타임 실패에 그 패널을
       쓰지 않는다 — 그것은 배선이 없다는 뜻으로 이 레포 전체가 쓰는 어휘다. */
    return (
      <SurfaceState
        load={load}
        busyLabel="동의 기록을 불러오는 중입니다."
        onRetry={() => void refresh()}
      />
    );
  }

  if (load.data.length === 0) {
    return (
      <section className="pending-wiring">
        <p className="pending-wiring-what">기록된 동의가 없습니다.</p>
        <p className="pending-wiring-owner">동의는 각자 본인이 남깁니다.</p>
        <MyConsentHistory />
      </section>
    );
  }

  return (
    <>
      <MyConsentHistory />
      {/* 🔒 **실패한 항목 옆에 남긴다.** 리뷰 A-07 이 검토함에서 잰 것이 이 모양이다 —
          안내는 화면 맨 위(top 120)에 뜨는데 누른 버튼은 top 662 로 **542px** 떨어져
          있었고, 어느 항목이 실패했는지도 말하지 않았다(WCAG 2.2 A 3.3.1). 여기서는
          목록 바로 위에 두고 `role="alert"` 로 낭독기에도 도달시킨다. */}
      {revokeError ? (
        <p className="shell-warn" role="alert">
          {revokeError}
        </p>
      ) : null}
      <div className="consent-filters">
        {/* 🔒 라벨이 **없는** select 는 낭독기에서 이름이 없다. `aria-label` 로는
            보이는 라벨이 안 생기므로 눈으로도 읽히게 `<label>` 을 붙인다. */}
        <label className="consent-filter">
          <span>목적</span>
          <select
            value={filter.purpose}
            onChange={(event) => {
              setFilter((current) => ({ ...current, purpose: event.target.value }));
              setPage(1);
            }}
          >
            <option value="all">전체 목적</option>
            {purposes.map((purpose) => (
              <option key={purpose} value={purpose}>
                {PURPOSE_LABEL[purpose] ?? purpose}
              </option>
            ))}
          </select>
        </label>
        <label className="consent-filter">
          <span>기간</span>
          <select
            value={filter.period}
            onChange={(event) => {
              setFilter((current) => ({
                ...current,
                period: event.target.value as ConsentPeriod,
              }));
              setPage(1);
            }}
          >
            {(Object.keys(CONSENT_PERIOD_LABEL) as ConsentPeriod[]).map((period) => (
              <option key={period} value={period}>
                {CONSENT_PERIOD_LABEL[period]}
              </option>
            ))}
          </select>
        </label>
        <label className="consent-filter">
          <span>상태</span>
          <select
            value={filter.status}
            onChange={(event) => {
              setFilter((current) => ({
                ...current,
                status: event.target.value as ConsentFilter['status'],
              }));
              setPage(1);
            }}
          >
            <option value="all">전체 상태</option>
            <option value="granted">동의함</option>
            <option value="objected">미동의</option>
            <option value="revoked">철회됨</option>
          </select>
        </label>
        {/* 🔒 **몇 건 중 몇 건인지** 말한다. 그 문장이 없으면 필터를 좁힌 결과와
            자료가 없는 상태가 화면에서 같아 보인다. */}
        <p className="consent-count" role="status">
          {records.length}건 중 {matched.length}건
          {shown.range ? ` · 지금 ${shown.range}번째` : ''}
        </p>
      </div>

      {matched.length === 0 ? (
        <p className="reg-hint">고른 조건에 맞는 기록이 없습니다. 조건을 넓혀 보세요.</p>
      ) : null}

      <ul className="gate-list">
      {shown.items.map((item) => {
        const revoked = item.status === 'revoked';
        const granted = item.status === 'granted';
        const objected = item.status === 'objected';
        const subject = subjectLabel(item, viewerId);
        return (
          <li key={item.id} className="gate-row" data-unlocked={granted}>
            <div>
              <b>{PURPOSE_LABEL[item.purpose] ?? item.purpose}</b>
              <span className="reg-hint">
                {CHANNEL_LABEL[item.channel] ?? item.channel} · {item.version} ·{' '}
                {displayDate(item.recorded_at) ?? item.recorded_at.slice(0, 10)}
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
              /*
                🔴 **왜 못 하는지 말하지 않았다** (리뷰 A-01). 상태 배지만 있어서,
                   본사 사용자는 99행 전부에 버튼이 없는 것을 **기능 미구현**으로
                   읽었다 — 실제로는 권한 경계다.
                🔒 배지는 상태를, 그 아래 한 줄은 **왜 이 행은 못 만지는지**를 말한다.
              */
              <span className="consent-locked">
                <span className={`state-badge state-badge--${granted ? 'done' : 'wait'}`}>
                  {granted ? '동의함' : revoked ? '철회됨' : objected ? '미동의' : '상태 확인 필요'}
                </span>
                <span className="reg-hint">
                  {revoked
                    ? '이미 철회된 기록입니다.'
                    : objected
                      ? '동의하지 않은 기록입니다.'
                      : granted
                        ? '본인이 남긴 동의만 철회할 수 있습니다.'
                        : '동의 상태를 확인할 수 없습니다.'}
                </span>
              </span>
            )}
          </li>
        );
      })}
      </ul>
      {shown.pageCount > 1 ? (
        <p className="consent-pager">
          <button
            className="button secondary"
            type="button"
            disabled={shown.page <= 1}
            onClick={() => setPage(shown.page - 1)}
          >
            이전
          </button>
          <span>
            {shown.page} / {shown.pageCount}
          </span>
          <button
            className="button secondary"
            type="button"
            disabled={shown.page >= shown.pageCount}
            onClick={() => setPage(shown.page + 1)}
          >
            다음
          </button>
        </p>
      ) : null}
    </>
  );
}
