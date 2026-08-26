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
  //    ⚠️ `main` 은 단일 매장 점주가 기본이므로 되돌릴 때 `'점주'` 로 복구한다.
  //
  // 🔴 **`ADMIN · 본사` 였다** (리뷰 A-10). 영문 원문이 26개 화면 전부의 좌하단에
  //    떠 있었고, `/settings/members` 명부에서는 같은 열의 `직원`·`매니저` 옆에
  //    **내 행만** 영문이었다. 번역 맵의 fail-open 이 아니라 **번역 자체가 없던**
  //    자리다. `· 본사` 가 이미 붙어 있었으므로 영문 토큰만 지우면 문장이 성립한다.
  owner: '본사 관리자',
  hq_admin: '본사 관리자',
  // 🔴 `매니저` 였다 (리뷰 F-04). 같은 화면의 초대 폼은 `매장 관리자` 라고 적어
  //    한 화면 안에서 같은 역할이 두 이름이었다. 셋 중 둘이 쓰던 쪽으로 모은다.
  store_manager: '매장 관리자',
  staff: '직원',
  auditor: '감사',
  /*
    🔒 **커널 어휘도 여기서 받는다.** 승인 요청의 `required_role` 은 RBAC 철자
       (`store_mgr`)를 쓰고, 제안 검토자는 멤버십 역할이 아니다. 이것들을 화면
       가까이에 따로 두면 그 표가 두 번째 정본이 되고, 실제로 그렇게 됐었다.
    ⚠️ `store_mgr` 은 `store_manager` 와 **같은 사람**이다 — 다른 이름을 주면
       한 사람이 두 역할처럼 보인다.
  */
  store_mgr: '매장 관리자',
  proposal_reviewer: '제안 검토자',
  agent: '에이전트',
};

/**
 * 주격 조사 — 받침이 있으면 `이`, 없으면 `가`.
 *
 * 🔴 역할 이름을 문장에 넣는 자리가 있다(`직원이 작성`). 이름을 통일하면서
 *    `매장 관리자이 작성` 이 되면 통일이 **틀린 한국어**를 낳는다.
 * 🔒 한글 음절은 `0xAC00 + (초성*21 + 중성)*28 + 종성` 이라 종성 유무는
 *    `(code - 0xAC00) % 28` 로 정확히 갈린다. 한글이 아니면 `가` 로 둔다.
 */
export function subjectParticle(noun: string): '이' | '가' {
  const last = noun.trim().slice(-1);
  if (!last) return '가';
  const code = last.charCodeAt(0);
  if (code < 0xac00 || code > 0xd7a3) return '가';
  return (code - 0xac00) % 28 === 0 ? '가' : '이';
}
