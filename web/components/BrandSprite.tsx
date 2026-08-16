/* eslint-disable */
/**
 * 생성물 — `scripts/build-brand-sprite.mjs` 가 만든다. **직접 고치지 마라.**
 * 원본은 `design/캐릭터/svg/` 이고 브랜드 색이 바뀌면 원본을 고친 뒤 재생성한다.
 *
 *   #brand-mark — 내비·헤더 브랜드 심볼 (최소 32px) (H-mascot-logo/H1-sly-face-mark.svg)
 *   #brand-lockup — 로그인 서비스 락업 (최소 120px) (H-mascot-logo/H3-horizontal-lockup.svg)
 *   #brand-wave — 온보딩 첫 화면 · 직원 합류 (최소 64px) (D-kitsch/D5-body-wave.svg)
 *   #brand-thumbsup — 등록 완료 · 축하 (최소 64px) (I-comic-expressions/I4-deadpan-thumbsup.svg)
 *   #brand-shrug — D-day 도달 — 예상된 상황 안내 (최소 64px) (I-comic-expressions/I2-sideeye-shrug.svg)
 *   #brand-today — 내비 "오늘" (24px) (J-service-icons/J1-dashboard.svg)
 *   #brand-store — 내비 "매장" (24px) (J-service-icons/J2-inventory.svg)
 *   #brand-ops — 내비 "운영" (24px) (J-service-icons/J3-schedule.svg)
 *
 * drift 는 `lib/brand-sprite.test.ts` 가 잡는다.
 */
const SPRITE = `
  <symbol id="brand-mark" viewBox="0 0 140 140"><title>마이파이소 dimensional sly cow mascot face mark with round glasses</title>
<defs>
    <radialGradient id="h1-fur" cx="42%" cy="24%" r="78%">
      <stop offset="0" stop-color="#D97757"/>
      <stop offset="0.62" stop-color="#D97757"/>
      <stop offset="1" stop-color="#C15F3C"/>
    </radialGradient>
    <linearGradient id="h1-horn" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#F3BFA6"/>
      <stop offset="0.44" stop-color="#D97757"/>
      <stop offset="1" stop-color="#C15F3C"/>
    </linearGradient>
    <radialGradient id="h1-muzzle" cx="42%" cy="28%" r="76%">
      <stop offset="0" stop-color="#FFF8F0"/>
      <stop offset="0.42" stop-color="#F3BFA6"/>
      <stop offset="1" stop-color="#F6AE8E"/>
    </radialGradient>
    <filter id="h1-soft" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="1.4"/>
    </filter>
  </defs>
  <ellipse cx="70" cy="127" rx="40" ry="6" fill="#3D2B24" opacity="0.12" filter="url(#h1-soft)"/>
  <path d="M38 49 C27 42 21 26 25 12 C31 27 40 35 52 39 C49 44 44 47 38 49 Z" fill="url(#h1-horn)"/>
  <path d="M102 49 C113 42 119 26 115 12 C109 27 100 35 88 39 C91 44 96 47 102 49 Z" fill="url(#h1-horn)"/>
  <path d="M34 61 C23 52 12 56 12 66 C12 76 25 79 39 70 Z" fill="url(#h1-fur)"/>
  <path d="M106 61 C117 52 128 56 128 66 C128 76 115 79 101 70 Z" fill="url(#h1-fur)"/>
  <path d="M37 50 C44 34 56 29 70 29 C88 29 101 39 106 56 C112 76 107 101 92 114 C80 124 59 124 47 114 C31 101 26 76 33 58 C34 55 35 52 37 50 Z" fill="url(#h1-fur)"/>
  <path d="M45 36 C51 31 59 29 68 29 L69 51 C60 52 52 58 47 67 L36 78 C31 66 33 51 45 36 Z" fill="#FFF8F0"/>
  <path d="M41 91 C48 78 56 72 70 72 C84 72 92 78 99 91 C96 107 86 118 70 120 C54 118 44 107 41 91 Z" fill="#FFF8F0" opacity="0.94"/>
  <ellipse cx="54" cy="71" rx="14" ry="10" transform="rotate(-5 54 71)" fill="#FFF8F0"/>
  <ellipse cx="86" cy="69" rx="14" ry="10" transform="rotate(4 86 69)" fill="#FFF8F0"/>
  <ellipse cx="58" cy="72" rx="6.6" ry="7.2" fill="#C15F3C"/>
  <ellipse cx="90" cy="70" rx="6.6" ry="7.2" fill="#C15F3C"/>
  <circle cx="59.5" cy="72.5" r="3.7" fill="#3D2B24"/>
  <circle cx="91.5" cy="70.5" r="3.7" fill="#3D2B24"/>
  <circle cx="56.8" cy="69.2" r="1.5" fill="#FFF8F0"/>
  <circle cx="88.8" cy="67.2" r="1.5" fill="#FFF8F0"/>
  <path d="M39 64 Q54 56 68 63 L67 69 Q54 65 40 69 Z" fill="url(#h1-fur)"/>
  <path d="M72 62 Q87 54 101 61 L100 67 Q87 63 73 68 Z" fill="url(#h1-fur)"/>
  <path d="M41 57 Q53 48 65 56" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round" opacity="0.82"/>
  <path d="M76 55 Q88 50 99 57" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round" opacity="0.82"/>
  <ellipse cx="70" cy="94" rx="27" ry="19" fill="url(#h1-muzzle)" stroke="#F1E3D3" stroke-width="4"/>
  <ellipse cx="60" cy="92" rx="4" ry="5.5" fill="#3D2B24"/>
  <ellipse cx="80" cy="92" rx="4" ry="5.5" fill="#3D2B24"/>
  <ellipse cx="58.7" cy="90.3" rx="1.1" ry="1.6" fill="#F3BFA6"/>
  <ellipse cx="78.7" cy="90.3" rx="1.1" ry="1.6" fill="#F3BFA6"/>
  <path d="M57 104 Q69 108 83 99" fill="none" stroke="#3D2B24" stroke-width="3.5" stroke-linecap="round"/>
  <g class="glasses" fill="none" stroke="#3D2B24" stroke-width="3.4" stroke-linecap="round">
    <path d="M39.5 66.5 L26 62"/>
    <path d="M102.5 64.5 L116 61"/>
    <path d="M67.5 64.4 Q71 60.5 74.5 62.4"/>
  </g>
  <ellipse class="glasses-rim" cx="54" cy="71" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/>
  <ellipse class="glasses-rim" cx="88" cy="69" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/>
  </symbol>
  <symbol id="brand-lockup" viewBox="0 0 480 150"><title>마이파이소 dimensional mascot horizontal logo lockup with round glasses</title>
<defs>
    <radialGradient id="h3-fur" cx="42%" cy="24%" r="78%"><stop offset="0" stop-color="#D97757"/><stop offset="0.62" stop-color="#D97757"/><stop offset="1" stop-color="#C15F3C"/></radialGradient>
    <linearGradient id="h3-horn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F3BFA6"/><stop offset="0.44" stop-color="#D97757"/><stop offset="1" stop-color="#C15F3C"/></linearGradient>
    <radialGradient id="h3-muzzle" cx="42%" cy="28%" r="76%"><stop offset="0" stop-color="#FFF8F0"/><stop offset="0.42" stop-color="#F3BFA6"/><stop offset="1" stop-color="#F6AE8E"/></radialGradient>
  </defs>
  <g transform="translate(3 5) scale(.96)">
    <path d="M38 49 C27 42 21 26 25 12 C31 27 40 35 52 39 C49 44 44 47 38 49 Z" fill="url(#h3-horn)"/><path d="M102 49 C113 42 119 26 115 12 C109 27 100 35 88 39 C91 44 96 47 102 49 Z" fill="url(#h3-horn)"/>
    <path d="M34 61 C23 52 12 56 12 66 C12 76 25 79 39 70 Z" fill="url(#h3-fur)"/><path d="M106 61 C117 52 128 56 128 66 C128 76 115 79 101 70 Z" fill="url(#h3-fur)"/>
    <path d="M37 50 C44 34 56 29 70 29 C88 29 101 39 106 56 C112 76 107 101 92 114 C80 124 59 124 47 114 C31 101 26 76 33 58 C34 55 35 52 37 50 Z" fill="url(#h3-fur)"/>
    <path d="M45 36 C51 31 59 29 68 29 L69 51 C60 52 52 58 47 67 L36 78 C31 66 33 51 45 36 Z" fill="#FFF8F0"/>
    <path d="M41 91 C48 78 56 72 70 72 C84 72 92 78 99 91 C96 107 86 118 70 120 C54 118 44 107 41 91 Z" fill="#FFF8F0" opacity="0.94"/>
    <ellipse cx="54" cy="71" rx="14" ry="10" fill="#FFF8F0"/><ellipse cx="86" cy="69" rx="14" ry="10" fill="#FFF8F0"/>
    <ellipse cx="58" cy="72" rx="6.6" ry="7.2" fill="#C15F3C"/><ellipse cx="90" cy="70" rx="6.6" ry="7.2" fill="#C15F3C"/>
    <circle cx="59.5" cy="72.5" r="3.7" fill="#3D2B24"/><circle cx="91.5" cy="70.5" r="3.7" fill="#3D2B24"/>
    <path d="M39 64 Q54 56 68 63 L67 69 Q54 65 40 69 Z" fill="url(#h3-fur)"/><path d="M72 62 Q87 54 101 61 L100 67 Q87 63 73 68 Z" fill="url(#h3-fur)"/>
    <path d="M41 57 Q53 48 65 56" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round" opacity="0.82"/><path d="M76 55 Q88 50 99 57" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round" opacity="0.82"/>
    <ellipse cx="70" cy="94" rx="27" ry="19" fill="url(#h3-muzzle)" stroke="#F1E3D3" stroke-width="4"/>
    <ellipse cx="60" cy="92" rx="4" ry="5.5" fill="#3D2B24"/><ellipse cx="80" cy="92" rx="4" ry="5.5" fill="#3D2B24"/><path d="M57 104 Q69 108 83 99" fill="none" stroke="#3D2B24" stroke-width="3.5" stroke-linecap="round"/>
    <g class="glasses" fill="none" stroke="#3D2B24" stroke-width="3.4" stroke-linecap="round">
      <path d="M39.5 66.5 L26 62"/><path d="M102.5 64.5 L116 61"/><path d="M67.5 64.4 Q71 60.5 74.5 62.4"/>
    </g>
    <ellipse class="glasses-rim" cx="54" cy="71" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/><ellipse class="glasses-rim" cx="88" cy="69" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/>
  </g>
  <text x="154" y="72" fill="#3D2B24" font-family="Pretendard, Malgun Gothic, Noto Sans KR, sans-serif" font-size="40" font-weight="800" letter-spacing="-1">마이파이소</text>
  <text x="158" y="100" fill="#C15F3C" font-family="Pretendard, Arial, sans-serif" font-size="12" font-weight="700" letter-spacing="3.8">MY PIE, MY BUSINESS</text>
  <path d="M156 116 H409" stroke="#F1E3D3" stroke-width="6" stroke-linecap="round"/><path d="M156 116 H278" stroke="#D97757" stroke-width="6" stroke-linecap="round"/>
  <circle cx="429" cy="116" r="9" fill="#D97757"/><path d="M421 118 A9 9 0 0 1 429 107 L429 112 A4 4 0 0 0 425 117 Z" fill="#FFF8F0"/>
  </symbol>
  <symbol id="brand-wave" viewBox="6 2 108 116"><title>파이소 — 키치 전신 인사 · 안경 (온보딩 첫 화면)</title>
<!-- 뒷다리 -->
  <rect x="40" y="78" width="8" height="26" rx="4" fill="#FFF8F0" stroke="#3D2B24" stroke-width="3"/>
  <rect x="72" y="78" width="8" height="26" rx="4" fill="#FFF8F0" stroke="#3D2B24" stroke-width="3"/>
  <path d="M82 66 C90 70 91 79 88 86" fill="none" stroke="#3D2B24" stroke-width="3.4" stroke-linecap="round"/>
  <ellipse cx="88" cy="88" rx="3.4" ry="4.6" fill="#D97757" stroke="#3D2B24" stroke-width="2.6"/>
  <!-- 몸통 -->
  <ellipse cx="58" cy="74" rx="24" ry="18" fill="#FFF8F0" stroke="#3D2B24" stroke-width="3.5"/>
  <path d="M44 62 Q56 60 58 70 Q52 80 43 76 Q39 68 44 62 Z" fill="#D97757"/>
  <!-- 앞다리 — 왼쪽은 인사하는 손 -->
  <rect x="62" y="82" width="8.5" height="26" rx="4.2" fill="#FFF8F0" stroke="#3D2B24" stroke-width="3"/>
  <path d="M38 70 C28 64 24 54 26 46" fill="none" stroke="#3D2B24" stroke-width="8.5" stroke-linecap="round"/>
  <path d="M38 70 C28 64 24 54 26 46" fill="none" stroke="#FFF8F0" stroke-width="4.5" stroke-linecap="round"/>
  <circle cx="26" cy="44" r="6" fill="#D97757" stroke="#3D2B24" stroke-width="3"/>
  <!-- 머리 -->
  <g transform="translate(60 36) scale(0.58) translate(-60 -68)">
    <path d="M30 50 C20 44 14 32 13 16 C22 30 30 38 41 42 Z" fill="#F1E3D3" stroke="#3D2B24" stroke-width="6" stroke-linejoin="round"/>
    <path d="M90 50 C100 44 106 32 107 16 C98 30 90 38 79 42 Z" fill="#F1E3D3" stroke="#3D2B24" stroke-width="6" stroke-linejoin="round"/>
    <ellipse cx="25" cy="67" rx="12" ry="7" transform="rotate(-18 25 67)" fill="#D97757" stroke="#3D2B24" stroke-width="6"/>
    <ellipse cx="95" cy="67" rx="12" ry="7" transform="rotate(18 95 67)" fill="#D97757" stroke="#3D2B24" stroke-width="6"/>
    <circle cx="60" cy="68" r="32" fill="#FFF8F0" stroke="#3D2B24" stroke-width="6"/>
    <path d="M72 40 Q88 42 86 56 Q77 62 69 54 Q66 44 72 40 Z" fill="#D97757"/>
    <circle cx="36" cy="75" r="5" fill="#F6AE8E"/>
    <circle cx="84" cy="75" r="5" fill="#F6AE8E"/>
    <ellipse cx="60" cy="84" rx="17" ry="11.5" fill="#F3BFA6" stroke="#3D2B24" stroke-width="5"/>
    <ellipse cx="54" cy="84" rx="2.3" ry="3.3" fill="#3D2B24"/>
    <ellipse cx="66" cy="84" rx="2.3" ry="3.3" fill="#3D2B24"/>
    <!-- 웃는 눈 — 안경을 얹으면서 호를 렌즈 중심(x47·x73)으로 옮기고 획을 6.5→5 로 낮췄다.
         이 머리는 scale(0.58) 안에 있어 표시 크기 73px 에서 머리 1단위 = 0.39px 다.
         원래 치수(획 6.5 · 폭 10)로는 호 획이 렌즈 구멍보다 두꺼워 림과 붙어 소용돌이가 된다. -->
    <g fill="none" stroke="#3D2B24" stroke-width="5" stroke-linecap="round">
      <path d="M43.2 64.6 Q47 59 50.8 64.6"/>
      <path d="M69.2 64.6 Q73 59 76.8 64.6"/>
    </g>
    <!-- 라운드 판토 안경 — 머리 그룹 안에 넣어 translate/scale(0.58) 을 그대로 상속시킨다 -->
    <g fill="none" stroke="#3D2B24" stroke-width="4" stroke-linecap="round">
      <path d="M38.1 59 L25.5 61.5"/>
      <path d="M81.9 59 L94.5 61.5"/>
      <path d="M55.9 59 Q60 56.2 64.1 59"/>
    </g>
    <ellipse class="glasses-rim" cx="47" cy="64" rx="10.5" ry="9.5" fill="none" stroke="#3D2B24" stroke-width="4"/>
    <ellipse class="glasses-rim" cx="73" cy="64" rx="10.5" ry="9.5" fill="none" stroke="#3D2B24" stroke-width="4"/>
  </g>
  </symbol>
  <symbol id="brand-thumbsup" viewBox="0 0 195 200"><title>마이파이소 dimensional deadpan thumbs-up mascot with round glasses</title>
<defs>
    <radialGradient id="i4-fur" cx="42%" cy="24%" r="78%"><stop offset="0" stop-color="#D97757"/><stop offset="0.62" stop-color="#D97757"/><stop offset="1" stop-color="#C15F3C"/></radialGradient>
    <linearGradient id="i4-horn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F3BFA6"/><stop offset="0.44" stop-color="#D97757"/><stop offset="1" stop-color="#C15F3C"/></linearGradient>
    <radialGradient id="i4-muzzle" cx="42%" cy="28%" r="76%"><stop offset="0" stop-color="#FFF8F0"/><stop offset="0.42" stop-color="#F3BFA6"/><stop offset="1" stop-color="#F6AE8E"/></radialGradient>
  </defs>
  <ellipse cx="111" cy="191" rx="59" ry="7" fill="#3D2B24" opacity="0.12"/>
  <path d="M61 194 C62 151 78 128 111 128 C144 128 160 151 161 194 Z" fill="url(#i4-fur)"/>
  <path d="M98 181 A23 23 0 0 1 119 156 L120 169 A11 11 0 0 0 109 181 Z" fill="#FFF8F0"/>
  <path d="M64 171 C48 169 34 160 31 148 C29 138 36 131 46 132 C57 133 65 144 68 153" fill="none" stroke="#C15F3C" stroke-width="17" stroke-linecap="round"/>
  <path d="M35 140 C28 130 29 118 36 113 C42 109 48 113 49 121 L50 132" fill="url(#i4-fur)"/>
  <path d="M39 118 V91 C39 84 49 83 51 90 L54 116" fill="url(#i4-fur)"/>
  <path d="M49 137 Q56 145 61 156" fill="none" stroke="#D97757" stroke-width="3" stroke-linecap="round"/>
  <g transform="translate(41 8)">
    <path d="M38 49 C27 42 21 26 25 12 C31 27 40 35 52 39 C49 44 44 47 38 49 Z" fill="url(#i4-horn)"/><path d="M102 49 C113 42 119 26 115 12 C109 27 100 35 88 39 C91 44 96 47 102 49 Z" fill="url(#i4-horn)"/>
    <path d="M34 61 C23 52 12 56 12 66 C12 76 25 79 39 70 Z" fill="url(#i4-fur)"/><path d="M106 61 C117 52 128 56 128 66 C128 76 115 79 101 70 Z" fill="url(#i4-fur)"/>
    <path d="M37 50 C44 34 56 29 70 29 C88 29 101 39 106 56 C112 76 107 101 92 114 C80 124 59 124 47 114 C31 101 26 76 33 58 C34 55 35 52 37 50 Z" fill="url(#i4-fur)"/>
    <path d="M45 36 C51 31 59 29 68 29 L69 51 C60 52 52 58 47 67 L36 78 C31 66 33 51 45 36 Z" fill="#FFF8F0"/><path d="M41 91 C48 78 56 72 70 72 C84 72 92 78 99 91 C96 107 86 118 70 120 C54 118 44 107 41 91 Z" fill="#FFF8F0"/>
    <ellipse cx="54" cy="71" rx="14" ry="10" fill="#FFF8F0"/><ellipse cx="86" cy="69" rx="14" ry="10" fill="#FFF8F0"/><ellipse cx="58" cy="72" rx="6.6" ry="7.2" fill="#C15F3C"/><ellipse cx="90" cy="70" rx="6.6" ry="7.2" fill="#C15F3C"/><circle cx="59.5" cy="72.5" r="3.7" fill="#3D2B24"/><circle cx="91.5" cy="70.5" r="3.7" fill="#3D2B24"/>
    <path d="M39 64 Q54 56 68 63 L67 69 Q54 65 40 69 Z" fill="url(#i4-fur)"/><path d="M72 62 Q87 54 101 61 L100 67 Q87 63 73 68 Z" fill="url(#i4-fur)"/><path d="M41 57 Q53 48 65 56" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round"/><path d="M76 55 Q88 50 99 57" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round"/>
    <ellipse cx="70" cy="94" rx="27" ry="19" fill="url(#i4-muzzle)" stroke="#F1E3D3" stroke-width="4"/><ellipse cx="60" cy="92" rx="4" ry="5.5" fill="#3D2B24"/><ellipse cx="80" cy="92" rx="4" ry="5.5" fill="#3D2B24"/><path d="M57 104 Q69 108 83 99" fill="none" stroke="#3D2B24" stroke-width="3.5" stroke-linecap="round"/>
    <g class="glasses" fill="none" stroke="#3D2B24" stroke-width="3.4" stroke-linecap="round">
      <path d="M39.5 66.5 L26 62"/><path d="M102.5 64.5 L116 61"/>
      <path d="M67.5 64.4 Q71 60.5 74.5 62.4"/>
    </g>
    <ellipse class="glasses-rim" cx="54" cy="71" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/><ellipse class="glasses-rim" cx="88" cy="69" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/>
  </g>
  </symbol>
  <symbol id="brand-shrug" viewBox="0 0 190 190"><title>마이파이소 dimensional side-eye shrug mascot with round glasses</title>
<defs>
    <radialGradient id="i2-fur" cx="42%" cy="24%" r="78%"><stop offset="0" stop-color="#D97757"/><stop offset="0.62" stop-color="#D97757"/><stop offset="1" stop-color="#C15F3C"/></radialGradient>
    <linearGradient id="i2-horn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F3BFA6"/><stop offset="0.44" stop-color="#D97757"/><stop offset="1" stop-color="#C15F3C"/></linearGradient>
    <radialGradient id="i2-muzzle" cx="42%" cy="28%" r="76%"><stop offset="0" stop-color="#FFF8F0"/><stop offset="0.42" stop-color="#F3BFA6"/><stop offset="1" stop-color="#F6AE8E"/></radialGradient>
  </defs>
  <ellipse cx="106" cy="181" rx="57" ry="7" fill="#3D2B24" opacity="0.12"/>
  <path d="M58 184 C59 143 74 122 106 122 C138 122 153 143 154 184 Z" fill="url(#i2-fur)"/>
  <path d="M55 164 C39 170 20 165 14 153 C10 145 15 138 23 140 L37 147 L31 137 C28 131 31 125 37 124 C43 124 46 130 49 136 L60 150 C66 158 63 162 55 164 Z" fill="url(#i2-fur)"/>
  <path d="M22 151 Q37 158 54 154 M34 137 Q42 143 46 151" fill="none" stroke="#C15F3C" stroke-width="3" stroke-linecap="round"/>
  <g transform="translate(36 2)">
    <path d="M38 49 C27 42 21 26 25 12 C31 27 40 35 52 39 C49 44 44 47 38 49 Z" fill="url(#i2-horn)"/><path d="M102 49 C113 42 119 26 115 12 C109 27 100 35 88 39 C91 44 96 47 102 49 Z" fill="url(#i2-horn)"/>
    <path d="M34 61 C23 52 12 56 12 66 C12 76 25 79 39 70 Z" fill="url(#i2-fur)"/><path d="M106 61 C117 52 128 56 128 66 C128 76 115 79 101 70 Z" fill="url(#i2-fur)"/>
    <path d="M37 50 C44 34 56 29 70 29 C88 29 101 39 106 56 C112 76 107 101 92 114 C80 124 59 124 47 114 C31 101 26 76 33 58 C34 55 35 52 37 50 Z" fill="url(#i2-fur)"/>
    <path d="M45 36 C51 31 59 29 68 29 L69 51 C60 52 52 58 47 67 L36 78 C31 66 33 51 45 36 Z" fill="#FFF8F0"/>
    <path d="M41 91 C48 78 56 72 70 72 C84 72 92 78 99 91 C96 107 86 118 70 120 C54 118 44 107 41 91 Z" fill="#FFF8F0"/>
    <ellipse cx="54" cy="71" rx="14" ry="10" fill="#FFF8F0"/><ellipse cx="86" cy="69" rx="14" ry="10" fill="#FFF8F0"/>
    <ellipse cx="62" cy="72" rx="6.6" ry="7.2" fill="#C15F3C"/><ellipse cx="94" cy="70" rx="6.6" ry="7.2" fill="#C15F3C"/><circle cx="63.5" cy="72.5" r="3.7" fill="#3D2B24"/><circle cx="95.5" cy="70.5" r="3.7" fill="#3D2B24"/>
    <path d="M39 64 Q54 56 68 63 L67 69 Q54 65 40 69 Z" fill="url(#i2-fur)"/><path d="M72 62 Q87 54 101 61 L100 67 Q87 63 73 68 Z" fill="url(#i2-fur)"/>
    <path d="M41 57 Q53 48 65 56" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round"/><path d="M76 54 Q89 48 100 56" fill="none" stroke="#3D2B24" stroke-width="3.2" stroke-linecap="round"/>
    <ellipse cx="70" cy="94" rx="27" ry="19" fill="url(#i2-muzzle)" stroke="#F1E3D3" stroke-width="4"/><ellipse cx="60" cy="92" rx="4" ry="5.5" fill="#3D2B24"/><ellipse cx="80" cy="92" rx="4" ry="5.5" fill="#3D2B24"/><path d="M58 104 Q70 108 84 98" fill="none" stroke="#3D2B24" stroke-width="3.5" stroke-linecap="round"/>
    <g class="glasses" fill="none" stroke="#3D2B24" stroke-width="3.4" stroke-linecap="round">
      <path d="M41.5 66.5 L28 62"/><path d="M104.5 64.5 L118 61"/>
      <path d="M69.5 64.4 Q73 60.5 76.5 62.4"/>
    </g>
    <ellipse class="glasses-rim" cx="56" cy="71" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/><ellipse class="glasses-rim" cx="90" cy="69" rx="15.5" ry="13.5" fill="#FFF8F0" fill-opacity="0.16" stroke="#3D2B24" stroke-width="3.4"/>
  </g>
  </symbol>
  <symbol id="brand-today" viewBox="0 0 64 64"><title>마이파이소 dashboard service icon</title>
<rect x="3" y="3" width="58" height="58" rx="15" fill="#FBEFE9"/>
  <rect x="10" y="12" width="40" height="34" rx="7" fill="#FFF8F0" stroke="#D97757" stroke-width="3"/>
  <path d="M16 38 V30 M23 38 V24 M30 38 V28" stroke="#C15F3C" stroke-width="4" stroke-linecap="round"/>
  <path d="M37 30 A8 8 0 1 1 45 22 L41 26 Z" fill="#D97757"/>
  <path d="M37 30 V22 H45" fill="none" stroke="#3D2B24" stroke-width="2.5" stroke-linejoin="round"/>
  <g>
    <circle cx="50" cy="49" r="12.5" fill="#FFF8F0" stroke="#D97757" stroke-width="1.5"/>
    <path d="M45 42 C42 40 41 37 42 35 C43 38 45 39 47 40 Z M55 42 C58 40 59 37 58 35 C57 38 55 39 53 40 Z" fill="#C15F3C"/>
    <ellipse cx="42.5" cy="48" rx="3" ry="2" fill="#D97757"/><ellipse cx="57.5" cy="48" rx="3" ry="2" fill="#D97757"/>
    <ellipse cx="50" cy="49.5" rx="8.5" ry="9.5" fill="#D97757"/>
    <path d="M43 50 A8 8 0 0 1 49 40 L49 45 A4 4 0 0 0 46 49 Z" fill="#FFF8F0"/>
    <!-- 렌즈 면 — 24px 에서 안경이 얼굴을 가로지르는 검은 띠로 뭉치지 않게, 눈 흰자를 렌즈 크기까지 키워 크림 원반으로 쓴다. 림(아래)이 이 원반의 테두리가 된다 --><ellipse cx="47" cy="48" rx="3.1" ry="2.7" fill="#FFF8F0"/><ellipse cx="53.2" cy="47.7" rx="3.1" ry="2.7" fill="#FFF8F0"/>
    <path d="M45.2 47.6 H48.8 M51.5 47.3 H54.9" stroke="#C15F3C" stroke-width="1.2" stroke-linecap="round"/>
    <ellipse cx="50" cy="54" rx="5.8" ry="4.3" fill="#F3BFA6" stroke="#F1E3D3" stroke-width="1"/>
    <circle cx="48" cy="53.5" r=".8" fill="#3D2B24"/><circle cx="52" cy="53.5" r=".8" fill="#3D2B24"/>
    <g fill="none" stroke="#3D2B24" stroke-width="1.5" stroke-linecap="round"><path d="M44.1 47.6 L41.6 46.6"/><path d="M56.1 47.3 L58.6 46.3"/></g>
    <ellipse class="glasses-rim" cx="47" cy="48" rx="3.1" ry="2.7" fill="none" stroke="#3D2B24" stroke-width="1.1"/><ellipse class="glasses-rim" cx="53.2" cy="47.7" rx="3.1" ry="2.7" fill="none" stroke="#3D2B24" stroke-width="1.1"/>
  </g>
  </symbol>
  <symbol id="brand-store" viewBox="0 0 64 64"><title>마이파이소 inventory service icon</title>
<rect x="3" y="3" width="58" height="58" rx="15" fill="#FBEFE9"/>
  <path d="M11 21 L27 13 L43 21 L27 29 Z" fill="#D97757"/>
  <path d="M11 21 V38 L27 47 V29 Z" fill="#C15F3C"/>
  <path d="M43 21 V38 L27 47 V29 Z" fill="#FFF8F0" stroke="#D97757" stroke-width="2" stroke-linejoin="round"/>
  <path d="M20 17 L35 25" stroke="#F1E3D3" stroke-width="3" stroke-linecap="round"/>
  <path d="M33 35 H39 M33 40 H37" stroke="#C15F3C" stroke-width="2.5" stroke-linecap="round"/>
  <g>
    <circle cx="50" cy="49" r="12.5" fill="#FFF8F0" stroke="#D97757" stroke-width="1.5"/>
    <path d="M45 42 C42 40 41 37 42 35 C43 38 45 39 47 40 Z M55 42 C58 40 59 37 58 35 C57 38 55 39 53 40 Z" fill="#C15F3C"/>
    <ellipse cx="42.5" cy="48" rx="3" ry="2" fill="#D97757"/><ellipse cx="57.5" cy="48" rx="3" ry="2" fill="#D97757"/>
    <ellipse cx="50" cy="49.5" rx="8.5" ry="9.5" fill="#D97757"/><path d="M43 50 A8 8 0 0 1 49 40 L49 45 A4 4 0 0 0 46 49 Z" fill="#FFF8F0"/>
    <!-- 렌즈 면 — 24px 에서 안경이 얼굴을 가로지르는 검은 띠로 뭉치지 않게, 눈 흰자를 렌즈 크기까지 키워 크림 원반으로 쓴다. 림(아래)이 이 원반의 테두리가 된다 --><ellipse cx="47" cy="48" rx="3.1" ry="2.7" fill="#FFF8F0"/><ellipse cx="53.2" cy="47.7" rx="3.1" ry="2.7" fill="#FFF8F0"/><path d="M45.2 47.6 H48.8 M51.5 47.3 H54.9" stroke="#C15F3C" stroke-width="1.2" stroke-linecap="round"/>
    <ellipse cx="50" cy="54" rx="5.8" ry="4.3" fill="#F3BFA6" stroke="#F1E3D3" stroke-width="1"/><circle cx="48" cy="53.5" r=".8" fill="#3D2B24"/><circle cx="52" cy="53.5" r=".8" fill="#3D2B24"/>
    <g fill="none" stroke="#3D2B24" stroke-width="1.5" stroke-linecap="round"><path d="M44.1 47.6 L41.6 46.6"/><path d="M56.1 47.3 L58.6 46.3"/></g>
    <ellipse class="glasses-rim" cx="47" cy="48" rx="3.1" ry="2.7" fill="none" stroke="#3D2B24" stroke-width="1.1"/><ellipse class="glasses-rim" cx="53.2" cy="47.7" rx="3.1" ry="2.7" fill="none" stroke="#3D2B24" stroke-width="1.1"/>
  </g>
  </symbol>
  <symbol id="brand-ops" viewBox="0 0 64 64"><title>마이파이소 schedule service icon</title>
<rect x="3" y="3" width="58" height="58" rx="15" fill="#FBEFE9"/>
  <rect x="10" y="13" width="39" height="36" rx="7" fill="#FFF8F0" stroke="#D97757" stroke-width="3"/>
  <path d="M11 23 H48" stroke="#D97757" stroke-width="4"/>
  <path d="M19 10 V18 M39 10 V18" stroke="#3D2B24" stroke-width="3" stroke-linecap="round"/>
  <path d="M18 31 H23 M29 31 H34 M40 31 H44 M18 39 H23 M29 39 H34" stroke="#C15F3C" stroke-width="3" stroke-linecap="round"/>
  <g>
    <circle cx="50" cy="49" r="12.5" fill="#FFF8F0" stroke="#D97757" stroke-width="1.5"/>
    <path d="M45 42 C42 40 41 37 42 35 C43 38 45 39 47 40 Z M55 42 C58 40 59 37 58 35 C57 38 55 39 53 40 Z" fill="#C15F3C"/>
    <ellipse cx="42.5" cy="48" rx="3" ry="2" fill="#D97757"/><ellipse cx="57.5" cy="48" rx="3" ry="2" fill="#D97757"/><ellipse cx="50" cy="49.5" rx="8.5" ry="9.5" fill="#D97757"/>
    <path d="M43 50 A8 8 0 0 1 49 40 L49 45 A4 4 0 0 0 46 49 Z" fill="#FFF8F0"/><!-- 렌즈 면 — 24px 에서 안경이 얼굴을 가로지르는 검은 띠로 뭉치지 않게, 눈 흰자를 렌즈 크기까지 키워 크림 원반으로 쓴다. 림(아래)이 이 원반의 테두리가 된다 --><ellipse cx="47" cy="48" rx="3.1" ry="2.7" fill="#FFF8F0"/><ellipse cx="53.2" cy="47.7" rx="3.1" ry="2.7" fill="#FFF8F0"/><path d="M45.2 47.6 H48.8 M51.5 47.3 H54.9" stroke="#C15F3C" stroke-width="1.2" stroke-linecap="round"/>
    <ellipse cx="50" cy="54" rx="5.8" ry="4.3" fill="#F3BFA6" stroke="#F1E3D3" stroke-width="1"/><circle cx="48" cy="53.5" r=".8" fill="#3D2B24"/><circle cx="52" cy="53.5" r=".8" fill="#3D2B24"/>
    <g fill="none" stroke="#3D2B24" stroke-width="1.5" stroke-linecap="round"><path d="M44.1 47.6 L41.6 46.6"/><path d="M56.1 47.3 L58.6 46.3"/></g>
    <ellipse class="glasses-rim" cx="47" cy="48" rx="3.1" ry="2.7" fill="none" stroke="#3D2B24" stroke-width="1.1"/><ellipse class="glasses-rim" cx="53.2" cy="47.7" rx="3.1" ry="2.7" fill="none" stroke="#3D2B24" stroke-width="1.1"/>
  </g>
  </symbol>
`;

export function BrandSprite() {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      style={{ position: 'absolute', width: 0, height: 0, overflow: 'hidden' }}
      dangerouslySetInnerHTML={{ __html: SPRITE }}
    />
  );
}
