/* 마이파이소 데모 웹앱 — 캐릭터 렌더 검수 (실브라우저)
 *
 * e2e.js 는 '그려지는가'를 재고, 여기서는 '무엇이 그려졌는가'를 본다.
 * 전 화면을 순회하며 실제로 화면에 나타난 마스코트(스프라이트 <use> + 3D 히어로 <img>)를
 * 종류별로 한 번씩 잘라내 컨택트시트로 붙인다. 헤드셋이 남았는지, 안경이 붙었는지는
 * 코드가 아니라 이 시트를 눈으로 봐야 판정된다.
 *
 * 다만 눈으로만 잡히던 안경 결함(구멍이 굶은 것 · 눈 획이 림에 붙은 것 · 렌즈가 검게 메워진 것)은
 * 실제 표시 크기에서 재는 게이트로 세워 두었다 — gateLenses() 참조. 이쪽은 실패 시 exit 1 이다.
 *
 * 게이트가 '실제 표시 크기'라고 말하려면 세 가지가 동시에 참이어야 한다.
 *   1. 프레임이 축소되지 않아야 한다. 두 데모 다 기기 프레임을 창에 맞춰 축소하는데,
 *      getBoundingClientRect() 는 그 축소가 이미 먹은 값이라 창 크기가 측정값을 좌우한다.
 *      그래서 모든 프리셋이 배율 1 로 서는 뷰포트를 잡고, 정말 1 인지 확인한 뒤에만 잰다(fitViewport).
 *   2. 프리셋을 다 돌아야 한다. 한 프리셋만 보면 세로가 짧은 기기에서만 사는 크기 분기를 못 본다.
 *   3. 화면에 안 나온 에셋도 재야 한다. 선언 최소 크기(ASSET_MIN)에서 전 종류를 한 번 더 잰다.
 *
 *   NODE_PATH=<playwright> node e2e-캐릭터.js
 *
 * 산출: e2e-결과/캐릭터-<대상>.png  ·  e2e-결과/캐릭터-리포트.json
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const OUT = path.join(ROOT, 'e2e-결과');
const TARGETS = ['웹버전', '앱버전'];

/* ── 렌즈 판독 게이트 임계값 ───────────────────────────────────────────────
 * 안경을 얹은 뒤 사람이 스크린샷을 째려봐야만 잡히던 결함들을 숫자로 세운 것이다.
 *
 *  · 기아(starvation) — 렌즈 구멍이 너무 작아 안에 무엇을 그리든 회색 죽이 된다.
 *    멀쩡한 렌즈는 내부 면적이 127px² 쯤 나왔고, 죽으로 뭉갠 것이 27px² 였다.
 *    그 사이를 넉넉히 가르는 자리로 60 을 잡았다.
 *
 *  · 융합(fusion) — 눈 획이 림에 너무 붙어, 표시 크기에서 두 선이 한 덩이로 뭉쳐 눈이 소용돌이로 읽힌다.
 *    림 안쪽 82% 둘레는 원래 크림 바탕이라 잉크가 거의 지나가지 않는다.
 *    획이 림에 붙으면 그 둘레를 가로지르므로 잉크 비율이 급등한다. 25% 를 넘으면 붙은 것으로 본다.
 *
 *  · 덩어리(clump) — 렌즈 안이 통째로 검게 메워져 안경이 검은 덩이로 보인다.
 *    J 계열의 인수 조건("24px 래스터에서 안경이 검은 덩어리로 뭉치지 않는다")이 바로 이것이라,
 *    구멍 크기를 못 따지는 계열에도 이 잣대는 걸린다.
 *    잣대가 둘인 것은 편의가 아니다 — 렌즈가 크면 내부잉크가, 작으면 링잉크가 잡는다.
 *    어느 쪽이 언제 못 쓰게 되는지는 아래 MAX_INTERIOR_INK · MAX_RING_INK_TINY 주석에 실측으로 적어 둔다.
 */
const GATE = {
  MIN_INTERIOR_PX: 60,     // 렌즈 내부 면적 하한 (device px², dsf=1)
  MAX_RING_INK: 0.25,      // 림 안쪽 둘레에 잉크가 차지해도 되는 최대 비율

  /* 렌즈 내부가 잉크로 메워져도 되는 최대 비율. **계열이 아니라 렌즈 크기로 가른다** —
     상한이 갈리는 이유 자체가 크기 효과이기 때문이다. 계열로 가르면 렌즈가 큰 브랜드 에셋(H3)이
     작은 쪽 잣대를 받아, 나중에 H3 에 정상적으로 눈을 그려 넣는 것만으로 오경보가 난다.

     ── 이 지표가 작은 렌즈에서 무엇을 재고 있는지 (J1 · 앱버전 스프라이트 · dsf=1 · 나쁜 쪽 렌즈) ──
     이전 판 주석은 "J 렌즈를 새까맣게 칠해도 포화값 0.382" 를 근거로 들었다. 그 값은 재현되지 않는다.
     렌즈를 잉크로 메운 변형을 24px 에서 재면
        크림 원반 두 짝 잉크 0.673 · 림을 속 채운 원으로 0.837 · 둘 다 0.914
     이고, 같은 변형을 22~32px 로 옮기면 0.601 → 0.715 → 0.914 → 0.942 → 0.601 로 오르내린다.
     1px 커졌다고 값이 내려가니 포화 곡선이라고 부를 수 있는 모양이 아니다.
     결정타는 한쪽만 메운 경우다. 24px 에서 왼쪽 렌즈만 메우면 0.086, 오른쪽 렌즈만 메우면 0.673 이다.
     도형도 색도 같고 다른 것은 서브픽셀 위상뿐이다(배율 0.375 에서 중심이 17.625px 대 19.95px,
     0.325px 차이). 같은 결함이 7.8배로 갈린다.

     원인은 포화가 아니라 표본이다. 24px J 의 렌즈 내부는 타원 안 픽셀을 전수조사하면 1~2개다.
     거기에 동심원 361 표본을 뿌리므로, 이 숫자가 답하는 것은 '잉크가 얼마나 찼나'가 아니라
     '그 한두 픽셀이 어느 쪽으로 반올림됐나'다. 결론은 하나다 —
     **내부 5px² 아래에서 이 지표는 위아래 양쪽으로 믿을 수 없다.**
     small 상한 0.25 를 남겨 두는 것은 그것이 포화 천장이라서가 아니라, 대부분의 위상에서
     메워진 렌즈가 그 위로 올라오기 때문이다. 0.086 사례가 보여주듯 이것만으로는 샌다.
     그 구멍은 아래 MAX_RING_INK_TINY 가 막는다.
     large(0.6)는 근거가 다르다 — 렌즈가 커지면 표본이 픽셀 수를 따라잡아 지표가 제 구실을 한다.
     건전한 D*·I* 는 이 게이트 실측에서 0.4 를 넘은 적이 없고, 같은 렌즈를 메우면 0.85 위로 올라간다. */
  INTERIOR_INK_SIZE_CUT: 50,                            // px² — 이 아래를 '작은 렌즈'로 본다
  MAX_INTERIOR_INK: { small: 0.25, large: 0.6 },

  /* 내부잉크가 못 쓰게 되는 구간에서 '메워졌다'를 실제로 잡아내는 잣대.
     실측 (J1 · 내부 5px² 아래에 해당하는 24~33px 구간 · 나쁜 쪽 렌즈):
        출고본            0.000 ~ 0.022  (천장은 32px)
        한쪽 렌즈만 메움  0.156 ~ 0.428
        두 짝 다 메움     0.344 이상
     0.15 는 출고본 천장의 약 7배 위, 두 짝 메움 바닥의 절반 아래에 선다.

     **크기 무관하게 걸면 안 된다.** 같은 출고본 J 가 40~72px 에서는 0.150~0.250 을 낸다.
     결함이 아니라, 렌즈가 조금 커지면 0.82 표본 둘레가 림 자신의 안티에일리어싱 자락에 닿기 때문이다.
     이 상한을 전 구간에 걸면 멀쩡한 J1~J6 과 H4 가 그 자리에서 붉게 뜬다. 그래서 내부 5px² 아래에만 건다. */
  TINY_INTERIOR_PX: 5,
  MAX_RING_INK_TINY: 0.15,

  RING_R: 0.82,            // 융합 표본 둘레를 내부 반지름의 몇 배 자리에 둘지
  RING_STEPS: 180,
  /* 내부 표본은 동심원 여러 겹으로 훑는다. 0.8 에서 멈추는 이유는 그 바깥이 림 자신의
     안티에일리어싱 자락이라, 더 밀면 멀쩡한 렌즈도 잉크가 있는 것으로 읽히기 때문이다. */
  INTERIOR_RS: [0.2, 0.4, 0.6, 0.8],
  INK_LUMA: 47.5,          // 잉크색 #3D2B24 의 휘도 (0.299R+0.587G+0.114B)
  INK_TOL: 30,
};

/* 렌즈 구멍 크기(MIN_INTERIOR_PX)를 따질 대상인지 가른다.
 * 면제는 '스위트를 초록으로 만들기 위해서'가 아니라, 에셋이 애초에 무엇을 약속했느냐가 다르기 때문이다.
 *   D*·I* — 표정 전달 에셋. 렌즈는 표정을 보여주려고 있는 구멍이라, 굶으면 약속을 못 지킨다.
 *   H*    — 로고 마크. J* — 서비스 아이콘 배지 (build-assets.js ASSETS 의 use·min 필드 참조: H 는
 *           '브랜드 심볼/배지/락업/앱 아이콘', J 는 min 24 의 '서비스 아이콘').
 *           브랜드 토큰이라 읽히는 눈을 약속한 적이 없다. 여기에 구멍 하한을 걸면 오경보다.
 * 대신 이 계열도 융합·덩어리 잣대는 그대로 받는다 — 뭉개지는 것은 크기와 무관한 결함이다. */
const EXPRESSIVE = /^[DI]\d/;

/* 두 데모의 셸은 프레임을 각자 다른 방식으로 축소한다. 게이트가 알아야 할 것은 세 가지뿐이라
   그만큼만 적어 둔다 — 프리셋 목록 · 프리셋 전환 방법 · 배율을 실제로 문 요소.
   fw·fh 는 프레임의 바깥 크기(패딩 포함)다. 셸이 배율을 낼 때 쓰는 분모가 그것이라 그대로 옮긴다.
   slack 은 셸이 스테이지 안쪽에서 미리 떼어 두는 여백이다(앱 34 · 웹 44). */
const SHELLS = {
  '앱버전': {
    presets: `DEVICES.map(function(d){var p=d.tablet?16:12;
                return {id:d.id,name:d.n,w:d.w,h:d.h,fw:d.w+p*2,fh:d.h+p*2};})`,
    stage: '#center', slack: 34,
    pick: id => `#devSeg button[data-d="${id}"]`,
    framed: '#frameWrap .device',
  },
  '웹버전': {
    presets: `PRESETS.map(function(p){return {id:p.id,name:p.name,w:p.w,h:p.h,fw:p.w,fh:p.h};})`,
    stage: '#dstage', slack: 44,
    pick: id => `.pset[data-pset="${id}"]`,
    framed: '#stage .frame',
  },
};

/* 배포되는 인라인 스프라이트에서 심볼 하나를 통째로 떼어 낸다.
   원본 SVG 파일이 아니라 index.html 을 읽는 이유는, 실제로 사용자 화면에 나가는 것이 이쪽이기 때문이다.
   빌드가 중간에 무엇을 했든 여기 들어 있는 마크업이 진실이다. */
function pullSymbol(html, kind) {
  const m = html.match(new RegExp(`<symbol\\s+id="ast-${kind}"([^>]*)>([\\s\\S]*?)<\\/symbol>`));
  if (!m) return null;
  const vb = (m[1].match(/viewBox="([^"]+)"/) || [])[1];
  return vb ? { viewBox: vb, inner: m[2] } : null;
}

/* 선언된 최소 크기를 주입된 ASSET_MIN 블록에서 그대로 읽는다.
   label 에 한글·괄호·중점이 섞여 있어 통째로 JSON 취급하면 깨지므로 min 만 집어낸다. */
function pullAssetMin(html) {
  const blk = html.match(/const ASSET_MIN=\{([\s\S]*?)\};/);
  if (!blk) return null;
  const out = {};
  for (const m of blk[1].matchAll(/([A-Z]\d+):\{min:(\d+)/g)) out[m[1]] = +m[2];
  return Object.keys(out).length ? out : null;
}

/* ast(id,size) 는 viewBox 가 정사각이 아니어도 정사각으로 그린다. 폭 기준 비례로 그리는 것은
   astLockup() 하나뿐이고 그 함수는 H3 만 상대한다 — 선언 최소 크기 재현도 그 규칙을 그대로 따른다. */
const atMinBox = (kind, min, viewBox) => {
  if (kind !== 'H3') return { w: min, h: min };
  const vb = viewBox.split(/\s+/).map(Number);
  return { w: min, h: Math.round(min * vb[3] / vb[2]) };
};

/* 모든 프리셋이 배율 1 로 설 만큼 뷰포트를 키운다.
   계산으로 한 번에 맞히지 않고 재서 키우는 이유는, 셸 크롬이 뷰포트 폭에 따라 줄바꿈까지 해서
   상단바 높이가 뷰포트의 함수이기 때문이다. 재고 키우면 그 되먹임이 저절로 풀린다. */
async function fitViewport(page, sh, vp) {
  const presets = await page.evaluate(sh.presets);
  const needW = Math.max(...presets.map(p => p.fw)) + sh.slack;
  const needH = Math.max(...presets.map(p => p.fh)) + sh.slack;
  for (let i = 0; i < 8; i++) {
    const box = await page.evaluate(s => {
      const el = document.querySelector(s);
      return el ? { w: el.clientWidth, h: el.clientHeight } : null;
    }, sh.stage);
    if (!box) throw new Error(`셸 스테이지 ${sh.stage} 를 찾지 못했다 — 데모 구조가 바뀌었다`);
    const dw = needW - box.w, dh = needH - box.h;
    if (dw <= 0 && dh <= 0) break;
    vp = { width: vp.width + Math.max(0, dw), height: vp.height + Math.max(0, dh) };
    await page.setViewportSize(vp);
    await page.waitForTimeout(80);
  }
  return { vp, presets };
}

/* 프리셋을 하나씩 눌러 보며 프레임에 실제로 걸린 배율을 읽는다.
   행렬식의 제곱근이라 셸이 나중에 다른 변환을 섞어도 면적 기준 배율이 나온다. */
async function frameScales(page, sh, presets) {
  const out = [];
  for (const p of presets) {
    await page.click(sh.pick(p.id));
    await page.waitForTimeout(80);
    const scale = await page.evaluate(s => {
      const el = document.querySelector(s);
      if (!el) return null;
      const t = getComputedStyle(el).transform;
      if (t === 'none') return 1;
      const m = new DOMMatrixReadOnly(t);
      return Math.sqrt(Math.abs(m.a * m.d - m.b * m.c));
    }, sh.framed);
    out.push({ ...p, scale: scale === null ? null : +scale.toFixed(4) });
  }
  return out;
}

/* 렌즈 한 종류를 주어진 크기로 다시 그려 재는 최소 단위.
   반환: { rims, interiorPx, ringInk, interiorInk } — 세 값 모두 그 종류의 림 중 나쁜 쪽이다.
   림을 하나도 못 찾으면 null 을 돌려준다. 부르는 쪽이 그것을 실패로 다뤄야 한다. */
async function measureLens(page, sym, w, h) {
  /* 잘린 그림을 재면 링 표본이 캔버스 밖으로 나간다 — 뷰포트를 스프라이트보다 항상 크게 잡는다 */
  await page.setViewportSize({ width: Math.max(60, w + 16), height: Math.max(60, h + 16) });
  await page.setContent(`<!doctype html><meta charset="utf-8">
    <style>html,body{margin:0;background:#fff}</style>
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="${sym.viewBox}" width="${w}" height="${h}">${sym.inner}</svg>`);

  const rims = await page.evaluate(() => [...document.querySelectorAll('.glasses-rim')].map(el => {
    const r = el.getBoundingClientRect();
    const m = el.getScreenCTM();
    /* D5 머리 그룹의 scale(0.58) 처럼 중첩된 transform 까지 실제로 먹은 배율.
       행렬식의 제곱근이라 회전이나 비균등 스케일이 섞여도 면적 기준 배율이 나온다.
       획 두께는 속성값이 아니라 이 배율을 곱한 화면 두께로 봐야 의미가 있다. */
    const k = Math.sqrt(Math.abs(m.a * m.d - m.b * m.c));
    return { x: r.x, y: r.y, w: r.width, h: r.height, sw: parseFloat(getComputedStyle(el).strokeWidth) * k };
  }));
  if (!rims.length) return null;

  /* 잉크는 계산이 아니라 실제로 찍힌 픽셀에서 읽는다 — 안티에일리어싱과 겹침이 반영된 결과가 필요하다.
     찍은 PNG 를 그대로 페이지 안 캔버스로 되돌려 디코딩한다(외부 이미지 라이브러리를 두지 않는다는 관례 유지). */
  const b64 = (await page.screenshot()).toString('base64');
  const inks = await page.evaluate(async ({ b64, rims, G }) => {
    const img = new Image();
    img.src = 'data:image/png;base64,' + b64;
    await img.decode();
    const cv = document.createElement('canvas');
    cv.width = img.width; cv.height = img.height;
    const g = cv.getContext('2d');
    g.drawImage(img, 0, 0);
    const px = g.getImageData(0, 0, cv.width, cv.height).data;

    return rims.map(r => {
      const cx = r.x + r.w / 2, cy = r.y + r.h / 2;
      const ix = (r.w - r.sw) / 2, iy = (r.h - r.sw) / 2;   // 획 안쪽 반지름
      const isInk = (x, y) => {
        if (x < 0 || y < 0 || x >= cv.width || y >= cv.height) return null;
        const o = (y * cv.width + x) * 4;
        return Math.abs(0.299 * px[o] + 0.587 * px[o + 1] + 0.114 * px[o + 2] - G.INK_LUMA) <= G.INK_TOL;
      };
      /* 타원 둘레 한 겹을 훑어 잉크 비율을 낸다 */
      const sweep = (f, steps) => {
        let hit = 0, n = 0;
        for (let i = 0; i < steps; i++) {
          const t = i / steps * Math.PI * 2;
          const v = isInk(Math.round(cx + ix * f * Math.cos(t)), Math.round(cy + iy * f * Math.sin(t)));
          if (v === null) continue;
          n++; if (v) hit++;
        }
        return { hit, n };
      };

      const ring = sweep(G.RING_R, G.RING_STEPS);
      /* 내부는 동심원 여러 겹으로 메워 훑는다. 겹마다 표본 수를 반지름에 비례시켜야
         바깥 겹이 과대대표되지 않고 면적 기준 비율에 가까워진다. */
      let ihit = 0, in_ = 0;
      const c = isInk(Math.round(cx), Math.round(cy));
      if (c !== null) { in_++; if (c) ihit++; }
      for (const f of G.INTERIOR_RS) {
        const s = sweep(f, Math.max(8, Math.round(G.RING_STEPS * f)));
        ihit += s.hit; in_ += s.n;
      }
      /* 표본이 실제로 몇 개의 픽셀 위에 앉아 있는지 — 이 값이 한 자리면 위 두 비율은 위상 잡음이다 */
      let cells = 0;
      for (let y = Math.floor(cy - iy); y <= Math.ceil(cy + iy); y++)
        for (let x = Math.floor(cx - ix); x <= Math.ceil(cx + ix); x++) {
          const dx = (x - cx) / ix, dy = (y - cy) / iy;
          if (dx * dx + dy * dy <= 1 && isInk(x, y) !== null) cells++;
        }
      return { ring: ring.n ? ring.hit / ring.n : 0, interior: in_ ? ihit / in_ : 0, cells };
    });
  }, { b64, rims, G: GATE });

  /* 림 두 개 중 나쁜 쪽만 남긴다 — 한쪽 눈만 뭉개져도 얼굴은 망가진다 */
  let interior = Infinity, ring = 0, blob = 0, cells = Infinity;
  rims.forEach((r, i) => {
    interior = Math.min(interior, Math.PI / 4 * (r.w - r.sw) * (r.h - r.sw));
    ring = Math.max(ring, inks[i].ring);
    blob = Math.max(blob, inks[i].interior);
    cells = Math.min(cells, inks[i].cells);
  });
  return { rims: rims.length, interiorPx: +interior.toFixed(1),
    ringInk: +ring.toFixed(3), interiorInk: +blob.toFixed(3), cells };
}

/* 내부 면적이 하한을 넘으려면 몇 px 이어야 하는지.
   면적은 표시 크기의 제곱에 정확히 비례하니 예측으로 근처까지 한 번에 가고,
   마지막 1px 은 실제로 재서 확정한다 — 계산해서 나온 수를 잰 수인 양 적지 않는다. */
async function clearingSize(page, sym, kind, box, interiorPx) {
  if (!interiorPx) return null;
  const asp = box.h / box.w;
  const at = async n => {
    const m = await measureLens(page, sym, n, Math.max(1, Math.round(n * asp)));
    return m ? m.interiorPx : 0;
  };
  let s = Math.max(1, Math.round(box.w * Math.sqrt(GATE.MIN_INTERIOR_PX / interiorPx)));
  for (let i = 0; i < 6 && s > 1 && (await at(s - 1)) >= GATE.MIN_INTERIOR_PX; i++) s--;
  for (let i = 0; i < 6 && (await at(s)) < GATE.MIN_INTERIOR_PX; i++) s++;
  return s;
}

/* 측정 주문서를 받아 하나씩 재는 게이트. **실제 표시 크기 · deviceScaleFactor 1** 로 다시 그린다.
   3배로 찍은 시트는 "24px 에서 읽히는가"에 답하지 못한다. 그래서 여기서만은 배율을 걸지 않는다.
   잴 수 없는 주문(심볼이 없거나 림이 없거나)은 error 를 달아 돌려준다 — 건너뛰면 통과로 보이기 때문이다. */
async function gateLenses(browser, html, jobs) {
  const ctx = await browser.newContext({ viewport: { width: 320, height: 320 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const out = [];

  for (const j of jobs) {
    const sym = pullSymbol(html, j.kind);
    if (!sym) { out.push({ ...j, error: '배포 스프라이트에 심볼이 없다' }); continue; }
    const m = await measureLens(page, sym, j.w, j.h);
    if (!m) { out.push({ ...j, error: '.glasses-rim 을 하나도 찾지 못했다' }); continue; }
    const r = { ...j, size: `${j.w}×${j.h}px`, gated: EXPRESSIVE.test(j.kind), ...m };
    if (j.at === 'min') r.clearsAt = await clearingSize(page, sym, j.kind, j, m.interiorPx);
    out.push(r);
  }

  await ctx.close();
  return out;
}

/* 잰 결과 한 건을 게이트에 통과시킨다. 실패 사유 문자열 배열을 돌려준다. */
function judge(key, r) {
  const where = r.at === 'min' ? `선언 최소 ${r.min}px` : `${r.presetName}·${r.screen}`;
  const at = `${key} ${r.kind} @${r.size} (${where})`;
  if (r.error) return [`${at} — ${r.error} · 잴 수 없는 심볼은 통과가 아니라 실패다`];

  const f = [];
  /* 구멍 하한은 표정 전달 에셋에만 — 왜 면제하는지는 EXPRESSIVE 주석 참조 */
  if (r.gated && r.interiorPx < GATE.MIN_INTERIOR_PX)
    f.push(`${at} — 렌즈 내부 ${r.interiorPx}px² < ${GATE.MIN_INTERIOR_PX} · 구멍이 굶어 표정이 뭉갠다`);

  /* 링잉크의 뜻은 렌즈 크기에 따라 갈린다. 큰 렌즈에서는 '눈 획이 림에 붙었나',
     작은 렌즈에서는 '렌즈가 통째로 메워졌나' — 후자는 내부잉크가 못 잡는 몫이다. */
  if (r.interiorPx < GATE.TINY_INTERIOR_PX) {
    if (r.ringInk > GATE.MAX_RING_INK_TINY)
      f.push(`${at} — 림 안쪽 잉크 ${(r.ringInk * 100).toFixed(0)}% > ${GATE.MAX_RING_INK_TINY * 100}%`
        + ` · 렌즈가 잉크로 메워졌다 (내부 ${r.interiorPx}px² · 실픽셀 ${r.cells}개라 내부잉크로는 못 잡는다)`);
  } else if (r.ringInk > GATE.MAX_RING_INK) {
    f.push(`${at} — 림 안쪽 잉크 ${(r.ringInk * 100).toFixed(0)}% > ${GATE.MAX_RING_INK * 100}% · 눈 획이 림에 붙어 융합됐다`);
  }

  const blobMax = GATE.MAX_INTERIOR_INK[r.interiorPx < GATE.INTERIOR_INK_SIZE_CUT ? 'small' : 'large'];
  if (r.interiorInk > blobMax)
    f.push(`${at} — 렌즈 내부 잉크 ${(r.interiorInk * 100).toFixed(0)}% > ${blobMax * 100}% · 안경이 검은 덩어리로 뭉쳤다`);
  return f;
}

(async () => {
  let chromium;
  for (const m of ['playwright', 'playwright-core']) { try { ({ chromium } = require(m)); break; } catch {} }
  if (!chromium) { console.error('playwright 를 찾지 못했다. NODE_PATH 로 위치를 넘길 것.'); process.exit(2); }

  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const report = [];
  let failed = 0;
  const gateFails = [];

  /* 두 배율로 두 번 돈다.
   *  3x — 형태 확인용. 안경 모양이 의도대로 그려졌는지 본다.
   *  1x — **판독 확인용.** 3배로 찍은 그림은 "24px 에서 읽히는가"에 답하지 못한다
   *       (3배로 키우면 당연히 읽힌다). 실제 픽셀을 nearest-neighbour 로 키워 보여준다.
   * 실제로 1차 J 안경이 24px 에서 검은 띠로 뭉쳤는데 3x 시트에서는 멀쩡해 보였다. */
  const PASSES = [
    { dsf: 3, suffix: '', zoom: 1, note: '형태 확인 (3x 캡처)' },
    { dsf: 1, suffix: '-1x', zoom: 4, note: '판독 확인 (실제 픽셀 · nearest-neighbour 4배)' },
  ];

  for (const key of TARGETS) for (const P of PASSES) {
    const sh = SHELLS[key];
    const file = path.join(ROOT, key, 'index.html');
    let vp = { width: 1600, height: 1000 };
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: P.dsf });
    const page = await ctx.newPage();
    await page.goto('file:///' + file.replace(/\\/g, '/'), { waitUntil: 'load' });
    await page.waitForTimeout(400);

    let presets;
    ({ vp, presets } = await fitViewport(page, sh, vp));
    const scales = await frameScales(page, sh, presets);
    const shrunk = scales.filter(s => s.scale !== 1);
    if (shrunk.length) {
      /* 축소된 채로 잰 값은 없는 값보다 나쁘다 — 실제 크기라고 적힌 숫자가 실제 크기가 아니게 된다 */
      console.error(`\n━━ ${key}: 프레임이 배율 1 로 서지 않는다 (뷰포트 ${vp.width}×${vp.height}) — 측정을 중단한다`);
      for (const s of shrunk)
        console.error(`   ✗ ${s.name}(${s.id}) ${s.w}×${s.h} — scale=${s.scale === null ? '요소를 찾지 못함' : s.scale}`);
      await browser.close();
      process.exit(1);
    }

    const screens = await page.evaluate(() => (typeof SCREENS !== 'undefined' ? SCREENS.map(s => s.id) : []));

    /* seen — 컨택트시트용. 기본 프리셋에서 종류별 첫 등장만 모은다.
       같은 심볼을 41화면에서 41번 찍을 이유가 없고, 어떤 화면에서 나왔는지는 남겨야 되짚을 수 있다.
       sizes — 게이트용. 이쪽은 프리셋 전체를 돌며 나타난 **크기를 전부** 모은다.
       한 프리셋만 보면 ast('D5', ctx.h<700?104:112) 같은 세로 분기가 영영 안 걸린다. */
    const seen = new Map();    // kind → { screen, w, h }
    const sizes = new Map();   // kind → Map(`w×h` → { w, h, preset, presetName, screen })
    /* 프리셋 순회는 3x 패스에서만 한다 — 게이트가 거기 붙어 있고, 1x 시트는 기본 프리셋 그림이다 */
    const sweep = P.dsf === 3 ? presets : [presets[0]];

    for (const p of sweep) {
      await page.click(sh.pick(p.id));
      await page.waitForTimeout(80);
      const isBase = p.id === presets[0].id;
      for (const id of screens) {
        await page.evaluate(h => { location.hash = h; }, id);
        await page.waitForTimeout(40);
        /* 크기 수집은 핸들 없이 한 번의 evaluate 로 끝낸다 — 프리셋×화면을 다 도는 만큼 왕복이 비싸다 */
        const shown = await page.evaluate(() => [...document.querySelectorAll('svg.ast, img.hero-img')].map(el => {
          const r = el.getBoundingClientRect();
          if (r.width < 3 || r.height < 3) return null;
          const u = el.tagName.toLowerCase() === 'svg' ? el.querySelector('use') : null;
          const kind = u ? (u.getAttribute('href') || '').replace('#ast-', '')
            : 'HERO:' + (el.classList.contains('hero-icon') ? 'icon' : 'welcome');
          return kind ? { kind, w: Math.round(r.width), h: Math.round(r.height) } : null;
        }).filter(Boolean));

        for (const s of shown) {
          if (!sizes.has(s.kind)) sizes.set(s.kind, new Map());
          const k = `${s.w}×${s.h}`;
          if (!sizes.get(s.kind).has(k))
            sizes.get(s.kind).set(k, { w: s.w, h: s.h, preset: p.id, presetName: p.name, screen: id });
        }

        /* 잘라내기는 발견 즉시 해야 한다 — 다음 화면으로 넘어가면 그 요소는 사라진다.
           요소 핸들로 찍는다: page.screenshot({clip}) 은 뷰포트 밖으로 스크롤된 요소에서
           "Clipped area is either empty or outside the resulting image" 로 죽는다. */
        if (!isBase || !shown.some(s => !seen.has(s.kind))) continue;
        const handles = [...await page.$$('svg.ast'), ...await page.$$('img.hero-img')];
        for (const h of handles) {
          const info = await h.evaluate(el => {
            const r = el.getBoundingClientRect();
            if (r.width < 3 || r.height < 3) return null;
            const u = el.tagName.toLowerCase() === 'svg' ? el.querySelector('use') : null;
            const kind = u ? (u.getAttribute('href') || '').replace('#ast-', '')
              : 'HERO:' + (el.classList.contains('hero-icon') ? 'icon' : 'welcome');
            return kind ? { kind, w: Math.round(r.width), h: Math.round(r.height) } : null;
          });
          if (!info || seen.has(info.kind)) continue;
          seen.set(info.kind, { screen: id, w: info.w, h: info.h });
          await h.screenshot({ path: path.join(OUT, `.crop-${key}-${info.kind.replace(':', '-')}.png`) });
        }
      }
    }
    await ctx.close();

    /* 컨택트시트 — 잘라낸 조각을 다시 브라우저로 붙인다(이미지 라이브러리를 두지 않는다는 관례 유지) */
    const kinds = [...seen.keys()].sort();
    const cells = kinds.map(k => {
      const p = path.join(OUT, `.crop-${key}-${k.replace(':', '-')}.png`);
      const b64 = fs.readFileSync(p).toString('base64');
      const s = seen.get(k);
      /* 1x 패스는 원래 크기 그대로 붙이고 CSS 로만 확대한다 — 보간이 끼면 실제 픽셀이 아니다.
         확대는 작은 것에만 건다. 히어로(236px)까지 4배로 키우면 950px 가 되어 시트가 무너지고,
         애초에 그 크기는 확대하지 않아도 판독에 문제가 없다. */
      const z = P.zoom > 1 && s.w <= 120 ? P.zoom : 1;
      const style = z > 1
        ? `width:${s.w * z}px;height:${s.h * z}px;image-rendering:pixelated`
        : 'max-width:170px;max-height:170px';
      return `<figure><img src="data:image/png;base64,${b64}" style="${style}">
        <figcaption><b>${k}</b><br>${s.screen}<br>${s.w}×${s.h}px</figcaption></figure>`;
    }).join('');
    const sheetCtx = await browser.newContext({ viewport: { width: 1180, height: 400 }, deviceScaleFactor: 2 });
    const sheet = await sheetCtx.newPage();
    await sheet.setContent(`<!doctype html><meta charset="utf-8"><style>
      body{margin:0;background:#fff;font:11px/1.35 "Segoe UI",sans-serif;padding:16px}
      h1{font-size:14px;margin:0 0 12px}
      .g{display:flex;flex-wrap:wrap;gap:14px;align-items:flex-start}
      figure{margin:0;text-align:center;max-width:100%}
      figure img{background:#FBEFE9;border:1px solid #e6d8cf;border-radius:8px;padding:4px}
      figcaption{margin-top:5px;color:#444}
    </style><h1>${key} — 화면에 실제로 렌더된 캐릭터 ${kinds.length}종 · ${P.note}</h1><div class="g">${cells}</div>`);
    await sheet.screenshot({ path: path.join(OUT, `캐릭터-${key}${P.suffix}.png`), fullPage: true });
    await sheetCtx.close();

    for (const k of kinds) fs.unlinkSync(path.join(OUT, `.crop-${key}-${k.replace(':', '-')}.png`));

    const ok = kinds.length > 0;
    if (!ok) failed++;

    console.log(`━━ ${key} (${P.note}) — 화면 ${screens.length}개 · 렌더된 캐릭터 ${kinds.length}종`
      + ` · 뷰포트 ${vp.width}×${vp.height} · 프레임 배율 1 확인 ${scales.length}/${presets.length} 프리셋`);
    if (P.dsf !== 3) { console.log(`   시트: e2e-결과/캐릭터-${key}${P.suffix}.png`); continue; }
    console.log(`   ${kinds.join(' ')}`);
    console.log(`   시트: e2e-결과/캐릭터-${key}${P.suffix}.png`);

    const html = fs.readFileSync(file, 'utf8');

    /* ① 화면에 실제로 나온 크기 전부. HERO 만 면제한다 — 래스터라 잴 림이 애초에 없다. */
    const jobs = [];
    for (const [kind, sm] of sizes) {
      if (kind.startsWith('HERO:')) continue;
      for (const v of sm.values()) jobs.push({ kind, at: 'screen', ...v });
    }

    /* ② 선언 최소 크기 전수. 화면에 안 나온 심볼이야말로 아무도 안 재 본 심볼이라,
       'min 은 계약이다'를 말로 두지 않으려면 여기서 계약대로 그려 놓고 재야 한다. */
    const mins = pullAssetMin(html);
    if (!mins) { gateFails.push(`${key} — ASSET_MIN 블록을 읽지 못했다 · 선언 최소 크기 검사를 못 했다`); }
    const minJobs = Object.entries(mins || {}).map(([kind, min]) => {
      const sym = pullSymbol(html, kind);
      return { kind, at: 'min', min, ...atMinBox(kind, min, sym ? sym.viewBox : '0 0 1 1') };
    });

    const results = await gateLenses(browser, html, [...jobs, ...minJobs]);
    for (const r of results) gateFails.push(...judge(key, r));

    /* 종류별로 각 지표의 최악값과 그것을 낸 프리셋을 남긴다 — 어느 기기에서 터졌는지가 곧 재현 절차다 */
    const onScreen = results.filter(r => r.at === 'screen' && !r.error);
    const lens = {};
    for (const r of onScreen) {
      const c = lens[r.kind] || (lens[r.kind] = { size: r.size, rims: r.rims, gated: r.gated,
        interiorPx: r.interiorPx, ringInk: r.ringInk, interiorInk: r.interiorInk,
        interiorPxAt: `${r.size}@${r.preset}`, ringInkAt: `${r.size}@${r.preset}`,
        interiorInkAt: `${r.size}@${r.preset}`, samples: [] });
      c.samples.push({ preset: r.preset, presetName: r.presetName, screen: r.screen, size: r.size,
        interiorPx: r.interiorPx, ringInk: r.ringInk, interiorInk: r.interiorInk });
      if (r.interiorPx < c.interiorPx) { c.interiorPx = r.interiorPx; c.size = r.size; c.interiorPxAt = `${r.size}@${r.preset}`; }
      if (r.ringInk > c.ringInk) { c.ringInk = r.ringInk; c.ringInkAt = `${r.size}@${r.preset}`; }
      if (r.interiorInk > c.interiorInk) { c.interiorInk = r.interiorInk; c.interiorInkAt = `${r.size}@${r.preset}`; }
    }
    const atMin = results.filter(r => r.at === 'min').map(r => ({ id: r.kind, min: r.min, size: r.size,
      error: r.error, interiorPx: r.interiorPx, ringInk: r.ringInk, interiorInk: r.interiorInk,
      cells: r.cells, gated: r.gated, clearsAt: r.clearsAt }));

    report.push({ target: key, screens: screens.length, kinds,
      viewport: `${vp.width}×${vp.height}`,
      presets: scales.map(s => ({ id: s.id, name: s.name, size: `${s.w}×${s.h}`, scale: s.scale })),
      first: Object.fromEntries([...seen].map(([k, v]) => [k, `${v.screen} · ${v.w}×${v.h}px`])),
      lens, atMin });

    const v = Object.values(lens);
    const g = v.filter(x => x.gated);   // 구멍 하한이 걸리는 표정 에셋만
    const fmtMax = a => (a.length ? Math.max(...a.map(x => x.interiorInk)) : '-');
    console.log(`   렌즈 게이트(1x) · 프리셋 ${presets.length}종 · 측정 ${onScreen.length}건(종류×크기)`
      + ` · 림 ${v.reduce((a, x) => a + x.rims, 0)}개`);
    console.log(`     표정에셋 최소 내부 ${g.length ? Math.min(...g.map(x => x.interiorPx)) : '-'}px² (하한 ${GATE.MIN_INTERIOR_PX})`
      + ` · 최대 링잉크 ${Math.max(...v.map(x => x.ringInk))} (상한 ${GATE.MAX_RING_INK} · 내부 ${GATE.TINY_INTERIOR_PX}px² 아래는 ${GATE.MAX_RING_INK_TINY})`
      + ` · 최대 내부잉크 큰렌즈 ${fmtMax(v.filter(x => x.interiorPx >= GATE.INTERIOR_INK_SIZE_CUT))}/${GATE.MAX_INTERIOR_INK.large}`
      + ` 작은렌즈 ${fmtMax(v.filter(x => x.interiorPx < GATE.INTERIOR_INK_SIZE_CUT))}/${GATE.MAX_INTERIOR_INK.small}`);
    for (const k of Object.keys(lens).sort())
      console.log(`     ${k.padEnd(3)} 내부 ${String(lens[k].interiorPx).padStart(6)}px² @${lens[k].interiorPxAt.padEnd(14)}`
        + ` 링 ${lens[k].ringInk.toFixed(3)} @${lens[k].ringInkAt.padEnd(14)}`
        + ` 내부잉크 ${lens[k].interiorInk.toFixed(3)} @${lens[k].interiorInkAt}`);

    console.log(`   선언 최소 크기 전수 (ASSET_MIN ${atMin.length}종 · 하한 ${GATE.MIN_INTERIOR_PX}px²)`);
    for (const a of atMin)
      console.log(`     ${a.id.padEnd(3)} min ${String(a.min).padStart(3)}px → 내부 ${String(a.error ? '—' : a.interiorPx).padStart(6)}px²`
        + `  링 ${a.error ? '  —  ' : a.ringInk.toFixed(3)}  내부잉크 ${a.error ? '  —  ' : a.interiorInk.toFixed(3)}`
        + `  60px² 도달 ${a.clearsAt ? a.clearsAt + 'px' : '—'}`
        + (a.error ? `  ✗ ${a.error}` : a.gated && a.interiorPx < GATE.MIN_INTERIOR_PX ? '  ✗ 하한 미달' : ''));
  }

  await browser.close();
  fs.writeFileSync(path.join(OUT, '캐릭터-리포트.json'), JSON.stringify(report, null, 2), 'utf8');
  if (failed) console.log(`\n━━ 결과: ${failed}/${TARGETS.length} 산출물에서 캐릭터를 찾지 못했다`);
  if (gateFails.length) {
    console.log(`\n━━ 렌즈 판독 게이트 실패 ${gateFails.length}건`);
    for (const m of gateFails) console.log(`   ✗ ${m}`);
  }
  if (failed || gateFails.length) process.exit(1);
  console.log(`\n━━ 결과: ${TARGETS.length}/${TARGETS.length} 산출물 · 렌즈 게이트 통과 — 시트를 눈으로 확인할 것 (헤드셋 잔존 · 안경 유무)`);
})();
