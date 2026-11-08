'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { registerLeaveGuard } from '@/lib/leave-guard';

/** Keyed by verified identity and store at the page boundary. */
export function StoreScopedForm({ children }: { children: ReactNode }) {
  const [edited, setEdited] = useState(false);
  useEffect(() => {
    if (edited) return registerLeaveGuard(() => '매장을 바꾸면 이 화면의 입력과 미리보기가 초기화됩니다. 계속할까요?');
  }, [edited]);
  return <div onChangeCapture={() => setEdited(true)}>{children}</div>;
}
