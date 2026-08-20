/**
 * 셸 좌측 하단에 보여줄 신원 (PLAN_49 M1.2).
 *
 * 🔒 **로그인하지 않았을 때 이름을 지어내지 않는다.** 데모의 `김운영`은 가상 예시
 *    데이터이고(`_설계브리프` §6-7) 그대로 두면 로그인 없이도 사람이 있는 것처럼 보인다.
 */

import { getVerifiedIdentity } from '@/lib/auth';

export type ShellIdentity = { name: string; role: string };

const ROLE_LABEL: Record<string, string> = {
  // 🔴 `demo/cheongsolro9` — `owner` 를 **본사**로 읽는다.
  //    청솔로9 테넌트의 주인은 가맹 본사이고, 그 계정이 테넌트 전 매장을 본다
  //    (`authz.TENANT_WIDE_ROLES_DEFAULT` 에 `owner` 가 들어 있는 이유가 그것이다).
  //    "점주"로 표기하면 12개 매장을 보는 화면과 라벨이 어긋난다.
  //    ⚠️ `main` 은 단일 매장 점주가 기본이므로 되돌릴 때 `'ADMIN · 점주'` 로 복구한다.
  owner: 'ADMIN · 본사',
  hq_admin: 'ADMIN · 본사',
  store_manager: '매니저',
  staff: '직원',
  auditor: '감사',
};

export async function loadShellIdentity(): Promise<ShellIdentity> {
  const identity = await getVerifiedIdentity();
  if (!identity) return { name: '?', role: '로그인 필요' };
  return { name: identity.actorId.slice(0, 1).toUpperCase(), role: ROLE_LABEL[identity.role] ?? identity.role };
}
