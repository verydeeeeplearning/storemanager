# PLAN_51 교차 검토 종합 (SYNTHESIS)

**대상**: `docs/plans/PLAN_51_langfuse_observability_completion.md`
**작성**: 2026-08-17
**입력**: 독립 검토 5건 — 각자 다른 렌즈, 서로의 결과를 모른 채 병렬 실행

| 렌즈 | 산출물 | 판정 |
|---|---|---|
| 사실 검증 | (트랜스크립트 회수) | 8개 주장 중 참 4 / 부분참 3 / **거짓 1** |
| 적대적 비평 | `review_plan51_critic.md` | **REVISE** — 치명 6건 · 중대 14건 |
| 아키텍처·계약 | `review_plan51_architecture.md` | 상위 문서 **위반 2건** · P0 8건 |
| 테스트 전략 | `review_plan51_tests.md` | RED 판정 대체로 유효 · **약한 테스트 6건** |
| 보안·프라이버시 | `review_plan51_privacy.md` | **🔴 HIGH** — CRITICAL 2 · HIGH 6 |

**종합 판정: REVISE — 착수 전 필수 수정 22건, 그중 Phase 구조를 바꾸는 것 7건.**

---

## 0. 한 줄 결론

진단(무엇이 비어 있는가)은 정확했다. **처방(어떻게 채우는가)이 여러 곳에서 틀렸다.**

가장 무거운 것은 셋이다:

1. **계획이 PII 유출을 지시한다.** §8이 *"발화 순서의 정답은 `shadow_runtime.py:155-215`"* 라며 그 코드를 실경로로 옮기라고 적었는데, 그 코드는 `payload_ref=output_ref`를 그대로 넘긴다. `output_ref`는 `output_schema_ref=None`일 때 **모델 원문**이고, production에 그 경로가 실재한다(`mon03_dossier.py:162`). 그리고 계획이 그것을 막으려 둔 센서 셋(SC-8·T7.3·T5.9)이 **전부 통과한다.**
2. **검증 수단이 작동하지 않는다.** Phase 1을 "이후 모든 Phase의 검증 수단"으로 가장 먼저 두었는데, 계측 지점(`_fan_out`)이 실제 실패 지점(`BatchSpanProcessor` 워커 스레드)을 볼 수 없다. 401·타임아웃은 `export()`가 `True`를 돌려준 **뒤에** 일어난다.
3. **가장 얇다고 표시한 곳이 실제로 무너진다.** T3.8 선택지 A로는 계층이 생기지 않는다(OTel `start_span`이 `span_id`를 지정받지 않는다). 그리고 T3.1은 통과하므로 **테스트는 초록이고 목적은 미달**이다.

세 번째는 계획서 스스로 "가장 까다롭다"고 표시했고, 첫째와 둘째는 표시하지 못했다.

---

## 1. 다중 검토자가 독립적으로 확인한 결함

서로의 결과를 모른 채 같은 결론에 도달한 항목이다. **확신도가 가장 높다.**

| # | 결함 | 확인한 검토자 | 영향 |
|---|---|---|---|
| **X-1** | R-1의 범위가 `cost_ref` 하나가 아니다 — 같은 무보호 경로의 raise가 **10곳 이상**. `A-3`의 근거(`fail_closed=False`)는 **export 다리만** 지배한다 | 사실검증 · 비평 · 아키텍처 · 프라이버시 **(4/5)** | SC-7 |
| **X-2** | `model_cost_ref`가 non-prod에서 **항상** ref를 준다(`or not is_prod()`) → T5.7이 공허하게 통과. **R-1은 prod 전용 결함** | 사실검증 · 비평 · 아키텍처 · 프라이버시 **(4/5)** | §3.1 센서 자기점검 |
| **X-3** | T4.3의 근거가 거짓 — `_terminal`이 `failed`에도 `done=True`를 주므로 `trace.persist`는 **오늘도 나간다** | 사실검증 · 비평 · 테스트 **(3/5)** | T4.3·T4.7 |
| **X-4** | Phase 1이 **잘못된 층**을 계측한다 — 배치 전송 실패가 `_fan_out`에 도달하지 않는다 | 비평 · 프라이버시 **(2/5)** | **SC-5 · G7 · 플랜 전체의 검증 수단** |
| **X-5** | `_safe_ref`가 압축 JSON·전화번호를 무변환 통과 → **PII 유출 경로**. T5.9가 같은 판별식을 검사 기준으로 써서 잡지 못한다 | 테스트 · 프라이버시 **(2/5)** | **SC-8 · D-2** |
| **X-6** | T5.13의 `_record_event` 단일 choke point는 5단 순서를 낼 수 없다(성공 경로 **1회** 호출, AST 전수) | 비평 · 아키텍처 **(2/5)** | Phase 5 설계 |
| **X-7** | T5.10 짝 센서가 OKF vision 조립(`composition.py:1199`, `tenant_id=""`, `graph_runs` 행 없음)을 깨뜨린다. 열거 하한만으로는 **절반 배선**을 막지 못한다 | 사실검증 · 비평 · 테스트 **(3/5)** | Phase 5 |
| **X-8** | DB 왕복이 "~4회"가 아니라 **3 커넥션 / 9 statement**(첫 이벤트 4/12). 커넥션 풀이 **없다** | 사실검증 · 비평 **(2/5)** | R-2 → Phase 5 선결 |
| **X-9** | 앵커 오류 3건: `policy_hook.py:756`(→`StaticToolPolicyGateway:394`) · `DriveOutcome`(→`runtime/tick.py:26-32`, 필드 4개) · `estimate_cost_krw`(→`model_pricing.py:36`) | 사실검증 · 비평 **(2/5)** | 구현 착오 |
| **X-10** | T3.8 선택지 A로는 계층이 생기지 않는다 → **국소 `IdGenerator`(선택지 B)** 로 뒤집어야 한다 | 비평 · **본 세션 직접 실측** | **SC-1 · Phase 3~7 전체** |
| **X-11** | `PLAN_00 §1.1.1`은 이미 *"PLAN_50까지"* — §16의 검색어(`PLAN_43까지`)가 본문에 없다 | 비평 · 아키텍처 **(2/5)** | 무효 편집 |

---

## 2. 검토자 간 충돌과 해소

### 충돌 1 — Phase 순서: 크게 바꿔야 하나?

| | 주장 |
|---|---|
| **비평** | 순서를 재편하라: `0 → 1 → 2 → 3S → 5a → 3 → 5b → 4 → 6 → 7` |
| **아키텍처** | *"Phase 순서(1→2→3→4→5→6→7)는 옳다"* |

**해소: 둘이 같은 문제를 다른 층에서 고친다.**

두 검토자 모두 **Phase 4가 Phase 6을 깨뜨린다**는 데 동의한다. 다만
- 비평의 처방 = **순서를 바꿔** Phase 4를 5 뒤로
- 아키텍처의 처방 = **매핑을 고쳐** `driver.call`을 완료 신호로 쓰지 않는다

아키텍처가 더 근본적이다. 근거가 SPEC이다 — `SPEC:1290`의 `driver.call` 필수 속성은
*driver name, external endpoint class, retry count, degraded-mode, latency* 로
**외부 드라이버 호출**을 뜻하고 "tick이 끝났다"가 아니다. 즉 매핑 자체가 SPEC 위반이었다.

**채택**: 아키텍처의 처방을 1차로 하고(`driver.call`을 완료 신호에서 제거), 비평의
순서 재편은 그 뒤 남는 위험만큼만 적용한다. 매핑을 고치면 Phase 4→5 사이 중간 상태
위험이 대부분 사라지므로 대규모 재편이 불필요해진다.

### 충돌 2 — 앵커가 정확한가?

아키텍처 §6: *"인용한 file:line 20여 건 전수 대조, **불일치 0건**"*
사실검증·비평: **3건 불일치**

**해소: 사실검증·비평이 맞다.** 본 세션에서 직접 `grep`한 결과 `policy_hook.py:756`은
`self.audit_sink.record(payload)`였다. 게다가 아키텍처 **자기 본문** §2 A-1·§5 대안 6이
같은 지적을 하고 있어 §6 문장이 본문과도 어긋난다(전수 대조 항목에 그 3건이 포함되지
않았을 가능성). 정정을 요청했다.

### 충돌 3 — `eval.sample`을 제거해도 되나?

| | 주장 |
|---|---|
| **사실검증** | 기술적으로 안전 — `ACTIVE_TRACE_BASELINE`이 쓰지 않으므로 기존 baseline row와 정합 문제 없음 |
| **아키텍처** | **제품SPEC 위반** — `SPEC:1299`가 필수 span 표의 행으로 갖고 있고 `SPEC:1284`가 *"PLAN_29는 본 SPEC의 span schema를 대체하지 않는다"* 로 못박음 |

**해소: 기술적 안전 ≠ 허용.** `HARNESS_PROTOCOL §0` 위계에서 제품SPEC이 최상위,
PLAN_51이 최하위다. 게다가 DB `CHECK`(`0030…sql:37-41`)와
`test_trace_schema.py:56-70` 정확 집합 단언에도 있어 실행하면 어휘가
**DB 14 / 코드 13 / SPEC 14**로 3분열한다.

**채택: 아키텍처.** D-4 기본 가정을 **반전**하고 소유자 주석만 단다
(`발화 소유자 = PLAN_11`). 레포에 이미 있는 "등재된 공백" 패턴과 정합한다.

### 충돌 4 — R-1은 더 심각한가 덜 심각한가?

| | 주장 |
|---|---|
| **사실검증·비평** | **더** 심각 — `tick.py:196-206`이 lease 반납 + `raise`로 `/tick` 전체 중단, 결정론적이라 **무한 재시도** |
| **프라이버시** | **덜** 심각 — DB `CHECK`(`0030…sql:75`)로 이중화돼 있어 계획이 쓴 것보다 잘 지켜지고 있다. 진짜 깨지는 경계는 프라이버시다 |

**해소: 둘 다 참이고 서로 다른 축을 말한다.**
- *메커니즘*은 이중화돼 있다(파이썬 검증 + DB CHECK) → 조용히 통과할 수 없다
- *발화했을 때의 blast radius*는 계획이 쓴 것보다 넓다(tick 전체 + 무한 재시도)
- 그리고 프라이버시의 지적이 우선순위상 위다 — R-1은 **시끄럽게 실패**하지만
  F-1(PII 유출)은 **조용히 성공**한다

**채택: 둘 다.** R-1 범위를 X-1대로 넓히고, **우선순위는 F-1이 위**로 둔다.

### 충돌 5 — T6.1은 유효한 RED인가?

| | 주장 |
|---|---|
| **테스트** | 유효 — `trajectory_coverage` 로직을 손으로 추적해 확인. `terminal_status`를 넘기든 안 넘기든 성립 |
| **사실검증** | false green은 `terminal_status` **None/`completed`에서만** 성립 |

**해소: 충돌이 아니다.** T6.1은 `coverage_for_run(tenant_id, run_id)`를 `terminal_status`
없이 호출하므로 `None` 갈래에 해당하고, 그 갈래에서 재현된다.
→ **Phase 6을 Phase 5 뒤에 두는 근거는 유지된다.**

다만 사실검증이 옆에서 더 중요한 것을 찾았다: **T6.2의 "기대: FAIL"이 틀렸다.**
`failed` run은 호출자만 붙이면 즉시 감지되므로, T6.3(미달이 run을 죽이지 않는다)은
"나중 확인"이 아니라 **Phase 6 착수 즉시 필수 선결**이다.

---

## 3. 프라이버시 단독 발견 — 가장 심각

다른 4개 검토자가 보지 못한 것들이다. **F-1·F-2는 계획을 그대로 실행하면 실제 유출이 된다.**

### 🚨 F-1 — 계획이 PII 유출을 지시한다 (연결 사슬 4단)

1. `storeos.payload_ref`는 **무조건** 나간다 — `data_class`·`trace_policy` 무관
   (`observability.py:168-169`). 기존 보안 테스트가 이를 **못박고 있다**:
   `test/security/test_trace_redaction.py:82`는 `data_class="restricted"`에서도
   `attributes["storeos.payload_ref"] == "payload-1"`을 단언한다.
   → 시스템에서 **가장 넓은 무조건 export 채널**이다.
2. `ModelResult.output_ref`는 `output_schema_ref`가 `None`이면 **모델 원문 텍스트**다
   (`gateway.py:918-919` vs 스키마 있을 때만 해싱하는 `:963`).
3. **production에 그 경로가 실재한다**: `mon03_dossier.py:162` → `output_schema_ref=None`.
4. PLAN_51 §8이 지시한다 — *"발화 순서의 정답이 레포에 이미 있다 —
   `shadow_runtime.py:155-215`. … 그 순서를 실경로로 옮기는 일이다."*
   그 코드(`:175-188`)는 **`payload_ref=output_ref`를 그대로 넘긴다.**

그리고 `_safe_ref`(`runtime_trace.py:258-263`)는 *"콜론 있고 공백 없으면 이미 ref"* 로
판정한다. 이 레포의 **정본 직렬화가 `separators=(",", ":")`** 이므로(`_canonical:248`,
`gateway.py:520`) 압축 JSON은 그 조건을 만족한다. 실측:

```
_safe_ref('{"name":"홍길동","phone":"01012345678"}')  -> 그대로 통과
_safe_ref('hong@example.com:010-1234-5678')            -> 그대로 통과
```

🔒 **그리고 T5.9가 이것을 잡지 못한다.** T5.9의 성공 조건이 문자 그대로
*"`payload_ref`가 ref 형태(`_safe_ref` 규약: `:` 포함, 공백 없음)"* 인데
**누출본이 정확히 그 조건을 만족한다.** SC-8·T7.3도 **키 이름 집합**만 보므로
기존 키의 **값**으로 원문이 나가면 전부 GREEN이다.

→ **세 센서가 통과하고 D-2("본문 비노출")가 우회로로 실현된다.**

### 🚨 F-2 — 계획이 고른 choke point는 정제본이 아니라 **원문**에 접근하는 지점이다

`_record_event`가 받는 인자는 `request` 하나이고 `request.raw_payload`는 **redaction 이전
원문**이다. 정제본은 `_run`의 **지역변수**(`gateway.py:780-784`)이고 `_record_event`에
**전달되지 않는다.** 게다가 `entry`에 **`actor_id`가 이미 들어 있다**(`gateway.py:1004`).

그리고 `_redact_mapping`이 구제하지 못한다 — `_SENSITIVE_KEY_PARTS`(`observability.py:86-98`)에
`actor`도 `actor_id`도 **없다**.

같은 문제가 `ToolPolicyGateway`에 더 크다 — `_emit` payload는 `actor_id` **와**
`actor_role`을 **둘 다** 담는다(`policy_hook.py:735-737`).

→ **가장 짧은 구현(`entry`를 sink에 넘기기)이 가장 위험한 구현이다.**

### 🚨 F-3 — self-host 강제가 **코드에 0줄**이다

`https://cloud.langfuse.com/api/public/otel`도 `_LANGFUSE_OTLP_PATH in endpoint` 검사를
통과하고 **Basic 인증까지 붙어 정상 전송된다**(`composition.py:3627-3630`).
`http://`도 막지 않는다. scheme 검증 0, 호스트 allowlist 0.

`AGENTS.md §5`가 self-host를 고른 이유를 *"싱크가 둘이면 국외이전 표면이 두 배"* 라고
명시하는데 **그 결정을 지키는 코드가 없다.** 그리고 이 플랜은 그 파이프에 데이터를
3종 → 12종 이상으로 늘린다.

🔑 **패턴이 레포에 이미 있다** — `_outbox_dispatcher_configured`(`composition.py:1916-1932`)가
같은 검증(scheme·credential·query)을 한다.

### 🚨 F-4 — tenant 국외이전 옵트아웃에 **공급자가 0건**

`tenant_trace_enabled`가 domain→publisher→exporter 3층을 관통하는데
**기본값 아닌 값을 넘기는 production 호출자가 0건**이고 `_record_snapshot`은 인자를
아예 넘기지 않는다(`runtime_trace.py:974-980`). `[[hard-fail-default-needs-a-supplier]]`.

### 그 외 프라이버시 단독

| # | 발견 | 근거 |
|---|---|---|
| **M-1b** | `retention_class`가 **정책을 반영하지 않는 상수**다 — 소비자는 `"runtime"` 키를 찾고 생산자는 `"retention_class"`를 넣는다 | `runtime_trace.py:968` vs `postgres_policy_provider.py:228` |
| **M-2** | 파기 요청 경로가 **양쪽 다 없다**. `trajectory_append_only` 트리거가 UPDATE·DELETE를 거부하고 **cascade도 막는다**. F-1과 결합하면 원문 PII가 **지울 수 없는 두 곳**에 앉는다 | `0030…sql:101-103`, `:62` |
| **M-3** | Langfuse 프로젝트 RBAC은 **EE 기능이고 라이선스를 쓰지 않는다**. 전 tenant가 한 프로젝트, `storeos.tenant_id`는 필터일 뿐 접근제어가 아니다. DB는 RLS인데 싱크는 비어 있다 | `compose.yaml:31-34` |
| **M-6** | psycopg 예외 문자열에 **컬럼 값이 실린다** — 로컬 PG에서 재현 확인(`Key (email)=(hong@example.com)`). Phase 1의 "타입만" 규약이 옳고 필요하다. 다만 옆에서 이미 3곳이 예외 전문을 흘린다 | `errors.py:553-556`, `main.py:359`·`gateway.py:1050`·`policy_hook.py:783` |
| **C-3** | traceparent 파생이 **엔트로피를 더하지 않는다** — `run_id = uuid5(공개 NAMESPACE_URL, f"…{tenant_id}:{idempotency_key}")`이고 `tenant_id`는 이미 나간다. **T3.6은 역산 방지가 아니라 형식 변환**이다. 위협 모델 있음: Langfuse ingest 키는 프로젝트 단위라 id가 추측 가능하면 **특정 run에 위조 span**을 붙일 수 있다 | `run_factory.py:125,346` |
| **M-8** | `pip-audit` **6건**, 하나는 `/tick` 실경로(`langgraph-checkpoint-postgres 3.1.0` → 3.1.1). §14.1 게이트에 `pip-audit`가 없다 | — |

### D-2 선행조건 — **7개 중 0개 충족**

프라이버시 검토가 "나중에 본문을 열려면 무엇이 선행되어야 하나"를 표로 만들었다:
`data_class`가 판정에서 파생 ❌ · 옵트아웃 공급 ❌ · 프로젝트 RBAC ❌ · retention 강제 ❌ ·
파기 경로 ❌ · 목적지 코드 보증 ❌ · `_safe_ref` 화이트리스트 ❌.

→ **D-2를 비범위로 둔 판단은 옳고, 오히려 그 결정을 코드로 잠그는 작업을 이 플랜에 넣어야 한다.**

---

## 4. 상위 문서 위반 (아키텍처 단독)

`HARNESS_PROTOCOL §0` 위계: `제품SPEC · TESTING.md > ports > PLAN_27/28/29 > 개별 PLAN_NN`.
**PLAN_51은 최하위인데 두 곳에서 위를 넘었다.**

| # | 위반 | 근거 | 처방 |
|---|---|---|---|
| **V-1** | `eval.sample` 제거(T6.7·D-4) | `SPEC:1299`(필수 span 표) · `SPEC:1284`(*"PLAN_29는 SPEC을 대체하지 않는다"*) · `0030…sql:37-41` CHECK · `test_trace_schema.py:56-70` | D-4 반전, 소유자 주석만 |
| **V-2** | 봉투 필드 추가(T7.6 선택지 A) | `PLAN_29:433` — *"envelope 필드 정의 자체 = ports.py(35필드 SSOT); 본 매핑은 투영일 뿐 **필드 추가/변경을 하지 않는다**"* | **대안 D(투영 인자)** — `to_langfuse_otlp_attributes(envelope, *, usage: ModelUsage \| None = None)`. `ModelUsage`는 이미 도메인 포트고 `observability.py:14`가 이미 import |

그리고 **D-1은 애초에 열린 결정이 아니었다** — `SPEC:1288`이 `agent.run`에
total latency/tokens/cost를 **MUST**로 요구한다. 사람 결정표에 올린 것이 위계 역전이다.
부수적으로 T7.5의 *"`model.turn`에만 붙인다"* 도 불완전하다 — 합계는 `agent.run`이 소유한다.

**추가 정정 대상**: `PLAN_29 §B:427`이 아직 `ls_provider`/`ls_model_name`(**LangSmith 방언**)을
사용량 매핑 정본으로 적고 있다. LangSmith는 2026-08-15에 제거됐고 `SPEC:1711`이 sink export
매핑을 PLAN_29에 위임했으므로 이 갱신은 회피 불가다.

---

## 5. 개정 Phase 구조

```
Phase 0   🚨 유출 축소 + 목적지 보증 (신규, 순수 축소 · 단독 머지 가능)
          P0.1 _safe_ref 화이트리스트 반전          (F-1)
          P0.2 DB CHECK 동일 규칙으로 좁힘           (F-1 이중화)
          P0.3 OTLP endpoint 검증 (https + host allowlist, prod 미등재 → 조립 실패)  (F-3)
          P0.4 hosted Langfuse 도메인 문자열 0건 센서 (F-3)
          P0.5 tenant_trace_enabled 공급자 배선      (F-4)
          P0.6 로컬 Langfuse 기동 — 차단 선결         (M-4)

Phase 1   싱크 실패 가시화 — 계측을 SpanExporter 층으로 (X-4)
          + A-3 현존 위반 봉쇄: 드라이버 3개 발화를 try/except (X-1)
          + 로그에 span_id(조인 키) · 저카디널리티 분류자만 · dictConfig 1개
          + 예외 객체 금지(M-6 실측 근거 기록)

Phase 2   exporter 단일화 + 커넥션 풀 + run 스코프 캐시 (X-8)      2~3h → 4~5h

Phase 3S  traceparent 스파이크 — 2h 타임박스 (X-10)  ← 결론만 먼저 산다
Phase 3   trace 계층: 국소 IdGenerator + 시간 전달 (X-10 · C-6)

Phase 5a  포트 + 게이트웨이 모델 span (데코레이터) + R-1 회귀 3종 (X-6 · X-1)
Phase 5b  도구 span — 조립 지점 전수 (X-7)
Phase 5c  도너 도구 경계 tool.call 결정 (C-3)

Phase 4   드라이버 span — driver.call을 완료 신호에서 제거 (충돌 1 해소)
Phase 6   커버리지 판정 — 도달 가능한 경로만 (M-1)
Phase 7   비용·토큰·지연(투영 인자) + readiness 3상태 (V-2 · M-3)
```

**변경 요약**
- **Phase 0 신설** — 유출 축소는 관측 확대보다 **먼저**다. 관을 넓히기 전에 막을 수 있는 구멍을 닫는다
- **Phase 1 계측 층 이동** + A-3 현존 위반 봉쇄 편입
- **Phase 2 범위 확대** — 커넥션 풀·캐시가 Phase 5 선결
- **Phase 3 분할** — 스파이크로 불확실성을 먼저 없앤다
- **Phase 5 3분할** — R-1 회귀 3종을 전부 5a에
- **Phase 4 후순위 + 매핑 수정**
- **`_record_event` choke point 철회 → 데코레이터**

---

## 6. 필수 수정 목록 (중복 제거·통합)

### P0 — 착수 전 (그대로 가면 유출·목적 미달)

| # | 수정 | 출처 |
|---|---|---|
| 1 | 🚨 **T5.9를 4-시나리오 문구로 교체** — 현 문구는 누출본을 통과시킨다 | F-1 · X-5 |
| 2 | 🚨 **SC-8을 3중 검사로 개정** — (a)키 집합 (b)키별 값 정규식 (c)값 PII 스캔 | F-1 |
| 3 | 🚨 **Phase 0 신설** (P0.1~P0.6) | F-1·F-3·F-4·M-4 |
| 4 | 🚨 **Phase 1 계측을 `SpanExporter` 래퍼로 이동** | X-4 |
| 5 | 🚨 **T3.8을 선택지 B(국소 IdGenerator)로 뒤집기** | X-10 |
| 6 | 🚨 **T5.13 철회 → 게이트웨이 데코레이터** | X-6 |
| 7 | 🚨 **A-3을 4다리 표로 재작성 + SC-7을 Phase 1로 이동** | X-1 |
| 8 | 🚨 **Phase 4 매핑에서 `driver.call` 제거** (SPEC 위반) | V-3 · C-3 |
| 9 | 🚨 **D-4 반전** — `eval.sample` 유지 | V-1 |
| 10 | 🚨 **T7.6 선택지 A 폐기 → 대안 D(투영 인자)** | V-2 |
| 11 | 🚨 **R-10 신설: 카나리 승격 회귀** — `canary.py:323`이 라이브로 `trajectory_coverage`를 호출하고 `trace_complete`가 promote/rollback을 만든다 | 사실검증 3-A |
| 12 | 🚨 **T5.7에 `APP_ENV=prod` 강제** | X-2 |

### P1 — Phase 게이트 보강

| # | 수정 | 출처 |
|---|---|---|
| 13 | C-6: exporter가 `start_time`/`end_time`을 넘긴다. `ModelUsage["latency_ms"]`가 이미 있다 | 비평 C-6 |
| 14 | T5.10 센서를 "전 조립 지점 전수 + 하한" + OKF 면제 명시 | X-7 |
| 15 | R-2 상향 + `baseline_ref_for_run` 캐시 + `append_many` + **락 메커니즘**(이벤트당 `graph_runs` 배타 락, 별도 커넥션 → 교착) | X-8 · 아키텍처 |
| 16 | T6.2 "기대 FAIL" 정정 + T6.3을 Phase 6 즉시 선결로 | 사실검증 2-C |
| 17 | T6.4의 4종을 **도달 가능한 것**으로 교체 — `interrupt`는 `trace.persist`를 요구하는데 `done=False`라 도달 불가 | 비평 M-1 |
| 18 | readiness 3상태(`unconfigured`/`configured_unverified`/`failing`) — 현 설계는 롤아웃 게이트(`backend-deploy.yml:587,632`)를 막을 수 있다 | 비평 M-3 |
| 19 | M-7: `gen_ai.*`(벤더 중립) 먼저 시도 → 안 되면 `langfuse.observation.*`. **AGENTS.md §5 예외 확대**를 D-1과 함께 결정 | 비평 M-7 |
| 20 | 관통 스모크 자동화 — SC-1·3·4·6·7·8은 `InMemorySpanExporter`로 기계 검증 가능. 사람 눈은 **2건**(Langfuse 렌더·generation 해석)으로 축소 | 비평 §4-8 · 테스트 §5 |
| 21 | 누락 RED 승격: "재개 후 traceparent 연속성"·"SIGTERM drain 유실 0"·멱등(export 정확히 1회)·쿼리 예산 | 테스트 §3 |
| 22 | 앵커 3건 + 수치 2건 정정 · T4.3/T4.7 확정 · §16 검색어(`PLAN_50까지`) · `PLAN_00 §1.1:41` PLAN_29 행 정정 | X-3 · X-9 · X-11 |

---

## 7. 새 사람 결정 (기본 가정 없음 — 결정 없이 Phase 5 진행 금지)

| # | 결정 | 왜 사람이 결정해야 하나 |
|---|---|---|
| **D-5** | 전 tenant span이 **한 Langfuse 프로젝트에 접근제어 없이** 앉는 것을 수용하는가? (a)수용+접근자 최소화 (b)tenant별 프로젝트 분리 (c)EE 라이선스 | 프로젝트 RBAC은 EE 기능이고 라이선스를 쓰지 않는다. DB는 RLS인데 싱크는 비어 있다 |
| **D-6** | 트레이스 **보존 무제한**을 수용하는가? | retention도 EE. 기존 논거(*"통제 지점은 데이터셋 입구"*)는 **평가 경로용**이라 OTLP 트레이스 경로에 전이되지 않는다 |
| **D-7** | 파기 요청 시 관측 데이터를 어떻게 하는가? | append-only 트리거가 cascade까지 막는다. Langfuse 삭제 경로는 설계 부재 |

**D-1은 결정표에서 내린다** — `SPEC:1288`이 이미 MUST로 요구한다(위계 역전 해소).
**D-2는 비범위 유지** — 다만 선행조건 7개를 §0.2에 표로 등재한다.

---

## 8. 본 세션에서 직접 실측한 것

검토자 주장에 의존하지 않고 확인한 항목이다.

### T3.8 — `opentelemetry-sdk 1.43.0`

**선택지 A 불가 확인**: 같은 traceparent를 모든 span에 주면 계층이 아니라 **형제 N개**가
된다(존재하지 않는 부모를 가리키는 dangling parent). 진짜 부모-자식을 만들려면 root의
**실제 span_id**를 알아야 하는데 SDK가 `IdGenerator`로 생성하므로 지정 불가 →
**A-2(결정론 파생)와 양립하지 않는다.**

부수 확인: all-zero trace_id → **무음으로 새 root**. 깨진 traceparent → **예외 없이 무음 root**.
(T3.5·T3.6의 전제가 실재한다.)

**선택지 B 동작 확인**:
```
agent.run      trace=4bf92f35… span=aaaa…a1 parent=None      ← 진짜 root
model.turn     trace=4bf92f35… span=bbbb…b2 parent=aaaa…a1
trace.persist  trace=4bf92f35… span=cccc…c3 parent=aaaa…a1
단일 trace: True / root 정확히 1개: True / 자식 전부가 root를 부모로: True
```
그리고 **provider 스코프**다 — 다른 `TracerProvider`는 오염되지 않았다.
제가 B를 기각한 사유("전역 영향")가 **틀렸다**. `set_tracer_provider` 호출이 전수 0건이고
`build_trace_exporter`가 자기 provider만 만든다.

⚠️ 계획에 없던 항목 하나: pinned 값이 generator **인스턴스 상태**라 스레드 2개가 동시에
`start_span`하면 서로의 값을 집는다 → `threading.local()` 또는 contextvar 필요.

### 앵커 — `policy_hook.py:756`

직접 `grep` 결과 `self.audit_sink.record(payload)`였다. 클래스 위치가 아니다.
→ 사실검증·비평이 맞고 아키텍처 §6이 틀렸다.

---

## 9. 유지된 판단 (5개 검토자 중 반대 0)

계획을 고칠 때 **함께 버리지 않도록** 남긴다.

- **A-6(baseline 내용 불변)은 과보수가 아니라 필수다.** `register_baseline`이 내용 불일치 시
  raise하고 그 호출이 무보호이므로, baseline을 건드리면 **기존 tenant의 tick 전체가 죽는다.**
  대가(R-4) 산정도 정확했다. 그리고 Phase 4·5가 낼 span 전부가 `REQUIRED_SPAN_NAMES`에
  **이미 있어** 어휘 변경이 불필요하다는 관찰도 맞다.
- **Phase 6을 Phase 5 뒤로 미룬 근거는 정확하다.** 지금 붙이면 진짜로 false green이고
  그것을 코드로 고정하게 된다. 아키텍처는 근거가 계획이 적은 것보다 **더 강하다**고 봤다 —
  Phase 4가 `driver.call`을 내면 false green이 아니라 **영구 실패**다.
- **§3.1(센서 자기점검)·§3.2(pytest GREEN은 완료가 아니다)가 이 플랜에서 가장 좋은 부분이다.**
  문제는 규칙이 아니라 그 규칙이 의존하는 스모크가 못 돈다는 것(M-4).
- **D-2 비범위 판단이 옳다.** `prepare_trace_export`가 confidential에서 payload를 버리고
  실 경로 기본이 confidential이다. 이 기본을 관측 편의로 바꾸는 것은 프라이버시 결정이다.
  §11의 자기경계 문장(*"관측을 풍부하게 만들자는 압력이 프라이버시 경계를 넓히는 구실이
  되면 안 된다"*)을 프라이버시 검토가 *"이 플랜에서 가장 좋은 문장"*으로 평했다.
- **A-1(Protocol 의존)이 옳다.** 반환형만 `-> None`으로 조정하면 된다
  (`TrajectoryAppendResult`는 infra라 domain Protocol이 반환형으로 쓰면 clean-arch 센서 RED).
- **A-5(경계에서만 발화)가 `test_langfuse_boundary.py` 규약과 정합한다.** 금지 대상은
  목적지가 아니라 redaction 우회 경로이고, Phase 3~5의 파일은 전부 센서 범위 밖이다.
  ⚠️ 단 그래서 *"센서가 GREEN이니 콜백을 달지 않았다는 증거"* 라는 게이트 문구는 성립하지
  않는다(항상 GREEN) — 실질 게이트로 교체 필요.
- **T5.19의 "shadow_runtime과 성급히 통합하지 않는다"가 옳다.** shadow는 `tool.call` 뒤에
  **항상** `guardrail.block`을 내고 termination을 `policy_denied`로 덮는 dry-run 규약이다.
- **traceparent가 멱등을 깨지 않는다.** `append_next`의 재시도 비교 집합에 `traceparent`가
  없고 DB 컬럼도 아니다 — 계획이 명시하지 않았지만 결과적으로 안전하고 롤백도 깨끗하다.
- **짝 센서를 grep이 아니라 AST로 + 열거 하한**이라는 설계는 레포 실패 이력에 정확히
  대응한다. 지적은 그 설계를 부정하는 것이 아니라 **하한을 전수 검사로 강화**하라는 것이다.

---

## 10. 계획서가 스스로 적은 문장이 맞았다

§17에 이렇게 썼다:

> *"가장 큰 위험이 '구현이 어렵다'가 아니라 **'이미 있는 것을 잘못 이어서 기존 경로를
> 깨는 것'** 이다 — R-1이 정확히 그 형태다."*

진단은 맞았고 **대상을 잘못 짚었다.** 깨지는 것은 R-1(모델 호출 실패)이 아니다 —
그것은 DB CHECK로 이중화돼 있어 오히려 잘 지켜지고 있다. 실제로 깨지는 것은
**프라이버시 경계**이고, 그것은 `_safe_ref`의 통과형 분기 **하나**에 걸려 있다.

그리고 그 차이가 중요하다: **R-1은 시끄럽게 실패하고, F-1은 조용히 성공한다.**
