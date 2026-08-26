import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

/**
 * **조작 뒤에 나타나는 문구는 낭독기에도 도달한다** (PLAN_59 Phase 5 · 리뷰 D-11 · B-03).
 *
 * ## 🔴 무엇이 있었나
 *
 * `{error ? <p className="shell-warn">{error}</p> : null}` 형태가 `role`·`aria-live` 없이
 * 흩어져 있었다. 그 문구는 **사용자가 무언가 누른 뒤에** 나타나므로, live 영역 밖에 있으면
 * 화면을 보지 않는 사용자에게는 **아무 일도 일어나지 않은 것**이 된다(WCAG 2.2 AA 4.1.3).
 * 같은 레포에 옳은 형태가 이미 있다 — `LoginForm` 은 오류에 `role="alert"`, 성공에
 * `role="status"` 를 갈라 쓴다.
 *
 * ## 🔒 왜 소스를 읽나
 *
 * 리뷰가 이 결함을 **화면으로 재현하지 못했다** — 읽기 전용 상태에서는 그 자리에 도달할
 * 수 없어 25화면을 다 열어도 `.shell-warn` 이 한 건도 렌더되지 않았다(그래서 P3 였다).
 * 브라우저로 못 닿는 자리는 **소스가 유일한 관측 지점**이다.
 *
 * ## ⚠️ 정적 문구는 대상이 아니다
 *
 * 항상 떠 있는 안내(*"먼저 매장을 등록해야…"*)는 나타나는 사건이 아니므로 live 영역이
 * 필요 없다. 그래서 **내용에 JSX 식(`{…}`)이 있는 것**만 센다 — 값이 바뀌어 나타나는 것들이다.
 */

const ROOT = join(process.cwd(), '..');
const SCAN_DIRS = ['web/components', 'web/app'];

/** 🔒 주석을 걷어낸다 — 설명은 대상 안에 산다([[grep-shaped-conclusions]]). */
function stripComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
}

function tsxFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...tsxFiles(full));
    else if (entry.name.endsWith('.tsx') && !entry.name.endsWith('.test.tsx')) out.push(full);
  }
  return out;
}

/** 알림 성격의 클래스 — 이 중 하나를 쓰면서 값이 바뀌어 나타나면 live 영역이어야 한다. */
const ANNOUNCING = ['shell-warn', 'shell-notice', 'toast', 'reg-notice'];

type Finding = { file: string; snippet: string };

function announcingWithoutRole(source: string): string[] {
  const clean = stripComments(source);
  const found: string[] = [];
  /*
    🔴 **처음엔 요소 전체를 한 정규식으로 잡았는데, 바깥 요소가 매치되면 `matchAll` 이
       그 안쪽을 통째로 삼켜** 안에 있는 알림들을 건너뛰었다 — 리뷰가 지목한 넷 중 셋을
       못 봤고 검사는 **0건으로 초록**이었다. 열거 도구의 성질을 결론으로 읽을 뻔했다
       ([[grep-shaped-conclusions]]).
    🔒 그래서 **여는 태그만** 훑고(소비하지 않는다), 내용은 그 지점부터 따로 찾는다.
  */
  const openTag = /<([A-Za-z][\w.]*)((?:[^>"'{]|"[^"]*"|'[^']*'|\{[^}]*\})*)>/g;
  for (const match of clean.matchAll(openTag)) {
    const [full, tag, attrs] = match;
    if (attrs.trimEnd().endsWith('/')) continue; // 자기 닫음 — 내용이 없다
    const cls = /className=(?:"([^"]*)"|\{`([^`]*)`\})/.exec(attrs);
    const classes = (cls?.[1] ?? cls?.[2] ?? '').split(/\s+/);
    if (!ANNOUNCING.some((name) => classes.includes(name))) continue;
    if (/\brole=|\baria-live=/.test(attrs)) continue;
    const start = (match.index ?? 0) + full.length;
    const close = clean.indexOf(`</${tag}>`, start);
    const children = close === -1 ? '' : clean.slice(start, close);
    // 내용이 고정 문자열이면 "나타나는" 사건이 아니다.
    if (!children.includes('{')) continue;
    found.push(children.replace(/\s+/g, ' ').trim().slice(0, 48));
  }
  return found;
}

describe('알림 문구의 live 영역', () => {
  it('🔒 값이 바뀌어 나타나는 알림에는 role 이 있다', () => {
    const findings: Finding[] = [];
    let scanned = 0;
    for (const dir of SCAN_DIRS) {
      for (const file of tsxFiles(join(ROOT, dir))) {
        const source = readFileSync(file, 'utf8');
        /* 🔒 **서버 컴포넌트는 대상이 아니다.** 그 출력은 렌더 뒤에 바뀌지 않으므로
           "나중에 나타나는 문구" 가 될 수 없고, 첫 렌더는 페이지 전체가 낭독된다.
           live 영역은 *조작 뒤에 생기는* 것을 위한 장치다(WCAG 4.1.3). */
        if (!/^['"]use client['"]/m.test(source)) continue;
        scanned += 1;
        for (const snippet of announcingWithoutRole(source)) {
          findings.push({ file: file.slice(ROOT.length + 1).replace(/\\/g, '/'), snippet });
        }
      }
    }
    expect(
      findings.map((f) => `${f.file} — ${f.snippet}`).sort(),
      '조작 뒤 나타나는 문구가 live 영역 밖에 있다 — 화면을 보지 않는 사용자에게는 '
        + '아무 일도 일어나지 않은 것이 된다(WCAG 2.2 AA 4.1.3)',
    ).toEqual([]);
  });

  it('🔒 양성 대조 — 검사기가 실제로 잡는다', () => {
    // role 없는 동적 알림: 잡혀야 한다.
    expect(
      announcingWithoutRole('const a = <p className="shell-warn">{error}</p>;'),
    ).toHaveLength(1);
    // 여러 줄이어도 잡혀야 한다 — 단일 행 grep 이 놓치던 모양이다.
    expect(
      announcingWithoutRole('<p\n  className="shell-warn"\n>\n  {error}\n</p>'),
    ).toHaveLength(1);
  });

  it('🔒 음성 대조 — 옳은 것을 잡지 않는다', () => {
    // role 이 있으면 통과.
    expect(
      announcingWithoutRole('<p className="shell-warn" role="alert">{error}</p>'),
    ).toEqual([]);
    // 고정 문구는 나타나는 사건이 아니다.
    expect(
      announcingWithoutRole('<p className="shell-warn">먼저 매장을 등록해야 합니다.</p>'),
    ).toEqual([]);
    // 주석 안의 예시에 반응하지 않는다.
    expect(
      announcingWithoutRole('/* <p className="shell-warn">{error}</p> */ const x = 1;'),
    ).toEqual([]);
  });
});

/**
 * 로딩 문구 — 이 말이 보이면 그 자리는 **살아 있음**을 보여야 한다.
 *
 * 🔴 리뷰 실측(B-11 · E-04): 잰 11화면 전부 `aria-busy` 0 · 진행 표시 0 · 스켈레톤 0.
 *    20초 지연을 걸어도 2초 때와 **한 글자도 다르지 않았다.** 같은 모양의 정지한 로딩
 *    한 줄이 13곳인데 살아 있음 표시가 붙은 것은 **0곳**이었다.
 * 🔒 처방은 이 레포가 이미 적어 두었다(`.asst-pending` 주석) — 그것이 한 곳에만 있었다.
 */
const LOADING_PHRASE = /불러오는 중|불러오고 있|확인하는 중/;

function loadingWithoutBusy(source: string): string[] {
  const clean = stripComments(source);
  const found: string[] = [];
  const openTag = /<([A-Za-z][\w.]*)((?:[^>"'{]|"[^"]*"|'[^']*'|\{[^}]*\})*)>/g;
  for (const match of clean.matchAll(openTag)) {
    const [full, tag, attrs] = match;
    if (attrs.trimEnd().endsWith('/')) continue;
    /* ⚠️ **등재된 면제 — `<option>`.** 선택 목록의 항목에는 숨쉬는 점을 붙일 수 없고
       (브라우저가 그 안의 마크업을 그리지 않는다) `aria-busy` 도 항목이 아니라 **`<select>`
       가** 져야 한다. 그래서 여기서는 빼고, 그 자리는 부모에 `aria-busy` 를 단다. */
    if (tag === 'option') continue;
    const start = (match.index ?? 0) + full.length;
    const close = clean.indexOf(`</${tag}>`, start);
    if (close === -1) continue;
    const children = clean.slice(start, close);
    // 🔒 **직접 자식만** 본다 — 조상까지 세면 화면 전체가 로딩으로 잡힌다.
    if (children.includes('<')) continue;
    if (!LOADING_PHRASE.test(children)) continue;
    if (/aria-busy=/.test(attrs)) continue;
    found.push(children.replace(/\s+/g, ' ').trim().slice(0, 40));
  }
  return found;
}

describe('로딩 표시', () => {
  it('🔒 "불러오는 중" 이라고 말하는 자리에는 aria-busy 가 있다', () => {
    const findings: string[] = [];
    for (const dir of SCAN_DIRS) {
      for (const file of tsxFiles(join(ROOT, dir))) {
        const rel = file.slice(ROOT.length + 1).replace(/\\/g, '/');
        for (const snippet of loadingWithoutBusy(readFileSync(file, 'utf8'))) {
          findings.push(`${rel} — ${snippet}`);
        }
      }
    }
    expect(
      findings.sort(),
      '로딩 문구에 `aria-busy` 가 없다 — 정지한 회색 한 줄은 "멈췄다" 로도 읽힌다',
    ).toEqual([]);
  });

  it('🔒 양성·음성 대조', () => {
    expect(loadingWithoutBusy('<p role="status">업무를 불러오는 중입니다.</p>')).toHaveLength(1);
    expect(loadingWithoutBusy('<p aria-busy="true">업무를 불러오는 중입니다.</p>')).toEqual([]);
    // 로딩이 아닌 문구는 대상이 아니다.
    expect(loadingWithoutBusy('<p role="status">3건 처리했습니다.</p>')).toEqual([]);
  });
});
