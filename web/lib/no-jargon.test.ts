/**
 * 사용자 표면에 **내부 어휘가 없다** (PLAN_55 Phase 4/D).
 *
 * ## 🔴 왜 필요한가
 *
 * 이 레포는 결정 근거를 주석으로 길게 적는 관습이 있다. 그래서 `Outbox`·`멱등`·`projection`
 * 같은 낱말이 소스 어디에나 있고, **그중 일부는 화면에도 나간다.** 둘을 눈으로 가르는
 * 것은 불가능하다 — 실제로 `/ops` 의 *"심화 화면 열기"* 와 `/ops/schedule` 의
 * *"공유 발송은 Outbox 를 지나며"* 가 라이브 DOM 측정으로만 드러났다(2026-08-25).
 *
 * ## 🔒 주석을 걷어내고 **JSX 텍스트만** 본다
 *
 * 이 레포는 *"설명은 대상 안에 산다"* 를 이미 겪었다 — 주석 밀도가 높을수록 문자열
 * 센서가 헛맞고, 심지어 **결함을 고친 정정문이 옛 문구를 인용해** 센서를 빨갛게 만든다.
 * 그래서 주석·`import`·문자열 리터럴이 아닌 **JSX 사이 텍스트 노드**만 검사한다.
 *
 * ⚠️ 이 센서는 SSR 렌더가 아니라 **소스**를 본다. 서버가 내려주는 값(enum 원문 등)은
 *    여기서 못 잡는다 — 그쪽은 `feature-vocab.ts` 매핑과 라이브 측정의 몫이다.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

import { describe, expect, it } from 'vitest';

const ROOTS = ['app', 'components'];

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path, out);
    else if (path.endsWith('.tsx') && !path.includes('.test.')) out.push(path);
  }
  return out;
}

/**
 * 주석을 지운 뒤, JSX 여는/닫는 태그 **사이의 텍스트**만 남긴다.
 *
 * ⚠️ **처음 쓴 버전은 코드를 텍스트로 오인했다.** `>` 와 `<` 사이를 그냥 집으면
 *    `(a) => { idempotencyKey: ... }` 의 화살표가 여는 `>` 로 읽혀 코드 줄이 통째로
 *    딸려 왔다(`idempotencyKey` 7건 오탐). 그래서 **코드 냄새가 나는 조각을 버린다** —
 *    화면 문구에는 백틱·세미콜론·화살표·중괄호가 나오지 않는다.
 */
export function jsxText(source: string): string {
  const withoutComments = source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1 ');
  const chunks: string[] = [];
  for (const match of withoutComments.matchAll(/>([^<>]+)</g)) {
    const raw = match[1];
    // `{...}` 표현식은 코드다. 지운 **뒤에도** 중괄호가 남으면 그 조각은 코드다.
    const text = raw.replace(/\{[^{}]*\}/g, ' ').trim();
    if (!text) continue;
    if (/[`;{}]|=>|=\s|\(\)/.test(text)) continue;
    chunks.push(text);
  }
  return chunks.join('\n');
}

/**
 * `.ts` **라벨 표의 값** 중 사람이 읽는 것만 남긴다.
 *
 * 🔴 **`jsxText()` 로는 여기에 닿지 못한다.** 백엔드 enum 을 사람 말로 옮기는 표는
 *    `.ts` 에 살고(`BASIS_LABEL` 등), 화면은 그 표를 통해서만 문자열을 얻는다. 그래서
 *    *"소스에 은어가 없다"* 가 참인 채로 **화면에는 은어가 떠 있었다** —
 *    케이스 상세가 `상태 근거: 내부 상태` 라고 말하고 있었다(실측 2026-08-25).
 *
 * 🔒 **한글이 든 값만 본다.** 계약 값(`PROPOSAL_ONLY`·`record_missing`·`SERVER_PROJECTION`)은
 *    화면 문구가 아니라 백엔드와 맞추는 토큰이라 번역 대상이 아니다. 한글이 섞였다는 것이
 *    *"사람에게 보여줄 문장"* 의 가장 단순하고 안정적인 표지다 — 파일명이나 상수명으로
 *    가르려 하면 목록이 곧 낡는다.
 */
export function labelValues(source: string): string {
  const withoutComments = source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1 ');
  const values: string[] = [];
  for (const match of withoutComments.matchAll(/^\s*'?[A-Za-z_][A-Za-z0-9_.-]*'?\s*:\s*'([^']+)'/gm)) {
    const value = match[1];
    if (/[가-힣]/.test(value)) values.push(value);
  }
  return values.join('\n');
}

/**
 * 🔒 **관리자 전용 표면은 뺀다.** `/agent-ops` 는 우리 팀이 보는 운영 콘솔이라 `Outbox`
 *    가 정확한 이름이다. 점주 표면과 같은 규칙을 씌우면 그쪽 화면이 뜻을 잃는다.
 */
const OPERATOR_SURFACES = [
  join('components', 'SurfaceClient.tsx'),
  join('app', 'agent-ops'),
];

/**
 * 금지 규칙. 세 번째 칸은 **이 말이 정당한 파일**이다.
 *
 * 🔴 어떤 말은 한 화면에서 거짓이고 다른 화면에서 참이다. 전역 금지로 적으면 참인 쪽이
 *    지워지고, 그러면 그 화면이 뜻을 잃는다.
 *
 * 🔒 예외는 **무언가를 실제로 걸러내야** 한다 — 아래 양성 대조가 그것을 확인한다.
 */
type BanRule = {
  readonly label: string;
  readonly pattern: RegExp;
  /** 이 말이 정당한 파일. 🔒 아래 양성 대조가 **항목마다** 실효를 확인한다. */
  readonly exempt?: readonly string[];
  /**
   * 어디를 보는가. 기본은 `'jsx'` — `>…<` 조각만 본다.
   *
   * 🔴 **`'jsx'` 는 JSX 표현식이 섞인 문장에 닿지 못한다.** 추출기가 코드 냄새(`===`,
   *    중괄호)가 나는 조각을 통째로 버리기 때문이다. 손익분기 줄이 정확히 그 모양이라,
   *    씨앗을 심어도 검사가 초록이었다(실측 2026-08-25).
   *
   * 🔒 `'source'` 는 **주석만 걷어낸 원본 전체**를 본다. 식별자에 한글을 못 쓰므로
   *    한글 전용 패턴에만 안전하다 — 영문 패턴(`Outbox`)에 쓰면 변수명에 헛맞는다.
   */
  readonly scope?: 'jsx' | 'source';
};

/*
  ⚠️ **튜플이 아니라 객체다.** 처음엔 `readonly [label, pattern, exempt?, scope?]` 였는데,
     선택 칸이 둘이 되자 `it.each` 의 전개 추론이 무너져 `pattern` 이
     `string | RegExp | readonly string[]` 로 좁혀졌다 — 칸을 늘릴 때마다 깨지는 모양이다.
*/

/** 주석만 걷어낸 원본. 🔒 `jsxText` 와 **같은 규칙**으로 지운다(사본이 갈리지 않게). */
export function withoutComments(source: string): string {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1 ');
}

const BANNED: readonly BanRule[] = [
  { label: '내부 큐 이름', pattern: /\bOutbox\b/ },
  { label: '멱등', pattern: /멱등|idempotenc/i },
  { label: '프로젝션', pattern: /프로젝션|projection/i },
  { label: '은어 — 심화 화면', pattern: /심화 화면/ },
  { label: '은어 — 내부 상태', pattern: /내부 상태/ },
  {
    label: '영문 enum 원문',
    pattern: /\b(?:PROPOSAL_ONLY|USER_INPUT|approval_required|record_missing|confirmed_absence)\b/,
  },
  /*
    🔴 **은퇴한 화면 이름이 아이콘 `<title>` 로 살아 있었다** (실측 2026-08-25).
       `/settings/policy` 는 `자동 처리 권한` 으로 이름을 바꿨는데, 스프라이트의
       `ic-shield` 만 구 이름 `정책 · 위임` 을 들고 있었다. SVG `<title>` 은 장식이
       아니라 **스크린리더가 읽고 툴팁으로 뜨는 이름**이라 사용자 표면이다.
       그런데 눈에 보이는 글자가 아니어서 화면을 아무리 봐도 안 보인다 —
       데모 스위트가 `getByText` 로 집어서야 드러났다.

    ⚠️ `위임` 전체를 막지 않는다. `위임 정책` 은 정책 **참조 종류**의 이름이고
       (`lib/policy-identity.ts`) 그것까지 함께 지우면 근거 추적성이 사라진다.
       은퇴한 것은 **화면 이름** 하나다 — 검사도 딱 그것이어야 한다.
  */
  { label: '은퇴한 화면 이름', pattern: /정책\s*·\s*위임/ },
  /*
    🔴 **금지된 주장** (PLAN_56 Phase 3 · D3b). 마진·공헌이익 화면은 고정비를 **뺀 적이
       없다** — 그래서 백엔드가 `forbidden_claims` 에 `operating_profit` 을 실어 보낸다.
       손익분기는 *신고한 고정비 기준 추정* 이라 다른 주장이고, 그것만 `allowed_claims`
       로 명시 허용된다. 벽을 넘은 것이 아니라 **고쳐 적은 것**이다.

    ⚠️ **전역 금지가 아니다.** 입지 시나리오 브리프(F-성장)는 임대료를 **가정으로 받아
       넣어** 계산하므로 그쪽의 영업이익은 정확한 이름이고, 어휘표의 *"영업이익이
       아닙니다"* 는 면책문이다. 둘 다 남긴다.
  */
  {
    label: '금지된 주장 — 영업이익',
    pattern: /영업\s*이익/,
    exempt: ['live-feature-types.ts', 'feature-vocab.ts'],
    // 🔒 손익분기 문장은 JSX 표현식과 한 조각에 섞여 있어 `'jsx'` 로는 안 보인다.
    scope: 'source',
  },
];

const FILES = ROOTS.flatMap((root) => walk(join(process.cwd(), root)));

/** 라벨 표가 사는 곳. 🔒 `walk` 는 `.tsx` 만 집으므로 여기는 따로 센다. */
function walkTs(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walkTs(path, out);
    else if (path.endsWith('.ts') && !path.includes('.test.')) out.push(path);
  }
  return out;
}

const LABEL_FILES = walkTs(join(process.cwd(), 'lib'));

describe('사용자 표면에 내부 어휘가 없다', () => {
  it('🔒 양성 대조 — 파서가 JSX 텍스트를 실제로 뽑는다', () => {
    // 열거가 공허하면 아래 검사가 전부 무의미하다(`register-gaps-as-sensors`).
    expect(FILES.length).toBeGreaterThan(40);
    const sample = jsxText('<p>{/* Outbox 주석 */}공유 발송은 Outbox 를 지납니다</p>');
    expect(sample).toContain('공유 발송은 Outbox 를 지납니다');
  });

  it('🔒 양성 대조 — 주석과 문자열은 걷어낸다', () => {
    // ⚠️ 이 단언이 없으면 센서는 **정정문을 인용한 주석**에 헛맞는다. 이 레포가 겪은 일이다.
    expect(jsxText('/* Outbox 가 집행한다 */\n<p>승인 후 발송됩니다</p>')).not.toContain('Outbox');
    expect(jsxText('// 심화 화면 열기 링크\n<p>체크리스트 현황 보기</p>')).not.toContain('심화 화면');
  });

  it.each(BANNED)('$label 가 화면 문구에 없다', ({ pattern, exempt }) => {
    const hits: string[] = [];
    for (const file of FILES) {
      const relative = file.replace(process.cwd(), '').replace(/\\/g, '/');
      if (OPERATOR_SURFACES.some((allowed) => file.includes(allowed))) continue;
      if (exempt?.some((allowed) => file.includes(allowed))) continue;
      for (const line of jsxText(readFileSync(file, 'utf8')).split('\n')) {
        if (pattern.test(line)) hits.push(`${relative}: ${line.slice(0, 60)}`);
      }
    }
    expect(hits, `화면 문구에 내부 어휘가 남아 있다:\n${hits.join('\n')}`).toEqual([]);
  });

  it.each(BANNED.filter((rule) => rule.scope === 'source'))(
    '$label 가 소스 어디에도 없다 (주석 제외)',
    ({ pattern, exempt }) => {
      const hits: string[] = [];
      for (const file of [...FILES, ...LABEL_FILES]) {
        const relative = file.replace(process.cwd(), '').replace(/\\/g, '/');
        if (OPERATOR_SURFACES.some((allowed) => file.includes(allowed))) continue;
        if (exempt?.some((allowed) => file.includes(allowed))) continue;
        for (const line of withoutComments(readFileSync(file, 'utf8')).split('\n')) {
          if (pattern.test(line)) hits.push(`${relative}: ${line.trim().slice(0, 70)}`);
        }
      }
      expect(hits, `금지된 주장이 남아 있다:\n${hits.join('\n')}`).toEqual([]);
    },
  );

  it('🔒 양성 대조 — `source` 검사가 JSX 표현식이 섞인 문장에 실제로 닿는다', () => {
    /*
      🥇 이 대조가 이 파일에서 가장 중요한 줄이다. `jsxText` 로 같은 문장을 넣으면
         **아무것도 안 나온다** — 그것이 이 범위를 새로 만든 이유다.
    */
    /*
      ⚠️ **모양이 충실해야 한다.** 닫힌 `{…}` 하나만 섞은 문장은 추출기가 지우고 넘어가므로
         `jsxText` 가 **잡아 버린다**(첫 판이 그렇게 헛통과했다). 실제로 못 보게 만드는 것은
         **같은 조각 안에서 닫히지 않는 중괄호** — 뒤에 JSX 가지가 이어지는 삼항이 그 모양이다.
    */
    const sentence = [
      '<p>하루 <strong>{krw(x)}</strong> 을 팔면 영업이익이 0이 됩니다.',
      '{done ? (',
      '<span>넘었습니다</span>) : null}</p>',
    ].join('\n');
    expect(jsxText(sentence)).not.toContain('영업이익');
    expect(withoutComments(sentence)).toContain('영업이익');
    // 주석은 여전히 걷어낸다 — 정정문을 인용한 주석에 헛맞으면 안 된다.
    expect(withoutComments('/* 영업이익이라 부르지 않는다 */\n<p>공헌이익</p>')).not.toContain('영업이익');
  });

  it('🔒 `source` 범위를 쓰는 규칙이 실재한다 — 빈 갈래는 검사가 아니다', () => {
    expect(BANNED.filter((rule) => rule.scope === 'source').length).toBeGreaterThan(0);
  });

  it.each(BANNED)('$label 가 라벨 표의 사람용 문구에 없다', ({ pattern, exempt }) => {
    const hits: string[] = [];
    for (const file of LABEL_FILES) {
      const relative = file.replace(process.cwd(), '').replace(/\\/g, '/');
      if (OPERATOR_SURFACES.some((allowed) => file.includes(allowed))) continue;
      if (exempt?.some((allowed) => file.includes(allowed))) continue;
      for (const value of labelValues(readFileSync(file, 'utf8')).split('\n')) {
        if (pattern.test(value)) hits.push(`${relative}: ${value.slice(0, 60)}`);
      }
    }
    expect(hits, `라벨 표에 내부 어휘가 남아 있다:\n${hits.join('\n')}`).toEqual([]);
  });

  it('🔒 양성 대조 — 라벨 추출기가 사람용 값만 집는다', () => {
    // 열거가 공허하면 위 검사가 전부 무의미하다.
    expect(LABEL_FILES.length).toBeGreaterThan(30);
    const sample = labelValues("const T = {\n  INTERNAL_STATE: '내부 상태',\n  RAW: 'PROPOSAL_ONLY',\n};");
    expect(sample).toContain('내부 상태');
    // 계약 토큰은 번역 대상이 아니다 — 집으면 머지 소음이 되고 목록이 죽는다.
    expect(sample).not.toContain('PROPOSAL_ONLY');
  });

  it('🔒 양성 대조 — 실제 표에서 사람용 값을 실제로 뽑는다', () => {
    const basis = labelValues(readFileSync(join(process.cwd(), 'lib', 'case-labels.ts'), 'utf8'));
    expect(basis).toContain('승인 기록');
  });

  /*
    🔴 **어휘 검사 둘 다 이것을 못 잡는다.** `jsxText()` 는 `{item.user_attention}` 을 코드로
       보고 버리고, 라벨 표 검사는 표 **안**만 본다. 그런데 화면에는 계약값이 그대로
       뜬다 — `/ops` 가 `해운대점 · decision` 이라고 적고 있었다(실측 2026-08-25).

    🔒 그래서 **자리**를 검사한다: 계약 enum 필드는 JSX 에 맨몸으로 놓이면 안 되고
       반드시 `label(…)` 을 지나야 한다. 값 목록이 아니라 **경로**를 고정하는 검사라
       백엔드가 enum 을 넓혀도 낡지 않는다.
  */
  const ENUM_FIELDS = [
    'user_attention',
    'execution_status',
    'status_basis',
    'risk_tier',
    'completion_verdict',
    'userAttention',
    'executionStatus',
    'statusBasis',
  ] as const;

  /**
   * 🔒 `[surface]` 프로토타입의 **근거 덤프**는 예외다. `<dt>execution</dt>` 옆의 원문이
   *    바로 그 패널이 보여주려는 것이다 — 옮기면 패널의 목적이 사라진다.
   */
  const RAW_ENUM_ALLOWED = [join('components', 'LiveFeatureSurface.tsx')];

  it('🔒 계약 enum 을 JSX 에 맨몸으로 그리지 않는다 — 반드시 label() 을 지난다', () => {
    const pattern = new RegExp(
      String.raw`\{\s*[A-Za-z_][A-Za-z0-9_?.\[\]]*\.(` + ENUM_FIELDS.join('|') + String.raw`)\s*\}`,
      'g',
    );
    const hits: string[] = [];
    for (const file of FILES) {
      if (RAW_ENUM_ALLOWED.some((allowed) => file.includes(allowed))) continue;
      const relative = file.replace(process.cwd(), '').replace(/\\/g, '/');
      const source = readFileSync(file, 'utf8').replace(/\/\*[\s\S]*?\*\//g, ' ');
      for (const match of source.matchAll(pattern)) hits.push(`${relative}: ${match[0]}`);
    }
    expect(hits, `계약값이 화면으로 샌다 — label() 로 감싸라:\n${hits.join('\n')}`).toEqual([]);
  });

  it('🔒 양성 대조 — 그 검사가 실제로 맨몸 렌더를 집는다', () => {
    const pattern = new RegExp(
      String.raw`\{\s*[A-Za-z_][A-Za-z0-9_?.\[\]]*\.(` + ENUM_FIELDS.join('|') + String.raw`)\s*\}`,
    );
    expect(pattern.test('<span>{item.user_attention}</span>')).toBe(true);
    // 감싼 것은 통과해야 한다 — 아니면 옳은 코드를 막는 검사가 된다.
    expect(pattern.test('<span>{label(ATTENTION_LABEL, item.user_attention)}</span>')).toBe(false);
  });

  it('🔒 예외 목록이 실제로 무언가를 걸러낸다', () => {
    // 예외가 필요 없어지면 지운다. 필요 없는 예외는 다음 누수를 통과시킨다.
    const allowed = FILES.filter((file) =>
      RAW_ENUM_ALLOWED.some((entry) => file.includes(entry)),
    );
    expect(allowed.length).toBe(1);
    expect(readFileSync(allowed[0], 'utf8')).toContain('{view.executionStatus}');
  });

  it('🔒 규칙별 예외가 실제로 무언가를 걸러낸다 — 공허한 예외는 다음 누수를 통과시킨다', () => {
    /*
      🥇 이 단언이 없으면 예외 문자열에 오타를 내도 검사가 **초록으로 남는다** —
         예외는 걸러낸 것이 없고(오타), 규칙은 어차피 위반이 없으니 둘 다 조용하다.
    */
    const scoped = BANNED.filter((rule) => rule.exempt?.length);
    expect(scoped.length).toBeGreaterThan(0);
    for (const { label, pattern, exempt } of scoped) {
      /*
        🔴 **항목마다** 센다. 목록 전체로 세면 두 항목 중 하나에 오타를 내도 나머지가
           맞아 통과하고, 오타 난 예외는 아무것도 안 가리는 채로 영원히 남는다
           (뮤테이션이 실제로 그렇게 빠져나갔다 — 2026-08-25).
      */
      for (const entry of exempt!) {
        const matched = [...FILES, ...LABEL_FILES].filter((file) => file.includes(entry));
        expect(matched.length, `${label}: 예외 '${entry}' 가 어떤 파일도 가리키지 않는다`)
          .toBeGreaterThan(0);
        // 그 파일이 **실제로** 그 말을 쓴다 — 안 쓰면 예외를 지워야 한다.
        const uses = matched.some((file) => pattern.test(withoutComments(readFileSync(file, 'utf8'))));
        expect(uses, `${label}: 예외 '${entry}' 가 필요 없다 — 지워라`).toBe(true);
      }
    }
  });

  it('🔒 허용 목록이 실제로 무언가를 걸러낸다 — 빈 목록은 규칙이 아니다', () => {
    // 관리자 표면을 빼는 예외가 **필요하다는 것**을 확인한다. 필요 없어지면 예외를 지운다.
    const operator = FILES.filter((file) =>
      OPERATOR_SURFACES.some((allowed) => file.includes(allowed)),
    );
    expect(operator.length).toBeGreaterThan(0);
    expect(operator.some((file) => /\bOutbox\b/.test(jsxText(readFileSync(file, 'utf8'))))).toBe(
      true,
    );
  });
});
