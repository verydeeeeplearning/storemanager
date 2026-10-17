/* eslint-disable */
/**
 * 생성물 — `scripts/build-icon-sprite.mjs` 가 만든다. **직접 고치지 마라.**
 * 원본은 `archive/prototypes/데모웹앱/아이콘/*.svg` (설계 정본) 이고, 고칠 일이 있으면 원본을
 * 고친 뒤 재생성한다. drift 는 `lib/icon-sprite.test.ts` 가 잡는다.
 *
 * 심볼 32종 · 전부 24×24 `currentColor` 스트로크.
 */
const SPRITE = `
  <symbol id="ic-account" viewBox="0 0 24 24"><title>내 계정</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="12" cy="12" r="9"/>
    <circle cx="12" cy="9.75" r="3"/>
    <path d="M6.4 19.1c.9-2.4 3-3.85 5.6-3.85s4.7 1.45 5.6 3.85"/>
  </g>
  </symbol>
  <symbol id="ic-alert" viewBox="0 0 24 24"><title>긴급</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 2.75v2.5M5.6 5.6l1.8 1.8M18.4 5.6l-1.8 1.8"/>
    <path d="M6.25 16.5a5.75 5.75 0 0 1 11.5 0z"/>
    <path d="M4 16.5h16"/>
    <path d="M6.5 16.5v4.25h11V16.5"/>
  </g>
  </symbol>
  <symbol id="ic-bell" viewBox="0 0 24 24"><title>알림</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 3.5c-3.2 0-5.5 2.4-5.5 5.6 0 4.6-2 6.4-2 6.4h15s-2-1.8-2-6.4c0-3.2-2.3-5.6-5.5-5.6z"/>
    <path d="M9.9 18.5a2.3 2.3 0 0 0 4.2 0"/>
  </g>
  </symbol>
  <symbol id="ic-bell-off" viewBox="0 0 24 24"><title>알림 꺼짐 · 병합됨</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 3.5c-3.2 0-5.5 2.4-5.5 5.6 0 4.6-2 6.4-2 6.4h15s-2-1.8-2-6.4c0-3.2-2.3-5.6-5.5-5.6z"/>
    <path d="M9.9 18.5a2.3 2.3 0 0 0 4.2 0"/>
    <path d="M3.75 3.75l16.5 16.5"/>
  </g>
  </symbol>
  <symbol id="ic-camera" viewBox="0 0 24 24"><title>촬영</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <rect x="3.25" y="7.25" width="17.5" height="12.5" rx="2.5"/>
    <path d="M9 7.25l1.4-2.5h3.2L15 7.25"/>
    <circle cx="12" cy="13.5" r="3.25"/>
  </g>
  </symbol>
  <symbol id="ic-campaign" viewBox="0 0 24 24"><title>캠페인 발송</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M4.5 9.5v5h3.2l9.3 4.3V5.2L7.7 9.5z"/>
    <path d="M20 10.4v3.2"/>
  </g>
  </symbol>
  <symbol id="ic-card" viewBox="0 0 24 24"><title>결제 · 구독</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <rect x="2.75" y="5.25" width="18.5" height="13.5" rx="2.5"/>
    <path d="M2.75 9.75h18.5"/>
    <path d="M6.5 14.75h3.75"/>
  </g>
  </symbol>
  <symbol id="ic-check" viewBox="0 0 24 24"><title>체크리스트</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <rect x="3.75" y="3.75" width="16.5" height="16.5" rx="4"/>
    <path d="M8 12.25l2.9 2.9 5.1-6"/>
  </g>
  </symbol>
  <symbol id="ic-consent" viewBox="0 0 24 24"><title>동의 · 권한</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M6.25 2.75h7.25l5 5v13.5H6.25z"/>
    <path d="M13.5 2.75v5h5"/>
    <path d="M9 14.6l2.3 2.3 4.4-4.9"/>
  </g>
  </symbol>
  <symbol id="ic-grant" viewBox="0 0 24 24"><title>지원사업 공고</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="12" cy="12" r="8.5"/>
    <circle cx="12" cy="12" r="3.6"/>
  </g>
  </symbol>
  <symbol id="ic-handraise" viewBox="0 0 24 24"><title>공석 지원</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="9.5" cy="6.25" r="2.75"/>
    <path d="M9.5 9.5v6.25"/>
    <path d="M9.5 15.75L7 20.75M9.5 15.75l2.5 5"/>
    <path d="M9.5 11.75l5-4.75"/>
  </g>
  </symbol>
  <symbol id="ic-help" viewBox="0 0 24 24"><title>도움말 · 문의</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="12" cy="12" r="8.5"/>
    <path d="M9.5 9.6a2.6 2.6 0 1 1 3.4 2.5c-.9.3-1.4 1-1.4 1.9v.5"/>
    <path d="M11.5 17.5h.01"/>
  </g>
  </symbol>
  <symbol id="ic-home" viewBox="0 0 24 24"><title>홈</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M3.5 10.75L12 3.5l8.5 7.25"/>
    <path d="M6 9.75V20.5h12V9.75"/>
    <path d="M9.75 20.5v-5.5h4.5v5.5"/>
  </g>
  </symbol>
  <symbol id="ic-key" viewBox="0 0 24 24"><title>로그인 · 인증</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="8" cy="8" r="4.5"/>
    <path d="M11.4 11.4l9.1 9.1"/>
    <path d="M15.75 15.75l2-2M18.5 18.5l2-2"/>
  </g>
  </symbol>
  <symbol id="ic-link" viewBox="0 0 24 24"><title>링크</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M10.2 13.8a3.9 3.9 0 0 0 5.6 0l2.9-2.9a3.9 3.9 0 0 0-5.6-5.5l-1.4 1.4"/>
    <path d="M13.8 10.2a3.9 3.9 0 0 0-5.6 0l-2.9 2.9a3.9 3.9 0 0 0 5.6 5.5l1.4-1.4"/>
  </g>
  </symbol>
  <symbol id="ic-lock" viewBox="0 0 24 24"><title>잠김</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8 10.25V7.75a4 4 0 0 1 8 0v2.5"/>
    <rect x="4.75" y="10.25" width="14.5" height="10" rx="2.5"/>
    <path d="M12 14v2.5"/>
  </g>
  </symbol>
  <symbol id="ic-more" viewBox="0 0 24 24"><title>더보기</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M4.5 7.5h15M4.5 12h15M4.5 16.5h15"/>
  </g>
  </symbol>
  <symbol id="ic-offline" viewBox="0 0 24 24"><title>오프라인</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M7.25 17.5h9.5a3.9 3.9 0 0 0 .5-7.75 5.4 5.4 0 0 0-10-1.4 3.6 3.6 0 0 0 0 9.15z"/>
    <path d="M3.75 3.75l16.5 16.5"/>
  </g>
  </symbol>
  <symbol id="ic-ops" viewBox="0 0 24 24"><title>운영 관제</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="12" cy="12" r="8.5"/>
    <path d="M15.25 8.75l-1.9 5.6-5.6 1.9 1.9-5.6z"/>
  </g>
  </symbol>
  <symbol id="ic-people" viewBox="0 0 24 24"><title>구성원</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="9.25" cy="8.75" r="3.5"/>
    <path d="M3 20.25c0-3.2 2.8-5.5 6.25-5.5s6.25 2.3 6.25 5.5"/>
    <path d="M16.25 5.9a3.5 3.5 0 0 1 0 5.7"/>
    <path d="M17.75 15.25c1.9.8 3.25 2.6 3.25 5"/>
  </g>
  </symbol>
  <symbol id="ic-pin" viewBox="0 0 24 24"><title>위치</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 21.25c0 0 6.75-6.4 6.75-10.75a6.75 6.75 0 1 0-13.5 0C5.25 14.85 12 21.25 12 21.25z"/>
    <circle cx="12" cy="10.25" r="2.75"/>
  </g>
  </symbol>
  <symbol id="ic-register" viewBox="0 0 24 24"><title>등록 진행</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M8.75 4.5H6.5A1.75 1.75 0 0 0 4.75 6.25v13A1.75 1.75 0 0 0 6.5 21h11a1.75 1.75 0 0 0 1.75-1.75v-13A1.75 1.75 0 0 0 17.5 4.5h-2.25"/>
    <rect x="8.75" y="2.75" width="6.5" height="3.5" rx="1.25"/>
    <path d="M8.5 13.75l2.4 2.4 4.6-4.9"/>
  </g>
  </symbol>
  <symbol id="ic-schedule" viewBox="0 0 24 24"><title>근무표</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <rect x="4" y="6" width="16" height="14" rx="2.5"/>
    <path d="M4 11h16M8 3.75v4.5M16 3.75v4.5"/>
    <path d="M8.5 15.25h2M13.5 15.25h2"/>
  </g>
  </symbol>
  <symbol id="ic-search" viewBox="0 0 24 24"><title>검색</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <circle cx="10.5" cy="10.5" r="6.5"/>
    <path d="M15.4 15.4l5.1 5.1"/>
  </g>
  </symbol>
  <symbol id="ic-settlement" viewBox="0 0 24 24"><title>정산 · 입금 비교</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M5 3.5h14v17l-3-1.5-4 1.5-4-1.5-3 1.5z"/>
    <path d="M8.5 7.5h7M8.5 11h4M8.5 15h7"/>
  </g>
  </symbol>
  <symbol id="ic-settings" viewBox="0 0 24 24"><title>설정</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M3.5 7.75h8.25M17.25 7.75h3.25"/>
    <circle cx="14.5" cy="7.75" r="2.5"/>
    <path d="M3.5 16.25h3.25M12.25 16.25h8.25"/>
    <circle cx="9.5" cy="16.25" r="2.5"/>
  </g>
  </symbol>
  <symbol id="ic-shield" viewBox="0 0 24 24"><title>자동 처리 권한</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 3.2 5.4 5.9v5.4c0 4.1 2.7 7.7 6.6 9.1 3.9-1.4 6.6-5 6.6-9.1V5.9z"/>
  </g>
  </symbol>
  <symbol id="ic-signal" viewBox="0 0 24 24"><title>연결 상태</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M4.75 20V16.5M9.75 20v-7M14.75 20v-11M19.75 20V4.75"/>
  </g>
  </symbol>
  <symbol id="ic-store" viewBox="0 0 24 24"><title>매장</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M3.5 8.75L5.25 4.5h13.5l1.75 4.25z"/>
    <path d="M5.5 8.75V20.5h13V8.75"/>
    <path d="M9.75 20.5v-5.25h4.5v5.25"/>
  </g>
  </symbol>
  <symbol id="ic-sync" viewBox="0 0 24 24"><title>동기화</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M19.5 11a7.5 7.5 0 0 0-12.8-4.3L4.5 8.9"/>
    <path d="M4.5 13a7.5 7.5 0 0 0 12.8 4.3l2.2-2.2"/>
    <path d="M4.5 4.25V9h4.75M19.5 19.75V15h-4.75"/>
  </g>
  </symbol>
  <symbol id="ic-today" viewBox="0 0 24 24"><title>오늘 · 브리핑</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <rect x="4.75" y="4.5" width="14.5" height="16" rx="2.5"/>
    <rect x="9" y="2.5" width="6" height="3.75" rx="1.25"/>
    <path d="M8.5 11.75h7M8.5 15.75h4.25"/>
  </g>
  </symbol>
  <symbol id="ic-warn" viewBox="0 0 24 24"><title>주의</title>
<g fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 4.25l8.75 15.25H3.25z"/>
    <path d="M12 10v4"/>
    <path d="M12 16.75h.01"/>
  </g>
  </symbol>
`;

export function IconSprite() {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      style={{ position: 'absolute', width: 0, height: 0, overflow: 'hidden' }}
      dangerouslySetInnerHTML={{ __html: SPRITE }}
    />
  );
}
