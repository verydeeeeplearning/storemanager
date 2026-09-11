'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';

/** Do not render another store's work beneath the current store's global shell. */
export function OperationSessionScopeGate({ currentName, target }: {
  currentName: string | null; target: { id: string; name: string };
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function selectStore() {
    if (busy) return;
    setBusy(true); setError(null);
    try {
      const response = await fetch('/api/stores/select', { method: 'POST',
        headers: { 'content-type': 'application/json' }, body: JSON.stringify({ storeId: target.id }) });
      if (!response.ok) {
        setError('매장을 전환하지 못했습니다. 현재 권한과 매장 목록을 확인해 주세요.');
        setBusy(false); return;
      }
      router.refresh();
    } catch { setError('매장 전환 결과를 확인하지 못했습니다. 다시 시도해 주세요.'); setBusy(false); }
  }
  return <section className="staff-card" aria-label="점검 매장 확인">
    <h2>점검할 매장으로 전환</h2>
    <p>현재 선택 매장: {currentName ?? '선택한 매장 없음'}</p>
    <p>이 점검의 매장: {target.name}</p>
    <p>점검과 상단 매장 정보를 같은 매장으로 맞춘 뒤 기록을 표시합니다.</p>
    {error && <p role="alert">{error}</p>}
    <button type="button" className="button" disabled={busy} onClick={() => void selectStore()}>
      {busy ? '매장 전환 중' : `${target.name} 선택 후 점검 열기`}
    </button>
  </section>;
}
