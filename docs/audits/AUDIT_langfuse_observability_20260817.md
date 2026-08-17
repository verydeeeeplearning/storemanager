# AUDIT — Langfuse 관측 배선 전수 점검 (2026-08-17)

> 질문: *"Backend Agent가 Langfuse 기반 observability로 구성돼 있는데, Langfuse 기반 logger가 빠짐없이 구현돼 있나?"*
>
> 범위: `src/domain/services/observability.py` · `src/infrastructure/observability/*` ·
> `src/infrastructure/composition.py`(트레이서·exporter 조립) · `src/infrastructure/api/main.py`(drain) ·
> `.github/workflows/backend-deploy.yml`(env) · 관련 테스트 전수.
> 방법: 정적 전수 grep + 소비자 역추적(선언이 아니라 **호출자**로 판정).

---

## 0. 한 줄 결론

**아니다. 파이프는 서 있지만, 그 파이프에 물을 붓는 쪽이 거의 비어 있다.**

경계(redaction)·속성 투영·OTLP exporter·인증 파생·내구 저장·SIGTERM drain·배포 env까지
**"싣는 장치"는 전부 구현돼 있다.** 그러나 실제 에이전트 실행 경로가 발화하는 span은
**`agent.run` · `agent.step` · `trace.persist` 3종뿐**이고, 그마저 **서로 다른 trace로 흩어져**
Langfuse에 도착한다. 모델 호출·도구 호출·승인·차단·비용은 **한 건도 나가지 않는다.**

`[[wiring-exists-vs-wiring-runs]]`와 같은 형태다 — 배선이 있는 것과 배선이 도는 것은 다르다.
여기서는 한 걸음 더 나쁘다: **배선은 돌고 있는데, 흐르는 내용이 3개뿐이다.**

---

## 1. 판정 요약

| # | 갭 | 심각도 | 상태 | 증거 |
|---|---|---|---|---|
| **G1** | 실 에이전트 경로가 span 3종만 발화 (모델·도구·승인·차단 전부 없음) | 🔴 치명 | 미구현 | `composition.py:2312,2331,2344` / `src` 전수 grep |
| **G2** | `traceparent=None` 고정 → span마다 별개 root trace, 계층 없음 | 🔴 치명 | 미구현 | `runtime_trace.py:941` ↔ `otel_exporter.py:56` |
| **G3** | 싱크 실패가 조용함 — `failures` 폐기 + 모듈 로거 미사용(죽은 로거) | 🟠 높음 | 미구현 | `runtime_trace.py:22, 769-795` |
| **G4** | `validate_terminal` 호출자 **0건**, 게다가 지금 부르면 **false green** | 🟠 높음 | 미구현 | repo 전수 grep |
| **G5** | Langfuse가 읽는 LLM 의미 속성(`gen_ai.*`·generation) 없음 → 토큰/비용 0 | 🟡 중간 | 미구현 | `observability.py:139-172` |
| **G6** | 에이전트 드라이버가 exporter를 **따로** 만든다(주입 우회 + drain 누락) | 🟡 중간 | 결함 | `composition.py:2434` vs `2809` |
| **G7** | readiness `trace_sink`가 **주소 존재**만 검사 | 🟢 낮음 | 등재됨 | `composition.py:1907-1913` |
| **G8** | `eval.sample`은 어휘에만 있고 발화처 없음 | 🟢 낮음 | 미구현 | `observability.py:29` |
| **G9** | 애플리케이션 **로그**는 Langfuse로 가지 않음(span만 감) | ℹ️ 정보 | 설계상 부재 | logging 설정 전무 |

---

## 2. 실제로 서 있는 것 (GREEN — 다시 만들 필요 없음)

이 부분은 견고하다. 아래 갭들을 고칠 때 **이것들을 우회하지 않는 것**이 조건이다.

| 자산 | 위치 | 확인 사항 |
|---|---|---|
| fail-closed redaction 경계 | `domain/services/observability.py:337-363` | `trace_policy_ref`·tenant opt-out·data_class 3중 게이트. 미상 policy → 예외 |
| 속성 투영 | 같은 파일 `122-172` | `langfuse.session.id` 1개 매핑 + `storeos.*` 19종. 🔒 `actor_id`·`actor_role` 미노출 유지 |
| OTLP exporter | `observability/otel_exporter.py` | BatchSpanProcessor, `force_flush`/`shutdown`, traceparent context 복원 **지원** |
| SIGTERM drain | `api/main.py:179-198, 326` | scale-to-zero trailing span 유실 방지. 실패해도 종료 비차단 |
| 인증 파생 | `composition.py:3609-3640` | `LANGFUSE_PUBLIC_KEY/SECRET_KEY` → Basic. 키 출처 단일화, 명시 헤더 우선 |
| 내구 trajectory | `observability/runtime_trace.py:338-698` | append-only, RLS(GUC), `span_id` 멱등, identity/policy 정합 대조, baseline freeze |
| outbox 트레이스 | `composition.py:2962` → `record_outbox` | 실제로 배선돼 있고 통합테스트도 있다 |
| 경계 센서 | `test/harness/test_langfuse_boundary.py` | 🔒 Langfuse `CallbackHandler`를 에이전트 트리에 다는 것을 금지(= redaction 우회 차단) |
| 배포 env | `backend-deploy.yml:44-48, 78-95, 556` | `LANGFUSE_OTLP_ENDPOINT`/`PUBLIC_KEY` 정의+필수검증, `SECRET_KEY`는 Secret Manager |

---

## 3. 갭 상세

### G1 🔴 실 에이전트 경로가 span 3종만 낸다

**증거.** `src/` 전수에서 span 이름 리터럴을 발화하는 곳은 두 군데뿐이다.

```
composition.py:2312   tracer.record(ctx, "agent.run",     …)
composition.py:2331   tracer.record(ctx, "agent.step",    …)
composition.py:2344   tracer.record(ctx, "trace.persist", …)   # outcome.done 일 때만
evaluation/shadow_runtime.py:155-225   ← 평가 **그림자** 경로 (실 tenant 아님)
```

`ACTIVE_TRACE_BASELINE`이 요구하는 나머지 10종 —
`privacy.policy_decision` · `redaction.apply` · `model.turn` · `output.sanitize` ·
`eval.sample_decision` · `tool.call` · `driver.call` · `approval.gate` · `guardrail.block` —
을 발화하는 **production 코드는 0건**이다.

`ModelGateway`(`infrastructure/model/gateway.py`)에는 트레이서 주입 자체가 없다.
`ToolPolicyGateway`(`kernel/policy_hook.py`)도 `audit_sink`만 있고 트레이서는 없다.

⚠️ **선언과 코드가 어긋나 있다.** `test_langfuse_boundary.py:11` 은
*"트레이스는 `ModelGateway` 경계가 소유하고 OTLP로 나간다"* 라고 적고 있는데,
그 경계에 트레이서가 없다. 센서는 **콜백을 다는 것**을 막을 뿐, 경계가 실제로 트레이스를
내는지는 검사하지 않는다.

**결과.** Langfuse에서 실 tenant run은 이렇게 보인다 — "시작했다 / 그래프를 돌렸다 / 끝났다".
어떤 모델을 얼마에 몇 토큰 썼는지, 어떤 도구를 왜 호출했는지, 무엇이 차단됐는지,
승인 대기에 걸렸는지는 **전부 보이지 않는다.** 관측의 목적 대부분이 달성되지 않는다.

**필요한 구현.**
1. `ModelGatewayPort` 경계(=`gateway.py`)에 트레이서 seam을 뚫고
   `privacy.policy_decision` → `redaction.apply` → `model.turn` → `output.sanitize` →
   `eval.sample_decision` 를 발화. `model.turn`은 **`cost_ref` 필수**다
   (`runtime_trace.py:296`) — 공급자는 이미 있다(`ActiveRuntimeTracer.model_cost_ref`,
   현재 shadow 경로만 사용).
2. `ToolPolicyGateway` 경계에서 `tool.call` / 거부 시 `guardrail.block`.
3. 승인 경로(`approval.gate`)와 실행 경로(`driver.call`)를 `tick_driver` 결과에서 발화.
4. 🔒 **본문이 아니라 ref만 싣는다** — `_safe_ref` 규약을 지킨다(`data_class=confidential` 유지).

> 참고: 발화 지점의 정답 배치는 `shadow_runtime.py:150-230` 에 **이미 있다.**
> 그림자 경로가 production 경로보다 관측이 풍부한 상태이므로, 그 순서를 실경로로 옮기는 일이다.

---

### G2 🔴 span 계층이 만들어지지 않는다 — 1 run = N개의 별개 trace

**증거.**

```python
# runtime_trace.py:941 — 실 경로 봉투 생성
traceparent=None,          # ← 항상 None
```
```python
# otel_exporter.py:55-60
context = None
if envelope.traceparent:                      # ← None이면 건너뜀
    context = TraceContextTextMapPropagator().extract(...)
span = self._tracer.start_span(span_name, context=context)   # context=None → 새 root span
```

`storeos.trace_id` · `storeos.parent_span_id` 는 **문자열 속성**일 뿐이다.
Langfuse(및 모든 OTLP 백엔드)는 **OTel span context**로 trace를 묶는다.

**결과.** run 하나가 3개 span을 내면 Langfuse에는 **span 1개짜리 trace가 3개** 생긴다.
부모–자식 관계가 없으므로 타임라인도, "이 run에서 무슨 일이 있었나"도 재구성되지 않는다.
유일하게 묶이는 축은 `langfuse.session.id`(세션 단위)뿐이다.

**🔑 exporter는 이미 이 기능을 지원한다.** `test_export_links_valid_traceparent_context`
(`test/integration/test_otel_exporter.py:91-101`)가 traceparent가 주어지면
trace_id·parent가 정확히 복원됨을 고정하고 있다. **공급자만 없다** —
`[[hard-fail-default-needs-a-supplier]]` 그대로다.

**필요한 구현.**
- `ActiveRuntimeTracer`가 run 단위 **root span context를 한 번 만들고 유지**하며,
  각 이벤트 봉투에 W3C `traceparent`(`00-<32hex trace>-<16hex parent span>-01`)를 채운다.
- `_span_id()`가 이미 `sha256(...)[:32]`로 결정론적 id를 만들고 있으므로,
  trace_id는 `identity.trace_id`에서, parent span id는 `_span_id(identity,"run:start")[:16]`에서
  결정론적으로 파생할 수 있다(재시작·재시도에도 같은 값 → 멱등 유지).
- 🔒 결정론을 깨지 않을 것. 랜덤 id를 쓰면 재개(resume) 시 trace가 갈라진다.

---

### G3 🟠 싱크 실패가 조용하다

**증거.**

```python
# runtime_trace.py:22
_log = logging.getLogger(__name__)      # ← 이 모듈에서 단 한 번도 사용되지 않는다
```
```python
# runtime_trace.py:769-795  _fan_out()
failures: list[str] = []
...
if not self._otel.export(...):
    failures.append("otel")
except Exception as exc:
    failures.append(f"otel:{type(exc).__name__}")
if failures and self._fail_closed:       # ← production은 fail_closed=False (3565)
    raise TracePublishError(...)
return result                            # ← failures 를 **그대로 버린다**
```

production 조립은 `fail_closed=False`가 **의도된 값**이다(텔레메트리가 트랜잭션을 죽이면 안 된다).
그 판단은 옳다. 문제는 **그 대가로 아무 신호도 남기지 않는 것**이다.

더 나쁜 갈래가 하나 있다. `export()`가 `False`를 돌려주는 경우는
`external_export=False`(앞에서 이미 걸러짐) 또는 **`tracer is None`(= endpoint 미설정)** 뿐이다.
즉 **"싱크가 아예 없음"과 "싱크 정상"이 애플리케이션 관점에서 구분되지 않는다.**

`[[permanent-block-vs-transient-failure]]`·`[[red-gate-hides-defects]]` 와 같은 부류다.

**필요한 구현.**
- `_fan_out`에서 `failures`가 비지 않으면 `_log.warning`으로 **어느 싱크가 왜 죽었는지** 남긴다.
  (죽은 로거를 살리는 일이다 — 이미 선언돼 있다.)
- 🔒 run당 매번 로그를 쏟지 않도록 **동일 사유는 억제 카운터**로 접는다(배치 경로라 폭주 가능).
- exporter가 "미설정"인 경우와 "설정됐는데 실패"를 **다른 신호**로 분리한다.
  전자는 기동 시 1회 warning, 후자는 실패 시 warning.
- (선택) 실패 카운터를 readiness/헬스에 노출해 G7과 함께 닫는다.

---

### G4 🟠 `validate_terminal` 호출자 0건 — 그리고 지금 부르면 통과한다

**증거.** repo 전수에서 `validate_terminal`은 **정의 1건 + 주석/문서 4건**뿐이다.
호출하는 production 코드도, 테스트도 없다.

```
src/infrastructure/observability/runtime_trace.py:888   def validate_terminal(...)   ← 정의
src/infrastructure/composition.py:2433                  # "…커버리지가 성립한다" ← 주석뿐
```

**🔒 더 중요한 것: 지금 호출해도 결함을 못 잡는다.**
`trajectory_coverage`의 terminal_path 추론(`runtime_trace.py:189-228`)은
`driver.call`·`model.turn`·`guardrail.block`이 **없으면** `no_action`으로 떨어진다.
그런데 `ACTIVE_TRACE_BASELINE["no_action"]`이 요구하는 것이 정확히
`agent.run`·`agent.step`·`trace.persist` **그 3개**다.

→ 모델과 도구를 실제로 호출한 run도 **"완결된 no_action"** 으로 판정된다.
센서가 자기가 못 보는 것을 근거로 통과시킨다 — `[[existence-check-is-not-correctness]]`.

**필요한 구현.**
- G1 이후에 `/tick` 종결 지점에서 `validate_terminal(run_id, tenant_id, terminal_status)`를 호출한다.
  (순서가 중요하다 — G1 전에 붙이면 false green을 코드로 고정하게 된다.)
- terminal_status를 추론에 넘겨 경로를 **관측이 아니라 상태**로 결정하게 한다
  (이미 `terminal_status` 인자를 받도록 설계돼 있다).
- 실패 시 처리 정책을 정한다: 트랜잭션은 죽이지 않고 warning + 카운터(= G3와 같은 규약).

---

### G5 🟡 Langfuse의 LLM 의미 속성이 없다 — 토큰·비용 대시보드가 빈다

현재 나가는 속성은 `langfuse.session.id` 1개 + `storeos.*` 19개다.
Langfuse가 **generation(LLM 호출)** 으로 인식해 토큰·비용·모델 지연을 집계하려면
관측 타입과 `gen_ai.*` 계열 사용량 속성이 필요하다.

**결과.** G1을 고쳐 `model.turn`을 내보내더라도, Langfuse UI에서는 **일반 span**으로 남고
토큰·비용 집계는 계속 0이다. 비용 관측이 목적이라면 G1만으로는 닫히지 않는다.

**레포에는 이미 재료가 다 있다.** `estimate_cost_krw`, `build_cost_budget_evidence`
(`domain/services/observability.py:193-297`), `model_budget_reservations` 원장,
`ModelUsage(input_tokens/output_tokens)`. **관측으로 흘려보내는 다리만 없다.**

**필요한 구현 (⚠️ 프라이버시 결정 포함 — 단계를 나눈다).**
1. **안전한 최소 단위 먼저**: `model.turn` span에 관측 타입 + **모델명 · 토큰수 · 지연 · 비용**만.
   이 넷은 사람 데이터가 아니다. 지금 나가는 필드 집합을 넓히는 성격이 아니다.
2. 🔒 **input/output 본문은 별도 결정**이다. `trace_policy_ref`가 `redacted` 계열이고
   `data_class`가 `confidential`/`restricted`가 **아닐 때만** 허용된다
   (`prepare_trace_export:352-357`). 현재 실 경로는 `data_class="confidential"` 기본이라
   본문이 나가지 않는다 — 그 기본을 바꾸는 것은 관측 작업이 아니라 **프라이버시 결정**이다.
3. 🔒 `langfuse.user.id`는 계속 주지 않는다(`observability.py:130-132`의 결정 유지).
4. ⚠️ 공식 속성 이름은 **live 확인 후** 고정한다(AGENTS.md 규약: context7 → 공식 docs).
   이 보고서는 이름을 지정하지 않는다 — 지정하면 그 자체가 미검증 근거가 된다.

---

### G6 🟡 에이전트 드라이버가 exporter를 따로 만든다

```python
# composition.py:2809 — tick runtime: 주입받은 exporter 사용
runtime_tracer = build_active_runtime_tracer(app_factory, trace_exporter=trace_exporter)

# composition.py:2434 — 에이전트 driver: 주입 없이 조립
tracer=build_active_runtime_tracer(app_factory)      # ← trace_exporter 미전달
#   → build_trace_exporter() 가 env 를 **다시** 읽어 별도 provider/BatchSpanProcessor 생성
```

**결과 두 가지.**
1. `create_app(trace_exporter=…)`로 주입한 exporter가 **에이전트 경로에는 적용되지 않는다.**
   테스트에서 in-memory exporter를 주입해도 에이전트 span은 그리로 가지 않는다
   (= 이 경로는 exporter 관점에서 **무검증 구간**이다).
2. SIGTERM drain(`main.py:186-192`)은 `app.state.trace_exporter` **하나만** flush한다.
   에이전트가 만든 두 번째 provider의 버퍼는 비워지지 않는다 →
   scale-to-zero에서 **에이전트 span이 유실**될 수 있다. drain을 넣은 이유가 정확히 그것이었다.

`[[hard-fail-default-needs-a-supplier]]` — 옵션 인자를 안 넘기면 "미설정"이 아니라 **동작**이 된다.

**필요한 구현.** `_build_default_agent_driver`가 exporter/tracer를 **주입받아** 전달하도록
시그니처를 넓히고, 조립 지점 한 곳에서만 만든다. 짝이 깨지지 않도록 센서를 함께 둔다.

---

### G7 🟢 readiness `trace_sink`가 주소 존재만 본다

```python
# composition.py:1907-1913
def _trace_sink_configured() -> bool:
    return bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))
```

주소가 오타여도, 키가 없어도, 401이어도 **ready**로 읽힌다.
`PLAN_34:581`이 이미 이 사실을 등재해 두었으므로 신규 발견은 아니다. G3와 함께 닫는 것이 자연스럽다
(실패 카운터가 생기면 "설정됨"이 아니라 "도달함"으로 판정 가능).

---

### G8 🟢 `eval.sample` — 어휘에만 있고 발화처 없음

`REQUIRED_SPAN_NAMES`(`observability.py:29`)에 있으나, 어떤 `ACTIVE_TRACE_BASELINE` 경로에도
없고 발화하는 코드도 없다. 사용하지 않을 거면 어휘에서 내리고, 쓸 거면 baseline에 편입한다.
(어휘에만 남은 이름은 다음 사람이 "어딘가 있겠지"로 읽는다.)

---

### G9 ℹ️ 애플리케이션 **로그**는 Langfuse로 가지 않는다

"logger"를 로그 수집까지 포함해 물었다면: 그 층은 **존재하지 않는다.**

- `_log = logging.getLogger(...)`가 30여 곳에 있으나, `basicConfig`/`dictConfig` 등
  **로깅 설정이 레포 전체에 없다.** 기본 root 레벨(WARNING)에 의존한다 →
  `_log.info`는 사실상 버려진다(운영에서는 uvicorn 설정에 좌우).
- OTLP **logs** exporter는 배선돼 있지 않다. Langfuse OTLP 엔드포인트는 **span**을 받는다.
- 즉 Langfuse는 "트레이스 뷰어"이고, 애플리케이션 로그는 별도 경로(Cloud Logging)로 간다.
  두 축을 잇는 trace 상관관계(로그에 trace_id 심기)도 없다.

이것을 갭으로 볼지 설계로 볼지는 제품 결정이다. 다만 **"Langfuse 기반 logger"라는 표현이
현재 코드에서 뜻하는 것은 "trajectory span exporter"이며, 로그 수집이 아니다** —
이 구분을 문서에 명시해 두는 편이 좋다.

---

## 4. 구현 순서 (종속성이 실제로 있다)

```
G6 (exporter 단일화)  ─┐
                       ├─→ G1 (span 발화 확대) ─→ G4 (validate_terminal 호출)
G2 (traceparent 공급) ─┘                        └─→ G5 (LLM 의미 속성·비용)
G3 (실패 가시화) ── 독립, 가장 먼저 해도 된다 ──→ G7 (readiness 강화)
G8 ── 정리 작업, 아무 때나
```

| 순서 | 작업 | 왜 이 순서인가 |
|---|---|---|
| 1 | **G3** 실패 가시화 | 독립적이고 작다. **이후 모든 작업의 검증 수단**이 된다 — 지금은 고쳐도 도착 여부를 알 수 없다 |
| 2 | **G6** exporter 단일화 | G1/G2를 테스트하려면 주입 가능한 exporter가 에이전트 경로에 닿아야 한다 |
| 3 | **G2** traceparent 공급 | G1보다 **먼저**. 나중에 하면 span만 늘고 전부 흩어져 도착해 진단이 더 어려워진다 |
| 4 | **G1** span 발화 확대 | 가장 큰 작업. 게이트웨이 seam 2곳 + 드라이버 결과 분기 |
| 5 | **G4** validate_terminal 호출 | 🔒 G1 **이후**. 먼저 붙이면 false green을 코드로 고정한다 |
| 6 | **G5** LLM 의미 속성 | 비용/토큰 관측이 목적이면 필수. ⚠️ 본문 노출은 별도 결정 |
| 7 | **G7 · G8** | 정리 |

---

## 5. RED 테스트 제안 (레포 TDD 규약 — 구현 전에 먼저 쓴다)

`HARNESS_PROTOCOL.md §2` 에 따라 각 갭은 **실패하는 테스트부터** 시작한다.

| 갭 | 제안 테스트 | 고정할 사실 |
|---|---|---|
| G1 | `test/unit/agents/test_tick_driver_tracing.py` 확장 | 모델을 호출한 run이 `model.turn`을 내고 **`cost_ref`가 붙어 있다** |
| G1 | `test/unit/model/test_gateway_tracing.py` (신규) | 게이트웨이 경계가 privacy→redaction→model.turn→sanitize 순서를 낸다 |
| G2 | `test/integration/test_otel_exporter.py` 확장 | 한 run의 span들이 **같은 OTel trace_id**를 갖고 root가 하나다 |
| G3 | `test/unit/observability/test_runtime_trace_publisher.py` 확장 | 싱크가 죽으면 `caplog`에 사유가 남는다(트랜잭션은 살아 있다) |
| G4 | `test/e2e/…` 종결 경로 | 모델·도구를 쓴 run이 `no_action`으로 판정되지 **않는다** |
| G6 | `test/unit/test_composition.py` 확장 | 주입한 exporter가 **에이전트 경로 span**을 받는다 |
| G6 | 짝 센서(AST) | `build_active_runtime_tracer` 호출 지점이 `trace_exporter`를 반드시 넘긴다 |

⚠️ **센서 자기점검**: G4 테스트는 "3개만 내도 통과"하는 현재 동작에서 **반드시 실패**해야 한다.
실패하지 않으면 그 테스트가 틀린 것이다.

---

## 6. 검증 방법 (구현 후)

로컬 Langfuse 스택이 이미 준비돼 있다 — `deploy/local/langfuse/compose.yaml`.

```bash
uv run pytest test/unit/observability test/integration/test_otel_exporter.py test/unit/agents -q
```

관통 확인(로컬 Langfuse 기동 후, `.env`에 `OTEL_EXPORTER_OTLP_ENDPOINT` + `LANGFUSE_*` 주입):

1. `/tick` 1회 실행 → Langfuse UI에서 **trace 1건**에 span N개가 계층으로 보이는가
   (지금은 span 1개짜리 trace가 N건으로 보인다 — 이것이 G2의 육안 증상이다).
2. 그 trace에 `model.turn`이 있고 모델명·토큰·비용이 붙는가 (G1+G5).
3. 잘못된 키로 바꿔 재실행 → **로그에 실패가 남는가** (G3). 지금은 아무 일도 일어나지 않는다.

⚠️ `pytest` 전체 green은 이 갭들을 하나도 반증하지 못한다 —
**현재 테스트가 검사하지 않는 것들**이기 때문이다. 위 관통 확인이 유일한 실증이다.

---

## 7. 이 감사가 답하지 않은 것

- **운영 Langfuse 인스턴스 배포 자체**는 `PLAN_34` 소유다. 이 보고서는 **코드 배선**만 본다.
- Langfuse 공식 속성 이름(G5)은 **live 확인 전**이라 지정하지 않았다.
- 평가 어댑터(`LangfuseEvalRunner`·`LangfuseExperimentClient`)의 미배선은
  `test_langfuse_boundary.py:132-157`에 **등재된 공백**이며 결함이 아니다 — 범위에서 제외했다.
