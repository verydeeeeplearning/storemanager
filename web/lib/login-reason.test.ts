import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  JOIN_SCREEN_TITLE,
  LOGIN_REASON_CODES,
  LOGIN_STAFF_REASON,
  emailRouteFirst,
  loginJoining,
  loginReasonNotice,
  loginRouteCopy,
  loginStaffNote,
  magicLinkFailureText,
} from '@/lib/login-reason';
import { INVITE_COOKIE_MAX_AGE } from '@/lib/invite-flow';

/**
 * **튕겨 보내는 쪽이 만든 코드는 전부 화면에서 말이 된다** (PLAN_59 Phase 6 · 리뷰 A-23).
 *
 * ## 🔴 무엇이 있었나
 *
 * `/login?reason=auth_not_configured` 로 튕기는데 화면에는 아무 안내도 없었다. 이제
 * 안내가 생겼지만, **표를 손으로 들고 있으면** 새 리디렉트가 생긴 날 그 코드만 조용히
 * 아무 말도 안 하게 된다 — 그 침묵은 고쳐지기 전과 **똑같은 모양**이다.
 *
 * 🔒 그래서 **만드는 쪽에서 역추적한다**([[readers-without-a-writer]]). 코드를 만드는
 *    자리는 두 종류다:
 *    ① `'/login?reason=<코드>'` 리터럴
 *    ② `onboarding-bootstrap.ts` 의 `failure('<코드>')`
 *    ③ `staffRequestAuthPath`의 로그인 사유와 auth route의 검증된 `login(reason)` 전달자
 */

const ROOT = join(process.cwd(), '..');

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules' || entry.name.startsWith('.next')) continue;
      out.push(...sources(full));
    } else if (/\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

/** 🔒 주석을 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]). */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

function producedCodes(): string[] {
  const found = new Set<string>();
  for (const dir of ['web/app', 'web/lib']) {
    for (const file of sources(join(ROOT, dir))) {
      const source = stripComments(readFileSync(file, 'utf8'));
      for (const match of source.matchAll(/\/login\?reason=([a-z_]+)/g)) found.add(match[1]);
      // ③ 공통 복귀 경로: 세 번째 리터럴 인자 또는 auth route의 reason 전달자.
      for (const match of source.matchAll(/staffRequestAuthPath\(\s*['"]\/login['"]\s*,\s*\w+\s*,\s*['"]([a-z_]+)['"]\s*\)/g)) found.add(match[1]);
      if (/[/\\]auth[/\\](?:callback|confirm)[/\\]route\.ts$/.test(file)
        && /staffRequestAuthPath\(\s*['"]\/login['"]\s*,\s*\w+\s*,\s*reason\s*\)/.test(source)) {
        for (const match of source.matchAll(/\blogin\(\s*['"]([a-z_]+)['"]\s*\)/g)) found.add(match[1]);
      }
      // ② 동적으로 만드는 자리 — 인자가 곧 코드다.
      if (file.endsWith('onboarding-bootstrap.ts')) {
        for (const match of source.matchAll(/failure\('([a-z_]+)'\)/g)) found.add(match[1]);
      }
    }
  }
  return [...found].sort();
}

describe('로그인 리디렉트 이유 (리뷰 A-23)', () => {
  const produced = producedCodes();

  it('전제 — 코드를 만드는 자리를 실제로 찾아낸다', () => {
    // 🔒 0건이면 아래가 전부 공허하다([[register-gaps-as-sensors]]).
    expect(produced).toContain('auth_not_configured');
    expect(produced).toContain('provisioning_unavailable');
    expect(produced.length).toBeGreaterThan(5);
  });

  it('만들어지는 코드마다 화면 문구가 있다', () => {
    const silent = produced.filter((code) => loginReasonNotice(code) === null);
    expect(silent, `화면에서 아무 말도 안 하는 코드: ${silent.join(', ')}`).toEqual([]);
  });

  it('🔒 쓰이지 않는 문구를 남겨 두지 않는다', () => {
    // ⚠️ 반대 방향도 잰다 — 죽은 문구는 *"이 상황이 처리된다"* 는 잘못된 인상을 준다.
    const orphan = LOGIN_REASON_CODES.filter((code) => !produced.includes(code));
    expect(orphan, `아무도 만들지 않는 코드: ${orphan.join(', ')}`).toEqual([]);
  });

  it('🔒 모르는 코드에는 설명을 지어내지 않는다 (음성 대조)', () => {
    expect(loginReasonNotice('made_up_code')).toBeNull();
    expect(loginReasonNotice('')).toBeNull();
    expect(loginReasonNotice(null)).toBeNull();
  });

  it('🔒 여기서 풀리지 않는 것을 "다시 시도" 로 말하지 않는다', () => {
    // 서버 설정 문제는 매직링크를 몇 번 눌러도 같은 화면이다.
    expect(loginReasonNotice('auth_not_configured')?.retryable).toBe(false);
    expect(loginReasonNotice('invalid_invite')?.retryable).toBe(false);
    // 양성 대조 — 여기서 풀리는 것은 풀린다고 말한다.
    expect(loginReasonNotice('expired')?.retryable).toBe(true);
  });
});

describe('이메일 로그인 링크 요청 실패 (webapp-upgrade F9)', () => {
  it('🔒 원인을 가르지 않는 공통 문구가 이미 가입한 주소 확인과 간편 로그인, 두 다음 행동을 말한다 [R10]', () => {
    const text = magicLinkFailureText(400, true);
    expect(text).toContain('이미 가입한 이메일 주소가 맞는지 확인');
    expect(text).toContain('간편 로그인');
    // 🔒 계정이 있는지 드러내지 않는다 — 다른 오류도 같은 문구다.
    expect(magicLinkFailureText(undefined, true)).toBe(text);
    expect(magicLinkFailureText(500, true)).toBe(text);
    expect(text).not.toMatch(/가입되지 않|없는 계정|등록되지 않은 주소/);
  });

  it('간편 로그인이 연결되지 않았으면 그 길을 권하지 않는다', () => {
    expect(magicLinkFailureText(400, false)).not.toContain('간편 로그인');
  });

  it('🔒 요청 횟수 제한(429)은 기다리라고 따로 말한다', () => {
    const text = magicLinkFailureText(429, true);
    expect(text).toContain('잠시 기다린 뒤');
    expect(text).not.toContain('주소가 맞는지');
  });

  it('🔒 구역 순서가 바뀔 수 있으므로 간편 로그인의 위치를 말하지 않는다 [F15]', () => {
    expect(magicLinkFailureText(400, true)).not.toMatch(/위의|아래의/);
  });

  it('🔒 소셜 로그인 취소 뒤 이메일 링크는 이미 가입한 사람에게만 권한다 [R10]', () => {
    // 이메일 링크는 이미 있는 계정만 받는다 — 초대받았어도 가입 전이면 받을 수 없다.
    expect(loginReasonNotice('oauth_denied')?.next).toContain('이미 가입한 분은');
    expect(loginReasonNotice('oauth_denied')?.next).not.toContain('초대받았다면');
    // 화면의 구역 이름('간편 로그인')과 같은 말을 쓴다(검토 R3).
    expect(loginReasonNotice('oauth_denied')?.what).toBe('간편 로그인이 취소되었습니다.');
  });
});

describe('로그인 화면의 두 길 (webapp-upgrade F15)', () => {
  it('🔒 이메일 링크가 만료됐거나 쓸 수 없으면 이메일 구역을 먼저 보인다', () => {
    // 그 사유로 온 사람은 이메일 링크를 쓰던 사람이다 — 다시 받을 자리가 먼저 보여야 한다.
    expect(emailRouteFirst('expired')).toBe(true);
    expect(emailRouteFirst('invalid_link')).toBe(true);
    // 양성 대조 — 다른 사유와 사유 없음은 점주의 간편 로그인이 먼저다.
    expect(emailRouteFirst('oauth_denied')).toBe(false);
    expect(emailRouteFirst('invalid_invite')).toBe(false);
    expect(emailRouteFirst(undefined)).toBe(false);
  });

  it('🔒 직원 안내는 버튼 앞 한 문장이고, 이유는 따로 적는다 [R6]', () => {
    // 버튼 앞 글이 길면 점주의 주 경로가 직원용 경고에 눌린다(critique r7 E01 P1).
    const note = loginStaffNote(undefined);
    expect(note).toContain('초대 링크로 들어와 주세요');
    expect(note).not.toContain('새 가게 계정');
    expect(note.split('. ').length).toBe(1);
    // 🔒 '따로'만 쓰면 무엇과 따로인지 문장에 없다 — 비교 대상(초대한 가게)을 적는다(R14).
    expect(LOGIN_STAFF_REASON).toContain('초대한 가게와 별도로 새 가게 계정이 만들어져');
    // 🔒 같은 가게는 한 문장 안에서 한 이름으로 부른다 — '초대받은 가게'와 섞으면 다른 가게로 읽힌다(run 0006 R3).
    expect(LOGIN_STAFF_REASON).not.toContain('초대받은 가게');
    // 🔒 같은 이름을 한 문장에서 되풀이하지 않는다 — 비교 대상으로 한 번만 적고 결과는 '합류'로 잇는다(run 0006 R6).
    expect(LOGIN_STAFF_REASON.split('초대한 가게').length - 1).toBe(1);
    expect(LOGIN_STAFF_REASON).toContain('새 가게 계정이 만들어져 합류할 수 없습니다');
    // 🔒 버튼 아래에서 혼자 읽혀도 직원에게 하는 말이어야 한다 — 점주에게는 새 가게 계정이 정상이다(R9).
    expect(LOGIN_STAFF_REASON.startsWith('직원이')).toBe(true);
  });

  it("🔒 버튼이 여럿일 수 있으므로 직원 안내는 '이 버튼'이 아니라 간편 로그인을 가리킨다 [R5]", () => {
    for (const reason of [undefined, 'invalid_invite']) {
      expect(loginStaffNote(reason)).toContain('간편 로그인');
      expect(loginStaffNote(reason)).not.toContain('이 버튼');
    }
    expect(LOGIN_STAFF_REASON).not.toContain('이 버튼');
  });

  it('🔒 초대 링크가 무효인 사유에서는 그 링크를 다시 쓰라고 하지 않는다', () => {
    const note = loginStaffNote('invalid_invite');
    expect(note).not.toContain('초대 링크로 들어와');
    expect(note).toContain('새 초대를 요청');
  });
});

/**
 * 초대 링크로 들어온 직원의 로그인 안내 (webapp-upgrade F16 · R16).
 *
 * 🔴 초대 링크를 거치면 콜백이 워크스페이스를 만들지 않고 합류 화면으로 보낸다(`planCallback`).
 *    그런데 로그인 화면은 그 사람에게도 '간편 로그인 대신 초대 링크로 들어와 주세요'라고 했다.
 *    초대할 때 로그인 계정을 미리 만들지 않으므로 이메일 링크도 쓸 수 없어, 안내를 따르면 합류할 길이 없었다.
 */
describe('초대 합류 중의 로그인 안내 [F16]', () => {
  const token = 'Tk_synthetic-invite-token-0123456789abcd';

  it('🔒 합류 판정은 콜백과 같은 쿠키 판정을 따른다', () => {
    expect(loginJoining(token, undefined)).toBe(true);
    // 쓰레기 값·빈 값에는 반응하지 않는다 — 콜백도 그때 워크스페이스를 만든다.
    expect(loginJoining('not a token', undefined)).toBe(false);
    expect(loginJoining(undefined, undefined)).toBe(false);
    // 🔒 초대 링크가 무효라고 안내하는 화면에서는 합류 안내를 하지 않는다.
    expect(loginJoining(token, 'invalid_invite')).toBe(false);
  });

  it('🔒 합류 중이면 직원 경고와 이유를 빼고, 간편 로그인이 합류로 이어진다고 말한다', () => {
    const copy = loginRouteCopy(undefined, true);
    expect(copy.staffNote).toBeNull();
    expect(copy.staffWhy).toBeNull();
    expect(copy.quickTitle).not.toContain('점주');
    expect(copy.quickIntro).toContain('새 가게 계정을 만들지 않고');
    // 🔒 도착 화면은 그 화면의 보이는 제목으로 부른다 — 직원은 '초대 수락'이라는 화면을 본 적이 없다 [R14].
    expect(copy.quickIntro).toContain(`'${JOIN_SCREEN_TITLE}' 화면으로 이어집니다`);
    // 🔒 이메일 링크는 이미 가입한 계정만 받는다(`shouldCreateUser:false`) — 초대받은 사람 모두에게 권하지 않는다.
    expect(copy.emailTitle).toContain('이미 가입한');
    expect(copy.emailIntro).not.toContain('초대받은 이메일');
  });

  it('합류가 아니면 지금의 점주 안내와 직원 경고를 그대로 둔다', () => {
    for (const reason of [undefined, 'invalid_invite']) {
      const copy = loginRouteCopy(reason, false);
      expect(copy.quickTitle).toBe('점주의 간편 로그인');
      expect(copy.staffNote).toBe(loginStaffNote(reason));
      expect(copy.staffWhy).toBe(LOGIN_STAFF_REASON);
    }
  });

  it('🔒 이유 문장은 초대 링크를 거치면 괜찮다는 조건을 드러낸다', () => {
    expect(LOGIN_STAFF_REASON).toContain('초대 링크를 거치지 않고');
  });
});

describe('초대 합류 안내의 조건과 같은 화면의 다른 문구 [R3·R4·R5·R6]', () => {
  it('🔒 합류 안내는 초대 쿠키 수명 안에서만 맞다는 조건을 쿠키 수명과 같은 값으로 적는다 [R5]', () => {
    const minutes = `${INVITE_COOKIE_MAX_AGE / 60}분`;
    const copy = loginRouteCopy(undefined, true);
    expect(copy.quickIntro).toContain(`${minutes} 안에`);
    expect(copy.quickIntro).toContain(`${minutes}이 지났다면 받은 초대 링크를 다시 열어 주세요`);
    // 🔒 화면에 새로 쓴 정책 값이다 — 사용자가 확인하도록 표시한다.
    expect(copy.quickConfirm).toBe('초대 합류 로그인 제한 시간');
    expect(loginRouteCopy(undefined, false).quickConfirm).toBeNull();
  });

  it('🔒 직원 경고는 아직 합류를 마치지 않은 직원에게만 해당한다고 말한다 — 합류한 직원은 그대로 로그인한다 [R6·R11·R13·R14]', () => {
    for (const reason of [undefined, 'invalid_invite']) {
      // 🔒 조건은 초대 횟수가 아니라 가게 소속 여부다(R11). 백엔드는 소속 가게가 없는 계정에 새 가게를 만든다
      //    (`provision`) — 초대 링크로 로그인만 하고 합류를 마치지 못한 직원은 이미 가입했어도 위험하다(R13).
      // 🔒 조건 이름은 직원이 초대 화면에서 본 말('합류')로 쓴다(R14).
      expect(loginStaffNote(reason)).toContain('아직 합류를 마치지 않은 직원이라면');
      expect(loginStaffNote(reason)).not.toMatch(/처음 초대받은|가입하지 않은/);
      expect(loginStaffNote(reason).split('. ').length).toBe(1);
    }
    // 🔒 이유 문장도 같은 조건을 쓴다 — 경고와 이유가 서로 다른 사람을 가리키지 않는다(R11, R13).
    expect(LOGIN_STAFF_REASON).toContain('합류를 마치기 전에');
    expect(LOGIN_STAFF_REASON).not.toContain('가입하기 전에');
    // 🔒 합류가 끝나는 단계를 그 버튼이 있는 화면의 보이는 제목과 버튼 이름으로 적는다 — 직원이 자기가 어디까지 했는지 맞춰 본다(R14).
    expect(LOGIN_STAFF_REASON).toContain(`'${JOIN_SCREEN_TITLE}' 화면에서 '합류하기'를 눌러야 끝납니다`);
    // 🔒 '초대 화면'은 합류 중 안내에서 로그인 전 화면('로그인하고 합류하기'가 있는 화면)의 이름이다. '합류하기'는 로그인 뒤
    //    화면에만 있으므로 이유 문장이 그 단계를 '초대 화면'이라고 부르면 '로그인하고 합류하기'로 읽힌다(run 0006 R7).
    expect(LOGIN_STAFF_REASON).not.toContain('초대 화면');
  });

  it('🔒 합류가 아닐 때 이메일 링크 실패는 점주와 합류를 마치지 않은 직원의 다음 행동을 함께 말한다 [R10·R14]', () => {
    // 이메일 링크는 가입 전 직원이 받을 수 없다 — 실패한 직원에게 점주 문장만 되풀이하지 않는다.
    const text = magicLinkFailureText(400, true);
    expect(text).toContain('처음 오신 점주라면 간편 로그인으로 시작하고');
    expect(text).toContain('아직 합류를 마치지 않은 직원이라면 받은 초대 링크로 들어와 주세요');
    // 간편 로그인이 없으면 두 길 모두 권하지 않는다 — 초대 링크로 들어와도 합류는 간편 로그인으로 마친다.
    expect(magicLinkFailureText(400, false)).not.toContain('간편 로그인');
    expect(magicLinkFailureText(400, false)).not.toContain('초대 링크');
  });

  it('🔒 합류 중 간편 로그인을 취소했으면 이메일 링크가 아니라 간편 로그인으로 다시 시도하게 한다 [R4]', () => {
    const joining = loginReasonNotice('oauth_denied', true);
    expect(joining?.next).toContain('간편 로그인으로 다시 시도');
    expect(joining?.next).not.toContain('이메일');
    // 양성 대조 — 합류가 아니면 지금의 안내 그대로다.
    expect(loginReasonNotice('oauth_denied', false)).toEqual(loginReasonNotice('oauth_denied'));
  });

  it('🔒 합류 중 이메일 링크 실패는 이미 가입한 주소를 확인하게 하고, 가입 전이면 간편 로그인으로 합류하게 한다 [R3]', () => {
    const text = magicLinkFailureText(400, true, true);
    expect(text).toContain('이미 가입한 이메일 주소');
    expect(text).toContain('간편 로그인으로 합류해 주세요');
    expect(text).not.toContain('점주');
    expect(text).not.toMatch(/위의|아래의/);
    expect(magicLinkFailureText(400, false, true)).not.toContain('간편 로그인');
    expect(magicLinkFailureText(429, true, true)).toBe(magicLinkFailureText(429, true));
    // 양성 대조 — 합류가 아니면 지금의 문구 그대로다.
    expect(magicLinkFailureText(400, true, false)).toBe(magicLinkFailureText(400, true));
  });
});

describe('초대 합류 안내와 같은 화면의 이메일 길 [R9·R10·R12]', () => {
  it('🔒 두 상태 모두 이메일 구역을 이미 가입한 분의 길로 부른다 — 이메일 링크는 이미 있는 계정만 받는다 [R10]', () => {
    for (const joining of [true, false]) {
      const copy = loginRouteCopy(undefined, joining);
      expect(copy.emailTitle).toBe('이미 가입한 분의 이메일 로그인');
      expect(copy.emailIntro).toContain('이미 가입한 이메일 주소');
      expect(copy.emailIntro).not.toContain('초대받은');
    }
  });

  it('🔒 합류 중 이메일 링크로 로그인한 사람에게 초대 링크를 다시 열게 한다 — 이메일 확인은 합류 판정 전에 오늘 화면으로 간다 [R9]', () => {
    expect(loginRouteCopy(undefined, true).emailIntro).toContain('로그인한 뒤 받은 초대 링크를 다시 열어 주세요');
    // 양성 대조 — 합류가 아니면 초대 링크 이야기를 하지 않는다.
    expect(loginRouteCopy(undefined, false).emailIntro).not.toContain('초대 링크');
  });

  it('🔒 합류 중에는 링크 사유가 와도 간편 로그인 구역이 먼저다 [R12]', () => {
    expect(emailRouteFirst('expired', true)).toBe(false);
    expect(emailRouteFirst('invalid_link', true)).toBe(false);
    // 양성 대조 — 합류가 아니면 지금처럼 이메일 구역이 먼저다.
    expect(emailRouteFirst('expired', false)).toBe(true);
    expect(emailRouteFirst('expired')).toBe(true);
  });

  it('🔒 합류 중 링크 사유는 원인을 가르지 않고 두 길을 함께 말한다 — 콜백도 같은 사유를 보낸다 [R12]', () => {
    for (const reason of ['expired', 'invalid_link']) {
      const notice = loginReasonNotice(reason, true);
      expect(notice?.what).toBe('로그인을 마치지 못했습니다.');
      expect(notice?.next).toContain('간편 로그인');
      expect(notice?.next).toContain('새 링크');
      expect(notice?.retryable).toBe(true);
      // 양성 대조 — 합류가 아니면 지금의 링크 안내 그대로다.
      expect(loginReasonNotice(reason, false)).toEqual(loginReasonNotice(reason));
    }
  });
});

describe('로그인 화면이 직원의 단계를 초대 화면과 같은 이름으로 부른다 [R14]', () => {
  // 직원은 초대 화면에서 '로그인하고 합류하기', '합류 정보를 확인해 주세요', '합류하기'를 본다.
  // '초대 수락'은 그 길 어디에도 버튼이나 제목으로 나오지 않는다 — 로그인 화면이 다른 이름을 쓰면 직원은
  // 경고가 자기 이야기인지 맞춰 보지 못한다.
  const shown = (): string[] => [
    loginStaffNote(undefined),
    loginStaffNote('invalid_invite'),
    LOGIN_STAFF_REASON,
    magicLinkFailureText(400, true),
    magicLinkFailureText(400, true, true),
    magicLinkFailureText(400, false),
    ...[false, true].flatMap((joining) => {
      const copy = loginRouteCopy(undefined, joining);
      return [copy.quickTitle, copy.quickIntro, copy.staffNote ?? '', copy.staffWhy ?? '', copy.emailTitle, copy.emailIntro];
    }),
  ];

  it("🔒 로그인 화면이 내보내는 안내에 '초대 수락'이라는 이름이 없다", () => {
    for (const text of shown()) {
      expect(text).not.toMatch(/초대를 수락|초대 수락/);
    }
  });

  it('🔒 합류 중 이메일 구역 설명도 도착 화면을 보이는 제목으로 부른다', () => {
    expect(loginRouteCopy(undefined, true).emailIntro).toContain(`'${JOIN_SCREEN_TITLE}' 화면으로 바로 이어지지 않으므로`);
  });

  it('🔒 그 이름은 초대 화면이 로그인한 직원에게 보이는 제목과 같다', () => {
    // 초대 화면을 고치지 않고 이름만 맞췄다 — 한쪽이 바뀌면 이 시험이 알린다.
    const source = readFileSync(join(process.cwd(), 'app', 'invite', '[token]', 'page.tsx'), 'utf8');
    expect(source).toContain(`<h1>${JOIN_SCREEN_TITLE}</h1>`);
  });
});
