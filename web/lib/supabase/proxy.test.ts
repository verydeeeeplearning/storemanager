/**
 * 프록시의 공개 경로 결정을 고정한다.
 *
 * ## 🔴 이 파일이 없어서 치명적 결함이 초록을 통과했다 (감사 2026-09-03)
 *
 * `/invite/<token>` 이 공개 목록에 없어서, 초대받은 사람이 링크를 열면 `/login` 으로
 * 튕겼다. 그러면 초대 쿠키 없이 로그인하게 되고 `auth/callback` 이 자기 소유 TRIAL
 * 테넌트를 만든다. 곧이어 수락이 `409 already_in_another_tenant` 로 막히는데
 * `users.tenant_id` 는 NOT NULL 단일 값이라 옮길 수도 없다.
 *
 * ⚠️ 즉 **그 되돌릴 수 없는 실패를 막으려고 쓴 코드가, 목록 한 줄 때문에 항상 그 실패를
 * 일으켰다.** 그런데 웹 테스트 2,153건이 전부 초록이었다.
 *
 * ## 왜 초록이었는가
 *
 * `e2e/live/tests/05-invitation-completion.spec.ts` 가 초대 링크를 열기 **전에**
 * `POST /api/test/session` 으로 E2E 세션 쿠키를 발급한다. 그러면 `proxy.ts` 의 E2E
 * 우회가 프록시를 통째로 건너뛴다. 실제 사용자가 놓이는 유일한 상태인 **'세션 없음'** 은
 * 어떤 테스트도 지나가지 않았다([[fixture-guarantees-what-the-test-asserts]]).
 *
 * 🔒 그래서 여기서는 세션을 만들지 않는다. 이 파일이 보는 것은 **인증 이전의 판단**
 * 하나뿐이다. 그 판단은 순수 함수라 브라우저도 Supabase 도 필요 없다.
 */
import { describe, expect, it } from 'vitest';

import { isPublicPath } from './proxy';

describe('프록시 공개 경로', () => {
  it('초대 페이지는 로그아웃 상태로 열려야 한다', () => {
    // 🔴 이것이 감사가 찾은 결함이다. 이 단언 하나가 없어서 되돌릴 수 없는 계정 손상이
    //    모든 초대에서 일어났다.
    expect(isPublicPath('/invite/abc123')).toBe(true);
    expect(isPublicPath('/invite/')).toBe(true);
  });

  it('초대 시작 POST 는 열려 있고 그 하위 경로는 열리지 않는다', () => {
    // 그 버튼이 제출하는 경로다. 막히면 401 JSON 이 돌아오고 초대가 시작되지 않는다.
    expect(isPublicPath('/api/invitations/start')).toBe(true);

    // 🔒 접두사가 아니라 정확한 경로로 열었는지 본다. 접두사로 열면 아래가 함께 열린다.
    expect(isPublicPath('/api/invitations/start/anything')).toBe(false);
  });

  it('로그인과 인증 콜백은 열려 있다', () => {
    expect(isPublicPath('/login')).toBe(true);
    expect(isPublicPath('/auth/callback')).toBe(true);
  });

  it('제품 화면과 제품 API 는 닫혀 있다', () => {
    // 🔒 음성 대조. 이것이 없으면 `isPublicPath` 가 상수 true 로 바뀌어도 위 단언들이
    //    전부 통과한다 — 그리고 그때 인증이 통째로 사라진다.
    expect(isPublicPath('/')).toBe(false);
    expect(isPublicPath('/dashboard')).toBe(false);
    expect(isPublicPath('/api/manager/summary')).toBe(false);
    expect(isPublicPath('/api/invitations/accept')).toBe(false);
  });

  it('공개 경로를 흉내 낸 경로는 열리지 않는다', () => {
    // ⚠️ `startsWith` 는 앞부분만 본다. 공격자가 만들 수 있는 이름이 우연히 통과하지
    //    않는지 확인한다.
    expect(isPublicPath('/logout-everyone')).toBe(false);
    expect(isPublicPath('/api/testify')).toBe(false);
    expect(isPublicPath('/invited-guests')).toBe(false);
  });
});
