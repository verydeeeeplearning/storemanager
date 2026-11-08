import Link from 'next/link';
import { redirect } from 'next/navigation';

import { AppShell } from '@/components/AppShell';
import {
  MANAGER_CLOSED_MESSAGES,
  managerAvailability,
  managerShellDecision,
} from '@/lib/agent-entry-routing';
import { getVerifiedIdentity } from '@/lib/auth';
import type { ManagerConversationsLoad } from '@/lib/manager-conversation-view';
import { loadShellIdentity } from '@/lib/shell-identity';

/**
 * `/manager/*` 공통 진입 판정 (PLAN68 U02).
 *
 * 🔒 로그인과 역할을 먼저 확인한다. 직원·미로그인은 기존 경로로 보내고, 기능이 닫혀 있으면
 *    기존 셸 안에서 안내한다. 업무 취소나 실행 중지를 뜻하지 않는다.
 * `kind: 'shell'` 이면 호출한 화면이 새 셸을 그린다. `kind: 'closed'` 이면 `page` 를 그대로 반환한다.
 */
export async function managerShellGate(
  load: ManagerConversationsLoad,
): Promise<
  | { kind: 'shell'; degraded: boolean; role: string }
  | { kind: 'closed'; page: React.JSX.Element }
> {
  const [identity, shellIdentity] = await Promise.all([getVerifiedIdentity(), loadShellIdentity()]);
  const decision = managerShellDecision(identity?.role, managerAvailability(load));
  if (decision.kind === 'redirect') redirect(decision.to);
  if (decision.kind === 'closed') {
    return {
      kind: 'closed',
      page: (
        <AppShell active="manager" title="매니저" identity={shellIdentity} disableManagerPanel>
          <section className="manager-panel" aria-labelledby="manager-closed-title">
            <h2 id="manager-closed-title">매니저를 아직 쓸 수 없어요</h2>
            <p>{MANAGER_CLOSED_MESSAGES[decision.reason]}</p>
            <p>
              <Link className="button secondary" href="/today">
                오늘 화면으로 가기
              </Link>
            </p>
          </section>
        </AppShell>
      ),
    };
  }
  return { kind: 'shell', degraded: decision.degraded, role: shellIdentity.role };
}
