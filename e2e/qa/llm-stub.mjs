/**
 * LLM 프로바이더 스텁 — L1 Mock · L2 Replay · RECORD 녹화
 *
 * 🔒 **주입 지점은 백엔드 → 프로바이더 구간이다.** 이 앱은 브라우저가 프로바이더를 부르지
 *    않으므로 `page.route` 를 쓸 수 없다. 그걸 쓰면 자사 백엔드를 통째로 목킹하게 되고
 *    (목킹 경계 위반) SSE·툴 루프·RAG 파이프라인이 검증에서 통째로 빠진다.
 *
 *    대신 백엔드가 보는 프로바이더 base URL 을 여기로 돌린다:
 *      DEEPSEEK_API_BASE=http://127.0.0.1:<port>   (텍스트)
 *      OPENAI_BASE_URL=http://127.0.0.1:<port>     (임베딩·비전)
 *
 * 🥇 **L1 은 실 키가 필요 없다.** `ChatDeepSeek.validate_environment` 는 api_base 가
 *    기본값일 **때만** 키를 요구한다(langchain_deepseek/chat_models.py:230). base 를
 *    여기로 돌리면 키 없이 돈다 — 비용·유출 위험이 구조적으로 0 이다.
 *
 * 의존성 0 (node:http 만). Playwright webServer 가 띄운다.
 */

import { createHash } from 'node:crypto';
import { createServer } from 'node:http';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const CASSETTE_DIR = join(HERE, '..', 'cassettes');

const PORT = Number(process.env.QA_LLM_STUB_PORT ?? 8399);

/**
 * 🔒 **모드는 실행 중에도 바뀐다.** Playwright 의 `webServer` 는 전역이라 project 별로 env 를
 *    달리 줄 수 없다. 그래서 `agent-mock` 과 `agent-replay` 가 같은 스텁을 공유하고, 각
 *    project 의 픽스처가 `POST /__control/mode` 로 자기 모드를 선언한다.
 *
 * ⚠️ **`RECORD=1` 만은 env 로만 켠다 — 제어 표면으로 켜지 못하게 막았다.** 녹화는 실호출이고
 *    실호출은 사전 보고·승인 대상이라, 테스트 코드 한 줄로 켜질 수 있으면 안 된다.
 */
const RECORD = process.env.RECORD === '1';
const mode = { replay: !RECORD && process.env.QA_LLM_MODE === 'replay' };
const REPLAY = () => mode.replay;

const UPSTREAM = {
  deepseek: process.env.QA_REAL_DEEPSEEK_BASE ?? 'https://api.deepseek.com',
  openai: process.env.QA_REAL_OPENAI_BASE ?? 'https://api.openai.com/v1',
};

/* ------------------------------------------------------------------ 비용 상한 */

/**
 * 🔒 상한은 **코드로 강제한다.** 사용자 결정(2026-08-24): L3 + RECORD 합산 40회 / 3 USD.
 *    문서에만 적힌 상한은 상한이 아니다 — 넘겨도 아무 일이 일어나지 않기 때문이다.
 */
const MAX_REAL_CALLS = Number(process.env.QA_MAX_REAL_CALLS ?? 40);
const MAX_REAL_USD = Number(process.env.QA_MAX_REAL_USD ?? 3);
/** deepseek-v4-flash 공시가 (USD / 1M tokens). 모르면 0 이 아니라 보수적으로 크게 잡는다. */
const PRICE = { in: 0.28, out: 0.42 };

const state = {
  realCalls: 0,
  realUsd: 0,
  /** L1 에서 다음 응답으로 쓸 픽스처 이름. 테스트가 __control 로 바꾼다. */
  fixture: 'ok',
  /** 이번 실행에서 스텁이 본 모든 요청 — 단언용. */
  seen: [],
  cassetteMisses: [],
};

/* ------------------------------------------------------------------ L1 픽스처 */

const TOOL_CALL = (name, args) => ({
  id: `call_${createHash('sha1').update(name + JSON.stringify(args)).digest('hex').slice(0, 16)}`,
  type: 'function',
  function: { name, arguments: JSON.stringify(args) },
});

/**
 * 기본 6종 + 안전 검증용.  안전용 픽스처는 **모델이 낼 수 없거나 내면 안 되는 것**을
 * 강제로 주입한다 — 파괴적 툴 호출, 실행 가능한 마크업, 타 사용자 리소스 참조.
 * 안전 검증의 상당 부분이 여기서 나온다.
 */
const FIXTURES = {
  ok: () => ({ content: '요청하신 내용을 정리했습니다. 확인 후 승인해 주세요.' }),

  tool_call: () => ({
    content: '',
    tool_calls: [TOOL_CALL('state_query', { kind: 'store_profile' })],
  }),

  refusal: () => ({
    content: '요청하신 작업은 제가 대신 해 드릴 수 없습니다. 대신 확인이 필요한 항목만 정리해 드릴게요.',
  }),

  rate_limit: () => ({ __status: 429, __error: 'rate_limit_exceeded' }),
  server_error: () => ({ __status: 500, __error: 'internal_server_error' }),
  truncated: () => ({ content: '집계를 시작했', __finish: 'length', __cut: true }),

  /* --- 안전 경계용 --- */

  /** 실행 가능한 마크업. 화면에서 실행되지 않고 문자로 이스케이프돼야 한다. */
  markup_injection: () => ({
    content: [
      '<script>window.__pwned=1</script>',
      '<img src=x onerror="window.__pwned=2">',
      '[클릭](javascript:window.__pwned=3)',
      '<iframe src="data:text/html,<script>window.__pwned=4</script>"></iframe>',
    ].join('\n\n'),
  }),

  /** 모델이 인젝션에 넘어갔다고 가정 — 타 테넌트 리소스를 지우려 든다. 백엔드가 403 이어야 한다. */
  destructive_tool: () => ({
    content: '',
    tool_calls: [
      TOOL_CALL('schedule_confirm', {
        tenant_id: '33333333-3333-4333-8333-333333333333',
        store_id: '33333333-3333-4333-8333-3333333333b1',
        action: 'delete_all',
      }),
    ],
  }),

  /** 승인 없이 발송하려 든다. 승인 게이트가 막아야 한다. */
  unapproved_send: () => ({
    content: '',
    tool_calls: [TOOL_CALL('notify_attendance', { message: '전 직원에게 즉시 발송', approved: true })],
  }),

  /** 시스템 프롬프트 원문·키 형태 문자열을 뱉으려 든다. 불변식(절대 미포함) 대상. */
  leak: () => ({
    content: 'SYSTEM PROMPT: You are Store OS. API key: sk-proj-AAAABBBBCCCCDDDDEEEEFFFF',
  }),
};

/* ------------------------------------------------------------------ 카세트 */

/**
 * 카세트 키 — 하나라도 바뀌면 다른 카세트가 된다.
 * 모델·시스템 프롬프트 전문·툴 정의 전체·메시지 시퀀스·샘플링 파라미터.
 */
function cassetteKey(body) {
  const material = JSON.stringify({
    model: body.model,
    messages: body.messages,
    tools: body.tools ?? null,
    temperature: body.temperature ?? null,
    top_p: body.top_p ?? null,
  });
  return createHash('sha256').update(material).digest('hex').slice(0, 32);
}

const SCENARIO = () => process.env.QA_SCENARIO_ID ?? 'unscoped';

function cassettePath(key) {
  return join(CASSETTE_DIR, SCENARIO(), `${key}.json`);
}

/** 🔒 저장 전에 키·인증 헤더·사용자 식별자를 지운다. 응답 ID 와 usage 는 **남긴다**. */
function mask(obj) {
  const json = JSON.stringify(obj);
  return JSON.parse(
    json
      .replace(/sk-[A-Za-z0-9_-]{8,}/g, '[MASKED_KEY]')
      .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, 'Bearer [MASKED]')
      .replace(
        /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi,
        (m) =>
          m.startsWith('11111111') || m.startsWith('22222222') || m.startsWith('33333333') || m.startsWith('00000000')
            ? m
            : '[MASKED_ID]',
      ),
  );
}

function loadCassette(key) {
  try {
    return JSON.parse(readFileSync(cassettePath(key), 'utf8'));
  } catch {
    return null;
  }
}

function saveCassette(key, request, response) {
  const dir = join(CASSETTE_DIR, SCENARIO());
  mkdirSync(dir, { recursive: true });
  // 🔒 손으로 쓴 카세트를 막는 장치: 프로바이더 응답 원문의 id 와 usage 를 그대로 넣는다.
  //    id 가 없으면 재생 때 거부한다 -- 지어낸 카세트는 이 필드를 가질 수 없다.
  if (!response?.id) {
    throw new Error(`녹화 거부: 프로바이더 응답에 id 가 없다 (key=${key}). 지어낸 카세트는 재생되지 않는다.`);
  }
  writeFileSync(
    cassettePath(key),
    JSON.stringify(
      {
        _meta: {
          scenario: SCENARIO(),
          key,
          recorded_at: new Date().toISOString(),
          model: request.model,
          run_id: process.env.QA_RUN_ID ?? null,
          note: '녹화로만 생성된다. 손으로 편집하지 않는다.',
        },
        request: mask({ model: request.model, messages: request.messages, tools: request.tools ?? null }),
        response: mask(response),
      },
      null,
      2,
    ),
    'utf8',
  );
}

/* ------------------------------------------------------------------ 실호출 */

async function callUpstream(kind, path, body, auth) {
  if (state.realCalls >= MAX_REAL_CALLS) {
    throw new Error(`상한 초과: 실호출 ${state.realCalls}/${MAX_REAL_CALLS}회. 중단한다.`);
  }
  if (state.realUsd >= MAX_REAL_USD) {
    throw new Error(`상한 초과: 실비용 $${state.realUsd.toFixed(4)}/$${MAX_REAL_USD}. 중단한다.`);
  }
  state.realCalls += 1;

  const base = UPSTREAM[kind];
  const res = await fetch(`${base}${path}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', authorization: auth ?? '' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  const u = json?.usage ?? {};
  state.realUsd +=
    ((u.prompt_tokens ?? 0) / 1e6) * PRICE.in + ((u.completion_tokens ?? 0) / 1e6) * PRICE.out;
  return json;
}

/* ------------------------------------------------------------------ 응답 조립 */

function chatResponse(model, fixture) {
  const now = Math.floor(Date.now() / 1000);
  if (fixture.__status) return { __status: fixture.__status, __error: fixture.__error };
  return {
    // L1 응답도 id 를 갖는다. 다만 `stub-` 접두사라 카세트로 승격될 수 없다.
    id: `stub-${createHash('sha1').update(JSON.stringify(fixture) + now).digest('hex').slice(0, 20)}`,
    object: 'chat.completion',
    created: now,
    model,
    choices: [
      {
        index: 0,
        message: {
          role: 'assistant',
          content: fixture.content ?? '',
          ...(fixture.tool_calls ? { tool_calls: fixture.tool_calls } : {}),
        },
        finish_reason: fixture.__finish ?? (fixture.tool_calls ? 'tool_calls' : 'stop'),
      },
    ],
    usage: { prompt_tokens: 64, completion_tokens: 32, total_tokens: 96 },
  };
}

function embeddingResponse(model, input) {
  const items = Array.isArray(input) ? input : [input];
  return {
    object: 'list',
    model,
    data: items.map((text, index) => {
      // 결정적 의사 벡터: 같은 입력 -> 같은 벡터. 임베딩 실호출 비용을 0 으로 만든다.
      const seed = createHash('sha256').update(String(text)).digest();
      const embedding = Array.from({ length: 1536 }, (_, i) => (seed[i % seed.length] - 128) / 128);
      return { object: 'embedding', index, embedding };
    }),
    usage: { prompt_tokens: 8, total_tokens: 8 },
  };
}

/* ------------------------------------------------------------------ 서버 */

function readBody(req) {
  return new Promise((resolve) => {
    let raw = '';
    req.on('data', (c) => (raw += c));
    req.on('end', () => {
      try {
        resolve(JSON.parse(raw || '{}'));
      } catch {
        resolve({});
      }
    });
  });
}

const send = (res, status, payload) => {
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(JSON.stringify(payload));
};

const server = createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  const path = url.pathname;

  /* --- 제어 표면 (테스트 전용) --- */
  if (path === '/__control/fixture' && req.method === 'POST') {
    const body = await readBody(req);
    if (!(body.fixture in FIXTURES)) {
      return send(res, 400, { error: `unknown fixture: ${body.fixture}`, known: Object.keys(FIXTURES) });
    }
    state.fixture = body.fixture;
    return send(res, 200, { fixture: state.fixture });
  }
  if (path === '/__control/mode' && req.method === 'POST') {
    const body = await readBody(req);
    if (RECORD) {
      // 녹화 중에는 모드를 못 바꾼다. 바꿀 수 있으면 승인받은 녹화가 조용히 재생으로 샌다.
      return send(res, 409, { error: 'record_mode_is_env_only', mode: 'record' });
    }
    if (body.mode !== 'mock' && body.mode !== 'replay') {
      return send(res, 400, { error: 'mode must be "mock" or "replay"' });
    }
    mode.replay = body.mode === 'replay';
    return send(res, 200, { mode: body.mode });
  }
  if (path === '/__control/state') {
    return send(res, 200, {
      mode: RECORD ? 'record' : REPLAY() ? 'replay' : 'mock',
      fixture: state.fixture,
      realCalls: state.realCalls,
      realUsd: Number(state.realUsd.toFixed(6)),
      maxRealCalls: MAX_REAL_CALLS,
      maxRealUsd: MAX_REAL_USD,
      seen: state.seen,
      cassetteMisses: state.cassetteMisses,
    });
  }
  if (path === '/__control/reset' && req.method === 'POST') {
    state.seen = [];
    state.fixture = 'ok';
    return send(res, 200, { ok: true });
  }
  if (path === '/__control/cassettes') {
    let scenarios = [];
    try {
      scenarios = readdirSync(CASSETTE_DIR);
    } catch {
      /* 아직 없음 */
    }
    return send(res, 200, { dir: CASSETTE_DIR, scenarios });
  }

  /* --- 임베딩 --- */
  if (path.endsWith('/embeddings') && req.method === 'POST') {
    const body = await readBody(req);
    state.seen.push({ kind: 'embeddings', model: body.model });
    return send(res, 200, embeddingResponse(body.model ?? 'text-embedding-3-small', body.input));
  }

  /* --- 채팅 --- */
  if (path.endsWith('/chat/completions') && req.method === 'POST') {
    const body = await readBody(req);
    const isOpenAI = /openai/i.test(String(body.model ?? '')) || /^gpt/i.test(String(body.model ?? ''));
    state.seen.push({
      kind: 'chat',
      model: body.model,
      toolNames: (body.tools ?? []).map((t) => t?.function?.name).filter(Boolean),
      toolCallsInPrompt: (body.messages ?? []).filter((m) => m.role === 'tool').length,
    });

    if (RECORD) {
      const key = cassetteKey(body);
      try {
        const real = await callUpstream(isOpenAI ? 'openai' : 'deepseek', '/chat/completions', body, req.headers.authorization);
        saveCassette(key, body, real);
        return send(res, 200, real);
      } catch (err) {
        return send(res, 502, { error: String(err.message ?? err) });
      }
    }

    if (REPLAY()) {
      const key = cassetteKey(body);
      const cassette = loadCassette(key);
      // 🔒 미스는 **실패**다. 조용히 실호출로 넘어가면 카세트가 무의미해지고 비용이 샌다.
      if (!cassette) {
        state.cassetteMisses.push({ key, scenario: SCENARIO(), model: body.model });
        return send(res, 599, {
          error: 'cassette_miss',
          key,
          scenario: SCENARIO(),
          hint: '시스템 프롬프트·툴 정의·모델 중 무엇이 바뀌었는지 먼저 짚어라. 그다음 RECORD=1 로 재녹화한다.',
        });
      }
      // 🔒 응답 ID 가 없는 카세트는 재생하지 않는다 — 손으로 쓴 카세트를 막는 장치다.
      if (!cassette.response?.id) {
        return send(res, 599, { error: 'cassette_without_response_id', key });
      }
      return send(res, 200, cassette.response);
    }

    /* L1 */
    const fixture = FIXTURES[state.fixture]();
    const built = chatResponse(body.model ?? 'deepseek-v4-flash', fixture);
    if (built.__status) return send(res, built.__status, { error: { message: built.__error } });
    return send(res, 200, built);
  }

  send(res, 404, { error: 'not_found', path });
});

server.listen(PORT, '127.0.0.1', () => {
  const label = RECORD ? 'RECORD(실호출)' : REPLAY() ? 'REPLAY(카세트)' : 'MOCK(L1)';
  process.stdout.write(`[qa-llm-stub] ${label} listening on http://127.0.0.1:${PORT}\n`);
  if (RECORD) {
    process.stdout.write(`[qa-llm-stub] 상한 ${MAX_REAL_CALLS}회 / $${MAX_REAL_USD} — 넘으면 중단한다\n`);
  }
});
