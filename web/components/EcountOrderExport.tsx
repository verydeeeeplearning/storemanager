'use client';

import { useId, useState, useSyncExternalStore } from 'react';

import {
  ECOUNT_ORDER_FIELDS,
  ECOUNT_STORAGE_KEY,
  defaultEcountDraft,
  ecountColumnsFromDraft,
  readEcountDraft,
  type EcountDraft,
  type EcountOrderField,
} from '@/lib/ecount-files';
import { exportBody, type OrderProposalContext } from '@/lib/order-actions';

type Send = (url: string, body: unknown, done: string) => Promise<void>;

/** 브라우저 저장소는 막혀 있을 수 있다(사생활 보호 창, 저장소 차단). 실패해도 화면은 동작한다. */
function readStored(): string | null {
  try {
    return window.localStorage.getItem(ECOUNT_STORAGE_KEY);
  } catch {
    return null;
  }
}
const listeners = new Set<() => void>();
function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener('storage', listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener('storage', listener);
  };
}
function serverSnapshot(): string | null {
  return null;
}
function writeStored(draft: EcountDraft | null): void {
  try {
    if (draft === null) window.localStorage.removeItem(ECOUNT_STORAGE_KEY);
    else window.localStorage.setItem(ECOUNT_STORAGE_KEY, JSON.stringify(draft));
  } catch {
    // 저장하지 못해도 이번 요청에는 영향이 없다.
  }
  listeners.forEach((listener) => listener());
}

/**
 * 이카운트 입력용 발주 파일 (P71-F034).
 *
 * 🔒 이카운트의 실제 양식은 확인할 수 없다. 열 이름은 추정값이며 점주가 자기 양식에 맞게 정한다.
 * 🔒 이카운트와 연결하지 않는다. 파일을 만들 뿐이고 업로드와 주문은 점주가 직접 한다.
 * 설정은 이 브라우저에만 저장한다(서버에 보내지 않는 개인 설정).
 */
export function EcountOrderExport({
  proposalId,
  order,
  send,
  sending,
}: {
  proposalId: string;
  order: OrderProposalContext;
  send: Send;
  sending: boolean;
}) {
  const ids = useId();
  // 저장된 설정은 외부 저장소에서 읽는다. 서버 렌더는 기본값이므로 하이드레이션이 어긋나지 않는다.
  const stored = useSyncExternalStore(subscribe, readStored, serverSnapshot);
  // 저장소를 쓸 수 없는 환경에서도 방금 고친 값이 화면에 남도록 편집 중인 값을 따로 둔다.
  const [edited, setEdited] = useState<EcountDraft | null>(null);
  const draft = edited ?? readEcountDraft(stored);

  const { columns, problems } = ecountColumnsFromDraft(draft);

  function change(field: EcountOrderField, patch: Partial<EcountDraft[EcountOrderField]>) {
    const next = { ...draft, [field]: { ...draft[field], ...patch } };
    setEdited(next);
    writeStored(next);
  }

  return (
    <div>
      <p className="reg-hint">
        이카운트 양식은 계정마다 달라 열 이름은 추정값입니다. 아래에서 자기 양식에 맞게 바꿔 쓰세요. 이
        설정은 이 브라우저에만 저장되며, 이카운트에는 아무것도 보내지 않습니다.
      </p>
      <details>
        <summary>이카운트 열 이름 설정</summary>
        <div>
          {ECOUNT_ORDER_FIELDS.map((item) => (
            <div key={item.field}>
              <label>
                <input
                  type="checkbox"
                  checked={draft[item.field].include}
                  aria-label={`${item.label} 포함`}
                  onChange={(event) => change(item.field, { include: event.target.checked })}
                />{' '}
                {item.label}
              </label>{' '}
              <input
                type="text"
                value={draft[item.field].header}
                maxLength={60}
                disabled={!draft[item.field].include}
                aria-label={`${item.label} 열 이름`}
                onChange={(event) => change(item.field, { header: event.target.value })}
              />
            </div>
          ))}
          <button
            type="button"
            className="button secondary"
            onClick={() => {
              setEdited(defaultEcountDraft());
              writeStored(null);
            }}
          >
            기본값으로 되돌리기
          </button>
        </div>
      </details>
      {problems.length > 0 && (
        <ul className="gate-list" id={`${ids}-problems`}>
          {problems.map((reason) => (
            <li key={reason} className="reg-hint">
              {reason}
            </li>
          ))}
        </ul>
      )}
      <div className="actions">
        <button
          className="button secondary"
          type="button"
          disabled={sending || problems.length > 0}
          aria-describedby={problems.length > 0 ? `${ids}-problems` : undefined}
          onClick={() =>
            send(
              `/api/order-proposals/${encodeURIComponent(proposalId)}/export`,
              exportBody(order, 'ecount_csv', `order-export-${crypto.randomUUID()}`, columns),
              '이카운트 입력용 파일을 만들었습니다. 이카운트에 올리는 일은 직접 해 주세요.',
            )
          }
        >
          이카운트 입력용 CSV 만들기
        </button>
      </div>
    </div>
  );
}
