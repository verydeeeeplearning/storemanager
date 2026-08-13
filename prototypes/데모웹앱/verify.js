/* 장사하이소 데모 웹앱 검증 하네스
 *
 * 두 산출물(웹버전/앱버전)을 같은 기준으로 검사한다.
 *   1) 외부 의존      — CDN·웹폰트·외부 이미지/스크립트 참조 0건 (단일 파일 원칙)
 *   2) 화면 객체 스키마 — 필수 필드 · ID 중복 · render 함수 존재
 *   3) 렌더 전수       — 전 화면 × 전 프리셋. 런타임 오류 / undefined / [object Object] 검출
 *   4) 링크 무결성     — data-go 대상이 실제 화면으로 해소 · 고아 화면(인바운드 0)
 *   5) 프리셋          — 선언 개수 하한 + 프리셋이 레이아웃 분기를 실제로 유발하는지
 *   6) 화면 수 하한    — 웹 ≥ 18 · 앱 ≥ 24
 *   7) 폼팩터 고유 규칙 — 웹: 터치 타깃 48px / 앱: 역할 경계 · 플랫폼 분기
 *
 * 사용법:  node verify.js            (둘 다)
 *          node verify.js 웹버전      (하나만)
 *
 * 하네스가 공허하지 않은지는 mutation_test.js 로 확인한다 (결함 주입 → 전건 검출).
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;

/* ── 산출물별 기대치 ────────────────────────────────────── */
const TARGETS = [
  {
    key: '웹버전',
    file: path.join(ROOT, '웹버전', 'index.html'),
    minScreens: 18,
    minPresets: 4,
    // 국내 PoS 해상도 + FHD — 넷 다 프리셋으로 존재해야 한다
    requiredPresets: [[1024, 768], [1280, 1024], [1366, 768], [1920, 1080]],
    entryPoints: ['W-TODAY'],
    touchMin: 48,          // PoS: 장갑·젖은 손 대응
    // PoS 터치 규칙: 조작 요소 48px 이상이 CSS에 실제로 선언돼 있어야 한다
    cssRules: [
      { re: /min-height\s*:\s*(4[89]|[5-9]\d|\d{3,})px/, label: 'PoS 터치 타깃 min-height ≥ 48px' },
      { re: /tabular-nums/, label: '수치 판독용 tabular-nums' },
    ],
  },
  {
    key: '앱버전',
    file: path.join(ROOT, '앱버전', 'index.html'),
    minScreens: 24,
    minPresets: 5,
    // iPhone 15 Pro · iPhone SE · Android 표준 · Android 대형 · 태블릿
    requiredPresets: [[393, 852], [375, 667], [360, 800], [412, 915]],
    requireTablet: true,          // 폭 ≥ 768 프리셋이 최소 1개
    entryPoints: ['A-LOGIN'],
    touchMin: 44,          // iOS HIG 44 / Android 48 중 낮은 쪽을 하한으로
    // 기기 프레임을 시뮬레이션하는 데모에서는 env(safe-area-inset-*)가 0으로 평가돼 무의미하다.
    // 안전영역을 '모델링했는가'를 보되, 실제 렌더에 상태바·홈 인디케이터 영역이 잡히는지로 판정한다.
    cssRules: [
      {
        re: /env\(\s*safe-area|safe-?area|home-?indicator|홈\s*인디케이터|botIOS|stIOS/i,
        label: 'safe-area(상태바·홈 인디케이터) 모델링',
      },
    ],
    // 직원(OPERATOR) ↔ 점주(ADMIN) 표면 간 직접 전이는 22 §2상 불가능
    roleBoundary: true,
  },
];

const REQUIRED_FIELDS = ['id', 'g', 't', 'role', 'purpose', 'entry', 'actions', 'states', 'apis', 'tags', 'src'];

/* 프리셋 객체 → render(ctx) 인자.
 * 산출물마다 필드 이름이 조금씩 다르다(platform/plat/os, w/width). 하네스가 관대하게 정규화하고,
 * 프리셋 원본을 dev 로도 넘겨 준다 — 산출물이 기기 치수(상태바 높이 등)를 거기서 읽기 때문이다. */
const pw = p => Number(p.w ?? p.width);
const ph = p => Number(p.h ?? p.height);
const pkeyOf = p => p.id || p.key || String(pw(p));
const platOf = p => {
  const raw = p.platform || p.plat || p.os;
  if (raw) return String(raw).toLowerCase().includes('android') ? 'android' : 'ios';
  return /android/i.test(`${p.id || ''}${p.n || ''}${p.name || ''}`) ? 'android' : 'ios';
};
const mkCtx = p => Object.assign({}, p, {
  w: pw(p), h: ph(p),
  platform: platOf(p),
  tablet: p.tablet !== undefined ? !!p.tablet : pw(p) >= 768,
  offline: false,
  dev: p,
});

/* ── DOM 스텁 ────────────────────────────────────────────
 * 초기화 코드가 만지는 멤버만 채운다. 클릭 핸들러는 하네스에서 실행되지 않는다. */
function makeStubs() {
  const el = () => ({
    innerHTML: '', textContent: '', value: '', disabled: false, style: {},
    dataset: {}, children: [], scrollTop: 0,
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    setAttribute() {}, removeAttribute() {}, getAttribute: () => null,
    appendChild() {}, removeChild() {}, insertAdjacentHTML() {},
    addEventListener() {}, removeEventListener() {},
    scrollIntoView() {}, focus() {}, blur() {}, click() {},
    closest: () => null, contains: () => false,
    // 셀렉터로 못 찾으면 null 을 주는 게 브라우저 동작이지만, 하네스에서는
    // 초기화 코드가 null 참조로 죽어 '검사 자체가 실행되지 않는' 상태가 된다.
    // 여기서 보려는 건 DOM 배선이 아니라 화면 정의이므로 항상 스텁을 돌려준다.
    querySelector: () => el(), querySelectorAll: () => [],
    getBoundingClientRect: () => ({ width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 }),
  });
  const document = {
    getElementById: el, createElement: el, createTextNode: el,
    querySelector: () => el(), querySelectorAll: () => [],
    addEventListener() {}, removeEventListener() {},
    body: el(), head: el(), documentElement: el(),
  };
  const window = {
    addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }),
    innerWidth: 1920, innerHeight: 1080, devicePixelRatio: 1,
  };
  const location = { hash: '', href: '' };
  return { document, window, location };
}

/* HTML에서 인라인 <script> 본문을 모두 뽑아 잇는다 (src= 있는 태그는 제외 — 외부 의존 검사에서 별도로 잡힌다) */
function extractScript(html) {
  const out = [];
  for (const m of html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)) out.push(m[1]);
  return out.join('\n;\n');
}

const PROBE_NAMES = ['SCREENS', 'byId', 'GROUPS', 'PRESETS', 'DEVICES', 'notesHTML', 'renderScreen'];

function loadModule(html) {
  const src = extractScript(html);
  if (!src.trim()) throw new Error('<script> 블록을 찾지 못함');
  const probe = PROBE_NAMES
    .map(n => `${n}: (typeof ${n} !== 'undefined' ? ${n} : undefined)`)
    .join(', ');
  const { document, window, location } = makeStubs();
  const fn = new Function('document', 'window', 'location', 'navigator',
    `${src}\n;return { ${probe} };`);
  return fn(document, window, location, { userAgent: 'node-verify' });
}

/* ── 개별 산출물 검사 ────────────────────────────────────── */
function check(target) {
  const errors = [];
  const warnings = [];
  const stats = {};

  if (!fs.existsSync(target.file)) {
    return { errors: [`[파일] ${target.key}/index.html 이 없음`], warnings, stats };
  }
  const html = fs.readFileSync(target.file, 'utf8');
  stats.bytes = Buffer.byteLength(html, 'utf8');

  /* ── 1. 외부 의존 ──
   * 단일 파일 원칙: 네트워크가 없어도 열리는가. 주석·문자열 속 예시 도메인은
   * 실제 로드를 일으키지 않으므로, '리소스를 물어오는 자리'만 본다. */
  const externalPatterns = [
    { re: /<script[^>]*\bsrc\s*=\s*["']?(?!["'])/gi, label: '외부 <script src>' },
    { re: /<link[^>]*\bhref\s*=\s*["']\s*(?:https?:)?\/\//gi, label: '외부 <link href>' },
    { re: /<img[^>]*\bsrc\s*=\s*["']\s*(?:https?:)?\/\//gi, label: '외부 <img src>' },
    { re: /@import\s+(?:url\()?["']?\s*(?:https?:)?\/\//gi, label: 'CSS @import 외부' },
    { re: /url\(\s*["']?\s*(?:https?:)?\/\/(?!\/)/gi, label: 'CSS url() 외부' },
    { re: /\bfetch\s*\(\s*["'`]\s*(?:https?:)?\/\//gi, label: 'fetch 외부 호출' },
    { re: /\bnew\s+(?:XMLHttpRequest|WebSocket|EventSource)\b/gi, label: '네트워크 API 사용' },
  ];
  let extCount = 0;
  for (const p of externalPatterns) {
    const hits = [...html.matchAll(p.re)];
    if (hits.length) { extCount += hits.length; errors.push(`[의존] ${p.label} ${hits.length}건 — 단일 파일 원칙 위반`); }
  }
  stats.external = extCount;

  /* ── 2. 스크립트 실행 + 심볼 확보 ── */
  let mod;
  try { mod = loadModule(html); }
  catch (e) { errors.push(`[실행] 스크립트 오류 — ${e.message}`); return { errors, warnings, stats }; }

  const SCREENS = mod.SCREENS;
  if (!Array.isArray(SCREENS) || SCREENS.length === 0) {
    errors.push('[스키마] 전역 SCREENS 배열을 찾지 못함 (브리프 §5 화면 객체 스키마)');
    return { errors, warnings, stats };
  }
  const byId = mod.byId || Object.fromEntries(SCREENS.map(s => [s.id, s]));
  stats.screens = SCREENS.length;

  if (SCREENS.length < target.minScreens)
    errors.push(`[화면수] ${SCREENS.length}개 — 하한 ${target.minScreens}개 미달`);

  /* ── 3. 프리셋 ── */
  const presets = mod.PRESETS || mod.DEVICES;
  if (!Array.isArray(presets) || !presets.length) {
    errors.push('[프리셋] 전역 PRESETS(또는 DEVICES) 배열을 찾지 못함');
  } else {
    stats.presets = presets.length;
    if (presets.length < target.minPresets)
      errors.push(`[프리셋] ${presets.length}종 — 하한 ${target.minPresets}종 미달`);

    const dims = presets.map(p => [pw(p), ph(p)]);
    if (dims.some(([w, h]) => !w || !h))
      errors.push('[프리셋] 각 프리셋은 w/h(또는 width/height) 수치를 가져야 한다');

    for (const [w, h] of target.requiredPresets || []) {
      if (!dims.some(d => d[0] === w && d[1] === h))
        errors.push(`[프리셋] 필수 해상도 ${w}×${h} 누락`);
    }
    if (target.requireTablet && !dims.some(([w]) => w >= 768))
      errors.push('[프리셋] 태블릿(가로 ≥ 768) 프리셋 누락 — 2-pane 요구');
  }

  /* ── 4. 스키마 ── */
  const seen = new Set();
  for (const s of SCREENS) {
    const id = s.id || '?';
    for (const k of REQUIRED_FIELDS)
      if (s[k] === undefined || s[k] === null) errors.push(`[스키마] ${id}: 필드 '${k}' 누락`);
    if (seen.has(id)) errors.push(`[스키마] 중복 화면 ID: ${id}`);
    seen.add(id);
    if (typeof s.render !== 'function') errors.push(`[스키마] ${id}: render 함수 없음`);
    if (mod.GROUPS && s.g && !mod.GROUPS[s.g]) errors.push(`[스키마] ${id}: 미등록 그룹키 '${s.g}'`);
  }

  /* ── 5. 렌더 전수 (화면 × 프리셋) ── */
  const links = [];               // {fromId, from, to}
  let variants = 0;
  const ctxList = (presets && presets.length ? presets : [{ w: 1024, h: 768 }]);
  const outputsByPreset = new Map(ctxList.map(p => [pkeyOf(p), []]));
  const perScreen = new Map();    // 화면ID → 프리셋별 출력 (화면 단위 편차를 보기 위함)
  for (const s of SCREENS) {
    if (typeof s.render !== 'function') continue;
    perScreen.set(s.id, []);
    for (const p of ctxList) {
      variants++;
      const pkey = pkeyOf(p);
      let out;
      const ctx = mkCtx(p);
      try { out = s.render(ctx); }
      catch (e) { errors.push(`[렌더] ${s.id}/${p.id || p.name || ctx.w}: ${e.message}`); continue; }
      if (typeof out !== 'string' || out.length < 40) {
        errors.push(`[렌더] ${s.id}/${p.id || ctx.w}: 출력이 비어 있음`); continue;
      }
      if (out.includes('undefined')) errors.push(`[렌더] ${s.id}/${p.id || ctx.w}: 출력에 'undefined' 포함`);
      if (out.includes('[object Object]')) errors.push(`[렌더] ${s.id}/${p.id || ctx.w}: 출력에 '[object Object]' 포함`);
      if (out.includes('NaN')) warnings.push(`[렌더] ${s.id}/${p.id || ctx.w}: 출력에 'NaN' 포함`);
      outputsByPreset.get(pkey).push(out);
      perScreen.get(s.id).push(out);
      for (const m of out.matchAll(/data-go="([^"]*)"/g))
        links.push({ fromId: s.id, from: `${s.id}/${p.id || ctx.w}`, to: m[1] });
    }
    // 명세 액션 대상도 링크로 센다
    for (const a of s.actions || []) {
      const to = Array.isArray(a) ? a[1] : a && a.to;
      if (to) links.push({ fromId: s.id, from: `${s.id}/actions`, to });
    }
  }
  stats.variants = variants;

  /* ── 5b. 프리셋이 레이아웃 분기를 실제로 유발하는가 ──
   * "선언했다"가 아니라 "관찰된다"로 판정한다. 두 갈래 중 하나면 충족:
   *   (a) 프리셋마다 render 출력이 다르다 (JS가 분기)
   *   (b) CSS가 프리셋 축을 셀렉터로 잡는다 (마크업은 같고 CSS가 분기)
   * 둘 다 없으면 남는 건 scale() 확대뿐이고, 그건 요구 미충족이다. */
  // 주석은 걷어낸다 — 주석 안의 `.클래스` 언급이 셀렉터로 잘못 파싱된다
  const css = ([...html.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi)].map(m => m[1]).join('\n') || html)
    .replace(/\/\*[\s\S]*?\*\//g, '');
  const join = key => (outputsByPreset.get(key) || []).join(' ');
  const cssBranchOn = re => re.test(css);
  const presetKeys = ctxList.map(pkeyOf);
  const distinctRenders = new Set(presetKeys.map(join)).size;
  // CSS 커스텀 프로퍼티를 프리셋 값으로 주입하는 방식도 정당한 분기다
  // (예: 프레임에 --sb:${P.sb}px 를 심고 CSS가 var(--sb)로 사이드바 폭을 잡는 구조).
  // 마크업이 같아도 레이아웃은 실제로 달라지므로 셀렉터 분기와 동급으로 인정한다.
  const cssVarDriven = /--[\w-]+\s*:\s*\$\{/.test(html) && /var\(\s*--[\w-]+/.test(css);
  const cssPresetBranch = cssBranchOn(/\[data-(?:preset|layout|device|tier|platform|pane)[^\]]*\]/)
    || cssBranchOn(/@container[^{]*\(/)
    || cssVarDriven;
  if (distinctRenders <= 1 && !cssPresetBranch)
    errors.push('[프리셋] 프리셋을 바꿔도 렌더 결과·CSS 분기가 모두 동일 — 단순 확대/축소는 요구 미충족');

  /* 화면 단위 편차 — 전체를 이어붙여 비교하면 한 화면만 분기해도 통과한다.
   * 프리셋에 전혀 반응하지 않는 화면을 개별로 집계해 드러낸다.
   * CSS 변수 방식이면 마크업이 같은 게 정상이므로 경고로만 남기고, 그렇지 않은데
   * 대부분의 화면이 굳어 있으면 실패로 잡는다. */
  const flatScreens = [...perScreen.entries()]
    .filter(([, outs]) => outs.length > 1 && new Set(outs).size === 1)
    .map(([id]) => id);
  stats.flatScreens = flatScreens.length;
  if (flatScreens.length) {
    const msg = `[프리셋] 프리셋에 반응하지 않는 화면 ${flatScreens.length}/${perScreen.size}개: `
      + flatScreens.slice(0, 10).join(' ') + (flatScreens.length > 10 ? ` 외 ${flatScreens.length - 10}개` : '');
    if (!cssPresetBranch && flatScreens.length > perScreen.size / 2) errors.push(msg);
    else warnings.push(msg + (cssVarDriven ? ' (CSS 변수 방식이면 정상일 수 있음 — 육안 확인 권장)' : ''));
  }

  if (presets && presets.length) {
    const at = pred => { const p = ctxList.find(pred); return p ? pkeyOf(p) : null; };
    const wOf = pw;

    // 앱: iOS ↔ Android · 폰 ↔ 태블릿 분기를 "축 하나만 바꿔" 격리 검사한다.
    //
    // 프리셋끼리 통째로 비교하면 안 된다 — ip15와 and는 화면 크기·모서리 반경·상태바 높이가
    // 애초에 다르므로, 플랫폼 분기를 전혀 안 해도 출력이 달라져 검사가 통과해 버린다.
    // 같은 기기에 platform 만 바꿔 렌더해서 그 축의 효과만 본다.
    if (target.requireTablet) {
      const sample = SCREENS.filter(s => typeof s.render === 'function').slice(0, 15);
      const renderWith = (preset, over) => sample.map(s => {
        try { return String(s.render(Object.assign(mkCtx(preset), over))); } catch { return ''; }
      }).join('');

      const phoneP = ctxList.find(p => wOf(p) < 768);
      const tabP = ctxList.find(p => wOf(p) >= 768);

      if (phoneP) {
        const asIOS = renderWith(phoneP, { platform: 'ios', tablet: false });
        const asAND = renderWith(phoneP, { platform: 'android', tablet: false });
        if (asIOS === asAND)
          errors.push('[플랫폼] 같은 기기에서 platform 만 ios↔android 로 바꿔도 렌더가 동일 — iOS/Android 크롬·내비 분기가 없음');
      }

      // 2-pane 은 "출력이 다르다"가 아니라 "구조가 있다/없다"로 본다.
      // 속성값 하나만 달라도 "다르다"는 통과하므로, rail·pane 같은 구조 클래스를 직접 찾고
      // 폰에는 그 구조가 없고 하단 탭바가 있는지까지 대조한다.
      const STRUCT = /class="[^"]*\b(rail|tsplit|two-?pane|pane|master|detail|split)\b/i;
      const TABBAR = /class="[^"]*\b(tabbar|tab-bar|bottom-?nav)\b/i;
      if (tabP && phoneP) {
        const tabOut = renderWith(tabP, {});
        const phoneOut = renderWith(phoneP, {});
        if (!STRUCT.test(tabOut))
          errors.push('[태블릿] 태블릿 렌더에 2-pane 구조(rail·pane·master-detail 클래스)가 없음 — 폰 레이아웃 확대는 요구 미충족');
        if (STRUCT.test(phoneOut) && !TABBAR.test(phoneOut))
          errors.push('[태블릿] 폰 렌더에 2-pane 구조가 있고 하단 탭바가 없음 — 폼팩터 구분이 무너졌다');
        if (tabOut === phoneOut)
          errors.push('[태블릿] 태블릿과 폰의 렌더 결과가 완전히 동일 — 2-pane 전환이 일어나지 않음');
      }
    } else {
      // 웹: 최소 해상도와 FHD 사이에 레이아웃 계층 차이가 있어야 한다
      const small = at(p => wOf(p) === 1024);
      const fhd = at(p => wOf(p) === 1920);
      if (small && fhd && join(small) === join(fhd) && !cssPresetBranch)
        errors.push('[프리셋] 1024×768과 1920×1080의 렌더 결과가 동일 — 사이드바 폭·컬럼 수·상세 패널 분기 요구 미충족');
    }
  }

  /* ── 5c. 터치 타깃 ──
   * CSS에 48px 규칙이 "존재하는가"가 아니라, 실제로 누를 수 있는 요소가 그 규칙을 받는가를 본다.
   * 렌더 결과에서 data-go 가 붙은 요소의 클래스를 모아 CSS 높이와 대조한다.
   *
   * 명시적 높이가 기준 미달인 것만 실패로 잡는다 — 높이 규칙이 없는 클래스는 내용으로
   * 높이가 정해지는 컨테이너(.card 등)이거나 색만 바꾸는 수식자(.ghost·.sm)라서
   * 정적으로 판정할 수 없다. 그건 참고 목록으로만 남긴다. */
  if (target.touchMin) {
    /* CSS 규칙을 (주어 컴파운드의 클래스 집합 → 높이)로 파싱한다.
     *
     * 클래스 하나씩 따로 보면 안 된다 — `.btn{min-height:20px}` 로 기본값이 무너져도
     * `.btn.cta{min-height:56px}` 같은 변형 규칙이 최댓값을 끌어올려 가려 버린다.
     * 요소가 실제로 걸치는 클래스 집합을 놓고, 그 집합에 적용되는 규칙만 모아 판정한다. */
    const heightIn = body => {
      const mh = body.match(/min-height\s*:\s*(\d+(?:\.\d+)?)px/);
      const h = body.match(/(?:^|[;\s])height\s*:\s*(\d+(?:\.\d+)?)px/);
      return mh ? Number(mh[1]) : (h ? Number(h[1]) : null);
    };
    const rules = [];
    for (const r of css.matchAll(/([^{}]+)\{([^}]*)\}/g)) {
      const body = r[2];
      const hv = heightIn(body);
      if (hv === null) continue;
      // 히트 영역 확장 오버레이만 탭 영역으로 인정한다 — 장식용 의사요소까지 세면 검사가 공허해진다
      const overlay = /position\s*:\s*absolute/.test(body)
        && (/\binset\b/.test(body) || (/\bleft\s*:/.test(body) && /\bright\s*:/.test(body)));
      for (const sel of r[1].split(',')) {
        // 주어 = 마지막 컴파운드 (조상 조건은 알 수 없으므로 무시하고 주어만 본다)
        const subject = sel.trim().split(/[\s>+~]+/).pop() || '';
        if (!subject.startsWith('.')) continue;
        const pseudo = /::?(?:after|before)\b/.test(subject);
        if (pseudo && !overlay) continue;
        const classes = [...subject.matchAll(/\.([\w-]+)/g)].map(m => m[1]);
        if (!classes.length) continue;
        rules.push({ classes, hv });
      }
    }

    // 렌더 결과에서 실제로 누를 수 있는 요소의 '클래스 집합'을 수집
    const tapSets = new Map();   // "a b c" → {set, count}
    for (const outs of outputsByPreset.values()) {
      for (const out of outs) {
        for (const m of out.matchAll(/<[a-z]+[^>]*\bdata-go=[^>]*>/gi)) {
          const cm = m[0].match(/class="([^"]*)"/);
          if (!cm) continue;
          const list = cm[1].split(/\s+/).filter(Boolean);
          if (!list.length) continue;
          const key = list.slice().sort().join(' ');
          const e = tapSets.get(key) || { set: new Set(list), list, count: 0 };
          e.count++; tapSets.set(key, e);
        }
      }
    }

    const undersized = [];
    let unknown = 0;
    for (const [, e] of tapSets) {
      let best = null;
      for (const rule of rules) {
        if (!rule.classes.every(c => e.set.has(c))) continue;
        if (best === null || rule.hv > best) best = rule.hv;
      }
      if (best === null) { unknown++; continue; }   // 높이를 내용이 정하는 컨테이너
      if (best < target.touchMin)
        undersized.push(`.${e.list.join('.')}(${best}px·${e.count}회)`);
    }
    stats.tapSets = tapSets.size;
    if (undersized.length)
      errors.push(`[터치] 탭 가능 요소의 높이가 기준 ${target.touchMin}px 미만: `
        + undersized.slice(0, 8).join(' ') + (undersized.length > 8 ? ` 외 ${undersized.length - 8}종` : ''));
    if (unknown) warnings.push(`[터치] 높이 규칙이 없어 정적 판정 불가한 탭 요소 ${unknown}종 (내용으로 높이가 정해지는 컨테이너로 보임)`);
  }

  /* ── 6. 링크 무결성 + 고아 화면 ── */
  // 명세에서 "이동 없음"을 뜻하는 표기들. 화면 ID가 아님이 분명한 것만 좁게 허용한다 —
  // 정체불명 문자열을 전부 눈감아 주면 링크 검사가 공허해진다.
  const NO_TARGET = new Set(['', '-', '—', '–', '없음', 'none', 'N/A']);
  const inbound = new Map(SCREENS.map(s => [s.id, 0]));
  let linkCount = 0;
  for (const l of links) {
    if (!l.to || NO_TARGET.has(String(l.to).trim())) continue;
    linkCount++;
    if (!byId[l.to]) { errors.push(`[링크] ${l.from} → 존재하지 않는 화면 '${l.to}'`); continue; }
    if (l.fromId !== l.to) inbound.set(l.to, inbound.get(l.to) + 1);
  }
  stats.links = linkCount;
  const entry = new Set(target.entryPoints || []);
  for (const s of SCREENS) {
    if (entry.has(s.id)) continue;
    if (inbound.get(s.id) === 0)
      errors.push(`[고아] ${s.id}: 다른 화면에서 도달할 경로가 없음 (인바운드 0)`);
  }

  /* ── 7. 폼팩터 고유 CSS 규칙 ── */
  for (const r of target.cssRules || [])
    if (!r.re.test(html)) errors.push(`[CSS] ${r.label} 규칙이 없음`);

  /* ── 8. 역할 경계 (앱버전) ──
   * 22 §2: OPERATOR만 보유한 계정은 (owner)/* 에 존재할 수 없고, ADMIN 홈에서 (staff)/* 로
   * 흘러들어갈 수도 없다. 그룹키가 아니라 선언된 role 문자열로 판정한다. */
  if (target.roleBoundary) {
    const kind = s => /OPERATOR|직원/.test(s.role) ? 'OPERATOR'
      : /ADMIN|점주|운영자/.test(s.role) ? 'ADMIN' : 'ANY';
    // 산출물이 직접 선언한 허용 예외를 존중한다 (사유를 코드에 남기게 하기 위함)
    const allow = new Set();
    const declared = html.match(/ROLE_XLINK_OK\s*=\s*new Set\(\[([\s\S]*?)\]\)/);
    if (declared) for (const m of declared[1].matchAll(/['"]([^'"]+)['"]/g)) allow.add(m[1]);

    for (const l of links) {
      if (!l.to || !byId[l.to]) continue;
      const a = byId[l.fromId], b = byId[l.to];
      if (!a || !b) continue;
      if (allow.has(`${l.fromId}→${l.to}`) || allow.has(`${l.fromId}->${l.to}`)) continue;
      const ka = kind(a), kb = kind(b);
      if ((ka === 'OPERATOR' && kb === 'ADMIN') || (ka === 'ADMIN' && kb === 'OPERATOR'))
        errors.push(`[역할] ${l.from} → ${l.to}: ${a.role} → ${b.role} 전이 — 22 §2상 불가능 (의도한 예외면 ROLE_XLINK_OK에 사유와 함께 등재)`);
    }
  }

  /* ── 9. 브랜드 정합 ── */
  if (!/마이파이소/.test(html)) errors.push('[브랜드] 서비스명 "마이파이소"가 없음');
  if (!/MyPAISO/.test(html)) errors.push('[브랜드] 영문 표기 "MyPAISO"가 없음');
  if (!/MY PIE, MY BUSINESS/.test(html)) errors.push('[브랜드] 태그라인 "MY PIE, MY BUSINESS"가 없음');
  if (!/#D97757/i.test(html)) errors.push('[브랜드] 시그니처 컬러 #D97757 미사용');
  if (/장사하이소/.test(html)) errors.push('[브랜드] 폐기된 서비스명 "장사하이소" 잔존');
  if (/jangsahiso/i.test(html)) errors.push('[브랜드] 폐기된 도메인 "jangsahiso" 잔존');
  if (/CLAIM_CONFLICT_HOLD/.test(html))
    errors.push('[정합] 중복 Claim을 CLAIM_CONFLICT_HOLD로 표기 — rev3 C10에서 "관리주체 변경 + 매장 Identity 신규생성"으로 대체됐고 상태 코드명은 R6 미결이라 사용자 문구로 표시해야 한다');

  /* ── 10. 캐릭터 에셋 사용 규칙 ──
   * 규칙은 `디자인 에셋/캐릭터/README.md` 의 '사용 지침'이 원본이다. 문서로만 적어 두면
   * 다음 사람이 조용히 어긴다 — 그래서 렌더 결과에서 실제로 대조한다. */
  const usedAssets = new Set([...html.matchAll(/ast-(\w+)"/g)].map(m => m[1]));
  const spriteIds = new Set([...html.matchAll(/<symbol id="ast-(\w+)"/g)].map(m => m[1]));
  stats.assets = spriteIds.size;

  if (spriteIds.size) {
    if (/function cowSVG/.test(html))
      errors.push('[에셋] 임시 마스코트 cowSVG() 잔존 — 승인 시안으로 교체돼야 한다');

    /* 스프라이트에 있는데 아무도 안 쓰는 에셋 = 죽은 무게.
     * <use> 는 템플릿 리터럴 안에서 런타임에 만들어지므로 렌더 결과에서 세되,
     * 셸(사이드바·레일 브랜드)은 화면 render() 밖에서 그려져 렌더 결과에 안 잡힌다 —
     * 소스의 호출부도 함께 센다. 안 그러면 멀쩡히 쓰는 에셋이 '미사용'으로 뜬다. */
    const referenced = new Set();
    for (const outs of perScreen.values())
      for (const out of outs)
        for (const m of out.matchAll(/<use href="#ast-(\w+)"/g)) referenced.add(m[1]);
    for (const m of html.matchAll(/\bast\(\s*'([A-Z]\d)'/g)) referenced.add(m[1]);
    for (const m of html.matchAll(/\ba\s*:\s*'([A-Z]\d)'/g)) referenced.add(m[1]);
    if (/astLockup\s*\(/.test(html) && /use href="#ast-H3"/.test(html)) referenced.add('H3');
    const dead = [...spriteIds].filter(id => !referenced.has(id));
    if (dead.length) warnings.push(`[에셋] 스프라이트에 있으나 사용되지 않음: ${dead.join(' ')}`);

    // 렌더 결과 기준 화면별 에셋 사용 대조
    const MASCOT = /^(H1|H2|H3|H4|D\d|I\d|G\d|HERO)$/; // 캐릭터가 보이는 에셋 (3D 히어로 포함)
    const THUMBS = /^(I4|G4)$/;                         // 엄지 척
    const FACE = /^(D\d|I\d|G\d)$/;                     // 표정이 있는 에셋
    // 셸(내비·레일 브랜드)은 전 화면에 주입되므로 화면별 판정에서 뺀다
    const SHELL = new Set(['H1', 'H2']);

    for (const [id, outs] of perScreen) {
      const s = byId[id];
      if (!s) continue;
      const blob = outs.join(' ');
      const used = [...new Set([...blob.matchAll(/<use href="#ast-(\w+)"/g)].map(m => m[1]))]
        .filter(a => !SHELL.has(a));
      // 3D 히어로 아트(build-hero.js)도 마스코트다 — 벡터 시안과 같은 배치 금지 규칙을 받는다
      if (/class="hero-img"/.test(blob)) used.push('HERO');
      if (!used.length) continue;

      /* 판정은 화면 '제목'으로만 한다 — purpose 는 산문이라 '동의'·'승인' 같은 낱말이
         설명 문맥에서 걸려 완료 화면까지 위반으로 잡힌다(실제로 A-CONSENT4가 그렇게 걸렸다).
         그리고 캐릭터/README 의 판별 기준은 "지금 결정을 요구하는가"이므로,
         이미 끝난 일을 알리는 화면(완료·합류·축하)은 먼저 걸러낸다. */
      const t = s.t;
      const isDone = /완료|성공|합류|축하/.test(t);
      const isData = /마진|재고|발주|정산|급여|분석|리포트|현황/.test(t);
      const isDecision = /결정 카드|승인|확정|철회|Grant|수락\/거절|범위 확인/.test(t);
      const isError = /오류|실패|예외|불일치|반려|거절|잠금|회수|충돌/.test(t);

      const mascots = used.filter(a => MASCOT.test(a));
      if (mascots.length && !isDone && (isData || isDecision))
        errors.push(`[에셋] ${id}(${t}): 데이터·승인 화면에 마스코트 ${mascots.join(',')} — 캐릭터/README 사용 지침 위반`);

      const thumbs = used.filter(a => THUMBS.test(a));
      if (thumbs.length && !isDone && (isDecision || /게이트|잠금/.test(t)))
        errors.push(`[에셋] ${id}(${t}): 사용자가 지금 판단해야 하는 화면에 엄지 척 ${thumbs.join(',')} — 승인 신호로 오독된다`);

      const faces = used.filter(a => FACE.test(a));
      if (faces.length && isError)
        errors.push(`[에셋] ${id}(${s.t}): 오류·차단 화면에 표정 에셋 ${faces.join(',')} — 조롱으로 읽힐 수 있다`);
    }

    // 최소 크기 — 인벤토리 하한 아래로 그리면 형태가 무너진다
    const minOf = {};
    const minDecl = html.match(/ASSET_MIN\s*=\s*\{([\s\S]*?)\};/);
    if (minDecl) for (const m of minDecl[1].matchAll(/(\w+)\s*:\s*\{\s*min\s*:\s*(\d+)/g)) minOf[m[1]] = Number(m[2]);
    for (const outs of perScreen.values()) {
      for (const out of outs) {
        for (const m of out.matchAll(/class="ast ast-(\w+)"\s+width="(\d+)"/g)) {
          const lim = minOf[m[1]];
          if (lim && Number(m[2]) < lim)
            errors.push(`[에셋] ${m[1]} 을 ${m[2]}px 로 렌더 — 최소 크기 ${lim}px 미만`);
        }
      }
    }

    // 캐릭터에 상태 의미색이 섞이면 StatusBadge 규약이 무너진다
    const sprite = html.match(/<svg id="ast-sprite"[\s\S]*?<\/svg>/);
    if (sprite) {
      const bad = ['#1d4ed8', '#dbeafe', '#b45309', '#fef3c7', '#15803d', '#dcfce7',
        '#b91c1c', '#fee2e2', '#6d28d9', '#ede9fe'].filter(c => new RegExp(c, 'i').test(sprite[0]));
      if (bad.length) errors.push(`[에셋] 캐릭터 스프라이트에 상태 의미색 ${bad.join(' ')} — 캐릭터가 상태 신호로 오독된다`);

      /* 2026-08-13 개편으로 마스코트는 헤드셋을 벗고 안경을 썼다(Revision-Glasses-No-Headset).
         구 시안의 부품 좌표가 다시 섞여 들어오면 한 데모 안에 두 인물이 보이게 된다.
         이름이 아니라 좌표로 잡는다 — 파일명은 바꿔도 path 는 그대로 복사되기 때문이다.
         목록은 `디자인 에셋/캐릭터/_안경리비전-규격.md` §2 의 삭제 대상에서 그대로 옮긴다.
         부품 하나만 되살아나도 걸려야 하므로 계열별 대표 1종이 아니라 **전 부품**을 적는다. */
      const HEADSET = [
        [/C31 27 109 27/, 'H·I 헤드밴드'],
        [/M27 60 C21 63/, 'H·I 왼쪽 이어컵'],
        [/M113 60 C119 63/, 'H·I 오른쪽 이어컵'],
        [/x="27" y="65" width="7" height="17"/, 'H 왼쪽 이어패드'],
        [/x="106" y="65" width="7" height="17"/, 'H 오른쪽 이어패드'],
        [/M111 82 C115 95/, 'H·I 마이크 붐'],
        [/x="89" y="100" width="10" height="6"/, 'H 마이크 팁'],
        [/C42 38 58 38/, 'J 미니 헤드밴드'],
        [/x="40\.5" y="46" width="3" height="7"/, 'J 미니 왼쪽 이어컵'],
        [/x="56\.5" y="46" width="3" height="7"/, 'J 미니 오른쪽 이어컵'],
        [/M14 30 C13 11 43 11 42 30/, 'J6 대형 헤드밴드'],
        [/x="11" y="27" width="7" height="14"/, 'J6 대형 왼쪽 이어컵'],
        [/x="38" y="27" width="7" height="14"/, 'J6 대형 오른쪽 이어컵'],
        [/M42 37 C45 44 40 48 35 48/, 'J6 대형 마이크 붐'],
        [/x="25\.2" y="62" width="11" height="19"/, 'G 계열 왼쪽 이어컵'],
        [/x="83\.8" y="62" width="11" height="19"/, 'G 계열 오른쪽 이어컵'],
      ].filter(([re]) => re.test(sprite[0])).map(([, name]) => name);
      if (HEADSET.length)
        errors.push(`[에셋] 캐릭터 스프라이트에 헤드셋 잔존: ${HEADSET.join(' · ')} — 안경 개편 이전 시안이 섞였다`);

      /* 좌표 목록은 '아는 부품'만 잡는다 — 좌표를 1단위만 틀어도 빠져나간다.
         그래서 **없어야 할 것**이 아니라 **있어야 할 것**을 함께 본다:
         캐릭터가 보이는 심볼에는 안경 림 2개(class="glasses")가 반드시 있어야 한다.
         원본을 통째로 옛 판으로 되돌리면 이쪽이 먼저 걸린다. */
      const noGlasses = [];
      const RIM_CLASS = /class\s*=\s*["'][^"']*\bglasses-rim\b[^"']*["']/;
      for (const m of sprite[0].matchAll(/<symbol id="ast-(\w+)"[^>]*>([\s\S]*?)<\/symbol>/g)) {
        if (!/^(H\d|I\d|D\d|J\d)$/.test(m[1])) continue;
        /* 이름표가 아니라 **보이는 타원**을 센다 — rx="0" 껍데기에 클래스만 붙인 우회를 막는다.
           원본 쪽 계약은 build-assets.js 가 더 자세히 본다. 여기서는 스프라이트에 그대로
           옮겨졌는지를 확인한다(주입 과정에서 지워지는 경우가 있어 양쪽 다 필요하다). */
        const rims = (m[2].match(/<(?:ellipse|circle)\b[^>]*>/gi) || []).filter(t =>
          RIM_CLASS.test(t) &&
          /\br(?:x)?\s*=\s*"(?!0["\s])/.test(t) &&        // 반지름 0 = 그려지지 않는다
          /\bstroke\s*=\s*"#3D2B24"/i.test(t) &&           // 잉크가 없으면 테가 안 보인다
          !/\bopacity\s*=\s*"0(?:\.0+)?"/.test(t));
        if (rims.length !== 2) noGlasses.push(`${m[1]}(${rims.length})`);
      }
      if (noGlasses.length)
        errors.push(`[에셋] 안경 림이 온전하지 않은 캐릭터 심볼: ${noGlasses.join(' ')} — 심볼당 보이는 glasses-rim 타원 2개(좌·우 렌즈)가 계약이다`);
    }
  }

  return { errors, warnings, stats };
}

/* ── 실행 ────────────────────────────────────────────────── */
const only = process.argv[2];
const list = only ? TARGETS.filter(t => t.key === only) : TARGETS;
if (!list.length) { console.error(`알 수 없는 대상: ${only} (웹버전 | 앱버전)`); process.exit(2); }

let failed = 0;
for (const t of list) {
  const { errors, warnings, stats } = check(t);
  console.log(`\n━━ ${t.key} ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
  console.log(`파일     : ${path.relative(ROOT, t.file)} (${(stats.bytes / 1024).toFixed(0)} KB)`);
  console.log(`화면     : ${stats.screens ?? '—'}개 (하한 ${t.minScreens})`);
  console.log(`프리셋   : ${stats.presets ?? '—'}종 (하한 ${t.minPresets})`);
  console.log(`렌더 변형: ${stats.variants ?? '—'}개`);
  console.log(`링크     : ${stats.links ?? '—'}개`);
  console.log(`외부의존 : ${stats.external ?? '—'}건`);
  console.log(`탭 요소  : ${stats.tapSets ?? '—'}종 (기준 ${t.touchMin ?? '—'}px)`);
  if (warnings.length) {
    console.log(`\n경고 ${warnings.length}건`);
    for (const w of warnings.slice(0, 20)) console.log('  ! ' + w);
    if (warnings.length > 20) console.log(`  … 외 ${warnings.length - 20}건`);
  }
  if (errors.length) {
    failed++;
    console.log(`\n실패 ${errors.length}건`);
    for (const e of errors.slice(0, 40)) console.log('  ✗ ' + e);
    if (errors.length > 40) console.log(`  … 외 ${errors.length - 40}건`);
  } else {
    console.log('\n✓ 전건 통과 — 의존·스키마·렌더·링크·고아·프리셋·브랜드');
  }
}

console.log('');
if (failed) { console.log(`━━ 결과: ${failed}/${list.length} 산출물 실패`); process.exit(1); }
console.log(`━━ 결과: ${list.length}/${list.length} 산출물 ALL OK`);
