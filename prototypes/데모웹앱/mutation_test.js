/* 하네스 자체 검증 — verify.js 가 공허하지 않은지 확인한다.
 *
 * 산출물 사본에 결함을 하나씩 주입하고, verify.js 가 그 결함을 실제로 잡아내는지 본다.
 * 주입한 결함을 놓치면(=여전히 통과하면) 그 검사는 장식이다.
 *
 * 사용법: node mutation_test.js
 */
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFileSync } = require('child_process');

const ROOT = __dirname;
const ARTIFACTS = ['웹버전', '앱버전'];

/* 마지막 </script> 직전에 코드를 끼워 넣는다 — 그 시점엔 SCREENS 가 이미 만들어져 있다.
 * render 정의 문법이 산출물마다 달라도 흔들리지 않는 주입 지점이다. */
function injectAfterScreens(html, code) {
  const i = html.lastIndexOf('</script>');
  if (i < 0) return null;
  return html.slice(0, i) + `\n;try{ ${code} }catch(e){}\n` + html.slice(i);
}

/* 캐릭터 스프라이트(ast-*) 안쪽 끝을 찾는다.
   예전에는 문서에 <symbol> 이 캐릭터뿐이라 첫 '</symbol>' 이 곧 캐릭터였다. 그런데
   UI 아이콘 스프라이트(ui-*)가 생기면서 **첫 '</symbol>' 이 아이콘 것**이 됐다.
   그대로 두면 변이는 '적용됨'으로 세어지지만 엉뚱한 스프라이트에 들어가고,
   verify.js 의 캐릭터 검사는 그걸 볼 수 없어 **검출력이 조용히 사라진다** —
   실제로 아이콘 주입 직후 에셋 변이 3건이 50/50 에서 47/50 으로 그렇게 샜다.
   변이의 앵커는 '문서에서 처음 나오는 것'이 아니라 '겨누는 대상'이어야 한다. */
function astSymbolEnd(html) {
  const s = html.indexOf('id="ast-');
  if (s < 0) return -1;
  return html.indexOf('</symbol>', s);
}

/* ── 결함 정의 ────────────────────────────────────────────
 * apply(html) → 변형된 html, 또는 null(적용 불가 — 해당 산출물에 대상 패턴 없음)
 * expect      → verify 출력에 나타나야 하는 실패 태그 (문자열 또는 후보 배열)
 * only        → 해당 폼팩터에만 존재하는 검사일 때 산출물 키 */
const MUTATIONS = [
  {
    name: '외부 의존 주입 (CDN script)',
    expect: '[의존]',
    apply: html => html.replace('</head>', '<script src="https://cdn.example.com/lib.js"></script></head>'),
  },
  {
    // 화면 정의의 actions 목적지를 존재하지 않는 ID로 바꾼다.
    // 소스의 data-go 리터럴을 노리면 셸·주석 등 렌더되지 않는 자리를 건드릴 수 있어 빗나간다.
    name: '깨진 링크 주입 (존재하지 않는 화면 ID)',
    expect: '[링크]',
    apply: html => {
      const m = html.match(/actions\s*:\s*\[\s*\[\s*(['"])((?:(?!\1).)*)\1\s*,\s*(['"])([A-Z][\w-]+)\3/);
      if (!m) return null;
      return html.replace(m[0], m[0].replace(new RegExp(`${m[3]}${m[4]}${m[3]}$`), `${m[3]}Z-NOPE-999${m[3]}`));
    },
  },
  {
    name: '스키마 필드 삭제 (purpose)',
    expect: '[스키마]',
    apply: html => {
      const m = html.match(/\bpurpose\s*:/);
      if (!m) return null;
      return html.replace(/\bpurpose\s*:/, 'purposeX:');
    },
  },
  {
    // render 의 '문법 모양'(메서드 축약 / 화살표 / 인자 유무)은 산출물마다 다르다.
    // 텍스트로 본문을 파고들면 매번 빗나가므로, SCREENS 가 만들어진 뒤 객체를 직접 갈아끼운다.
    //
    // 산출물이 로드 시점에 스스로 render 를 부르면 오류가 [실행] 로, 부르지 않으면
    // 하네스의 렌더 스윕에서 [렌더] 로 잡힌다. 둘 다 '검출'이다.
    name: '렌더 런타임 오류 주입',
    expect: ['[렌더]', '[실행]'],
    apply: html => injectAfterScreens(html,
      `SCREENS[0].render = function(){ var z = null; return z.boom; };`),
  },
  {
    name: 'undefined 출력 주입',
    expect: ['[렌더]', '[실행]'],
    apply: html => injectAfterScreens(html,
      `SCREENS[0].render = (function(o){ return function(c){ ` +
      `return '<i>' + undefined + '</i>' + o.call(SCREENS[0], c); }; })(SCREENS[0].render);`),
  },
  {
    name: '프리셋 해상도 변조 (필수 해상도 누락)',
    expect: '[프리셋]',
    apply: html => {
      for (const w of [1024, 393]) {
        const re = new RegExp(`\\bw\\s*:\\s*${w}\\b`);
        if (re.test(html)) return html.replace(re, `w:${w + 7}`);
        const re2 = new RegExp(`\\bwidth\\s*:\\s*${w}\\b`);
        if (re2.test(html)) return html.replace(re2, `width:${w + 7}`);
      }
      return null;
    },
  },
  {
    name: '브랜드 컬러 변조',
    expect: '[브랜드]',
    apply: html => html.replace(/#D97757/gi, '#4488ff'),
  },
  {
    name: '구 상태코드 복귀 (CLAIM_CONFLICT_HOLD)',
    expect: '[정합]',
    apply: html => html.replace('</body>', '<!-- CLAIM_CONFLICT_HOLD --></body>'),
  },
  {
    // 가장 많이 쓰이는 탭 요소를 손가락으로 못 누를 크기로 줄인다
    // .btn 을 스타일하는 규칙이 여러 개다(.p-android .btn 등). 하나만 줄이면 나머지가 받쳐 줘
    // 실제로는 결함이 아니게 된다 — 그래서 .btn 주어 규칙의 높이를 전부 줄인다.
    name: '터치 타깃 축소 (.btn → 20px)',
    expect: '[터치]',
    apply: html => {
      let n = 0;
      const out = html.replace(/([^{}]*\.btn\s*\{[^}]*?)(min-height|height)\s*:\s*\d+(?:\.\d+)?px/g,
        (m, head, prop) => { n++; return `${head}${prop}:20px`; });
      return n ? out : null;
    },
  },
  {
    // 히트 영역 확장 오버레이를 장식용 의사요소로 격하 → 탭 영역이 실제로 사라진다.
    // 오버레이가 여러 군데 있으므로 전부 무력화한다.
    name: '히트 영역 오버레이 전면 무력화',
    expect: '[터치]',
    only: '앱버전',
    apply: html => {
      let n = 0;
      const out = html.replace(/position\s*:\s*absolute/g, m => { n++; return 'position:static'; });
      return n ? out : null;
    },
  },
  {
    name: '고아 화면 추가 (인바운드 0)',
    expect: '[고아]',
    apply: html => {
      const m = html.match(/\bconst\s+byId\s*=/);
      if (!m) return null;
      return html.replace(m[0],
        `SCREENS.push({id:'__ORPHAN__',g:(SCREENS[0]&&SCREENS[0].g),t:'고아',role:'점주(ADMIN)',` +
        `purpose:'p',entry:'e',actions:[],states:['s'],apis:['a'],tags:[['t','sys']],src:'s',` +
        `render(){return '<div>아무도 가리키지 않는 고아 화면입니다</div>';}});\n` + m[0]);
    },
  },
  {
    name: '플랫폼 분기 제거 (iOS ↔ Android 동일)',
    expect: '[플랫폼]',
    only: '앱버전',
    apply: html => {
      // platform 축을 상수로 고정한다. 산출물이 어떤 표현을 쓰든 하나는 걸린다.
      const before = html;
      const out = html
        .replace(/\bctx\.platform\b/g, "'ios'")
        .replace(/\bp\.platform\b/g, "'ios'")
        .replace(/\bisAndroid\b/g, 'false')
        .replace(/\bisIOS\b/g, 'true');
      return out === before ? null : out;
    },
  },
  {
    name: '태블릿 2-pane 제거 (폰 레이아웃 확대)',
    expect: '[태블릿]',
    only: '앱버전',
    apply: html => {
      const before = html;
      const out = html
        .replace(/\bctx\.tablet\b/g, 'false')
        .replace(/\bisTablet\b/g, 'false');
      return out === before ? null : out;
    },
  },
  {
    name: '브랜드 되돌리기 (마이파이소 → 장사하이소)',
    expect: '[브랜드]',
    apply: html => {
      const out = html.replace(/마이파이소/g, '장사하이소');
      return out === html ? null : out;
    },
  },
  {
    name: '태그라인 제거 (MY PIE, MY BUSINESS)',
    expect: '[브랜드]',
    apply: html => {
      const out = html.replace(/MY PIE, MY BUSINESS/g, '');
      return out === html ? null : out;
    },
  },
  {
    // 승인 화면에 엄지 척을 붙인다 → 승인 신호로 오독되는 배치
    name: '결정 요구 화면에 엄지 척 주입',
    expect: '[에셋]',
    apply: html => injectAfterScreens(html,
      `var __d=SCREENS.find(function(s){return /승인|확정|결정 카드/.test(s.t)&&typeof s.render==='function';});` +
      `if(__d){var __o=__d.render.bind(__d);__d.render=function(c){` +
      `return '<i><svg class="ast ast-I4" width="64" height="64"><use href="#ast-I4"/></svg></i>'+__o(c);};}`),
  },
  {
    // 데이터 화면(마진 등)에 표정 마스코트를 붙인다
    name: '데이터 화면에 마스코트 주입',
    expect: '[에셋]',
    apply: html => injectAfterScreens(html,
      `var __m=SCREENS.find(function(s){return /마진|재고/.test(s.t)&&typeof s.render==='function';});` +
      `if(__m){var __o2=__m.render.bind(__m);__m.render=function(c){` +
      `return '<i><svg class="ast ast-D2" width="48" height="48"><use href="#ast-D2"/></svg></i>'+__o2(c);};}`),
  },
  {
    // 인벤토리 최소 크기 아래로 그린다 (J 계열 24px 하한)
    name: '에셋 최소 크기 위반 주입',
    expect: '[에셋]',
    apply: html => injectAfterScreens(html,
      `var __s=SCREENS.find(function(s){return typeof s.render==='function';});` +
      `if(__s){var __o3=__s.render.bind(__s);__s.render=function(c){` +
      `return '<i><svg class="ast ast-J1" width="12" height="12"><use href="#ast-J1"/></svg></i>'+__o3(c);};}`),
  },
  {
    // 캐릭터 팔레트에 상태 의미색을 섞는다
    name: '캐릭터 스프라이트에 상태 의미색 주입',
    expect: '[에셋]',
    apply: html => {
      const i = astSymbolEnd(html);
      if (i < 0) return null;
      return html.slice(0, i) + '<rect width="1" height="1" fill="#b91c1c"/>' + html.slice(i);
    },
  },
  {
    // 안경 개편 이전의 헤드셋 시안이 스프라이트로 되돌아온 상황
    name: '헤드셋 시안 복귀 (헤드밴드·이어컵 주입)',
    expect: '[에셋]',
    apply: html => {
      const i = astSymbolEnd(html);
      if (i < 0) return null;
      return html.slice(0, i) +
        '<path d="M35 66 C31 27 109 27 105 66" fill="none" stroke="#3D2B24" stroke-width="9"/>' +
        '<path d="M27 60 C21 63 20 82 27 87 C31 90 38 87 40 82 V65 C38 59 32 57 27 60 Z" fill="#3D2B24"/>' +
        html.slice(i);
    },
  },
  {
    // 좌표 목록이 대표 1종만 잡는지 확인한다 — J 미니 이어컵은 H 헤드밴드와 다른 부품이다
    name: '헤드셋 부품 일부 복귀 (J 미니 이어컵)',
    expect: '[에셋]',
    apply: html => {
      const i = astSymbolEnd(html);
      if (i < 0) return null;
      return html.slice(0, i) + '<rect x="40.5" y="46" width="3" height="7" rx="1.5" fill="#3D2B24"/>' + html.slice(i);
    },
  },
  {
    // 좌표 금지 목록을 우회하는 경로 — 원본을 통째로 옛 판으로 되돌리면 안경만 사라진다.
    // '있어야 할 것'(안경 림) 검사가 없으면 이 변이는 통과해 버린다.
    name: '안경 림 제거 (구 시안 통째 복귀 모사)',
    expect: '[에셋]',
    apply: html => {
      if (!/class="glasses-rim"/.test(html)) return null;
      return html.replace(/ class="glasses-rim"/g, '');
    },
  },
  {
    // 이름표만 세는 검사를 우회하는 방법 — 클래스는 그대로 두고 림을 안 보이게 만든다.
    // 껍데기(반지름 0)로 바꿔도 통과하면 계약이 '이름'만 지키고 있다는 뜻이다.
    name: '안경 림 무력화 (반지름 0 껍데기)',
    expect: '[에셋]',
    apply: html => {
      if (!/class="glasses-rim"/.test(html)) return null;
      return html.replace(/(<ellipse class="glasses-rim"[^>]*?)rx="[\d.]+" ry="[\d.]+"/g, '$1rx="0" ry="0"');
    },
  },
  {
    name: '안경 림 무력화 (잉크 제거)',
    expect: '[에셋]',
    apply: html => {
      if (!/class="glasses-rim"/.test(html)) return null;
      return html.replace(/(<ellipse class="glasses-rim"[^>]*?)stroke="#3D2B24"/g, '$1stroke="none"');
    },
  },
  {
    name: '임시 마스코트 cowSVG 복귀',
    expect: '[에셋]',
    apply: html => injectAfterScreens(html, 'function cowSVG(s){return "";}'),
  },
  {
    // 3D 히어로 아트를 데이터·승인 화면에 붙인다 — 벡터 시안과 같은 금지 규칙을 받아야 한다
    name: '데이터 화면에 3D 히어로 주입',
    expect: '[에셋]',
    apply: html => injectAfterScreens(html,
      `var __h=SCREENS.find(function(s){return /마진|재고|승인|확정/.test(s.t)&&typeof s.render==='function';});` +
      `if(__h){var __o4=__h.render.bind(__h);__h.render=function(c){` +
      `return '<img class="hero-img" src="data:," alt="x">'+__o4(c);};}`),
  },
  {
    name: '역할 경계 위반 주입',
    expect: '[역할]',
    only: '앱버전',
    apply: html => {
      // 직원(OPERATOR) 화면의 actions 목적지를 점주(ADMIN) 화면으로 돌린다
      const re = /(role\s*:\s*['"][^'"]*(?:OPERATOR|직원)[^'"]*['"][\s\S]{0,3000}?actions\s*:\s*\[\s*\[\s*(['"])(?:(?!\2).)*\2\s*,\s*)(['"])[\w-]*\3/;
      if (!re.test(html)) return null;
      return html.replace(re, '$1$3A-TODAY$3');
    },
  },
];

/* ── 실행 ────────────────────────────────────────────────── */
function runVerify(dir, key) {
  try {
    execFileSync(process.execPath, [path.join(dir, 'verify.js'), key],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
    return { ok: true, out: '' };
  } catch (e) {
    return { ok: false, out: (e.stdout || '') + (e.stderr || '') };
  }
}

function setupSandbox() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'jhs-mut-'));
  fs.copyFileSync(path.join(ROOT, 'verify.js'), path.join(dir, 'verify.js'));
  for (const a of ARTIFACTS) {
    fs.mkdirSync(path.join(dir, a), { recursive: true });
    fs.copyFileSync(path.join(ROOT, a, 'index.html'), path.join(dir, a, 'index.html'));
  }
  return dir;
}

const missingArtifact = ARTIFACTS.find(a => !fs.existsSync(path.join(ROOT, a, 'index.html')));
if (missingArtifact) {
  console.error(`산출물이 없어 변이 테스트를 돌릴 수 없다: ${missingArtifact}/index.html`);
  process.exit(2);
}

const sandbox = setupSandbox();
const pristine = Object.fromEntries(
  ARTIFACTS.map(a => [a, fs.readFileSync(path.join(sandbox, a, 'index.html'), 'utf8')]));

/* 0단계: 무결한 사본은 통과해야 한다 (위양성이 아닌지) */
let fails = 0;
console.log('━━ 기준선 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━');
for (const a of ARTIFACTS) {
  const r = runVerify(sandbox, a);
  console.log(`  ${r.ok ? '✓' : '✗'} ${a} 무결 사본 ${r.ok ? '통과' : '실패 — 하네스 위양성'}`);
  if (!r.ok) { fails++; console.log(r.out.split('\n').filter(l => l.includes('✗')).slice(0, 8).map(l => '      ' + l).join('\n')); }
}

console.log('\n━━ 결함 주입 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━');
let injected = 0, caught = 0, skipped = 0;
for (const a of ARTIFACTS) {
  console.log(`\n[${a}]`);
  for (const mut of MUTATIONS) {
    if (mut.only && mut.only !== a) continue;   // 해당 폼팩터에만 존재하는 검사
    const target = path.join(sandbox, a, 'index.html');
    let mutated;
    try { mutated = mut.apply(pristine[a]); }
    catch { mutated = null; }
    if (mutated === null || mutated === pristine[a]) {
      skipped++;
      console.log(`  – ${mut.name} — 적용 대상 없음 (건너뜀)`);
      continue;
    }
    fs.writeFileSync(target, mutated, 'utf8');
    const r = runVerify(sandbox, a);
    fs.writeFileSync(target, pristine[a], 'utf8');   // 원복

    injected++;
    const want = Array.isArray(mut.expect) ? mut.expect : [mut.expect];
    const hit = want.find(t => r.out.includes(t));
    if (!r.ok && hit) { caught++; console.log(`  ✓ ${mut.name} → ${hit} 검출`); }
    else {
      fails++;
      console.log(`  ✗ ${mut.name} → 놓침 (기대: ${want.join(' 또는 ')}, 종료=${r.ok ? '통과' : '실패'})`);
    }
  }
}

fs.rmSync(sandbox, { recursive: true, force: true });

console.log(`\n━━ 결과 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
console.log(`주입 ${injected}건 · 검출 ${caught}건 · 미적용 ${skipped}건 · 실패 ${fails}건`);
if (fails) { console.log('하네스가 결함을 놓쳤다 — verify.js 를 고쳐야 한다.'); process.exit(1); }
console.log('ALL OK — 주입한 결함을 전건 검출했다.');
