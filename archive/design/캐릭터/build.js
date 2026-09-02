#!/usr/bin/env node
/**
 * 파이소 캐릭터 에셋 빌드·검증 파이프라인
 *
 *   svg/**.svg  →  검증  →  png/ 미리보기(512)  →  ico/ 멀티사이즈 ICO
 *
 * 사용법:  node build.js               빌드 + 검증
 *          node build.js --check      검증만 (파일 생성 없음)
 *          node build.js --verify-ico 기존 ICO의 프레임·알파만 재검사
 *
 * 의존성: @resvg/resvg-js (래스터화) · Python + Pillow (ICO 패킹)
 *   설치되지 않은 경우 검증 단계까지만 수행하고 그 사실을 명시적으로 보고한다.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const ROOT = __dirname;
const SVG_DIR = path.join(ROOT, 'svg');
const PNG_DIR = path.join(ROOT, 'png');
const ICO_DIR = path.join(ROOT, 'ico');

/* ── 승인 팔레트 ── 22 §6-5 브랜드 토큰 + 파생 중립색.
   이 목록 밖의 색이 나타나면 빌드를 실패시킨다(브랜드 드리프트 방지). */
const PALETTE = {
  '#D97757': 'brand — 엔트로픽 주황',
  '#C15F3C': 'brand-dark — 대비 확보용',
  '#FBEFE9': 'brand-bg — 틴트',
  '#FFF8F0': 'cream — 소 몸통 바탕',
  '#F1E3D3': 'bone — 뿔',
  '#F3BFA6': 'muzzle — 코 면',
  '#F6AE8E': 'blush — 홍조',
  '#3D2B24': 'ink — 윤곽·눈',
  '#FFFFFF': 'white — 마스크 노출부',
  '#000000': 'mask-black — <mask> 내부 녹아웃 전용 (도형 색으로 사용 금지)',
};
/* #000000은 마스크 루미넌스용으로만 허용한다. 마스크 밖에서 쓰이면 잉크(#3D2B24)와
   혼동되어 팔레트가 조용히 오염되므로 별도로 검사한다. */
const MASK_ONLY = new Set(['#000000']);
const KEYWORD_OK = new Set(['none', 'currentColor', 'transparent']);

/* ICO 프레임 규격 — 16부터 256까지 벡터에서 각각 직접 렌더한다(축소 리샘플 아님). */
const ICO_SIZES = [16, 32, 48, 64, 128, 256];

/* ICO 대상 — 컨셉별 대표 1종만. 파일명 규칙(-face 포함)으로 자동 선별하면
   D3(걱정)·D4(수면)처럼 파비콘이 될 수 없는 표정까지 딸려 들어온다. 명시 목록으로 고정한다. */
const ICO_TARGETS = [
  'A1-face',        // 추천안 — favicon.ico로도 복제된다
  'B1-face-ink',
  'C2-signet-face',
  'D1-face-default',
  'E1-face-bold',
  'H4-mascot-app-icon',
];
const FAVICON_FROM = 'A1-face';

/* 시안 메타데이터 — 컨택트시트와 README 인벤토리의 단일 출처.
   여기 없는 SVG가 svg/ 에 있으면 빌드가 실패한다(문서화되지 않은 에셋 유입 방지). */
const CONCEPTS = {
  'A-piehorn': { title: 'A. 파이혼 — 지오메트릭 미니멀', note: '윤곽선 없는 플랫 도형만으로 구성(요소 5종·도형 11개). 얼굴 원이 곧 파이, 주황 조각이 내 몫. ★ 추천안', },
  'B-monoline': { title: 'B. 모노라인 — 라인 시스템', note: '균일 굵기 선. 귀를 버리고 뿔·얼굴·주둥이로 성립시킨다. UI 아이콘 세트와 한 벌', },
  'C-signet': { title: 'C. 시그넷 — 인장 · 1색', note: '승인·권원의 표식. 인감 문화와 승인 경계 개념을 겹쳐 읽는다. 최소 크기에서 가장 강하다', },
  'D-kitsch': { title: 'D. 키치 — v1.1 계승 · 표정', note: '22 §6-5가 허용한 감정 전달 지점 전용. 표정은 눈과 귀 각도를 함께 바꾼다', },
  'E-block': { title: 'E. 볼드 블록 — 굵은 윤곽 · 스티커', note: 'A의 지오메트리에 6단위 잉크 윤곽. 저품질 재현 환경에서 형태가 버틴다', },
  'F-datanode': { title: 'F. 데이터 노드 — 키포인트 메시', note: 'A의 골격 위에 해부학적 키포인트 노드와 간선을 얹는 레이어. "AI가 내 가게를 읽어 몫을 알려준다"를 형태로 옮긴다', },
  'G-cow': { title: 'G. 온듀티 — 헤드셋 상주 담당자', note: 'A의 골격 위에 헤드셋·반개한 눈·엄지 척을 얹는 레이어. F가 분석당하는 소라면 G는 분석하는 소다 — "그 AI가 나 대신 지키고 있다". A~F 중 유일하게 입체 계조를 쓰며(상단광), 명암은 새 색 없이 팔레트 같은 계열 토큰의 그라데이션으로만 만든다', },
  'H-mascot-logo': { title: 'H. 마스코트 로고 — 능청스러운 안경 파트너', note: '새 3D 마스코트의 반개한 눈·비대칭 입꼬리·라운드 판토 안경·파이 패치를 로고 시스템으로 압축한 대표 심볼, 배지, 가로 락업, 앱 아이콘 (2026-08-13 Revision-Glasses-No-Headset 개편 — 헤드셋 폐기)', },
  'I-comic-expressions': { title: 'I. 코믹 익스프레션 — 표정과 제스처', note: 'mainRef의 능청스럽고 코믹한 연기를 브랜드 캐릭터로 옮긴 반응형 일러스트 아이콘. 데드팬, 사이드아이, 경청, 무심한 엄지 척', },
  'J-service-icons': { title: 'J. 서비스 아이콘 — 캐릭터 인증 배지', note: '대시보드·재고·일정·급여·인사이트·지원 기능을 같은 타일과 미니 마스코트 배지로 묶은 서비스 UI 아이콘 세트', },
};
const MANIFEST = {
  'A1-face':          { use: '주 아이덴티티 · 앱 아이콘 · 파비콘', min: 16 },
  // 크림 얼굴은 흰 배경·틴트 면에서 사라진다. 밝은 배경의 답은 A1이다.
  'A2-face-reverse':  { use: '어두운 표면 전용 (반전)', min: 24 },
  'A3-badge':         { use: '앱 아이콘 (틴트 필드 락업)', min: 24 },
  'A4-body':          { use: '온보딩 · 빈 상태 일러스트', min: 48 },
  'B1-face-ink':      { use: '라인 아이콘 (단색 · currentColor)', min: 20 },
  'B2-face-duotone':  { use: '라인 아이콘 (브랜드 강조)', min: 20 },
  'B3-icon-24':       { use: 'UI 아이콘 — 24 그리드 전용', min: 20 },
  'C1-signet-ring':   { use: '인증 완료 표식 (링 인장)', min: 20 },
  'C2-signet-face':   { use: '인장 · 극소 크기 대응', min: 16 },
  'C3-stamp-square':  { use: '승인 스탬프 · 각인', min: 16 },
  'D1-face-default':  { use: '감정 전달 기본', min: 32 },
  /* 2026-08-13 안경 개편으로 D2~D5·I1~I4 의 하한을 다시 쟀다. 헤드셋 시절 기준은
     '얼굴 실루엣이 버티는가'였는데, 안경이 생기면서 **렌즈 구멍에 눈이 들어가는가**가
     새 병목이 됐다. 실측으로 렌즈 내부가 60px² 를 넘는 크기를 하한으로 삼는다. */
  'D2-face-happy':    { use: '온보딩 완료 · 성공 안내', min: 56 },
  'D3-face-worry':    { use: '대기 · 보류 상태 안내', min: 56 },
  'D4-face-sleep':    { use: '빈 상태 · 데이터 없음', min: 56 },
  // D5는 전신 포즈라 머리가 뷰박스 폭의 34%뿐이다 — 아이콘 폭이 얼굴 크기를 과장한다.
  // 안경 개편 후 렌즈 안쪽이 뭉개지지 않는 얼굴 지름(~35px)을 기준으로 64→104로 올렸다.
  'D5-body-wave':     { use: '온보딩 첫 화면', min: 112 },
  'E1-face-bold':     { use: '푸시 알림 아이콘 · 스티커', min: 24 },
  'E2-face-bold-dark':{ use: '다크 서피스 전용', min: 24 },
  'E3-sticker-diecut':{ use: '다이컷 스티커 · 굿즈', min: 32 },
  // F는 노드·간선이 1~2단위 선이라 축소하면 메시가 먼저 무너진다 — 최소 크기를 크게 잡고 ICO는 만들지 않는다
  'F1-face-node':     { use: '데이터 노드 — 어두운 표면', min: 48 },
  'F2-face-wire':     { use: '와이어프레임 (currentColor 상속)', min: 48 },
  'F3-face-node-light': { use: '데이터 노드 — 밝은 표면', min: 48 },
  'F4-body-scan':     { use: '전신 스캔 일러스트', min: 64 },
  // G0은 헤드셋을 뺀 표정 전용판이라 잉크가 A1 수준(3.62%)이고 16px 판독을 유지한다.
  // min을 24로 잡은 것은 마크가 아니라 표정 기준이다 — 24px 미만에서는 눈꺼풀이 눈에 묻혀 A1과 구분되지 않는다
  'G0-face-noheadset':    { use: '★ G 계열 기본값 — 얼굴 단독 크롭 (헤드셋 없음)', min: 24 },
  // G1~G3은 "얼굴 단독 + 헤드셋" 구간이라 헤드셋 배리언트 규칙에 걸린다 — 기본으로 쓰지 않는다 (README §헤드셋 배리언트 규칙).
  // 헤드밴드(획 5)와 이어컵이 얼굴 상단을 두고 뿔과 경쟁해 24px 이하에서 상단이 검은 덩어리로 뭉치기도 한다
  'G1-face-headset':      { use: '△ 얼굴 단독+헤드셋 — 기본 아님 · 오독 실측 대기', min: 32 },
  'G2-face-headset-dark': { use: '△ 위의 어두운 표면판 — 기본 아님', min: 32 },
  'G3-badge-onduty':      { use: '△ 위의 틴트 배지 락업 — 기본 아님', min: 48 },
  // G4는 장면(상반신·제스처)이 함께 보이므로 헤드셋이 정당한 유일한 구간이다
  'G4-bust-thumbup':      { use: '완료 축하 · 온보딩 (헤드셋이 정당한 구간)', min: 64 },
  'H1-sly-face-mark':     { use: '개편 대표 캐릭터 심볼 · 헤더 · 프로필', min: 32 },
  // 2026-08-13 안경 개편으로 헤드셋을 뺐다 — 파일명이 없는 부품을 가리키고 있어 함께 고쳤다
  'H2-glasses-badge':     { use: '원형 브랜드 배지 · 채널 아바타', min: 32 },
  'H3-horizontal-lockup': { use: '가로형 서비스 로고 락업', min: 120 },
  'H4-mascot-app-icon':   { use: '개편 앱 아이콘 · 설치 아이콘', min: 24 },
  'I1-deadpan':           { use: '기본 능청 표정 · 완료/처리됨', min: 70 },
  'I2-sideeye-shrug':     { use: '예상 가능한 상황 · 가벼운 안내', min: 70 },
  'I3-listening':         { use: '문의 접수 · 경청 중', min: 70 },
  'I4-deadpan-thumbsup':  { use: '처리 완료 · 확인 · 축하', min: 70 },
  'J1-dashboard':         { use: '대시보드 · 경영 현황', min: 24 },
  'J2-inventory':         { use: '재고 · 입출고', min: 24 },
  'J3-schedule':          { use: '일정 · 근무 계획', min: 24 },
  'J4-payroll':           { use: '급여 · 정산', min: 24 },
  'J5-insight':           { use: '분석 · 내 몫 인사이트', min: 24 },
  'J6-support':           { use: '지원 · 상담 · 도우미', min: 24 },
};
const SHEET_SIZES = [512, 128, 48, 32, 16];

/* 공통 조형 규격 — 컨셉_기획.md §2의 수치를 리터럴로 고정한다.
   이 상수가 없으면 "A의 지오메트리를 다른 컨셉이 상속한다"는 서술이 검증되지 않은 채
   문서에만 남고, 시안을 고칠 때마다 조용히 어긋난다. 상속 주장을 빌드가 확인하게 만든다. */
const SPEC = {
  horn:   'M30 50 C20 44 14 32 13 16 C22 30 30 38 41 42 Z',   // 왼쪽 뿔
  hornR:  'M90 50 C100 44 106 32 107 16 C98 30 90 38 79 42 Z', // 오른쪽 뿔
  ear:    'rx="11.5" ry="6.5"',
  face:   'cx="60" cy="68" r="32"',
  pie:    'M28.5 73.6 A32 32 0 0 1 58.9 36 L59.4 51 A17 17 0 0 0 43.3 71 Z',
  eye:    'cx="49" cy="64" r="4.2"',
  muzzle: 'cx="60" cy="83" rx="15" ry="10"',
};
/* 컨셉별로 반드시 상속해야 하는 요소. 빈 배열 = 독립 제도(상속 주장 없음).
   §2 표의 모든 수치 행이 여기 덮여야 한다 — 일부만 검사하면 "빌드가 확인한다"가 절반만 참이 된다. */
const SPEC_REQUIRED = {
  'A-piehorn':  ['horn', 'hornR', 'ear', 'face', 'pie', 'eye', 'muzzle'],
  'C-signet':   ['horn', 'hornR', 'ear', 'face', 'pie', 'muzzle'],
  'E-block':    ['horn', 'hornR', 'ear', 'face', 'pie', 'muzzle'],
  'D-kitsch':   ['horn', 'hornR', 'face'],
  // F는 A 골격을 하나도 바꾸지 않고 노드 레이어만 얹는다 — 7개 전부 리터럴로 강제한다
  'F-datanode': ['horn', 'hornR', 'ear', 'face', 'pie', 'eye', 'muzzle'],
  // G도 F와 같이 골격을 하나도 바꾸지 않는다 — 헤드셋·눈꺼풀·입·팔은 전부 규격 위에 얹는 레이어다.
  // 눈꺼풀이 눈 원을 '덮되 바꾸지 않는' 방식이라 eye 리터럴도 그대로 남는다
  'G-cow':      ['horn', 'hornR', 'ear', 'face', 'pie', 'eye', 'muzzle'],
  'B-monoline': [], // 선 전용 독립 제도 — 아래 SPEC_EXEMPT에 사유 기록
};
/* 요소별 이탈 사유. 사유 없는 이탈은 빌드 실패다 — 문서와 파일이 어긋나는 유일한 경로를 막는다. */
const SPEC_EXEMPT = {
  'B-monoline': '선 전용 독립 제도. B1·B2는 6단위 획 보정으로 얼굴 r31·뿔 각 56.3°를 쓰고 귀를 버렸으며 '
              + '파이는 얼굴 윤곽선의 한 구간으로 표현한다. B3는 24 그리드에 별도 제도한 것이라 좌표계 자체가 다르다 (컨셉_기획.md §3-B)',
  'C-signet':   '눈 r4.6 — 녹아웃(구멍)으로 표현되면 같은 반지름이 시각적으로 작아 보여 키웠다. 나머지는 규격 그대로',
  'E-block':    '눈 r4.6 — 6단위 잉크 윤곽 옆에서 규격 눈이 묻혀 키웠다. 나머지는 규격 그대로',
  'D-kitsch':   '귀 rx12/ry7 · 눈 r4(표정별 3.8) · 주둥이 rx17/ry11.5 — 3.5단위 잉크 윤곽이 붙으면 규격 비례가 시각적으로 얇아져 전반 보정했다. '
              + '파이 세그먼트 대신 v1.1 우상단 얼룩을 계승한다 (컨셉_기획.md §3-D)',
};

/* 색상 리터럴 정규화 — #ABC 축약과 #RRGGBBAA 알파 접미사를 한 형태로 모은다. */
const HEX_RE = /#[0-9a-fA-F]{3,8}\b/g;
function normalizeHex(raw) {
  let hex = raw.toUpperCase();
  if (hex.length === 4) hex = '#' + [...hex.slice(1)].map((c) => c + c).join(''); // #ABC → #AABBCC
  return hex.slice(0, 7); // 알파 접미사 제거
}

const errors = [];
const warnings = [];
const fail = (file, msg) => errors.push(`${file}: ${msg}`);

function walk(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    return e.isDirectory() ? walk(p) : e.name.endsWith('.svg') ? [p] : [];
  });
}

/** 구조·브랜드 규약 검증. 렌더 가능 여부는 별도로 resvg가 판정한다. */
function validate(file, src) {
  const rel = path.relative(ROOT, file);

  // 1) 최소 XML 건전성 — 태그 균형과 루트 요소
  const opens = (src.match(/<(?!\/|\?|!)[a-zA-Z]/g) || []).length;
  const closes = (src.match(/<\//g) || []).length;
  const selfClose = (src.match(/\/>/g) || []).length;
  if (opens !== closes + selfClose) {
    fail(rel, `태그 불균형 — 여는 태그 ${opens} · 닫는 태그 ${closes} · 자체 종료 ${selfClose}`);
  }
  if (!/^\s*<svg[\s>]/.test(src.replace(/<\?xml[^>]*\?>\s*/, ''))) {
    fail(rel, '루트 요소가 <svg>가 아님');
  }

  // 2) 이식성 — xmlns 필수, viewBox 필수, width/height 하드코딩 금지
  //    (하드코딩 시 HTML·ICO 파이프라인에서 크기 제어가 불가능해진다)
  if (!/xmlns=["']http:\/\/www\.w3\.org\/2000\/svg["']/.test(src)) fail(rel, 'xmlns 선언 누락');
  if (!/viewBox=["'][^"']+["']/.test(src)) fail(rel, 'viewBox 누락');
  const svgTag = (src.match(/<svg[^>]*>/) || [''])[0]; // 루트가 없어도 여기서 죽지 않는다
  if (/\swidth=["']/.test(svgTag) || /\sheight=["']/.test(svgTag)) {
    fail(rel, '<svg>에 width/height 하드코딩됨 — viewBox만 사용할 것');
  }
  // currentColor + 루트 color 속성은 같이 쓸 수 없다. 속성은 '선언값'이라 부모에서 내려오는
  // 상속값을 이기므로, 붙여 두면 아이콘 세트 안에서 테마를 따라가지 못한다 — currentColor를
  // 쓰는 이유 자체가 사라진다. 단독 래스터화용 기본색은 render()가 주입한다.
  if (src.includes('currentColor') && /\scolor=["']/.test(svgTag)) {
    fail(rel, '<svg>의 color 속성이 currentColor의 CSS 상속을 이긴다 — 속성을 제거할 것 (기본색은 빌드가 주입)');
  }

  // 3) 접근성 — 스크린리더용 레이블
  if (!/role=["']img["']/.test(src) || !/aria-label=/.test(src)) {
    fail(rel, 'role="img" 또는 aria-label 누락');
  }

  // 4) 자기완결성 — 외부 참조가 있으면 file:// 컨택트시트와 ICO에서 깨진다
  if (/<image[\s>]/.test(src) || /url\(["']?https?:/.test(src) || /xlink:href=["']https?:/.test(src)) {
    fail(rel, '외부 리소스 참조 — 자기완결 SVG여야 함');
  }

  // 5) 브랜드 팔레트 — 승인 목록 밖의 색상 리터럴 금지
  for (const raw of src.match(HEX_RE) || []) {
    if (!PALETTE[normalizeHex(raw)]) fail(rel, `승인 팔레트 외 색상 ${raw} — 22 §6-5 토큰만 사용할 것`);
  }
  // 마스크 전용 색이 마스크 밖에 새어 나왔는지 — <mask>…</mask> 구간을 지운 뒤 남아 있으면 위반
  const outsideMask = src.replace(/<mask[\s\S]*?<\/mask>/g, '');
  for (const raw of outsideMask.match(HEX_RE) || []) {
    if (MASK_ONLY.has(normalizeHex(raw))) fail(rel, `${raw}는 <mask> 내부에서만 사용 가능`);
  }
  const named = src.match(/(?:fill|stroke)=["']([a-z]+)["']/g) || [];
  for (const m of named) {
    const v = m.match(/["']([a-z]+)["']/)[1];
    if (!KEYWORD_OK.has(v)) fail(rel, `색상 키워드 "${v}" 사용 — 팔레트 토큰(#HEX)으로 지정할 것`);
  }

  // 6) 공통 조형 규격 상속 — 컨셉_기획.md §2의 리터럴이 실제로 들어 있는지
  const concept = path.basename(path.dirname(file));
  const required = SPEC_REQUIRED[concept];
  if (required) {
    for (const key of required) {
      if (!src.includes(SPEC[key])) {
        fail(rel, `공통 조형 규격 이탈 — "${key}" 가 §2 수치와 다르다. 의도한 이탈이면 SPEC_EXEMPT에 사유를 기록할 것`);
      }
    }
  }
}

/* ── 래스터화 ── */
// 프로젝트 트리를 깨끗하게 유지하기 위해 node_modules를 두지 않는다.
// 래스터화가 필요하면 NODE_PATH로 resvg 설치 위치를 넘긴다:
//   NODE_PATH=<설치경로>/node_modules node build.js
let Resvg = null;
try {
  ({ Resvg } = require('@resvg/resvg-js'));
} catch { /* 아래에서 경고 처리 — 검증 단계는 의존성 없이 동작한다 */ }

/** 단독 래스터화 기본색. 파일에는 넣지 않고(=CSS 상속을 이기므로) 렌더 시점에만 주입한다. */
const RASTER_CURRENTCOLOR = '#3D2B24';

function render(src, size) {
  // currentColor는 색을 지정하지 않으면 검정으로 떨어진다. PNG·ICO는 CSS 맥락이 없으므로
  // 여기서만 잉크 기본값을 얹는다 — 원본 파일은 순수 currentColor로 남는다.
  const withDefault = src.includes('currentColor')
    ? src.replace(/<svg\b/, `<svg color="${RASTER_CURRENTCOLOR}"`)
    : src;
  const r = new Resvg(withDefault, { fitTo: { mode: 'width', value: size }, background: 'rgba(0,0,0,0)' });
  return r.render().asPng();
}

function packIco(pngPaths, outPath) {
  const py = `
import io, sys
from PIL import Image
paths = sys.argv[1:-1]
out = sys.argv[-1]
imgs = [Image.open(p).convert('RGBA') for p in paths]
imgs.sort(key=lambda i: i.size[0])
base = imgs[-1]
base.save(out, format='ICO', sizes=[i.size for i in imgs], append_images=imgs[:-1])
print('ICO', out, [i.size[0] for i in imgs])
`;
  return execFileSync('python', ['-c', py, ...pngPaths, outPath], {
    encoding: 'utf8',
    env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  });
}

/**
 * 생성한 ICO를 헤더로 되짚어 검증한다. Pillow가 조용히 프레임을 빠뜨리거나
 * 알파를 날려도 파일은 멀쩡히 열리므로, 쓰기 성공만으로는 무결성을 알 수 없다.
 */
function verifyIco(icoPath) {
  const buf = fs.readFileSync(icoPath);
  const rel = path.relative(ROOT, icoPath);
  if (buf.readUInt16LE(0) !== 0 || buf.readUInt16LE(2) !== 1) return fail(rel, 'ICONDIR 헤더 불량');
  const count = buf.readUInt16LE(4);
  const sizes = [];
  for (let i = 0; i < count; i++) {
    const e = 6 + i * 16;
    sizes.push(buf.readUInt8(e) || 256); // 0 == 256
    const bpp = buf.readUInt16LE(e + 6);
    const off = buf.readUInt32LE(e + 12);
    if (off + 32 > buf.length) { fail(rel, `${sizes[i]}px 프레임 오프셋이 파일 범위를 벗어남 — 잘린 파일`); continue; }
    const isPng = buf.slice(off, off + 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]));
    if (isPng) {
      const colorType = buf.readUInt8(off + 25); // IHDR: width4 height4 depth1 colorType1
      if (colorType !== 6 && colorType !== 4) fail(rel, `${sizes[i]}px 프레임에 알파 채널 없음 (PNG colorType=${colorType})`);
    } else if (bpp !== 32) {
      // BMP 인코딩 프레임은 32bpp가 아니면 알파가 없다. PNG 분기 안에만 검사를 두면
      // Pillow가 BMP로 떨어뜨리며 알파를 버려도 조용히 통과한다 — 정확히 이 검사가 막으려던 실패다.
      fail(rel, `${sizes[i]}px 프레임이 BMP ${bpp}bpp — 알파 없음 (32bpp 또는 PNG여야 함)`);
    }
  }
  const missing = ICO_SIZES.filter((s) => !sizes.includes(s));
  if (missing.length) fail(rel, `프레임 누락 ${missing.join('·')}px — 실제 ${sizes.sort((a, b) => a - b).join('·')}`);
}

/** SVG를 인라인 삽입용으로 손질한다. 같은 파일을 여러 크기로 반복 삽입하므로
 *  mask/gradient id가 문서 안에서 충돌한다 — 인스턴스마다 고유 접두사를 붙인다. */
function inlineSvg(src, instanceKey) {
  let out = src.replace(/<\?xml[^>]*\?>\s*/, '').trim();
  const ids = [...out.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
  for (const id of ids) {
    const uniq = `${instanceKey}-${id}`;
    out = out.split(`id="${id}"`).join(`id="${uniq}"`).split(`url(#${id})`).join(`url(#${uniq})`);
  }
  return out;
}

function writeContactSheet(files) {
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const groups = new Map();
  for (const f of files) {
    const c = path.basename(path.dirname(f));
    if (!groups.has(c)) groups.set(c, []);
    groups.get(c).push(f);
  }

  let body = '';
  for (const [concept, list] of [...groups].sort()) {
    const meta = CONCEPTS[concept];
    body += `<section class="concept">\n<h2>${esc(meta.title)}</h2>\n<p class="cnote">${esc(meta.note)}</p>\n`;
    for (const f of list.sort()) {
      const id = path.basename(f, '.svg');
      const m = MANIFEST[id];
      const src = fs.readFileSync(f, 'utf8');
      const ladder = SHEET_SIZES.map(
        (s, i) => `<figure class="sz"><span class="box" style="width:${s}px;height:${s}px">${inlineSvg(src, `${id}-${i}`)}</span><figcaption>${s}px${s === m.min ? ' · 최소' : ''}</figcaption></figure>`
      ).join('\n');
      body += `<article class="card">
  <div class="meta">
    <h3>${esc(id)}</h3>
    <dl>
      <dt>용도</dt><dd>${esc(m.use)}</dd>
      <dt>최소 크기</dt><dd>${m.min}px</dd>
      <dt>파일</dt><dd><code>svg/${esc(concept)}/${esc(id)}.svg</code></dd>
    </dl>
  </div>
  <div class="ladder">${ladder}</div>
</article>\n`;
    }
    body += `</section>\n`;
  }

  const html = `<!doctype html>
<html lang="ko">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>파이소 캐릭터 시안 — 컨택트시트</title>
<!-- 이 파일은 build.js가 생성한다. 직접 수정하지 말 것 — svg/ 를 고치고 다시 빌드한다. -->
<style>
  :root{
    --brand:#D97757; --brand-dark:#C15F3C; --brand-bg:#FBEFE9;
    --cream:#FFF8F0; --ink:#3D2B24;
    --bg:#FFFFFF; --fg:var(--ink); --card:#FFFFFF; --line:#E7DDD6; --mute:#8A7A70;
  }
  body[data-bg="dark"]{ --bg:#1C1A19; --fg:#F0EBE6; --card:#262322; --line:#3B3634; --mute:#A2958D; }
  body[data-bg="tint"]{ --bg:var(--brand-bg); --fg:var(--ink); --card:#FFFDFB; --line:#EBD9CE; --mute:#96796A; }
  *{box-sizing:border-box}
  body{margin:0;padding:28px 20px 60px;background:var(--bg);color:var(--fg);
       font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","Malgun Gothic",sans-serif;
       transition:background .15s}
  header{max-width:1180px;margin:0 auto 28px}
  h1{font-size:22px;margin:0 0 6px}
  .sub{color:var(--mute);margin:0 0 18px}
  .toggle{display:inline-flex;border:1px solid var(--line);border-radius:9px;overflow:hidden}
  .toggle button{border:0;padding:7px 15px;background:transparent;color:var(--fg);cursor:pointer;font:inherit}
  .toggle button[aria-pressed="true"]{background:var(--brand);color:#FFF8F0}
  .swatches{display:flex;gap:8px;margin-top:14px;flex-wrap:wrap}
  .sw{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--mute)}
  .sw i{width:15px;height:15px;border-radius:4px;border:1px solid var(--line);display:block}
  .concept{max-width:1180px;margin:0 auto 34px}
  h2{font-size:17px;margin:26px 0 3px;padding-top:18px;border-top:1px solid var(--line)}
  .cnote{color:var(--mute);margin:0 0 16px}
  .card{display:flex;gap:26px;align-items:flex-start;background:var(--card);
        border:1px solid var(--line);border-radius:13px;padding:18px;margin-bottom:14px;overflow-x:auto}
  .meta{flex:0 0 216px;position:sticky;left:0}
  .meta h3{margin:0 0 9px;font-size:14px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
  dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:3px 10px;font-size:12px}
  dt{color:var(--mute)}
  dd{margin:0}
  code{font-size:11px;word-break:break-all}
  .ladder{display:flex;gap:22px;align-items:flex-end}
  .sz{margin:0;text-align:center}
  /* currentColor를 쓰는 B 계열이 배경 테마를 따라가는지 여기서 바로 확인된다.
     원본 SVG에 color 속성이 없어야 이 상속이 성립한다 — build.js가 그걸 검사한다 */
  .box{display:block;color:var(--fg)}
  .box svg{width:100%;height:100%;display:block}
  figcaption{margin-top:7px;font-size:11px;color:var(--mute);white-space:nowrap}
</style>
<body data-bg="light">
<header>
  <h1>파이소 — 캐릭터 디자인 시안 컨택트시트</h1>
  <p class="sub">${files.length}개 시안 · ${groups.size}개 컨셉 · 각 시안을 ${SHEET_SIZES.join('/')}px로 동시 렌더한다. 기획 근거는 <code>컨셉_기획.md</code>.</p>
  <div class="toggle" role="group" aria-label="배경 전환">
    <button data-set="light" aria-pressed="true">라이트</button>
    <button data-set="dark" aria-pressed="false">다크</button>
    <button data-set="tint" aria-pressed="false">브랜드 틴트</button>
  </div>
  <div class="swatches">
    <span class="sw"><i style="background:#D97757"></i>brand #D97757</span>
    <span class="sw"><i style="background:#C15F3C"></i>brand-dark #C15F3C</span>
    <span class="sw"><i style="background:#FBEFE9"></i>brand-bg #FBEFE9</span>
    <span class="sw"><i style="background:#3D2B24"></i>ink #3D2B24</span>
  </div>
</header>
${body}
<script>
  document.querySelectorAll('.toggle button').forEach(function (b) {
    b.addEventListener('click', function () {
      document.body.dataset.bg = b.dataset.set;
      document.querySelectorAll('.toggle button').forEach(function (o) {
        o.setAttribute('aria-pressed', String(o === b));
      });
    });
  });
</script>
</body>
</html>
`;
  fs.writeFileSync(path.join(ROOT, 'index.html'), html);
}

/** README의 인벤토리 표를 실제 파일 목록으로 덮어쓴다 — 표와 파일이 어긋날 수 없게 만든다. */
function writeInventory(files) {
  const readme = path.join(ROOT, 'README.md');
  if (!fs.existsSync(readme)) return warnings.push('README.md 없음 — 인벤토리 표를 쓰지 않았다.');
  const rows = [];
  const groups = new Map();
  for (const f of files) {
    const c = path.basename(path.dirname(f));
    groups.set(c, (groups.get(c) || 0) + 1);
  }
  for (const [concept, meta] of Object.entries(CONCEPTS)) {
    rows.push(`| **${meta.title}** | | ${groups.get(concept) || 0}종 | |`);
    for (const f of files.filter((f) => path.basename(path.dirname(f)) === concept).sort()) {
      const id = path.basename(f, '.svg');
      const m = MANIFEST[id];
      const ico = fs.existsSync(path.join(ICO_DIR, `${id}.ico`)) ? ' · ICO' : '';
      rows.push(`| | \`${id}\` | ${m.use} | ${m.min}px~ · SVG${ico} |`);
    }
  }
  const table = ['| 컨셉 | 버전 | 용도 | 최소 크기 · 포맷 |', '|---|---|---|---|', ...rows].join('\n');
  const src = fs.readFileSync(readme, 'utf8');
  const S = '<!-- INVENTORY:START -->';
  const E = '<!-- INVENTORY:END -->';
  if (!src.includes(S) || !src.includes(E)) return fail('README.md', '인벤토리 마커 누락');
  const next = src.slice(0, src.indexOf(S) + S.length) + '\n' + table + '\n' + src.slice(src.indexOf(E));
  fs.writeFileSync(readme, next);
}

/* ── 실행 ── */
const checkOnly = process.argv.includes('--check');
const verifyIcoOnly = process.argv.includes('--verify-ico');

// 기존 ICO를 재생성 없이 검사한다. 생성 직후에만 검증하면 그 뒤에 손상된 파일을 잡을 방법이 없고,
// mutation_test가 ICO 검사 자체를 검증할 방법도 없어진다.
if (verifyIcoOnly) {
  const icos = fs.existsSync(ICO_DIR) ? fs.readdirSync(ICO_DIR).filter((f) => f.endsWith('.ico')) : [];
  if (!icos.length) { console.error('ico/ 에 ICO 파일이 없습니다.'); process.exit(1); }
  for (const f of icos) verifyIco(path.join(ICO_DIR, f));
  console.log(`ICO ${icos.length}개 검사`);
  if (errors.length) {
    console.log(`\n실패 ${errors.length}건`);
    for (const e of errors) console.log('  ✗', e);
    process.exit(1);
  }
  console.log(`ALL OK — 프레임 ${ICO_SIZES.join('·')}px · 알파 보존 전건 통과`);
  process.exit(0);
}

/* SPEC_REQUIRED가 일부 요소를 빼놓았다면 반드시 SPEC_EXEMPT에 사유가 있어야 한다.
   이 검사가 없으면 "규격을 벗어나려면 사유를 남겨야 한다"는 규칙 자체를
   SPEC_REQUIRED에서 항목 하나를 지우는 것만으로 우회할 수 있다 — 기제의 구멍이었다. */
for (const [concept, required] of Object.entries(SPEC_REQUIRED)) {
  const omitted = Object.keys(SPEC).filter((k) => !required.includes(k));
  if (omitted.length && !SPEC_EXEMPT[concept]) {
    fail('build.js', `${concept}가 규격 요소 ${omitted.join('·')}를 검사에서 뺐는데 SPEC_EXEMPT에 사유가 없다`);
  }
}

const files = walk(SVG_DIR).sort();

if (!files.length) {
  console.error('svg/ 에 SVG 파일이 없습니다.');
  process.exit(1);
}

const byConcept = new Map();
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  validate(f, src);
  const concept = path.basename(path.dirname(f));
  if (!byConcept.has(concept)) byConcept.set(concept, []);
  byConcept.get(concept).push(f);

  // 메타데이터 누락 검사 — 문서화되지 않은 에셋이 조용히 늘어나는 것을 막는다
  const id = path.basename(f, '.svg');
  if (!CONCEPTS[concept]) fail(path.relative(ROOT, f), `CONCEPTS에 "${concept}" 항목 없음`);
  if (!MANIFEST[id]) fail(path.relative(ROOT, f), `MANIFEST에 "${id}" 항목 없음 — 용도·최소 크기를 등록할 것`);

  if (Resvg) {
    try {
      render(src, 64); // 렌더 가능 여부 판정 — resvg가 파싱 실패 시 throw
    } catch (e) {
      fail(path.relative(ROOT, f), `렌더 실패 — ${e.message}`);
    }
  }
}

if (!Resvg) warnings.push('@resvg/resvg-js 미설치 — 검증만 수행하고 PNG/ICO는 생성하지 않았습니다.');

let pngCount = 0;
let icoCount = 0;

if (!checkOnly && Resvg && !errors.length) {
  // 옛 생성물을 지운다(이름이 바뀐 시안의 PNG/ICO가 남으면 인벤토리에 없는 파일이 떠돈다).
  // 디렉터리째 지우지 않고 확장자로 골라 지운다 — 사용자가 넣어 둔 파일까지 날리면 안 된다.
  fs.mkdirSync(PNG_DIR, { recursive: true });
  fs.mkdirSync(ICO_DIR, { recursive: true });
  for (const [dir, ext] of [[PNG_DIR, '.png'], [ICO_DIR, '.ico']]) {
    for (const f of fs.readdirSync(dir)) {
      if (f.toLowerCase().endsWith(ext)) fs.unlinkSync(path.join(dir, f));
    }
  }

  // 512px 미리보기 — 전 시안
  for (const f of files) {
    const src = fs.readFileSync(f, 'utf8');
    const name = path.basename(f, '.svg');
    fs.writeFileSync(path.join(PNG_DIR, `${name}.png`), render(src, 512));
    pngCount++;
  }

  // ICO — 컨셉별 대표 시안만
  const tmp = fs.mkdtempSync(path.join(require('os').tmpdir(), 'paiso-ico-'));
  for (const target of ICO_TARGETS) {
    const f = files.find((f) => path.basename(f, '.svg') === target);
    if (!f) {
      fail('build.js', `ICO 대상 "${target}" 에 해당하는 SVG가 없음 — ICO_TARGETS 갱신 필요`);
      continue;
    }
    const src = fs.readFileSync(f, 'utf8');
    const frames = ICO_SIZES.map((s) => {
      const p = path.join(tmp, `${target}-${s}.png`);
      fs.writeFileSync(p, render(src, s)); // 각 크기를 벡터에서 직접 렌더
      return p;
    });
    try {
      const out = path.join(ICO_DIR, `${target}.ico`);
      packIco(frames, out);
      verifyIco(out);
      icoCount++;
      if (target === FAVICON_FROM) {
        const fav = path.join(ICO_DIR, 'favicon.ico');
        packIco(frames, fav);
        verifyIco(fav);
        icoCount++;
      }
    } catch (e) {
      fail(path.relative(ROOT, f), `ICO 패킹 실패 — ${String(e.stderr || e.message).trim()}`);
    }
  }
  fs.rmSync(tmp, { recursive: true, force: true });
}

if (!checkOnly && !errors.length) {
  writeContactSheet(files); // index.html
  writeInventory(files);    // README.md 인벤토리 표
}

// MANIFEST에만 있고 실제 파일이 없는 유령 항목도 잡는다 (양방향 정합)
for (const id of Object.keys(MANIFEST)) {
  if (!files.some((f) => path.basename(f, '.svg') === id)) {
    fail('build.js', `MANIFEST의 "${id}" 에 해당하는 SVG 없음 — 삭제된 시안이면 항목도 지울 것`);
  }
}

/* ── 보고 ── */
console.log('시안 파일   :', files.length, '개');
for (const [c, fs_] of [...byConcept].sort()) console.log(`  ${c.padEnd(12)} ${fs_.length}개`);
if (!checkOnly && Resvg) console.log(`생성        : PNG ${pngCount}개 · ICO ${icoCount}개`);
for (const w of warnings) console.log('경고        :', w);

if (errors.length) {
  console.log(`\n실패 ${errors.length}건`);
  for (const e of errors) console.log('  ✗', e);
  process.exit(1);
}
console.log('\nALL OK — 구조·이식성·접근성·자기완결성·브랜드 팔레트 전건 통과');
