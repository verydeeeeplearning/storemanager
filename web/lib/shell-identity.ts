/**
 * 셸 좌측 하단에 보여줄 신원 (PLAN_49 M1.2).
 *
 * 🔒 **로그인하지 않았을 때 이름을 지어내지 않는다.** 데모의 `김운영`은 가상 예시
 *    데이터이고(`_설계브리프` §6-7) 그대로 두면 로그인 없이도 사람이 있는 것처럼 보인다.
 */

import { getVerifiedIdentity } from '@/lib/auth';

/**
 * 🔴 **`name` 이 아니라 `initial` 이다** (2026-08-21 실측으로 고침).
 *
 * 예전 이름은 `name` 이었는데 담긴 값은 **이니셜 한 글자**였다. 그래서 셸이 그것을
 * 이름으로 알고 `<b>` 에 그대로 쓰고, 아바타에서 다시 한 글자를 떼어 —
 * **같은 글자가 두 번**(`D` `D`) 떴다. 모든 화면 좌측 하단이고 백업 PDF 에도 들어갔다.
 *
 * 🔒 **넣을 이름이 애초에 없다.** `VerifiedIdentity` 는 `actorId`·`tenantId`·`role` 뿐이고
 *    운영에서 `actorId` 는 Supabase UUID 다. 그래서 이니셜로 줄이는 것 자체는 옳았다 —
 *    틀린 것은 **그 값을 `name` 이라 부른 것**이다. 이름을 값에 맞추면 같은 결함이
 *    구조적으로 불가능해진다(줄이는 곳이 한 곳뿐이 된다).
 */
export type ShellIdentity = { initial: string; role: string };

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
  if (!identity) return { initial: '?', role: '로그인 필요' };
  return {
    initial: identity.actorId.slice(0, 1).toUpperCase(),
    role: ROLE_LABEL[identity.role] ?? identity.role,
  };
}
