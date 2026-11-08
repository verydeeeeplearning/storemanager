'use client';
import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

export function ManagerSessionRefresh() {
  const router = useRouter();
  useEffect(() => {
    let refreshedAt = -Infinity;
    const refresh = () => {
      if (document.visibilityState !== 'visible' || Date.now() - refreshedAt < 1000) return;
      refreshedAt = Date.now();
      router.refresh();
    };
    window.addEventListener('focus', refresh);
    window.addEventListener('online', refresh);
    window.addEventListener('manager-access-denied', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      window.removeEventListener('focus', refresh); window.removeEventListener('online', refresh);
      window.removeEventListener('manager-access-denied', refresh); document.removeEventListener('visibilitychange', refresh);
    };
  }, [router]);
  return null;
}
