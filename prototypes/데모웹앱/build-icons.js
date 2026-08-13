/* UI 아이콘 → 데모 산출물 주입기
 *
 * 앱버전의 아이콘 자리를 이모지가 채우고 있다(감사 시점 125회 · 50종).
 * 이모지는 글꼴이 그리므로 플랫폼마다 모양·굵기·색이 제각각이고, 브랜드 팔레트를 따르지 않으며,
 * 24px 탭바에서 획이 뭉갠다. 여기서는 그 자리를 인라인 SVG 스프라이트로 바꾼다.
 *
 *   node build-icons.js            # 드라이런(기본) — 아무것도 쓰지 않는다
 *   node build-icons.js --check    # 원본 검증만
 *   node build-icons.js --map      # 이모지→아이콘 매핑표 (markdown)
 *   node build-icons.js --audit    # 대상 파일의 이모지 실측 (매핑표가 현실과 맞는지)
 *   node build-icons.js --raster   # 24px 1x 래스터 판독 게이트 + 컨택트시트
 *   node build-icons.js --write    # 실제 주입
 *
 * **기본이 드라이런인 것은 의도다.** 지금 앱버전/index.html 은 다른 작업자가 <script id="model"> 을
 * 대대적으로 고치는 중이라, 이 생성기가 손을 대면 남의 작업 중인 파일을 건드리게 된다.
 * 쓰는 일은 --write 를 명시적으로 적을 때만 일어난다.
 *
 * 원본은 `아이콘/*.svg` 뿐이다 — 데모 안의 스프라이트를 직접 고치지 말고 여기서 다시 생성할 것.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = __dirname;
const SRC_DIR = path.join(ROOT, '아이콘');
const OUT = path.join(ROOT, 'e2e-결과');

/* 대상은 --out 으로 갈아끼운다. 기본값이 원본이라 손이 미끄러지면 남의 작업 파일을 덮어쓰므로,
   사본에 시험할 때는 반드시 --out 을 준다. --out=경로 · --out 경로 둘 다 받는다. */
function optPath(name) {
  const i = process.argv.indexOf(`--${name}`);
  if (i >= 0 && process.argv[i + 1] && !process.argv[i + 1].startsWith('--')) return path.resolve(process.argv[i + 1]);
  const eq = process.argv.find(a => a.startsWith(`--${name}=`));
  return eq ? path.resolve(eq.slice(name.length + 3)) : null;
}
const TARGETS = [optPath('out') || path.join(ROOT, '앱버전', 'index.html')];

/* ── 역할 분담 (이것이 이 파일의 설계 전제다) ────────────────────────────────
 * 이 산출물에는 이미 캐릭터 계열 서비스 아이콘 ast-J1~J6 이 있고, **카드 머리에서 실제로 쓰인다** —
 * J3 근무표(F03) · J4 근태(F04)·급여 · J5 마진(F05) · J2 재고·발주(F07) · J6 고객문의(F08).
 * 그런데 같은 도메인이 다른 화면에서는 🗓️ ⏱️ 💰 📦 💬 로도 그려진다. 한 도메인이 두 가지 그림을 갖고 있다.
 *
 * 그래서 이모지를 전부 새 UI 아이콘으로 바꾸면 **세 번째 그림**이 생긴다. 그건 정리가 아니라 악화다.
 * 경계를 표면(surface)으로 긋는다:
 *
 *   ast-J*  = 기능 도메인 마크. 카드 머리에서 "이건 F0x 기능"이라고 알리는 브랜드 배지.
 *   ui-*    = 화면 크롬. 탭바 · 헤더 액션 · 상태 배너 · 인라인 어포던스(촬영·검색·잠금·동기화).
 *
 * 따라서 📦 재고·💰 마진·💬 고객문의·⏱️ 근태 같은 **카드 머리 이모지는 여기서 아이콘을 새로 만들지 않는다** —
 * 이미 있는 ast('J*') 로 통일하는 것이 맞고, 그건 주입하는 쪽 작업이다(아래 --map 의 '유지/이관' 열).
 *
 * 표면이 다르면 같은 낱말이라도 그림이 갈릴 수 있다(근무표 탭 ui-schedule ↔ 근무표 카드 ast-J3).
 * 탭바 4칸은 한 가족처럼 보여야 하는데 거기에 브랜드 배지 하나만 섞으면 그 칸만 튀기 때문이다.
 * 이 예외는 반드시 astOverlap 에 사유를 적는다 — 아래 검증이 사유 없는 중복을 막는다. */

/* 브랜드 팔레트 외 색은 소스에 들어올 수 없다. 상태 의미색이 아이콘에 섞이면
   StatusBadge 규약이 무너진다(캐릭터/README.md §색과 같은 이유). */
const PALETTE = ['#D97757', '#C15F3C', '#FBEFE9', '#3D2B24'];
/* 비교는 전부 소문자로 한다 — 목록에 'currentColor' 를 그대로 넣어 두면 소문자로 접은 값과 안 맞아
   정상 소스가 통째로 팔레트 위반으로 뜬다(실제로 24종 전부가 그렇게 붉어졌다). */
const ALLOWED_PAINT = new Set(['none', 'currentcolor', ...PALETTE.map(c => c.toLowerCase())]);

/* 24px 1x 판독 게이트 임계값 — 실측으로 두 무리 사이에 세운다(아래 --raster 참조).
   구멍(counter)은 '있어야 할 것'을 센다. 획 두께만 재면 구멍이 메워진 아이콘이 통과한다 —
   캐릭터 렌즈 게이트에서 배운 그대로다. */
const GATE = {
  INK_MIN: 0.05,     // 24×24=576px 중 잉크 비율 하한 — 이 아래는 화면에서 사라진다
  INK_MAX: 0.42,     // 상한 — 이 위는 덩어리로 읽힌다
  INK_LUMA: 200,     // 이 휘도 아래를 잉크로 본다 (종이 #FBEFE9 의 휘도는 238)
  HOLE_MIN_PX: 4,    // 살아남았다고 인정할 구멍의 최소 넓이(px²)
};

/* ── 매핑표 ────────────────────────────────────────────────────────────────
 * replaces 는 '이 아이콘이 대신할 이모지'다. 뜻이 다르면 같은 아이콘으로 뭉뚱그리지 않는다.
 * holes 는 24px 에서 **살아남아야 하는 뚫린 구멍의 개수**다 — 게이트가 이 수를 검사한다.
 * astOverlap 은 ast-J* 와 낱말이 겹치는 예외이며, why 없이는 검증이 통과시키지 않는다. */
const ICONS = [
  { id: 'today',     surface: '탭바',   replaces: ['📋'],       holes: 1, use: '점주 탭 1 · 오늘/브리핑(F01)',
    note: '구멍은 판(板) 안쪽 하나만 센다. 위쪽 집게의 속은 3.75×2 단위라 24px 에서 반드시 메워지는데, 집게는 윤곽만으로도 읽히므로 살아남을 필요가 없다 — 처음에 2개로 적었다가 게이트에 걸렸고, 틀린 쪽은 그림이 아니라 선언이었다' },
  { id: 'ops',       surface: '탭바',   replaces: ['🧭'],       holes: 1, use: '점주 탭 2 · 운영관제(F02)' },
  { id: 'store',     surface: '탭바',   replaces: ['🏪'],       holes: 2, use: '점주 탭 3 · 매장 · 상단 매장 스위처 칩' },
  { id: 'settings',  surface: '탭바',   replaces: ['⚙️'],       holes: 2, use: '점주 탭 4 · 설정',
    note: '톱니 대신 슬라이더다 — 톱니 8개는 24px 에서 이가 서로 붙어 원반이 된다' },
  { id: 'home',      surface: '탭바',   replaces: ['🏠'],       holes: 1, use: '직원 탭 1 · 홈' },
  { id: 'check',     surface: '탭바',   replaces: ['✅'],       holes: 1, use: '직원 탭 2 · 체크리스트' },
  { id: 'schedule',  surface: '탭바',   replaces: ['🗓️', '🗓'], holes: 1, use: '직원 탭 3 · 근무표',
    astOverlap: 'J3',
    why: '카드 머리의 근무표는 ast(J3) 가 맡는다. 탭바 4칸은 한 가족으로 보여야 해서 브랜드 배지를 섞을 수 없다 — 표면이 달라 그림이 갈리는 예외다' },
  { id: 'more',      surface: '탭바',   replaces: ['☰'],        holes: 0, use: '직원 탭 4 · 더보기' },
  { id: 'bell',      surface: '크롬',   replaces: ['🔔'],       holes: 1, use: '상단 알림 액션 · 알림함' },
  { id: 'bell-off',  surface: '크롬',   replaces: ['🔕'],       holes: 1, use: '병합된 알림 · 알림 꺼짐' },
  { id: 'search',    surface: '크롬',   replaces: ['🔍', '🔎'], holes: 1, use: '검색 입력 · 직접 찾기' },
  { id: 'offline',   surface: '크롬',   replaces: ['📴'],       holes: 1, use: '오프라인 토글 · 오프라인 배너' },
  { id: 'sync',      surface: '크롬',   replaces: ['🔄', '🔁'], holes: 0, use: '동기화 상태 · 재시도' },
  { id: 'camera',    surface: '크롬',   replaces: ['📷'],       holes: 1, use: '촬영 FAB · 사진 증빙' },
  { id: 'alert',     surface: '상태',   replaces: ['🚨'],       holes: 1, use: '긴급 배너 · 사고 접수' },
  { id: 'warn',      surface: '상태',   replaces: ['⚠️', '⚠'],  holes: 1, use: '주의 카드 · 제외/유의 안내' },
  { id: 'lock',      surface: '상태',   replaces: ['🔒'],       holes: 2, use: '잠긴 기능 · 동의 웹 주소창 자물쇠' },
  { id: 'signal',    surface: '상태',   replaces: ['📶'],       holes: 0, use: '연결 상태 · 전송 대기' },
  { id: 'people',    surface: '인라인', replaces: ['👥'],       holes: 1, use: '구성원 · 초대' },
  { id: 'consent',   surface: '인라인', replaces: ['🤝'],       holes: 1, use: '동의 · Grant · 권한 위임',
    note: '악수는 24px 에서 손가락 간격이 1px 미만이라 반드시 뭉갠다. 같은 뜻을 문서+체크로 옮겼다 — 이 화면들의 동의는 실제로 문서 동의다. 문서 윤곽은 반드시 닫아야 한다: 처음엔 오른쪽을 열어 두고 체크를 밖에 걸쳤는데, 안쪽이 바깥과 이어져 구멍이 0개가 됐고 24px 에서 찢어진 종이로 읽혔다' },
  { id: 'handraise', surface: '인라인', replaces: ['🙋'],       holes: 1, use: '공석 지원 · 지원 현황' },
  { id: 'pin',       surface: '인라인', replaces: ['📍'],       holes: 2, use: '지도 핀 · 업장 위치' },
  { id: 'key',       surface: '인라인', replaces: ['🔑'],       holes: 1, use: '로그인 문제 · 인증' },
  { id: 'help',      surface: '인라인', replaces: ['❓'],       holes: 1, use: '도움말 · 문의' },
  /* 아래 넷은 카드 머리를 SVG 로 통일하면서 추가했다. 앞의 둘은 크롬(정책·링크)이라 ui-* 가 제자리이고,
     뒤의 둘은 도메인(F06·F10)이지만 대응하는 ast-J 배지가 **아직 없다** —
     J 배지는 캐릭터 파이프라인(build-assets.js) 소관이라 여기서 만들 수 없다.
     배지가 생기면 이 둘은 ast 로 이관하고 여기서 지운다. 그때까지의 임시 자리다. */
  { id: 'shield',    surface: '인라인', replaces: ['🛡️', '🛡'], holes: 1, use: '정책 · 위임 · 자동화 범위' },
  { id: 'link',      surface: '인라인', replaces: ['🔗'],       holes: 1, use: '초대·동의 링크 만료 안내',
    note: '처음에 holes 0 으로 적었는데 래스터가 1 을 셌다 — 두 호가 겹치는 가운데가 24px 에서 닫힌 구멍으로 남는다. 틀린 쪽은 그림이 아니라 선언이었다(today 와 같은 실수)' },
  { id: 'grant',     surface: '인라인', replaces: ['🎯'],       holes: 2, use: '지원사업(F06) 공고',
    astOverlap: null,
    why: 'F06 은 ast-J 배지가 없다. 도메인이지만 배지가 생길 때까지 크롬 어휘를 빌린다' },
  { id: 'campaign',  surface: '인라인', replaces: ['📣'],       holes: 1, use: '캠페인(F10) 발송',
    why: 'F10 도 ast-J 배지가 없다. grant 와 같은 이유의 임시 자리다' },
];

/* 아이콘을 만들지 **않는** 이모지와 그 이유. 전부 갈아치우는 게 목표가 아니므로 근거를 같이 남긴다.
   이 표가 없으면 다음 사람이 "왜 이건 안 바꿨지?"를 다시 조사하게 된다. */
const KEEP = [
  { slotOk:false, emoji: ['📦'], why: '카드 머리 도메인 마크 — 이미 ast(J2) 재고·발주가 그 자리를 맡는다. 새 아이콘은 세 번째 그림이 된다', to: "ast('J2')" },
  { slotOk:false, emoji: ['💰'], why: '동상 — ast(J5) 마진(F05)', to: "ast('J5')" },
  { slotOk:false, emoji: ['💬'], why: '동상 — ast(J6) 고객문의(F08)', to: "ast('J6')" },
  { slotOk:false, emoji: ['⏱️', '⏱'], why: '동상 — ast(J4) 근태(F04)', to: "ast('J4')" },
  /* 🎯 📣 는 여기 있었다 — "J7·J8 이 생길 때까지 이모지로 둔다"는 판단이었다.
     그 판단의 전제는 'UI 아이콘으로 채우면 도메인 마크 체계가 반쪽이 된다'였는데,
     실측해 보니 반쪽이 된 쪽은 **카드 머리**였다: 28개는 SVG 인데 이 둘만 컬러 이모지라
     같은 목록(A-STORE 기능 게이트) 안에서 두 어휘가 섞여 "덜 만든 것"으로 읽혔다.
     세 번째 그림이 생기는 경우는 **이미 J 배지가 있는 도메인**에 ui-* 를 또 만들 때인데
     F06·F10 은 J 배지 자체가 없으므로 그 위험이 없다. 그래서 ui-grant · ui-campaign 으로
     임시로 채우고, J7·J8 이 나오면 ast 로 이관한다(ICONS 의 why 에 같은 내용을 적어 뒀다). */
  { emoji: ['🐮'], why: '마스코트 지칭 그 자체다. UI 아이콘으로 바꾸면 캐릭터가 사라진다', to: '유지' },
  { emoji: ['🎉', '👋'], why: '표현(축하·인사)은 마스코트 영역이다 — ast(I4) 엄지척 · ast(D5) 손 흔들기가 이미 있다', to: 'ast(I4)·ast(D5) 검토' },
  { emoji: ['😠', '🔥', '🔧'], why: '사고 분류 칩(고객·안전·시설)의 **분류 표지**다. 아이콘화하면 칩 안에서 글자와 경쟁해 오히려 덜 읽힌다', to: '유지' },
  { emoji: ['🟢', '🔴'], why: '출근/퇴근 버튼의 상태 점이다. 아이콘 슬롯이 아니라 CSS 원이어야 하고, 더 급한 문제가 따로 있다 — 이 둘은 **색으로만** 갈린다(초록 원 vs 빨강 원). 모양이 같아서 색각 이상에서는 구분이 사라진다. 아이콘으로 바꿀 게 아니라 상태를 글자·형태로도 말해야 한다', to: 'CSS 도트 + 형태 구분 (별건 · US-010 접근성)' },
  { emoji: ['🗺️'], why: '지도 "영역"을 가리키는 플레이스홀더 삽화지 아이콘 슬롯이 아니다', to: '유지' },
  { emoji: ['✉'], why: '기기 목업의 상태바 글리프 — 실제 OS 상태바를 흉내 내는 자리라 브랜드 아이콘을 넣으면 목업이 거짓말을 한다', to: '유지' },
  { emoji: ['🤖'], why: '데모 셸의 플랫폼 토글(iOS/Android) — 산출물이 아니라 검수 도구의 표기다', to: '유지' },
  { emoji: ['↔'], why: '아이콘이 아니라 본문 글자다("경로 A↔B")', to: '유지' },
  /* 🛡️ 🔗 도 여기 있었다 — "주입 단계에서 문맥을 보고 개별 판단하라"는 보류였고, 그 판단을 했다:
     둘 다 **카드 머리**에 서므로 SVG 로 통일한다(ui-shield · ui-link). 나머지 셋은 아래에 남는다. */
  { emoji: ['✍'], why: 'Android FAB 라벨이다 — 카드 머리가 아니라 버튼 안 글자라 아이콘 슬롯이 아니다', to: '유지' },
  { emoji: ['📩'], why: '동의 요청 카드 머리지만 뜻이 ui-consent 와 같다 — 주입 단계에서 ico(consent) 로 바꿨다', to: "ico('consent')" },
  { emoji: ['🎁'], why: '체험 혜택 배너의 표현이다. 배너는 카드 머리가 아니고, 혜택의 들뜬 톤이 정보 아이콘으로 바뀌면 문안과 어긋난다', to: '유지' },
];

/* ── 원본 검증 ─────────────────────────────────────────────────────────── */
const errors = [];
const parsed = [];
const seen = new Set();

for (const ic of ICONS) {
  if (seen.has(ic.id)) { errors.push(`[중복] ${ic.id}: 같은 id 가 두 번 선언됐다`); continue; }
  seen.add(ic.id);
  if (ic.astOverlap && !ic.why)
    errors.push(`[역할] ${ic.id}: ast-${ic.astOverlap} 와 겹치는데 사유(why)가 없다 — 겹침은 사유를 적어야 허용된다`);

  const p = path.join(SRC_DIR, `${ic.id}.svg`);
  if (!fs.existsSync(p)) { errors.push(`[누락] 아이콘/${ic.id}.svg`); continue; }
  const raw = fs.readFileSync(p, 'utf8');

  const open = raw.match(/<svg\b([^>]*)>/i);
  if (!open) { errors.push(`[파싱] ${ic.id}: <svg> 열림 태그를 찾지 못함`); continue; }
  const attrs = open[1];

  const vb = attrs.match(/viewBox\s*=\s*"([^"]+)"/i);
  if (!vb) errors.push(`[규격] ${ic.id}: viewBox 누락`);
  else if (vb[1].trim() !== '0 0 24 24') errors.push(`[규격] ${ic.id}: viewBox="${vb[1]}" — UI 아이콘은 0 0 24 24 로 통일한다`);
  if (!/xmlns\s*=/i.test(attrs)) errors.push(`[규격] ${ic.id}: xmlns 누락`);
  if (!/role\s*=\s*"img"/i.test(attrs)) errors.push(`[규격] ${ic.id}: role="img" 누락`);
  const label = attrs.match(/aria-label\s*=\s*"([^"]+)"/i);
  if (!label) errors.push(`[규격] ${ic.id}: aria-label 누락 — 이름 없는 그래픽이 된다`);

  const inner = raw.slice(open.index + open[0].length, raw.lastIndexOf('</svg>'));
  if (/<image\b/i.test(inner) || /url\(\s*["']?https?:/i.test(inner))
    errors.push(`[자기완결] ${ic.id}: 외부 리소스 참조 — 오프라인에서 빈 칸이 된다`);
  if (/<text\b/i.test(inner))
    errors.push(`[자기완결] ${ic.id}: <text> 사용 — 글꼴에 따라 모양이 바뀐다(이모지를 걷어낸 이유와 같다)`);

  /* 색은 화이트리스트로 막는다. '상태색 금지'를 블랙리스트로 적으면 목록에 없는 색이 새 나간다. */
  for (const m of inner.matchAll(/(?:fill|stroke|stop-color)\s*=\s*"([^"]+)"/gi)) {
    const v = m[1].trim();
    if (!ALLOWED_PAINT.has(v.toLowerCase()))
      errors.push(`[팔레트] ${ic.id}: 허용되지 않은 색 "${v}" — currentColor·none·브랜드 4색만 쓴다`);
  }
  if (!/stroke\s*=\s*"currentColor"/i.test(inner))
    errors.push(`[규격] ${ic.id}: stroke="currentColor" 가 없다 — 색은 쓰는 쪽 CSS 가 정해야 한다`);

  const sw = inner.match(/stroke-width\s*=\s*"([\d.]+)"/i);
  if (!sw) errors.push(`[규격] ${ic.id}: stroke-width 누락`);
  else if (Number(sw[1]) < 1.5 || Number(sw[1]) > 2)
    errors.push(`[규격] ${ic.id}: stroke-width=${sw[1]} — 24px 에서 1.5 아래는 흐리고 2 위는 구멍을 메운다`);

  parsed.push({ ...ic, label: label ? label[1] : ic.id, viewBox: '0 0 24 24', inner: inner.trim() });
}

/* 매핑표가 대상 파일의 현실과 어긋나는 것도 결함이다 — 같은 이모지를 두 아이콘이 가져가면 주입이 갈린다 */
const claimed = new Map();
for (const ic of ICONS) for (const e of ic.replaces) {
  if (claimed.has(e)) errors.push(`[매핑] 이모지 ${e} 를 ${claimed.get(e)} 와 ${ic.id} 가 동시에 가져간다`);
  claimed.set(e, ic.id);
}
for (const k of KEEP) for (const e of k.emoji) {
  if (claimed.has(e)) errors.push(`[매핑] 이모지 ${e} 가 교체 대상(${claimed.get(e)})이면서 유지 대상으로도 적혀 있다`);
}

if (errors.length) {
  console.error(`원본 검증 실패 ${errors.length}건`);
  for (const e of errors) console.error('  ✗ ' + e);
  process.exit(1);
}
console.log(`원본 검증 통과 — 아이콘 ${parsed.length}종 · 대체 대상 이모지 ${claimed.size}종`);

/* ── 스프라이트 + 헬퍼 생성 ────────────────────────────────────────────── */
const sprite =
  `<svg id="ui-sprite" aria-hidden="true" focusable="false" style="position:absolute;width:0;height:0;overflow:hidden">\n` +
  parsed.map(a => `<symbol id="ui-${a.id}" viewBox="${a.viewBox}">${a.inner}</symbol>`).join('\n') +
  `\n</svg>`;

const meta = parsed.map(a => `${JSON.stringify(a.id)}:${JSON.stringify(a.label)}`).join(',');

/* 헬퍼 이름은 ico/icoA 다. 처음엔 ui/uiA 로 두었는데 상호작용 런타임이 화면마다
   `const ui=ctx.ui||{}` 로 같은 이름을 지역 선언하고 있어, 그 함수 안에서 부른 호출이
   전부 "ui is not a function" 으로 죽었다(실검증에서 pageerror 6건). 전역 헬퍼에
   ui 처럼 흔한 이름을 주면 애플리케이션 코드가 언젠가 반드시 그 이름을 쓴다.
   ast() 와 짝이 되도록 ico() 로 간다 — 이 산출물에서 ico 는 CSS 클래스로만 쓰이고 JS 식별자로는 비어 있다. */
const HELPER_FN = 'ico';
const helper = `
/* ═══ ICON-BLOCK:START — build-icons.js 생성물 · 직접 수정 금지 ═══
   원본: Application/데모웹앱/아이콘/  ·  재생성: node build-icons.js --write
   색은 여기서 정하지 않는다 — 스프라이트는 currentColor 로만 그리므로 쓰는 쪽 CSS 의 color 를 따른다. */
const ICO_LABEL={${meta}};
/* ico(id,size) — 글자 라벨 옆에 붙는 장식 아이콘. 스크린리더가 라벨을 두 번 읽지 않도록 감춘다. */
function ico(id,size,extra){
  if(!ICO_LABEL[id]) return '';
  const s=size||20;
  return \`<svg class="ui ui-\${id}" width="\${s}" height="\${s}" viewBox="0 0 24 24" aria-hidden="true" focusable="false"\${extra?' '+extra:''}><use href="#ui-\${id}"/></svg>\`;
}
/* icoA(id,size) — 글자 없이 홀로 서는 아이콘(알림 종·촬영 FAB 등). 이쪽은 이름을 가져야 한다. */
function icoA(id,size,extra){
  const l=ICO_LABEL[id]; if(!l) return '';
  const s=size||20;
  return \`<svg class="ui ui-\${id}" width="\${s}" height="\${s}" viewBox="0 0 24 24" role="img" aria-label="\${l}"\${extra?' '+extra:''}><use href="#ui-\${id}"/></svg>\`;
}
/* ═══ ICON-BLOCK:END ═══ */
`.trim();

/* ── 주입 (멱등) ───────────────────────────────────────────────────────────
 * build-assets.js 가 겪은 두 함정을 그대로 피한다.
 *   ① 제거 정규식을 '첫 \\n}\\n' 으로 끊으면 뒤 함수가 남아 실행할 때마다 한 벌씩 쌓인다.
 *      → START/END 마커로 감싸고 그 사이를 통째로 지운다. 여기선 함수가 둘(ui·uiA)이라 더 확실히 터진다.
 *   ② 삽입은 '\\n + 블록 + \\n' 인데 제거가 개행을 한쪽만 먹으면 빈 줄이 매번 한 줄씩 쌓인다.
 *      → 제거 정규식 앞뒤에 \\n* 를 붙여 개행을 대칭으로 먹는다.
 * 두 함정 다 '문법은 멀쩡한데 파일만 불어나는' 종류라 눈으로는 안 보인다. 그래서 3회 해시로 증명한다. */
const SPRITE_RE = /\n*<svg id="ui-sprite"[\s\S]*?<\/svg>\n*/g;
const HELPER_RE = /\n*\/\* ═══ ICON-BLOCK:START[\s\S]*?ICON-BLOCK:END ═══ \*\/\n*/g;

function inject(html, spriteRe = SPRITE_RE, helperRe = HELPER_RE, doWire = !has('--no-wire')) {
  let out = doWire ? wire(html).html : html;
  out = out.replace(spriteRe, '\n').replace(helperRe, '\n');

  /* 스프라이트는 <body> 직후. 캐릭터 스프라이트(ast-sprite)와 나란히 서게 된다. */
  const bodyAt = out.search(/<body[^>]*>/i);
  if (bodyAt < 0) throw new Error('<body> 를 찾지 못했다');
  const bodyEnd = out.indexOf('>', bodyAt) + 1;
  out = out.slice(0, bodyEnd) + '\n' + sprite + '\n' + out.slice(bodyEnd);

  /* 헬퍼는 화면 정의가 ui() 를 부르기 전에 있어야 한다 — 모델 스크립트 맨 앞에 둔다.
     앵커를 '첫 <script>' 로 잡지 않는 이유: 이 산출물의 첫 스크립트는 <script id="model"> 이지만
     그 전제가 언제 바뀔지 모른다. id 로 집으면 순서가 바뀌어도 같은 자리에 들어간다. */
  const sc = out.match(/<script id="model"[^>]*>/i) || out.match(/<script(?![^>]*\bsrc=)[^>]*>/i);
  if (!sc) throw new Error('<script id="model"> 을 찾지 못했다');
  const scEnd = out.indexOf(sc[0]) + sc[0].length;
  const after = out.slice(scEnd);
  const useStrict = after.match(/^\s*'use strict';/);
  const insertAt = scEnd + (useStrict ? useStrict[0].length : 0);
  return out.slice(0, insertAt) + '\n' + helper + '\n' + out.slice(insertAt);
}

const sha = s => crypto.createHash('sha256').update(s).digest('hex');

/* ── 호출부 배선 ───────────────────────────────────────────────────────────
 * 스프라이트만 심으면 아무 데서도 쓰이지 않는 죽은 무게다. 실제로 이모지가 서 있던 자리를 바꿔야 한다.
 *
 * 렌더러는 손대지 않는다 — tabbar 는 `${x[1]}`, rail 은 `${foot[0]}`, fab 은 `${f[0]}` 를
 * **HTML 로 그대로 이어붙인다.** 그래서 이모지 자리에 SVG 마크업을 돌려주는 호출을 넣기만 하면 된다.
 * 배열 리터럴 안(탭 정의·fab)에서는 ui(...) 를 그대로, 템플릿 리터럴 안에서는 ${ui(...)} 로 쓴다.
 * 이 구분을 틀리면 화면에 "ico('bell',18)" 이라는 글자가 그대로 찍히거나 문법이 깨진다.
 *
 * 자리를 고를 때의 기준은 하나다 — **크롬인가, 글인가.**
 * 같은 🔔 라도 상단 액션은 크롬이고, 노트의 "상단 🔔 · 푸시 탭" 은 그 크롬을 가리키는 **설명하는 글**이다.
 * 글 속 기호를 SVG 로 바꾸면 문장이 읽히지 않는다. 그래서 아래 목록은 전수 치환이 아니라 자리 지정이다. */
const WIRE = [
  /* 탭바 — 배열 리터럴이라 ${} 없이 */
  { from: "['오늘','📋','A-TODAY']", to: "['오늘',ico('today',24),'A-TODAY']", n: 1, what: '점주 탭 오늘' },
  { from: "['운영','🧭','A-OPS']", to: "['운영',ico('ops',24),'A-OPS']", n: 1, what: '점주 탭 운영' },
  { from: "['매장','🏪','A-STORE']", to: "['매장',ico('store',24),'A-STORE']", n: 1, what: '점주 탭 매장' },
  { from: "['설정','⚙️','A-SET']", to: "['설정',ico('settings',24),'A-SET']", n: 1, what: '점주 탭 설정' },
  { from: "['홈','🏠','A-SHOME']", to: "['홈',ico('home',24),'A-SHOME']", n: 1, what: '직원 탭 홈' },
  { from: "['체크리스트','✅','A-SCHK']", to: "['체크리스트',ico('check',24),'A-SCHK']", n: 1, what: '직원 탭 체크리스트' },
  { from: "['근무표','🗓️','A-SSCHED']", to: "['근무표',ico('schedule',24),'A-SSCHED']", n: 1, what: '직원 탭 근무표' },
  { from: "['더보기','☰','A-SMORE']", to: "['더보기',ico('more',24),'A-SMORE']", n: 1, what: '직원 탭 더보기' },
  /* 태블릿 레일 하단 상시 항목 */
  /* 알림 라벨에 개수가 붙었다 — 태블릿은 header() 를 안 그려 🔔 배지가 어디에도 없었고,
     레일이 그 자리가 됐다(모델 쪽 수정). 앵커는 개수까지 포함해 잡는다. */
  { from: "['🔄','동기화','A-SYNC']\n    :['🔔','알림 '+Q.notifBadge(),'A-NOTIF']",
    to: "[ico('sync',22),'동기화','A-SYNC']\n    :[ico('bell',22),'알림 '+Q.notifBadge(),'A-NOTIF']", n: 1, what: '레일 하단 동기화·알림' },
  /* 상단 알림 액션 (템플릿 리터럴) */
  { from: '>🔔 ${Q.notifBadge()}<', to: ">${ico('bell',18)} ${Q.notifBadge()}<", n: 1, what: '상단바 알림 배지' },
  { from: '>🔔<span class="cnt">', to: ">${ico('bell',20)}<span class=\"cnt\">", n: 1, what: '상단 알림 액션' },
  /* 매장 스위처 칩 */
  { from: '>🏪 ${st} ▾<', to: ">${ico('store',16)} ${st} ▾<", n: 2, what: '매장 스위처 칩(iOS·Material)' },
  { from: '>🏪 ${Q.chromeStore(s).name} ▾<', to: ">${ico('store',16)} ${Q.chromeStore(s).name} ▾<", n: 1, what: '매장 스위처(태블릿)' },
  /* 상태 배너 */
  { from: '"banner gray">📴 오프라인', to: '"banner gray">${ico(\'offline\',18)} 오프라인', n: 1, what: '오프라인 배너' },
  { from: '"banner red">🚨 긴급', to: '"banner red">${ico(\'alert\',18)} 긴급', n: 1, what: '긴급 배너(점주)' },
  { from: '"banner red">🚨 사고가', to: '"banner red">${ico(\'alert\',18)} 사고가', n: 1, what: '긴급 배너(직원)' },
  /* FAB — 배열 리터럴 */
  { from: "fab:['🚨','A-INCIDENT'", to: "fab:[ico('alert',22),'A-INCIDENT'", n: 1, what: 'FAB 사고 접수' },
  { from: "fab:['📷','A-OCR'", to: "fab:[ico('camera',22),'A-OCR'", n: 1, what: 'FAB 등록증 촬영' },
  { from: "fab:['📷','A-SCHK'", to: "fab:[ico('camera',22),'A-SCHK'", n: 1, what: 'FAB 사진 촬영' },
  /* 업로드 박스 머리 */
  { from: '<div class="upbox">📷 ', to: '<div class="upbox">${ico(\'camera\',18)} ', n: 4, what: '업로드 박스' },
  /* 카드 머리 — 도메인 마크(ast-J*)가 없는 크롬성 카드만 */
  { from: '<div class="ct">🔔 알림 설정', to: '<div class="ct">${ico(\'bell\',16)} 알림 설정', n: 1, what: '알림 설정 카드' },
  { from: '<div class="ct">🏪 업장 관리', to: '<div class="ct">${ico(\'store\',16)} 업장 관리', n: 1, what: '업장 관리 카드' },
  { from: '<div class="ct">🚨 사고 접수', to: '<div class="ct">${ico(\'alert\',16)} 사고 접수', n: 1, what: '사고 접수 카드' },
];

/* 배선표가 헬퍼 이름·아이콘 id 와 어긋나는 것도 결함이다.
   헬퍼를 ui → ico 로 바꿀 때 따옴표가 이스케이프된 항목 일곱 개를 놓쳐, 그 자리만 옛 이름을 부르며
   브라우저에서 "ui is not defined" 로 죽었다(실검증 pageerror 106건).
   이름은 사람이 눈으로 맞출 것이 아니라 여기서 대조한다. */
{
  const bad = [];
  for (const w of WIRE) {
    const calls = [...w.to.matchAll(/([A-Za-z_$][\w$]*)\(\\?'([a-z-]+)\\?',\s*(\d+)\)/g)];
    if (!calls.length) { bad.push(`[배선] ${w.what}: 치환 결과에 아이콘 호출이 없다`); continue; }
    for (const m of calls) {
      if (m[1] !== HELPER_FN)
        bad.push(`[배선] ${w.what}: 헬퍼 이름이 ${m[1]}() 다 — 지금 헬퍼는 ${HELPER_FN}() 라 그 자리는 런타임에 죽는다`);
      if (!ICONS.some(i => i.id === m[2]))
        bad.push(`[배선] ${w.what}: 매핑표에 없는 아이콘 "${m[2]}" 를 부른다`);
    }
  }
  if (bad.length) {
    console.error(`배선표 검증 실패 ${bad.length}건`);
    for (const e of bad) console.error('  ✗ ' + e);
    process.exit(1);
  }
}

function countOf(h, s) { return h.split(s).length - 1; }

/* 배선도 멱등해야 한다. 두 번째 실행에서는 이모지가 이미 사라져 from 이 0건인데,
   그때 '자리를 못 찾았다'로 터뜨리면 재실행이 불가능해진다. 반대로 조용히 넘기면
   원본이 바뀌어 자리가 사라진 것과 구분이 안 된다 — 그래서 **바뀐 결과가 실제로 있는지**로 가른다. */
function wire(html) {
  /* 전역 헬퍼 이름을 대상 파일이 지역 변수로 다시 선언하고 있으면, 그 함수 안의 호출은
     그림자에 가려 런타임에 죽는다. 실제로 ui 라는 이름으로 그렇게 죽었다(pageerror 6건).
     문법이 멀쩡하고 화면 대부분이 멀쩡해서 눈으로는 안 보이는 종류라, 배선 전에 이름부터 확인한다. */
  const shadow = new RegExp(`\\b(?:const|let|var|function)\\s+${HELPER_FN}\\b`, 'g');
  const body = html.replace(HELPER_RE, '');   // 내가 심은 블록은 빼고 본다
  const hits = [...body.matchAll(shadow)];
  if (hits.length)
    throw new Error(`헬퍼 이름 ${HELPER_FN}() 를 대상 파일이 ${hits.length}곳에서 다시 선언한다`
      + ` — 그림자에 가려 호출이 죽는다. 예: ${JSON.stringify(body.slice(hits[0].index - 40, hits[0].index + 30).replace(/\s+/g, ' '))}`);

  const log = [];
  let out = html;
  for (const w of WIRE) {
    const have = countOf(out, w.from);
    if (have === w.n) { out = out.split(w.from).join(w.to); log.push({ ...w, done: w.n, state: '배선' }); continue; }
    if (have === 0 && countOf(out, w.to) >= 1) { log.push({ ...w, done: 0, state: '이미 배선됨' }); continue; }
    throw new Error(`배선 자리가 어긋났다 — ${w.what}: "${w.from.slice(0, 40)}" 를 ${have}건 찾았다(기대 ${w.n}건). 원본이 바뀌었으면 WIRE 를 갱신할 것`);
  }
  return { html: out, log };
}

/* ── 모드 ──────────────────────────────────────────────────────────────── */
const argv = process.argv.slice(2);
const has = f => argv.includes(f);

if (has('--check')) { console.log('--check: 원본 검증만 하고 끝낸다'); process.exit(0); }

if (has('--map')) {
  console.log(`\n## 이모지 → UI 아이콘 매핑 (${ICONS.length}종)\n`);
  console.log('| 아이콘 | 표면 | 대체 이모지 | 구멍 | 용도 |');
  console.log('|---|---|---|---|---|');
  for (const ic of ICONS)
    console.log(`| \`ui-${ic.id}\` | ${ic.surface} | ${ic.replaces.join(' ')} | ${ic.holes} | ${ic.use}${ic.note ? ' — ' + ic.note : ''}${ic.astOverlap ? ` **(ast-${ic.astOverlap} 겹침: ${ic.why})**` : ''} |`);
  console.log(`\n## 아이콘을 만들지 않는 이모지\n`);
  console.log('| 이모지 | 처리 | 이유 |');
  console.log('|---|---|---|');
  for (const k of KEEP) console.log(`| ${k.emoji.join(' ')} | ${k.to} | ${k.why} |`);
  process.exit(0);
}

if (has('--audit')) {
  /* 매핑표는 대상 파일이 바뀌면 낡는다. 숫자를 손으로 적어 두지 않고 그때그때 센다. */
  /* 이모지 하나를 '한 글자'로 세려면 이어붙임(VS16 ️ · ZWJ ‍)까지 한 덩어리로 잡아야 한다.
     따로 세면 ⚠️ 가 ⚠ 와 다른 종으로 갈려 종수가 부풀고 매핑표와 어긋난다. */
  const RE = /(?:\p{Extended_Pictographic}(?:️|‍\p{Extended_Pictographic})*|[☰-☷])/gu;
  for (const f of TARGETS) {
    if (!fs.existsSync(f)) { console.error(`대상 없음: ${f}`); process.exitCode = 1; continue; }
    const html = fs.readFileSync(f, 'utf8');
    const hits = new Map();
    for (const m of html.matchAll(RE)) hits.set(m[0], (hits.get(m[0]) || 0) + 1);
    const total = [...hits.values()].reduce((a, b) => a + b, 0);
    const covered = [...hits].filter(([e]) => claimed.has(e));
    const keptSet = new Set(KEEP.flatMap(k => k.emoji));
    const unknown = [...hits].filter(([e]) => !claimed.has(e) && !keptSet.has(e));
    console.log(`\n━━ ${path.basename(path.dirname(f))}/${path.basename(f)}`);
    console.log(`   이모지 ${total}회 · ${hits.size}종`);
    console.log(`   교체 대상 ${covered.reduce((a, [, n]) => a + n, 0)}회 · ${covered.length}종`);
    console.log(`   표에 없는 것 ${unknown.length}종: ${unknown.map(([e, n]) => `${e}(${n})`).join(' ') || '없음'}`);
    if (unknown.length) console.log('   → 매핑표를 갱신하거나 KEEP 에 사유와 함께 올릴 것');

    /* ── US-010 AC1 게이트 ────────────────────────────────────────────────
       전체 이모지 수는 게이트가 될 수 없다 — **산문과 아이콘 자리를 안 가르기 때문이다.**
       "🎉 등록 완료!" 의 🎉 는 글이고, 카드 머리의 ⏱️ 는 아이콘 자리다. 같은 문자라도 자리가 다르다.
       그래서 자리로 좁혀 센다: 카드 머리(.ct) · FAB · 배너 · 탭바.
       이 자리에 이모지가 있으면 한 목록 안에서 SVG 와 컬러 이모지가 섞여 '덜 만든 것'으로 읽힌다.
       KEEP 에 사유가 적힌 것은 면제하되, **면제도 세어서 출력한다** — 조용히 빼면 게이트가 죽는다. */
    const E = String.raw`(?:\p{Extended_Pictographic}(?:️|‍\p{Extended_Pictographic})*|[☰-☷])`;
    const SLOTS = [
      ['카드 머리', new RegExp(String.raw`class="ct"[^>]*>\s*(${E})`, 'gu')],
      ['FAB',       new RegExp(String.raw`fab:\s*\[\s*'(${E})`, 'gu')],
      ['배너',      new RegExp(String.raw`class="banner[^"]*"[^>]*>\s*(${E})`, 'gu')],
      ['탭바',      new RegExp(String.raw`\[\s*'[^']*'\s*,\s*'(${E})'\s*,\s*'A-`, 'gu')],
    ];
    /* 면제는 '아이콘 자리가 아니다'라고 선언한 것(slotOk!==false)만 받는다.
       ast 로 바뀌어야 할 도메인 마크(📦💰💬⏱️)를 여기서 면제하면, 게이트가 정확히
       막으려던 상태(카드 머리에 컬러 이모지)를 스스로 통과시킨다 — 실제로 그랬다. */
    const slotExempt = new Set(KEEP.filter(k => k.slotOk !== false).flatMap(k => k.emoji));
    const bad = [], exempt = [];
    for (const [slot, re] of SLOTS) {
      for (const m of html.matchAll(re)) {
        const near = html.slice(m.index, m.index + 60).replace(/\s+/g, ' ');
        (slotExempt.has(m[1]) ? exempt : bad).push(`${slot} ${m[1]}  …${near.slice(0, 46)}…`);
      }
    }
    console.log(`   아이콘 자리 이모지 ${bad.length}건 (KEEP 사유로 면제 ${exempt.length}건)`);
    if (bad.length) {
      bad.forEach(b => console.log(`     ✗ ${b}`));
      console.log('   → 아이콘으로 바꾸거나, 아이콘 자리가 아니라면 KEEP 에 사유를 적을 것');
      process.exitCode = 1;
    }
  }
  if (process.exitCode) {
    console.log('\n✗ US-010 AC1 위반 — 아이콘 자리에 이모지가 남아 있다');
    process.exit(1);
  }
  console.log('\n✓ 아이콘 자리 이모지 0건 — US-010 AC1 충족');
  process.exit(0);
}

/* 24px 1x 판독 게이트.
 * 3x 로 찍어서 보면 무엇이든 읽힌다 — 그건 "24px 에서 읽히는가"라는 질문에 답하지 않는다.
 * 그래서 정확히 24×24 device px 로 래스터해서 픽셀을 직접 센다.
 *   · 잉크 비율 — 너무 옅으면 사라지고 너무 짙으면 덩어리가 된다
 *   · 구멍 생존 — 테두리에서 배경을 흘려보내(flood fill) 닿지 않는 배경 덩어리가 곧 살아남은 구멍이다.
 *     종·자물쇠·돋보기·집처럼 안이 뚫려 보여야 하는 형태가 24px 에서 메워지면 여기서 걸린다. */
async function raster() {
  let chromium;
  for (const mod of ['playwright', 'playwright-core']) {
    try { ({ chromium } = require(mod)); break; } catch (e) { /* 다음 후보 */ }
  }
  if (!chromium) {
    console.error('playwright 를 찾지 못했다 — NODE_PATH 로 설치 위치를 넘길 것');
    process.exit(2);
  }
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 900, height: 600 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await page.setContent('<!doctype html><meta charset="utf-8"><body style="margin:0">');

  const jobs = parsed.map(a => ({
    id: a.id, holes: a.holes,
    svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" style="color:#3D2B24">${a.inner}</svg>`,
  }));

  const results = await page.evaluate(async ({ jobs, GATE }) => {
    const out = [];
    for (const j of jobs) {
      const img = new Image();
      img.width = 24; img.height = 24;
      await new Promise((res, rej) => {
        img.onload = res; img.onerror = () => rej(new Error('SVG 로드 실패'));
        img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(j.svg);
      });
      const c = document.createElement('canvas');
      c.width = 24; c.height = 24;
      const g = c.getContext('2d', { willReadFrequently: true });
      g.fillStyle = '#FBEFE9'; g.fillRect(0, 0, 24, 24);   // 종이색 위에 그린다 — 실제로 놓이는 바탕이다
      g.drawImage(img, 0, 0, 24, 24);
      const d = g.getImageData(0, 0, 24, 24).data;

      const ink = new Uint8Array(576);
      let n = 0;
      for (let i = 0; i < 576; i++) {
        const luma = 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2];
        if (luma < GATE.INK_LUMA) { ink[i] = 1; n++; }
      }
      /* 테두리에서 배경을 흘려보낸다 — 닿지 못한 배경 덩어리가 '뚫린 구멍'이다 */
      const seenPx = new Uint8Array(576);
      const stack = [];
      for (let x = 0; x < 24; x++) { stack.push(x, x + 23 * 24); }
      for (let y = 0; y < 24; y++) { stack.push(y * 24, y * 24 + 23); }
      while (stack.length) {
        const p = stack.pop();
        if (p < 0 || p >= 576 || seenPx[p] || ink[p]) continue;
        seenPx[p] = 1;
        const x = p % 24, y = (p / 24) | 0;
        if (x > 0) stack.push(p - 1);
        if (x < 23) stack.push(p + 1);
        if (y > 0) stack.push(p - 24);
        if (y < 23) stack.push(p + 24);
      }
      /* 남은 배경 픽셀을 덩어리별로 센다 */
      const holeSizes = [];
      const used = new Uint8Array(576);
      for (let i = 0; i < 576; i++) {
        if (ink[i] || seenPx[i] || used[i]) continue;
        let size = 0; const st = [i];
        while (st.length) {
          const p = st.pop();
          if (p < 0 || p >= 576 || used[p] || ink[p] || seenPx[p]) continue;
          used[p] = 1; size++;
          const x = p % 24, y = (p / 24) | 0;
          if (x > 0) st.push(p - 1);
          if (x < 23) st.push(p + 1);
          if (y > 0) st.push(p - 24);
          if (y < 23) st.push(p + 24);
        }
        holeSizes.push(size);
      }
      out.push({ id: j.id, want: j.holes, inkRatio: +(n / 576).toFixed(3),
        holes: holeSizes.filter(s => s >= GATE.HOLE_MIN_PX).sort((a, b) => b - a),
        allHoles: holeSizes.sort((a, b) => b - a).slice(0, 6) });
    }
    return out;
  }, { jobs, GATE });

  const fails = [];
  for (const r of results) {
    if (r.inkRatio < GATE.INK_MIN) fails.push(`${r.id}: 잉크 ${r.inkRatio} < ${GATE.INK_MIN} — 24px 에서 사라진다`);
    if (r.inkRatio > GATE.INK_MAX) fails.push(`${r.id}: 잉크 ${r.inkRatio} > ${GATE.INK_MAX} — 덩어리로 읽힌다`);
    if (r.holes.length < r.want)
      fails.push(`${r.id}: 살아남은 구멍 ${r.holes.length}개 < 기대 ${r.want}개 (${GATE.HOLE_MIN_PX}px² 이상) — 24px 에서 메워졌다 · 실측 ${JSON.stringify(r.allHoles)}`);
  }

  /* 컨택트시트 — 24px 실픽셀을 nearest-neighbour 로만 키운다. 보간이 끼면 실제 픽셀이 아니다. */
  fs.mkdirSync(OUT, { recursive: true });
  const cells = parsed.map(a => {
    const r = results.find(x => x.id === a.id) || {};
    const src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" style="color:#3D2B24">${a.inner}</svg>`);
    return `<figure><div class="pair">
      <img class="one" src="${src}" width="24" height="24">
      <img class="big" src="${src}" width="24" height="24">
    </div><figcaption><b>ui-${a.id}</b><br>${a.replaces.join(' ')}<br>잉크 ${r.inkRatio} · 구멍 ${(r.holes || []).length}/${a.holes}</figcaption></figure>`;
  }).join('');
  const sheet = await ctx.newPage();
  await sheet.setContent(`<!doctype html><meta charset="utf-8"><style>
    body{margin:0;background:#fff;font:11px/1.4 "Segoe UI",sans-serif;padding:16px;color:#3D2B24}
    h1{font-size:14px;margin:0 0 4px} p{margin:0 0 14px;color:#6b6b6b}
    .g{display:flex;flex-wrap:wrap;gap:14px}
    figure{margin:0;text-align:center;width:132px}
    .pair{background:#FBEFE9;border:1px solid #e6d8cf;border-radius:8px;padding:8px;display:flex;gap:10px;align-items:center;justify-content:center}
    .one{width:24px;height:24px}
    .big{width:96px;height:96px;image-rendering:pixelated}
    figcaption{margin-top:5px;font-size:10px;line-height:1.5}
  </style><h1>UI 아이콘 ${parsed.length}종 — 24px 실크기(왼쪽) · 같은 픽셀을 4배 확대(오른쪽)</h1>
  <p>확대는 nearest-neighbour 다. 오른쪽에서 획이 붙어 보이면 24px 에서 실제로 붙어 있는 것이다.</p>
  <div class="g">${cells}</div>`);
  const shot = path.join(OUT, '아이콘-24px.png');
  await sheet.screenshot({ path: shot, fullPage: true });
  await browser.close();

  console.log(`\n━━ 24px 1x 판독 게이트 (잉크 ${GATE.INK_MIN}~${GATE.INK_MAX} · 구멍 ${GATE.HOLE_MIN_PX}px² 이상)`);
  for (const r of results)
    console.log(`   ${('ui-' + r.id).padEnd(14)} 잉크 ${String(r.inkRatio).padEnd(6)} 구멍 ${r.holes.length}/${r.want}  ${JSON.stringify(r.holes)}`);
  console.log(`   시트: ${path.relative(ROOT, shot)}`);
  fs.writeFileSync(path.join(OUT, '아이콘-리포트.json'),
    JSON.stringify({ generated: new Date().toISOString(), gate: GATE, results, fails }, null, 2), 'utf8');
  if (fails.length) {
    console.log(`\n✗ 판독 실패 ${fails.length}건`);
    for (const f of fails) console.log('   ✗ ' + f);
    process.exit(1);
  }
  console.log(`\n✓ ${results.length}종 전부 24px 에서 형태를 유지한다 — 시트는 눈으로도 확인할 것`);
}

/* ── 자기시험 ──────────────────────────────────────────────────────────────
 * "3회 해시가 같다"는 문장은, 한 번도 달라져 본 적이 없으면 아무것도 증명하지 않는다.
 * 그래서 build-assets.js 가 실제로 밟았던 두 함정을 여기서 일부러 재현하고,
 * 그 경우 해시가 정말 흔들리는지 본다. 흔들리지 않는다면 함정 설명이 틀린 것이므로 그것도 실패다. */
const TRAPS = [
  { id: 'T1', label: '개행 비대칭',
    why: "제거가 앞뒤 개행을 안 먹는데 삽입은 '\\n+블록+\\n' 이라, 실행마다 빈 줄이 쌓인다",
    sprite: /<svg id="ui-sprite"[\s\S]*?<\/svg>/g,
    helper: /\/\* ═══ ICON-BLOCK:START[\s\S]*?ICON-BLOCK:END ═══ \*\//g },
  { id: 'T2', label: "제거가 첫 '\\n}\\n' 에서 끊김",
    why: 'END 마커 대신 첫 함수 끝에서 멈춰, 뒤따르는 uiA() 가 매 실행 한 벌씩 남는다',
    sprite: SPRITE_RE,
    helper: /\n*\/\* ═══ ICON-BLOCK:START[\s\S]*?\n\}\n/g },
];

function selftest() {
  const f = TARGETS[0];
  if (!fs.existsSync(f)) { console.error(`대상 없음: ${f}`); process.exit(1); }
  const src = fs.readFileSync(f, 'utf8');
  console.log('\n━━ 자기시험 — 멱등 검사가 정말 무는지 확인한다\n');

  const good = [1, 2, 3].reduce(a => [...a, inject(a[a.length - 1])], [src]).slice(1).map(sha);
  const goodOk = good[0] === good[1] && good[1] === good[2];
  console.log(`${goodOk ? '✓' : '✗'} 현재 구현      3회 해시 ${goodOk ? '동일' : '흔들림'} (${good.map(h => h.slice(0, 8)).join(' ')})`);

  let bad = 0;
  /* 자리이동형 — 길이는 그대로인데 내용이 옮겨 간 경우.
     크기(또는 길이)로 멱등을 판정하면 이런 변화는 통째로 새 나간다. 해시로 봐야 잡힌다.
     여기서는 주입 결과의 스프라이트 블록을 <body> 직후에서 </body> 직전으로 옮겨,
     **길이가 완전히 같고 내용만 다른** 쌍을 만들어 검사가 무엇을 보는지 드러낸다. */
  {
    const h1 = inject(src);
    const m = h1.match(/\n<svg id="ui-sprite"[\s\S]*?<\/svg>\n/);
    const moved = m ? h1.replace(m[0], '\n').replace(/<\/body>/i, m[0].trim() + '\n</body>') : null;
    const sameLen = moved && moved.length === h1.length;
    const diffHash = moved && sha(moved) !== sha(h1);
    const ok = sameLen && diffHash;
    console.log(`${ok ? '✓' : '✗'} T3 자리이동(길이 동일)      ${moved ? `길이 ${h1.length}=${moved.length} · 해시 ${diffHash ? '다름' : '같음'}` : '표본을 만들지 못했다'}`);
    console.log('     길이만 보면 못 잡는 변화다 — 그래서 이 검사는 길이가 아니라 SHA-256 으로 본다');
    if (!ok) bad++;
  }
  for (const t of TRAPS) {
    let h = src; const hs = [];
    for (let i = 0; i < 3; i++) { h = inject(h, t.sprite, t.helper); hs.push(sha(h)); }
    const drifts = !(hs[0] === hs[1] && hs[1] === hs[2]);
    const grow = inject(inject(src, t.sprite, t.helper), t.sprite, t.helper).length - inject(src, t.sprite, t.helper).length;
    console.log(`${drifts ? '✓' : '✗'} ${t.id} ${t.label.padEnd(22)} ${drifts ? `해시가 흔들린다 (재실행마다 ${grow >= 0 ? '+' : ''}${grow}자)` : '흔들리지 않는다 — 함정 설명이 틀렸다'}`);
    console.log(`     ${t.why}`);
    if (!drifts) bad++;
  }
  if (!goodOk) bad++;
  if (bad) { console.log(`\n✗ 자기시험 실패 ${bad}건`); process.exit(1); }
  console.log('\n✓ 멱등 검사가 두 함정을 모두 문다 — 그러므로 위의 "3회 동일"은 근거가 있다');
}

/* ── 주입 결과 실검증 ──────────────────────────────────────────────────────
 * 주입한 파일을 실제로 열어 본다. 여기서 묻는 것은 셋이다.
 *   ① 조용한가 — 배선이 문법을 깨뜨리면 pageerror 로, 참조를 놓치면 콘솔 error 로 드러난다.
 *   ② 정말 그려졌는가 — <use> 가 스프라이트를 못 찾으면 크기 0으로 렌더되어 자리만 차지한다.
 *   ③ **실제 표시 크기에서 읽히는가** — 아이콘이 화면에서 몇 px 로 서는지 DOM 에서 재고,
 *      그 크기 그대로 1x 래스터해서 잉크·구멍을 다시 센다.
 *      24px 게이트를 통과했다고 28px·16px 에서도 통과하는 것이 아니다. 캐릭터 J 미니 배지가
 *      정확히 그렇게 새서, 큰 배율에서 멀쩡하던 것이 실제 크기에서 검은 띠가 됐다. */
async function proof() {
  const file = TARGETS[0];
  if (!fs.existsSync(file)) { console.error(`대상 없음: ${file}`); process.exit(1); }
  let chromium;
  for (const mod of ['playwright', 'playwright-core']) {
    try { ({ chromium } = require(mod)); break; } catch (e) { /* 다음 후보 */ }
  }
  if (!chromium) { console.error('playwright 를 찾지 못했다 — NODE_PATH 로 설치 위치를 넘길 것'); process.exit(2); }

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const consoleErrors = [], pageErrors = [], external = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => pageErrors.push(String((e && e.message) || e)));
  page.on('request', r => { const u = r.url(); if (!u.startsWith('file:') && !u.startsWith('data:')) external.push(u); });

  await page.goto('file:///' + file.replace(/\\/g, '/'), { waitUntil: 'load' });
  await page.waitForTimeout(400);

  /* 탭·레일이 실제로 서는 화면만 골라 돈다 — 아이콘이 안 나오는 화면을 돌면 0건 측정으로 통과한다 */
  const screens = await page.evaluate(() => (typeof SCREENS !== 'undefined'
    ? SCREENS.filter(s => s.chrome === 'tabs' || s.chrome === 'stabs').map(s => s.id) : []));
  const devices = await page.evaluate(() => (typeof DEVICES !== 'undefined' ? DEVICES.map(d => d.id) : []));
  const sizes = new Map();     // id → 화면에 실제로 선 크기 집합
  let zero = 0, drawn = 0;

  for (const dev of devices) {
    await page.evaluate(id => { const b = document.querySelector(`#devSeg button[data-d="${id}"]`); if (b) b.click(); }, dev);
    await page.waitForTimeout(80);
    for (const id of screens) {
      await page.evaluate(h => { location.hash = h; }, id);
      await page.waitForTimeout(25);
      /* 선언 크기와 화면에 실제로 선 크기를 **둘 다** 가져온다.
         데모 셸은 기기 프레임을 창에 맞춰 transform:scale 로 줄이므로, rect 로 잰 값은
         '태블릿 미리보기가 0.73배로 줄어든 결과'이지 아이콘이 약속한 크기가 아니다.
         판독 게이트는 선언 크기로 건다 — 실제 기기에서 사용자가 보는 것이 그 크기다.
         줄어든 미리보기 크기는 정보로만 남긴다(그 자체는 아이콘 결함이 아니다). */
      const seen = await page.evaluate(() => [...document.querySelectorAll('svg.ui')].map(el => {
        const r = el.getBoundingClientRect();
        const u = el.querySelector('use');
        return { id: (u ? u.getAttribute('href') || '' : '').replace('#ui-', ''),
          declared: Number(el.getAttribute('width')) || 0,
          w: Math.round(r.width), h: Math.round(r.height) };
      }));
      for (const s of seen) {
        drawn++;
        if (s.w < 2 || s.h < 2) { zero++; continue; }
        if (!sizes.has(s.id)) sizes.set(s.id, { declared: new Set(), rendered: new Set() });
        sizes.get(s.id).declared.add(s.declared);
        sizes.get(s.id).rendered.add(s.w);
      }
    }
  }

  /* 실제 표시 크기 그대로 1x 로 다시 굽는다 — 24px 게이트와 같은 잣대, 크기만 실측값으로 */
  const jobs = [];
  for (const [id, ws] of sizes) {
    const a = parsed.find(x => x.id === id);
    if (!a) continue;
    for (const w of ws.declared) jobs.push({ id, size: w, holes: a.holes,
      svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${w}" height="${w}" style="color:#3D2B24">${a.inner}</svg>` });
  }
  const measured = await page.evaluate(async ({ jobs, GATE }) => {
    const out = [];
    for (const j of jobs) {
      const img = new Image();
      await new Promise((res, rej) => { img.onload = res; img.onerror = () => rej(new Error('SVG 로드 실패'));
        img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(j.svg); });
      const N = j.size;
      const c = document.createElement('canvas'); c.width = N; c.height = N;
      const g = c.getContext('2d', { willReadFrequently: true });
      g.fillStyle = '#FBEFE9'; g.fillRect(0, 0, N, N);
      g.drawImage(img, 0, 0, N, N);
      const d = g.getImageData(0, 0, N, N).data, T = N * N;
      const ink = new Uint8Array(T); let n = 0;
      for (let i = 0; i < T; i++) {
        const l = 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2];
        if (l < GATE.INK_LUMA) { ink[i] = 1; n++; }
      }
      const bg = new Uint8Array(T), st = [];
      for (let x = 0; x < N; x++) { st.push(x, x + (N - 1) * N); }
      for (let y = 0; y < N; y++) { st.push(y * N, y * N + N - 1); }
      while (st.length) { const p = st.pop();
        if (p < 0 || p >= T || bg[p] || ink[p]) continue;
        bg[p] = 1; const x = p % N, y = (p / N) | 0;
        if (x > 0) st.push(p - 1); if (x < N - 1) st.push(p + 1);
        if (y > 0) st.push(p - N); if (y < N - 1) st.push(p + N); }
      const holes = []; const used = new Uint8Array(T);
      for (let i = 0; i < T; i++) {
        if (ink[i] || bg[i] || used[i]) continue;
        let sz = 0; const q = [i];
        while (q.length) { const p = q.pop();
          if (p < 0 || p >= T || used[p] || ink[p] || bg[p]) continue;
          used[p] = 1; sz++; const x = p % N, y = (p / N) | 0;
          if (x > 0) q.push(p - 1); if (x < N - 1) q.push(p + 1);
          if (y > 0) q.push(p - N); if (y < N - 1) q.push(p + N); }
        holes.push(sz);
      }
      out.push({ id: j.id, size: N, want: j.holes, inkRatio: +(n / T).toFixed(3),
        holes: holes.filter(s => s >= GATE.HOLE_MIN_PX).length });
    }
    return out;
  }, { jobs, GATE });

  /* 실제 탭바를 1x 그대로 잘라 둔다 — 숫자가 통과해도 사람이 봐야 하는 것이 남는다 */
  await page.evaluate(() => { const b = document.querySelector('#devSeg button[data-d="ip15"]'); if (b) b.click(); });
  await page.evaluate(() => { location.hash = 'A-TODAY'; });
  await page.waitForTimeout(160);
  const shots = [];
  for (const [hash, plat] of [['A-TODAY', 'ios'], ['A-SHOME', 'ios']]) {
    await page.evaluate(({ h, p }) => {
      const b = document.querySelector(`#platSeg button[data-p="${p}"]`); if (b) b.click();
      location.hash = h;
    }, { h: hash, p: plat });
    await page.waitForTimeout(200);
    const el = await page.$('#frameWrap .tabbar');
    if (el) { const p = path.join(OUT, `.tab-${hash}.png`); await el.screenshot({ path: p }); shots.push({ hash, p }); }
  }
  const cells = shots.map(s => {
    const b64 = fs.readFileSync(s.p).toString('base64');
    return `<figure><img class="one" src="data:image/png;base64,${b64}">
      <img class="big" src="data:image/png;base64,${b64}"><figcaption>${s.hash} — 왼쪽 1x · 오른쪽 3배(nearest)</figcaption></figure>`;
  }).join('');
  const sheet = await ctx.newPage();
  await sheet.setContent(`<!doctype html><meta charset="utf-8"><style>
    body{margin:0;background:#fff;font:11px/1.5 "Segoe UI",sans-serif;padding:16px;color:#3D2B24}
    h1{font-size:14px;margin:0 0 12px}
    figure{margin:0 0 18px} .one{display:block;margin-bottom:8px}
    .big{image-rendering:pixelated;transform-origin:left top;zoom:3}
    figcaption{margin-top:6px;color:#6b6b6b}
  </style><h1>주입된 사본의 탭바 — 실제 렌더 픽셀</h1>${cells}`);
  const tabShot = path.join(OUT, '아이콘-탭바-1x.png');
  await sheet.screenshot({ path: tabShot, fullPage: true });
  for (const s of shots) fs.unlinkSync(s.p);
  await browser.close();

  const fails = [];
  if (consoleErrors.length) fails.push(`콘솔 에러 ${consoleErrors.length}건: ${consoleErrors[0]}`);
  if (pageErrors.length) fails.push(`페이지 예외 ${pageErrors.length}건: ${pageErrors[0]}`);
  if (external.length) fails.push(`외부 네트워크 요청 ${external.length}건: ${external[0]}`);
  if (zero) fails.push(`0 크기로 렌더된 아이콘 ${zero}개 — <use> 가 스프라이트를 못 찾았다`);
  if (!drawn) fails.push('화면에 그려진 svg.ui 가 하나도 없다 — 배선이 안 됐다');
  for (const m of measured) {
    if (m.inkRatio < GATE.INK_MIN) fails.push(`${m.id}@${m.size}px: 잉크 ${m.inkRatio} < ${GATE.INK_MIN}`);
    if (m.inkRatio > GATE.INK_MAX) fails.push(`${m.id}@${m.size}px: 잉크 ${m.inkRatio} > ${GATE.INK_MAX} — 덩어리로 뭉갠다`);
    if (m.holes < m.want) fails.push(`${m.id}@${m.size}px: 구멍 ${m.holes}/${m.want} — 이 크기에서 메워진다`);
  }

  console.log(`\n━━ 주입 사본 실검증 — ${path.basename(file)}`);
  console.log(`   화면 ${screens.length}종 × 프리셋 ${devices.length}종 순회 · 그려진 아이콘 ${drawn}개(0크기 ${zero})`);
  console.log(`   콘솔 error ${consoleErrors.length} · pageerror ${pageErrors.length} · 외부요청 ${external.length}`);
  console.log(`   선언 크기별 1x 판독 (괄호는 데모 미리보기가 축소해 보여준 범위 — 게이트 대상 아님):`);
  for (const m of measured.sort((a, b) => a.id.localeCompare(b.id) || a.size - b.size)) {
    const r = sizes.get(m.id);
    const rr = r ? [...r.rendered].sort((a, b) => a - b) : [];
    console.log(`     ${('ui-' + m.id).padEnd(14)} ${String(m.size).padStart(2)}px  잉크 ${String(m.inkRatio).padEnd(6)} 구멍 ${m.holes}/${m.want}`
      + (rr.length ? `   (화면 ${rr[0]}~${rr[rr.length - 1]}px)` : ''));
  }
  console.log(`   탭바 1x 캡처: ${path.relative(ROOT, tabShot)}`);
  fs.writeFileSync(path.join(OUT, '아이콘-주입검증.json'), JSON.stringify(
    { generated: new Date().toISOString(), file, screens: screens.length, devices: devices.length,
      drawn, zero, consoleErrors, pageErrors, external, measured, fails }, null, 2), 'utf8');
  if (fails.length) { console.log(`\n✗ 실검증 실패 ${fails.length}건`); for (const f of fails) console.log('   ✗ ' + f); process.exit(1); }
  console.log(`\n✓ 조용히 그려지고, 실제 표시 크기에서도 형태를 유지한다`);
}

/* ── 드라이런 / 주입 ──────────────────────────────────────────────────── */
function run() {
  const write = has('--write');
  console.log(write ? '\n━━ 주입' : '\n━━ 드라이런 — 아무것도 쓰지 않는다 (쓰려면 --write)');
  let bad = 0;
  for (const f of TARGETS) {
    const rel = path.relative(ROOT, f);
    if (!fs.existsSync(f)) { console.error(`  ✗ 대상 없음: ${rel}`); bad++; continue; }
    const src = fs.readFileSync(f, 'utf8');
    let h1, h2, h3, wlog = [];
    try {
      if (!has('--no-wire')) wlog = wire(src).log;
      h1 = inject(src); h2 = inject(h1); h3 = inject(h2);
    } catch (e) { console.error(`  ✗ ${rel}: ${e.message}`); bad++; continue; }

    /* 멱등은 '두 번 돌려도 같다'가 아니라 '몇 번을 돌려도 같다'여야 한다.
       build-assets.js 의 버그는 매 실행 한 벌씩 쌓이는 종류라 2회만 봐도 잡히지만,
       개행 한 줄씩 늘어나는 쪽은 3회를 봐야 증가가 선형인지 보인다. */
    const [s1, s2, s3] = [sha(h1), sha(h2), sha(h3)];
    const idem = s1 === s2 && s2 === s3;
    console.log(`  ${idem ? '✓' : '✗'} ${rel}`);
    console.log(`      원본 ${src.length}자 → 주입 후 ${h1.length}자 (+${h1.length - src.length})`);
    console.log(`      1회 ${s1.slice(0, 16)} · 2회 ${s2.slice(0, 16)} · 3회 ${s3.slice(0, 16)}`);
    if (!idem) {
      bad++;
      console.log(`      ✗ 멱등하지 않다 — 재실행마다 파일이 ${h2.length - h1.length}자씩 변한다`);
      continue;
    }
    console.log(`      스프라이트 ${(Buffer.byteLength(sprite) / 1024).toFixed(1)}KB · 헬퍼 ${(Buffer.byteLength(helper) / 1024).toFixed(1)}KB`);
    if (wlog.length) {
      const done = wlog.filter(w => w.state === '배선');
      console.log(`      배선 ${done.reduce((a, w) => a + w.done, 0)}자리 / ${WIRE.length}항목`
        + (wlog.length - done.length ? ` (이미 배선됨 ${wlog.length - done.length}항목)` : ''));
    }
    if (write) { fs.writeFileSync(f, h1, 'utf8'); console.log(`      → 기록함`); }
  }
  if (bad) { console.log(`\n✗ ${bad}건 실패`); process.exit(1); }
  console.log(write ? '\n✓ 주입 완료' : '\n✓ 드라이런 통과 — 3회 해시 동일(멱등)');
}

if (has('--raster')) raster();
else if (has('--selftest')) selftest();
else if (has('--proof')) proof();
else run();
