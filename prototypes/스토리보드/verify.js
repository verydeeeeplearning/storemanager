/* 스토리보드 index.html 검증 하네스
 * 1) 화면 객체 스키마 필수 필드 검사
 * 2) 전 화면 × 선언 폼팩터 렌더 + 우측 명세 패널 (런타임 오류 / undefined 검출)
 * 3) data-go 링크 전수 무결성 + 고아 화면 (인바운드 링크 0)
 * 4) 역할 경계 위반 — OPERATOR ↔ ADMIN 표면 간 링크 (22 §2상 불가능한 전이)
 * 5) actions ↔ 와이어프레임 data-go 정합 (명세와 그림이 다른 화면 검출 · 경고)
 */
const fs = require('fs');
const path = require('path');

const FILE = process.argv[2] ||
  'C:/devProject/OrchardLabs/StoreManager/Application/스토리보드/index.html';
const html = fs.readFileSync(FILE, 'utf8');

const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error('FAIL: <script> 블록을 찾지 못함'); process.exit(1); }

// draw()·buildSidebar()가 실제로 만지는 멤버만. 클릭 핸들러는 하네스에서 실행되지 않는다.
const stubEl = () => ({
  innerHTML: '', disabled: false,
  classList: { toggle() {} },
  addEventListener() {}, scrollIntoView() {},
});
const document = {
  getElementById: stubEl,
  querySelectorAll: () => [],
  addEventListener() {},
};
const window = { addEventListener() {} };
const location = { hash: '' };

let api;
try {
  api = new Function('document', 'window', 'location',
    m[1] + '\n;return {SCREENS,byId,GROUPS,notesHTML,phoneFrame,pcFrame};'
  )(document, window, location);
} catch (e) {
  console.error('FAIL: 스크립트 실행 오류 —', e.message);
  process.exit(1);
}

const { SCREENS, byId, GROUPS, notesHTML, phoneFrame, pcFrame } = api;
const errors = [];
const REQUIRED = ['id', 'g', 't', 'role', 'ff', 'route', 'purpose', 'entry', 'actions', 'states', 'apis', 'tags', 'src'];

/* ── 1. 스키마 ── */
const seen = new Set();
for (const s of SCREENS) {
  for (const k of REQUIRED) {
    if (s[k] === undefined || s[k] === null) errors.push(`[스키마] ${s.id || '?'}: 필드 '${k}' 누락`);
  }
  if (seen.has(s.id)) errors.push(`[스키마] 중복 화면 ID: ${s.id}`);
  seen.add(s.id);
  if (!GROUPS[s.g]) errors.push(`[스키마] ${s.id}: 미등록 그룹키 '${s.g}'`);
  if (!Array.isArray(s.ff) || s.ff.length === 0) errors.push(`[스키마] ${s.id}: ff 비어 있음`);
  for (const f of s.ff || []) {
    if (f !== 'm' && f !== 'pc') errors.push(`[스키마] ${s.id}: 알 수 없는 폼팩터 '${f}'`);
    if (typeof s[f] !== 'function') errors.push(`[스키마] ${s.id}: ff에 '${f}' 선언했으나 렌더 함수 없음`);
  }
}

/* ── 2. 렌더 + 링크 수집 ── */
const linkTargets = [];   // {fromId, from, to}
const wireTargets = new Map();  // 화면ID → 와이어프레임에 실제로 있는 data-go 집합
let variants = 0;
for (const s of SCREENS) {
  const wire = new Set();
  for (const f of s.ff || []) {
    variants++;
    let out;
    try { out = (f === 'm') ? phoneFrame(s.m()) : pcFrame(s.url || 'x', s.pc()); }
    catch (e) { errors.push(`[렌더] ${s.id}/${f}: ${e.message}`); continue; }
    if (typeof out !== 'string' || out.length < 40) { errors.push(`[렌더] ${s.id}/${f}: 출력이 비어 있음`); continue; }
    if (out.includes('undefined')) errors.push(`[렌더] ${s.id}/${f}: 출력에 'undefined' 포함`);
    if (out.includes('[object Object]')) errors.push(`[렌더] ${s.id}/${f}: 출력에 '[object Object]' 포함`);
    for (const mm of out.matchAll(/data-go="([^"]*)"/g)) { linkTargets.push({ fromId: s.id, from: `${s.id}/${f}`, to: mm[1] }); wire.add(mm[1]); }
  }
  wireTargets.set(s.id, wire);
  // 우측 명세 패널
  let np;
  try { np = notesHTML(s); }
  catch (e) { errors.push(`[명세] ${s.id}: ${e.message}`); continue; }
  if (np.includes('undefined')) errors.push(`[명세] ${s.id}: 출력에 'undefined' 포함`);
  for (const mm of np.matchAll(/data-go="([^"]*)"/g)) linkTargets.push({ fromId: s.id, from: `${s.id}/notes`, to: mm[1] });
  // actions 대상
  for (const a of s.actions || []) {
    if (a[1]) linkTargets.push({ fromId: s.id, from: `${s.id}/actions`, to: a[1] });
  }
}

/* ── 3. 링크 무결성 + 고아 화면 ──
 * 인바운드 집계에서 제외: 자기 자신으로의 링크, 그리고 A0(플로우맵).
 * A0는 전 화면을 칩으로 나열하는 색인이므로 포함하면 고아 검사가 공허해진다. */
const inbound = new Map(SCREENS.map(s => [s.id, 0]));
for (const l of linkTargets) {
  if (!l.to) continue;                       // 빈 문자열 = 의도적 비활성
  if (!byId[l.to]) { errors.push(`[링크] ${l.from} → 존재하지 않는 화면 '${l.to}'`); continue; }
  if (l.fromId !== l.to && l.fromId !== 'A0') inbound.set(l.to, inbound.get(l.to) + 1);
}
const ENTRY_POINTS = new Set(['A0', 'B0']);   // 진입점은 인바운드 없어도 정상
for (const s of SCREENS) {
  if (!ENTRY_POINTS.has(s.id) && inbound.get(s.id) === 0)
    errors.push(`[고아] ${s.id}: 플로우맵(A0) 외에는 도달 경로가 없음 — 실제 화면 간 인바운드 링크 0`);
}

/* ── 4. 역할 경계 ──
 * 22 §2: OPERATOR만 보유한 계정은 (owner)/* 에 존재할 수 없고, ADMIN 홈에서 (staff)/* 로
 * 흘러들어갈 수도 없다. 그룹키가 아니라 선언된 role 문자열로 판정하므로 G그룹처럼
 * 그룹과 역할이 어긋나는 화면도 검사 대상이 된다. */
const roleKind = s =>
  /OPERATOR|직원/.test(s.role) ? 'OPERATOR' :
  /ADMIN|점주|운영자/.test(s.role) ? 'ADMIN' : 'ANY';   // '운영자' = 온보딩 단계의 점주
const ROLE_XLINK_OK = new Set([
  'E5b→F0',   // 점주 초대 화면에서 "초대받은 직원에게 보이는 화면" 미리보기 (스토리보드 전용 링크)
  'E5f→F1',   // 역할 전환 — 같은 사람이 타 그룹 OPERATOR 컨텍스트로 실제 전환 (42 §1.3)
  'B0→F1',    // 진입 분기: OPERATOR만 → (staff) 홈
  'G2→E4',    // 403 잠금 사유 안내 — 점주 컨텍스트임을 화면에 명시한 링크
]);
for (const l of linkTargets) {
  if (!l.to || !byId[l.to] || ROLE_XLINK_OK.has(`${l.fromId}→${l.to}`)) continue;
  const a = byId[l.fromId], b = byId[l.to];
  const ka = roleKind(a), kb = roleKind(b);
  if ((ka === 'OPERATOR' && kb === 'ADMIN') || (ka === 'ADMIN' && kb === 'OPERATOR'))
    errors.push(`[역할] ${l.from} → ${l.to}: ${a.role} → ${b.role} 전이 — 22 §2상 불가능 (의도한 예외면 ROLE_XLINK_OK에 등재)`);
}

/* ── 5. actions ↔ 와이어프레임 정합 (경고) ── */
const warnings = [];
// 셸(탭바·상단바·PC 내비)이 모든 화면에 주입하는 공통 링크는 화면별 액션이 아니다
const SHELL = new Set(['E0', 'E1', 'E1a', 'E3', 'E4', 'E5', 'E5f', 'F1', 'F2', 'F3', 'F3a']);
for (const s of SCREENS) {
  if (s.id === 'A0') continue;   // 플로우맵은 전 화면 칩이 목적이므로 대조 대상 아님
  const wire = wireTargets.get(s.id) || new Set();
  for (const a of s.actions || []) {
    if (a[1] && byId[a[1]] && a[1] !== s.id && !wire.has(a[1]))
      warnings.push(`[정합] ${s.id}: 명세 액션 "${a[0]}" → ${a[1]} 이 와이어프레임에 없음`);
  }
  for (const t of wire) {
    if (!t || t === s.id || !byId[t] || SHELL.has(t)) continue;
    if (!(s.actions || []).some(a => a[1] === t))
      warnings.push(`[정합] ${s.id}: 와이어프레임 링크 → ${t} 이 명세 액션에 없음`);
  }
}

/* ── 리포트 ── */
const byGroup = {};
for (const s of SCREENS) byGroup[s.g] = (byGroup[s.g] || 0) + 1;

console.log(`파일        : ${path.basename(FILE)}`);
console.log(`화면        : ${SCREENS.length}개 (${Object.entries(byGroup).map(([g, n]) => `${g}:${n}`).join(' · ')})`);
console.log(`폼팩터 변형 : ${variants}개`);
console.log(`링크        : ${linkTargets.filter(l => l.to).length}개`);
console.log(`그룹        : ${Object.keys(GROUPS).join(', ')}`);
console.log('');

if (warnings.length) {
  console.log(`경고 ${warnings.length}건 (명세↔와이어프레임)`);
  for (const w of warnings) console.log('  ! ' + w);
  console.log('');
}
if (errors.length) {
  console.log(`실패 ${errors.length}건`);
  for (const e of errors) console.log('  ✗ ' + e);
  process.exit(1);
}
console.log('ALL OK — 렌더·명세·링크·고아·스키마·역할경계 전건 통과');
