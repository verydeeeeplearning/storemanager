/**
 * 역할 어휘의 **단일 출처** — 서버·클라이언트 양쪽에서 쓴다.
 *
 * ## 🔴 왜 별도 파일인가 (실측 2026-08-23)
 *
 * 이 표는 원래 `shell-identity.ts` 안에 있었다. C4 Phase 6 에서 명부가 같은 표를 쓰려고
 * 그것을 `export` 해 가져왔더니 **`/settings/members` 가 500 이 됐다**:
 *
 *     You're importing a module that depends on "next/headers".
 *     This API is only available in Server Components…
 *
 * `shell-identity` → `auth` → `next/headers` 라, 클라이언트 컴포넌트가 그 파일에서 무엇
 * 하나라도 가져오면 **서버 전용 사슬이 통째로 브라우저 번들에 끌려온다.** 가져온 것이
 * 순수 상수여도 그렇다 — 모듈 그래프는 값 단위가 아니라 파일 단위다.
 *
 * 🔒 `tsc`·유닛 839개·ruff 가 **전부 통과했다.** 이건 타입도 문법도 아닌 **번들 경계**
 *    사실이라 그 셋 중 무엇도 보지 않는다. 잡은 것은 실 백엔드를 도는 live E2E 였다.
 *
 * ⇒ 그래서 어휘를 **의존이 0인 파일**로 내린다. 여기에 무엇도 import 하지 마라.
 */

export const ROLE_LABEL: Record<string, string> = {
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
