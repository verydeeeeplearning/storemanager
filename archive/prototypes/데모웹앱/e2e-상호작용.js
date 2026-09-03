/* 마이파이소 데모 웹앱 — 상호작용 검수 (실브라우저)
 *
 * e2e.js 는 '화면이 그려지는가', e2e-캐릭터.js 는 '무엇이 그려졌는가',
 * e2e-셸.js 는 '그 화면을 감싼 껍데기의 기하가 맞는가'를 본다.
 * 여기서 묻는 것은 그 다음 질문이다 — **눌렀을 때 무슨 일이 일어나는가.**
 *
 * 이 데모의 지금 지배적 결함은 "버튼처럼 생겼는데 아무 일도 안 일어나는 것"이다.
 * 그리고 그 결함은 **존재로도 기하로도 절대 안 잡힌다** — 유령 버튼은 DOM 에 멀쩡히 있고,
 * 폭도 높이도 정상이고, 스크린샷에도 진짜 버튼과 똑같이 찍힌다.
 * 잡는 방법은 하나뿐이다: **눌러 보고, 누르기 전후의 화면이 같은지 보는 것.**
 *
 * 그래서 이 파일의 판정은 전부 '눌러 본 뒤의 차이'다.
 *   ① 조작 가능성   — 히트 테스트로 정말 손가락이 닿는가 · 누른 뒤 오류 0 · 외부요청 0
 *   ② 빈 상호작용   — 누르기 전후 DOM 이 바이트 단위로 같으면 그 컨트롤은 그려만 진 것이다
 *   ③ 입력 바인딩   — 진짜 키보드로 쳐 보고, 값이 재렌더를 견디는가 + 커서가 끝으로 튀지 않는가
 *   ④ 데이터 슬롯   — undefined · NaN · [object Object] · 빈 슬롯 · 맨 '—' 가 화면에 남았는가
 *   ⑤ 오프라인 게이트 — 정말 막히는가 · 이유가 보이는가 · 큐 대상만 큐에 쌓이는가
 *   ⑥ 파생값 일치   — 화면이 보여주는 집계가 DB 원시 테이블 재계산과 같은가 (최소 10지점)
 *   ⑦ 선택 상태 반영 — 누른 칩·세그먼트가 형제와 겉모습이 실제로 달라지는가 (정확히 하나만)
 *
 * 41화면 × 6프리셋 전수로 돈다. 한 화면만 눌러 보고 "상호작용 정상"이라고 적는 것은
 * 41분의 1을 본 것이고, 한 프리셋에서만 눌러 보는 것은 태블릿 2-pane 을 아예 안 본 것이다.
 *
 * **탐침마다 상태를 되돌린다.** 이게 없으면 이 하네스는 자기 발등을 찍는다 — DB 는 전역이고
 * 화면을 옮겨도 초기화되지 않으므로, 앞에서 한 번 승인한 건은 뒤에서 다시 눌러도 아무 일이
 * 없다. 그건 결함이 아니라 **단회성 nonce 가 제대로 도는 증거**인데 하네스는 '죽은 컨트롤'로
 * 적는다. 되돌리지 않으면 "한 번 눌러 본 것"과 "죽어 있는 것"을 영원히 구분하지 못하고,
 * 그 구분이 ② 의 전부다. 되돌림은 두 단이다:
 *   1) 빠른 길 — 상태 뿌리(DB · ST · UISTATE · Act · Q)를 페이지 안에서 저장·복구한다.
 *      Act 처럼 메서드와 데이터가 섞인 객체는 **데이터 속성만** 만진다(통째로 갈면 메서드가 날아간다).
 *   2) 느린 길 — 복구 뒤 지문(DOM + 상태)이 원래와 다르면 그 자리에서 멈추고 페이지를 통째로
 *      재로드한 뒤 다음 번호부터 잇는다. 무엇도 놓치지 않는 대신 느리다.
 * 두 길을 각각 몇 번 썼는지와 무엇이 안 돌아왔는지는 리포트에 남긴다 — 조용히 재로드하면
 * 나중에 "왜 느린가"만 남고 이유는 사라진다.
 *
 * 뷰포트는 폭 스윕을 하지 않는다 — 기하는 e2e-셸.js 가 이미 재고, 여기서 폭을 도는 것은
 * 같은 클릭을 세 번 하는 낭비다. 대신 **기기 프레임 배율이 1인 뷰포트**를 잡고 정말 1인지
 * 확인한 뒤에만 잰다(캐릭터 하네스가 배운 것 그대로다 — transform:scale 이 걸린 채로 좌표를
 * 재면 히트 테스트가 제품이 아니라 테스트 장비를 검증하게 된다).
 *
 *   NODE_PATH=<playwright> node e2e-상호작용.js
 *   NODE_PATH=<playwright> node e2e-상호작용.js <다른 index.html>   # 변이본에 겨눠 본다
 *   NODE_PATH=<playwright> node e2e-상호작용.js --mutate            # 변이 스위트 (아래 참조)
 *
 * 두 번째 형태는 편의가 아니라 이 검사들의 자격 증명이다. 초록만 보고 "검사가 있다"고 말하면,
 * 그 검사가 결함을 잡을 수 있는지는 아무도 확인한 적이 없게 된다.
 * (그래서 리포트에는 대상 파일의 크기·수정시각·sha256 을 같이 적는다 —
 *  숫자가 어느 판의 것인지 못 밝히면 그 숫자는 증거가 아니다.)
 *
 * 산출: e2e-결과/상호작용-리포트.json  (검사별 실측값 · 통과 여부만이 아니라 숫자를 남긴다)
 * 종료: 7개 검사가 전 프리셋에서 전부 통과할 때만 0.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');
const { execFileSync } = require('child_process');

const ROOT = __dirname;
const OUT = path.join(ROOT, 'e2e-결과');

const ARGV = process.argv.slice(2);
const optOf = n => { const a = ARGV.find(x => x.startsWith(`--${n}=`)); return a ? a.slice(n.length + 3) : null; };
const has = n => ARGV.includes(`--${n}`);
const ARG = ARGV.find(a => !a.startsWith('-'));
const FILE = ARG ? path.resolve(ARG) : path.join(ROOT, '앱버전', 'index.html');
const PAGE_URL = 'file:///' + FILE.replace(/\\/g, '/');
/* --out / --presets / --screens 는 변이 스위트가 자기 자식 프로세스를 부를 때 쓰는 손잡이다.
   변이본 결과가 진짜 리포트를 덮어쓰면, 마지막으로 남은 파일이 어느 판 이야기인지 알 수 없게 된다. */
const OUTFILE = optOf('out') ? path.resolve(optOf('out')) : path.join(OUT, '상호작용-리포트.json');
const ONLY_PRESETS = optOf('presets') ? optOf('presets').split(',').map(s => s.trim()).filter(Boolean) : null;
const ONLY_SCREENS = optOf('screens') ? optOf('screens').split(',').map(s => s.trim()).filter(Boolean) : null;
const [VW, VH] = (optOf('vp') || '1920x1400').split('x').map(Number);
const QUIET = has('quiet');

/* ── 임계값 ────────────────────────────────────────────────────────────────
 * 전부 계약(상호작용-계약.md)에서 끌어온 값이다. 편의로 고른 숫자는 하나도 없다.
 */

/* 파생값 대조 지점 최소 개수. 계약 §6-6 이 '최소 10지점'을 요구한다.
   지점이 모자라면 통과시키지 않는다 — 대조할 게 없어서 초록인 것과 맞아서 초록인 것은 다르다. */
const MIN_DERIVED = 10;

/* 입력 바인딩 대상 최소 개수. 로그인 · 사고 접수 · 초대만 해도 셋은 넘는다.
   0개일 때 ③ 을 '검사할 게 없으니 통과'로 처리하면, data-field 를 하나도 안 단 판이 초록이 된다. */
const MIN_FIELDS = 3;

/* 히트 테스트 하한. 터치 타깃 크기는 verify.js 의 [터치] 가 따로 재므로 여기서는
   '사람이 겨눌 수 있는 상자인가'만 본다 — 4px 은 그 최소한이다. */
const MIN_SIZE = 4;

/* 백분율 대조 허용 오차. 소수 첫째 자리까지 표기하므로 반올림 오차의 최대치가 0.05 다.
   결함을 흡수할 만큼 크면 안 되므로 여기서 한 자리도 더 늘리지 않는다. */
const PCT_EPS = 0.06;

/* 타이핑 프로브는 ASCII 를 쓴다. 한글로 치면 Playwright 가 keydown 경로 대신 insertText 로
   넣어 버려서, 정작 확인하려던 keydown → 상태 반영 → 재렌더 경로를 건너뛴다.
   (fill() 을 안 쓰는 이유와 정확히 같은 이유다 — 지름길로 넣으면 지름길만 검사된다.) */
const TYPE_PROBE = 'ab12';
const TYPE_INSERT = 'Z';

/* 계약 §2 의 액션 목록. 여기 없는 이름이 data-act 에 적혀 있으면 오타이거나 미구현이다. */
/* 유효한 액션 이름은 **제품에서 읽어 온다** — 여기에 목록을 베껴 두면 안 된다.
   처음엔 계약 문서에서 19개를 옮겨 적어 뒀는데, 그 사이 화면이 액션을 11개 더 내면서
   멀쩡한 것들이 전부 '계약에 없는 이름'으로 잡혔다(122건 오탐).
   목록을 두 곳에 두면 반드시 갈라진다 — 이 프로젝트에서 같은 병을 다섯 번째로 만난 자리다
   (칩 라벨/필터 · 버튼 비활성/오류문구 · 오프라인 두 진리 · 셸의 액션 switch · 그리고 여기).
   그래서 셸의 `ACT_ALIAS`(이름≠함수명인 것)와 `Act` 의 실제 키, `ACT_UI_ONLY` 를 합쳐 만든다. */
async function actNamesOf(page) {
  const names = await page.evaluate(() => {
    const out = [];
    if (typeof ACT_ALIAS !== 'undefined') out.push(...Object.keys(ACT_ALIAS));
    if (typeof ACT_UI_ONLY !== 'undefined') out.push(...ACT_UI_ONLY);
    if (typeof Act !== 'undefined' && Act) out.push(...Object.keys(Act).filter(k => typeof Act[k] === 'function'));
    return out;
  });
  if (!names.length) throw new Error('제품에서 액션 이름을 읽지 못했다 — ACT_ALIAS/Act 가 사라졌거나 이름이 바뀌었다');
  return new Set(names);
}

/* 계약 §3 — 오프라인에서 큐에 쌓여야 하는 액션과, 절대 큐에 쌓이면 안 되는 액션.
   이 둘을 한 표에 적어 두는 것이 검사의 전부다. "오프라인이면 다 막는다"도,
   "오프라인이면 다 큐에 넣는다"도 계약 위반이다. */
/* **이 두 목록은 제품에서 읽으면 안 된다.** ACT_NAMES 와는 성격이 정반대다.
   ACT_NAMES 는 '어떤 액션이 존재하는가'라는 **어휘**라, 제품이 늘리면 하네스가 따라가야 한다.
   반면 '무엇이 큐에 쌓이고 무엇이 막혀야 하는가'는 계약 §3 이 정한 **요구사항**이다.
   이걸 ACTION_POLICY 에서 읽어 오면 검사는 "구현이 구현과 같은가"를 묻게 돼 완전히 공허해진다 —
   누가 APPROVAL 을 'QUEUE' 로 바꿔도 하네스가 그 값을 따라가며 초록을 준다.
   (아래 변이 '승인을 큐 대상으로 재분류' 가 정확히 그것을 증명한다. 제품에서 읽었다면 그 변이는
   영원히 안 잡힌다.) 그래서 요구사항은 여기 남긴다.

   다만 **이름이 낡는 위험**은 ACT_NAMES 와 똑같이 있다. 셸이 punch 를 다른 이름으로 바꾸면
   이 목록은 조용히 아무것도 못 찾는 목록이 된다. 그래서 시작할 때 제품의 액션 어휘와 대조해
   없는 이름이 있으면 **큰 소리로 실패**시킨다(assertActNames). 요구는 지키고 staleness 는 드러낸다. */
const QUEUE_ACTS = ['punch', 'check'];
const BLOCK_ACTS = ['approve', 'reject', 'revise', 'consent', 'confirmSchedule', 'wizardNext', 'invite'];
/* ⑦ 토글 판정 대상도 어휘 사본이다 — 같은 이유로 이름만 제품과 대조한다. */
const TOGGLE_ACTS = ['uiToggle', 'toggle', 'check'];

/* 화면에 남으면 안 되는 독. 문자열 그대로 화면 글자에 나타나면 슬롯이 안 채워진 것이다. */
/* 아래 두 상수는 **여기 한 곳에만** 있어야 한다. 한때 Node 쪽에 선언해 두고 페이지 안 계측기에도
   같은 문자열을 또 적어 두었다 — 사본이 둘이면 한쪽만 고쳐도 아무도 모르고, 그게 이 프로젝트를
   다섯 번 문 병이다. 지금은 addInitScript 인자로 주입해 사본이 하나다. */
const POISON = ['undefined', 'NaN', '[object Object]', 'Infinity'];

/* 값이 들어앉아야 하는 자리(슬롯)를 고르는 선택자. 자식 요소가 없는 잎만 본다 —
   컨테이너까지 세면 '자식이 비었을 뿐인 멀쩡한 상자'가 전부 걸린다. */
const SLOT_SEL = 'b,strong,.num,.val,dd,td,.big';

/* ── 파생값 대조표 (⑥) ─────────────────────────────────────────────────────
 * 이 표가 이 파일에서 가장 중요한 부분이다.
 *
 * **재계산은 반드시 DB 원시 테이블에서만 한다. `Q.*` 를 부르면 안 된다.**
 * Q.memberCount() 로 기댓값을 만들면 Q.memberCount() 가 망가져도 기댓값이 똑같이 망가져,
 * 검사는 무슨 짓을 해도 초록이 된다. e2e-셸.js 가 hitQ 를 안 쓰고 검색 기댓값을 따로
 * 계산하는 것과 같은 이유다 — 계약을 두 곳에 각각 적어 두는 복식부기가 이 검사의 전부다.
 * (아래 loadDerived() 가 calc 안에 `Q.` 가 섞이면 아예 뜨지 못하게 막는다.)
 *
 * 두 종류를 섞어 쓴다:
 *   A(재계산) — 화면 숫자 vs DB 원시 테이블 재계산.  모델 필드명에 대한 가정이 들어간다.
 *   B(교차)   — 같은 집계를 두 화면이 다르게 말하는가.  가정이 0 이라 가장 단단하다.
 *               데이터 인벤토리가 찾아낸 불일치 N1·N4·N5·N10·N11 이 정확히 이 모양이었다.
 */
const num = s => Number(String(s).replace(/[,\s]/g, ''));

/* 재계산 앞에 붙는 상투구 — 원시 테이블이 없으면 숫자 대신 '무엇이 없는지'를 답한다.
   0 이나 NaN 을 답하면 "화면 6 ≠ 재계산 0" 같은 거짓 결함이 뜨고, 진짜 결함이 그 소음에 묻힌다. */
const need = t => `if(typeof DB==='undefined') return {miss:'DB'}; if(!DB.${t}) return {miss:'DB.${t}'};`;
/* 구성원 집합은 여러 지점이 공유한다. HOLDER(명의자)는 구성원이 아니다 — 배정 매장이 있어도
   그 사람은 '동의해 준 남'이지 우리 직원이 아니다(§3.2). 이 한 줄을 빼먹으면 전 지점이 +1 된다. */
const MEMBERS_OF = `DB.members.filter(function(m){return m.roleId!=='HOLDER'&&(m.storeIds||[]).indexOf(DB.session.storeId)>=0;})`;
const OPEN_CASES = `DB.cases.filter(function(c){return c.state!=='AUTO_CLOSED';})`;

const DERIVED_A = [
  { id: 'A1', screen: 'A-MEMBERS', label: '구성원 N명', why: '§2.9 N4 — 6명이라 적고 행은 5개였다',
    re: /구성원\s*([\d,]+)\s*명/,
    calc: `(function(){ ${need('members')}
      return ${MEMBERS_OF}.filter(function(m){return m.state==='ACTIVE';}).length; })()` },
  { id: 'A2', screen: 'A-SET', label: 'ADMIN n', why: '§2.9 N5 — A-MEMBERS 와 다른 수를 말했다',
    re: /ADMIN\s*([\d,]+)/,
    calc: `(function(){ ${need('members')}
      return ${MEMBERS_OF}.filter(function(m){return m.state==='ACTIVE'&&m.roleId==='ADMIN';}).length; })()` },
  { id: 'A3', screen: 'A-SET', label: 'OPERATOR m', why: '§2.9 N5',
    re: /OPERATOR\s*([\d,]+)/,
    calc: `(function(){ ${need('members')}
      return ${MEMBERS_OF}.filter(function(m){return m.state==='ACTIVE'&&m.roleId==='OPERATOR';}).length; })()` },
  { id: 'A4', screen: 'A-MARGIN', label: '공헌이익률 %', why: '§2.9 N7 — 32.4% 가 같은 화면 숫자로 재현되지 않았다',
    re: /공헌이익률[^\d%]{0,12}([\d.]+)\s*%/, pct: true,
    calc: `(function(){ ${need('margin')} var m=DB.margin;
      if(m.revenueKrw==null) return {miss:'margin.revenueKrw'};
      return (m.revenueKrw-m.materialKrw-m.lossKrw)/m.revenueKrw*100; })()` },
  { id: 'A5', screen: 'A-MARGIN', label: '재료비 비율 %(=원가율)', why: '§3.8 — 금액과 비율을 따로 적으면 곧 서로를 배신한다',
    re: /재료비[^%()]{0,20}\(\s*([\d.]+)\s*%\s*\)/, pct: true,
    calc: `(function(){ ${need('margin')} var m=DB.margin;
      if(m.revenueKrw==null) return {miss:'margin.revenueKrw'};
      return m.materialKrw/m.revenueKrw*100; })()` },
  { id: 'A6', screen: 'A-MARGIN', label: '로스 비율 %', why: '§3.8 — 공헌이익률의 세 항 중 하나. 하나만 틀려도 합이 안 맞는다',
    re: /로스[^%()]{0,20}\(\s*([\d.]+)\s*%\s*\)/, pct: true,
    calc: `(function(){ ${need('margin')} var m=DB.margin;
      if(m.revenueKrw==null) return {miss:'margin.revenueKrw'};
      return m.lossKrw/m.revenueKrw*100; })()` },
  { id: 'A7', screen: 'A-OPS', label: '체크 완료 N (점주)', why: '§2.9 N8 — 11/14 가 날짜로 읽히던 자리',
    re: /([\d,]+)\s*\/\s*[\d,]+\s*(?:항목\s*)?완료/,
    calc: `(function(){ ${need('checklist')}
      return DB.checklist.items.filter(function(i){return i.verdict==='PASS';}).length; })()` },
  { id: 'A8', screen: 'A-OPS', label: '체크 전체 M (점주)', why: '§3.6 — itemCount 를 따로 저장하면 곧 행 수와 어긋난다',
    re: /[\d,]+\s*\/\s*([\d,]+)\s*(?:항목\s*)?완료/,
    calc: `(function(){ ${need('checklist')} return DB.checklist.items.length; })()` },
  { id: 'A9', screen: 'A-SCHK', label: '체크 완료 N (직원)', why: '§2.9 N8 — 같은 체크리스트를 두 표면이 따로 셌다',
    re: /([\d,]+)\s*\/\s*[\d,]+\s*(?:항목\s*)?완료/,
    calc: `(function(){ ${need('checklist')}
      return DB.checklist.items.filter(function(i){return i.verdict==='PASS';}).length; })()` },
  { id: 'A10', screen: 'A-OPS', label: '사진 재확인 N건', why: '§3.6 Q.recheckCount — 요약행이 목록과 어긋나던 자리',
    re: /재확인\s*([\d,]+)\s*건/,
    calc: `(function(){ ${need('checklist')}
      return DB.checklist.items.filter(function(i){return i.verdict==='RECHECK';}).length; })()` },
  { id: 'A11', screen: 'A-NOTIF', label: '긴급 N', why: '§2.9 N2 — 칩 숫자와 실제 렌더 행이 달랐다',
    re: /긴급\s*([\d,]+)/,
    calc: `(function(){ ${need('cases')}
      return ${OPEN_CASES}.filter(function(c){return c.kind==='URGENT';}).length; })()` },
  { id: 'A12', screen: 'A-TODAY', label: '승인 대기 N', why: '§3.3 — 승인을 요구하는 사건만 센다(정보 카드는 승인 대상이 아니다)',
    re: /승인\s*대기\s*([\d,]+)/,
    calc: `(function(){ ${need('cases')}
      return ${OPEN_CASES}.filter(function(c){return !!c.approval;}).length; })()` },
  { id: 'A13', screen: 'A-SYNC', label: '보낼 항목 N건', why: '§2.8 A6 — 큐 길이를 두 화면이 따로 적고 있었다',
    re: /(?:보낼\s*항목|전송\s*대기)\s*([\d,]+)\s*건?/,
    calc: `(function(){ ${need('syncQueue')}
      return DB.syncQueue.filter(function(q){return q.state==='PENDING';}).length; })()` },
  { id: 'A14', screen: 'A-SYNC', label: '실패 N건', why: '§2.8 A6',
    re: /실패\s*([\d,]+)\s*건?/,
    calc: `(function(){ ${need('syncQueue')}
      return DB.syncQueue.filter(function(q){return q.state==='FAILED';}).length; })()` },
  { id: 'A15', screen: 'A-STORE', label: '부족 N품목', why: '§2.2 O1 — 재고 부족 품목 수를 라벨마다 따로 적었다',
    /* 임계 D-2 는 도메인 규칙이다. 규칙을 여기 다시 적어 두는 것이 복식부기의 요점이고,
       구현이 임계를 몰래 바꾸면 이 지점이 바로 붉어진다. */
    re: /부족\s*([\d,]+)\s*품목/,
    calc: `(function(){ ${need('inventory')}
      return DB.inventory.filter(function(i){return i.storeId===DB.session.storeId&&i.daysLeft<=2;}).length; })()` },
  { id: 'A16', screen: 'A-BIZ', label: '인증한 사업체 N', why: '§2.9 N9 — A-PROG 의 Item 수와 달랐다',
    re: /인증한?\s*사업체\s*([\d,]+)/,
    calc: `(function(){ ${need('businesses')}
      return DB.businesses.filter(function(b){return b.verified;}).length; })()` },
  { id: 'A18', screen: 'A-TODAY', label: '알림 배지 N', dom: 'badge',
    why: '§2.9 N1 — 배지 3 · 알림함 전체 8 이던 자리. 배지는 **안 읽은** 열린 사건 수다',
    calc: `(function(){ ${need('cases')}
      return DB.cases.filter(function(c){return c.state!=='AUTO_CLOSED'&&!c.read;}).length; })()` },
  { id: 'A17', screen: 'A-LITE', label: '체험 D-N', why: '§3.13 — DB.now 하나에서 파생돼야 이중 타임라인이 안 생긴다',
    re: /D-\s*([\d,]+)/,
    calc: `(function(){ ${need('onboarding')} if(!DB.now) return {miss:'DB.now'};
      var o=DB.onboarding; if(!o.trialStartedAt) return {miss:'onboarding.trialStartedAt'};
      var d=function(s){var t=new Date(s);return Date.UTC(t.getFullYear(),t.getMonth(),t.getDate());};
      var end=new Date(o.trialStartedAt); end.setDate(end.getDate()+o.trialDays);
      return Math.max(0,Math.round((d(end)-d(new Date(DB.now)))/864e5)); })()` },
];

/* B(교차) — 같은 집계를 두 자리가 다르게 말하는가. 재계산이 아니라 **두 화면의 대조**라
   모델 필드명을 하나도 가정하지 않는다. 가정이 0 이라 A 보다 단단하고, 실제로 인벤토리가
   찾아낸 불일치 대부분이 이 모양이었다. */
const DERIVED_B = [
  { id: 'B1', label: '알림 배지가 전 화면에서 같은 수', why: '§2.9 N1 — 크롬이 화면마다 다른 수를 말하면 안 된다',
    dom: 'badge', allSame: true },
  /* 한때 'A-NOTIF 전체 = 배지' 를 걸었다가 뺐다. 배지는 **안 읽은** 사건 수이고 전체 칩은
     **열린 전부**라, 하나를 읽는 순간 정당하게 갈라진다. 같을 의무가 없는 둘을 같다고 우기는
     검사는 곧 거짓 결함을 낳는다. 배지의 정합성은 A18(원시 테이블 재계산)이 대신 본다. */
  { id: 'B3', label: 'A-MEMBERS 구성원 = A-SET ADMIN+OPERATOR', why: '§2.9 N4/N5',
    a: { screen: 'A-MEMBERS', re: /구성원\s*([\d,]+)\s*명/ },
    b: { screen: 'A-SET', re: /ADMIN\s*([\d,]+)\s*·\s*OPERATOR\s*([\d,]+)/, sum: true } },
  { id: 'B4', label: 'A-LITE 초대 직원 = A-RESTORE 초대 직원', why: '§2.9 N10 — 2명 vs 3명',
    a: { screen: 'A-LITE', re: /직원\s*([\d,]+)\s*명\s*초대/ },
    b: { screen: 'A-RESTORE', re: /초대한?\s*직원\s*([\d,]+)\s*명/ } },
  { id: 'B5', label: 'A-LITE 근무표 초안 = A-RESTORE 근무표 초안', why: '§2.9 N11 — 1건 vs 2건',
    a: { screen: 'A-LITE', re: /근무표\s*초안\s*(?:대기\s*)?([\d,]+)\s*건/ },
    b: { screen: 'A-RESTORE', re: /근무표\s*초안\s*(?:대기\s*)?([\d,]+)\s*건/ } },
  { id: 'B6', label: 'A-SYNC 보낼 항목 = A-SHOME 전송 대기', why: '§2.8 A6 — 같은 큐를 두 화면이 따로 셌다',
    a: { screen: 'A-SYNC', re: /(?:보낼\s*항목|전송\s*대기)\s*([\d,]+)\s*건?/ },
    b: { screen: 'A-SHOME', re: /전송\s*대기\s*([\d,]+)/ } },
  { id: 'B7', label: 'A-OPS 체크 완료 = A-SCHK 체크 완료', why: '§2.9 N8 — 같은 체크리스트를 점주 표면과 직원 표면이 따로 셌다',
    a: { screen: 'A-OPS', re: /([\d,]+)\s*\/\s*[\d,]+\s*(?:항목\s*)?완료/ },
    b: { screen: 'A-SCHK', re: /([\d,]+)\s*\/\s*[\d,]+\s*(?:항목\s*)?완료/ } },
];

/* 복식부기가 무너지는 유일한 길을 막는다 — 재계산이 검사 대상(Q.*)을 부르면 검사는 공허해진다. */
function assertDoubleEntry() {
  for (const p of DERIVED_A) {
    if (/\bQ\s*\./.test(p.calc))
      throw new Error(`${p.id} 의 재계산이 Q.* 를 부른다 — 검사 대상으로 기댓값을 만들면 그 검사는 공허하다`);
  }
}

/* ── 계측기 (페이지 안에 심는다) ──────────────────────────────────────────
 * 상호작용 검사는 왕복이 곧 비용이다(41화면 × 6프리셋 × 요소 N개).
 * 그래서 '저장 → 클릭 → 판정 → 복원'을 전부 페이지 안에서 한 바퀴에 돌리고,
 * Node 로는 판정 결과(불리언과 숫자)만 넘긴다. DOM 스냅샷 문자열은 절대 넘기지 않는다.
 */
async function installProbe(page) {
  await page.addInitScript(([TOGGLE_ACTS_IN, POISON_IN, SLOT_SEL_IN]) => {
    /* const 로 선언된 DB · Q 는 window 에 얹히지 않는다(전역 렉시컬 환경에만 산다).
       직접 eval 은 그 환경을 볼 수 있으므로, 이름 조회는 전부 이 문 하나로 통일한다. */
    const G = n => { try { return eval(n); } catch (e) { return undefined; } };
    window.__G = G;

    /* 오류를 페이지 안에서도 센다 — Playwright 쪽 리스너만으로는 '어느 요소를 눌렀을 때'
       났는지 귀속시킬 수 없다(클릭 루프가 페이지 안에서 돌기 때문이다). */
    window.__errs = [];
    const ce = console.error;
    console.error = function () { window.__errs.push('console: ' + [].map.call(arguments, String).join(' ')); return ce.apply(console, arguments); };
    window.addEventListener('error', e => window.__errs.push('pageerror: ' + ((e && e.message) || e)));
    window.addEventListener('unhandledrejection', e => window.__errs.push('rejection: ' + ((e.reason && e.reason.message) || e.reason)));

    /* ctx.ui 저장소. 계약 §5 는 수명만 정하고 전역 이름은 정하지 않았으므로 후보를 훑는다.
       **후보를 잘못 고르면 조용히 전부 틀어진다** — 실제로 그렇게 됐다. DB.ui 라는 그럴듯한
       객체가 있어서 그것을 집었는데 진짜 화면별 상태는 UISTATE 였고, 그 결과 복원이 UI 를
       되돌리지 못해 A-MARGIN 이 기간 칩이 눌린 채로 남았고 ⑥ 이 엉뚱한 레코드를 읽었다.
       그래서 이름을 훑되 **되돌리기가 실제로 되는지**(아래 복원 후 DOM 대조)로 검증한다.
       무엇을 찾았는지는 반드시 리포트에 남긴다. */
    window.__uiStore = () => {
      const st = G('ST'), db = G('DB');
      const cands = [['UISTATE', G('UISTATE')], ['UI', G('UI')], ['ST.ui', st && st.ui],
        ['window.__ui', window.__ui], ['DB.ui', db && db.ui]];
      for (const [name, obj] of cands) if (obj && typeof obj === 'object') return { name, obj };
      return null;
    };
    window.__uiVal = key => {
      const s = window.__uiStore(); if (!s) return { unknown: true };
      const st = G('ST'), cur = st && st.cur;
      const bag = (cur && s.obj[cur] && typeof s.obj[cur] === 'object') ? s.obj[cur] : s.obj;
      return { unknown: false, v: bag ? bag[key] : undefined };
    };

    window.__render = () => { const f = G('render'); if (typeof f === 'function') { f(); return true; } return false; };

    /* 클릭 전후를 비교할 지문. 화면 전이·스크롤·상태까지 한 번에 뜬다.
       DOM 은 #frameWrap 의 innerHTML 을 통째로 쓴다 — 셸이 매 렌더마다 이 자리를 새로 쓰므로
       같은 입력이면 같은 문자열이 나온다. 부분 비교(클래스·속성)로 줄이면 그 밖의 변화를 놓친다. */
    window.__snap = () => {
      const fw = document.getElementById('frameWrap'), st = G('ST');
      let state = '', domain = '';
      try {
        for (const [n, o, kind] of window.__ROOTS()) {
          const j = kind === 'data' ? JSON.stringify(o)
            : JSON.stringify(Object.keys(o).filter(k => typeof o[k] !== 'function').reduce((m, k) => (m[k] = o[k], m), {}));
          state += n + '=' + j + ';';
          /* domain = '어느 화면을 보고 있는가'를 뺀 상태. 액션이 정말 무언가를 바꿨는지 물으려면
             화면 커서(ST.cur)를 반드시 빼야 한다 — 한 요소가 data-act 와 data-go 를 같이 가지면
             액션이 조용히 실패해도 전이는 일어나 DOM 이 바뀌고, 그러면 DOM 대조만으로는
             '아무 일도 안 한 액션'이 영영 안 보인다(액션 이름 오타가 정확히 그 모양이다). */
          if (n === 'ST') { const c = Object.assign({}, o); delete c.cur; delete c.q; domain += n + '=' + JSON.stringify(c) + ';'; }
          else domain += n + '=' + JSON.stringify(o) + ';';
        }
      } catch (e) { state = domain = '<직렬화 불가>'; }
      return {
        html: fw ? fw.innerHTML : '',
        cur: st ? st.cur : null,
        hash: location.hash.slice(1),
        scroll: fw ? [...fw.querySelectorAll('*')].map(e => e.scrollTop + ',' + e.scrollLeft).join('|') : '',
        state, domain,
      };
    };

    /* 상태 격리. DB 는 세션 전체 수명이라(계약 §5) 한 번 승인한 카드는 다음 요소·다음 프리셋에서도
       계속 승인된 상태다. 그대로 두면 두 번째로 만난 승인 버튼은 '눌러도 안 바뀌는' 것처럼 보여
       멀쩡한 컨트롤이 죽은 컨트롤로 적힌다. 그래서 요소 하나마다 되돌린다.
       const 바인딩은 재대입할 수 없으므로 **객체 속성만 갈아끼운다**. */
    /* 상태 뿌리를 이름으로 열거하지 않고 한 곳에 적어 둔다. 하나라도 빠뜨리면 되돌리기가 새고,
       새는 복원은 '앞 요소가 남긴 자국'을 뒤 요소의 판정으로 둔갑시킨다.
       ST 는 통째로 되돌린다 — fold·nfold 는 화면이 건드리지 않으므로 덮어써도 손해가 없고,
       빠뜨렸다가 새는 쪽이 훨씬 비싸다.

       **'mixed' 뿌리가 이 검사의 생사를 갈랐다.** Act 는 메서드 뭉치처럼 보이지만 그 안에
       `_nonce`(caseId → 소비된 결정)라는 **화면에 안 그려지는 상태**를 들고 있다. 이걸 안 되돌리면
       스윕 앞부분에서 승인한 건이 영영 승인된 채로 남아, 뒤에서 같은 버튼을 눌렀을 때
       아무 일도 안 일어난다 — 그건 결함이 아니라 **단회성 nonce 가 제대로 동작하는 증거**인데
       하네스는 그것을 '죽은 컨트롤'로 적는다. 실제로 그렇게 적고 있었다.
       그렇다고 Act 를 통째로 갈아끼우면 JSON 왕복에서 메서드가 전부 사라져 앱이 죽는다.
       그래서 함수가 아닌 자기 속성(=데이터)만 골라 되돌린다. */
    /* 되돌릴 수 있는 데이터 속성만 고른다.
       **JSON 왕복에서 잃어버리는 것은 절대 만지면 안 된다.**
       두 번 데였다: 처음엔 Q.VALIDATORS(함수를 담은 객체)가, 그 다음엔 Q.RE_BIZNO(정규식)가
       JSON 왕복에서 빈 객체가 됐다. 비워진 VALIDATORS 는 canProceed 를 항상 {ok:true} 로 만들어
       **전제 미충족이라 비활성이어야 할 버튼을 활성 + data-act 로** 그리게 했고, 눌러도 아무 일이
       없으니 하네스는 그것을 '죽은 컨트롤'로 적었다. 화면 하나만 돌리면 초록인데 여러 화면을
       돌리면 붉었던 이유가 이것이다 — 첫 화면은 복원을 거치지 않기 때문이다.
       비워진 RE_BIZNO 는 아예 `.test is not a function` 으로 렌더를 죽였다(그건 차라리 정직하다).
       '함수인가'만 물어서는 정규식·Date·Map·Set·클래스 인스턴스를 전부 놓친다.
       그래서 **JSON 이 그대로 되살릴 수 있는 모양인가**를 묻는다 —
       원시값·배열·순수 객체만 통과시키고 나머지는 손대지 않는다. */
    const isPlainData = v => {
      const seen = new Set();
      const walk = (x, d) => {
        if (x === null || x === undefined) return true;
        const t = typeof x;
        if (t === 'string' || t === 'number' || t === 'boolean') return true;
        if (t !== 'object') return false;              // function · symbol · bigint
        if (d > 6 || seen.has(x)) return true;
        seen.add(x);
        if (Array.isArray(x)) return x.every(e => walk(e, d + 1));
        const proto = Object.getPrototypeOf(x);
        if (proto !== Object.prototype && proto !== null) return false;  // RegExp · Date · Map · Set · 인스턴스
        return Object.keys(x).every(k => walk(x[k], d + 1));
      };
      return walk(v, 0);
    };
    const survivesJSON = isPlainData;
    const dataKeys = o => Object.keys(o).filter(k => typeof o[k] !== 'function' && survivesJSON(o[k]));
    window.__ROOTS = () => {
      const ui = window.__uiStore();
      const rs = [['DB', G('DB'), 'data'], ['ST', G('ST'), 'data']];
      if (ui) rs.push([ui.name, ui.obj, 'data']);
      for (const n of ['Act', 'Q', 'Shell']) { const o = G(n); if (o && typeof o === 'object') rs.push([n, o, 'mixed']); }
      return rs.filter(([, o]) => o && typeof o === 'object');
    };
    const rootJSON = (o, kind) => {
      if (kind === 'data') return JSON.stringify(o);
      const p = {}; for (const k of dataKeys(o)) p[k] = o[k];
      return JSON.stringify(p);
    };
    window.__save = () => {
      const out = { roots: {}, hash: location.hash };
      for (const [n, o, kind] of window.__ROOTS()) {
        try { out.roots[n] = { kind, v: JSON.parse(rootJSON(o, kind)) }; } catch (e) { out.roots[n] = null; }
      }
      return out;
    };
    window.__restore = s => {
      for (const [n, o, kind] of window.__ROOTS()) {
        const rec = s.roots[n]; if (!rec) continue;
        const v = JSON.parse(JSON.stringify(rec.v));
        if (kind === 'data') {
          for (const k of Object.keys(o)) delete o[k];
          Object.assign(o, v);
        } else {
          /* 데이터 속성만 손댄다. 스윕 중 새로 생긴 데이터 키는 지우고, 메서드는 건드리지 않는다. */
          for (const k of dataKeys(o)) if (!(k in v)) delete o[k];
          Object.assign(o, v);
        }
      }
      if (location.hash !== s.hash) history.replaceState(null, '', s.hash || location.pathname);
      window.__render();
      return true;
    };

    /* 요소의 이름표. 결함을 적을 때 화면 ID · 선택자 · 라벨이 같이 없으면 사람이 못 찾아간다. */
    const ATTRS = ['data-act', 'data-arg', 'data-go', 'data-ui', 'data-val', 'data-field', 'data-gate'];
    window.__meta = el => {
      const cls = (el.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean).slice(0, 2).join('.');
      const at = ATTRS.filter(a => el.hasAttribute(a)).map(a => `${a}="${el.getAttribute(a)}"`).join(' ');
      const o = { sel: el.tagName.toLowerCase() + (cls ? '.' + cls : '') + (at ? `[${at}]` : ''),
        label: (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40) };
      for (const a of ATTRS) if (el.hasAttribute(a)) o[a.slice(5)] = el.getAttribute(a);
      return o;
    };

    window.__SEL = '[data-act],[data-go],[data-ui],[data-field],[data-gate]';
    /* 목록은 Node 쪽 상수 하나에서만 온다 — 페이지에 또 적어 두면 둘이 갈라져도 아무도 모른다 */
    window.__TOGGLE_ACTS = TOGGLE_ACTS_IN;

    /* ①② 본체 — 한 화면의 모든 상호작용 요소를 눌러 보고 전후를 비교한다.
       start 부터 이어서 도는 이유: 되돌리기가 샌 자리에서 멈추고 Node 가 페이지를 통째로
       재로드한 뒤 다음 번호부터 다시 부르기 위해서다. 새는 채로 계속 재면 그 뒤 요소의 판정이
       전부 앞 요소가 남긴 자국 위에서 내려진다 — '한 번 눌러 본 것'과 '죽어 있는 것'이 섞인다. */
    window.__interact = (start) => {
      const root = document.getElementById('frameWrap');
      if (!root) return { error: '#frameWrap 를 찾지 못했다' };
      const SEL = window.__SEL;
      const n = root.querySelectorAll(SEL).length;
      const base = window.__save();
      const st = G('ST');
      const items = [];
      for (let i = start | 0; i < n; i++) {
        /* 요소를 매번 색인으로 다시 찾는다 — 앞 클릭이 전체 재렌더를 일으키면
           처음에 모아 둔 참조는 문서에서 떨어져 나간 시체가 된다. */
        let el = root.querySelectorAll(SEL)[i];
        if (!el) { items.push({ i, gone: true }); continue; }
        const m = window.__meta(el);
        const it = Object.assign({ i }, m);

        const rects = el.getClientRects();
        if (!rects.length) { it.shown = false; items.push(it); continue; }   // display:none 은 '상태'지 결함이 아니다
        it.shown = true;
        /* 시트 안쪽인가. 모달이 배경을 막는 것은 정상이지만, **시트 안쪽 컨트롤은 반드시 눌려야 한다** —
           그게 시트를 띄운 화면에서 진짜로 물어야 할 질문이고, 배경 면제가 그 질문까지 덮으면 안 된다. */
        it.inSheet = !!el.closest('.sheet');
        /* 요소를 보이게 굴리되 **기기 프레임 바깥은 절대 굴리지 않는다.**
           scrollIntoView 는 조상을 전부 굴리므로 #center 까지 움직여 기기 프레임을 셸 헤더 밑으로
           밀어 넣는다. 그러면 멀쩡한 버튼이 '#top 에 덮였다'로 적힌다 — 실제로 그렇게 났다.
           프레임은 배율 1 로 뷰포트에 통째로 들어와 있으므로(위에서 확인한다) 바깥은 굴릴 이유가 없다.
           그래서 nearest 로 최소한만 굴린 뒤 바깥 스크롤은 원래 자리로 되돌린다. */
        const c0 = document.getElementById('center'), se = document.scrollingElement;
        const keep = { c: c0 ? [c0.scrollTop, c0.scrollLeft] : null, s: se ? [se.scrollTop, se.scrollLeft] : null };
        if (el.scrollIntoView) el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        if (c0 && keep.c) { c0.scrollTop = keep.c[0]; c0.scrollLeft = keep.c[1]; }
        if (se && keep.s) { se.scrollTop = keep.s[0]; se.scrollLeft = keep.s[1]; }
        const r = el.getBoundingClientRect();
        it.w = +r.width.toFixed(1); it.h = +r.height.toFixed(1);
        it.tooSmall = r.width < 4 || r.height < 4;

        /* 히트 테스트를 먼저 한다 — el.click() 은 다른 요소가 위에 덮여 있어도 그냥 먹는다.
           덮여서 사람이 누를 수 없는 버튼을 '클릭된다'고 적으면 그건 검사가 아니라 위안이다.
           다만 **한 점만 찍으면 안 된다.** 두 줄로 흐른 인라인 요소는 경계상자의 중심이 두 줄 사이
           빈 틈에 떨어져 부모가 잡히고, 멀쩡한 링크가 '가려짐'으로 적힌다(A-OCR 의 <b> 가 그랬다).
           사람은 요소의 아무 데나 누를 수 있으므로 **줄상자마다 중심을 찍어 하나라도 닿으면 닿는 것**이다. */
        const pts = [];
        /* 줄상자는 스크롤 뒤에 다시 읽는다 — 굴리기 전 좌표로 찍으면 엉뚱한 자리를 두드린다 */
        for (const rc of [...el.getClientRects()].slice(0, 4)) pts.push([(rc.left + rc.right) / 2, (rc.top + rc.bottom) / 2]);
        pts.push([r.left + Math.min(8, r.width / 2), r.top + Math.min(8, r.height / 2)]);
        /* 변수명을 hitEl 로 둔다. `top` 은 window.top 과 같은 이름이라, 어느 경로로든 지역 변수가
           비면 전역 프레임 객체가 조용히 그 자리를 메운다 — 이름 하나로 열리는 함정은 안 여는 게 맞다.
           elementFromPoint 는 좌표가 뷰포트 밖이면 null 을 준다. 그 경우는 '닿지 않는다'로 명시한다. */
        let hitEl = null, blocker = null, offscreen = 0;
        for (const [px, py] of pts) {
          if (px < 0 || py < 0 || px > innerWidth || py > innerHeight) { offscreen++; continue; }
          const t = document.elementFromPoint(px, py);
          if (!t) { offscreen++; continue; }
          if (t === el || el.contains(t)) { hitEl = t; break; }
          if (!blocker) blocker = t;
        }
        it.hit = !!hitEl;
        if (offscreen) it.offscreenProbes = offscreen;
        if (!it.hit) {
          it.coveredBy = blocker ? (blocker.id ? '#' + blocker.id : blocker.tagName.toLowerCase() + (blocker.className ? '.' + String(blocker.className).split(/\s+/)[0] : ''))
            : (offscreen ? `없음(탐침 ${offscreen}점이 뷰포트 밖)` : '없음');
          /* 모달이 덮은 것은 결함이 아니라 설계다 — 스크림의 일이 바로 '뒤를 막는 것'이다.
             그러나 면제를 넓게 주면 시트를 띄운 화면 전체가 검사에서 빠져나간다. 그래서
             **덮인 쪽이 시트 밖일 때만** 면제한다 — 시트 안에서 형제에게 덮인 버튼은 진짜 결함이다. */
          it.behindModal = !!(blocker && blocker.closest('.sheet,.scrim')) && !el.closest('.sheet');
          /* 누를 수 없는 것은 ② 의 판정 대상이 아니다. 억지로 el.click() 을 먹여 '살아 있다'고 적으면
             사용자가 닿지도 못하는 컨트롤에 합격 도장을 찍는 셈이다. */
          items.push(it); continue;
        }

        /* ② 의 판정 대상은 '무언가 하기로 선언한 것'뿐이다.
           - data-field 는 눌러도 안 바뀌는 게 정상이다(타이핑이 본업이라 ③ 이 따로 본다).
           - data-gate 만 붙은 요소는 권한 선언일 뿐 액션이 아니다. */
        const actionable = el.hasAttribute('data-act') || el.hasAttribute('data-go') || el.hasAttribute('data-ui');
        it.actionable = actionable;
        if (!actionable) { items.push(it); continue; }

        /* 위양성 차단 1 — 이미 그 값인 칩·세그먼트. 누른 값이 지금 값과 같으면
           아무것도 안 바뀌는 것이 정상이다(선택된 탭을 다시 누르는 것과 같다).
           **저장된 값만 보면 안 된다.** 기본 선택은 보통 상태를 안 쓰고 index 0 을 칠하는 식이라
           ui[key] 는 undefined 인데 화면에는 이미 선택돼 있다 — 그 칩을 누르면 상태(키가 생긴다)는
           바뀌고 그림은 그대로라, 저장값만 보는 가드는 멀쩡한 칩을 결함으로 적는다(실제로 그랬다).
           그래서 **사용자에게 이미 선택돼 보이는가**(on·sel·aria-selected)를 같이 본다.
           이 면제는 값을 고르는 컨트롤(data-ui+data-val)에만 준다 — 토글(uiToggle)은 눌렀으면
           반드시 뒤집혀야 하므로 선택돼 있다고 봐줄 이유가 없다. */
        if (el.hasAttribute('data-ui') && el.hasAttribute('data-val')) {
          const cur = window.__uiVal(el.getAttribute('data-ui'));
          const looksSelected = el.matches('.on,.sel,.active,[aria-selected="true"],[aria-checked="true"]');
          if (!cur.unknown && String(cur.v) === String(el.getAttribute('data-val'))) {
            it.skip = '이미 그 값 — 무변화가 정상'; items.push(it); continue;
          }
          if (looksSelected) { it.skip = '이미 선택돼 보이는 칩 — 무변화가 정상'; items.push(it); continue; }
          if (cur.unknown) it.uiStoreUnknown = true;   // 가드가 꺼져 있음을 리포트에 남긴다
        }
        /* 위양성 차단 2 — 지금 화면으로 가는 자기 링크. 쿼리가 붙으면 얘기가 다르므로 정확히 같을 때만. */
        if (el.hasAttribute('data-go') && !el.hasAttribute('data-act')
            && st && el.getAttribute('data-go') === st.cur) {
          it.skip = '현재 화면으로 가는 자기 링크'; items.push(it); continue;
        }

        /* **'아무 일도 안 일어났다' 와 '일어나면 안 되는 게 정확히 안 일어났다' 는 겉보기가 같다.**
           둘을 가르는 유일한 신호는 **누를 때 그 컨트롤이 비활성이었는가** 다.
           비활성이면 애초에 ② 의 판정 대상이 아니고(전제 미충족을 제품이 올바로 막은 것),
           활성인데 아무 일도 없을 때만 결함이다.
           그리고 이 신호는 반드시 **클릭 직전**에 읽어야 한다 — 열거 시점에 읽어 두면 그 사이의
           재렌더로 상태가 뒤바뀐 채 판정하게 된다. 조용히 빼지 않고 사유별로 세어 남긴다. */
        const inert = el.disabled === true || el.hasAttribute('disabled')
          || el.getAttribute('aria-disabled') === 'true'
          || getComputedStyle(el).pointerEvents === 'none';
        it.cls = el.getAttribute('class') || '';
        it.inertAtClick = inert;
        if (inert) { it.skip = '누를 때 비활성이었다 — 전제 미충족을 제품이 막은 것이므로 판정 대상 아님'; items.push(it); continue; }

        window.__errs.length = 0;
        const b = window.__snap();
        /* 실제로 손가락이 닿는 자리(hitEl)에 이벤트를 올린다. el 에 직접 먹이면 위임이 closest() 로
           찾아 올라오는 경로를 건너뛰어, '자식만 눌리는' 배선 실수를 못 본다.
           **다만 hitEl 이 HTMLElement 라는 보장이 없다** — 아이콘이 있는 버튼은 elementFromPoint 가
           <svg>·<path> 를 돌려주고 SVGElement 에는 .click() 이 없다. 그걸 모르고 부르면
           `click is not a function` 예외가 나고, 클릭이 아예 안 일어난 채 '죽은 컨트롤'로 적힌다.
           탭바(.tb)에서만 났던 것은 좌표 탓이 아니라 **탭바에만 SVG 아이콘이 있어서**였다.
           그럴 때는 같은 자리에 진짜 마우스 이벤트를 올려 보낸다 — 버블링 경로는 똑같다. */
        try {
          if (typeof hitEl.click === 'function') hitEl.click();
          else hitEl.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
        } catch (e) { it.threw = String((e && e.message) || e); }
        const a = window.__snap();
        it.errs = window.__errs.slice(0, 3);

        it.domSame = a.html === b.html;
        it.scrollSame = a.scroll === b.scroll;
        it.moved = a.cur !== b.cur || a.hash !== b.hash;
        it.stateSame = a.state === b.state;

        /* 판정. 계약 §6-2 는 'DOM 동일 + 전이 없음' 을 결함으로 정한다.
           여기서는 한 칸 더 조인다 — **전이가 있었는데도 그림이 그대로면 사용자에겐 똑같이 죽은 것이다.**
           (재렌더를 빠뜨린 판이 정확히 그 모양이 된다: 상태만 바뀌고 화면은 그대로.)
           그래서 그림이 안 바뀌었으면 전부 결함으로 잡고, 이유만 둘로 갈라 적는다. */
        if (it.domSame && it.scrollSame) {
          it.dead = true;
          it.why = it.stateSame && !it.moved
            ? '죽은 컨트롤 — 화면도 상태도 그대로다 (그려만 놓은 것)'
            : '보이지 않는 효과 — 상태는 바뀌었는데 화면이 그대로다 (재렌더 누락)';
        }
        /* 액션이 전이 뒤에 숨는 자리. 계약 §1 은 한 요소가 data-act 와 data-go 를 같이 갖는 것을
           허용하고 '액션 먼저, 전이 나중'으로 정한다. 그래서 액션이 조용히 실패해도 전이는 일어나
           화면이 바뀌고, 사용자는 처리된 줄 안다 — DOM 대조로는 절대 안 잡히는 구멍이다.
           도메인 상태(화면 커서를 뺀 것)가 그대로면 그 액션은 아무 일도 하지 않은 것이다. */
        if (el.hasAttribute('data-act') && a.domain === b.domain) it.actInert = true;

        /* 다음 요소를 위해 되돌린다.
           **그림만 대조하면 안 된다.** Act._nonce 처럼 화면에 안 그려지는 상태는 되돌아오지 않아도
           DOM 은 멀쩡히 같아서, 그림만 보는 확인은 '복원 성공'이라고 답한다. 실제로 그 구멍으로
           소비된 nonce 가 스윕 내내 남아 멀쩡한 승인 버튼이 죽은 컨트롤로 적혔다.
           그래서 상태 지문까지 같아야 복원으로 인정하고, 아니면 그 자리에서 멈춘다. */
        window.__restore(base);
        const back = window.__snap();
        it.restored = back.html === b.html && back.state === b.state;
        items.push(it);
        if (!it.restored) {
          /* 무엇이 안 돌아왔는지를 남긴다. 'A-PASS 에서 재로드 8회'만 적어 두면 다음 사람은
             하네스가 느린 줄만 알고 원인은 영영 모른다. 되돌릴 수 없는 상태가 어디에 있는지는
             제품에 대한 정보이기도 하다. */
          const d = (x, y) => { let k = 0; while (k < x.length && x[k] === y[k]) k++;
            return { at: k, before: x.slice(Math.max(0, k - 70), k + 70), after: y.slice(Math.max(0, k - 70), k + 70) }; };
          it.leakDiff = back.state !== b.state ? { kind: 'state', ...d(b.state, back.state) }
            : { kind: 'html', ...d(b.html, back.html) };
          return { count: n, items, leakedAt: i, uiStore: (window.__uiStore() || {}).name || null };
        }
      }
      window.__restore(base);
      const store = window.__uiStore();
      return { count: n, items, leakedAt: null, uiStore: store ? store.name : null };
    };

    /* ⑦ 선택 상태 반영 ─────────────────────────────────────────────────────
     * ② 가 절대 못 잡는 결함 계열이 있다. 칩을 눌러 목록은 제대로 걸러졌는데
     * **눌린 칩에 선택 표시가 안 켜지는** 경우다. DOM 은 확실히 바뀌었으니(목록이 7행 → 1행)
     * 빈 상호작용 검사는 통과시킨다. 그런데 사용자에게는 "필터는 됐는데 내가 뭘 눌렀는지
     * 모르겠는" 화면이다. 실제로 `data-val` 이 문자열('1')인데 `i===onIdx` 로 숫자와 엄격
     * 비교해 모든 칩·세그먼트에서 한꺼번에 났다.
     *
     * 판정은 **클래스 이름으로 하지 않는다.** 화면마다 on·sel·active 로 제각각이고, 이름을 박아
     * 두면 이름만 바꿔도 검사가 무력해진다. 대신 형제들과 **계산된 스타일이 실제로 다른가**를 본다.
     * 규칙 하나로 0개와 2개 이상을 동시에 잡는다:
     *   "한 그룹에서 방금 누른 요소의 겉모습 지문은 그 그룹 안에서 유일해야 한다."
     *   - 아무것도 안 켜지면 지문이 형제와 같아진다 → 유일하지 않다 (0개 선택)
     *   - 이전 선택이 안 풀리면 그 형제와 지문이 같아진다 → 유일하지 않다 (2개 이상)
     * 글리프(◉/○)로 선택을 표시하는 라디오도 있으므로, 선두 글리프 한 글자를 지문에 넣는다 —
     * 라벨 전체를 넣으면 글자가 다른 것만으로 전부 유일해져 검사가 공허해진다.
     */
    const SELGLYPH = /^\s*([●○◉◯✓✔☑☐□■◆◇★☆•·]) ?/;
    const ANYGLYPH = /[●○◉◯✓✔☑☐□■]/;
    /* 겉모습 지문. 요소 자신뿐 아니라 **직계 자식의 칠**까지 넣는다 — 체크박스·스위치는 표시가
       부모가 아니라 안쪽 상자(.cbx·.sw)에 있어서, 부모만 보면 켜고 꺼도 지문이 그대로다.
       자식의 '글자'는 넣지 않는다. 넣으면 라벨이 다른 것만으로 형제가 전부 유일해져 검사가 공허해진다. */
    window.__sig = el => {
      const c = getComputedStyle(el);
      const g = (el.textContent || '').match(SELGLYPH);
      const kids = [...el.children].slice(0, 4).map(k => {
        const kc = getComputedStyle(k);
        return [kc.backgroundColor, kc.borderTopColor, kc.color, kc.opacity, kc.transform].join(',');
      }).join(';');
      return [c.backgroundColor, c.borderTopColor, c.borderTopWidth, c.borderBottomColor, c.color,
        c.fontWeight, c.boxShadow, c.outlineColor, c.outlineWidth, c.opacity, c.textDecorationLine,
        g ? g[1] : '', kids].join('|');
    };
    /* 이 컨트롤이 켜짐/꺼짐 표시자를 달고 있는가. 표시자가 없는 토글(패널 펼치기 따위)은
       자기 겉모습이 안 변하는 것이 정상이므로 ⑦ 에서 물을 것이 없다 — 그건 ② 가 본다. */
    window.__hasIndicator = el => ANYGLYPH.test(el.textContent || '');
    /* 내용 지문 — 화면 글자에서 **선택 표시 글리프만** 걷어낸 것.
       라디오는 ◉/○ 로 선택을 알리므로 그대로 두면 '글자가 바뀌었다'가 늘 참이 되어 검사가 공허해진다.
       반대로 class 로만 선택을 알리는 칩은 글리프가 없으니 이 정규화가 아무 영향을 주지 않는다. */
    window.__content = () => {
      const r = document.querySelector('#frameWrap .scr') || document.getElementById('frameWrap');
      if (!r) return '';
      return (r.innerText || r.textContent || '').replace(/[●○◉◯✓✔☑☐□■]/g, '').replace(/\s+/g, ' ').trim();
    };
    window.__selection = () => {
      const root = document.getElementById('frameWrap');
      if (!root) return { error: '#frameWrap 를 찾지 못했다' };
      const all = [...root.querySelectorAll('[data-ui][data-val]')];
      const groups = {};
      for (const el of all) {
        if (!el.getClientRects().length) continue;
        const k = el.getAttribute('data-ui');
        (groups[k] = groups[k] || []).push(el);
      }
      const out = [];
      const base = window.__save();
      for (const key of Object.keys(groups)) {
        if (groups[key].length < 2) continue;   // 형제가 없으면 '형제와 다른가'를 물을 수 없다
        const size = groups[key].length;
        const g = { key, size, members: groups[key].map(e => (e.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 20)), bad: [] };
        const t2 = [];
        for (let j = 0; j < size; j++) {
          /* 요소는 매번 다시 찾는다 — 클릭이 전체 재렌더를 일으키면 앞서 모은 참조는 시체가 된다 */
          const fresh = () => [...root.querySelectorAll(`[data-ui="${key}"][data-val]`)].filter(e => e.getClientRects().length);
          let ms = fresh();
          if (ms.length !== size) { g.bad.push(`누른 뒤 그룹 크기가 ${size}→${ms.length} 로 바뀌어 대조할 수 없다`); break; }
          const el = ms[j];
          const label = (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 20);
          const val = el.getAttribute('data-val');
          /* 이미 고른 값을 다시 누르는 것은 아무것도 안 바뀌는 게 정상이다 — 선택된 탭을 또 누르는 것과 같다.
             기본 선택(대개 index 0)이 여기 걸리므로 빼지 않으면 그룹마다 한 건씩 거짓 결함이 난다.
             선택 여부는 클래스와 **선두 선택 글리프(◉·●·☑)** 둘 다로 본다 — 라디오는 글자로 알린다. */
          const wasOn = el.matches('.on,.sel,.active,[aria-selected="true"],[aria-checked="true"]')
            || /^\s*[●◉☑✔✓■]/.test(el.textContent || '');
          const before = ms.map(window.__sig);
          const contentBefore = window.__content();
          const st0 = G('ST'), cur0 = st0 ? st0.cur : null;
          el.click();
          const cur1 = st0 ? st0.cur : null;
          /* 고르면서 동시에 화면을 넘기는 컨트롤(data-ui + data-go)이 있다.
             떠난 화면의 선택 표시는 볼 수가 없으므로 여기서 물을 것이 없다 — 결함이 아니라
             판정 불가다. 이걸 결함으로 적으면 A-LOGIN 의 소셜 로그인 4개처럼 멀쩡한 컨트롤이
             전부 붉게 뜬다(실제로 32건이 그렇게 떴다). 대신 건너뛴 사실은 반드시 남긴다. */
          if (cur1 !== cur0) { (g.skipped = g.skipped || []).push(`${label}: 전이(${cur0}→${cur1})가 일어나 선택 표시를 볼 수 없다`); window.__restore(base); continue; }
          ms = fresh();
          if (ms.length !== size) { g.bad.push(`"${label}" 를 누르자 그룹 크기가 ${size}→${ms.length} 로 바뀌었다`); window.__restore(base); continue; }
          g.judged = (g.judged || 0) + 1;
          /* **고른 값이 내용에 반영됐는가.** ⑦ 의 나머지는 '선택 표시가 켜졌는가'만 보고,
             ② 는 칩 자신의 class 가 바뀌면 DOM 이 달라졌다고 보고 통과시킨다. 그래서
             "칩은 하이라이트되는데 목록은 안 걸러지는" 상태를 아무도 안 묻고 있었다
             (Q.notifList 를 무력화해도 하네스 출력이 바이트 단위로 같았다).
             지문은 **화면 전체 글자에서 선택 글리프만 걷어낸 것**으로 잡는다.
             그룹 자체를 통째로 빼면 안 된다 — A-BIZ 의 경로 A/B 처럼 **고른 카드 안에**
             내용이 들어 있는 화면에서는 증거까지 같이 지워져 멀쩡한 컨트롤이 붉게 뜬다. */
          const after = ms.map(window.__sig);
          const contentAfter = window.__content();
          if (wasOn) { g.alreadyOnSkipped = (g.alreadyOnSkipped || 0) + 1; }
          else t2.push({ label, val, changed: contentAfter !== contentBefore });
          const mine = after[j];
          const same = after.map((s, k) => (k !== j && s === mine ? k : -1)).filter(k => k >= 0);
          if (same.length) {
            g.bad.push(same.length === size - 1
              ? `"${label}"(data-val=${val}) 를 눌러도 선택 표시가 하나도 안 켜진다 — 그룹 ${size}개의 겉모습이 전부 같다`
              : `"${label}"(data-val=${val}) 를 누른 뒤 선택이 ${same.length + 1}개다 — 이전 선택이 안 풀린다 (같이 켜진 것: ${same.map(k => g.members[k]).join(' · ')})`);
          }
          if (!g.bad.length && before[j] === after[j] && same.length === 0) {
            /* 지문이 유일한데 클릭 전후로 변하지 않았다면 이미 선택돼 있던 자리다 — 정상이다 */
            g.alreadyOn = (g.alreadyOn || []).concat(label);
          }
          window.__restore(base);
        }
        /* 그룹 전체 판정: 새로 고른 멤버 중 **내용을 하나도 안 바꾼 것**이 있으면 적는다.
           이미 선택돼 있던 멤버와 전이가 일어난 멤버는 위에서 이미 건너뛰었다. */
        g.contentJudged = t2.length;
        for (const x of t2) {
          if (!x.changed) g.bad.push(`"${x.label}"(data-val=${x.val}) 를 골라도 화면 내용이 한 글자도 안 바뀐다 — 선택만 되고 아무것도 거르지 않는다`);
        }
        out.push(g);
      }

      /* ⑦-2 토글 — 체크박스·스위치는 형제가 없으므로 '그룹 안에서 유일한가'를 물을 수 없다.
         대신 **자기 자신이 눌리기 전후로 달라 보이는가**를 묻는다.
         이 계열이 정확히 CHK() 의 결함이었다: 기본값이 켜짐인 항목은 상태를 `!ui[key]` 로
         뒤집는 순간 `!undefined === true` 가 돼 **영원히 안 꺼진다.** 눌리기는 하고
         data-val 이 DOM 에서 바뀌므로 ② 의 DOM 대조는 통과한다 — 사용자만 아무 변화를 못 본다.
         uiToggle 은 계약상 ctx.ui 를 뒤집는 순수 토글이므로 두 번 누르면 제자리로 와야 한다.
         toggle·check 는 도메인 액션이라 한 방향일 수 있어 왕복은 묻지 않는다. */
      const toggles = [];
      for (const act of (window.__TOGGLE_ACTS || ['uiToggle'])) {
        const sel = `[data-act="${act}"]`;
        const n = root.querySelectorAll(sel).length;
        for (let i = 0; i < n; i++) {
          const at = () => [...root.querySelectorAll(sel)][i];
          let el = at();
          if (!el || !el.getClientRects().length) continue;
          const label = (el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 26);
          const t = { act, label, arg: el.getAttribute('data-arg'), bad: [] };
          /* 토글에서는 **글자 변화도 '보이는 변화'로 친다.** 체크리스트 항목은 체크 표시가 아니라
             라벨이 '재확인' → '✅ 통과' 로 바뀌어 상태를 알린다 — 그것도 사용자는 분명히 본다.
             (그룹 판정에서는 글자를 빼야 한다. 라벨이 다르다는 이유만으로 형제가 전부 유일해져
             '하나만 선택됐는가'가 공허해지기 때문이다. 같은 지문을 두 곳에 그대로 쓰면 안 되는 이유다.) */
          const txt = e => (e.textContent || '').replace(/\s+/g, ' ').trim();
          const s0 = window.__sig(el), ind0 = window.__hasIndicator(el), x0 = txt(el);
          el.click();
          el = at();
          if (!el) { t.bad.push(`"${label}" 를 누르자 요소가 사라졌다`); toggles.push(t); window.__restore(base); continue; }
          const s1 = window.__sig(el), ind1 = window.__hasIndicator(el), x1 = txt(el);
          t.flipped = s1 !== s0 || x1 !== x0;
          t.indicator = ind0 || ind1;
          /* 표시자가 없는 토글은 자기 모습이 안 변하는 것이 정상이다(패널을 펼치는 종류).
             그런 것까지 결함으로 적으면 A-LITE '샘플 보기' 같은 멀쩡한 컨트롤이 붉게 뜬다.
             표시자를 달고 있는데 안 바뀌는 것만 결함이다 — 그게 CHK 결함의 모양이다. */
          if (!t.flipped && !t.indicator) { t.skip = '켜짐/꺼짐 표시자가 없는 토글 — 겉모습으로 판정할 수 없다'; toggles.push(t); window.__restore(base); continue; }
          if (!t.flipped) t.bad.push(`"${label}"(${act} · ${t.arg}) 를 눌러도 겉모습이 그대로다 — 켜짐/꺼짐이 사용자에게 안 보인다`);
          else if (act === 'uiToggle') {
            el.click();
            const back = at();
            const s2 = back ? window.__sig(back) : null, x2 = back ? txt(back) : null;
            t.returned = s2 === s0 && x2 === x0;
            if (!t.returned) t.bad.push(`"${label}" 를 두 번 눌러도 원래 모습으로 돌아오지 않는다 (uiToggle 은 뒤집기다)`);
          }
          toggles.push(t);
          window.__restore(base);
        }
      }

      window.__restore(base);
      return { groups: out, toggles };
    };

    /* ④ 데이터 슬롯 무결성 */
    window.__slots = () => {
      const root = document.querySelector('#frameWrap .scr') || document.getElementById('frameWrap');
      if (!root) return { error: '화면 루트를 찾지 못했다' };
      const text = (root.innerText || root.textContent || '').replace(/ /g, ' ');
      const poison = [];
      for (const p of POISON_IN) {
        let k = -1;
        while ((k = text.indexOf(p, k + 1)) >= 0) {
          poison.push({ token: p, at: k, around: text.slice(Math.max(0, k - 40), k + p.length + 40).replace(/\s+/g, ' ').trim() });
          if (poison.length > 30) break;
        }
      }
      /* 빈 슬롯 — 값이 들어앉아야 할 잎이 비었거나 맨 '—' 만 남은 자리.
         보이지 않는 자리는 제외한다(사용자가 볼 수 없는 것은 빈 슬롯이 아니라 안 쓰는 슬롯이다). */
      const empty = [];
      for (const e of root.querySelectorAll(SLOT_SEL_IN)) {
        if (e.querySelector('*')) continue;
        if (!e.getClientRects().length) continue;
        const t = (e.textContent || '').trim();
        if (t === '' || /^[—–\-]+$/.test(t)) {
          const par = e.parentElement;
          empty.push({ sel: e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(/\s+/)[0] : ''),
            text: t, around: ((par && par.textContent) || '').replace(/\s+/g, ' ').trim().slice(0, 60) });
        }
        if (empty.length > 30) break;
      }
      /* SLOT_SEL 은 제품 마크업 어휘(.num·.val…)의 사본이다. 클래스가 개편되면 이 검사는
         '아무것도 안 걸리는 초록'이 된다 — 검사가 강해서가 아니라 볼 게 없어서. 그래서 몇 개를
         실제로 훑었는지 세어 남긴다. 이 수가 갑자기 0으로 떨어지면 선택자가 낡은 것이다. */
      return { poison, empty, len: text.length, slots: root.querySelectorAll(SLOT_SEL_IN).length };
    };

    /* 알림 배지는 글자가 아니라 DOM 으로 읽는다. 한때 `🔔 7` 이라 정규식으로 집었는데
       아이콘이 SVG 로 바뀌자(ico('bell')) innerText 에서 글리프가 사라져 '표시값을 못 찾음'이 됐다.
       배지의 신원은 그림이 아니라 **알림함으로 가는 링크**다. 그걸로 찾으면 아이콘을 또 바꿔도 버틴다. */
    window.__badge = () => {
      const root = document.getElementById('frameWrap'); if (!root) return null;
      for (const sel of ['.rgt[data-go="A-NOTIF"]', '.act[data-go="A-NOTIF"]', '[data-go="A-NOTIF"]']) {
        const el = root.querySelector(sel); if (!el) continue;
        const m = (el.textContent || '').match(/(\d[\d,]*)/);
        if (m) return Number(m[1].replace(/,/g, ''));
      }
      return null;
    };

    window.__text = () => {
      const r = document.querySelector('#frameWrap .scr') || document.getElementById('frameWrap');
      return r ? (r.innerText || r.textContent || '').replace(/\s+/g, ' ') : '';
    };

    /* ⑤ 오프라인 게이트 — 화면 하나치 */
    /* 온라인 상태에서 이미 비활성인 게이트 요소를 먼저 적어 둔다.
       그런 버튼은 **오프라인이라서가 아니라 전제조건이 안 채워져서** 막힌 것이고, 제품은 그때
       더 구체적인 이유(예: '생년월일과 성별을 입력해주세요')를 보여주는 것이 옳다.
       그걸 두고 "왜 막혔는지 온라인 관련 문구가 없다"고 적으면, 정확히 옳게 동작하는 화면을
       결함으로 부르는 셈이다. 오프라인 이유를 요구할 대상은 **온라인에선 멀쩡했던 것**뿐이다. */
    window.__gatesDisabledWhenOnline = () => {
      const root = document.getElementById('frameWrap'); if (!root) return [];
      return [...root.querySelectorAll('[data-gate="online"]')]
        .map((el, i) => ((el.disabled === true || el.hasAttribute('disabled')
          || el.getAttribute('aria-disabled') === 'true') ? i : -1)).filter(i => i >= 0);
    };
    window.__gates = (preDisabled) => {
      const root = document.getElementById('frameWrap');
      if (!root) return { error: '#frameWrap 를 찾지 못했다' };
      const out = [];
      const pre = new Set(preDisabled || []);
      const els = [...root.querySelectorAll('[data-gate="online"]')];
      for (let gi = 0; gi < els.length; gi++) {
        const el = els[gi];
        const it = window.__meta(el);
        if (!el.getClientRects().length) { it.shown = false; out.push(it); continue; }
        it.shown = true;
        it.preBlocked = pre.has(gi);   // 온라인에서도 막혀 있던 것 = 전제 미충족
        /* 비활성 판정은 '보이는 회색'이 아니라 **정말 못 누르는가**로 한다.
           클래스만 붙고 disabled 가 없으면 사람은 누를 수 있고 검사만 초록이 된다. */
        it.disabled = el.disabled === true || el.hasAttribute('disabled')
          || el.getAttribute('aria-disabled') === 'true';
        /* 왜 막혔는지가 보여야 한다(계약 §3-2). 요소 자신 또는 가장 가까운 블록 안에서 찾고,
           그 문구가 실제로 보이는지(rect 가 있는지)까지 확인한다 — 숨겨 둔 문구는 이유가 아니다. */
        const scope = el.closest('.card,.sec,.row,.blk,.scr') || el;
        let reason = null;
        for (const c of [el, ...scope.querySelectorAll('*')]) {
          const t = (c.textContent || '').trim();
          if (!/온라인|오프라인|네트워크|연결|인터넷/.test(t)) continue;
          if (!c.getClientRects().length) continue;
          if (c.querySelector('*')) continue;      // 잎에서만 — 조상까지 세면 아무 문구나 걸린다
          reason = t.slice(0, 40); break;
        }
        it.reason = reason;
        /* 눌러도 상태가 안 바뀌는가.
           **합성 클릭을 아무 요소에나 쏘면 안 된다.** <button disabled> 는 브라우저가 클릭 자체를
           삼키므로 사용자는 절대 누를 수 없는데, dispatchEvent 는 그 방벽을 넘어간다 —
           그렇게 얻은 '상태가 바뀌었다'는 사용자가 할 수 없는 일을 결함으로 적는 것이다.
           그래서 갈라 쓴다: 폼 컨트롤은 disabled 가 곧 방벽이므로 위(it.disabled)로 충분하고,
           div·span 처럼 disabled 가 아무 의미 없는 요소만 합성 클릭으로 위임이 거절하는지 본다.
           그림만 회색인 가짜 게이트는 후자에서 잡힌다. */
        const native = /^(BUTTON|INPUT|SELECT|TEXTAREA|FIELDSET|OPTGROUP|OPTION)$/.test(el.tagName);
        it.nativeDisable = native;
        if (native) { it.mutated = false; it.mutateTest = 'disabled 속성이 방벽 — 합성 클릭 생략'; out.push(it); continue; }
        const b = window.__snap();
        try { el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window })); }
        catch (e) { it.threw = String((e && e.message) || e); }
        const a = window.__snap();
        it.mutated = a.state !== b.state || a.cur !== b.cur;
        it.mutateTest = '합성 클릭';
        out.push(it);
      }
      return { count: els.length, items: out };
    };

    /* ⑤ 큐 — 이 액션을 오프라인에서 누르면 syncQueue 가 늘어나는가 */
    window.__queueProbe = act => {
      const root = document.getElementById('frameWrap');
      const el = root && root.querySelector(`[data-act="${act}"]`);
      if (!el) return { found: false };
      const db = G('DB');
      const before = db && db.syncQueue ? db.syncQueue.length : null;
      const b = window.__snap();
      try { el.click(); } catch (e) { return { found: true, threw: String((e && e.message) || e) }; }
      const a = window.__snap();
      const after = db && db.syncQueue ? db.syncQueue.length : null;
      return { found: true, before, after, delta: (before == null || after == null) ? null : after - before,
        stateChanged: a.state !== b.state };
    };

    /* 기기 프레임 배율. 1 이 아니면 좌표계가 제품 px 이 아니므로 히트 테스트의 의미가 흐려진다. */
    window.__scale = () => {
      const d = document.querySelector('#frameWrap .device');
      if (!d) return null;
      try { return +new DOMMatrixReadOnly(getComputedStyle(d).transform).a.toFixed(4); } catch (e) { return null; }
    };
  }, [TOGGLE_ACTS, POISON, SLOT_SEL]);
}

/* ── ③ 입력 바인딩 — 진짜 키보드로 친다 ────────────────────────────────────
 * fill() 은 값만 꽂고 keydown 경로를 건너뛴다. 그러면 '타이핑할 때만 나는 결함'
 * (입력마다 전체 재렌더가 돌면서 커서를 끝으로 밀어 버리는 것)을 영영 못 본다.
 * 그 결함은 값만 보는 검사에는 완벽히 안 보인다 — 값은 멀쩡히 남기 때문이다.
 * 사람은 두 글자만 쳐도 알아채는데 검사는 평생 초록인, 전형적인 사각지대다.
 */
async function probeField(page, key, curScreen, otherScreen) {
  const sel = `#frameWrap [data-field="${key}"]`;
  const read = () => page.evaluate(s => {
    const el = document.querySelector(s);
    if (!el) return { missing: true };
    let start = null, end = null;
    try { start = el.selectionStart; end = el.selectionEnd; } catch (e) { /* number/email 계열은 던진다 */ }
    return { value: el.value != null ? el.value : (el.textContent || ''),
      start, end, focused: document.activeElement === el, tag: el.tagName.toLowerCase() };
  }, sel);

  /* 좌표를 잡을 때도 기기 프레임 바깥은 굴리지 않는다 — ①②와 같은 이유다(위 주석 참조).
     굴려 놓고 좌표를 재면 그 좌표가 셸 헤더 밑을 가리켜 엉뚱한 자리를 클릭하게 된다. */
  const box = await page.evaluate(s => {
    const el = document.querySelector(s); if (!el) return null;
    const c = document.getElementById('center'), se = document.scrollingElement;
    const k = { c: c ? [c.scrollTop, c.scrollLeft] : null, s: se ? [se.scrollTop, se.scrollLeft] : null };
    el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (c && k.c) { c.scrollTop = k.c[0]; c.scrollLeft = k.c[1]; }
    if (se && k.s) { se.scrollTop = k.s[0]; se.scrollLeft = k.s[1]; }
    const r = el.getBoundingClientRect();
    return { x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2, w: r.width, h: r.height };
  }, sel);
  const out = { key, screen: curScreen, bad: [] };
  if (!box) { out.bad.push('요소를 찾지 못했다'); return out; }
  out.box = { w: +box.w.toFixed(1), h: +box.h.toFixed(1) };
  if (box.w < MIN_SIZE || box.h < MIN_SIZE) { out.bad.push(`상자가 너무 작아 겨눌 수 없다 (${out.box.w}×${out.box.h})`); return out; }

  await page.mouse.click(box.x, box.y);
  await page.waitForTimeout(30);
  const focused = await read();
  out.tag = focused.tag;
  if (!focused.focused) out.bad.push('클릭해도 포커스가 들어오지 않는다');
  if (focused.start === null) out.bad.push(`커서 위치를 읽을 수 없는 입력이다 (<${focused.tag}> — selectionStart 없음)`);

  await page.keyboard.press('Control+a');
  await page.keyboard.press('Delete');
  await page.keyboard.type(TYPE_PROBE, { delay: 12 });
  await page.waitForTimeout(60);
  const typed = await read();
  out.typed = typed.value;
  if (typed.missing) { out.bad.push('타이핑 도중 요소가 사라졌다 (재렌더가 자리를 지우고 다시 만든다)'); return out; }
  if (typed.value !== TYPE_PROBE) out.bad.push(`친 글자가 남지 않았다 — 기대 "${TYPE_PROBE}" 실제 "${typed.value}"`);
  if (!typed.focused) out.bad.push('타이핑 뒤 포커스를 잃었다 — 재렌더가 포커스를 되돌려주지 않는다');

  /* 커서를 중간으로 옮긴 뒤 한 글자를 더 친다. 재렌더가 커서를 끝으로 밀면
     값은 맞는데 위치만 틀리므로, 값만 보는 검사로는 절대 안 잡힌다. */
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  const mid = await read();
  out.caretBeforeInsert = mid.start;
  await page.keyboard.type(TYPE_INSERT, { delay: 12 });
  await page.waitForTimeout(60);
  const ins = await read();
  const wantVal = TYPE_PROBE.slice(0, 2) + TYPE_INSERT + TYPE_PROBE.slice(2);
  out.afterInsert = ins.value; out.caret = ins.start;
  if (ins.value !== wantVal) out.bad.push(`중간 삽입이 반영되지 않았다 — 기대 "${wantVal}" 실제 "${ins.value}"`);
  if (ins.start !== 3) {
    out.bad.push(ins.start === (ins.value || '').length
      ? `커서가 끝으로 튄다 (기대 3, 실제 ${ins.start}) — 재렌더가 커서를 돌려놓지 않는다. 이 상태로는 타이핑이 불가능하다`
      : `커서 위치가 어긋난다 (기대 3, 실제 ${ins.start})`);
  }

  /* 값이 화면을 떠났다 돌아와도 남는가. 계약 §5 는 ctx.ui 를 세션 수명으로 정했다.
     이 왕복이 없으면 '입력 이벤트를 아무도 안 듣지만 DOM 값만 남아 있는' 판이 통과해 버린다 —
     재렌더가 한 번도 안 돌면 DOM 값은 당연히 그대로이기 때문이다. */
  if (otherScreen) {
    await page.evaluate(h => { location.hash = h; }, otherScreen);
    await page.waitForTimeout(50);
    await page.evaluate(h => { location.hash = h; }, curScreen);
    await page.waitForTimeout(60);
    const back = await read();
    out.afterRoundTrip = back.missing ? null : back.value;
    if (back.missing) out.bad.push('화면을 되돌아오니 입력 요소가 없다');
    else if (back.value !== wantVal) out.bad.push(`화면을 떠났다 오면 값이 사라진다 — 기대 "${wantVal}" 실제 "${back.value}" (타이핑이 상태에 닿지 않았다)`);
  }
  return out;
}

/* ── 본체 ─────────────────────────────────────────────────────────────────── */
async function run() {
  assertDoubleEntry();

  /* playwright 는 이 산출물의 의존성이 아니다 — 데모 폴더에 node_modules 를 두지 않으려고
     설치 위치를 밖에서 넘긴다 (e2e.js · e2e-셸.js 와 같은 관례).
       NODE_PATH=<그 곳>/node_modules node e2e-상호작용.js */
  let chromium;
  const tried = [];
  for (const mod of ['playwright', 'playwright-core']) {
    try { ({ chromium } = require(mod)); break; } catch (e) { tried.push(`${mod}: ${e.code || 'ERR'}`); }
  }
  if (!chromium) {
    console.error('playwright 를 찾지 못했다. 설치 후 NODE_PATH 로 위치를 넘길 것.');
    console.error('  시도: ' + tried.join(' · '));
    process.exit(2);
  }
  if (!fs.existsSync(FILE)) { console.error(`검수 대상이 없다: ${FILE}`); process.exit(2); }

  /* 대상 파일의 지문. 이 산출물은 여러 손이 동시에 고치는 중이라, 측정 도중에 파일이 바뀌면
     "전수 통과" 같은 문장이 어느 판 이야기인지 알 수 없게 된다. 시작·끝 지문이 다르면 그렇게 말한다. */
  const stamp = f => { const b = fs.readFileSync(f);
    return { bytes: b.length, mtime: fs.statSync(f).mtime.toISOString(),
      sha256: crypto.createHash('sha256').update(b).digest('hex').slice(0, 16) }; };
  const before = stamp(FILE);
  if (!QUIET) {
    console.log(`대상: ${FILE}`);
    console.log(`      ${before.bytes} bytes · ${before.mtime} · sha256:${before.sha256}`);
  }

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: VW, height: VH }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  await installProbe(page);   // 반드시 goto 앞 — addInitScript 는 '앞으로 열릴 문서'에만 걸린다

  const consoleErrors = [], pageErrors = [], external = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => pageErrors.push(String((e && e.message) || e)));
  page.on('request', r => { const u = r.url(); if (!u.startsWith('file:') && !u.startsWith('data:')) external.push(u); });

  await page.goto(PAGE_URL, { waitUntil: 'load' });
  await page.waitForTimeout(400);

  /* 계측기가 정말 심겼는지부터 본다. 셸 하네스가 installRuler() 를 정의만 하고 부르지 않은 채
     초록을 받았던 적이 있다 — 자가 없던 판에서는 어림으로 판정했기 때문이다.
     **도구를 새로 넣었으면 그 도구가 실행됐는지를 먼저 확인한다. 초록은 증거가 아니다.** */
  const probeOk = await page.evaluate(() => typeof window.__interact === 'function' && typeof window.__snap === 'function');
  if (!probeOk) { console.error('계측기가 페이지에 심기지 않았다 (window.__interact 없음)'); process.exit(2); }

  /* 유효 액션 이름을 제품에서 읽어 온다 (위 actNamesOf 주석 참조) */
  const ACT_NAMES = await actNamesOf(page);
  /* 계약이 이름으로 지목하는 액션이 제품 어휘에서 사라졌으면, 그 검사는 조용히 아무것도 안 보게 된다.
     '요구는 하네스가 들고, 이름은 제품과 맞춘다' — 이 대조가 그 이음매다. */
  {
    const stale = [...QUEUE_ACTS, ...BLOCK_ACTS, ...TOGGLE_ACTS].filter(n => !ACT_NAMES.has(n));
    if (stale.length) {
      console.error(`계약이 지목한 액션 이름이 제품 어휘에 없다: ${stale.join(' · ')}`);
      console.error('  이름이 바뀌었다면 계약(상호작용-계약.md §2·§3)과 이 하네스를 같이 고칠 것.');
      console.error('  (조용히 넘기면 큐·게이트·토글 검사가 아무것도 못 찾는 검사가 된다.)');
      process.exit(2);
    }
  }

  const model = await page.evaluate(() => ({
    screens: typeof SCREENS !== 'undefined' ? SCREENS.map(s => s.id) : [],
    devices: typeof DEVICES !== 'undefined' ? DEVICES.map(d => ({ id: d.id, n: d.n, w: d.w, h: d.h, tablet: !!d.tablet })) : [],
    hasDB: typeof window.__G('DB') !== 'undefined',
    hasQ: typeof window.__G('Q') !== 'undefined',
    uiStore: (window.__uiStore() || {}).name || null,
    core: { DB: typeof window.__G('DB') === 'object', Q: typeof window.__G('Q') === 'object',
            Act: typeof window.__G('Act') === 'object' },
    roots: window.__ROOTS().map(r => r[0]),
  }));
  if (!model.screens.length) { console.error('SCREENS 모델을 읽지 못했다'); process.exit(2); }

  /* 반쯤 쓰인 파일을 재지 않는다.
     이 산출물은 여러 손이 동시에 고치는 중이라, 저장 도중의 index.html 을 열면 model 스크립트가
     통째로 파싱에 실패해 DB·Q·Act 가 아예 없는 페이지가 뜬다. 실제로 한 번 그 상태를 재서
     "DB 를 못 찾았다"는 결론을 낼 뻔했다 — 몇 초 뒤 다시 열자 전부 멀쩡했다.
     그런 판에서 나온 붉은 숫자는 제품 이야기가 아니라 파일 저장 타이밍 이야기다. 재지 않는다. */
  if (pageErrors.length) {
    console.error(`페이지 로드 중 예외 ${pageErrors.length}건 — 대상 파일이 저장 도중일 수 있다: ${pageErrors[0]}`);
    console.error('  (파일이 멎은 뒤 다시 돌릴 것. 반쯤 쓰인 판에서 나온 숫자는 제품 이야기가 아니다.)');
    process.exit(2);
  }
  const coreMissing = ['DB', 'Q', 'Act'].filter(n => !model.core[n]);
  if (coreMissing.length) {
    console.error(`핵심 전역이 없다: ${coreMissing.join(' · ')} — 대상 파일이 저장 도중이거나 model 스크립트가 파싱에 실패했다`);
    process.exit(2);
  }

  const screens = ONLY_SCREENS ? model.screens.filter(s => ONLY_SCREENS.includes(s)) : model.screens;
  const devices = ONLY_PRESETS ? model.devices.filter(d => ONLY_PRESETS.includes(d.id)) : model.devices;
  const otherScreen = id => screens.find(s => s !== id) || model.screens.find(s => s !== id);

  const fails = [];
  const fail = (n, msg) => fails.push(`[${n}] ${msg}`);
  const runs = [];
  /* 되돌림 회계. 빠른 길(인페이지)과 느린 길(재로드)을 각각 몇 번 썼는지 남긴다 —
     이유 없이 느려진 하네스는 다음 사람이 고치려다 검사를 약하게 만든다. */
  const restoreStats = { inPage: 0, reload: 0, leaks: [] };

  /* 검사별 누적통 */
  const acc = {
    '①': { name: '조작 가능성', elements: 0, hidden: 0, behindModal: 0, modalExcluded: [], sheetInner: 0, covered: [], tiny: [], errs: [], threw: [] },
    '②': { name: '빈 상호작용', judged: 0, skipped: 0, skipReasons: {}, dead: [], invisible: [], inert: [], notRestored: [], unknownStore: 0, unknownAct: [] },
    '③': { name: '입력 바인딩', fields: 0, runs: [] },
    '④': { name: '데이터 슬롯', scanned: 0, slotsSeen: 0, screensWithNoSlot: [], poison: [], empty: [] },
    '⑤': { name: '오프라인 게이트', gates: 0, notDisabled: [], noReason: [], mutated: [], queue: [], gateToggle: null },
    '⑥': { name: '파생값 일치', compared: 0, mismatch: [], missing: [], unread: [], readAnywhere: {}, readings: {} },
    '⑦': { name: '선택 상태 반영', groups: 0, judgedGroups: 0, members: 0, judgedMembers: 0, skipped: 0, toggles: 0, toggleSkipped: 0, alreadyOn: 0, contentJudged: 0, toggleBad: [], bad: [] },
  };

  if (!model.hasDB) fail('⑥', 'DB 데이터 계층이 없다 — 파생값을 재계산할 원본이 존재하지 않는다');
  if (!model.uiStore) acc['②'].unknownStore = 1;

  /* ⑥ 한 화면치 읽기. 화면을 만지기 전에 부른다(호출부 주석 참조).
     A(재계산)는 그 자리에서 판정하고, B(교차)는 값만 모아 두었다가 스윕이 끝난 뒤 대조한다 —
     두 화면의 값을 비교하려면 두 화면을 다 봐야 하기 때문이다. */
  async function readDerived(dev, id) {
    const pts = DERIVED_A.filter(p => p.screen === id);
    const bPts = DERIVED_B.filter(p => p.allSame || (p.a && p.a.screen === id) || (p.b && p.b.screen === id));
    if (!pts.length && !bPts.length) return;
    const text = await page.evaluate(() => window.__text());
    acc['⑥'].readings[`${dev.id}/${id}`] = {};
    for (const p of pts) {
      let shown;
      if (p.dom) shown = await page.evaluate(`window.__${p.dom}()`);
      else { const m = text.match(p.re); shown = m ? num(m[1]) : null; }
      if (shown === undefined) shown = null;
      acc['⑥'].readings[`${dev.id}/${id}`][p.id] = shown;
      /* 못 읽은 것을 조용히 건너뛰지 않는다. 표시가 사라졌든 문구가 바뀌었든 대조는 안 된 것이고,
         '대조할 게 없어서 초록' 이 이 검사가 가장 경계해야 할 상태다. 다시 겨눌 수 있도록 정규식을 같이 적는다. */
      /* '못 읽음' 을 한 덩어리로 묶으면 두 가지가 섞인다 —
         (a) 표기가 바뀌어 로케이터가 낡은 것, (b) 그 프리셋에서 원래 안 그려지는 것.
         (b)까지 실패로 적으면 태블릿 크롬이 다른 것을 결함처럼 말하게 되고, 반대로 조용히 빼면
         집계가 통째로 사라져도 아무도 모른다. 그래서 **프리셋별로는 기록만 하고**,
         '모든 프리셋에서 한 번도 못 읽었다' 일 때만 실패시킨다(아래 ⑥ 판정). */
      if (shown === null) { acc['⑥'].unread.push({ preset: dev.id, point: p.id, screen: id, label: p.label,
        locator: p.dom ? `__${p.dom}()` : String(p.re) }); continue; }
      acc['⑥'].readAnywhere[p.id] = true;
      const got = await page.evaluate(p.calc);
      if (got && typeof got === 'object' && got.miss) {
        acc['⑥'].missing.push({ preset: dev.id, point: p.id, screen: id, label: p.label, why: `재계산 원본이 없다: ${got.miss}` });
        continue;
      }
      acc['⑥'].compared++;
      const ok = p.pct ? Math.abs(Number(got) - shown) <= PCT_EPS : Number(got) === shown;
      if (!ok) acc['⑥'].mismatch.push({ preset: dev.id, point: p.id, screen: id, label: p.label,
        shown, recomputed: p.pct ? +Number(got).toFixed(2) : got, why: p.why });
    }
    for (const p of bPts) {
      const key = `${dev.id}:${p.id}`;
      acc['⑥'].readings[key] = acc['⑥'].readings[key] || {};
      if (p.allSame) {
        if (p.dom) { const v = await page.evaluate(`window.__${p.dom}()`); if (v != null) acc['⑥'].readings[key][id] = v; }
        else { const m = text.match(p.re); if (m) acc['⑥'].readings[key][id] = num(m[1]); }
        continue;
      }
      for (const side of ['a', 'b']) {
        if (!p[side] || p[side].screen !== id) continue;
        const m = text.match(p[side].re);
        if (m) acc['⑥'].readings[key][side] = p[side].sum ? num(m[1]) + num(m[2]) : num(m[1]);
      }
    }
  }

  for (const dev of devices) {
    const clicked = await page.evaluate(id => {
      const b = document.querySelector(`#devSeg button[data-d="${id}"]`);
      if (!b) return false; b.click(); return true;
    }, dev.id);
    await page.waitForTimeout(140);
    if (!clicked) { fail('①', `프리셋 버튼을 찾지 못함: #devSeg button[data-d="${dev.id}"]`); continue; }

    /* 배율이 1 이 아니면 히트 테스트가 제품 px 이 아니라 축소된 그림 위에서 벌어진다.
       그 상태로 '눌린다/안 눌린다'를 적으면 테스트 장비를 검증한 것이 된다. */
    const scale = await page.evaluate(() => window.__scale());
    const presetRun = { preset: dev.id, presetName: dev.n, size: `${dev.w}×${dev.h}`, scale, screens: [] };
    let offlineNoted = false;   // 오프라인 토글 결함은 프리셋당 한 번만 적는다
    if (scale !== 1) fail('①', `${dev.n}: 기기 프레임 배율이 ${scale} 다 — 뷰포트 ${VW}×${VH} 로는 제품 px 좌표계가 아니다 (--vp 로 키울 것)`);

    /* 프리셋의 원판. **화면마다 여기로 되돌린 뒤에 측정을 시작한다.**
       이게 없으면 각 화면은 '앞 화면이 남긴 자리'에서 출발하고, 그 자리가 전제조건을 이미
       채워 둔 상태일 수 있다 — A-MEMBERS 의 '초대 링크 보내기' 가 정확히 그랬다.
       단독으로 돌리면 비활성(전제 미충족)으로 올바로 그려지는데, 앞에 다른 화면이 있으면
       활성 + data-act 로 그려져 '눌러도 아무 일 없는 컨트롤'처럼 보였다.
       화면별 base 로 되돌리는 것으로는 안 된다 — 그 base 자체가 이미 오염돼 있기 때문이다.
       (이 프로젝트에서 '붉은 것을 봤을 때 대상보다 검사를 먼저 의심하라'의 여섯 번째 사례다:
        변이가 약했던 두 번 · 되돌림 뿌리를 빠뜨린 두 번 · ACT_NAMES 사본 · 그리고 이 출발 상태.) */
    const presetBase = await page.evaluate(() => window.__save());

    for (const id of screens) {
      const extBefore = external.length;
      await page.evaluate(s => window.__restore(s), presetBase);
      await page.evaluate(h => { location.hash = h; }, id);
      await page.waitForTimeout(35);
      const sr = { id };
      /* 이 화면의 원판. ②가 누르고 다닌 뒤에는 화면이 원래 자리에 있다는 보장이 없으므로,
         뒤따르는 검사마다 여기서 되돌린다. (한때 __restore(__save()) 로 '지금 상태를 저장했다가
         지금 상태로 되돌리는' 무의미한 짓을 하고 있었다 — 그래서 A-MARGIN 이 기간 칩이 눌린 채
         ⑥ 에 넘어갔다.) */
      const screenBase = await page.evaluate(() => window.__save());
      /* 이 화면을 **어떤 상태에서 쟀는가**를 남긴다. 앞 화면이 남긴 자국 때문에 전제조건이
         충족된 채로 재면, 원래는 비활성이어야 할 버튼이 활성으로 그려져 판정이 통째로 달라진다.
         숫자만 남기면 다음 사람이 "왜 단독으로 돌리면 초록인데 전수로 돌리면 붉은가"에서 막힌다. */
      sr.uiAtMeasure = await page.evaluate(h => {
        const s = window.__uiStore(); if (!s) return null;
        try { return JSON.stringify(s.obj[h] || {}).slice(0, 200); } catch (e) { return null; }
      }, id);
      const rewind = async () => {
        await page.evaluate(s => window.__restore(s), screenBase);
        await page.evaluate(h => { location.hash = h; }, id);
        await page.waitForTimeout(30);
      };

      /* ── ④ 데이터 슬롯 · ⑥ 파생값 (반드시 누르기 **전에** 읽는다) ─────────
         읽기 검사를 클릭 스윕 뒤에 두면, 스윕이 남긴 자국이 곧 '데이터가 틀렸다'로 둔갑한다.
         실제로 그렇게 났다 — 기간 칩이 눌린 채 남아 A-MARGIN 이 다른 주의 마진을 보여줬고
         ⑥ 은 그것을 파생값 불일치로 적었다. 읽기가 먼저, 만지기가 나중이다. */
      const slots0 = await page.evaluate(() => window.__slots());
      acc['④'].scanned++;
      if (slots0.error) fail('④', `${dev.id}/${id}: ${slots0.error}`);
      else {
        for (const p of slots0.poison) acc['④'].poison.push({ preset: dev.id, screen: id, ...p });
        for (const e of slots0.empty) acc['④'].empty.push({ preset: dev.id, screen: id, ...e });
        acc['④'].slotsSeen += slots0.slots || 0;
        if (!slots0.slots) acc['④'].screensWithNoSlot.push(`${dev.id}/${id}`);
        sr.poison = slots0.poison.length; sr.empty = slots0.empty.length;
      }
      await readDerived(dev, id);

      /* ── ①② 눌러 보기 ───────────────────────────────────────────────
         되돌리기가 새면 그 자리에서 멈추고 **페이지를 통째로 재로드**한 뒤 다음 번호부터 잇는다.
         인페이지 복원이 빠르지만 화면에 안 그려지는 상태(Act._nonce 같은)를 놓칠 수 있고,
         재로드는 느리지만 무엇도 놓치지 않는다. 빠른 길을 기본으로 쓰되 샌 자리만 느린 길로 메운다.
         두 방식을 각각 몇 번 썼는지는 리포트에 남긴다 — 조용히 재로드하면 나중에 "왜 느린가"만
         남고 이유는 사라진다. */
      const inter = { count: 0, items: [], error: null };
      let cursor = 0, guard = 0;
      for (;;) {
        if (++guard > 400) { fail('②', `${dev.id}/${id}: 복원 누수가 반복돼 재로드 상한(400)에 걸렸다`); break; }
        const part = await page.evaluate(s => window.__interact(s), cursor);
        if (part.error) { inter.error = part.error; break; }
        inter.count = part.count;
        inter.items.push(...part.items);
        restoreStats.inPage += part.items.length;
        if (part.leakedAt == null) break;
        restoreStats.reload++;
        const last = part.items[part.items.length - 1] || {};
        restoreStats.leaks.push({ preset: dev.id, screen: id, index: part.leakedAt,
          sel: last.sel || null, diff: last.leakDiff || null });
        await page.goto(PAGE_URL, { waitUntil: 'load' });
        await page.waitForTimeout(220);
        await page.evaluate(d => { const b = document.querySelector(`#devSeg button[data-d="${d}"]`); if (b) b.click(); }, dev.id);
        await page.waitForTimeout(120);
        await page.evaluate(h => { location.hash = h; }, id);
        await page.waitForTimeout(40);
        cursor = part.leakedAt + 1;
        if (cursor >= part.count) break;
      }
      if (inter.error) { fail('①', `${dev.id}/${id}: ${inter.error}`); presetRun.screens.push({ id, error: inter.error }); continue; }
      sr.elements = inter.count;
      acc['①'].elements += inter.count;
      for (const it of inter.items) {
        const at = `${dev.id}/${id} ${it.sel}${it.label ? ` "${it.label}"` : ''}`;
        if (it.gone) { acc['①'].covered.push({ preset: dev.id, screen: id, why: '측정 중 요소가 사라졌다' }); continue; }
        if (it.shown === false) { acc['①'].hidden++; continue; }
        if (it.inSheet) acc['①'].sheetInner++;
        if (it.tooSmall) acc['①'].tiny.push({ preset: dev.id, screen: id, sel: it.sel, label: it.label, w: it.w, h: it.h });
        if (!it.hit) {
          /* 모달 뒤는 세기만 하고 결함으로 적지 않는다. 대신 숫자를 요약줄에 남긴다 —
             면제가 조용하면 '스크림이 잘못 떠서 화면 전체가 검사에서 빠진' 상태를 아무도 못 알아챈다. */
          if (it.behindModal) {
            acc['①'].behindModal++;
            acc['①'].modalExcluded.push({ preset: dev.id, screen: id, sel: it.sel, label: it.label, coveredBy: it.coveredBy });
          } else acc['①'].covered.push({ preset: dev.id, screen: id, sel: it.sel, label: it.label, coveredBy: it.coveredBy });
          continue;
        }
        if (it.threw) acc['①'].threw.push({ preset: dev.id, screen: id, sel: it.sel, msg: it.threw });
        if (it.errs && it.errs.length) acc['①'].errs.push({ preset: dev.id, screen: id, sel: it.sel, errs: it.errs });
        /* 계약 §2 에 없는 액션 이름은 오타이거나 미구현이다. 위임이 조용히 무시하면
           그 버튼은 그려만 진 것이 되므로 ② 와 같은 무게로 적는다. */
        if (it.act && !ACT_NAMES.has(it.act)) acc['②'].unknownAct.push({ preset: dev.id, screen: id, act: it.act, sel: it.sel, label: it.label });
        if (!it.actionable) continue;
        if (it.skip) { acc['②'].skipped++; acc['②'].skipReasons[it.skip] = (acc['②'].skipReasons[it.skip] || 0) + 1; continue; }
        if (it.uiStoreUnknown) acc['②'].unknownStore = 1;
        acc['②'].judged++;
        if (it.dead) {
          const rec = { preset: dev.id, screen: id, sel: it.sel, label: it.label, why: it.why,
            act: it.act || null, go: it.go || null, ui: it.ui || null,
            /* 클릭 시점의 조작 가능 상태 — '전제 미충족을 막은 것'과 '진짜 죽은 것'을 사람이 가를 근거 */
            cls: it.cls || null, inertAtClick: it.inertAtClick || false };
          (it.stateSame && !it.moved ? acc['②'].dead : acc['②'].invisible).push(rec);
        } else if (it.actInert) {
          /* 이미 dead 로 적힌 것은 다시 세지 않는다 — 같은 결함을 두 번 적으면 숫자가 거짓말을 한다 */
          acc['②'].inert.push({ preset: dev.id, screen: id, sel: it.sel, label: it.label, act: it.act || null, go: it.go || null });
        }
        /* 되돌리기가 샌 자리는 위에서 이미 재로드로 메웠다. 그러므로 이것은 결함이 아니라
           '이 컨트롤은 화면 밖 상태를 건드린다'는 사실이고, 회계로만 남긴다. */
        if (it.restored === false) acc['②'].notRestored.push({ preset: dev.id, screen: id, sel: it.sel, act: it.act || null });
      }

      /* ── ⑦ 선택 상태 반영 ─────────────────────────────────────────────── */
      await rewind();
      const sel7 = await page.evaluate(() => window.__selection());
      if (sel7.error) fail('⑦', `${dev.id}/${id}: ${sel7.error}`);
      else for (const g of sel7.groups) {
        acc['⑦'].groups++; acc['⑦'].members += g.size;
        if (g.judged) { acc['⑦'].judgedGroups++; acc['⑦'].judgedMembers += g.judged; }
        acc['⑦'].skipped += (g.skipped || []).length;
        acc['⑦'].alreadyOn += (g.alreadyOnSkipped || 0);
        acc['⑦'].contentJudged += (g.contentJudged || 0);
        for (const b of g.bad) {
          acc['⑦'].bad.push({ preset: dev.id, screen: id, key: g.key, size: g.size, why: b });
          fail('⑦', `${dev.id}/${id} data-ui="${g.key}"(${g.size}개): ${b}`);
        }
      }
      for (const t of (sel7.toggles || [])) {
        acc['⑦'].toggles++;
        if (t.skip) acc['⑦'].toggleSkipped++;
        for (const b of t.bad) {
          acc['⑦'].toggleBad.push({ preset: dev.id, screen: id, act: t.act, arg: t.arg, label: t.label, why: b });
          fail('⑦', `${dev.id}/${id} ${b}`);
        }
      }
      sr.selGroups = sel7.groups ? sel7.groups.length : 0;

      /* ── ③ 입력 바인딩 ───────────────────────────────────────────────── */
      await rewind();
      const fieldKeys = await page.evaluate(() =>
        [...document.querySelectorAll('#frameWrap [data-field]')].map(e => e.getAttribute('data-field')));
      for (const k of [...new Set(fieldKeys)]) {
        acc['③'].fields++;
        const r = await probeField(page, k, id, otherScreen(id));
        r.preset = dev.id;
        acc['③'].runs.push(r);
        for (const b of r.bad) fail('③', `${dev.id}/${id} data-field="${k}": ${b}`);
        await rewind();   // 다음 필드가 앞 필드의 잔재를 물려받지 않게 한다
      }

      /* ── ⑤ 오프라인 게이트 (화면마다) ───────────────────────────────── */
      const gateCount = await page.evaluate(() => document.querySelectorAll('#frameWrap [data-gate="online"]').length);
      if (gateCount) {
        /* 오프라인으로 넘기기 전에, 온라인에서 이미 막혀 있던 것이 무엇인지부터 적어 둔다 */
        const preDisabled = await page.evaluate(() => window.__gatesDisabledWhenOnline());
        const base = screenBase;
        const off = await page.evaluate(() => {
          const b = document.getElementById('btnOff'); if (b) b.click();
          const st = window.__G('ST'), db = window.__G('DB');
          return { st: st ? !!st.off : null, db: db && db.session ? !!db.session.offline : null };
        });
        await page.waitForTimeout(60);
        /* 오프라인의 진리는 하나여야 한다. 셸 토글이 ST.off 만 세우고 DB.session.offline 을 두면,
           그리는 쪽(ctx.offline 을 받는다)은 오프라인인데 판정하는 쪽(ctx 없이 DB 를 읽는 Q.willQueue)은
           온라인이라, 버튼은 회색인데 큐는 안 쌓이는 상태가 된다. 화면마다 적으면 41번 같은 말을 하므로
           프리셋당 한 번만 적는다 — 결함은 화면이 아니라 토글에 있기 때문이다. */
        const isOff = off.db === true || (off.db === null && off.st === true);
        if (!isOff && !offlineNoted) {
          offlineNoted = true;
          fail('⑤', `${dev.id}: 오프라인 토글이 상태를 한 곳에만 세운다 (ST.off=${off.st} · DB.session.offline=${off.db})`
            + ' — 그리는 쪽과 판정하는 쪽이 서로 다른 진리를 읽게 된다');
        }
        const g = await page.evaluate(p => window.__gates(p), preDisabled);
        if (g.error) fail('⑤', `${dev.id}/${id}: ${g.error}`);
        else for (const it of g.items) {
          if (it.shown === false) continue;
          acc['⑤'].gates++;
          const rec = { preset: dev.id, screen: id, sel: it.sel, label: it.label };
          if (!it.disabled) acc['⑤'].notDisabled.push(rec);
          /* 온라인에서도 막혀 있던 버튼은 전제 미충족이 이유이고, 제품이 그 이유를 보여주는 것이 옳다 */
          if (!it.reason && !it.preBlocked) acc['⑤'].noReason.push(rec);
          if (it.preBlocked) acc['⑤'].preBlocked = (acc['⑤'].preBlocked || 0) + 1;
          if (it.mutated) acc['⑤'].mutated.push(rec);
        }
        await page.evaluate(s => window.__restore(s), base);
        await page.waitForTimeout(40);
        const backOn = await page.evaluate(() => {
          const st = window.__G('ST'), db = window.__G('DB');
          return { st: st ? !!st.off : null, db: db && db.session ? !!db.session.offline : null };
        });
        acc['⑤'].gateToggle = { off: isOff, restored: backOn.db === false || backOn.st === false };
        sr.gates = gateCount;
      }

      const extAfter = external.length;
      if (extAfter > extBefore) fail('①', `${dev.id}/${id}: 조작 중 외부 네트워크 요청 ${extAfter - extBefore}건 — ${external.slice(extBefore, extBefore + 2).join(' ')}`);
      presetRun.screens.push(sr);
    }

    /* ── ⑤ 큐 계약 — 프리셋마다 한 번. 어느 화면에 그 액션이 있는지 찾아 눌러 본다 ──
       "오프라인이면 다 막는다"도 계약 위반이다(출퇴근·체크리스트는 쌓여야 한다).
       반대로 승인이 큐에 쌓이면 그건 51 §3 을 정면으로 어긴다 — 나중에 자동 승인되기 때문이다. */
    for (const act of [...QUEUE_ACTS, ...BLOCK_ACTS]) {
      const wantQueue = QUEUE_ACTS.includes(act);
      let found = null, viaPrefill = false;
      for (const id of screens) {
        await page.evaluate(h => { location.hash = h; }, id);
        await page.waitForTimeout(25);
        const n = await page.evaluate(a => document.querySelectorAll(`#frameWrap [data-act="${a}"]`).length, act);
        if (n) { found = id; break; }
      }
      /* 못 찾았다고 바로 '미배선'이라 적으면 안 된다.
         전제조건이 있는 액션(invite 는 연락처 입력이 필요하다)은 **충족 전에는 data-act 를
         아예 내지 않는 것이 옳은 설계**다 — 발화하지 않을 액션을 광고하지 않는다.
         그래서 한 번 더 돈다: 화면의 입력을 채워 전제를 만든 뒤 다시 찾는다.
         그래도 없으면 그때가 진짜 미배선이다. 채워서 찾았다는 사실은 리포트에 남긴다. */
      if (!found) {
        for (const id of screens) {
          await page.evaluate(h => { location.hash = h; }, id);
          await page.waitForTimeout(25);
          const filled = await page.evaluate(() => {
            const fs = [...document.querySelectorAll('#frameWrap [data-field]')];
            if (!fs.length) return 0;
            for (const f of fs) {
              if (f.value == null) continue;
              const k = (f.getAttribute('data-field') || '').toLowerCase();
              /* 값의 모양이 검증을 통과해야 하므로 키에서 짐작한다 — 연락처면 번호, 아니면 글자 */
              f.value = /연락|contact|phone|번호|메일|mail/.test(k) ? '010-1234-5678' : '검수 입력 12';
              f.dispatchEvent(new Event('input', { bubbles: true }));
            }
            return fs.length;
          });
          if (!filled) continue;
          await page.waitForTimeout(40);
          const n = await page.evaluate(a => document.querySelectorAll(`#frameWrap [data-act="${a}"]`).length, act);
          if (n) { found = id; viaPrefill = true; break; }
          await page.evaluate(s => window.__restore(s), presetBase);
        }
        await page.evaluate(s => window.__restore(s), presetBase);
        if (found) { await page.evaluate(h => { location.hash = h; }, found); await page.waitForTimeout(30); }
      }
      if (!found) { acc['⑤'].queue.push({ preset: dev.id, act, wantQueue, onlineScreen: null, prefillTried: true }); continue; }
      const base = await page.evaluate(() => window.__save());
      await page.evaluate(() => { const b = document.getElementById('btnOff'); if (b) b.click(); });
      await page.waitForTimeout(60);
      /* 화면을 온라인에서 찾아 두고 오프라인에서 다시 본다. 막히는 액션은 오프라인이 되면
         data-act 자체를 내주지 않으므로(발화하지 않을 액션을 광고하지 않는 설계다) '못 찾음'이
         곧 정상이다 — 이 구분을 안 하면 계약대로 동작하는 승인 버튼 7종이 전부 붉게 뜬다. */
      const r = await page.evaluate(a => window.__queueProbe(a), act);
      acc['⑤'].queue.push({ preset: dev.id, act, wantQueue, onlineScreen: found, viaPrefill, offline: r });
      await page.evaluate(s => window.__restore(s), base);
      await page.waitForTimeout(40);
    }

    runs.push(presetRun);
  }

  await ctx.close();
  await browser.close();

  /* ── 집계 · 판정 ─────────────────────────────────────────────────────── */

  /* ① */
  for (const c of acc['①'].covered) fail('①', `${c.preset}/${c.screen} ${c.sel || ''} "${c.label || ''}" 가 ${c.coveredBy || c.why} 에 덮여 눌리지 않는다`);
  for (const t of acc['①'].tiny) fail('①', `${t.preset}/${t.screen} ${t.sel} "${t.label}" 상자가 ${t.w}×${t.h}px — 겨눌 수 없다`);
  for (const e of acc['①'].threw) fail('①', `${e.preset}/${e.screen} ${e.sel} 클릭이 예외를 던졌다: ${e.msg}`);
  for (const e of acc['①'].errs) fail('①', `${e.preset}/${e.screen} ${e.sel} 클릭 뒤 오류 ${e.errs.length}건: ${e.errs[0]}`);
  if (consoleErrors.length) fail('①', `콘솔 에러 ${consoleErrors.length}건 (스윕 전체): ${consoleErrors[0]}`);
  if (pageErrors.length) fail('①', `페이지 예외 ${pageErrors.length}건 (스윕 전체): ${pageErrors[0]}`);
  if (acc['①'].elements === 0) fail('①', '상호작용 요소가 하나도 없다 — data-act/data-go/data-ui 가 심기지 않았다');
  acc['①'].ok = !fails.some(f => f.startsWith('[①]'));

  /* ② */
  for (const d of acc['②'].dead) fail('②', `${d.preset}/${d.screen} ${d.sel} "${d.label}" — ${d.why}`);
  for (const d of acc['②'].invisible) fail('②', `${d.preset}/${d.screen} ${d.sel} "${d.label}" — ${d.why}`);
  for (const i of acc['②'].inert) fail('②', `${i.preset}/${i.screen} ${i.sel} "${i.label}" — 액션 "${i.act}" 가 도메인 상태를 하나도 바꾸지 않았다`
    + (i.go ? ` (전이 ${i.go} 만 일어나 사용자는 처리된 줄 안다)` : '') + ' — 미구현이거나 액션 이름이 셸의 표와 어긋난다');
  for (const u of acc['②'].unknownAct) fail('②', `${u.preset}/${u.screen} ${u.sel} "${u.label}" — 계약에 없는 액션 이름 "${u.act}" (오타이거나 미구현)`);
  if (acc['②'].judged === 0) fail('②', '판정할 상호작용 요소가 0개다 — 누를 것이 없으면 빈 상호작용도 잡을 수 없다');
  if (acc['②'].unknownStore) fail('②', 'ctx.ui 저장소를 못 찾았다 — "이미 그 값" 위양성 가드가 꺼진 채로 측정했다 (UI · ST.ui · DB.ui 중 하나로 노출할 것)');
  acc['②'].ok = !fails.some(f => f.startsWith('[②]'));

  /* ③ */
  if (acc['③'].fields < MIN_FIELDS) fail('③', `data-field 입력이 ${acc['③'].fields}개다 — 최소 ${MIN_FIELDS}개를 기대한다 (로그인·사고 접수·초대만 해도 셋이다). 대상이 없어서 초록인 것은 통과가 아니다`);
  acc['③'].ok = !fails.some(f => f.startsWith('[③]'));

  /* ④ */
  for (const p of acc['④'].poison) fail('④', `${p.preset}/${p.screen} 화면에 "${p.token}" 이 찍혔다 — …${p.around}…`);
  for (const e of acc['④'].empty) fail('④', `${e.preset}/${e.screen} 빈 데이터 슬롯 <${e.sel}>${e.text ? `="${e.text}"` : ''} — …${e.around}…`);
  /* 값 슬롯을 한 화면에서도 못 찾으면 선택자가 낡았다는 뜻이다. 전 화면에서 0이면 검사가 죽은 것이다. */
  if (acc['④'].scanned > 0 && acc['④'].slotsSeen === 0)
    fail('④', '값 슬롯을 한 개도 찾지 못했다 — SLOT_SEL 선택자가 제품 마크업과 어긋났다 (볼 게 없어서 초록인 상태)');
  acc['④'].ok = !fails.some(f => f.startsWith('[④]'));

  /* ⑤ */
  for (const g of acc['⑤'].notDisabled) fail('⑤', `${g.preset}/${g.screen} ${g.sel} "${g.label}" 오프라인인데 비활성이 아니다 (disabled·aria-disabled 없음)`);
  for (const g of acc['⑤'].noReason) fail('⑤', `${g.preset}/${g.screen} ${g.sel} "${g.label}" 왜 막혔는지 보이는 문구가 없다 (계약 §3-2)`);
  for (const g of acc['⑤'].mutated) fail('⑤', `${g.preset}/${g.screen} ${g.sel} "${g.label}" 오프라인인데 클릭이 상태를 바꿨다 — 게이트가 표시만이다`);
  for (const q of acc['⑤'].queue) {
    const r = q.offline || {};
    /* 훑은 화면 수를 그대로 적는다 — --screens 로 좁혀 돌린 결과를 '41화면 어디에도 없다'고
       적으면 좁힌 사람이 자기 좁힌 것을 결함으로 읽는다. */
    if (!q.onlineScreen) { fail('⑤', `${q.preset}: data-act="${q.act}" 를 훑은 ${screens.length}화면 어디에서도 찾지 못했다 — 입력을 채워 전제를 만든 뒤에도 나타나지 않았으므로 미배선이다`); continue; }
    if (!r.found) {
      /* 막히는 액션이 오프라인에서 사라지는 것은 계약대로다. 큐잉 대상이 사라지는 것은 결함이다 —
         출퇴근은 연결이 끊겨도 눌려야 하고, 그것이 큐가 존재하는 이유다. */
      if (q.wantQueue) fail('⑤', `${q.preset}/${q.onlineScreen} "${q.act}" 가 오프라인에서 아예 사라졌다 — 출퇴근·체크리스트는 오프라인에도 눌려 큐에 쌓여야 한다 (51 §3)`);
      continue;
    }
    if (r.delta === null) { fail('⑤', `${q.preset}/${q.onlineScreen} "${q.act}": DB.syncQueue 를 읽을 수 없다`); continue; }
    if (q.wantQueue && r.delta <= 0) fail('⑤', `${q.preset}/${q.onlineScreen} "${q.act}" 는 오프라인에서 큐에 쌓여야 하는데 syncQueue 가 ${r.before}→${r.after} 로 그대로다`);
    if (!q.wantQueue && r.delta > 0) fail('⑤', `${q.preset}/${q.onlineScreen} "${q.act}" 는 큐에 쌓이면 안 되는데 syncQueue 가 ${r.before}→${r.after} 로 늘었다 (승인·동의·등록은 큐잉 금지 · 51 §3)`);
    /* **큐잉 금지 액션은 큐에 안 쌓이는 것만으로 충분하지 않다 — 실행돼서도 안 된다.**
       이 구멍은 ACTION_POLICY 를 흔드는 변이가 알려줬다: APPROVAL 을 QUEUE 로 재분류하면
       그 화면의 data-gate 선언이 통째로 사라져 게이트 검사가 볼 것이 없어지고, 승인 버튼은
       멀쩡히 그려져 **오프라인에서 그대로 승인이 실행됐다**(케이스가 APPROVED 로 넘어갔다).
       큐 길이만 보던 검사는 그걸 통과시켰다. 게이트 선언이 있든 없든 결과로 판정한다. */
    if (!q.wantQueue && r.stateChanged) fail('⑤', `${q.preset}/${q.onlineScreen} "${q.act}" 가 오프라인에서 그대로 실행됐다 — 승인·동의·등록은 오프라인에서 실행되면 안 된다 (51 §3). 게이트 선언 유무와 무관하게 결과로 판정한다`);
  }
  if (acc['⑤'].gates === 0) fail('⑤', 'data-gate="online" 요소가 하나도 없다 — 오프라인 게이트가 선언되지 않았다');
  acc['⑤'].ok = !fails.some(f => f.startsWith('[⑤]'));

  /* ⑥ — B(교차) 판정은 전 화면을 다 읽은 뒤에야 할 수 있다 */
  for (const dev of devices) {
    for (const p of DERIVED_B) {
      const key = `${dev.id}:${p.id}`;
      const r = acc['⑥'].readings[key];
      if (!r) { acc['⑥'].missing.push({ preset: dev.id, point: p.id, label: p.label, why: '표시값을 한 자리도 찾지 못했다' }); continue; }
      if (p.allSame) {
        const vals = Object.values(r);
        if (vals.length < 2) { acc['⑥'].unread.push({ preset: dev.id, point: p.id, label: p.label, locator: p.dom ? `__${p.dom}()` : String(p.re), why: `${vals.length}개 화면에서만 보여 대조할 수 없다` }); continue; }
        acc['⑥'].readAnywhere[p.id] = true;
        acc['⑥'].compared++;
        const uniq = [...new Set(vals)];
        if (uniq.length > 1) acc['⑥'].mismatch.push({ preset: dev.id, point: p.id, label: p.label,
          shown: uniq.join(' vs '), recomputed: '전 화면 동일해야 함', why: p.why, detail: r });
      } else {
        if (r.a == null || r.b == null) { acc['⑥'].unread.push({ preset: dev.id, point: p.id, label: p.label, locator: `${p.a.re} / ${p.b.re}`, why: `한쪽을 못 읽었다 (a=${r.a} b=${r.b})` }); continue; }
        acc['⑥'].readAnywhere[p.id] = true;
        acc['⑥'].compared++;
        if (r.a !== r.b) acc['⑥'].mismatch.push({ preset: dev.id, point: p.id, label: p.label,
          shown: `${r.a} vs ${r.b}`, recomputed: '두 자리가 같아야 함', why: p.why });
      }
    }
  }
  for (const m of acc['⑥'].mismatch) fail('⑥', `${m.preset} ${m.point} ${m.label}: 화면 ${m.shown} ≠ 재계산 ${m.recomputed} — ${m.why}`);
  for (const m of acc['⑥'].missing) fail('⑥', `${m.preset} ${m.point} ${m.label}: ${m.why}`);
  /* 어느 프리셋에서도 한 번도 못 읽은 지점 = 표기가 사라졌거나 로케이터가 낡았다. 이건 실패다.
     한두 프리셋에서만 못 읽은 것은 '그 크롬에는 그 집계가 없다' 이므로 기록만 남긴다. */
  {
    const all = [...DERIVED_A, ...DERIVED_B].map(p => p.id);
    const never = all.filter(id => !acc['⑥'].readAnywhere[id]);
    acc['⑥'].neverRead = never;
    for (const id of never) {
      const p = [...DERIVED_A, ...DERIVED_B].find(x => x.id === id);
      const sample = acc['⑥'].unread.find(u => u.point === id);
      fail('⑥', `${id} ${p.label}: 어느 프리셋에서도 표시값을 못 읽었다 — 표기가 사라졌거나 로케이터가 낡았다 (${sample ? sample.locator : '?'})`);
    }
    const partial = [...new Set(acc['⑥'].unread.filter(u => acc['⑥'].readAnywhere[u.point]).map(u => `${u.point}@${u.preset}`))];
    acc['⑥'].presetScoped = partial;
  }
  const perPresetCompared = devices.length ? acc['⑥'].compared / devices.length : 0;
  if (perPresetCompared < MIN_DERIVED) fail('⑥', `대조에 성공한 파생값이 프리셋당 ${perPresetCompared.toFixed(1)}지점이다 — 계약이 요구하는 최소 ${MIN_DERIVED}지점에 미달. 대조할 게 없어서 초록인 것은 통과가 아니다`);
  acc['⑥'].ok = !fails.some(f => f.startsWith('[⑥]'));

  /* ⑦ — 선택형 컨트롤이 하나도 없으면 통과가 아니다. 41화면에 칩·세그먼트가 0개일 리 없고,
     '대상이 없어서 초록'은 이 하네스가 가장 경계하는 상태다. */
  if (acc['⑦'].groups === 0) fail('⑦', '선택형 컨트롤(data-ui+data-val) 그룹이 하나도 없다 — 검사할 대상이 없어서 초록인 것은 통과가 아니다');
  /* 전이하는 멤버를 건너뛰다 보면 '판정한 것이 하나도 없는데 초록'이 될 수 있다. 그것도 막는다. */
  else if (acc['⑦'].judgedMembers === 0 && acc['⑦'].toggles === 0) fail('⑦', `선택형 그룹 ${acc['⑦'].groups}개를 찾았지만 판정한 멤버가 0개다 (전부 전이로 건너뜀 ${acc['⑦'].skipped}건) — 대상이 없어서 초록인 것은 통과가 아니다`);
  acc['⑦'].ok = !fails.some(f => f.startsWith('[⑦]'));

  const after = stamp(FILE);
  const moved = after.sha256 !== before.sha256;
  const failedChecks = Object.values(acc).filter(c => !c.ok).length;

  fs.mkdirSync(path.dirname(OUTFILE), { recursive: true });
  fs.writeFileSync(OUTFILE, JSON.stringify({
    generated: new Date().toISOString(),
    file: FILE, target: { before, after, changedDuringRun: moved },
    viewport: `${VW}×${VH}`,
    presets: devices.map(d => d.id), screens: screens.length,
    model: { hasDB: model.hasDB, hasQ: model.hasQ, uiStore: model.uiStore, stateRoots: model.roots },
    thresholds: { MIN_DERIVED, MIN_FIELDS, MIN_SIZE, PCT_EPS, TYPE_PROBE, QUEUE_ACTS, BLOCK_ACTS },
    checks: acc, restore: { mode: '인페이지 복원 우선 · 누수 시 전체 재로드', ...restoreStats }, runs, fails,
    console: { consoleErrors: consoleErrors.length, pageErrors: pageErrors.length, external: external.length,
      samples: { console: consoleErrors.slice(0, 3), page: pageErrors.slice(0, 3), external: external.slice(0, 3) } },
    summary: { failedChecks, fails: fails.length },
  }, null, 2), 'utf8');

  if (!QUIET) {
    const mark = k => (acc[k].ok ? '✓' : '✗');
    const a = acc;
    console.log(`\n━━ ${screens.length}화면 × ${devices.length}프리셋 · ${VW}×${VH} ━━━━━━━━━━━━━━━━`);
    console.log(` ① 조작 가능성   ${mark('①')}  요소 ${a['①'].elements}개(비표시 ${a['①'].hidden} · 모달뒤 ${a['①'].behindModal}) · 가려짐 ${a['①'].covered.length} · 미세 ${a['①'].tiny.length}`
      + ` · 클릭예외 ${a['①'].threw.length} · 클릭오류 ${a['①'].errs.length} · 외부요청 ${external.length}`);
    console.log(`    ① 시트 안쪽 요소 ${a['①'].sheetInner}개 (전부 조작 가능해야 한다) · 모달 뒤 제외 ${a['①'].behindModal}개`);
    console.log(` ② 빈 상호작용   ${mark('②')}  판정 ${a['②'].judged}개(제외 ${a['②'].skipped}) · 죽은 컨트롤 ${a['②'].dead.length}`
      + ` · 보이지 않는 효과 ${a['②'].invisible.length} · 무효 액션 ${a['②'].inert.length} · 미지의 액션 ${a['②'].unknownAct.length}`);
    console.log(`    ② 제외 사유: ` + (Object.entries(a['②'].skipReasons).map(([k, v]) => `${k} ${v}`).join(' · ') || '없음'));
    console.log(`    되돌림: 인페이지 ${restoreStats.inPage}회 · 전체 재로드 ${restoreStats.reload}회`
      + (restoreStats.leaks.length ? ` (화면 밖 상태를 건드려 재로드가 필요했던 컨트롤 ${restoreStats.leaks.length}종)` : ''));
    console.log(` ③ 입력 바인딩   ${mark('③')}  필드 ${a['③'].fields}개(최소 ${MIN_FIELDS}) · 결함 ${a['③'].runs.filter(r => r.bad.length).length}개`);
    console.log(` ④ 데이터 슬롯   ${mark('④')}  ${a['④'].scanned}화면 스캔(값 슬롯 ${a['④'].slotsSeen}개) · 독문자열 ${a['④'].poison.length} · 빈 슬롯 ${a['④'].empty.length}`);
    console.log(` ⑤ 오프라인 게이트 ${mark('⑤')}  게이트 ${a['⑤'].gates}개 · 안 막힘 ${a['⑤'].notDisabled.length} · 이유없음 ${a['⑤'].noReason.length}(전제 미충족 제외 ${a['⑤'].preBlocked || 0})`
      + ` · 상태변경 ${a['⑤'].mutated.length} · 큐 프로브 ${a['⑤'].queue.filter(q => q.onlineScreen).length}/${a['⑤'].queue.length}`);
    console.log(` ⑦ 선택 상태     ${mark('⑦')}  선택그룹 ${a['⑦'].groups}개(판정 ${a['⑦'].judgedGroups} · 멤버 ${a['⑦'].judgedMembers}/${a['⑦'].members} · 전이로 건너뜀 ${a['⑦'].skipped})`
      + ` · 내용반영 판정 ${a['⑦'].contentJudged}(이미 선택 제외 ${a['⑦'].alreadyOn})`
      + ` · 토글 ${a['⑦'].toggles}개(표시자 없어 제외 ${a['⑦'].toggleSkipped}) · 결함 ${a['⑦'].bad.length + a['⑦'].toggleBad.length}(그룹 ${a['⑦'].bad.length} · 토글 ${a['⑦'].toggleBad.length})`);
    console.log(` ⑥ 파생값 일치   ${mark('⑥')}  대조 ${perPresetCompared.toFixed(1)}지점/프리셋(최소 ${MIN_DERIVED}) · 불일치 ${a['⑥'].mismatch.length} · 미발견 ${a['⑥'].missing.length}`
      + ` · 어디서도 못 읽음 ${(a['⑥'].neverRead || []).length}`
      + ((a['⑥'].presetScoped || []).length ? ` · 이 프리셋엔 없음 ${a['⑥'].presetScoped.length}건 [${a['⑥'].presetScoped.slice(0, 6).join(' ')}]` : ''));
    if (fails.length) {
      console.log(`\n  실패 ${fails.length}건` + (fails.length > 40 ? ' (앞 40건만 표시)' : ''));
      for (const f of fails.slice(0, 40)) console.log('   ✗ ' + f);
    }
    if (moved) console.log(`\n! 측정 도중 대상 파일이 바뀌었다 (sha256 ${before.sha256} → ${after.sha256}) — 위 숫자는 두 판이 섞인 값이다`);
    console.log(`\n리포트: ${path.relative(ROOT, OUTFILE)}`);
    console.log(`━━ 결과: 검사 7종 중 ${failedChecks}종 실패 · 실패 항목 ${fails.length}건`);
  }
  if (failedChecks) { if (!QUIET) console.log(`✗ ${failedChecks}종`); process.exit(1); }
  if (!QUIET) console.log('✓ ALL OK');
}

/* ══ 변이 스위트 ═══════════════════════════════════════════════════════════
 * 검사가 공허하지 않음을 증명하는 자리다. 초록만 보고 "검사가 있다"고 말하면,
 * 그 검사가 결함을 잡을 수 있는지는 아무도 확인한 적이 없게 된다.
 *
 * **변이를 만들 때의 원칙 — 고친 줄을 되돌리는 것이 아니라 결함이 나던 조건을 되살린다.**
 * 셸 하네스에서 이걸로 두 번 헛짚었다: `flex-wrap` 만 되돌렸더니 그대로 1행이었고
 * (진짜 고침은 폭 압력 제거였다), 목록 `height` 만 걷어냈더니 항목만 커지고 줄 수는
 * 1 그대로였다(한 줄로 붙잡던 것은 `.lt{nowrap}` 이었다).
 * → 그래서 아래 변이는 대부분 **소스 문자열 되돌리기가 아니라 조건 재현**이다.
 *   재렌더 생략은 render 를 클릭 동안만 삼키게 하고, 커서 결함은 렌더 후 커서를 강제로
 *   끝으로 미는 식이다. 구현이 어떻게 고쳐졌든 그 조건은 똑같이 재현된다.
 *
 * **판정 방법 — 기준선이 이미 붉으면 '검출'을 함부로 말할 수 없다.**
 * 지금 상호작용 런타임은 아직 없어서 기준선이 붉다. 이때 변이본도 붉은 것은 당연하므로,
 * 검출은 **그 검사의 실패 서명 집합이 새로 늘었는가**로만 인정한다.
 * 늘지 않았으면 '검출'이 아니라 '판정불가'로 적는다 — 초록으로 위장하지 않는다.
 */
function injectAtEnd(html, code) {
  const i = html.lastIndexOf('</body>');
  if (i < 0) return null;
  return html.slice(0, i) + '<script>try{' + code + '}catch(e){console.error("변이 주입 실패",e);}<\/script>\n' + html.slice(i);
}
/* 셸(<script id="app">) 만 건드리고 화면 정의는 그대로 두는 절단면.
   화면 쪽 리터럴을 같이 바꾸면 '무엇 때문에 붉어졌는지'가 흐려진다. */
function appTail(html, fn) {
  const i = html.indexOf('<script id="app">');
  if (i < 0) return null;
  const out = fn(html.slice(i));
  if (out == null || out === html.slice(i)) return null;
  return html.slice(0, i) + out;
}
/* 렌더를 감싸는 상투구 — 변이 대부분이 '렌더 뒤에 무언가를 더 한다' 모양이다 */
const wrapRender = body => `var __R=render;window.render=function(){var r=__R.apply(this,arguments);${body};return r;};if(typeof render==='function')render();`;

const MUTATIONS = [
  {
    /* 이름은 반드시 ASCII 로 바꾼다 — 한글 속성명을 넣으면 선택자 파싱이 던져서 ① 의 콘솔 오류로
       잡히고, 우리가 확인하려던 ② 가 아니라 엉뚱한 검사가 붉어진다(변이가 다른 결함이 돼 버린다). */
    name: 'data-act 위임 제거 (버튼은 그대로, 듣는 사람만 없앤다)', expect: ['②'],
    apply: html => appTail(html, t => t.replace(/\[data-act\]/g, '[data-act-x]')),
  },
  {
    /* **앵커가 옮겨간 실례.** 예전엔 셸에 `case 'approve':` 가 있어서 그 문자열을 고치면 됐다.
       지금은 ACT_ALIAS 표를 거치므로, 따옴표 친 'approve' 를 고치면 별칭의 *인자*만 바뀌어
       "셸이 그 액션 이름을 모른다"는 조건이 재현되지 않는다 — 변이는 적용됐는데 무력했다.
       (적용 불가로도 안 잡힌다. 패턴이 다른 자리에 맞아 버리기 때문이다. 그래서 변이는
       '적용됐는가'만이 아니라 '조건을 재현했는가'까지 확인해야 한다.)
       지금 조건을 만드는 자리는 **별칭 표의 키**다. 키가 어긋나면 data-act="approve" 는
       별칭도 Act 함수도 못 찾아 아무 일도 하지 않는다. */
    name: '액션 이름 오타 (ACT_ALIAS 의 approve 키가 어긋난다)', expect: ['②'],
    apply: html => appTail(html, t => {
      const out = t.replace(/(ACT_ALIAS\s*=\s*\{\s*)approve\s*:/, '$1approv:');
      return out === t ? null : out;
    }),
  },
  {
    name: 'data-go 위임 제거 (지금 존재하는 유일한 배선을 끊는다)', expect: ['②'],
    apply: html => appTail(html, t => t.replace(/\[data-go\]/g, '[data-go-x]')),
  },
  {
    /* 고친 줄을 되돌리는 게 아니라 조건을 되살린다 — 클릭이 부르는 재렌더 한 번만 삼킨다.
       캡처 단계에서 표식을 세우므로 셸이 어느 경로로 render 를 부르든 똑같이 걸린다. */
    name: '재렌더 생략 (상태만 바뀌고 화면은 그대로)', expect: ['②'],
    apply: html => injectAtEnd(html,
      `var __R=render,__skip=false;window.render=function(){if(__skip){__skip=false;return;}return __R.apply(this,arguments);};` +
      `document.addEventListener('click',function(){__skip=true;},true);`),
  },
  {
    /* 커서 보존이 어떻게 구현됐든 무관하게 '재렌더 후 커서가 끝으로 간다'는 조건을 만든다.
       **반드시 커서를 되돌리는 함수의 바깥을 감싸야 한다.** 처음엔 render 만 감쌌는데 아무것도
       안 잡혔다 — 커서 복원은 rerender() 가 render() 를 부른 *뒤에* 하므로, render 를 감싸면
       내 훼방이 먼저 일어나고 복원이 그것을 도로 고쳐 놓는다. 검사가 약한 게 아니라 변이가
       결함 조건을 못 만든 경우였다(셸 하네스가 두 번 헛짚은 것과 같은 종류의 착각이다). */
    name: '커서 보존 제거 (재렌더가 커서를 끝으로 민다)', expect: ['③'],
    apply: html => injectAtEnd(html,
      `var __J=function(n){var f=window[n];if(typeof f!=='function')return;` +
      `window[n]=function(){var r=f.apply(this,arguments);var a=document.activeElement;` +
      `if(a&&a.setSelectionRange&&typeof a.value==='string'){try{a.setSelectionRange(a.value.length,a.value.length);}catch(e){}}return r;};};` +
      `__J('rerender');__J('render');`),
  },
  {
    name: 'data-field 입력 경로 차단 (타이핑이 상태에 닿지 않는다)', expect: ['③'],
    apply: html => injectAtEnd(html,
      `document.addEventListener('input',function(e){if(e.target&&e.target.hasAttribute&&e.target.hasAttribute('data-field'))e.stopImmediatePropagation();},true);`),
  },
  {
    name: '오프라인 게이트 선언 제거 (data-gate="online" 삭제)', expect: ['⑤'],
    apply: html => { const out = html.replace(/\s*data-gate="online"/g, ''); return out === html ? null : out; },
  },
  {
    name: '게이트 판정 무력화 (Q.canAct 항상 true · disabled 벗기기)', expect: ['⑤'],
    apply: html => injectAtEnd(html,
      `if(typeof Q!=='undefined'){Q.canAct=function(){return true;};Q.willQueue=function(){return false;};}` +
      wrapRender(`var fw=document.getElementById('frameWrap');if(fw)[].forEach.call(fw.querySelectorAll('[data-gate="online"]'),function(e){e.disabled=false;e.removeAttribute('disabled');e.removeAttribute('aria-disabled');e.classList.remove('dis');});`)),
  },
  {
    /* 이 변이만 '고친 판'을 기준선으로 쓴다. 지금 제품은 오프라인 진리가 둘로 갈려 있어
       (셸 토글은 ST.off 만 세우고 Q.willQueue 는 DB.session.offline 을 읽는다) 큐가 애초에
       안 쌓인다 — 그 위에 push 를 막아 봐야 결과가 같으니 '검출'을 말할 수 없다.
       그래서 진리를 합쳐 준 판(pre)을 기준선으로 삼고, 거기에 push 무력화를 얹어 비교한다.
       이렇게 하면 이 검사가 '큐가 쌓이는가'를 실제로 재고 있다는 것이 증명된다 —
       기준선(pre)에서는 초록이고 변이본에서는 붉어야 하기 때문이다. */
    name: '오프라인 큐 미적립 (syncQueue.push 무력화)', expect: ['⑤'],
    pre: { key: 'offline-sync', apply: html => injectAtEnd(html,
      `var __S=window.render;window.render=function(){if(typeof DB!=='undefined'&&DB.session&&typeof ST!=='undefined')DB.session.offline=!!ST.off;return __S.apply(this,arguments);};` +
      `document.addEventListener('click',function(){if(typeof DB!=='undefined'&&DB.session&&typeof ST!=='undefined')DB.session.offline=!!ST.off;},true);`) },
    /* 매 렌더마다 다시 덮어쓴다. 한 번만 덮으면 하네스의 상태 복원이 DB 를 JSON 왕복시키면서
       syncQueue 를 **새 배열로 갈아끼워** 덮어쓴 push 가 사라진다 — 그러면 변이가 조용히 풀린
       채로 측정되고, 검사가 약한 것처럼 보인다. (실제로 그래서 한 번 판정불가가 났다.) */
    apply: html => injectAtEnd(html, wrapRender(
      `if(typeof DB!=='undefined'&&DB.syncQueue)DB.syncQueue.push=function(){return DB.syncQueue.length;}`)),
  },
  {
    /* §2.9 가 기록한 옛 리터럴로 되돌린다 — 리팩터가 뒷걸음질친 상황 그 자체다 */
    name: '집계를 리터럴로 되돌리기 (구성원 6 · 공헌이익 32.4 · 배지 3)', expect: ['⑥'],
    apply: html => injectAtEnd(html,
      `if(typeof Q!=='undefined'){` +
      `if(Q.memberCount)Q.memberCount=function(){return 6;};` +
      `if(Q.contributionPct)Q.contributionPct=function(){return 32.4;};` +
      `if(Q.notifBadge)Q.notifBadge=function(){return 3;};` +
      `if(Q.verifiedBizCount)Q.verifiedBizCount=function(){return 1;};` +
      `if(Q.checkProgress)Q.checkProgress=function(){return {done:11,total:14,pct:78};};}` +
      `if(typeof render==='function')render();`),
  },
  {
    name: '빈 상호작용 주입 (버튼처럼 생겼는데 아무도 안 듣는 것)', expect: ['②'],
    apply: html => injectAtEnd(html, wrapRender(
      `var s=document.querySelector('#frameWrap .scr');if(s){var b=document.createElement('button');b.type='button';b.className='btn pri';b.setAttribute('data-act','저장');b.textContent='저장하기';s.appendChild(b);}`)),
  },
  {
    name: '데이터 슬롯 깨기 (undefined 가 화면에 찍힌다)', expect: ['④'],
    apply: html => injectAtEnd(html, wrapRender(
      `var s=document.querySelector('#frameWrap .scr');if(s){var d=document.createElement('div');d.className='kv';d.innerHTML='<span>합계<\\/span><b class="num">'+undefined+'<\\/b>';s.appendChild(d);}`)),
  },
  {
    name: 'data-arg 유실 (핸들러가 대상 레코드를 못 찾는다)', expect: ['②'],
    apply: html => { const out = html.replace(/\s*data-arg="[^"]*"/g, ''); return out === html ? null : out; },
  },
  {
    /* 실제로 났던 결함 그대로. data-val 은 getAttribute 로 돌아와 항상 문자열('1')인데
       `i===onIdx` 로 숫자와 엄격 비교하면 영원히 거짓이라 칩이 하나도 안 켜진다.
       목록은 제대로 걸러지므로 DOM 은 바뀌고, ② 는 이걸 절대 못 잡는다. */
    name: '선택 표시 0개 (숫자 변환 제거 — +onIdx → onIdx)', expect: ['⑦'],
    apply: html => { const out = html.replace(/cur\s*=\s*\+\s*onIdx\s*\|\|\s*0/, 'cur=onIdx||0');
      return out === html ? null : out; },
  },
  {
    /* 위 변이가 소스 모양에 기대므로, 구현이 어떻게 바뀌든 같은 조건을 만드는 판도 함께 둔다 —
       렌더가 끝난 뒤 선택 표식을 전부 걷어내 '아무것도 안 켜진' 상태를 만든다. */
    name: '선택 표시 0개 (렌더 후 선택 표식 제거)', expect: ['⑦'],
    apply: html => injectAtEnd(html, wrapRender(
      `var fw=document.getElementById('frameWrap');if(fw)[].forEach.call(fw.querySelectorAll('[data-ui][data-val]'),` +
      `function(e){e.classList.remove('on','sel','active');e.removeAttribute('aria-selected');e.removeAttribute('aria-checked');})`)),
  },
  {
    /* 라디오가 라디오답지 않은 경우 — 이전 선택이 안 풀려 둘이 같이 켜진다.
       사용자는 무엇이 적용됐는지 알 수 없고, '하나만 켜진다'를 안 세는 검사는 통과시킨다. */
    name: '선택 표시 2개 (이전 선택이 안 풀린다)', expect: ['⑦'],
    apply: html => injectAtEnd(html, wrapRender(
      `var fw=document.getElementById('frameWrap');if(!fw)return r;var seen={};` +
      `[].forEach.call(fw.querySelectorAll('[data-ui][data-val]'),function(e){var k=e.getAttribute('data-ui');` +
      `if(seen[k])return;seen[k]=1;e.classList.add('on');})`)),
  },
  {
    /* 실제로 났던 결함. uiToggle 이 뒤집을 기준을 DOM(data-val)이 아니라 `!ui[key]` 로 추측하면
       기본값이 켜짐인 항목은 `!undefined === true` 라 **영원히 안 꺼진다.**
       눌리기는 하고 data-val 도 DOM 에서 바뀌므로 ② 의 DOM 대조는 통과한다 — 사용자만 못 본다.
       고친 줄을 되돌리는 대신 그 조건을 되살린다: uiToggle 이 무엇을 받든 항상 켜 놓는다. */
    name: '켜진 토글이 안 꺼진다 (uiToggle 이 data-val 대신 !ui[key] 로 추측)', expect: ['⑦'],
    apply: html => appTail(html, t =>
      t.replace(/(if\s*\(name===(['"])uiToggle\2\)\s*\{\s*ui\[arg\]\s*=)[^;]*;/, '$1!ui[arg];')),
  },
  {
    /* 적대적 리뷰가 찾아낸 구멍 그대로. notifList 를 무력화하면 **칩은 하이라이트되는데
       목록은 안 걸러진다.** ② 는 칩 자신의 class 가 바뀌므로 통과시키고, ⑦ 의 선택 표시 검사도
       정상이라 통과시킨다 — 그래서 하네스 출력이 무결본과 바이트 단위로 같았다.
       '고른 값이 내용에 반영됐는가'를 묻는 단언이 붙었으니 이 변이는 붉게 떠야 한다.
       옛 인덱스를 무시하고 늘 전체를 돌려주게 만든다 — 칩 배선은 그대로 두고 필터만 죽인다. */
    name: '칩이 목록을 안 거른다 (Q.notifList 가 늘 전체를 돌려준다)', expect: ['⑦'],
    apply: html => { const out = html.replace(/notifList\(idx\)\{[^}]*\}/, 'notifList(idx){ return Q.openCases(); }');
      return out === html ? null : out; },
  },
  {
    /* **이 변이의 목적은 결함 검출이 아니라 하네스의 독립성 증명이다.**
       승인을 큐 대상으로 재분류하면 오프라인에서 승인이 큐에 쌓인다 — 51 §3 정면 위반이고,
       나중에 연결되면 사용자가 승인한 적 없는 건이 자동 실행된다.
       하네스가 QUEUE/BLOCK 분류를 ACTION_POLICY 에서 읽어 왔다면 이 변이는 **영원히 안 잡힌다**
       (제품이 바뀐 대로 기댓값도 같이 바뀌므로). 붉게 뜬다는 것이 곧 그 목록을 계약에서
       들고 있다는 증거다. 초록으로 바뀌는 날은 누군가 그 목록을 제품에서 읽게 만든 날이다. */
    name: '승인을 큐 대상으로 재분류 (ACTION_POLICY.APPROVAL → QUEUE)', expect: ['⑤'],
    apply: html => { const out = html.replace(/APPROVAL\s*:\s*'BLOCK'/, "APPROVAL:'QUEUE'");
      return out === html ? null : out; },
  },
  {
    /* 히트 테스트가 정말 일하는지 본다 — 요소는 DOM 에 그대로 있고 위에 유리판만 덮는다.
       존재로 판정하는 검사는 이걸 100% 통과시킨다. */
    name: '컨트롤 가리기 (투명 오버레이로 덮는다)', expect: ['①'],
    apply: html => injectAtEnd(html, wrapRender(
      `var s=document.querySelector('#frameWrap .scr');if(s){var o=document.createElement('div');` +
      `o.style.cssText='position:absolute;inset:0;z-index:99999;background:transparent';` +
      `if(getComputedStyle(s).position==='static')s.style.position='relative';s.appendChild(o);}`)),
  },
];

function sigOf(report, tag) {
  return new Set((report.fails || []).filter(f => f.startsWith(`[${tag}]`)));
}

async function mutate() {
  const MUT_PRESETS = optOf('mut-presets') || 'ip15';
  const MUT_SCREENS = optOf('mut-screens');
  /* 디렉터리 이름에 pid 를 박는다 — 변이 스위트를 둘이 동시에 돌리면 공유 자리를 서로 지운다
     (셸 하네스가 실제로 그 사고를 냈다). mkdtemp 의 무작위 꼬리에 더해 누가 쓰는 자리인지도 남긴다. */
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), `mpx-act-${process.pid}-`));
  const target = path.join(dir, 'index.html');
  const pristine = fs.readFileSync(FILE, 'utf8');
  const args = extra => [__filename, target, `--presets=${MUT_PRESETS}`, ...(MUT_SCREENS ? [`--screens=${MUT_SCREENS}`] : []), '--quiet', ...extra];
  const runOne = out => {
    let log = '';
    try { log = execFileSync(process.execPath, args([`--out=${out}`]), { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }) || ''; }
    catch (e) { log = (e.stdout || '') + (e.stderr || ''); }   /* 실패 종료는 정상 — 리포트를 읽는다 */
    try { const r = JSON.parse(fs.readFileSync(out, 'utf8')); r.__log = log; return r; } catch (e) { return { __refused: true, __log: log }; }
  };

  console.log(`대상: ${FILE}`);
  console.log(`변이 스위트 — 프리셋 ${MUT_PRESETS}${MUT_SCREENS ? ` · 화면 ${MUT_SCREENS}` : ' · 41화면 전수'}\n`);
  console.log('━━ 기준선 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━');
  fs.writeFileSync(target, pristine, 'utf8');
  const base = runOne(path.join(dir, 'base.json'));
  if (!base) { console.error('기준선 측정에 실패했다 — 변이 판정 자체가 불가능하다'); process.exit(2); }
  const baseFail = Object.entries(base.checks).filter(([, c]) => !c.ok).map(([k]) => k);
  console.log(`  무결 사본: 검사 7종 중 ${baseFail.length}종 실패 [${baseFail.join(' ') || '없음'}] · 실패 항목 ${base.fails.length}건`);
  if (baseFail.length) {
    console.log('  ! 기준선이 붉다 — 아래 판정은 "그 검사의 실패 서명이 새로 늘었는가"로만 한다.');
    console.log('    (이미 붉은 검사에서 새 서명이 안 늘면 "검출"이 아니라 "판정불가"다. 초록으로 위장하지 않는다.)');
  }

  /* 변이가 '결함이 나던 조건'을 만들려면 먼저 그 조건을 말할 수 있는 판이어야 할 때가 있다.
     그런 변이는 자기 전용 기준선(pre)을 쓴다 — 같은 pre 위에서 초록이던 것이 붉어져야 검출이다.
     pre 기준선은 한 번만 재고 키로 재활용한다. */
  const preBase = {};
  const baselineFor = m => {
    if (!m.pre) return base;
    if (preBase[m.pre.key]) return preBase[m.pre.key];
    const html = m.pre.apply(pristine);
    if (html == null || html === pristine) return base;
    fs.writeFileSync(target, html, 'utf8');
    const r = runOne(path.join(dir, `pre-${m.pre.key}.json`));
    fs.writeFileSync(target, pristine, 'utf8');
    if (r) {
      const pf = Object.entries(r.checks).filter(([, c]) => !c.ok).map(([k]) => k);
      console.log(`  · 전용 기준선 [${m.pre.key}]: 실패 검사 [${pf.join(' ') || '없음'}] · 항목 ${r.fails.length}건`);
      preBase[m.pre.key] = r;
    }
    return r || base;
  };

  console.log('\n━━ 결함 주입 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━');
  const rows = [];
  let caught = 0, unknown = 0, skipped = 0;
  for (const m of MUTATIONS) {
    const myBase = baselineFor(m);
    let mutated = null;
    try { mutated = m.apply(m.pre ? (m.pre.apply(pristine) || pristine) : pristine); } catch (e) { mutated = null; }
    if (mutated == null || mutated === pristine) {
      /* **조용히 넘기지 않는다.** 앵커가 옮겨가 변이가 무력해진 채로 '적용 불가' 만 찍히면,
         그 검사는 증명된 적이 없는데 표에는 아무 붉은 줄도 안 남는다. 캐릭터 하네스가
         아이콘 스프라이트가 생기면서 </symbol> 앵커를 놓쳐 변이 3건이 조용히 죽은 적이 있다.
         변이는 검사의 자격 증명이므로, 못 붙였으면 스위트 자체가 실패해야 한다. */
      skipped++; rows.push({ name: m.name, expect: m.expect, verdict: '적용 불가(앵커 없음)', why: '대상 패턴이 소스에 없다 — 앵커가 옮겨갔거나 구현이 바뀌었다' });
      console.log(`  ✗ ${m.name} → 적용 불가 — 앵커를 찾지 못했다. 변이가 무력해졌으므로 이 검사는 증명되지 않았다.`);
      continue;
    }
    fs.writeFileSync(target, mutated, 'utf8');
    const rep = runOne(path.join(dir, 'mut.json'));
    fs.writeFileSync(target, pristine, 'utf8');
    /* 하네스가 아예 기동을 거부한 경우도 '검출'이다 — 더 이르고 더 큰 소리로 알아챈 것뿐이다.
       (예: 액션 어휘에서 approve 가 사라지면 계약 대조가 exit 2 로 막아선다.)
       다만 거부 사유가 없으면 그건 그냥 하네스가 깨진 것이므로 실패로 남긴다. */
    if (rep && rep.__refused) {
      const why = String(rep.__log || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean)[0] || '';
      const named = /제품 어휘에 없다|핵심 전역이 없다|액션 이름을 읽지 못했다|저장 도중/.test(rep.__log || '');
      rows.push({ name: m.name, expect: m.expect, verdict: named ? '검출(기동 거부)' : '측정 실패', why });
      if (named) { caught++; console.log(`  ✓ ${m.name} → 검출(기동 거부) — ${why.slice(0, 110)}`); }
      else { console.log(`  ✗ ${m.name} → 측정 실패: ${why.slice(0, 110)}`); }
      continue;
    }

    const detail = [];
    let hit = false, was = false;
    for (const tag of m.expect) {
      const b = sigOf(myBase, tag), a = sigOf(rep, tag);
      const fresh = [...a].filter(x => !b.has(x));
      const baseOk = myBase.checks[tag].ok;
      detail.push({ check: tag, baseKind: m.pre ? m.pre.key : "무결", baselineOk: baseOk, baseFails: b.size, mutFails: a.size, fresh: fresh.length, sample: fresh[0] || null });
      if (baseOk && !rep.checks[tag].ok) hit = true;                    // 초록 → 붉음. 가장 깨끗한 검출
      else if (!baseOk && fresh.length > 0) { hit = true; was = true; } // 이미 붉었지만 새 서명이 늘었다
    }
    const verdict = hit ? (was ? '검출(증분)' : '검출') : '판정불가';
    if (hit) caught++; else unknown++;
    rows.push({ name: m.name, expect: m.expect, verdict, detail });
    const d = detail[0];
    console.log(`  ${hit ? '✓' : '?'} ${m.name} → ${verdict} [${m.expect.join(',')}]`
      + ` (기준선 ${d.baseFails}건 → 변이본 ${d.mutFails}건 · 새 서명 ${d.fresh}건)`);
    if (d.sample) console.log(`      새 서명 예: ${d.sample.slice(0, 150)}`);
  }

  fs.rmSync(dir, { recursive: true, force: true });
  const outFile = path.join(OUT, '상호작용-변이.json');
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(outFile, JSON.stringify({ generated: new Date().toISOString(), file: FILE,
    presets: MUT_PRESETS, screens: MUT_SCREENS || '전수',
    baseline: { failedChecks: baseFail, fails: base.fails.length }, rows }, null, 2), 'utf8');

  console.log(`\n━━ 결과 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
  console.log(`주입 ${MUTATIONS.length - skipped}건 · 검출 ${caught}건 · 판정불가 ${unknown}건 · 적용 불가 ${skipped}건`);
  if (skipped) console.log('앵커를 못 찾은 변이가 있다 — 그 검사는 증명되지 않았다. 앵커를 고칠 것.');
  console.log(`리포트: ${path.relative(ROOT, outFile)}`);
  if (unknown) console.log('판정불가가 남아 있다 — 런타임이 들어온 뒤 다시 돌려 검출로 바뀌는지 확인할 것.');
  if (caught === 0) { console.log('한 건도 검출하지 못했다 — 검사가 공허하거나 변이가 조건을 재현하지 못했다.'); process.exit(1); }
  if (skipped || unknown) process.exit(1);
}

(async () => {
  try { if (has('mutate')) await mutate(); else await run(); }
  catch (e) { console.error('하네스가 죽었다: ' + ((e && e.stack) || e)); process.exit(2); }
})();
