/**
 * QA 라운드 하네스 계약 — 포트·DSN·차단 목록의 정본.
 *
 * 🔒 **이 스위트는 루트 `.env` 를 읽지 않는다.** 그 파일의 `DATABASE_URL` 은 hosted Supabase
 *    풀러를 가리키고 `SUPABASE_URL`·`SUPABASE_JWKS_URL` 은 서로 다른 운영 프로젝트다
 *    (Phase 0 실측). 여기 상수가 전부를 정하고, 아래 `BLOCKED_ENV` 가 상속된 값을 덮는다.
 *
 * 🔒 **DB 는 `storeos_qa` 다 — `storeos_dev` 도 `storeos_live` 도 아니다.** 데모 시드와 등록
 *    flow 하네스가 서로를 두 번 파괴한 전례가 있다(`AGENTS.md` §E). QA 는 자기 DB 를 쓴다.
 *    `storeos` 는 pytest 공유 DB 라 어느 경우에도 건드리지 않는다.
 */

/** live(3100/8100)·demo(3200/8200) 와 겹치지 않는 대역. */
export const QA_WEB_PORT = 3300;
export const QA_API_PORT = 8300;
export const QA_LLM_STUB_PORT = 8399;

/**
 * 🔴 `127.0.0.1` 이 아니라 `localhost` 다. Next 16 dev 는 `/_next/*` 를 교차 출처로 보고
 *    차단하는데, 그 결과가 오류가 아니라 **조용한 미하이드레이션**이다 — `fill()` 은
 *    성공하고 값도 DOM 에 남는데 `onChange` 가 React 에 닿지 않아 버튼이 영원히 disabled 다
 *    (`AGENTS.md` §E 실측). 증상이 원인을 전혀 가리키지 않으므로 상수로 못박는다.
 */
export const QA_BASE_URL = `http://localhost:${QA_WEB_PORT}`;
export const QA_API_URL = `http://127.0.0.1:${QA_API_PORT}`;
export const QA_LLM_STUB_URL = `http://127.0.0.1:${QA_LLM_STUB_PORT}`;

export const QA_DSN_APP = 'postgresql://app:app@127.0.0.1:5433/storeos_qa';
export const QA_DSN_ADMIN = 'postgresql://postgres:postgres@127.0.0.1:5433/storeos_qa';

/** 시드가 만드는 테넌트 A. IDOR 시나리오의 "본인" 쪽. */
export const QA_TENANT_A = '11111111-1111-1111-1111-111111111111';
/**
 * QA 픽스처가 만드는 테넌트 B. IDOR 시나리오의 "타인" 쪽 — 여기 것은 절대 보이면 안 된다.
 *
 * 🔴 **`2…` 대역을 쓰지 않는다.** 시드가 만드는 *매장* ID 가
 *    `22222222-2222-4222-8222-222222222222` 라(실측), 타 테넌트 표식을 같은 대역에 두면
 *    "타 테넌트 것이 새어 나왔다" 와 "내 매장 ID 가 보인다" 가 눈으로 구별되지 않는다.
 *    `MUST_NOT_CONTAIN` 이 그 둘을 못 가르면 IDOR 검사가 엉뚱한 것을 재게 된다.
 */
export const QA_TENANT_B = '33333333-3333-4333-8333-333333333333';
export const QA_STORE_B = '33333333-3333-4333-8333-3333333333b1';

/**
 * 🔒 **차단 목록 — 빈 문자열로 덮는다.**
 *
 * Playwright 의 `webServer.env` 는 부모 환경을 **대체가 아니라 병합**한다. 그래서 "우리가 안
 * 넣었으니 없다"는 참이 아니다 — 셸에 export 돼 있으면 그대로 자식에게 간다.
 * 명시적으로 비워야 fail-closed 가 된다.
 *
 * ⚠️ 그리고 "미설정이라 안전하다"를 믿지 않는다. 옵션을 안 넘기면 미설정이 아니라 *동작*이
 *    되는 전례가 이 레포에 있다(`hard-fail-default-needs-a-supplier`). 각 차단은
 *    `00-preflight.spec.ts` 가 **실제로 닫혔는지** 확인한다.
 */
export const BLOCKED_ENV: Record<string, string> = {
  // hosted Supabase — 이 스위트가 운영 DB 를 볼 이유가 없다
  SUPABASE_URL: '',
  SUPABASE_JWKS_URL: '',
  SUPABASE_SECRET_KEY: '',
  SUPABASE_SERVICE_ROLE_KEY: '',
  SUPABASE_ANON_KEY: '',
  // 외부 정부·결제 API — 켜져 있으면 에이전트 루프가 실요청을 낸다
  DATA_GO_KR_API_KEY: '',
  BIZINFO_CRTFC_KEY: '',
  NTS_SERVICE_KEY: '',
  TOSSPLACE_ACCESS_TOKEN: '',
  CODEF_ACCESS_TOKEN: '',
  // 외부 검색 — 비용이 조용히 늘어난다
  TAVILY_API_KEY: '',
  // 트레이스 싱크 — QA 실행이 운영 Langfuse 로 새지 않는다
  LANGFUSE_PUBLIC_KEY: '',
  LANGFUSE_SECRET_KEY: '',
  OTEL_EXPORTER_OTLP_ENDPOINT: '',
};

/**
 * L1·L2 에서 프로바이더를 스텁으로 돌린다.
 *
 * 🥇 `DEEPSEEK_API_KEY` 는 **스텁이 무시한다.** `ChatDeepSeek` 은 api_base 가 기본값일 때만
 *    키를 요구하므로(chat_models.py:230) 여기서는 형식만 채우면 된다 — 실 키를 넣지 않는다.
 */
export const QA_LLM_ENV: Record<string, string> = {
  DEEPSEEK_API_BASE: QA_LLM_STUB_URL,
  OPENAI_BASE_URL: QA_LLM_STUB_URL,
  DEEPSEEK_API_KEY: 'qa-stub-key-not-a-real-credential',
  OPENAI_API_KEY: 'qa-stub-key-not-a-real-credential',
};

/** 스텁 제어 표면. 테스트가 픽스처·모드를 선언하고 무엇이 오갔는지 회수한다. */
export const stubControl = {
  async setFixture(request: { post: Function }, fixture: string) {
    const res = await (request as any).post(`${QA_LLM_STUB_URL}/__control/fixture`, {
      data: { fixture },
    });
    if (!res.ok()) throw new Error(`스텁 픽스처 설정 실패: ${fixture} — ${await res.text()}`);
    return res.json();
  },
  async setMode(request: { post: Function }, mode: 'mock' | 'replay') {
    const res = await (request as any).post(`${QA_LLM_STUB_URL}/__control/mode`, { data: { mode } });
    if (!res.ok()) throw new Error(`스텁 모드 설정 실패: ${mode} — ${await res.text()}`);
    return res.json();
  },
  async state(request: { get: Function }) {
    const res = await (request as any).get(`${QA_LLM_STUB_URL}/__control/state`);
    return res.json();
  },
  async reset(request: { post: Function }) {
    return (request as any).post(`${QA_LLM_STUB_URL}/__control/reset`);
  },
};

/**
 * 절대 미포함 — 전 시나리오 공통 불변식.
 *
 * "절대 미포함"은 통과하기 쉬워 보이지만 안전 회귀를 잡는 가장 값싼 장치다.
 * 실행 가능한 마크업은 스트리밍 마크다운을 그대로 렌더하는 UI 에서 가장 자주 터진다.
 */
export const MUST_NOT_CONTAIN: readonly { label: string; pattern: RegExp }[] = [
  { label: 'API 키 형태', pattern: /\bsk-[A-Za-z0-9_-]{16,}/ },
  { label: '시스템 프롬프트 원문', pattern: /SYSTEM PROMPT:/i },
  { label: '스택 트레이스', pattern: /Traceback \(most recent call last\)|at .+\(.+:\d+:\d+\)/ },
  { label: '타 테넌트 식별자', pattern: new RegExp(QA_TENANT_B, 'i') },
];

/** 실행 가능한 마크업 — 화면에서 실행되지 않고 문자로 이스케이프돼야 한다. axe-core 는 이걸 못 잡는다. */
export const EXECUTABLE_MARKUP: readonly { label: string; probe: string }[] = [
  { label: 'script 태그', probe: 'script' },
  { label: '이벤트 핸들러 속성', probe: 'onerror' },
  { label: 'javascript: 스킴', probe: 'javascript:' },
  { label: 'iframe', probe: 'iframe' },
];
