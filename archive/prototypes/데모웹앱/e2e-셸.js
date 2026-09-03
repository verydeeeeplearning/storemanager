/* 마이파이소 데모 웹앱 — 셸 기하 검수 (실브라우저)
 *
 * e2e.js 는 '화면이 그려지는가', e2e-캐릭터.js 는 '무엇이 그려졌는가'를 본다.
 * 여기서 재는 것은 그 화면을 감싸고 있는 껍데기다 — 상단 툴바 · 좌측 목록 패널 ·
 * 센터 기기 프레임 · 우측 노트 패널. 껍데기는 '요소가 있느냐'로는 절대 판정되지 않는다.
 * 툴바가 두 줄로 접혀도 버튼은 전부 DOM 에 있고, 목록 항목이 두 줄로 흘러넘쳐도
 * querySelector 는 41개를 세어 준다. 그래서 이 파일은 존재가 아니라 **기하**만 잰다.
 *   — 자식들의 rect.top 이 몇 개의 행 밴드로 갈리는가 (툴바가 접혔는가)
 *   — scrollWidth 가 clientWidth 를 몇 px 넘는가 (패널이 가로로 새는가)
 *   — 항목 높이가 중앙값의 몇 배인가 (목록 한 줄 계약이 깨졌는가)
 *   — 기기 프레임 rect 가 #center 의 보이는 상자 안에 들어오는가 (잘리는가)
 *
 * ⑧⑨⑩ 은 셸을 만져 본다 — 검색을 타이핑하고, 그룹을 접고, 키를 누른다.
 * 만지는 검사에서도 판정 기준은 같다: 클래스나 전역 상태가 아니라 상자와 글자로만 본다.
 *
 * 뷰포트를 셋(1280·1440·1920) 도는 이유는, 셸의 결함이 대부분 폭 의존이기 때문이다.
 * 한 폭에서만 재면 "내 화면에선 되는데" 를 코드로 옮겨 적는 것에 지나지 않는다.
 * deviceScaleFactor 는 1 로 고정한다 — CSS px 계약을 재는 자리라 래스터 배율이 끼면 안 된다.
 *
 *   NODE_PATH=<playwright> node e2e-셸.js
 *   NODE_PATH=<playwright> node e2e-셸.js --mutants          # 검사가 무는지 스스로 증명한다
 *   NODE_PATH=<playwright> node e2e-셸.js <다른 index.html>   # 임의의 사본에 겨눈다
 *   ... --vp=1280 --out=<경로>                               # 뷰포트·리포트 경로 지정
 *
 * --mutants 는 편의가 아니라 이 검사들의 자격 증명이다. 셸이 이미 고쳐진 뒤에 초록만 보고
 * "검사가 있다"고 말하면, 그 검사가 결함을 잡을 수 있는지는 아무도 확인한 적이 없게 된다.
 * 결함이 나던 조건을 되살린 사본에 스스로 겨눠 붉게 뜨는지 보는 것까지가 이 파일의 사용법이다.
 * (그래서 리포트에는 대상 파일의 크기·수정시각·sha256 을 같이 적는다 —
 *  숫자가 어느 판의 것인지 못 밝히면 그 숫자는 증거가 아니다.)
 *
 * 산출: e2e-결과/셸-리포트.json      (검사별 실측값 · 통과 여부만이 아니라 숫자를 남긴다)
 *       e2e-결과/셸-변이리포트.json  (변이별로 어떤 검사가 물었는지)
 * 종료: 10개 검사가 3개 뷰포트에서 전부 통과할 때만 0.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = __dirname;
const OUT = path.join(ROOT, 'e2e-결과');

const ARGV = process.argv.slice(2);
const optOf = n => { const a = ARGV.find(x => x.startsWith(`--${n}=`)); return a ? a.slice(n.length + 3) : null; };
const ARG = ARGV.find(a => !a.startsWith('-'));
const FILE = ARG ? path.resolve(ARG) : path.join(ROOT, '앱버전', 'index.html');
const PAGE_URL = 'file:///' + FILE.replace(/\\/g, '/');
/* --out / --vp 는 변이 스위트가 자기 자식 프로세스를 부를 때 쓰는 손잡이다.
   변이본 결과가 진짜 리포트를 덮어쓰면, 마지막으로 남은 파일이 어느 판 이야기인지 알 수 없게 된다. */
const OUTFILE = optOf('out') ? path.resolve(optOf('out')) : path.join(OUT, '셸-리포트.json');
const VIEWPORTS = optOf('vp') ? optOf('vp').split(',').map(Number) : [1280, 1440, 1920];
const VH = 1000;

/* ── 임계값 ────────────────────────────────────────────────────────────────
 * 전부 '실측 두 무리 사이'에 세운다. 편의로 고른 숫자는 하나도 없다.
 */

/* 헤더 행 밴딩 허용치.
   header#top 은 align-items:center 라, 같은 행에 선 자식은 높이가 달라도 **중심선이 같다**.
   그래서 밴딩은 top 이 아니라 중심(top+h/2)으로 가른다 — top 만으로 가르면
   같은 행의 .devnote(16.5px)와 .seg(36px)가 9.75px 어긋나 가짜 2행이 된다.
   중심선끼리는 서브픽셀 말고는 벌어질 이유가 없으므로 4px 이면 넉넉하다.
   (자식별 top 은 그래도 전부 리포트에 남긴다 — 접힌 자리를 사람이 되짚는 근거가 그것이다.) */
const ROW_TOL = 4;

/* 목록 항목 높이 이상치 배수 — 중앙값의 몇 배부터 '혼자 크다'로 볼지.
   41개 중 다수는 한 줄이라 중앙값이 곧 한 줄 높이다(평균은 넘친 항목이 스스로 기준을 끌어올려 자기를 통과시킨다).
   다만 이 지표만으로는 줄바꿈을 못 잡는다 — **전부 두 줄이 되면 중앙값도 같이 올라간다.**
   실제로 높이 고정을 걷어낸 변이본에서 41개가 모두 두 줄이 됐는데 중앙값이 28 → 66.5px 로 따라 올라가
   배수는 1.0 이었다. 그래서 줄 수는 줄상자를 직접 세고(아래 __lines), 이 배수는 '텍스트 줄바꿈이 아닌
   높이 이상'(배지가 밀어낸 항목 따위)을 잡는 보조 지표로만 남긴다. */
const WRAP_RATIO = 1.4;

/* 기하 비교 여유. 서브픽셀 반올림만 흡수하는 크기다. 결함을 흡수할 만큼 크면 안 된다. */
const EPS = 1;

/* 우측 노트 패널이 화면마다 반드시 갖춰야 하는 섹션.
   찾는 방법은 신원(data-sec) 우선이다 — 보이는 글자로만 찾으면 패널이 접기 캐럿(▾)과
   항목 수 배지를 같은 상자에 담는 순간 '상태 · 게이트' 가 '▾상태 · 게이트2' 가 돼
   멀쩡한 41화면이 전부 붉게 뜬다(실제로 그렇게 났다).
   다만 신원만 보면 반대쪽 구멍이 열린다 — key 는 그대로 두고 라벨만 딴 글자로 바꾼 패널은
   사람에게는 섹션이 사라진 것과 같은데 검사는 통과한다. 그래서 **신원으로 찾고 라벨로 확인**한다.
   라벨 대조 전에 걷어내는 장식은 딱 둘이다: 접기 글리프(▾)와 꼬리의 건수 배지.
   구분자 표기 차이(설계 문서 '액션 · 이동' vs DOM '액션 → 이동')도 같은 자리에서 흡수한다. */
const NOTE_SECTIONS = [
  ['purpose', '목적'], ['entry', '진입'], ['actions', '액션 → 이동'],
  ['states', '상태 · 게이트'], ['apis', 'API · 연동'], ['tags', '태그'], ['src', '근거'],
];
const normHead = s => String(s)
  .replace(/\s+/g, '')
  .replace(/[■-◿⯀-⯿]/g, '')   // ▾ ▸ ▶ 따위 접기 글리프
  .replace(/\d+$/, '')          // 꼬리의 항목 수 배지
  .replace(/[→·/|]+/g, '|');
/* ── 계측기 (전부 page.evaluate 한 번으로 끝낸다) ───────────────────────── */

/* 줄 수를 세는 자(尺). 모든 페이지에 심어 두고 목록(③)과 노트(⑥) 양쪽에서 같은 자를 쓴다.
   높이로 어림하지 않는 이유는 앞서 적은 그대로다 — 전부 두 줄이 되면 중앙값도 같이 올라가 어림이 무너진다.
   Range.getClientRects() 는 **줄상자마다 rect 를 하나씩** 주므로, 그 개수가 곧 줄 수다.
   한 줄 안에 글꼴 크기가 다른 인라인 상자(<b> 화면 ID 와 제목)가 섞이면 top 이 몇 px 어긋나므로,
   줄 높이의 0.6배보다 크게 벌어질 때만 새 줄로 센다. 말줄임(nowrap+ellipsis)은 잘려도 한 줄이라 1 을 답한다 —
   잘라서 한 줄로 만드는 것이 이 셸이 고른 처방이고, 검사가 재야 하는 것은 '흘렀는가'다. */
async function installRuler(page) {
  await page.addInitScript(() => {
    window.__lines = el => {
      if (!el) return 0;
      const cs = getComputedStyle(el);
      let lh = parseFloat(cs.lineHeight);
      if (!isFinite(lh)) lh = parseFloat(cs.fontSize) * 1.5;
      const tol = lh * 0.6;
      const rng = document.createRange();
      rng.selectNodeContents(el);
      const tops = [...rng.getClientRects()].filter(r => r.width > 0.5 && r.height > 0.5)
        .map(r => r.top).sort((a, b) => a - b);
      let n = 0, prev = null;
      for (const t of tops) { if (prev === null || t - prev > tol) n++; prev = t; }
      return n;
    };
  });
}

/* ① 헤더가 몇 행인가 */
async function measureHeader(page, tol) {
  return page.evaluate(t => {
    const h = document.querySelector('header');
    if (!h) return { error: '<header> 를 찾지 못했다' };
    const hr = h.getBoundingClientRect();
    /* 상자를 차지하는 직계 자식 전부를 본다. '조작 가능한 것'만 골라도 결론은 같지만,
       헤더가 몇 행인지는 버튼이 아니라 상자가 정한다(.brand·.devnote 도 행을 차지한다).
       .sp 는 flex:1 여백이라 폭은 있어도 높이가 0 이므로 여기서 저절로 빠진다. */
    const kids = [...h.children].map(el => {
      const r = el.getBoundingClientRect();
      const txt = (el.textContent || '').replace(/\s+/g, ' ').trim();
      return {
        label: txt.slice(0, 24) || '#' + (el.id || el.className || el.tagName.toLowerCase()),
        id: el.id || null,
        interactive: el.tagName === 'BUTTON' || !!el.querySelector('button,a,input,select'),
        top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1),
        mid: +(r.top + r.height / 2).toFixed(1),
        w: +r.width.toFixed(1), h: +r.height.toFixed(1),
      };
    }).filter(k => k.w > 0.5 && k.h > 0.5);

    const rows = [];
    for (const k of kids.slice().sort((a, b) => a.mid - b.mid || a.top - b.top)) {
      const last = rows[rows.length - 1];
      if (last && Math.abs(last.mid - k.mid) <= t) { last.items.push(k); last.top = Math.min(last.top, k.top); }
      else rows.push({ mid: k.mid, top: k.top, items: [k] });
    }
    const tallest = kids.length ? Math.max(...kids.map(k => k.h)) : 0;
    return {
      headerHeight: +hr.height.toFixed(1), tallest,
      children: kids,
      rows: rows.map(r => ({ top: r.top, mid: r.mid, height: Math.max(...r.items.map(i => i.h)),
        labels: r.items.map(i => i.label) })),
    };
  }, tol);
}

/* ② 세 패널의 가로 넘침 — scrollWidth 가 clientWidth 를 넘으면 그만큼 잘려 있거나 스크롤이 생긴 것 */
async function measurePanels(page) {
  return page.evaluate(() => ['list', 'center', 'notes'].map(id => {
    const el = document.getElementById(id);
    if (!el) return { sel: '#' + id, missing: true };
    return { sel: '#' + id, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
      over: el.scrollWidth - el.clientWidth };
  }));
}

/* ⑤ 기기 프레임이 #center 의 보이는 상자 안에 들어오는가.
   프레임은 transform:scale 로 줄여 보여주므로 rect 는 이미 배율이 먹은 값이고,
   '잘리는가'를 묻는 자리에서는 그것이 정답이다(레이아웃 폭은 e2e.js 가 따로 본다).
   기준 상자는 #center 의 클라이언트 상자다 — 스크롤 컨테이너라 그 밖은 눈에 보이지 않는다. */
async function measureFrame(page) {
  return page.evaluate(() => {
    const c = document.getElementById('center');
    const d = document.querySelector('#frameWrap .device');
    if (!c) return { error: '#center 를 찾지 못했다' };
    if (!d) return { error: '#frameWrap .device 를 찾지 못했다' };
    const cr = c.getBoundingClientRect();
    const box = { left: cr.left + c.clientLeft, top: cr.top + c.clientTop };
    box.right = box.left + c.clientWidth;
    box.bottom = box.top + c.clientHeight;
    const r = d.getBoundingClientRect();
    const m = new DOMMatrixReadOnly(getComputedStyle(d).transform);
    return {
      scale: +m.a.toFixed(4),
      frame: { w: +r.width.toFixed(1), h: +r.height.toFixed(1) },
      center: { clientWidth: c.clientWidth, clientHeight: c.clientHeight,
        scrollWidth: c.scrollWidth, scrollHeight: c.scrollHeight },
      /* 양수 = 그만큼 상자 밖으로 나갔다 */
      over: { left: +(box.left - r.left).toFixed(1), top: +(box.top - r.top).toFixed(1),
        right: +(r.right - box.right).toFixed(1), bottom: +(r.bottom - box.bottom).toFixed(1) },
    };
  });
}

/* ③ 좌측 목록의 클리핑 · 겹침 · 줄바꿈 */
async function measureList(page) {
  return page.evaluate(() => {
    const list = document.getElementById('list');
    if (!list) return { error: '#list 를 찾지 못했다' };
    const lr = list.getBoundingClientRect();
    const cs = getComputedStyle(list);
    /* 내용 상자 = 패딩 상자에서 좌우 패딩을 뺀 것. clientWidth 에는 스크롤바가 이미 빠져 있으므로
       스크롤바를 항목이 침범했는지도 이 비교 하나로 같이 걸린다. */
    const inner = {
      left: +(lr.left + list.clientLeft + parseFloat(cs.paddingLeft)).toFixed(1),
      right: +(lr.left + list.clientLeft + list.clientWidth - parseFloat(cs.paddingRight)).toFixed(1),
    };
    const items = [...list.querySelectorAll('a')].map(a => {
      const r = a.getBoundingClientRect();
      /* 줄 수는 제목이 담긴 상자(.lt)에서 센다. 없으면 항목 자체 — 옛 마크업은 <a> 가 직접 텍스트를 물었다. */
      return { id: a.dataset.id || null,
        text: (a.textContent || '').replace(/\s+/g, ' ').trim(),
        left: +r.left.toFixed(1), right: +r.right.toFixed(1),
        top: +r.top.toFixed(1), bottom: +r.bottom.toFixed(1), h: +r.height.toFixed(1),
        lines: window.__lines(a.querySelector('.lt') || a),
        active: a.classList.contains('on') };
    });
    return { inner, clientWidth: list.clientWidth, active: (document.querySelector('#list a.on') || {}).dataset?.id || null, items };
  });
}

/* ④ 목록 항목 하나를 실제로 눌러 본다.
   hit-test 를 먼저 하는 이유 — el.click() 은 다른 요소가 위에 덮여 있어도 그냥 먹는다.
   덮여서 사람이 누를 수 없는 항목을 '클릭된다'고 적으면 그건 검사가 아니라 위안이다. */
async function clickListItem(page, i) {
  return page.evaluate(idx => {
    const a = document.querySelectorAll('#list a')[idx];
    if (!a) return { missing: true };
    a.scrollIntoView({ block: 'center' });
    const r = a.getBoundingClientRect();
    const x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2;
    const el = document.elementFromPoint(x, y);
    const hit = !!el && (el === a || a.contains(el));
    const covered = hit ? null : (el ? (el.id ? '#' + el.id : el.tagName.toLowerCase() + '.' + el.className) : '없음');
    a.click();
    return { id: a.dataset.id, hit, covered,
      hash: location.hash.slice(1), cur: (typeof ST !== 'undefined' ? ST.cur : null) };
  }, i);
}

/* ⑥ 우측 노트 패널 — 섹션 전수 · 가로 넘침 · (덤) 활성 항목의 굵어진 높이 */
async function measureNotes(page) {
  return page.evaluate(() => {
    const n = document.getElementById('notes');
    if (!n) return { error: '#notes 를 찾지 못했다' };
    const nr = n.getBoundingClientRect();
    const cs = getComputedStyle(n);
    const right = nr.left + n.clientLeft + n.clientWidth - parseFloat(cs.paddingRight);
    /* 넘쳤다면 무엇이 넘쳤는지까지 집어 준다 — px 만 적어 두면 고칠 때 또 찾아야 한다 */
    let worst = null;
    for (const el of n.querySelectorAll('*')) {
      const r = el.getBoundingClientRect();
      const o = r.right - right;
      if (o > 1 && (!worst || o > worst.over))
        worst = { over: +o.toFixed(1), tag: el.tagName.toLowerCase() + (el.className ? '.' + el.className : ''),
          text: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 48) };
    }
    const active = document.querySelector('#list a.on');
    return {
      rid: ((n.querySelector('.rid') || {}).textContent || '').split('·')[0].trim(),
      /* 신원(data-sec)과 보이는 라벨을 **둘 다** 들고 나간다. 신원만 보면 라벨이 엉뚱한 글자로
         바뀌어도 통과하고, 라벨만 보면 캐럿·배지 장식에 걸려 멀쩡한 패널이 떨어진다. 둘 다 봐야 한다. */
      sections: [...n.querySelectorAll('.nh')].map(e => ({ key: e.dataset.sec || null, text: e.textContent.trim() })),
      scrollWidth: n.scrollWidth, clientWidth: n.clientWidth, over: n.scrollWidth - n.clientWidth,
      worst,
      activeId: active ? active.dataset.id : null,
      activeH: active ? +active.getBoundingClientRect().height.toFixed(1) : null,
      activeLines: active ? window.__lines(active.querySelector('.lt') || active) : null,
    };
  });
}

/* ── ⑧⑨⑩ 상호작용 계측기 ───────────────────────────────────────────────────
 * ①~⑦ 은 가만히 있는 셸을 잰다. 여기서부터는 셸을 **만져 보고** 잰다.
 * 만지는 검사에서 제일 흔한 거짓 통과는 '상태가 바뀌었는지'를 상태 그 자체(클래스·전역 변수)로
 * 확인하는 것이다. 클래스만 붙고 CSS 가 안 먹으면 사용자는 아무것도 접히지 않은 화면을 보는데
 * 검사는 초록이다. 그래서 아래 판정은 전부 **상자와 글자**로만 한다 —
 * 보임은 rect 높이로, 목록 내용은 DOM 에 실제로 선 <a> 로, 개수는 화면에 찍힌 카운터 글자로. */

/* 지금 목록이 사용자에게 어떻게 보이는지 한 번에 읽어 온다 */
async function readList(page) {
  return page.evaluate(() => {
    const list = document.getElementById('list');
    if (!list) return { error: '#list 를 찾지 못했다' };
    const shown = a => a.getBoundingClientRect().height > 0.5;
    const all = [...list.querySelectorAll('a')];
    return {
      total: all.length,
      visible: all.filter(shown).map(a => a.dataset.id),
      hidden: all.filter(a => !shown(a)).map(a => a.dataset.id),
      groups: [...list.querySelectorAll('.gh')].map(g => {
        const box = g.parentElement.querySelector('.items');
        const items = box ? [...box.querySelectorAll('a')] : [];
        return { g: g.dataset.g, label: ((g.querySelector('.gt') || {}).textContent || '').trim(),
          count: items.length, shown: items.filter(shown).length,
          badge: ((g.querySelector('.gn') || {}).textContent || '').trim(),
          offClass: g.classList.contains('off'),
          display: box ? getComputedStyle(box).display : null };
      }),
      counter: ((document.getElementById('qCnt') || {}).textContent || '').trim(),
      empty: list.querySelector('.lempty') ? list.querySelector('.lempty').textContent.trim() : null,
      q: (document.getElementById('q') || {}).value,
      cur: (typeof ST !== 'undefined' ? ST.cur : null),
      focus: document.activeElement ? (document.activeElement.id || document.activeElement.tagName.toLowerCase()) : null,
    };
  });
}

/* 질의가 맞혀야 할 화면 집합을 **셸의 필터 함수(hitQ)를 쓰지 않고** 모델에서 직접 계산한다.
   hitQ 로 기댓값을 만들면 hitQ 가 망가져도 기댓값이 똑같이 망가져, 검사는 무슨 짓을 해도 초록이 된다.
   여기서 다시 적는 건초더미(ID · 제목 · 그룹명 · 역할 표면)가 곧 검색이 지켜야 할 계약이고,
   계약을 두 곳에 각각 적어 두는 복식부기가 이 검사의 전부다. */
async function expectedMatches(page, q) {
  return page.evaluate(query => {
    const needle = String(query).trim().toLowerCase();
    const G = typeof GROUPS !== 'undefined' ? GROUPS : {};
    const R = typeof ROLE_SURFACE !== 'undefined' ? ROLE_SURFACE : {};
    return SCREENS
      .filter(s => `${s.id} ${s.t} ${G[s.g] || ''} ${R[s.g] || ''}`.toLowerCase().includes(needle))
      .map(s => s.id);
  }, q);
}

/* 검색창에 실제로 글자를 때려 넣는다. fill() 로 값만 꽂으면 keydown 경로를 건너뛰어,
   '/' 나 화살표 처리가 타이핑을 가로채는 회귀를 영영 못 본다. */
async function typeQuery(page, q) {
  await page.click('#q');
  await page.keyboard.press('Control+a');
  if (q === '') await page.keyboard.press('Delete');
  else await page.keyboard.type(q, { delay: 4 });
  await page.waitForTimeout(60);
}

const sameSet = (a, b) => a.length === b.length && [...a].sort().join() === [...b].sort().join();

/* ── 변이 스위트 ───────────────────────────────────────────────────────────
 * 초록 불은 '검사가 있다'는 뜻이지 '검사가 문다'는 뜻이 아니다. 셸이 이미 고쳐진 뒤에 쓴 검사는
 * 한 번도 결함을 본 적이 없으므로, 무는지 아닌지는 결함을 되살려 보기 전에는 아무도 모른다.
 *
 * 여기서 제일 쉽게 저지르는 실수는 **고친 줄을 되돌리는 것**을 변이라고 부르는 것이다.
 * 실제로 두 번 헛짚었다.
 *   · 툴바에 flex-wrap 만 되살렸더니 그대로 1행이었다. 고침의 본체는 wrap 제거가 아니라
 *     @media 로 **폭 압력 자체를 없앤 것**이라, 미디어쿼리를 그대로 둔 채로는 접힐 이유가 없다.
 *   · 목록에서 height 만 걷어냈더니 항목이 커졌을 뿐 줄 수는 1 그대로였다.
 *     한 줄로 붙잡고 있던 것은 높이가 아니라 .lt 의 nowrap 이었다.
 * 그래서 각 변이는 '결함이 나던 조건'을 되살린다. 되살릴 자리를 못 찾으면 조용히 넘어가지 않고
 * 던진다 — 원본이 바뀌어 변이가 헛돌면, 그 변이는 아무것도 증명하지 못한 채 초록으로 남기 때문이다.
 */
const cut = (h, from, to, what) => {
  if (!h.includes(from)) throw new Error(`${what}: 되살릴 자리를 못 찾았다 — 원본이 바뀌었다 ("${from.slice(0, 42)}…")`);
  return h.split(from).join(to);
};
const MUTANTS = [
  { id: 'M1', check: 'header', label: '툴바 줄바꿈 부활',
    why: '줄바꿈을 되살리고 폭 압력을 줄여 주던 미디어쿼리 둘을 걷어낸다 — 셋을 같이 해야 접힌다',
    apply: h => {
      let o = cut(h, 'box-shadow:0 1px 3px rgba(0,0,0,.04);z-index:5', 'box-shadow:0 1px 3px rgba(0,0,0,.04);z-index:5;flex-wrap:wrap', 'M1 wrap');
      o = cut(o, 'header#top>*{flex:none}', 'header#top>*{}', 'M1 flex:none');
      o = cut(o, '@media (max-width:1720px){.brand small{display:none}}', '', 'M1 브랜드 부제');
      return cut(o, '@media (max-width:1560px){.seg.dev .ln{display:none}.seg.dev .sn{display:inline}}', '', 'M1 기기 약칭');
    } },
  { id: 'M2', check: 'overflow', label: '프레임 래퍼 폭 미축소',
    why: 'transform 은 그림만 줄이고 레이아웃 상자는 원래 크기로 남는다 — 폭을 fw 로 두면 태블릿이 #center 를 밀어낸다',
    apply: h => cut(h, "$('#frameWrap').style.width=(fw*sc)+'px'", "$('#frameWrap').style.width=(fw)+'px'", 'M2 래퍼 폭') },
  { id: 'M3', check: 'list', label: '목록 말줄임 제거',
    why: '한 줄로 붙잡는 것은 고정 높이가 아니라 .lt 의 nowrap 이다 — 둘 다 걷어야 제목이 흐른다',
    apply: h => {
      const o = cut(h, 'nav#list a .lt{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
        'nav#list a .lt{flex:1;min-width:0}', 'M3 말줄임');
      return cut(o, 'gap:6px;height:28px;padding:0 12px 0 9px;', 'gap:6px;padding:5px 12px 5px 9px;', 'M3 고정 높이');
    } },
  { id: 'M4', check: 'notes', label: '노트 섹션 신원 제거(접기 섹션)',
    why: '접기로 그리는 두 섹션에서만 data-sec 을 뗀다 — 나머지가 신원을 갖고 있으므로 라벨 대체 경로로 새지 않는다',
    apply: h => cut(h, '" data-sec="\'+key+\'" aria-expanded=', '" aria-expanded=', 'M4 신원') },
  { id: 'M5', check: 'notes', label: '노트 섹션 라벨 변조',
    why: '신원은 그대로 두고 보이는 글자만 바꾼다 — 신원만 보는 검사가 놓치는 자리다',
    apply: h => cut(h, "foldSec('states','상태 · 게이트'", "foldSec('states','상태값'", 'M5 라벨') },
  { id: 'M6', check: 'search', label: '검색 입력 핸들러 무력화',
    why: '타이핑이 상태에 닿지 못하게 한다 — 목록은 41개 그대로고 카운터도 안 움직인다',
    apply: h => cut(h, "if(e.target&&e.target.id==='q'){ST.q=e.target.value;buildList();}",
      "if(false&&e.target&&e.target.id==='q'){ST.q=e.target.value;buildList();}", 'M6 입력 핸들러') },
  { id: 'M7', check: 'search', label: '검색 대상을 ID 로 축소',
    why: '거르기는 하는데 제목·그룹명·역할로는 못 찾게 만든다 — 개수만 세는 검사가 통과시키는 자리다',
    apply: h => cut(h, "return (s.id+' '+s.t+' '+GROUPS[s.g]+' '+(ROLE_SURFACE[s.g]||'')).toLowerCase()",
      "return (s.id).toLowerCase()", 'M7 건초더미') },
  { id: 'M8', check: 'fold', label: '접힘 CSS 무력화',
    why: '클래스와 aria-expanded 는 멀쩡히 바뀌고 화면만 안 접힌다 — 클래스를 믿는 검사가 통과시키는 자리다',
    apply: h => cut(h, 'nav#list .items.off{display:none}', 'nav#list .items.off{}', 'M8 접힘 CSS') },
  { id: 'M9', check: 'keyboard', label: '키보드 INPUT 가드 제거',
    why: '검색창에 글자를 치는 동안에도 ←→ 가 화면을 넘겨 버린다 — 눈에 흔적이 안 남는 회귀다',
    apply: h => cut(h, 'if(typing) return;', '', 'M9 INPUT 가드') },
];

/* 변이본마다 하네스를 자식 프로세스로 다시 돌린다.
   같은 프로세스에서 재사용하지 않는 이유는 하나다 — 검사 코드가 아니라 **배포되는 하네스 그대로**가
   무는지를 봐야 하기 때문이다. 뷰포트는 하나만 돈다(변이는 폭 의존이 아니고, ①은 1280 에서 접힌다). */
async function runMutants() {
  const { spawnSync } = require('child_process');
  /* 작업 폴더는 **이 실행만의 것**이어야 한다. 고정 이름(.변이)을 쓰면 다른 사람이 같은 스위트를
     동시에 돌릴 때 서로의 폴더를 지운다 — 실제로 그렇게 났다. 먼저 끝난 쪽의 뒷정리가
     남의 변이본을 통째로 지워, M1 이후 전부 ENOENT 로 무너지고 M1 은 '아무 검사도 안 물었다'로 읽혔다.
     남의 결함으로 내 검사가 초록이 되는 것보다 나쁜 것은, 남의 뒷정리로 내 검사가 붉어지는 것이다.
     둘 다 같은 처방을 받는다 — 남과 겹치지 않는 자리에서 일하고, 자기 자리만 치운다. */
  const dir = path.join(OUT, `.변이-${process.pid}`);
  fs.mkdirSync(dir, { recursive: true });
  const src = fs.readFileSync(FILE, 'utf8');
  const rows = [];

  console.log(`\n━━ 변이 스위트 — 검사가 무는지 확인한다 (대상 ${path.basename(FILE)} · 뷰포트 1280)\n`);
  for (const m of MUTANTS) {
    const file = path.join(dir, `${m.id}.html`);
    const json = path.join(dir, `${m.id}.json`);
    let built = true, err = null;
    try {
      fs.mkdirSync(dir, { recursive: true });   // 누가 치워 갔더라도 내 자리는 내가 다시 만든다
      fs.writeFileSync(file, m.apply(src), 'utf8');
    } catch (e) { built = false; err = e.message; }

    let caught = false, by = [], detail = '';
    if (built) {
      const r = spawnSync(process.execPath, [__filename, file, `--out=${json}`, '--vp=1280'],
        { encoding: 'utf8', env: process.env, maxBuffer: 32 * 1024 * 1024 });
      if (fs.existsSync(json)) {
        const rep = JSON.parse(fs.readFileSync(json, 'utf8'));
        /* 자식이 정말 **내 변이본**을 쟀는지 확인한다. 리포트가 있다는 것만으로는 부족하다 —
           엉뚱한 파일을 잰 리포트는 '아무 검사도 안 물었다'와 구분이 안 되고, 그 둘은 정반대의 뜻이다. */
        if (path.resolve(rep.file || '') !== path.resolve(file)) {
          detail = `자식이 다른 파일을 쟀다: ${rep.file}`;
        } else {
          const ck = rep.results[0] ? rep.results[0].checks : {};
          by = Object.keys(ck).filter(k => !ck[k].ok);
          caught = by.includes(m.check);
          detail = (rep.results[0] ? rep.results[0].fails : []).filter(f => f.length).slice(0, 2).join(' | ');
        }
      } else {
        detail = `리포트가 없다 (exit ${r.status}) ${(r.stderr || '').split('\n')[0]}`;
      }
    }
    const mark = !built ? '⚠' : caught ? '✓' : '✗';
    rows.push({ id: m.id, check: m.check, label: m.label, built, err, caught, failedChecks: by, detail });
    console.log(`${mark} ${m.id} ${m.label.padEnd(26)} 기대 ${m.check.padEnd(12)} `
      + (!built ? `변이 실패: ${err}` : `실제로 떨어진 검사 [${by.join(' ') || '없음'}]`));
    if (built && detail) console.log(`    ${detail.slice(0, 200)}`);
  }

  try {
    for (const f of fs.readdirSync(dir)) fs.unlinkSync(path.join(dir, f));
    fs.rmdirSync(dir);
  } catch (e) { console.log(`  (뒷정리 생략: ${e.code || e.message})`); }

  const miss = rows.filter(r => !r.caught);
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(path.join(OUT, '셸-변이리포트.json'),
    JSON.stringify({ generated: new Date().toISOString(), file: FILE, rows }, null, 2), 'utf8');
  console.log(`\n리포트: ${path.relative(ROOT, path.join(OUT, '셸-변이리포트.json'))}`);
  console.log(`━━ 변이 ${rows.length}종 중 ${rows.length - miss.length}종을 검사가 물었다`);
  if (miss.length) {
    console.log(`✗ 못 문 변이 ${miss.length}종: ${miss.map(r => `${r.id}(${r.check})`).join(' ')}`);
    process.exit(1);
  }
  console.log('✓ ALL BITE');
}

/* ── ⑪⑫ 기기 화면 계측 ─────────────────────────────────────────────────────
 * ①~⑩ 은 셸을 잰다. 여기 둘은 셸 **안에 든 기기 화면**을 잰다 — 사용자가 실제로 보는 그림이다.
 *
 * 두 검사는 셸 뷰포트와 무관하므로 한 번만 돈다. 대신 두 가지를 강제한다.
 *   · 프레임 축소를 끈다(transform:none). 셸은 기기 프레임을 창에 맞춰 줄이는데,
 *     줄어든 픽셀에서 잰 대비비·잘림은 실기기 값이 아니다. 1:1 로 세워 놓고 잰다.
 *   · 그래서 뷰포트를 크게 잡는다 — 태블릿 1180px 이 통째로 들어가야 스크린샷이 잘리지 않는다.
 */
const DEVICE_VP = { width: 1700, height: 1500 };

/* 대비비 — **실렌더 픽셀**로 잰다.
 * 글자색은 computed color 로 정확히 알 수 있지만 배경은 그렇지 않다. 반투명 오버레이,
 * 그라디언트, 뒤에 깔린 카드가 겹치면 computed background-color 는 'transparent' 나
 * 실제와 다른 색을 답한다. 그래서 배경은 **그 자리를 찍은 픽셀의 최빈색**으로 정한다.
 * (글자 획 픽셀은 안티에일리어싱으로 중간색이 섞이므로 최빈색이 되지 않는다 —
 *  글자가 상자를 가득 채우지 않는 한 최빈색은 바탕이다.)
 * 기준: 본문 4.5:1 · 큰 글자(24px+ 또는 18.66px+ 굵게)와 UI 요소 3:1 (WCAG 2.1 AA). */
const CONTRAST = { body: 4.5, large: 3.0, LARGE_PX: 24, LARGE_BOLD_PX: 18.66 };

const srgb = c => { const s = c / 255; return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); };
const lum = ([r, g, b]) => 0.2126 * srgb(r) + 0.7152 * srgb(g) + 0.0722 * srgb(b);
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return +((x + 0.05) / (y + 0.05)).toFixed(2); };

async function measureDeviceScreens(browser, url) {
  const ctx = await browser.newContext({ viewport: DEVICE_VP, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await page.goto(url, { waitUntil: 'load' });
  await page.waitForTimeout(400);
  /* 축소를 끈다 — 이 한 줄이 '미리보기 크기'와 '실기기 크기'를 가른다 */
  await page.addStyleTag({ content: '#frameWrap .device{transform:none !important}' });

  const screens = await page.evaluate(() => (typeof SCREENS !== 'undefined' ? SCREENS.map(s => s.id) : []));
  const devices = await page.evaluate(() => (typeof DEVICES !== 'undefined'
    ? DEVICES.map(d => ({ id: d.id, n: d.n, w: d.w, h: d.h })) : []));

  const clip = [];      // ⑫ 잘림·겹침
  const contrast = [];  // ⑪ 대비비 위반
  let textSamples = 0, boxes = 0;
  const skipTally = { outside: 0, textHeavy: 0, disabled: 0, covered: 0 };

  for (const d of devices) {
    await page.evaluate(id => { const b = document.querySelector(`#devSeg button[data-d="${id}"]`); if (b) b.click(); }, d.id);
    await page.waitForTimeout(60);
    for (const id of screens) {
      await page.evaluate(h => { location.hash = h; }, id);
      await page.waitForTimeout(30);

      /* ⑫ 기하 — 가로 넘침 · 숨긴 넘침에 잘린 글자 · 형제 겹침 */
      const g = await page.evaluate(() => {
        const scr = document.querySelector('#frameWrap .scr');
        if (!scr) return null;
        const out = { over: [], cut: [], overlap: [], n: 0 };
        const all = [...scr.querySelectorAll('*')];
        out.n = all.length;
        const vis = el => { const s = getComputedStyle(el); return s.display !== 'none' && s.visibility !== 'hidden' && +s.opacity > 0.05; };
        const txt = el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
        const name = el => el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');

        /* 가로: 화면 자체가 가로로 새면 잘려 보이거나 스크롤이 생긴다 */
        if (scr.scrollWidth > scr.clientWidth + 1)
          out.over.push({ el: '.scr', by: scr.scrollWidth - scr.clientWidth });
        for (const el of all) {
          if (!vis(el)) continue;
          const s = getComputedStyle(el);
          /* 말줄임(...)은 결함이 아니라 처방이다 — 좌측 목록(③)에서 세운 계약과 같다.
             다만 **잘린 전문을 되찾을 수 있을 때만** 처방이다. title 속성이 없으면 그냥 사라진 글자라
             여기서 잡는다. 말줄임도 title 도 없이 넘치는 것은 두말할 것 없이 결함이다. */
          const ellipsized = s.textOverflow === 'ellipsis' && s.whiteSpace.includes('nowrap');
          if (el.scrollWidth > el.clientWidth + 1 && s.overflowX === 'hidden' && txt(el)
              && !(ellipsized && el.getAttribute('title')))
            out.over.push({ el: name(el), by: el.scrollWidth - el.clientWidth,
              why: ellipsized ? '말줄임인데 title 이 없어 전문을 되찾을 수 없다' : '넘쳐서 잘린다',
              text: el.textContent.trim().slice(0, 30) });
          /* 세로로 숨겨 잘린 글자 — 스크롤 못 하는 상자 안에서 내용이 넘치면 영영 안 보인다 */
          if (el.scrollHeight > el.clientHeight + 1 && s.overflowY === 'hidden' && txt(el))
            out.cut.push({ el: name(el), by: el.scrollHeight - el.clientHeight, text: el.textContent.trim().slice(0, 30) });
        }
        /* 형제 겹침 — **블록 상자끼리만** 본다.
           인라인 요소는 여러 줄에 걸치면 getBoundingClientRect() 가 줄상자들의 합집합을 돌려준다.
           그래서 두 줄로 흐른 <b> 와 두 번째 줄의 <span class="bdg"> 는 화면에서 나란히 놓여 있는데도
           사각형끼리는 겹친 것으로 읽힌다 — 실제로 이걸 17건짜리 결함으로 잘못 잡았다.
           블록 컨테이너 안의 블록 자식은 세로로 쌓이는 것이 보장되므로, 그때의 겹침만 진짜다. */
        const BLOCKY = new Set(['block', 'flex', 'grid', 'list-item', 'flow-root', 'table']);
        const seen = new Set();
        for (const el of all) {
          const p = el.parentElement;
          if (!p || seen.has(p)) continue;
          seen.add(p);
          if (!BLOCKY.has(getComputedStyle(p).display)) continue;
          const kids = [...p.children].filter(k => {
            const s = getComputedStyle(k);
            return vis(k) && s.position === 'static' && BLOCKY.has(s.display) && !s.float.includes('left') && !s.float.includes('right');
          });
          for (let i = 1; i < kids.length; i++) {
            const a = kids[i - 1].getBoundingClientRect(), b = kids[i].getBoundingClientRect();
            if (a.height < 1 || b.height < 1) continue;
            const ov = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
            const hOv = Math.min(a.right, b.right) - Math.max(a.left, b.left);
            if (ov > 1 && hOv > 1)
              out.overlap.push({ a: name(kids[i - 1]), b: name(kids[i]), by: +ov.toFixed(1) });
          }
        }
        return out;
      });
      if (g) {
        boxes += g.n;
        for (const o of g.over) clip.push({ screen: id, dev: d.id, kind: '가로넘침', ...o });
        for (const c of g.cut) clip.push({ screen: id, dev: d.id, kind: '세로잘림', ...c });
        for (const o of g.overlap) clip.push({ screen: id, dev: d.id, kind: '겹침', ...o });
      }

      /* ⑪ 대비비 — 기본 프리셋과 세로가 가장 짧은 기기에서만 잰다.
         스크린샷이 비싸고, 대비는 기기 크기가 아니라 색이 정하므로 전 프리셋을 돌 이유가 없다. */
      if (d.id !== devices[0].id && d.id !== 'ipse') continue;
      const shot = await (await page.$('#frameWrap .scr')).screenshot();
      const b64 = shot.toString('base64');
      const found = await page.evaluate(async ({ png, TH }) => {
        const scr = document.querySelector('#frameWrap .scr');
        const box = scr.getBoundingClientRect();
        const img = new Image();
        await new Promise(r => { img.onload = r; img.src = 'data:image/png;base64,' + png; });
        const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
        const g2 = c.getContext('2d', { willReadFrequently: true });
        g2.drawImage(img, 0, 0);
        const px = g2.getImageData(0, 0, c.width, c.height).data;

        const leaves = [...scr.querySelectorAll('*')].filter(el => {
          const s = getComputedStyle(el);
          if (s.display === 'none' || s.visibility === 'hidden' || +s.opacity < 0.9) return false;
          return [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
        });
        const res = [], skipped = { outside: 0, textHeavy: 0, disabled: 0, covered: 0 };
        for (const el of leaves) {
          const r = el.getBoundingClientRect();
          if (r.width < 4 || r.height < 4) continue;

          /* 꺼진(비활성) 컨트롤은 WCAG 1.4.3 이 명시적으로 면제한다.
             면제를 넓게 잡으면 검사가 무의미해지므로, 실제로 disabled 이거나 aria-disabled 인 것,
             그리고 이 산출물이 '잠김/꺼짐'을 표시하는 클래스(.off/.lock/.dis)만 센다. */
          if (el.closest('[disabled],[aria-disabled="true"],.off,.lock,.dis')) { skipped.disabled++; continue; }

          /* 시트·모달이 열리면 그 아래 화면은 어둠막(scrim) 뒤로 물러난다. 그때 뒤에 깔린 글자는
             '읽으라고 내놓은 글자'가 아니므로 대비 대상이 아니다 — 실제로 A-SWITCH 에서
             막 뒤의 칩·배지·배너가 2.1:1 로 잡혔는데, 그건 어둠막이 제 일을 하고 있다는 뜻이다.
             면제는 클래스 이름이 아니라 **가려졌는지**로 가른다: 가운데 점을 쳐서 자기가 안 잡히면 가려진 것이다. */
          const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
          const hit = document.elementFromPoint(cx, cy);
          if (!hit || !(hit === el || el.contains(hit) || hit.contains(el))) { skipped.covered++; continue; }

          /* 스크린샷 밖으로 나간 요소는 재지 않는다. 잘라 낸 자리를 억지로 읽으면
             '흰 바탕에 흰 글자 1:1' 같은 유령이 나온다 — 실제로 그렇게 나왔다. */
          const x0 = Math.round(r.left - box.left), y0 = Math.round(r.top - box.top);
          const x1 = Math.round(r.right - box.left), y1 = Math.round(r.bottom - box.top);
          if (x0 < 0 || y0 < 0 || x1 > c.width || y1 > c.height) { skipped.outside++; continue; }
          if (x1 - x0 < 4 || y1 - y0 < 4) continue;

          const cs = getComputedStyle(el);
          const m = cs.color.match(/[\d.]+/g) || [];
          const fg = [+m[0] || 0, +m[1] || 0, +m[2] || 0];

          /* 배경 = 글자 획을 뺀 나머지 픽셀의 최빈색.
             그냥 최빈색을 쓰면 글자가 상자를 채운 작은 배지에서 획 색이 배경으로 뽑히고,
             안티에일리어싱 중간색이 최빈이 되면 있지도 않은 진흙색이 나온다. */
          const hist = new Map();
          let bgN = 0;
          for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
            const i = (y * c.width + x) * 4;
            const d = Math.abs(px[i] - fg[0]) + Math.abs(px[i + 1] - fg[1]) + Math.abs(px[i + 2] - fg[2]);
            if (d < 90) continue;                       // 글자 획과 그 자락
            const k = (px[i] << 16) | (px[i + 1] << 8) | px[i + 2];
            hist.set(k, (hist.get(k) || 0) + 1);
            bgN++;
          }
          /* 남은 배경 픽셀이 상자의 4분의 1도 안 되면 그 상자는 글자가 거의 다 덮은 것이라
             배경을 신뢰할 수 없다. 모르는 것을 아는 척하느니 표본에서 뺀다. */
          if (bgN < (x1 - x0) * (y1 - y0) * 0.25) { skipped.textHeavy++; continue; }
          let bk = -1, bn = 0;
          for (const [k, n] of hist) if (n > bn) { bn = n; bk = k; }
          const bg = [(bk >> 16) & 255, (bk >> 8) & 255, bk & 255];

          const fpx = parseFloat(cs.fontSize), bold = (parseInt(cs.fontWeight, 10) || 400) >= 700;
          const large = fpx >= TH.LARGE_PX || (bold && fpx >= TH.LARGE_BOLD_PX);
          res.push({ fg, bg, fontPx: +fpx.toFixed(1), bold, large,
            tag: el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/)[0] : ''),
            text: el.textContent.trim().slice(0, 26) });
        }
        return { res, skipped };
      }, { png: b64, TH: CONTRAST });

      for (const k of Object.keys(skipTally)) skipTally[k] += found.skipped[k] || 0;
      for (const f of found.res) {
        textSamples++;
        const need = f.large ? CONTRAST.large : CONTRAST.body;
        const got = ratio(f.fg, f.bg);
        if (got < need) contrast.push({ screen: id, dev: d.id, got, need, ...f });
      }
    }
  }
  await ctx.close();
  return { screens: screens.length, devices: devices.length, boxes, textSamples, skipTally, clip, contrast };
}

/* ── 본체 ─────────────────────────────────────────────────────────────────── */
(async () => {
  /* playwright 는 이 산출물의 의존성이 아니다 — 데모 폴더에 node_modules 를 두지 않으려고
     설치 위치를 밖에서 넘긴다 (e2e.js · 캐릭터 build.js 와 같은 관례).
       NODE_PATH=<그 곳>/node_modules node e2e-셸.js       (PowerShell: $env:NODE_PATH=...) */
  let chromium;
  const tried = [];
  for (const mod of ['playwright', 'playwright-core']) {
    try { ({ chromium } = require(mod)); break; } catch (e) { tried.push(`${mod}: ${e.code || 'ERR'}`); }
  }
  if (!chromium) {
    console.error('playwright 를 찾지 못했다. 설치 후 NODE_PATH 로 위치를 넘길 것.');
    console.error('  npm i playwright-core <설치경로> && npx playwright install chromium');
    console.error('  시도: ' + tried.join(' · '));
    process.exit(2);
  }
  if (!fs.existsSync(FILE)) {
    console.error(`검수 대상이 없다: ${FILE}`);
    process.exit(2);
  }

  /* 대상 파일의 지문. 이 산출물은 여러 손이 동시에 고치는 중이라, 측정 도중에 파일이 바뀌면
     "1280 에서 통과" 같은 문장이 어느 판 이야기인지 알 수 없게 된다. 시작·끝 지문이 다르면 그렇게 말한다. */
  const stamp = f => { const b = fs.readFileSync(f);
    return { bytes: b.length, mtime: fs.statSync(f).mtime.toISOString(),
      sha256: crypto.createHash('sha256').update(b).digest('hex').slice(0, 16) }; };
  const before = stamp(FILE);
  console.log(`대상: ${FILE}`);
  console.log(`      ${before.bytes} bytes · ${before.mtime} · sha256:${before.sha256}`);

  if (ARGV.includes('--mutants')) { await runMutants(); return; }

  const browser = await chromium.launch();
  const report = [];
  let totalFail = 0;

  for (const W of VIEWPORTS) {
    const ctx = await browser.newContext({ viewport: { width: W, height: VH }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    /* 자(尺)는 반드시 goto 앞에 심는다 — addInitScript 는 '앞으로 열릴 문서'에만 걸린다.
       뒤에 부르면 이미 열린 문서에는 없어서 window.__lines 가 undefined 로 죽는다. */
    await installRuler(page);

    /* ⑦ 콘솔 위생 — 뷰포트 스윕 전체에 걸어 둔다. 특정 순간이 아니라 '도는 내내' 조용해야 한다. */
    const consoleErrors = [], pageErrors = [], external = [];
    page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
    page.on('pageerror', e => pageErrors.push(String((e && e.message) || e)));
    page.on('request', r => { const u = r.url(); if (!u.startsWith('file:') && !u.startsWith('data:')) external.push(u); });

    await page.goto(PAGE_URL, { waitUntil: 'load' });
    await page.waitForTimeout(400);

    const checks = {};
    const fails = [];
    const fail = (n, msg) => { fails.push(`[${n}] ${msg}`); };

    /* ── ① 헤더 1행 계약 ──────────────────────────────────────────────────
       툴바가 두 줄로 접히면 셸 높이가 통째로 내려앉아 센터 프레임 배율까지 같이 줄어든다.
       '버튼이 있느냐'로는 절대 안 잡히는 결함이라, 자식들의 세로 위치를 직접 밴딩해서 센다. */
    const hd = await measureHeader(page, ROW_TOL);
    checks.header = { name: '헤더 1행 계약', ...hd, rowCount: hd.rows ? hd.rows.length : null, expectRows: 1 };
    checks.header.ok = !hd.error && hd.rows.length === 1;
    if (hd.error) fail('①', hd.error);
    else if (hd.rows.length > 1) {
      const extra = hd.rows.slice(1).map((r, i) => `${i + 2}행(top ${r.top}): ${r.labels.join(' · ')}`);
      fail('①', `헤더가 ${hd.rows.length}행으로 접혔다 — 높이 ${hd.headerHeight}px `
        + `(1행이면 ${Math.round(hd.tallest + 17)}px 안팎) · ${extra.join(' / ')}`);
    }

    /* ── 프리셋 순회: ② 가로 넘침 · ⑤ 프레임 수용 ─────────────────────────
       두 검사를 한 루프에서 재는 것은 절약이 아니라 정합성 때문이다. #center 의 넘침은
       어떤 기기 프리셋이 걸려 있느냐에 따라 생겼다 사라진다(#frameWrap 은 축소 전 폭으로 자리를 잡는다).
       기본 프리셋에서만 재고 "넘침 0" 이라고 적으면, 태블릿을 고른 사용자가 보는 화면을 못 본 것이다. */
    const devices = await page.evaluate(() =>
      (typeof DEVICES !== 'undefined' ? DEVICES : []).map(d => ({ id: d.id, n: d.n, w: d.w, h: d.h, tablet: !!d.tablet })));
    if (!devices.length) fail('⑤', 'DEVICES 프리셋 목록을 읽지 못했다');

    const panelRuns = [], frameRuns = [];
    for (const d of devices) {
      const clicked = await page.evaluate(id => {
        const b = document.querySelector(`#devSeg button[data-d="${id}"]`);
        if (!b) return false; b.click(); return true;
      }, d.id);
      await page.waitForTimeout(110);
      if (!clicked) { fail('⑤', `프리셋 버튼을 찾지 못함: #devSeg button[data-d="${d.id}"]`); continue; }
      const panels = await measurePanels(page);
      const fr = await measureFrame(page);
      panelRuns.push({ preset: d.id, presetName: d.n, panels });
      frameRuns.push({ preset: d.id, presetName: d.n, size: `${d.w}×${d.h}`, ...fr });
    }

    /* ② 패널별 최악 넘침 */
    const worstPanel = {};
    for (const run of panelRuns) for (const p of run.panels) {
      if (p.missing) { fail('②', `${p.sel} 요소가 없다`); continue; }
      const cur = worstPanel[p.sel];
      if (!cur || p.over > cur.over) worstPanel[p.sel] = { over: p.over, scrollWidth: p.scrollWidth,
        clientWidth: p.clientWidth, preset: run.preset, presetName: run.presetName };
    }
    checks.overflow = { name: '패널 가로 넘침', tolerance: EPS, worst: worstPanel, runs: panelRuns };
    checks.overflow.ok = Object.values(worstPanel).every(v => v.over <= EPS) && Object.keys(worstPanel).length === 3;
    for (const [sel, v] of Object.entries(worstPanel))
      if (v.over > EPS) fail('②', `${sel} 가로 넘침 ${v.over}px (scrollWidth ${v.scrollWidth} > clientWidth ${v.clientWidth}) · 프리셋 ${v.presetName}`);

    /* ⑤ 프레임 수용 */
    const frameBad = frameRuns.filter(f => f.error || Math.max(f.over.left, f.over.right, f.over.top, f.over.bottom) > EPS);
    const slack = frameRuns.filter(f => !f.error)
      .map(f => Math.min(-f.over.left, -f.over.right, -f.over.top, -f.over.bottom));
    checks.frame = { name: '센터 프레임 수용', presets: frameRuns.length,
      minSlack: slack.length ? +Math.min(...slack).toFixed(1) : null, runs: frameRuns };
    checks.frame.ok = devices.length > 0 && frameRuns.length === devices.length && frameBad.length === 0;
    for (const f of frameBad) {
      if (f.error) { fail('⑤', `${f.presetName}: ${f.error}`); continue; }
      const sides = Object.entries(f.over).filter(([, v]) => v > EPS)
        .map(([k, v]) => `${{ left: '좌', right: '우', top: '상', bottom: '하' }[k]} ${v}px`);
      fail('⑤', `${f.presetName}(${f.size}) 프레임이 #center 밖으로 나간다 — ${sides.join(' · ')}`
        + ` · 배율 ${f.scale} · 프레임 ${f.frame.w}×${f.frame.h} · 센터 ${f.center.clientWidth}×${f.center.clientHeight}`);
    }

    /* 기본 프리셋으로 되돌린다 — 이후 목록·노트 측정이 마지막 태블릿 상태에서 이뤄지면 대표성이 없다 */
    if (devices.length) {
      await page.evaluate(id => { const b = document.querySelector(`#devSeg button[data-d="${id}"]`); if (b) b.click(); }, devices[0].id);
      await page.waitForTimeout(120);
    }

    /* ── ③ 좌측 목록 클리핑 · 겹침 · 줄바꿈 ───────────────────────────────── */
    const lst = await measureList(page);
    if (lst.error) { fail('③', lst.error); checks.list = { name: '좌측 목록 기하', ok: false, error: lst.error }; }
    else {
      const hs = lst.items.map(i => i.h).sort((a, b) => a - b);
      const median = hs.length ? (hs.length % 2 ? hs[(hs.length - 1) / 2] : (hs[hs.length / 2 - 1] + hs[hs.length / 2]) / 2) : 0;
      const clipped = lst.items.filter(i => i.left < lst.inner.left - EPS || i.right > lst.inner.right + EPS)
        .map(i => ({ id: i.id, left: i.left, right: i.right, over: +Math.max(lst.inner.left - i.left, i.right - lst.inner.right).toFixed(1) }));
      const byTop = lst.items.slice().sort((a, b) => a.top - b.top);
      const overlap = [];
      for (let i = 1; i < byTop.length; i++) {
        const gap = +(byTop[i].top - byTop[i - 1].bottom).toFixed(1);
        if (gap < -0.5) overlap.push({ a: byTop[i - 1].id, b: byTop[i].id, overlapPx: +(-gap).toFixed(1) });
      }
      /* 줄바꿈은 줄상자를 직접 센 값으로 판정한다(중앙값 배수는 아래 tall 로 따로 남긴다) */
      const wrapped = lst.items.filter(i => i.lines > 1)
        .map(i => ({ id: i.id, lines: i.lines, h: i.h, text: i.text }));
      /* 줄바꿈이 아닌데 혼자 큰 항목 — 배지나 부가 줄이 밀어낸 경우가 여기 걸린다 */
      const tall = lst.items.filter(i => median > 0 && i.h > median * WRAP_RATIO && i.lines <= 1)
        .map(i => ({ id: i.id, h: i.h, ratio: +(i.h / median).toFixed(2), text: i.text }));
      checks.list = { name: '좌측 목록 기하', entries: lst.items.length, clientWidth: lst.clientWidth,
        inner: lst.inner, medianHeight: median, wrapRatio: WRAP_RATIO,
        lineHistogram: lst.items.reduce((m, i) => (m[i.lines] = (m[i.lines] || 0) + 1, m), {}),
        clipped, overlap, wrapped, tall, activeAtMeasure: lst.active };
      checks.list.ok = clipped.length === 0 && overlap.length === 0 && wrapped.length === 0 && tall.length === 0;
      for (const c of clipped) fail('③', `${c.id} 항목이 #list 내용 상자를 ${c.over}px 벗어난다 (${c.left}~${c.right} vs ${lst.inner.left}~${lst.inner.right})`);
      for (const o of overlap) fail('③', `${o.a} ↔ ${o.b} 항목이 세로로 ${o.overlapPx}px 겹친다`);
      for (const w of wrapped) fail('③', `${w.id} 항목이 ${w.lines}줄로 흐른다 — 높이 ${w.h}px (중앙값 ${median}px) · "${w.text}"`);
      for (const t of tall) fail('③', `${t.id} 항목이 혼자 크다 — 높이 ${t.h}px / 중앙값 ${median}px = ${t.ratio}배 (줄바꿈은 아니다) · "${t.text}"`);
    }

    /* ── ④ 목록 완전성 · 도달 가능성 ──────────────────────────────────────── */
    const screens = await page.evaluate(() => (typeof SCREENS !== 'undefined' ? SCREENS.map(s => s.id) : []));
    const entryIds = (lst.items || []).map(i => i.id);
    const missingInList = screens.filter(id => !entryIds.includes(id));
    const strayInList = entryIds.filter(id => !screens.includes(id));
    const unreachable = [], covered = [];
    for (let i = 0; i < entryIds.length; i++) {
      const r = await clickListItem(page, i);
      await page.waitForTimeout(20);
      if (r.missing) { unreachable.push({ index: i, why: '항목이 사라졌다' }); continue; }
      if (!r.hit) covered.push({ id: r.id, coveredBy: r.covered });
      if (r.hash !== r.id || r.cur !== r.id)
        unreachable.push({ id: r.id, hash: r.hash, cur: r.cur, why: '눌러도 그 화면으로 가지 않는다' });
    }
    checks.completeness = { name: '목록 완전성', entries: entryIds.length, screens: screens.length,
      missingInList, strayInList, covered, unreachable,
      clickable: entryIds.length - covered.length - unreachable.length };
    checks.completeness.ok = screens.length > 0 && entryIds.length === screens.length
      && missingInList.length === 0 && strayInList.length === 0 && covered.length === 0 && unreachable.length === 0;
    if (!screens.length) fail('④', 'SCREENS 모델을 읽지 못했다');
    else if (entryIds.length !== screens.length) fail('④', `목록 항목 ${entryIds.length}개 ≠ 모델 화면 ${screens.length}개`);
    if (missingInList.length) fail('④', `목록에 없는 화면 ${missingInList.length}개: ${missingInList.slice(0, 8).join(' ')}`);
    if (strayInList.length) fail('④', `모델에 없는 목록 항목 ${strayInList.length}개: ${strayInList.slice(0, 8).join(' ')}`);
    for (const c of covered) fail('④', `${c.id} 항목이 ${c.coveredBy} 에 덮여 눌리지 않는다`);
    for (const u of unreachable) fail('④', `${u.id || '#' + u.index}: ${u.why} (hash=${u.hash} cur=${u.cur})`);

    /* ── ⑥ 우측 노트 패널 전수 ────────────────────────────────────────────
       화면마다 노트가 다시 그려지므로, 섹션 누락도 가로 넘침도 화면 단위 결함이다.
       한 화면만 열어 보고 '노트 패널 정상'이라고 적는 것은 41분의 1을 본 것이다. */
    const noteMiss = [], noteOver = [], noteWrong = [];
    let worstNote = null;
    const boldWrap = [];
    const baseH = new Map((lst.items || []).map(i => [i.id, i.h]));
    for (const id of screens) {
      await page.evaluate(h => { location.hash = h; }, id);
      await page.waitForTimeout(30);
      const n = await measureNotes(page);
      if (n.error) { fail('⑥', n.error); break; }
      if (n.rid !== id) noteWrong.push({ id, rid: n.rid });
      /* 신원(data-sec) 이 있으면 그것으로 찾고, 없는 빌드에서는 라벨로 찾는다 —
         어느 쪽으로 찾았든 **보이는 라벨이 그 섹션 이름을 담고 있는지**는 반드시 확인한다.
         신원만 맞고 라벨이 딴 글자로 바뀐 패널은 사람에게는 섹션이 사라진 것과 같다. */
      const secs = n.sections || [];
      const keyed = secs.some(s => s.key);
      const miss = [];
      for (const [key, label] of NOTE_SECTIONS) {
        const hit = keyed ? secs.find(s => s.key === key)
          : secs.find(s => normHead(s.text).includes(normHead(label)));
        if (!hit) { miss.push({ key, label, why: keyed ? `data-sec="${key}" 없음` : '라벨 없음' }); continue; }
        if (!normHead(hit.text).includes(normHead(label)))
          miss.push({ key, label, why: `라벨이 "${hit.text}" 로 바뀌었다` });
      }
      if (miss.length) noteMiss.push({ id, byIdentity: keyed, missing: miss, found: secs.map(s => s.text) });
      if (n.over > EPS) {
        noteOver.push({ id, over: n.over, scrollWidth: n.scrollWidth, clientWidth: n.clientWidth, worst: n.worst });
        if (!worstNote || n.over > worstNote.over) worstNote = { id, over: n.over, worst: n.worst };
      }
      /* 활성 항목은 font-weight:700 으로 굵어진다 — 굵어져야만 두 줄이 되는 항목은
         평상시 측정(③)에서 절대 안 잡힌다. 그 구멍을 여기서 막는다.
         높이가 아니라 줄 수로 보는 이유: 지금 셸은 항목 높이를 28px 로 못박아 두었으므로
         굵어져 두 줄이 되어도 높이는 그대로고 글자만 잘린다. 높이만 보면 영영 못 잡는다. */
      const b = baseH.get(n.activeId);
      if (n.activeId && (n.activeLines > 1 || (b != null && n.activeH > b + 4)))
        boldWrap.push({ id: n.activeId, base: b, active: n.activeH, lines: n.activeLines });
    }
    checks.notes = { name: '우측 노트 패널', screens: screens.length, required: NOTE_SECTIONS.map(x=>x[1]),
      missing: noteMiss, overflow: noteOver, wrongScreen: noteWrong, worst: worstNote };
    checks.notes.ok = screens.length > 0 && noteMiss.length === 0 && noteOver.length === 0 && noteWrong.length === 0;
    for (const m of noteMiss) fail('⑥', `${m.id}: 노트 섹션 ${m.missing.length}건 이상`
      + ` — ${m.missing.map(x => `${x.label}(${x.why})`).join(' · ')}`
      + ` (있는 것: ${m.found.join(' · ') || '없음'})`);
    for (const o of noteOver) fail('⑥', `${o.id}: #notes 가로 넘침 ${o.over}px`
      + (o.worst ? ` — ${o.worst.tag} "${o.worst.text}" 가 ${o.worst.over}px 밀고 나간다` : ''));
    for (const w of noteWrong) fail('⑥', `${w.id} 로 이동했는데 노트는 ${w.rid || '(없음)'} 를 보여준다`);
    /* 굵어져야 두 줄이 되는 항목은 ③ 의 결과로 합산한다 — 같은 결함(한 줄 계약 위반)이기 때문이다 */
    if (boldWrap.length) {
      checks.list.boldWrapped = boldWrap;
      checks.list.ok = false;
      for (const w of boldWrap) fail('③', `${w.id} 항목이 선택돼 굵어지면 ${w.lines}줄이 된다`
        + ` (높이 ${w.base}px → ${w.active}px)`);
    }

    /* ── ⑧ 좌측 검색 ──────────────────────────────────────────────────────
       세 가지를 따로 묻는다. 셋을 섞으면 어디가 깨졌는지 알 수 없다.
         · 완전성 — 맞아야 할 화면이 다 남았는가 (모델에서 따로 계산한 기댓값과 집합 비교)
         · 건전성 — 남은 화면이 정말 그 질의를 담고 있는가 (개수만 세면 필터가 아무 일도 안 해도 통과한다)
         · 표시   — 카운터 글자와 빈 상태 문구가 실제 목록과 같은 이야기를 하는가 */
    const QUERIES = [
      { q: '근무', why: '제목 부분 문자열' },
      { q: 'A-SCHED', why: '화면 ID' },
      { q: '온보딩', why: '그룹명' },
      { q: 'OPERATOR', why: '역할 표면' },
      { q: 'zzzz', why: '0건' },
    ];
    const searchRuns = [];
    for (const { q, why } of QUERIES) {
      await typeQuery(page, q);
      const seen = await readList(page);
      const want = await expectedMatches(page, q);
      const bad = [];
      /* 건초더미는 페이지에서 다시 뽑는다 — 남은 항목 하나하나가 정말 질의를 담고 있는지 본다 */
      const unsound = await page.evaluate(({ ids, query }) => {
        const needle = String(query).trim().toLowerCase();
        const G = typeof GROUPS !== 'undefined' ? GROUPS : {};
        const R = typeof ROLE_SURFACE !== 'undefined' ? ROLE_SURFACE : {};
        return ids.filter(id => {
          const s = SCREENS.find(x => x.id === id);
          if (!s) return true;
          return !`${s.id} ${s.t} ${G[s.g] || ''} ${R[s.g] || ''}`.toLowerCase().includes(needle);
        });
      }, { ids: seen.visible, query: q });

      if (!sameSet(seen.visible, want))
        bad.push(`남은 화면이 기댓값과 다르다 — 기대 ${want.length}개 실제 ${seen.visible.length}개`
          + ` · 빠진 것 [${want.filter(x => !seen.visible.includes(x)).slice(0, 5).join(' ') || '없음'}]`
          + ` · 군더더기 [${seen.visible.filter(x => !want.includes(x)).slice(0, 5).join(' ') || '없음'}]`);
      if (unsound.length) bad.push(`질의를 담지 않은 항목이 남았다: ${unsound.slice(0, 5).join(' ')}`);
      /* 카운터 계약: 질의가 있으면 "<보이는 수> / <전체> 화면" */
      const m = seen.counter.match(/^(\d+)\s*\/\s*(\d+)/);
      if (!m) bad.push(`카운터가 "<보임> / <전체> 화면" 꼴이 아니다: "${seen.counter}"`);
      else {
        if (+m[1] !== seen.visible.length) bad.push(`카운터 ${m[1]} ≠ 실제 표시 ${seen.visible.length}개`);
        if (+m[2] !== screens.length) bad.push(`카운터 전체 ${m[2]} ≠ 모델 ${screens.length}개`);
      }
      if (want.length === 0) {
        if (seen.visible.length) bad.push(`0건 질의인데 ${seen.visible.length}개가 남았다`);
        if (!seen.empty || seen.empty.length < 5) bad.push(`빈 상태 문구가 없다 (.lempty="${seen.empty}")`);
      } else if (seen.empty) bad.push(`${want.length}건이 남았는데 빈 상태 문구가 같이 떴다`);

      searchRuns.push({ q, why, expected: want.length, visible: seen.visible.length,
        counter: seen.counter, empty: seen.empty, unsound: unsound.length, bad });
    }
    /* 지우면 전부 돌아오는가 — ✕ 버튼 경로로 확인한다(Esc 경로는 ⑩ 이 따로 본다) */
    await page.click('#qClr');
    await page.waitForTimeout(80);
    const cleared = await readList(page);
    const clearBad = [];
    if (cleared.visible.length !== screens.length) clearBad.push(`지운 뒤 ${cleared.visible.length}개 — 기대 ${screens.length}개`);
    if (cleared.q !== '') clearBad.push(`입력값이 남아 있다: "${cleared.q}"`);
    if (!/^(\d+)\s*화면/.test(cleared.counter) || parseInt(cleared.counter, 10) !== screens.length)
      clearBad.push(`카운터가 전체 개수로 돌아오지 않았다: "${cleared.counter}"`);
    if (cleared.empty) clearBad.push('빈 상태 문구가 남아 있다');

    checks.search = { name: '좌측 검색', queries: searchRuns, clear: { ...cleared, bad: clearBad } };
    checks.search.ok = searchRuns.every(r => !r.bad.length) && clearBad.length === 0;
    for (const r of searchRuns) for (const b of r.bad) fail('⑧', `"${r.q}"(${r.why}): ${b}`);
    for (const b of clearBad) fail('⑧', `지우기: ${b}`);

    /* ── ⑨ 그룹 접기 ──────────────────────────────────────────────────────
       접힘은 클래스가 아니라 **안 보이는 것**으로 판정한다. .items.off 의 display 규칙이 사라지면
       클래스는 그대로 붙고 aria-expanded 도 false 로 잘 바뀌는데 화면은 하나도 안 접힌다 —
       클래스를 믿는 검사는 그 상태를 초록으로 통과시킨다. */
    const foldRuns = [];
    const groups0 = (await readList(page)).groups;
    for (const g of groups0) {
      await page.click(`#list .gh[data-g="${g.g}"]`);
      await page.waitForTimeout(60);
      const folded = (await readList(page)).groups.find(x => x.g === g.g) || {};
      await page.click(`#list .gh[data-g="${g.g}"]`);
      await page.waitForTimeout(60);
      const back = (await readList(page)).groups.find(x => x.g === g.g) || {};
      const bad = [];
      if (folded.shown !== 0) bad.push(`접었는데 ${folded.shown}/${g.count}개가 그대로 보인다 (class off=${folded.offClass} · .items display=${folded.display})`);
      if (back.shown !== g.count) bad.push(`다시 펴도 ${back.shown}/${g.count}개만 보인다`);
      foldRuns.push({ g: g.g, label: g.label, count: g.count,
        shownWhenFolded: folded.shown, shownWhenReopened: back.shown,
        offClass: folded.offClass, display: folded.display, bad });
    }
    /* 접은 상태가 화면 이동을 견디는가 — 다른 그룹 화면으로 옮겼다가 돌아와 다시 센다 */
    const keep = { bad: [] };
    if (groups0.length) {
      const target = groups0[0];
      await page.click(`#list .gh[data-g="${target.g}"]`);
      await page.waitForTimeout(60);
      const other = (await readList(page)).visible[0] || screens[screens.length - 1];
      await page.evaluate(h => { location.hash = h; }, other);
      await page.waitForTimeout(80);
      keep.afterNav = ((await readList(page)).groups.find(x => x.g === target.g) || {}).shown;
      if (keep.afterNav !== 0) keep.bad.push(`화면을 옮기니 접힘이 풀렸다 — ${keep.afterNav}/${target.count}개가 다시 보인다`);
      /* 검색은 접힘을 무시하고 전부 펼쳐 보여야 하고(접힌 그룹에 결과가 숨으면 검색이 거짓말이 된다),
         지우고 나면 접힘이 되살아나야 한다 — 목록이 두 번 다시 그려지는 경로다 */
      /* 질의는 **접은 그룹의 이름**에서 뽑는다. 아무 낱말이나 넣으면 그 그룹에 결과가 없어
         '접힘이 결과를 숨기는지'를 물어볼 기회 자체가 사라진다(실제로 '근무'로 넣었더니 그렇게 샜다). */
      const probe = (target.label || '').split(/[\s·(]/).filter(Boolean)[0] || '';
      keep.probe = probe;
      await typeQuery(page, probe);
      const during = (await readList(page)).groups.find(x => x.g === target.g);
      if (!during || !during.count) keep.bad.push(`접힘-검색 상호작용을 확인할 질의를 못 만들었다 (질의 "${probe}")`);
      else if (during.shown !== during.count)
        keep.bad.push(`검색 중에도 접힘이 남아 결과 ${during.count - during.shown}개가 숨는다 — 검색이 거짓말을 한다`);
      keep.duringSearch = during ? `${during.shown}/${during.count}` : '결과 없음';
      await page.click('#qClr');
      await page.waitForTimeout(80);
      keep.afterClear = ((await readList(page)).groups.find(x => x.g === target.g) || {}).shown;
      if (keep.afterClear !== 0) keep.bad.push(`검색을 지우니 접힘이 사라졌다 — ${keep.afterClear}개가 보인다`);
      await page.click(`#list .gh[data-g="${target.g}"]`);   // 원상복구
      await page.waitForTimeout(60);
    }
    const restored = await readList(page);
    if (restored.visible.length !== screens.length)
      keep.bad.push(`검사 후 목록이 원상복구되지 않았다 — ${restored.visible.length}/${screens.length}`);

    checks.fold = { name: '그룹 접기', groups: foldRuns.length, runs: foldRuns, persist: keep };
    checks.fold.ok = foldRuns.length > 0 && foldRuns.every(r => !r.bad.length) && keep.bad.length === 0;
    for (const r of foldRuns) for (const b of r.bad) fail('⑨', `${r.label}(${r.g}): ${b}`);
    for (const b of keep.bad) fail('⑨', b);

    /* ── ⑩ 키보드 ─────────────────────────────────────────────────────────
       핵심은 세 번째 항목이다. ←→ 는 화면을 넘기는 키인데, 검색창에 글자를 치는 동안에도
       그대로 듣게 되면 커서를 옮기려던 사용자가 화면을 잃는다. keydown 의 INPUT 가드 하나가
       그걸 막고 있고, 그 가드는 눈에 보이는 흔적을 남기지 않아 사람이 회귀를 못 알아챈다. */
    const kb = { steps: [], bad: [] };
    const rec = (step, ok, detail) => { kb.steps.push({ step, ok, detail }); if (!ok) kb.bad.push(`${step} — ${detail}`); };

    await page.evaluate(() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); });
    await page.keyboard.press('/');
    await page.waitForTimeout(50);
    let st = await readList(page);
    rec('/ 로 검색 포커스', st.focus === 'q', `포커스=${st.focus}`);
    rec("'/' 가 입력값으로 새지 않음", st.q === '', `입력값="${st.q}"`);

    /* 질의는 결과가 넉넉한 것으로 고른다 — 결과가 둘뿐이면 ↓ 다음의 ↑ 가 '되감기'인지
       '한 바퀴 돌아 반대쪽'인지 구분되지 않아, 방향이 뒤집힌 회귀를 못 잡는다 */
    await page.keyboard.type('온보딩', { delay: 4 });
    await page.waitForTimeout(80);
    st = await readList(page);
    const before = st.cur, visList = st.visible.slice();
    rec('검색창 타이핑이 목록을 좁힌다', visList.length > 0 && visList.length < screens.length,
      `${visList.length}/${screens.length}개`);

    /* 한 번에 하나씩 누르고 **누를 때마다** 확인한다.
       →← 를 몰아 누르고 마지막에 한 번 보면 step(+1) 과 step(-1) 이 서로를 지워
       가드가 통째로 사라진 판도 '변화 없음'으로 읽힌다 — 실제로 그렇게 새서 변이 M9 를 놓쳤다.
       자기를 상쇄하는 탐침은 아무것도 재지 않는다. */
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(60);
    st = await readList(page);
    rec('입력 중 → 가 화면을 넘기지 않는다', st.cur === before, `${before} → ${st.cur}`);
    await page.keyboard.press('ArrowLeft');
    await page.waitForTimeout(60);
    st = await readList(page);
    rec('입력 중 ← 가 화면을 넘기지 않는다', st.cur === before, `${before} → ${st.cur}`);
    rec('입력 중 ←→ 가 포커스·입력값을 건드리지 않는다', st.focus === 'q' && st.q === '온보딩',
      `포커스=${st.focus} 입력값="${st.q}"`);

    /* ↑↓ 의 기댓값은 앱의 VIS 가 아니라 **화면에 실제로 선 항목 순서**에서 계산한다.
       ↓ 를 두 번 내려간 뒤 ↑ 로 한 칸 올라오게 하는 이유는 위 주석과 같다 —
       한 번씩만 눌러 보면 되감기와 한 바퀴 순환이 같은 자리에 도착해 방향을 검증하지 못한다. */
    const nextOf = (arr, cur, d) => { const i = arr.indexOf(cur); return arr[i < 0 ? (d > 0 ? 0 : arr.length - 1) : (i + d + arr.length) % arr.length]; };
    await page.keyboard.press('ArrowDown');
    await page.waitForTimeout(60);
    st = await readList(page);
    const down1 = nextOf(visList, before, 1);
    rec('↓ 가 필터된 목록으로 들어간다', st.cur === down1, `기대 ${down1} 실제 ${st.cur}`);
    await page.keyboard.press('ArrowDown');
    await page.waitForTimeout(60);
    st = await readList(page);
    const down2 = nextOf(visList, down1, 1);
    rec('↓ 가 필터된 목록을 따라 내려간다', st.cur === down2, `기대 ${down2} 실제 ${st.cur}`);
    await page.keyboard.press('ArrowUp');
    await page.waitForTimeout(60);
    st = await readList(page);
    rec('↑ 가 한 칸 거슬러 올라간다', st.cur === down1, `기대 ${down1} 실제 ${st.cur}`);

    await page.keyboard.press('Enter');
    await page.waitForTimeout(60);
    st = await readList(page);
    rec('Enter 가 선택을 확정한다', visList.includes(st.cur), `현재 ${st.cur}`);
    rec('Enter 뒤 포커스가 검색창을 떠난다', st.focus !== 'q', `포커스=${st.focus}`);

    await page.click('#q');
    await page.keyboard.press('Escape');
    await page.waitForTimeout(80);
    st = await readList(page);
    rec('Esc 가 검색을 비운다', st.q === '' && st.visible.length === screens.length,
      `입력값="${st.q}" 표시 ${st.visible.length}/${screens.length}`);
    rec('Esc 뒤 포커스가 검색창을 떠난다', st.focus !== 'q', `포커스=${st.focus}`);

    /* 검색창 밖에서는 ←→ 가 제 일을 해야 한다 — 가드가 과하게 걸려 아예 안 듣는 것도 결함이다 */
    await page.evaluate(() => { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); });
    const cur0 = (await readList(page)).cur;
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(60);
    const cur1 = (await readList(page)).cur;
    rec('검색창 밖 → 는 다음 화면으로 간다', cur1 === screens[(screens.indexOf(cur0) + 1) % screens.length],
      `${cur0} → ${cur1}`);
    await page.keyboard.press('ArrowLeft');
    await page.waitForTimeout(60);
    const cur2 = (await readList(page)).cur;
    rec('검색창 밖 ← 는 되돌아온다', cur2 === cur0, `${cur1} → ${cur2}`);

    checks.keyboard = { name: '키보드', steps: kb.steps, passed: kb.steps.filter(s => s.ok).length };
    checks.keyboard.ok = kb.bad.length === 0 && kb.steps.length > 0;
    for (const b of kb.bad) fail('⑩', b);

    /* ── ⑦ 콘솔 위생 ─────────────────────────────────────────────────────── */
    checks.console = { name: '콘솔 위생', consoleErrors: consoleErrors.length, pageErrors: pageErrors.length,
      external: external.length, samples: { console: consoleErrors.slice(0, 3), page: pageErrors.slice(0, 3), external: external.slice(0, 3) } };
    checks.console.ok = !consoleErrors.length && !pageErrors.length && !external.length;
    if (consoleErrors.length) fail('⑦', `콘솔 에러 ${consoleErrors.length}건: ${consoleErrors[0]}`);
    if (pageErrors.length) fail('⑦', `페이지 예외 ${pageErrors.length}건: ${pageErrors[0]}`);
    if (external.length) fail('⑦', `외부 네트워크 요청 ${external.length}건: ${external.slice(0, 3).join(' ')}`);

    /* ── ⑪⑫ 기기 화면 — 셸 뷰포트와 무관하므로 첫 뷰포트에서 한 번만 잰다 ───── */
    if (W === VIEWPORTS[0]) {
      const dm = await measureDeviceScreens(browser, PAGE_URL);
      checks.contrast = { name: '대비비(실픽셀)', thresholds: CONTRAST,
        samples: dm.textSamples, skipped: dm.skipTally, violations: dm.contrast.length,
        worst: dm.contrast.slice().sort((a, b) => a.got - b.got).slice(0, 12) };
      checks.contrast.ok = dm.contrast.length === 0;
      /* 같은 요소가 화면마다 되풀이되므로, 사람이 고칠 단위(태그+색쌍)로 묶어 보고한다 */
      const byKind = new Map();
      for (const v of dm.contrast) {
        const k = `${v.tag}|${v.fg.join(',')}|${v.bg.join(',')}`;
        if (!byKind.has(k)) byKind.set(k, { ...v, n: 0 });
        byKind.get(k).n++;
      }
      checks.contrast.groups = [...byKind.values()].sort((a, b) => a.got - b.got);
      for (const v of checks.contrast.groups.slice(0, 10))
        fail('⑪', `${v.tag} ${v.got}:1 < ${v.need}:1 (글자 rgb(${v.fg}) / 바탕 rgb(${v.bg}) · ${v.fontPx}px${v.bold ? ' 굵게' : ''}) ×${v.n}건 예)"${v.text}"`);

      const byClip = new Map();
      for (const c of dm.clip) {
        const k = `${c.kind}|${c.el || c.a + '↔' + c.b}`;
        if (!byClip.has(k)) byClip.set(k, { ...c, n: 0, devs: new Set(), screens: new Set() });
        const e = byClip.get(k); e.n++; e.devs.add(c.dev); e.screens.add(c.screen);
      }
      checks.clip = { name: '프리셋 잘림·겹침', screens: dm.screens, devices: dm.devices, boxes: dm.boxes,
        total: dm.clip.length,
        groups: [...byClip.values()].map(g => ({ ...g, devs: [...g.devs], screens: [...g.screens].slice(0, 6) }))
          .sort((a, b) => b.n - a.n) };
      checks.clip.ok = dm.clip.length === 0;
      for (const g of checks.clip.groups.slice(0, 10))
        fail('⑫', `${g.kind} ${g.el || g.a + ' ↔ ' + g.b} ${g.by}px ×${g.n}건`
          + ` · 기기 [${g.devs.join(' ')}] · 화면 [${g.screens.join(' ')}]${g.text ? ` 예)"${g.text}"` : ''}`);
    }

    await ctx.close();

    /* ── 뷰포트 요약 출력 ─────────────────────────────────────────────────── */
    const mark = k => (checks[k] && checks[k].ok ? '✓' : '✗');
    const c = checks;
    const nFail = Object.values(c).filter(x => !x.ok).length;
    totalFail += nFail;

    console.log(`\n━━ ${W}×${VH} ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
    console.log(` ① 헤더 1행       ${mark('header')}  높이 ${c.header.headerHeight}px · ${c.header.rowCount}행`
      + ` · 자식 ${c.header.children ? c.header.children.length : 0}개(조작 ${c.header.children ? c.header.children.filter(k => k.interactive).length : 0})`);
    const wp = c.overflow.worst;
    console.log(` ② 패널 가로 넘침 ${mark('overflow')}  `
      + ['#list', '#center', '#notes'].map(s => `${s} ${wp[s] ? wp[s].over : '?'}px`).join(' · ')
      + `  (프리셋 ${c.overflow.runs.length}종 중 최악)`);
    console.log(` ③ 목록 기하      ${mark('list')}  항목 ${c.list.entries || 0}개 · 중앙값 ${c.list.medianHeight || 0}px`
      + ` · 줄수 ${JSON.stringify(c.list.lineHistogram || {})}`
      + ` · 가로이탈 ${(c.list.clipped || []).length} · 겹침 ${(c.list.overlap || []).length}`
      + ` · 줄바꿈 ${(c.list.wrapped || []).length} · 높이이상 ${(c.list.tall || []).length}`
      + (c.list.boldWrapped ? ` · 선택시줄바꿈 ${c.list.boldWrapped.length}` : ''));
    console.log(` ④ 목록 완전성    ${mark('completeness')}  항목 ${c.completeness.entries}/${c.completeness.screens} · 클릭 도달 ${c.completeness.clickable}`);
    console.log(` ⑤ 센터 프레임    ${mark('frame')}  프리셋 ${c.frame.presets}종 · 최소 여유 ${c.frame.minSlack}px`);
    console.log(` ⑥ 우측 노트      ${mark('notes')}  ${c.notes.screens}화면 · 섹션누락 ${c.notes.missing.length}화면 · 가로넘침 ${c.notes.overflow.length}화면`
      + (c.notes.worst ? ` (최대 ${c.notes.worst.over}px @${c.notes.worst.id})` : ''));
    console.log(` ⑦ 콘솔 위생      ${mark('console')}  error ${c.console.consoleErrors} · pageerror ${c.console.pageErrors} · 외부요청 ${c.console.external}`);
    console.log(` ⑧ 좌측 검색      ${mark('search')}  `
      + c.search.queries.map(r => `${r.q}→${r.visible}${r.expected === r.visible ? '' : `(기대 ${r.expected})`}`).join(' · ')
      + ` · 지운 뒤 ${c.search.clear.visible.length}`);
    console.log(` ⑨ 그룹 접기      ${mark('fold')}  ${c.fold.groups}그룹 · `
      + c.fold.runs.map(r => `${r.g} ${r.count}→${r.shownWhenFolded}→${r.shownWhenReopened}`).join(' · ')
      + ` · 이동 후 ${c.fold.persist.afterNav} · 검색 중 ${c.fold.persist.duringSearch} · 지운 뒤 ${c.fold.persist.afterClear}`);
    console.log(` ⑩ 키보드         ${mark('keyboard')}  ${c.keyboard.passed}/${c.keyboard.steps.length}단계`);
    if (c.contrast) console.log(` ⑪ 대비비(실픽셀) ${mark('contrast')}  표본 ${c.contrast.samples}개 · 위반 ${c.contrast.violations}건`
      + ` (유형 ${c.contrast.groups.length}종${c.contrast.groups.length ? ` · 최악 ${c.contrast.groups[0].got}:1` : ''})`);
    if (c.clip) console.log(` ⑫ 잘림·겹침      ${mark('clip')}  ${c.clip.screens}화면 × ${c.clip.devices}기기 · 상자 ${c.clip.boxes}개 · 위반 ${c.clip.total}건 (유형 ${c.clip.groups.length}종)`);
    if (fails.length) {
      console.log(`\n  실패 ${fails.length}건`);
      for (const f of fails) console.log('   ✗ ' + f);
    }

    report.push({ viewport: `${W}×${VH}`, width: W, height: VH, ok: nFail === 0, failedChecks: nFail, fails, checks });
  }

  await browser.close();

  const after = stamp(FILE);
  const moved = after.sha256 !== before.sha256;

  const CHECKS = report.length ? Object.keys(report[0].checks).length : 0;
  fs.mkdirSync(path.dirname(OUTFILE), { recursive: true });
  const outFile = OUTFILE;
  fs.writeFileSync(outFile, JSON.stringify({
    generated: new Date().toISOString(),
    file: FILE, target: { before, after, changedDuringRun: moved },
    viewports: VIEWPORTS, height: VH,
    thresholds: { ROW_TOL, WRAP_RATIO, EPS, NOTE_SECTIONS },
    results: report,
    summary: { viewports: report.length, failedViewports: report.filter(r => !r.ok).length, failedChecks: totalFail },
  }, null, 2), 'utf8');

  if (moved) console.log(`\n! 측정 도중 대상 파일이 바뀌었다 (sha256 ${before.sha256} → ${after.sha256}) — 아래 숫자는 두 판이 섞인 값이다`);
  console.log(`\n리포트: ${path.relative(ROOT, outFile)}`);
  console.log(`━━ 결과: 뷰포트 ${report.length}종 × 검사 ${CHECKS}종 = ${report.length * CHECKS}건 중 ${totalFail}건 실패`);
  if (totalFail) { console.log(`✗ ${totalFail}건`); process.exit(1); }
  console.log('✓ ALL OK');
})();
