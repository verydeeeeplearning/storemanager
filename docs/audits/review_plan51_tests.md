# PLAN_51 테스트 전략 검토 결과

> 대상: `docs/plans/PLAN_51_langfuse_observability_completion.md`의 테스트 전략(§3, RED 테스트 T1.1~T7.4).
> 검토자: test-engineer subagent. 읽기 전용 검토 — 코드/테스트 파일은 수정하지 않았다.
> 사전 확인 문서: `TESTING.md`, `docs/HARNESS_PROTOCOL.md §2`, 기존 관련 테스트(`test/unit/observability/*`,
> `test/integration/test_otel_exporter.py`, `test/unit/agents/test_tick_driver_tracing.py`,
> `test/harness/test_langfuse_boundary.py`, `test/harness/test_agent_container_wiring.py`,
> `test/unit/domain/test_runtime_contracts.py`) 및 대상 소스(`src/infrastructure/observability/runtime_trace.py`,
> `otel_exporter.py`, `src/domain/services/observability.py`, `src/infrastructure/model/gateway.py`,
> `src/infrastructure/kernel/policy_hook.py`, `src/infrastructure/composition.py`,
> `src/infrastructure/agents/tick_driver.py`, `src/infrastructure/evaluation/shadow_runtime.py`)를 전부 읽고,
> 기존 관련 스위트(observability/otel/langfuse_boundary/tick_driver_tracing/runtime_contracts, 59 tests)를
> 실행해 현재 GREEN 베이스라인을 확인했다.

---

## 1. RED 판정 검증

### Phase 1 — 싱크 실패 가시화

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| T1.1 | FAIL | **FAIL 맞음** | `runtime_trace.py:22`에 `_log = logging.getLogger(__name__)`가 선언되지만 파일 전체에서 `_log.`를 호출하는 곳이 **0건**(grep 확인). `_fan_out`(`:759-795`)은 `not self._fail_closed`면 `failures`를 만든 뒤 그냥 `return result`(`:780`,`:795` 앞)한다. |
| T1.2 | FAIL | **FAIL 맞음** | `_fan_out`에서 `_otel.export()`가 `False`를 반환하는 경우(`tracer is None`)와 예외를 던지는 경우가 똑같이 `failures.append("otel")` / `f"otel:{type(exc).__name__}"`로만 쌓이고 **둘 다 로그로 안 나간다.** 또한 `_fan_out`이 호출될 시점엔 `external_export`는 이미 앞에서 걸러졌으므로(`:781-782`), `self._otel.export()`가 `False`를 반환하는 유일한 경로가 `tracer is None`이라는 계획의 서술(`otel_exporter.py:53`)도 코드와 일치한다. |
| T1.3 | FAIL | **FAIL 맞음** | 억제/카운팅 로직이 파일 어디에도 없다. |
| T1.4 | FAIL | **FAIL 맞음** | `prepare_trace_export`가 던지는 `TypeError`/`ValueError`도 동일하게 `failures`에만 쌓이고 로그 없이 삼켜진다(`:774-780`). |
| T1.5 | PASS | **PASS 맞음, 단 조건부** | `_fan_out`은 `fail_closed=False`(production 기본, `composition.py:3565`)일 때 `result`를 변형 없이 그대로 반환한다. 다만 이 PASS는 "정상 append 후 싱크만 실패"하는 시나리오에 한정된다. `model.turn`처럼 `_validate_envelope`(`:296`)가 `append`/`append_next` **호출 자체에서** 예외를 던지는 경우(R-1)는 `TrajectoryAppendResult`가 아예 생성되지 못하는 **다른 실패 모드**라 T1.5가 커버하지 않는다 — "Phase 5에서 깨질 수 있다"는 계획의 단서는 정확히 이 경계를 가리키는 것으로 보이나, 그 경계가 T5.7/T5.8과 정확히 어떻게 연결되는지 명시가 없다(§2-6 참조). |

### Phase 2 — exporter 단일화

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| T2.1/T2.2 | FAIL | **FAIL 맞음** | `composition.py:2434` `tracer=build_active_runtime_tracer(app_factory)` — `trace_exporter` 미전달. 같은 파일 `:2809-2812`는 `trace_exporter=trace_exporter`를 전달. `build_active_runtime_tracer`(`:3545-3572`) 내부에서 `trace_exporter`가 `None`이면 `build_trace_exporter()`를 **새로** 호출해 별개의 `OtelTraceExporter` 인스턴스를 만든다 — 두 경로가 서로 다른 exporter 객체를 갖는다는 계획의 진단과 정확히 일치. |
| T2.3 | FAIL | **FAIL 맞음** | `build_active_runtime_tracer(` 호출은 정확히 2곳(`:2434`, `:2809`)이며 그중 1곳만 `trace_exporter` 키워드를 가진다. |

### Phase 3 — trace 계층

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| T3.1~T3.4 | FAIL | **FAIL 맞음** | `_record_snapshot`(`runtime_trace.py:937-941`)이 `traceparent=None`을 하드코딩. `otel_exporter.py:55-59`는 `envelope.traceparent`가 있을 때만 context를 복원하므로, 지금은 이벤트마다 OTel `start_span`이 매번 새 root(무작위 trace_id)를 만든다. 결정론적 파생 함수 자체가 없으므로 T3.3/T3.4는 자명하게 FAIL. |
| T3.5 | FAIL | **FAIL 맞음(표준 OTel 동작 근거)** | `_record_snapshot`이 항상 `traceparent=None`을 넣으므로 이 시나리오(형식이 깨진 **비-None** traceparent)는 현재 프로덕션 경로에서 발생조차 안 하지만, `OtelTraceExporter.export`에 직접 깨진 문자열을 준다면 `TraceContextTextMapPropagator().extract()`는 W3C 표준상 잘못된 캐리어에 대해 예외 없이 invalid/empty context를 반환하고, 그 context로 `start_span`하면 OTel이 조용히 새 root span을 만든다 — "무음 root 생성"이 실제로 일어난다. 코드에 이 케이스에 대한 로깅/예외 처리가 전무하므로 FAIL 예측은 타당하다. |

### Phase 4 — 드라이버 span

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| T4.1, T4.2 | FAIL | **FAIL 맞음** | `composition.py:2331-2345`는 오직 `agent.step`과 (done일 때) `trace.persist`만 기록한다. `approval.gate`/`driver.call` 발화 코드가 전혀 없다. |
| T4.3 | FAIL | **FAIL 맞음, 그러나 서술된 근거는 부정확** | ⚠️ **중요 발견**: 계획은 "현재 실패 run은 trace.persist조차 내지 않는다"(`outcome.done` 분기)고 적었지만, `tick_driver.py:196-197`의 `_terminal()`은 `"completed"`와 `"failed"` **둘 다** `done=True`로 반환한다. `composition.py:2343` `if outcome.done: tracer.record(..., "trace.persist", ...)`는 이 둘을 구분하지 않으므로 **실패 run도 오늘 이미 `trace.persist`를 낸다.** 최종 판정(guardrail.block이 없으므로 전체 시퀀스는 FAIL)은 맞지만, 근거 문장은 틀렸다. 더 심각한 건 이 모순을 T4.7 GREEN 항목이 스스로 이미 감지해 "(if outcome.done: 안에 있으므로 나간다 — 재확인 필요)"라고 괄호로 적어놓고도 T4.3으로 피드백하지 않았다는 점이다. 구현 전에 반드시 정정해야 한다(§6-3). |
| T4.4 | PASS | **PASS 맞음(공허하게)** | Phase 4 GREEN이 아직 없으므로 `running` outcome이든 뭐든 애초에 outcome 기반 span 발화 코드 자체가 없다. "회귀 방지"라는 라벨은 정확하다. |
| T4.5 | PASS | **PASS 맞음** | `test_the_run_event_comes_before_the_graph_moves`는 `test/unit/agents/test_tick_driver_tracing.py:78-97`에 **이미 존재**하고 현재 실행 시 통과한다(직접 실행 확인, 59/59 green). "기존 테스트 유지"라는 라벨이 정확하며 신규 작업이 아니다. |

### Phase 5 — 게이트웨이·도구 span

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| T5.1 | FAIL | **FAIL 맞음** | `RuntimeTraceSink` 이름이 `src/domain/interfaces/ports/` 어디에도 없다(`AuditSink`만 `model_gateway.py:235`에 존재). |
| T5.2~T5.6 | FAIL | **FAIL 맞음** | `StaticModelGateway`(`gateway.py:552-566`)는 `audit_sink`만 갖고 `trace_sink` 필드 자체가 없다. `record_run(`/`.record(ctx,` 호출은 저장소 전체에서 `composition.py`·`runtime_trace.py`·`shadow_runtime.py` 세 곳뿐이며 `gateway.py`·`policy_hook.py`는 **0건**(grep 확인) — 게이트웨이·툴 정책 게이트웨이 어디에도 트레이스 호출이 없다. |
| T5.7, T5.8 | FAIL | **FAIL 맞음, 단 원인이 계획 서술과 약간 다르다** | 현재 게이트웨이는 트레이스 싱크를 아예 모른다. 따라서 `trace_sink=FakeThatRaises()`를 `StaticModelGateway(...)`에 넘기려는 순간 **dataclass에 없는 키워드라 `TypeError`로 즉시 실패**한다 — assertion 단계까지 가지도 못하고 arrange 단계에서 죽는, 가장 확실한 형태의 RED다. "예외를 던지는데 왜 코드가 안 잡는가"가 아니라 "그 계약 자체가 없다"는 점을 구현자가 오인하지 않도록 주석이 필요하다. |
| T5.9 | FAIL | **FAIL 맞음(현재는), GREEN 이후엔 통과해도 결함을 놓칠 위험 있음** | §2-1 참조. |
| T5.10 | FAIL | **FAIL 맞음** | `StaticModelGateway(`/`StaticToolPolicyGateway(` 실제 생성 호출은 `composition.py:1199`(vision/OKF 인입), `:3329`(일반 게이트웨이), `:375`(sensor_policy), `:1764`(sandbox tool executor), `:2608`(web_search seam) 5곳이며 전부 `trace_sink`/`trace_exporter` 키워드가 없다. (`:1184`는 docstring 산문일 뿐 실제 호출이 아님 — 확인 완료.) |

### Phase 6 — 커버리지 판정

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| **T6.1** | **FAIL, "Phase 5 이전에 반드시 실패해야 한다"** | **FAIL 맞음 — 직접 추적 검증 완료 (계획의 Phase 순서 근거를 지지한다)** | 이 항목이 이번 검토에서 가장 정밀하게 확인을 요구받은 항목이라 `trajectory_coverage()`(`runtime_trace.py:180-244`) 로직을 직접 손으로 추적했다. 현재 에이전트 run은 정확히 `{agent.run, agent.step, trace.persist}` 3개만 낸다(`test_an_agent_run_emits_the_baseline_events`가 이를 고정). `trajectory_coverage`는 `terminal_path=None`이고 `names`에 `driver.call`·`model.turn`·`guardrail.block`·`approval.gate`가 전부 없으면 최종 `else` 분기로 떨어져 `terminal_path="no_action"`이 되고, 요구 이벤트 3개가 정확히 일치해 `complete=True`가 된다. 즉 **모델+도구를 실제로 호출한 run이라도** Phase 5 이전에는 관측된 이벤트가 여전히 3개뿐이므로 `no_action`으로 오판정되며, `coverage_for_run(...).terminal_path != "no_action"` assertion은 **False**가 되어 테스트가 FAIL한다. 이 결과는 `terminal_status`를 넘기든 안 넘기든(둘 다 확인) 동일하게 성립한다 — `coverage_for_run(tenant_id=..., run_id=...)`만 호출해도 재현되므로 테스트 작성이 쉽다. **계획의 핵심 주장(Phase 6이 Phase 5 뒤에 와야 하는 이유)이 코드 레벨에서 정확히 성립한다.** |
| T6.2, T6.3 | FAIL | **FAIL 맞음** | `validate_terminal`의 실제 호출자는 저장소 전체에서 **0건**이다(grep). `composition.py:2433`은 이를 언급하는 **주석**일 뿐 호출이 아니다. |
| T6.4 | FAIL | **FAIL 맞음, 단 범위가 좁다** | `ACTIVE_TRACE_BASELINE`은 14개 terminal path를 정의하지만 T6.4는 4개(`sync_success`·`interrupt`·`resume_approve`·`tool_failure`)만 재현한다(§3 참조). |

### Phase 7 — 비용·토큰·readiness

| 테스트 | 계획의 기대 | 실제 판정 | 근거 |
|---|---|---|---|
| T7.1, T7.2 | FAIL | **FAIL 맞음** | `to_langfuse_otlp_attributes`(`observability.py:122-172`)는 `langfuse.session.id` + `storeos.*` 19개뿐이며 토큰/비용/모델-as-generation 속성이 없다. |
| T7.3 | "기존 PASS, 확장 후에도 PASS 유지" | **정확한 라벨링(RED 아님, 회귀고정)** | `test_trace_schema.py:105-115`가 이미 `actor_id`·`actor_role`·`langfuse.user.id`·`langsmith.*` 부재를 검사하고 있어 그대로 PASS. 다만 이 테스트는 **금지 목록(denylist)** 방식이라 완전한 "허용 목록"은 아니다(§2-5). |
| T7.4 | FAIL | **FAIL 맞음** | `composition.py:1907-1913` `_trace_sink_configured()`는 `return bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))` 그 자체 — env 존재 여부만 본다. 계획의 서술과 코드가 글자 그대로 일치. |

---

## 2. 약한 테스트 (통과해도 결함을 놓침)

### 2-1. T5.9 — `payload_ref`가 "ref 형태"라는 검사 자체가 뚫릴 수 있다 (가장 중요한 발견)

`_safe_ref`(`runtime_trace.py:258-263`)의 판별식은 다음과 같다:

```python
def _safe_ref(value: str | None) -> str | None:
    if value is None:
        return None
    if ":" in value and not any(char.isspace() for char in value):
        return value          # 이미 ref라고 보고 그대로 통과
    return "sha256:" + sha256(value.encode()).hexdigest()
```

즉 "콜론을 포함하고 공백이 없으면 이미 ref"라는 휴리스틱이다. 그런데 **압축된(minified) JSON**(`{"phone":"010-1234-5678"}`)이나 전화번호·URL 같은 값 자체가 이 조건(콜론 있음, 공백 없음)을 만족한다. Phase 5 GREEN 구현이 `payload_ref=json.dumps(raw_payload, separators=(",",":"))` 같은 실수를 하면, PII 원문이 **해시되지 않고 그대로** trace envelope의 `payload_ref`에 실려 `storeos.payload_ref` 속성으로 Langfuse까지 나간다.

- **어떤 구현 오류를 놓치는가**: T5.9가 "`payload_ref`가 ref 형태(`:` 포함, 공백 없음)이고 원문이 아니다"만 검사하면, 바로 이 `_safe_ref`의 판별식과 **동일한 허점**을 검사 기준으로 쓰는 셈이라 원문이 우연히 콜론을 포함하고 공백이 없는 형태(압축 JSON, 전화번호, URL)면 테스트를 통과하면서 PII가 샌다.
- **어떻게 강화하는가**: (1) 테스트에 주입하는 PII를 식별 가능한 마커 문자열로 만들고 `assert MARKER not in (payload_ref or "")`을 직접 검사한다. (2) `payload_ref`가 실제 구현이 쓰기로 한 접두사 화이트리스트(예: `^(sha256:[0-9a-f]{64}|model-budget:.+|outbox:.+)$`)와 정확히 매치하는지 검사해 개방형 "콜론+무공백" 판정에 의존하지 않게 한다. (3) 이 취약점은 Phase 5 신규 코드가 아니라 **기존 공유 프리미티브** `_safe_ref` 자체에 있으므로, `runtime_trace.py`(또는 이 로직이 있어야 할 domain 계층)에 대해 "압축 JSON/전화번호 형태 문자열이 ref로 오인되지 않는다"는 독립 유닛 테스트를 Phase 1 또는 Phase 5 선결 과제로 별도 추가할 것을 권한다 — `shadow_runtime.py`·outbox 경로 등 기존 호출자도 잠재적으로 이 위험에 노출돼 있다.

### 2-2. T5.10 — AST 짝 센서가 "숫자 하한"만으로는 스코프를 특정하지 못한다

실제 생성 호출을 전부 찾아보면 `StaticModelGateway`/`StaticToolPolicyGateway`는 서로 다른 목적의 **5개 지점**에서 만들어진다: vision/OKF 인입(`:1199`, 자기 docstring에 "tenant가 없는 비-런타임 인입"이라고 명시), 일반 에이전트 게이트웨이(`:3329`), sensor_policy/`CapabilitySensorRegistry`(`:375`), sandbox tool executor(`:1764`), web_search seam(`:2608`). 이 다섯은 트레이싱이 필요한 정도가 서로 다르다 — 예컨대 `:1199`는 tenant 개념이 없는 인입 파이프라인이라 오히려 면제가 정당할 수 있다.

- **어떤 구현 오류를 놓치는가**: "호출 지점 개수 ≥ N, 그중 trace_sink 키워드 보유 개수 ≥ N"처럼 **합계 하한**만 걸면, 실제로 계속 관측이 안 되는 자리(SC-2가 요구하는 "모델을 호출한 run")가 남아도 숫자만 맞으면 통과한다. `[[refactor-blinds-the-sensor]]`가 경고하는 것과 같은 종류의 함정이다.
- **어떻게 강화하는가**: `test_agent_container_wiring.py`의 `_EXEMPT`/`_KNOWN_DEV_STUBS` 패턴을 그대로 차용해 5개 지점을 **전부 이름으로 나열**하고, 각각을 "trace_sink 주입" 또는 "면제(사유+소유 PLAN)"로 명시 분류한다. 새 생성 지점이 생기면 목록에 없어 센서가 즉시 빨개지게 만든다. 같은 파일이 이미 `inspect.signature(build_container)`로 실제 함수 시그니처를 대조하는 이중 잠금을 쓰고 있으므로, T2.3/T5.10도 하드코딩 키워드 문자열 스캔에 더해 대상 함수의 실 시그니처를 함께 확인하는 편이 안전하다.

### 2-3. T5.1 — Protocol sentinel이 존재 검사에 머문다

`test_runtime_contracts.py:46`, `:101-102`(`AuditSink`)를 보면 이 레포의 기존 관례가 `assert hasattr(ports.AuditSink, "record")`뿐이다. T5.1도 같은 스타일(`RuntimeTraceSink`에 `record_run` 존재)이 될 가능성이 높다.

- **어떤 구현 오류를 놓치는가**: `hasattr`은 메서드 **이름**만 확인하고 인자 이름·개수·순서는 전혀 보증하지 않는다. `record_run(tenant_id, run_id, ...)`처럼 인자 순서가 뒤바뀌어도 이 sentinel은 계속 GREEN이고, 실패는 나중에 호출부에서 `TypeError`나 (더 나쁘게) 우연히 타입이 맞아 **조용히 잘못된 값이 들어가는** 형태로 드러난다.
- **어떻게 강화하는가**: 같은 파일의 `_assert_exact_fields`(dataclass 필드 exact-match 패턴)처럼, `inspect.signature(ports.RuntimeTraceSink.record_run).parameters.keys()`를 명시적 튜플과 비교하는 한 줄을 추가한다. 레포 관례를 깨지 않으면서 견고성만 올리는 저비용 개선이다.

### 2-4. T7.3 — "허용 목록"이라 부르지만 실제로는 금지 목록이다

`test_trace_schema.py`는 `actor_id`/`actor_role`/`langfuse.user.id`/`langsmith.*`가 **없다**는 것만 확인한다. 계획이 "속성 키 집합의 허용 목록을 고정"한다고 표현했지만 실제 구현·확장 방향은 블록리스트다.

- **어떤 구현 오류를 놓치는가**: Phase 7에서 실수로 전혀 다른 이름(예: `storeos.model_input`, `storeos.raw_prompt`)에 원문을 실어도, 그 이름이 금지 목록에 없으면 테스트가 계속 통과한다.
- **어떻게 강화하는가**: `set(to_langfuse_otlp_attributes(envelope).keys()) <= ALLOWED_KEYS`처럼 **닫힌 허용 목록**으로 바꾼다. `ALLOWED_KEYS`를 모듈 상수로 두면 Phase 7이 새 키를 추가할 때마다 그 목록에 명시적으로 올려야 하므로 diff에서 드러난다.

### 2-5. T3.5 — "예외 또는 경고" 서술이 이분법적이라 헐거워질 수 있다

"예외 또는 경고. 무음 root 생성 금지"는 스펙으로는 맞지만, 두 갈래 중 아무거나 하나만 걸려도 테스트가 통과하도록 느슨하게 구현되면 Phase별로 실제 동작이 갈릴 수 있다. 구현 시점에 정확히 하나(예: "경고 로그 1건 + 유효한 새 root span 생성" 또는 "예외 전파")로 확정하고 그 한 가지만 단언하도록 좁히는 것을 권한다.

### 2-6. T1.5와 T5.7/T5.8의 연결이 불명확하다

T1.5는 "트레이스 실패가 반환값을 바꾸지 않는다"를 회귀 고정하지만, 이는 `_fan_out`이 도달한 **이후**의 실패만 다룬다. `model.turn`의 `cost_ref` 누락처럼 `_validate_envelope`이 `append`/`append_next` 호출 자체에서 던지는 예외(R-1의 본 위험)는 `_fan_out` 이전 단계라 T1.5의 보호 범위 밖이다. T5.7("cost_ref 없으면 model.turn을 내지 않는다")과 T5.8("트레이스 예외가 모델 호출을 죽이지 않는다")이 이 경계를 실질적으로 커버하지만, 세 테스트 사이의 책임 분담이 계획 문서에 명시적으로 연결되어 있지 않아 구현자가 "T1.5가 이미 회귀를 막아준다"고 오인할 위험이 있다. Phase 5 절에 "T1.5는 이 위험을 막지 않는다 — T5.7/T5.8이 막는다"는 한 줄을 추가할 것을 권한다.

---

## 3. 누락된 테스트

| 항목 | Phase | 무엇을 검사해야 하는가 |
|---|---|---|
| **동시성** | Phase 4/5 | 두 번째 tick(크래시홀드 재접수 등)이 같은 run을 다시 구동해도 이미 기록된 이벤트에 대해 트레이스가 중복 export되지 않는지. 기존 INV-1(`tick_driver.py`)의 멱등은 드라이브 레벨만 다루고, 이번 플랜이 새로 추가하는 span 발화 경로에 대한 재검증이 없다. |
| **멱등(재시도 시 span 중복)** | Phase 4, 5 | `_fan_out`은 `if not result.created: return result`(`runtime_trace.py:767-768`)로 재시도 시 export를 구조적으로 건너뛰지만, 이를 **명시적으로 단언하는 테스트가 하나도 없다.** 같은 `(run_id, logical_key)`로 `tracer.record_run(...)`을 두 번 호출하고 주입한 fake exporter의 `export()` 호출 횟수가 정확히 1인지 확인하는 테스트를 Phase 4/5에 추가 권장. |
| **재개(resume) 후 traceparent 연속성** | Phase 3 | 계획 본문에는 Phase 3 **품질 게이트 체크리스트**에만 "재개 시나리오에서 trace가 갈라지지 않는다 — 통합테스트"로 언급되고, T3.1~T3.9 어디에도 번호가 매겨진 RED 테스트가 없다. §7의 "각 Phase의 RED 테스트는 반드시 실패를 먼저 본다"는 원칙과 충돌하는 구멍이다. `waiting_approval` → `resume_approve` 실제 시나리오(`AgentGraphDriver.hitl_decisions` 경로)를 명시적으로 재현하는 T3.10을 추가해야 한다. |
| **tenant 격리 (파생값)** | Phase 3 | `trace_id = sha256(identity.trace_id)[:32]` 파생이 서로 다른 tenant 간에 충돌하지 않는다는 명시적 테스트가 없다. 위험도는 낮지만(`identity.trace_id` 자체가 이미 유니크할 가능성이 높음) 이 플랜이 새로 만드는 파생 함수이므로 저비용으로 닫을 수 있다. |
| **tenant 격리 (억제 카운터 공평성)** | Phase 1 | T1.7의 억제 카운터는 프로세스 전역·사유별(tenant 무관)이다. 계획 스스로 "tenant_id·run_id는 로그에 넣지 않는다"고 밝혔으므로 카운터도 tenant로 분리할 수 없는 게 자연스러운 결과이지만, 이로 인해 **한 tenant의 장애 폭주가 다른 tenant의 첫 실패 로그를 억제 임계값 통과로 조용히 삼킬 수 있다**(noisy-neighbor). 이 트레이드오프를 검사하는 테스트는 없다 — 적어도 §12 Notes에 "의도된 트레이드오프"로 명시 기록할 것을 권한다. |
| **대량(span 수백 건) — 성능** | Phase 5 | R-2("record_run이 이벤트당 ~4 쿼리")는 "통합테스트에서 지연을 측정·기록"으로만 되어 있어 **자동 회귀 게이트가 아니다.** 나중에 쿼리가 5, 6회로 늘어나도 어떤 테스트도 실패하지 않는다. counting fake `conn_factory`로 이벤트당 `cur.execute` 호출 횟수 상한을 assert하는 "쿼리 예산" 테스트로 전환할 것을 권한다(지연시간 기반보다 CI에서 안정적). |
| **부분 실패(durable append 성공, export만 실패)** | Phase 1 | 이미 T1.1/T1.2/T1.5 + 기존 `test_trace_opt_out_still_persists_without_external_sink_failure`(`test_runtime_trace_publisher.py:122`)로 잘 커버됨. 추가 불필요. |
| **`_safe_ref` PII 오탐** | Phase 1 선결 또는 Phase 5 | §2-1 참조. 별도 유닛 테스트 필요. |
| **미완주된 terminal path (10/14)** | Phase 6 | T6.4는 14개 baseline path 중 4개만 재현한다. 특히 `model_block`·`policy_deny`는 Phase 5의 `guardrail.block` 배선(T5.3, T5.13)이 정확히 채우는 이벤트들로 구성되므로 이 시점에 함께 검증하는 것이 자연스럽다 — 최소 이 둘의 추가를 권장. |

---

## 4. 배치·관례 문제

- `test/unit/model/test_gateway_tracing.py`, `test/unit/kernel/test_policy_hook_tracing.py` — 기존 트리 구조(`test/unit/model/test_model_tool_calls.py`, `test/unit/kernel/test_hitl_approval_expiry.py` 등)와 정확히 일치. 문제없음.
- `test/harness/test_observability_wiring.py`(신규) — `test/harness/`는 이미 AST 기반 배선 센서(`test_agent_container_wiring.py`, `test_donor_reachability.py`, `test_env_key_parity.py`)의 확립된 홈이다. Phase 2(T2.3)와 Phase 5(T5.10)가 같은 파일을 공유하는 것도 `test_langfuse_boundary.py`가 여러 관련 센서를 한 파일에 누적하는 기존 관례와 일치한다. 문제없음.
- `test/e2e/agents/test_agent_trace_coverage.py`(신규) — **배치가 기존 관례와 어긋난다.** 이 디렉터리의 기존 파일(`test_minimum_loop.py` 등)을 직접 읽어보면 전부 `InMemoryStore` + `ScriptedChatModel`을 쓰는 **순수 인메모리** e2e이며 Postgres 의존이 전혀 없다. 반면 T6.1~T6.4가 요구하는 `coverage_for_run(...)`은 `PostgresTrajectoryStore`의 메서드로 실제 `agent_trajectory_events`/`agent_trace_baselines` 테이블에 대한 RLS-스코프 쿼리가 필요하다. TESTING.md는 "실 PG·RLS까지 실물"인 유사 테스트를 `test/integration/agents/`(예: `test_source_watch_assembly.py`)에 위치시키는 것이 정본 관례라고 명시한다. **`test/integration/agents/test_agent_trace_coverage.py`로 옮기거나**, 굳이 `test/e2e/agents/`에 둔다면 `@pytest.mark.integration`을 명시하고 해당 디렉터리에서 실제 Postgres 픽스처가 사용 가능한지(conftest 체인) 별도로 확인해야 한다.
- 마커 선택(`security`)은 TESTING.md §2.2("trace/privacy/gateway처럼 readiness에 직접 영향을 주는 테스트는 security/integration/unit marker와 함께 readiness 보조 marker를 가질 수 있다")와 기존 `test/security/test_trace_redaction.py`·`test_pii_policy.py` 전례에 부합한다. 문제없음.
- PLAN_51은 아직 `PLAN_00_index.md §1.1 Active Plan Registry`에 등록돼 있지 않다(계획 §16에 스스로 명시). `/next`·`pytest -m readiness` 툴링이 이 플랜의 존재를 인식하지 못하는 상태로 남아있어, `validate_terminal`이 겪은 것과 같은 "있는데 아무도 안 부른다" 패턴이 계획 문서 레벨에서 반복될 위험이 있다. Phase 1 착수와 동시에 등록할 것을 권한다.

---

## 5. 품질 게이트 보강 권고

1. **Phase 1** — "로그에 tenant_id·run_id·actor_id·payload 원문이 없다(육안 + 테스트)"에서 "육안" 부분을 제거하고, T1.1이 이미 쓰는 `caplog.text`에 대해 `assert tenant_id not in caplog.text` 등을 자동화된 assertion으로 넣을 것. 사람이 매번 눈으로 스캔하는 절차는 반복될수록 생략되기 쉽다.
2. **Phase 2** — "SIGTERM drain 후 span 유실 0" 항목을 게이트 체크리스트 문장에서 T2.x 번호가 매겨진 정식 RED 테스트로 승격할 것(§3의 "게이트에는 있는데 이름 붙은 테스트가 없다" 패턴과 동일한 문제).
3. **Phase 3 관통 스모크 재검토** — "trace 1건에 span 3개가 계층으로" 확인은 이미 `InMemorySpanExporter`(`test_otel_exporter.py`에서 이미 사용 중)로 자동화 가능하다(N개 span이 같은 `trace_id`를 갖고 정확히 하나만 `parent is None`인지 assert). 사람 눈에 의존하는 수동 스모크를 Phase 1~6까지 동일 비중으로 유지하기보다, **자동화 가능한 것은 자동화하고**, 정말 사람이 봐야만 하는 Phase 7("Langfuse UI가 실제로 우리 속성 이름을 자기 방식대로 해석해 토큰/비용을 집계하는가" — 이건 Langfuse 자체의 파싱 로직이라 우리 코드로 대체 불가)에 리소스를 집중할 것을 권한다.
4. **Phase 5** — R-2 쿼리 예산 테스트(§3)를 게이트에 "측정·기록"이 아니라 pass/fail 항목으로 추가.
5. **Phase 7** — T7.3을 진짜 허용 목록(§2-4)으로 전환한 뒤 그 자체를 게이트 항목으로 명시.

### 커버리지 목표(≥90%) 평가

관측 로직 자체(발화 순서·traceparent 파생·실패 로깅·주입 배선)에 대해 90%는 현실적인 목표다 — 이 플랜이 다루는 코드가 대부분 순수 함수·명시적 분기이고 외부 I/O는 이미 기존 fake 패턴(`_Store`/`_Otel`/`_Tracer`)으로 격리돼 있기 때문이다. 다만 라인 커버리지 90%가 놓치는 것들이 있다:

- `_safe_ref`의 PII 오탐(§2-1)처럼, 코드 라인은 이미 실행되고 있어도(즉 커버되고 있어도) **의미상 잘못된 입력 분기**는 라인 커버리지로 드러나지 않는다.
- Langfuse가 실제로 우리 속성을 "generation"으로 인식하는지는 Langfuse 내부 구현이라 이 레포의 라인 커버리지 대상이 아니다 — Phase 7의 관통 스모크가 유일한 오라클이며, 이는 계획도 이미 인지하고 있다.
- 동시성·멱등(§3)은 순차 실행되는 단위 테스트로는 애초에 도달하지 않는 코드 경로가 아니라 "같은 경로를 두 번 도는 타이밍"의 문제라 라인 커버리지 수치에 반영되지 않는다.
- 운영 배포(Cloud Run scale-to-zero의 실제 SIGTERM 타이밍, 실제 네트워크 타임아웃)는 의도적 비범위이므로 커버리지 분모에서 제외하는 것이 맞다.

---

## 6. 우선순위 — 계획서에 반드시 추가할 테스트 목록

1. **[HIGH/보안]** `_safe_ref`가 콜론 포함·공백 없는 PII(압축 JSON, 전화번호)를 "이미 ref"로 오인하지 않는다는 독립 유닛 테스트, 및 T5.9를 "특정 PII 마커 문자열의 부재" 또는 "엄격한 접두사 화이트리스트 매치"로 강화.
2. **[HIGH]** T5.10을 숫자 하한이 아니라 `_EXEMPT` 스타일의 5개 생성 지점(`composition.py:375,1199,1764,2608,3329`) 명시 표로 재설계.
3. **[HIGH]** T4.3의 근거 문장("실패 run은 trace.persist조차 안 낸다")을 정정 — `_terminal()`(`tick_driver.py:196-197`)은 completed/failed 모두 `done=True`이므로 `if outcome.done:`(`composition.py:2343`) 분기상 trace.persist는 실패 run에서도 이미 나간다. T4.7의 자기 확인("재확인 필요")을 T4.3/T4.7 양쪽에 반영해 구현 착수 전 확정할 것.
4. **[MEDIUM]** "재개 후 traceparent 연속성"을 Phase 3 품질 게이트 문장에서 번호 매겨진 RED 테스트(T3.10 등)로 승격.
5. **[MEDIUM]** 동일 `(run_id, logical_key)` 재기록이 exporter를 정확히 1회만 호출한다는 멱등 회귀 테스트(Phase 4, 5 각 1건).
6. **[MEDIUM]** R-2용 쿼리 예산(호출 횟수 상한) 테스트로 "측정·기록"을 "pass/fail 게이트"로 전환.
7. **[MEDIUM]** T7.3을 금지 목록에서 닫힌 허용 목록(`set(attrs) <= ALLOWED_KEYS`)으로 전환.
8. **[MEDIUM]** T5.1에 `inspect.signature(RuntimeTraceSink.record_run)` 기반 파라미터 이름 고정 추가.
9. **[LOW/MEDIUM]** `test/e2e/agents/test_agent_trace_coverage.py`를 `test/integration/agents/`로 이동(또는 `integration` 마커 + DB 픽스처 가용성 확인).
10. **[LOW]** T6.4에 `model_block`·`policy_deny` 경로 추가(Phase 5가 이미 채우는 이벤트로 저비용 확장 가능).
11. **[LOW]** traceparent 파생값의 tenant 간 비충돌을 확인하는 짧은 테스트.
12. **[LOW]** Phase 1 억제 카운터의 tenant 간 공평성 트레이드오프를 §12 Notes에 "의도된 결정"으로 명문화(테스트보다는 문서화가 적절).

---

### 참고한 파일 (절대 경로)

- `C:\Users\aquap\Desktop\내 가게 매니저\docs\plans\PLAN_51_langfuse_observability_completion.md`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\observability\runtime_trace.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\observability\otel_exporter.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\domain\services\observability.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\model\gateway.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\kernel\policy_hook.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\composition.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\agents\tick_driver.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\evaluation\shadow_runtime.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\domain\interfaces\ports\model_gateway.py`, `state_runtime.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\unit\observability\test_runtime_trace_publisher.py`, `test_trace_schema.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\integration\test_otel_exporter.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\unit\agents\test_tick_driver_tracing.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\harness\test_langfuse_boundary.py`, `test_agent_container_wiring.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\unit\domain\test_runtime_contracts.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\unit\test_composition.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\e2e\agents\test_minimum_loop.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\TESTING.md`, `docs\HARNESS_PROTOCOL.md`, `pyproject.toml`

파일을 수정하거나 새 테스트를 작성하지 않았다 — 위 내용은 전부 읽기 전용 검토 결과다.
