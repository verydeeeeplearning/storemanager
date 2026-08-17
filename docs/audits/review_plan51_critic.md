# PLAN_51 적대적 검토 (critic)

**검토 대상**: `docs/plans/PLAN_51_langfuse_observability_completion.md`
**근거 감사**: `docs/audits/AUDIT_langfuse_observability_20260817.md`
**검토일**: 2026-08-17
**방법**: 계획서의 모든 `file:line` 주장을 실제 소스로 대조 · OTel SDK 1.43.0 실측(`uv run`) · Langfuse 공식 docs live 확인(context7 `/langfuse/langfuse-docs`)

## VERDICT: REVISE

이 계획은 진단이 정확하고 위험 감각(A-6 · R-1 · §3.1)이 레포의 실패 이력을 제대로 반영한다.
그러나 **가장 까다롭다고 스스로 표시한 지점(T3.8)에서 구현 불가능한 선택지를 권장하고,
가장 먼저 두겠다고 한 검증 수단(Phase 1)이 실제 실패 지점을 계측하지 못하며,
가장 싸다고 본 Phase(4)가 가장 늦은 Phase(6)를 성공 경로에서 깨뜨린다.**

아래 §1의 6건을 착수 전에 고치지 않으면, 7개 Phase를 전부 완료하고도 Langfuse에는
**0ms 점 span들이 한 trace 안에 평평하게 쌓이고, 성공 run마다 커버리지 경고가 뜨고,
401로 트레이스가 전멸해도 readiness는 ready를 보고하는** 상태가 된다 —
"통과했는데 목적 미달"이 정확히 세 겹으로 성립한다.

---

## 1. 치명적 결함 (이대로 가면 목적 미달)

### C-1. Phase 3 T3.8 선택지 A는 계층을 만들 수 없다 — OTel은 span_id 지정을 허용하지 않는다

**무엇이.** 계획은 T3.8에서 "권장 = A(합성 root). 단순하고 국소적이다"라고만 적고 구현
가능성을 확인하지 않았다. 실측했다(opentelemetry-api/sdk **1.43.0**):

```python
# opentelemetry/sdk/trace/__init__.py :: Tracer.start_span
parent_span_context = trace_api.get_current_span(context).get_span_context()
if parent_span_context is None or not parent_span_context.is_valid:
    parent_span_context = None
    trace_id = self.id_generator.generate_trace_id()
else:
    trace_id = parent_span_context.trace_id          # ← trace_id는 상속된다(지정 가능)
...
span_context = trace_api.SpanContext(
    trace_id,
    self.id_generator.generate_span_id(),            # ← span_id는 **항상** 생성기가 만든다
    is_remote=False, ...)
```

`start_span`의 시그니처에 `span_id` 인자는 **없다**
(`name, context, kind, attributes, links, start_time, record_exception, set_status_on_exception`).

**왜 실패하는가.** `OtelTraceExporter.export`(`src/infrastructure/observability/otel_exporter.py:60`)는
`self._tracer.start_span(span_name, context=context)`만 부른다. 따라서 `agent.run` span의
실제 span_id는 **매 export마다 랜덤 8바이트**다. 그런데 계획 T3.6은 자식 이벤트의 부모를
`_span_id(identity, "run:start")[:16]`(sha256 파생값,
`src/infrastructure/observability/runtime_trace.py:816-817`)로 잡는다.
이 두 값은 **절대 같아지지 않는다.**

결과:

| 검증 | 결과 |
|---|---|
| T3.1 (같은 trace_id) | **PASS** — 부모 context에서 상속되므로 |
| T3.2 (`agent.run`이 root, 나머지가 그 자식) | **영구 FAIL** |
| SC-1 ("span이 계층을 이룬다") | **미달** — 모든 span이 존재하지 않는 부모를 가리키는 고아 |

즉 Phase 3을 계획대로 구현하면 **"trace 1건 안에 평평한 span N개"** 가 된다.
계획이 §0에서 그려 보인 트리는 생기지 않는다. 그리고 T3.1이 PASS하므로
**테스트는 초록이고 목적은 미달**이다 — 이 플랜이 고치겠다고 선언한 바로 그 형태다.

**T3.2는 T3.8 선택지 A와 자기모순이기도 하다.** T3.2는 `agent.run`의 `span.parent is None`을
요구하는데, 선택지 A는 `agent.run`에도 합성 부모를 주는 방식이다. 둘 다 만족하는 구현은 없다.

**참고 — 발상 자체는 Langfuse 공식 방식이다.** context7로 확인한 공식 cookbook
(`langfuse-docs/cookbook/example_data_migration.ipynb`)이 정확히 같은 패턴을 쓴다:

```python
root_parent_sc = SpanContext(trace_id=int(new_trace_hex,16), span_id=int(root_span_hex,16),
                             is_remote=True, trace_flags=TraceFlags(0x01))
root_ctx  = otel_trace.set_span_in_context(NonRecordingSpan(root_parent_sc))
root_span = migration_tracer.start_span(name=..., start_time=..., context=root_ctx)
# "Root span is created with its own SpanContext as parent context so the trace_id is forced."
actual_root_span_id_hex = format(root_span.get_span_context().span_id, "016x")   # ← 핵심
for obs in observations:
    parent_hex = obs_id_map.get(obs.parent_observation_id) or actual_root_span_id_hex
```

**결정적 차이**: cookbook은 root span의 **SDK가 부여한 실제 span_id를 메모리에 들고**
자식에게 넘긴다. 단일 프로세스 1회 루프라 가능한 방식이다. Store OS는 span이 tick·프로세스·
재기동을 넘나들며 따로 발화하므로 이 값을 이어받을 수 없다. 그래서 A를 그대로 옮길 수 없다.

**어떻게 고치는가 — T3.8을 선택지 B로 뒤집는다.**

계획이 B를 기각한 근거 *"전역 영향, 권장하지 않음"* 은 **이 레포에서 사실이 아니다.**
`set_tracer_provider`/`get_tracer_provider` 호출이 `src`·`test` 전수 grep **0건**이다.
`build_trace_exporter`(`src/infrastructure/composition.py:3593-3602`)가 자기 `TracerProvider`를
만들고 `provider.get_tracer("store-os")`만 쓴다 — 전역 등록을 하지 않는다.
따라서 `TracerProvider(id_generator=...)`는 **전역이 아니라 이 exporter 국소**다.

1. `DeterministicSpanIdGenerator(RandomIdGenerator)` 신설 —
   `generate_span_id()`가 contextvar에 심긴 값을 반환하고, 비어 있으면 `super()`로 낙하.
2. `OtelTraceExporter.export`가 `start_span` 직전에 `int(envelope.span_id[:16], 16)`을
   contextvar에 심고, `finally`에서 리셋한다.
3. `build_trace_exporter`에서 `TracerProvider(resource=..., id_generator=<그것>)`.
4. `agent.run`만 합성 부모(trace_id 강제용)를 받고, 나머지는
   `agent.run`의 **파생 span_id**를 부모로 받는다 → 두 값이 같아지므로 계층이 성립한다.
5. 부수 효과로 봉투 `span_id` ↔ OTel span_id ↔ `storeos.parent_span_id`가 **한 값**이 된다
   (§4-4의 "span_id 개념이 셋" 문제도 함께 닫힌다).
6. T3.2를 실제 구조로 다시 쓴다:
   `agent.run.parent.span_id == 합성 root id` / 나머지 `parent.span_id == derived(agent.run)`.
7. all-zero 방지(T3.6)를 **span_id에도** 적용한다 — 계획은 trace_id만 언급한다.

⚠️ Phase 3은 계획의 종속 그래프에서 4·5·6·7의 뿌리다. 이 결함은 SC-1 하나가 아니라
**플랜 전체의 진단 수단**을 무력화한다.

---

### C-2. Phase 1은 잘못된 층을 계측한다 — 진짜 싱크 실패는 `_fan_out`이 볼 수 없다

**무엇이.** T1.6은 `RuntimeTracePublisher._fan_out`의 `failures`를 로그로 올린다
(`src/infrastructure/observability/runtime_trace.py:759-795`). 그런데 `_fan_out`이 볼 수 있는
실패는 셋뿐이다:

1. `prepare_trace_export`의 `TypeError`/`ValueError` → `privacy:*` (`:774-775`)
2. `self._otel.export(...)`가 `False` 반환 → `otel` (`:784-790`)
3. `export` 호출의 동기 예외 → `otel:<ExcType>` (`:791-792`)

그리고 2번이 발생하는 경우는 **`tracer is None`(엔드포인트 미설정)뿐**이다 —
`otel_exporter.py:53`의 `if not projection["external_export"] or self._tracer is None`에서
`external_export=False`는 `_fan_out:781`이 앞서 걸러 냈기 때문이다. 계획 자신이 §4에서
이 사실을 정확히 적어 놓았다.

**왜 실패하는가.** `OtelTraceExporter.export`는 `start_span` → 속성 설정 → `span.end()` →
`return True`다(`otel_exporter.py:60-69`). **실제 HTTP 전송은 `BatchSpanProcessor`의 백그라운드
워커 스레드**가 나중에 한다(`composition.py:3600`). 401·타임아웃·엔드포인트 오타·큐 드롭은
전부 `export()`가 이미 `True`를 돌려준 **뒤에** 일어나고, `OTLPSpanExporter.export`의
`SpanExportResult.FAILURE`는 우리 코드로 **한 번도 올라오지 않는다**.

따라서:

- **Phase 1의 관통 스모크가 작동하지 않는다.** §4 품질게이트의
  *"잘못된 LANGFUSE_SECRET_KEY로 /tick 1회 → 로그에 실패가 보인다"* 는
  T1.6·T1.7·T1.9·T1.10을 완벽히 구현해도 **아무 로그를 만들지 않는다.**
- §14.2 표의 *"실패 시 신호: 아무 일도 안 일어나면 미구현"* 이 **정확히 반대로 읽힌다** —
  구현했는데도 아무 일이 안 일어난다. 구현자는 자기 코드가 틀렸다고 판단하고 헤맨다.
- **SC-5가 달성되지 않는다.**
- **Phase 7 T7.7이 무너진다.** "Phase 1의 실패 카운터를 사용 → 설정됨이 아니라 도달함으로
  판정"인데 그 카운터는 **영원히 0**이다. 401로 트레이스가 전멸한 상태에서 readiness가
  ready를 보고한다 → **G7이 닫히지 않은 채 닫힌 것처럼 보인다.**
  `[[permanent-block-vs-transient-failure]]` · `[[red-gate-hides-defects]]` 가
  같은 자리에서 세 번째로 반복되는 형태다.

**어떻게 고치는가 — 계측 지점을 `SpanExporter` 경계로 옮긴다.**

1. `CountingSpanExporter(SpanExporter)` 래퍼 신설:
   `export(spans) -> SpanExportResult`를 위임하고 `FAILURE`면 사유 키(`otlp:failure`)로
   카운터 증가 + T1.7 억제 로깅. `shutdown`/`force_flush`는 그대로 위임.
2. `build_trace_exporter`에서
   `BatchSpanProcessor(CountingSpanExporter(OTLPSpanExporter(...)))` 로 감싼다.
   드롭 계측이 필요하면 `max_queue_size` 초과도 같은 래퍼에서 센다.
3. 카운터를 `OtelTraceExporter`에 노출해 **T7.7 readiness와 T1.8의 `configured`가
   같은 객체를 읽게** 한다(지금 계획은 둘을 다른 곳에서 만든다).
4. `_fan_out` 로깅(T1.6)은 유지하되 사유 키를 **정직하게 좁혀 이름 짓는다** —
   `privacy:<ExcType>` · `sink_unconfigured`. 지금의 `otel`이라는 이름은
   "OTLP 전송 실패"로 오독된다.
5. Phase 1 관통 스모크의 기대치를
   *"잘못된 키 → otlp:failure 카운터 증가 + 경고 1건"* 으로 바꾼다.

---

### C-3. Phase 4가 Phase 6의 커버리지를 성공 경로에서 영구히 깨뜨린다

**무엇이.** Phase 4 매핑표는 `done=True, termination_reason="completed"` 에
`driver.call` → `trace.persist` 를 낸다. 그런데 `trajectory_coverage`의 terminal path 추론
(`src/infrastructure/observability/runtime_trace.py:219-224`):

```python
elif "approval.gate" in names and "driver.call" in names: terminal_path = "resume_approve"
elif "driver.call" in names:                              terminal_path = "sync_success"
elif "model.turn" in names:
    terminal_path = "model_block" if "guardrail.block" in names else "model_no_action"
```

`ACTIVE_TRACE_BASELINE["sync_success"]`(`runtime_trace.py:64-74`)는 **`tool.call`을 요구한다**:
`agent.run · privacy.policy_decision · redaction.apply · model.turn · output.sanitize ·
eval.sample_decision · tool.call · driver.call · trace.persist`.

**왜 실패하는가.** 에이전트 tick 경로에서 `StaticToolPolicyGateway`를 지나는 도구는
**웹검색 하나뿐**이다:

- `src/infrastructure/composition.py:2608` — `gateway = StaticToolPolicyGateway(receipt_key=...)`
- `src/infrastructure/composition.py:2625` — `run=PolicyBoundExecutor(gateway=gateway).execute`
  → `PolicyBoundSearch`에만 결속된다.
- 도너의 나머지 도구(store·notifier·dossier·grounding)는 각 `*_seam.py`로 직접 간다 —
  policy gateway를 지나지 않는다.
- 게다가 searcher는 **Tavily 키가 있을 때만** 붙는다
  (`composition.py:2439-2440` 주석: *"searcher는 Tavily 키가 있을 때만 붙는다"*).

따라서 Phase 4+5+6이 모두 끝난 뒤, **웹검색을 하지 않은 정상 완료 run마다**
`validate_terminal`이 `incomplete sync_success trace: tool.call`을 던진다. T6.3에 따라
run은 죽지 않고 경고만 남는다 → **성공 경로에서 상시 발생하는 경고**가 된다.
몇 주 안에 아무도 그 경고를 읽지 않고, 커버리지 판정은 신호가 아니라 소음이 된다.

**대조군**: Phase 4가 없으면 같은 run은 `model.turn` 기준으로 `model_no_action`(`:224`)으로
떨어지고, 그 요구(`:27-35`)는 **Phase 5만으로 전부 충족된다.**
즉 **Phase 4는 관측을 늘리면서 Phase 6의 판정을 망가뜨리는 유일한 Phase**다.
계획의 종속 그래프(§2.3)는 `4 → 5 → 6`을 그리면서 이 상호작용을 한 줄도 언급하지 않는다.

**어떻게 고치는가.** Phase 6 착수 전에 셋 중 하나를 결정하고 §12에 기록한다.

- **(a)** `Phase 5c` 신설 — 도너 도구 실행 경계(`executor_seam`·`store_seam`·`notifier_seam`)에도
  `tool.call`을 낸다. 목적에 가장 충실하나 범위가 늘어난다.
- **(b) 권고** — `driver.call`을 **도구 호출이 있었을 때만** 낸다. 도구 없는 완료 run은
  `model_no_action`으로 남고 Phase 5만으로 커버리지가 성립한다. 가장 작고 안전하다.
- **(c)** baseline 승번(`runtime-v4`)으로 `sync_success`에서 `tool.call`을 뺀다 →
  **A-6 위반**이므로 Phase 7까지 미뤄야 한다.

---

### C-4. R-1 대응 #3은 구현 불가능하다 — 그리고 A-3의 근거가 사실과 다르다

**무엇이.** `publish_next`(`src/infrastructure/observability/runtime_trace.py:739-757`)의 구조:

```python
def publish_next(self, envelope, identity, policy, *, baseline_ref, payload=None, ...):
    result, stored = self._store.append_next(envelope, identity, policy,
                                             baseline_ref=baseline_ref)   # ← try 없음
    return self._fan_out(result, stored, payload=payload, ...)            # ← 여기부터 try
```

그리고 `_fan_out`의 첫 줄은 `if not result.created: return result`(`:767-768`)다.
즉 **`append_next`가 던지는 모든 예외는 `_fan_out`에 도달하지 않는다.**
Phase 1이 `_fan_out` 안에 심는 로깅은 이 예외들을 **한 건도 볼 수 없다.**
따라서 R-1 대응 #3 *"삼킨 예외는 Phase 1의 로깅으로 반드시 남긴다"* 는
**존재하지 않는 메커니즘에 기대고 있다.**

계획이 R-1로 지목한 `cost_ref` 검증(`:296-297`)은 `_validate_envelope` 안에 있고,
그 함수와 `append_next`에는 **같은 모양의 raise가 최소 10곳** 더 있다:

| 위치 | 조건 | Phase 5에서 현실적으로 발생하는가 |
|---|---|---|
| `:293` | `unknown runtime trace event` | T6.7이 `eval.sample`을 지우면 |
| `:296` | `model.turn requires a durable cost_ref` | 계획이 유일하게 다룬 것 |
| `:322` | `trace {field} does not match frozen identity` | **예 — grounding/review 슬롯(M-8)** |
| `:333` | `trace {field} does not match frozen policy` | 정책 갱신 중인 run |
| `:426` `:542` | `trajectory run does not exist in tenant scope` | **예 — graph_runs 행 없는 호출자** |
| `:432` `:548` | `capability differs from frozen run` | ctx 손조립 시 |
| `:568` | `trajectory retry differs from the immutable stored event` | **예 — logical_key 재사용 시** |
| psycopg | `OperationalError` · `too many clients` | **예 — C-5 참조** |

그리고 **Phase 3 T3.9가 `_validate_envelope`에 traceparent 형식 검사를 하나 더 추가한다** —
플랜이 R-1과 똑같은 모양의 지점을 스스로 늘린다. 계획의 대응 5종은 전부 `cost_ref`
한 조항만 겨냥하므로, 나머지 10곳에 대해서는 **아무 대응이 없다.**

**A-3의 근거도 사실과 다르다.** 계획은 *"트레이스 실패는 절대 호출자 트랜잭션을 죽이지
않는다 / 근거: `fail_closed=False`가 이미 그 판단이다"* 라고 적었다. `fail_closed`는
**외부 싱크만** 지배한다. composition의 주석이 명시한다(`composition.py:3563-3564`):

> *"The durable store is mandatory. External exporters are telemetry and may never abort a
> model/tool/outbox transaction."*

저장 경로는 **지금 아무도 모델 경로에서 부르지 않기 때문에** 위험하지 않은 것이고,
**Phase 5가 정확히 그것을 바꾼다.** 즉 A-3은 존재하지 않는 보호막을 근거로 든다.

**어떻게 고치는가 — 제안된 5종이 왜 부족한지와 함께.**

계획의 5종은 ①A-4 준수 ②게이트웨이 호출을 try/except ③삼킨 예외를 Phase 1 로깅으로
④`cost_ref` None이면 미발화 ⑤T5.9 회귀 고정 이다. ①④⑤는 `cost_ref` **한 조항만** 막고,
③은 위에서 보였듯 **닿지 않으며**, ②는 위치가 틀렸다(게이트웨이마다 흩어진다).

1. R-1의 표현을 "`cost_ref` 문제"에서
   **"`publish_next`의 저장 경로 전체가 호출자에게 예외를 올린다"** 로 넓힌다.
2. T5.16(게이트웨이마다 try/except)을 **`ActiveRuntimeTracer` 안쪽의 명시적 경계**로 옮긴다.
   예: `try_record_run(...) -> bool` 신설 — 게이트웨이·도구 경계는 그것만 쓰고,
   예외 전파형 `record_run`은 shadow·outbox 경로가 계속 쓴다.
   흡수 지점이 1곳이 되고 로깅도 한자리에 남는다(4~5곳에 try를 흩지 않는다).
3. 그 경계에서 **`except Exception`** 으로 잡는다 — `(TypeError, ValueError)`만 잡으면
   psycopg 예외가 모델 호출을 죽인다.
4. 삼킨 예외를 **그 경계에서** 로그로 올린다(T1.7과 같은 억제 규약).
   Phase 1의 `_fan_out` 로깅에 위임하지 않는다.
5. T5.8("트레이스 예외가 모델 호출을 죽이지 않는다")의 fake를
   `cost_ref` 예외가 아니라 **`append_next`가 던지는 예외**로 바꾼다 —
   그래야 실제 위험 지점을 고정한다.

---

### C-5. `record_run`이 이벤트당 신규 Postgres 커넥션 3~4개를 연다 — Phase 5가 이것을 10~30배로 늘린다

**무엇이.** `_conn_factory`(`src/infrastructure/composition.py:1537-1543`)에 **풀이 없다**:

```python
def _conn_factory(dsn: str) -> Callable[[], Any]:
    import psycopg
    def factory() -> Any:
        return psycopg.connect(dsn)      # ← 호출마다 새 커넥션
    return factory
```

이벤트 1건의 왕복:

| 단계 | 위치 | 커넥션 |
|---|---|---|
| `record_run` → `self._runs.load(...)` | `runtime_trace.py:857` | 1 |
| `_record_snapshot` → `baseline_ref_for_run(...)` | `:917-922` | 2 |
| 최초 1회 `register_baseline(...)` | `:925-933` | 3 |
| `publish_next` → `append_next(...)` (쿼리 4개: `FOR UPDATE` + span 조회 + `max(event_seq)` + INSERT) | `:532-630` | 4 |

**왜 실패하는가.** 현재 tick당 3 이벤트 ≈ 커넥션 9~12개. Phase 4+5 후 모델콜 1회당 5 이벤트,
도구당 1~2, 드라이버 2~3. 그리고 이것은 **ReAct 루프**다 —
`DEFAULT_RECURSION_LIMIT = 60`(`src/infrastructure/agents/tick_driver.py:50`).
모델 턴 10회짜리 run 하나가 **50+ 이벤트 = 150~200개 신규 커넥션**을 Supabase Seoul로
TLS 핸드셰이크와 함께 연다. Cloud Run 동시성까지 곱하면 `too many clients already`가
가설이 아니라 **예측**이다.

그리고 **그 실패는 C-4의 try/except가 삼킨다** → 모델 호출은 성공하고 트레이스만 조용히
사라진다. 즉 이 플랜이 고치려던 상태로 정확히 되돌아가는데, 이번에는 **DB가 압박받는
상태로** 되돌아간다.

**R-2의 완화가 부족하다.**

- ① *"tracer 인스턴스 공유(Phase 2)로 baseline 재등록 제거"* — 이득이 계획이 말하는 것보다
  작다. `_registered` set(`:813`, `:925`)은 `register_baseline` 호출만 막고,
  **`baseline_ref_for_run`은 매 이벤트마다 무조건 돈다**(`:917-922`).
  T2.5의 *"공유가 오히려 이득이다(baseline 재등록 DB 왕복이 줄어든다)"* 는 과대평가다.
- ② *"run별 identity/baseline 캐시 도입"* — 방향은 맞으나 **선택 사항으로 적혀 있다.**
- ③ *"통합테스트에서 지연을 측정하고 기록"* — 완화가 아니라 관찰이다.
  기록만 하면 **어떤 수치든 게이트를 통과한다.**

**어떻게 고치는가 — Phase 5의 필수 선결로 승격한다.**

1. **커넥션 풀** — `psycopg_pool.ConnectionPool`로 `_conn_factory`를 교체하거나,
   최소한 tracer가 tick 스코프 커넥션을 재사용하게 한다. **이것이 없으면 Phase 5를 켜지 않는다.**
2. **run별 baseline 캐시** — `(tenant_id, run_id) → baseline_ref`를 tracer에 캐시.
   run 안에서 baseline은 정의상 불변이다(`baseline_ref_for_run`이 혼재를 예외로 막는다, `:655-656`).
   이벤트당 왕복 1회가 즉시 사라진다.
3. **identity/policy 캐시** — `record_run`의 `run_store.load()`도 run 스코프 캐시 대상.
   frozen이므로 안전하다.
4. **배치 append** — 게이트웨이의 5개 이벤트를 한 트랜잭션에 넣는 `append_many`.
   `FOR UPDATE` 1회 + 다중행 INSERT로 왕복이 4→1이 된다.
5. Phase 5 게이트에 **정량 상한**을 못박는다: *"run당 추가 DB 왕복 ≤ N, 추가 지연 ≤ M ms"*.

---

### C-6. 모든 span의 지연이 0이다 — Phase 7의 목표(지연 집계)가 구조적으로 달성 불가

**무엇이.** 두 층에서 시간이 버려진다.

1. **exporter가 시간을 넘기지 않는다.**
   `src/infrastructure/observability/otel_exporter.py:60-68`은
   `span = self._tracer.start_span(span_name, context=context)` → … → `span.end()`다.
   실측: `Tracer.start_span`은 `start_time: int | None`을, `Span.end`는 `end_time`을
   **받는다**(`inspect.signature(Span.end)` → `self`, `end_time`). 넘길 수 있는데 넘기지 않는다.
2. **넘기려 해도 값이 없다.** `_record_snapshot`(`runtime_trace.py:936-937`)이
   `now = datetime.now(UTC).isoformat()`을 만들어 `started_at=now, ended_at=now`로
   **같은 값**을 넣는다. 그리고 `to_langfuse_otlp_attributes`
   (`src/domain/services/observability.py:139-172`)는 두 필드를 **투영조차 하지 않는다.**

**왜 실패하는가.** Langfuse는 span의 start/end로 latency를 계산한다 —
공식 cookbook이 `start_time=_to_ns(obs.start_time)` · `child.end(end_time=_to_ns(obs.end_time))`를
명시적으로 넘긴다(context7 확인). 우리 span은 전부 **export 시각의 0ms 점**이다. 결과:

- Phase 7 Goal 문장 *"Langfuse UI에서 모델별 토큰·비용·**지연**이 집계된다"* → 지연 영원히 0
- D-1 기본 가정의 *"토큰·모델·**지연**·비용 4종"* → 3종만 가능
- C-1을 고쳐 계층이 생겨도 **waterfall이 의미 없다.** SC-1 체크박스는 켜지지만
  "이 run에서 무슨 일이 있었나"의 **시간 축이 없다** — 감사가 G2에서 지적한
  *"타임라인도 재구성되지 않는다"* 는 계층만 고쳐서는 닫히지 않는다.

**어떻게 고치는가.**

1. `ActiveRuntimeTracer.record*`에 `started_at`/`ended_at`을 호출자가 넘길 수 있게 한다
   (기본값은 현재 동작 유지 — 기존 호출부 무파손).
2. 게이트웨이는 provider 호출 **전** 시각을 잡아 `model.turn`의 `started_at`으로 넘긴다.
   `ModelUsage["latency_ms"]`가 이미 있으므로(`gateway.py:1026-1033`)
   `ended_at = started_at + latency_ms`로 정확히 계산된다 — **새 계측이 필요 없다.**
3. `OtelTraceExporter.export`가 `envelope.started_at`/`ended_at`을 ns로 변환해
   `start_span(..., start_time=...)` · `span.end(end_time=...)`에 넘긴다.
4. `test/integration/test_otel_exporter.py`에
   *"span 지연이 봉투의 시간 차와 같다"* 를 고정한다.

---

## 2. 중대한 우려 (동작하지만 대가가 큼)

### M-1. `interrupt` terminal path는 도달 불가 — T6.4가 명세대로 만족될 수 없다

`ACTIVE_TRACE_BASELINE["interrupt"]`(`runtime_trace.py:94-104`)는 `trace.persist`를 요구한다.
그런데 composition의 불변식(`composition.py:2340-2344`)은 `trace.persist`를
**`outcome.done`일 때만** 낸다 — 그 주석이 이유를 명시한다.
`interrupt` 추론은 `terminal_status == "waiting_approval"`(`:213`)일 때만 나오고 그때는
`done=False`다. 그리고 승인 만료 경로는 `termination_reason`을 `timed_out` 또는
`version_unavailable`로 쓴다(`src/infrastructure/kernel/approval_expiry.py:100-103`) —
둘 다 `_TRACE_FAILURE_STATUSES`(`:175-177`)라 `interrupt`가 아니다.

따라서 둘 중 하나다:
- **(a)** 종결 tick에서만 부른다 → `interrupt`는 **죽은 baseline 항목**이고
  T6.4의 4종 중 1종이 재현 불가
- **(b)** 매 tick 부른다 → 승인 대기 run마다 `incomplete interrupt trace: trace.persist`
  **영구 경고**

A-6이 baseline 수정을 금지하므로 Phase 6에서 고칠 수도 없다.
**고침**: T6.4를 `sync_success`·`resume_approve`·`resume_reject`·`tool_failure`로 바꾸고,
`interrupt` 불일치를 "A-6 때문에 Phase 7 이후 승번 대상"으로 §12에 등재한다.

### M-2. T5.15/T5.17이 게이트웨이를 하나로 본다 — 실제 조립 지점은 최소 5곳

`StaticToolPolicyGateway` 생성 지점(전수):
`composition.py:375`(sensor_policy) · `:1764` · `:2608`(search) ·
`src/infrastructure/mcp/secure_runtime.py:766`. 그 위에
`RoutingToolPolicyGateway`(`src/infrastructure/mcp/integration.py:55`)가 라우팅한다.

또한 계획이 적은 `policy_hook.py:756`은 **클래스 위치가 아니다** —
클래스는 `src/infrastructure/kernel/policy_hook.py:394`이고 이름도
`ToolPolicyGateway`가 아니라 **`StaticToolPolicyGateway`** 다
(`ToolPolicyGateway`는 포트 Protocol, `src/domain/interfaces/ports/tool_execution.py:124`).

더 나쁜 것: T5.10의 짝 센서가 열거 하한 `>= 2`를 검사하는데,
**5곳 중 2곳만 배선해도 통과한다.** 하한은 리팩터 실명(`[[refactor-blinds-the-sensor]]`)은
막지만 절반 배선(`[[existence-check-is-not-correctness]]`)은 막지 못한다.
**고침**: 센서를 "열거된 **모든** 생성 지점이 `trace_sink=`를 넘긴다 + 열거 수가 하한 이상"으로
쓴다. 하한은 실측치(현재 4)로 고정한다.

### M-3. Phase 7의 readiness "도달함" 판정이 배포 롤아웃을 막을 수 있다

`/readyz`는 배포 파이프라인이 폴링한다 —
`.github/workflows/backend-deploy.yml:587`(candidate 게이트) · `:632`(rollout 검증).
T7.7의 "무근거 ready 금지"를 곧이곧대로 구현하면 **span을 한 번도 내보내지 않은 새
컨테이너가 not-ready**가 되어 롤아웃이 실패한다. 카운터는 프로세스 로컬이므로
scale-to-zero·다중 인스턴스에서 인스턴스마다 판정이 갈린다. 계획은 cold start만 언급하고
**cross-process 문제는 언급하지 않는다.**
**고침**: 3상태 판정 — `unconfigured`(env 없음) / `configured_unverified`(설정됨, export 0건
→ **ready**) / `failing`(최근 창 FAILURE > 0 → not ready). `failing`은 성공 1건 이상을 본
뒤에만 켠다.

### M-4. 유일한 실증 수단이 "고장"으로 등재된 전제에 걸려 있다

§14.2가 `docker compose -f deploy/local/langfuse/compose.yaml up -d`를 요구하고,
§3.2·§14.2가 "pytest 전체 GREEN은 무엇도 실증하지 않는다 / 관통 스모크가 유일한 실증"이라고
못박는다. 그런데 §2.1은 "로컬 Langfuse 기동 확인"을 **미체크 선결**로만 적고 비차단으로 둔다.

레포 메모리(`plan46-donor-activation`)의 기록:
*"현재 유일한 차단(코드 아님): 로컬 Docker의 생성/기동 경로가 고장이라(network create 무응답,
run -d가 Created에서 정지) Langfuse compose를 띄우지 못했다. Phase 8.3의 실제 dataset push가
여기 막혀 있다."*

즉 **7개 Phase의 품질게이트가 모두 한 번도 실행된 적 없는 단계에 의존한다** —
`[[red-gate-hides-defects]]`의 교과서적 형태다. 실제로 벌어질 일: 각 Phase가 pytest GREEN으로
완료 선언되고, 스모크는 "환경 문제로 보류"로 남는다.
**고침**: Phase 0을 만들어 로컬 Langfuse 기동을 **차단 선결**로 승격하고, 성공 증거를
§12에 기록한 뒤 Phase 1을 시작한다.

### M-5. 실패 로그로 "어느 run의 span이 사라졌는지" 알 수 없다

T1.6이 `tenant_id`·`run_id`를 로그에서 뺀다(옳은 판단). 그런데 G9(로그 수집)를 비범위로
두었으므로 trace_id 상관관계도 없다. 남는 정보는 `event_name`·`capability`뿐 →
**어떤 run이 관측 밖으로 나갔는지 특정할 수 없다.**
그리고 감사 G9가 지적했듯 레포에 `basicConfig`/`dictConfig`가 **전무**하다 → 기본 root WARNING.
T1.8이 "기동 시 1회 `_log.info`"를 쓰므로 그 신호는 **출력되지 않는다.**
**고침**: (1) 로그에 `envelope.span_id`를 싣는다 — sha256 파생값이라 PII가 아니고
`agent_trajectory_events`의 멱등 키라 **DB에서 정확히 역추적 가능**하다.
(2) T1.8을 `warning` 1회로 바꾸거나 최소 `dictConfig`를 이 플랜 범위에 넣는다.

### M-6. R-1은 production에서만 발현한다 — T5.7의 RED가 로컬에서 재현되지 않는다

`model_cost_ref`(`runtime_trace.py:884`)는
`cur.fetchone() is not None or not is_prod()` 이면 ref를 돌려준다.
**비-prod에서는 원장 행이 없어도 항상 ref가 나온다.** 따라서 T5.7은 `is_prod()`를
강제하지 않으면 §3.1이 요구하는 "RED가 실제로 실패한다"를 만족할 수 없고,
R-1은 **prod 첫 배포에서 처음 발현**한다.
**고침**: T5.7에 `APP_ENV=prod` monkeypatch를 명시하고 §12에 "prod 전용 결함"을 기록한다.

### M-7. Phase 7이 필요로 하는 속성 이름은 벤더 접두사다 — AGENTS.md §5와 정면 충돌

context7 공식 docs 확인 결과 Langfuse가 읽는 이름은
`langfuse.observation.type` (= generation) · `langfuse.observation.model.name` ·
`langfuse.observation.usage_details` · `langfuse.observation.cost_details`이다
(+ `gen_ai.*` semconv도 파싱한다).
AGENTS.md §5와 `src/domain/services/observability.py:117-118`은
"벤더 이름을 접두사로 쓰면 싱크를 바꿀 때마다 이름이 거짓말이 된다"로 이를 금지하고,
`langfuse.session.id` 하나만 예외로 뒀다. Phase 7은 이 예외를 **4~5개 더** 늘려야 한다.
계획은 "live 확인 후 고정"만 적고 이 정책 충돌을 예고하지 않는다.
**고침**: D-1을 확장해 "벤더 접두사 예외 허용 범위"를 함께 결정하고,
**`gen_ai.*`(벤더 중립)를 1차로 시도**하고 UI에 안 뜰 때만 `langfuse.observation.*`로
내려가는 순서를 T7.5에 못박는다.

### M-8. grounding/review 모델 호출은 관측되지 않는다 — SC-2가 부분적으로만 참

`build_agent_grounding`(`composition.py:2429`)은 `model_route="review"` 슬롯으로
**identity 모델과 다른 모델**을 쓴다(`src/infrastructure/agents/model_seam.py:60-64`).
`append_next`는 frozen `runtime_identity`와의 **바이트 동일**을 요구한다
(`runtime_trace.py:543-544`). review 경로가 다른 identity를 실으면 ValueError →
C-4의 try/except가 삼킴 → **근거 대조 모델콜은 Langfuse에 안 보이고 비용도 안 잡힌다.**
**고침**: SC-2를 "identity 슬롯 모델콜"로 정직하게 좁히거나, review 슬롯이 같은 frozen
identity를 쓰는지 확인해 §12에 기록한다.

### M-9. §13의 "각 Phase 독립 롤백"은 배포를 넘나드는 run에 대해 거짓이다

`waiting_approval` run은 며칠 산다. Phase 5를 롤백하면서 Phase 4·6을 유지하면, 배포 전
이벤트(model.turn 등)와 배포 후 이벤트(driver.call만)가 섞인 궤적이 남아 추론이
`sync_success`로 떨어지고 privacy/redaction/model.turn 전부 missing으로 보고된다.
롤포워드 방향도 같다. §13은 "append-only라 과거 이벤트가 남는다"만 인정하고
**혼재 궤적의 판정 왜곡**은 인정하지 않는다.
**고침**: §13에 항목을 추가하고, T6.9의 구조화 로그에 **baseline 요구 집합과 실제 집합을
함께** 남겨 오판정을 사람이 구별할 수 있게 한다.

### M-10. `RuntimeTraceSink`를 `AuditSink` 그대로 미러하면 `mypy src`가 막는다

`AuditSink.record(entry: Mapping[str, str]) -> None`
(`src/domain/interfaces/ports/model_gateway.py:242`).
`ActiveRuntimeTracer.record_run`은 `TrajectoryAppendResult`를 반환한다
(`runtime_trace.py:844-856`). Protocol 멤버를 `-> None`으로 선언하면 반환형 불일치로
mypy가 거부한다 — Phase 5 품질게이트 항목이다.
**고침**: T5.11에 `def record_run(...) -> object: ...` (또는 `Any`)를 명시한다.

### M-11. §16의 레지스터 지시가 이미 사실이 아니다

§16은 §1.1.1 플랜 번호 범위를 `PLAN_43까지` → `PLAN_51까지`로 갱신하라고 적었다.
실제 `docs/plans/PLAN_00_index.md:66`은 이미 **"번호상 PLAN_50까지"** 다
(PLAN_48·49·50 행도 §1.1에 있다). 찾을 문자열이 없으므로 그대로 수행하면 아무것도
바뀌지 않는다 — `[[blind-bulk-replace]]`.
**고침**: `PLAN_50까지` → `PLAN_51까지`로 정정.

### M-12. T5.13의 "`_record_event` 한 곳에서 매핑"은 5-이벤트 순서와 양립하지 않는다

`_record_event`는 성공 경로에서 **1회만** 불린다
(`src/infrastructure/model/gateway.py:965`). BLOCK 경로가 8곳 더 있지만 각 경로도 1회다.
즉 그 choke point에서는 `MODEL_TRACE_EVENT_ORDER`의 5개를 순서대로 낼 수 없다 —
한자리에서 몰아 내면 **`started_at`이 전부 동일**해져 C-6을 악화시킨다.
또한 그 audit entry에는 **`actor_id`가 들어 있다**(`gateway.py:1004`) — entry를 payload로
흘리면 SC-8을 지키는 유일한 방어가 `data_class="confidential"` 하나가 된다.
**고침**: "choke point 한 곳" 문구를 내리고 발화 지점을 4곳으로 명시한다 —
`_decide` 직후 / `REDACT_AND_EXECUTE` 분기 / `budget_ledger.settle` 직후(`gateway.py:897`) /
`_with_sampling_envelope`. 그 4곳이 `gateway_tracing.py`의 단일 함수를 부르게 해 중복만 없앤다.

### M-13. T4.3/T4.7이 서로 모순이고, 사실 확인이 안 된 채로 남아 있다

T4.3은 "현재 실패 run은 `trace.persist`조차 내지 않는다"라며 RED 기대를 FAIL로 적었다.
T4.7은 같은 것을 두고 "나가지 **않는다**(…안에 있으므로 나간다 — 재확인 필요)"라고
스스로 뒤집는다.
실측: `_terminal`(`src/infrastructure/agents/tick_driver.py:186-198`)은 실패 task에도
`DriveOutcome(done=True, termination_reason="failed")`를 돌려주므로
**`trace.persist`는 이미 나간다.** §3.1을 적용하면 T4.3은 틀린 테스트다.
**고침**: T4.3을 "실패 run이 `guardrail.block`을 낸다(trace.persist는 이미 나간다)"로
정정하고 T4.7을 삭제한다.

### M-14. Phase 5 게이트의 "`test_langfuse_boundary.py` 여전히 GREEN"은 증거가 아니다

그 센서는 `src/{domain,application,infrastructure}/agents/` 트리에서 문자열
`langfuse`·`CallbackHandler`를 찾는 것뿐이다(`test/harness/test_langfuse_boundary.py:32-42`).
Phase 5는 `model/gateway.py`·`kernel/policy_hook.py`를 만지므로 **무엇을 하든 항상 GREEN**이다.
"콜백을 달지 않았다는 증거"로 제시되지만 아무것도 증명하지 않는다 —
`[[existence-check-is-not-correctness]]`.
**고침**: 게이트를 실질로 바꾼다 — "게이트웨이가 내는 모든 봉투가 `prepare_trace_export`를
지난다"를 계약 테스트로 고정한다(발화가 `RuntimeTraceSink` 포트만 통과하고, 그 유일
production 구현이 publisher를 거치는지 검사).

---

## 3. Phase 순서·크기 재검토

### 3.1 현행 그래프의 문제

| 계획의 주장 | 실제 |
|---|---|
| `Phase 3 → Phase 4` (하드 엣지) | **기술 종속이 아니다.** 근거가 "계층 없는 span 12개는 3개보다 읽기 어렵다" = 진단 편의다. Phase 4·5는 traceparent 없이 완전히 구현·테스트된다 |
| `Phase 5 → Phase 6` | 맞다. 그러나 **불충분**하다 — Phase 6은 `tool.call` 커버리지(C-3)까지 필요하다 |
| Phase 4가 4번째 | Phase 4는 **Phase 6을 깨뜨리는 유일한 Phase**다(C-3). 가장 싸지만 가장 위험한 순서 위치에 있다 |
| Phase 3이 3번째 | 불확실성 최고 Phase(T3.8 미해결, 실제로는 **무너진다** — C-1)를 4·5·6·7의 뿌리에 두었다 |
| Phase 1이 "이후 모든 Phase의 검증 수단" | 방향은 옳지만 **잘못된 층을 계측한다**(C-2). 고치지 않으면 검증 수단이 생기지 않는다 |
| Phase 2가 2~3h | C-5(커넥션 풀·캐시)를 포함해야 하므로 **4~5h**가 맞다 |

### 3.2 권고 순서 (현행 vs 권고)

**현행**: `1 → 2 → 3 → 4 → 5 → 6 → 7`

**권고**:

```
Phase 0   로컬 Langfuse 기동 (차단 선결, M-4)                        신규
Phase 1   싱크 실패 가시화 — SpanExporter 층으로 이동 (C-2)           수정
Phase 2   exporter 단일화 + 커넥션 풀/캐시 (C-5)                      범위 확대 2~3h→4~5h
Phase 3S  traceparent 스파이크 — 2h 타임박스, IdGenerator 확인 (C-1)  신규
Phase 5a  포트 + 게이트웨이 모델 span + R-1 회귀 3종                  분할
Phase 3   trace 계층 구현(선택지 B) + 시간 전달 (C-1·C-6)             수정
Phase 5b  도구 span — 조립 지점 전수 (M-2)                            분할
Phase 4   드라이버 span — driver.call은 도구 호출 시에만 (C-3)        수정·후순위
Phase 6   커버리지 판정 + 도달 가능한 4종만 (M-1)                     수정
Phase 7   비용·토큰(+지연) · readiness 3상태 (M-3·M-7)                수정
```

**근거.**

- **Phase 3을 스파이크로 쪼갠다.** 지금 형태의 Phase 3은 "권장 A"가 무너지면 3~4h가 아니라
  재설계다(C-1). 결론만 먼저 사고, 5a와 병행 가능하게 한다. 종속 그래프의 `3 → 4`·`3 → 5`
  엣지는 기술 종속이 아니므로 끊어도 된다.
- **5a를 3보다 앞으로 당긴다.** 5a는 `model_no_action` 커버리지를 혼자 완성하고,
  **R-1이라는 최대 위험을 가장 이른 시점에 노출**한다. 계층 없이도 `model.turn`이 Langfuse에
  뜨는지는 눈으로 확인 가능하다(span 1개짜리 trace로).
- **Phase 4를 5 뒤로 보낸다.** `driver.call`이 커버리지 추론을 `sync_success`로 미는 것이
  C-3의 방아쇠다. 5b(도구 span)가 먼저 있어야 그 전환이 안전하다.
- **Phase 2의 범위를 넓힌다.** C-5의 커넥션 풀·캐시는 Phase 5의 선결이다. exporter 단일화와
  같은 조립 층 작업이므로 Phase 2가 자연스러운 자리다.
- **Phase 6 앞에 게이트를 세운다**: "모든 도너 도구가 `tool.call`을 내는가, 아니면 (b)로
  `driver.call`을 좁혔는가"를 확인하지 않으면 Phase 6은 소음 생성기가 된다.

### 3.3 Phase 5 크기 — 쪼개는 선은 옳으나 실제로 쪼개지 않았다

계획은 5-7h · T5.1~T5.19(19개)에 **포트 신설 + 계약 단일 PR 동기화 + 게이트웨이 2종(실제 5
조립 지점) + 신규 모듈 추출**을 담았다. R-8이 *"Phase 5를 5a(게이트웨이)·5b(도구)로 쪼갤 수
있게 설계"* 라고 적었지만 **실제로 쪼개지 않았다** — 쪼갤 수 있다고 적어 두면 쪼개지지 않는다.
쪼개는 선 자체(게이트웨이/도구)는 **옳다.** 실측 기준으로 다시 나누면:

| | 내용 | 독립 머지 | 완성되는 baseline 경로 |
|---|---|---|---|
| **5a** | T5.1·T5.11(포트+sentinel+TESTING.md) · T5.12·T5.13·T5.14 · T5.2·T5.3·T5.4 · **T5.7·T5.8·T5.9(R-1 회귀 전부)** · T5.16 · T5.18 | 예 | `model_no_action` · `model_block` |
| **5b** | T5.5·T5.6 · T5.15 · T5.17(전 조립 지점) · T5.10(전수 짝 센서) | 예 | `policy_deny` |
| **5c** | 도너 도구 경계 `tool.call` 결정 — C-3의 (a) 또는 (b) | 예 | `sync_success` · `tool_failure` |

**핵심**: R-1 회귀 3종(T5.7·T5.8·T5.9)을 **전부 5a에** 넣는다.
5b로 미루면 최대 위험이 머지 불가 구간을 통과한다.

---

## 4. 계획이 놓친 것

1. **샘플링이 없다.** `Sampler`/`TraceIdRatio` 전수 grep **0건**. Phase 5 후 span 볼륨이
   run당 3 → 12~50+로 느는데(재귀 상한 60) 볼륨 추정도, 상한도, 샘플링 결정도 없다.
   **T3.6의 flags=`01` 고정이 사실상 "샘플링 100% 영구 고정"** 이다 — 그 함의를 명시하고
   최소한 `OTEL_TRACES_SAMPLER` 훅을 남길지 결정해야 한다.

2. **멀티 tenant trace 격리가 없다.** 전 tenant가 하나의 Langfuse 프로젝트로 가고
   `storeos.tenant_id`는 **속성**일 뿐이다(`observability.py:147`). DB는 RLS로 격리하는데
   싱크에는 경계가 없다 — Langfuse UI 접근자는 전 tenant를 본다. `payload_ref`·`session_id`·
   `policy_snapshot_hash`가 함께 나간다. SC-8은 *필드 집합*만 보고 *접근 통제*는 보지 않는다.
   Langfuse를 self-host로 고른 이유(국외이전 표면)를 생각하면 등재되어야 한다.

3. **보존 기간이 sink에서 집행되지 않는다.** `retention_class`
   (`policy.trace_retention_policy`에서 옴, `runtime_trace.py:968`)는 속성으로만 나가고
   Langfuse에 그것을 읽는 규칙이 없다. span 볼륨 10배는 미집행 보존 표면 10배다.

4. **span_id 개념이 셋이 된다.** 봉투 `span_id`(32 hex, `_span_id`) / traceparent의 부모
   (16 hex) / SDK가 부여한 실제 span_id(랜덤 8바이트). Phase 3 후 `storeos.span_id`·
   `storeos.parent_span_id`·`storeos.traceparent`가 서로 안 맞는 값을 들고 나간다 →
   다음 사람이 "왜 고아인가"를 엉뚱한 필드로 대조한다. C-1의 수정(IdGenerator)이 이 셋을
   하나로 만든다는 점을 §12에 명시할 것.

5. **토큰·비용이 durable하지 않다.** T7.6 선택 A는 값을 **봉투(전송용)** 에만 싣는다.
   `agent_trajectory_events`는 `cost_ref`만 저장한다(`runtime_trace.py:590-628`).
   Langfuse가 죽거나 보존이 만료되면 "이 run이 얼마였나"에 답할 수 없고 원장을 조인해야
   한다 — 그것은 관측이 아니다. 선택 A의 대가로 기록할 것.

6. **`prepare_trace_export`가 이벤트당 두 번 돈다.** `_fan_out:771`과
   `otel_exporter.py:50`. redaction+속성 투영이 중복이다. 지금은 3회/tick이라 무해하지만
   Phase 5가 5~15배로 늘린다. Phase 2의 REFACTOR 후보.

7. **로깅 설정이 레포에 없다**(감사 G9). Phase 1의 산출물이 로그인데 착지할 곳이 없다.
   G9 전체를 비범위로 두는 것은 타당하나 **`dictConfig` 최소 1개**는 Phase 1 범위여야 한다.

8. **관통 스모크의 자동화 가능분을 자동화하지 않았다.**
   `test/integration/test_otel_exporter.py`의 `_in_memory_tracer`(InMemorySpanExporter)로
   SC-1(계층)·SC-3·SC-4·SC-6·SC-7·SC-8은 전부 기계 검증 가능하다.
   사람 눈이 반드시 필요한 것은 **둘뿐**이다: ① Langfuse가 우리 trace 구조를 렌더하는가
   ② Langfuse가 generation/토큰/비용 속성을 해석하는가.
   Phase 6 게이트의 *"4개 terminal path를 각각 재현하고 판정을 **육안 확인**"* 은
   재현·회귀가 되지 않는다 — 자동 테스트로 내려야 한다.

9. **`eval.sample` 제거(T6.7 A)의 파급 1건이 누락됐다.**
   `test/unit/observability/test_trace_schema.py:69`가 그 이름을 명시적으로 열거한다.
   제거 시 함께 수정 대상(`REQUIRED_SPAN_NAMES`는 `observability.py:29`).

10. **capability 커버리지가 `mon03` 하나다.** `instruction_for` 매핑이 `mon03`뿐이므로
    (AGENTS.md) 이 플랜의 모든 관통 스모크는 **단일 capability**에서만 실증된다.
    `exe01`·`peo01`·`peo02`·`lab01`이 배선되는 시점에 baseline 경로가 다시 검증되어야 한다 —
    등재되어야 할 잔여.

---

## 5. 반대 의견 (계획이 옳고 내 우려가 과한 부분)

- **A-6(baseline 내용 불변)은 과보수가 아니라 필수다.** 실측: `register_baseline`은 내용
  불일치 시 `ValueError("baseline_ref is already frozen to another revision")`
  (`runtime_trace.py:394-397`)를 던지고, `tracer.record`는 `composition.py:2312`에서
  **try 없이** 불린다. 즉 baseline 내용을 건드리면 기존 tenant의 **tick 전체가 죽는다.**
  계획의 판단이 정확하고 대가(R-4)도 정확히 산정했다.
  덧붙여 Phase 4의 신규 span(`approval.gate`·`driver.call`·`guardrail.block`)은 전부
  `REQUIRED_SPAN_NAMES`(`observability.py:17-32`)에 이미 있으므로 어휘 변경이 필요 없다 —
  계획이 이 점도 맞게 짚었다.

- **Phase 6을 Phase 5 뒤로 미룬 근거는 정확하다.** `ACTIVE_TRACE_BASELINE["no_action"]`이
  정확히 `("agent.run","agent.step","trace.persist")`(`:26`)이고 `trajectory_coverage`의
  마지막 `else`가 `no_action`(`:228`)이다. 지금 붙이면 **진짜로 false green**이고, 그것을
  코드로 고정하게 된다. `[[existence-check-is-not-correctness]]`의 정확한 적용이다.

- **선택지 A의 "합성 root" 발상 자체는 Langfuse 공식 방식이다.** context7으로 확인한
  cookbook이 문자 그대로 *"Root span is created with its own SpanContext as parent context
  so the trace_id is forced"* 를 한다. 즉 계획이 틀린 것은 발상이 아니라 **자식의 부모 id를
  파생값으로 잡을 수 있다고 본 부분**이다. 그리고 "root span에 dangling parent가 있으면
  Langfuse가 거부할 것"이라는 내 초기 우려는 **과했다** — 공식 cookbook이 정확히 그 형태를
  만든다. C-1의 수정은 "A를 버려라"가 아니라 "A에 IdGenerator를 더해라"에 가깝다.

- **A-2(결정론적 파생)와 T3.3·T3.4·T3.5는 정확히 필요한 것들이다.**
  all-zero id의 무음 무시, 깨진 traceparent의 무음 root 낙하 둘 다 실재한다 —
  `TraceContextTextMapPropagator.extract`는 실패 시 **주어진 context를 그대로 돌려주므로**
  `start_span(context=<빈 Context>)`가 되어 조용히 새 root가 된다(`otel_exporter.py:56-60`).
  이것을 미리 잡은 것은 좋은 판단이고, T3.5를 `@pytest.mark.security`로 둔 것도 적절하다.

- **traceparent가 멱등을 깨지 않는다.** `append_next`의 재시도 비교 집합
  (`runtime_trace.py:556-566`)에 `traceparent`가 없고 DB 컬럼도 아니다. Phase 3이 기존
  궤적의 멱등을 건드리지 않는다 — 계획이 명시하지 않았지만 결과적으로 안전하고 롤백도 깨끗하다.

- **T5.19의 "shadow_runtime과 성급히 통합하지 않는다"는 옳다.** 실측: shadow는 `tool.call`
  뒤에 **항상** `guardrail.block`을 내고 termination을 `policy_denied`로 덮는다
  (`src/infrastructure/evaluation/shadow_runtime.py:196-207`) — dry-run 규약이다.
  합치면 둘 다 틀어진다. "하지 않는 결정도 §12에 기록"까지 요구한 것도 좋다.

- **D-2(본문 비노출)를 비범위로 못박은 것은 옳다.** `prepare_trace_export`
  (`observability.py:352-357`)가 `data_class in {confidential, restricted}`면 payload를 버리고,
  실 경로 기본이 `confidential`(`runtime_trace.py:828`)이다. 이 기본을 관측 편의로 바꾸는
  것은 프라이버시 결정이다. 다만 **결과를 정직하게 적어야 한다**: Langfuse의
  `langfuse.observation.input/output`이 영구히 비므로, 이 플랜이 만드는 관측은
  "메트릭·경로 관측"이지 "무엇을 말했는지 보는 관측"이 아니다.

- **G9(로그 수집) 제외도 대체로 옳다.** Cloud Run은 stdout→Cloud Logging이 기본이므로
  warning은 실제로 남는다. M-5는 "로그 수집 층을 만들라"가 아니라 **"로그에 조인 키를 넣고
  level을 warning으로"** 라는 2줄짜리 요구다.

- **짝 센서를 grep이 아니라 AST로, 열거 하한과 함께**라는 설계(T2.3·T5.10)는 이 레포의
  실패 이력(`[[grep-shaped-conclusions]]`·`[[refactor-blinds-the-sensor]]`)에 정확히
  대응한다. M-2는 그 설계를 부정하는 것이 아니라 **하한을 전수 검사로 강화**하라는 것이다.

- **§3.1(센서 자기점검)과 §3.2(pytest GREEN은 완료가 아니다)는 이 플랜에서 가장 좋은
  부분이다.** 문제는 규칙이 아니라 그 규칙이 의존하는 스모크가 못 돈다는 것(M-4)이다.

- **A-1(구체 tracer가 아니라 Protocol에 의존)도 옳다.** `AuditSink`
  (`model_gateway.py:235-242`)가 이미 같은 문제를 같은 방식으로 풀었다는 관찰이 정확하다 —
  패턴을 하나 더 만들지 않는 판단은 맞다(반환형만 M-10처럼 조정하면 된다).

---

## 6. 우선순위 권고

| # | 항목 | 심각도 | 무엇을 구하는가 |
|---|---|---|---|
| 1 | **C-1** Phase 3 T3.8을 **선택지 B(국소 `IdGenerator`)** 로 뒤집는다. A로는 계층이 생기지 않는다(OTel `start_span`이 span_id를 지정받지 않음 — 실측). B의 기각 근거 "전역 영향"은 `set_tracer_provider` 0건이라 사실이 아니다 | 🔴 착수 전 필수 | SC-1, Phase 3~7 전체 |
| 2 | **C-2** Phase 1의 계측 지점을 `_fan_out`에서 **`SpanExporter` 래퍼**로 옮긴다. `export()==False`는 "endpoint 미설정"만 뜻하고 401·타임아웃은 워커 스레드 안에서 사라진다 | 🔴 착수 전 필수 | SC-5, G7, 플랜 전체의 검증 수단 |
| 3 | **C-3** Phase 4의 `driver.call`을 **도구 호출이 있었을 때만** 내도록 좁히고 Phase 4를 Phase 5 뒤로 옮긴다. `tool.call`은 웹검색(Tavily 키 有)에만 존재한다 | 🔴 착수 전 필수 | SC-6, Phase 6이 소음이 되는 것 |
| 4 | **C-4** R-1의 범위를 `cost_ref`에서 **`publish_next` 저장 경로 전체**로 넓히고, 예외 흡수+로깅을 `ActiveRuntimeTracer` 안쪽 경계로 옮긴다. `except Exception`으로 psycopg까지 잡는다. A-3의 근거 문장을 정정 | 🔴 착수 전 필수 | SC-7 |
| 5 | **C-5** 커넥션 풀 + run 스코프 baseline/identity 캐시 + `append_many`를 **Phase 2로 승격**하고 Phase 5 게이트에 정량 상한을 넣는다 | 🔴 Phase 5 선결 | SC-2·SC-3의 실제 도달, 운영 안정성 |
| 6 | **M-4** Phase 0(로컬 Langfuse 기동)을 **차단 선결**로 만들고 기동 증거를 §12에 기록한다 | 🔴 Phase 1 선결 | 모든 Phase 게이트 |
| 7 | **C-6** exporter가 `start_time`/`end_time`을 넘기고 게이트웨이가 실제 `started_at`을 공급한다. 지금은 모든 span이 0ms | 🟠 Phase 3 또는 7 | Phase 7 목표(지연), SC-1의 타임라인 |
| 8 | **M-1** T6.4의 4종을 도달 가능한 것으로 교체하고 `interrupt` baseline 불일치를 승번 대상으로 등재 | 🟠 Phase 6 전 | T6.4 만족 가능성 |
| 9 | **M-2** T5.10 센서를 "전 조립 지점 전수 + 하한"으로, T5.15 대상을 `StaticToolPolicyGateway`(`policy_hook.py:394`) 4곳 + MCP `RoutingToolPolicyGateway`로 정정 | 🟠 Phase 5 | SC-3 |
| 10 | **M-3** readiness를 3상태로. 지금 설계는 롤아웃 게이트(`backend-deploy.yml:587,632`)를 막을 수 있다 | 🟠 Phase 7 | G7, 배포 가능성 |
| 11 | **M-5** 로그에 `span_id`를 싣고 T1.8을 warning으로. 최소 `dictConfig` 1개 | 🟠 Phase 1 | SC-5의 실용성 |
| 12 | **M-6** T5.7에 `APP_ENV=prod` 강제. R-1이 prod 전용 결함임을 §12에 기록 | 🟠 Phase 5 | RED 자기점검(§3.1) |
| 13 | **M-7** D-1을 "벤더 접두사 예외 허용 범위"까지 확장. `gen_ai.*` 우선 시도 순서를 T7.5에 못박기 | 🟠 Phase 7 전 | AGENTS.md §5 정합 |
| 14 | **§4-1·2·3** 샘플링 결정(flags=01 = 100% 영구) · Langfuse 프로젝트 단위 tenant 격리 · sink 보존 미집행 — 최소한 §0.2 비범위 표에 **명시적으로 등재** | 🟠 착수 전 | 등재하지 않으면 다음 감사가 다시 발견한다 |
| 15 | **M-8~M-14** 문서·계약 정정 7건 (review 슬롯 관측 불가 · 롤백 in-flight 왜곡 · `-> object` · `PLAN_50까지` · `_record_event` choke point 철회 · T4.3/T4.7 사실 정정 · boundary 센서를 실질 게이트로 교체) | 🟡 각 Phase 내 | 계획 정확성 |
| 16 | **§4-8** 관통 스모크 중 자동화 가능분(SC-1·3·4·6·7·8)을 `InMemorySpanExporter` 기반 통합테스트로 내리고, 사람 눈은 ①Langfuse 렌더 ②generation 속성 해석 **2건으로 축소** | 🟡 각 Phase | 회귀 가능성 |

---

### 한 줄 결론

이 계획은 진단이 정확하고 위험 감각(A-6·R-1·§3.1)이 레포의 실패 이력을 제대로 반영한다.
그러나 **가장 까다롭다고 스스로 표시한 지점(T3.8)에서 구현 불가능한 선택지를 권장하고,
가장 먼저 두겠다고 한 검증 수단(Phase 1)이 실제 실패 지점을 계측하지 못하며,
가장 싸다고 본 Phase(4)가 가장 늦은 Phase(6)를 성공 경로에서 깨뜨린다.**

위 1~6번을 착수 전에 고치지 않으면, 7개 Phase를 전부 완료하고도 Langfuse에는
**0ms 점 span들이 한 trace 안에 평평하게 쌓이고, 성공 run마다 커버리지 경고가 뜨고,
401로 트레이스가 전멸해도 readiness는 ready를 보고하는** 상태가 된다 —
즉 "통과했는데 목적 미달"이 정확히 세 겹으로 성립한다.
