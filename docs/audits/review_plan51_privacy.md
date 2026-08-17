# PLAN_51 보안·프라이버시 검토 (security-reviewer)

**검토 대상**: `docs/plans/PLAN_51_langfuse_observability_completion.md`
**검토일**: 2026-08-17
**Risk Level: 🔴 HIGH** — 계획대로 구현하면 나가는 정보가 넓어진다

**검토 범위**: `docs/plans/PLAN_51_langfuse_observability_completion.md` + `src/domain/services/observability.py` · `src/infrastructure/observability/{runtime_trace,otel_exporter}.py` · `src/infrastructure/model/gateway.py` · `src/infrastructure/kernel/policy_hook.py` · `src/infrastructure/composition.py` · `src/infrastructure/persistence/migrations/0030_*.sql` · `deploy/` · 관련 센서 테스트 전수

| | |
|---|---|
| Critical | 2 (F-1, F-2) |
| High | 6 (F-3, F-4, M-1, M-2, M-3, M-4) |
| Medium | 9 (C-1~C-5, M-1b, M-5, M-6, M-8, M-9) |

**핵심 질문에 대한 답: 예, 넓어진다 — 그런데 필드가 늘어서가 아니다.**

---

## 1. 🚨 즉시 대응 필요 (계획대로 하면 정보가 넓어짐)

### F-1 [CRITICAL] `_safe_ref`가 압축 JSON을 그대로 통과시킨다 — Phase 5의 "shadow 순서를 실경로로 옮긴다"가 모델 원문을 Langfuse로 내보낸다

**카테고리**: A02 Cryptographic Failures / A09 Logging Failures (민감정보 외부 싱크 유출)
**위치**: `src/infrastructure/observability/runtime_trace.py:258-263`
**Exploitability**: 원격·비인증 불필요 — **모델 출력 형태만으로 자동 발생**
**Blast radius**: 점주·직원·고객 PII가 관측 싱크에 span 속성으로 영구 적재. D-2("본문 비노출")가 우회로로 무력화

```python
# runtime_trace.py:258-263 — 현재
def _safe_ref(value: str | None) -> str | None:
    if value is None:
        return None
    if ":" in value and not any(char.isspace() for char in value):
        return value          # ← 무변환 통과
    return "sha256:" + sha256(value.encode()).hexdigest()
```

**실측 (로컬 인터프리터로 직접 확인)**:

```
_safe_ref('{"name":"홍길동","phone":"01012345678"}')
  -> '{"name":"홍길동","phone":"01012345678"}'      # 그대로
_safe_ref('hong@example.com:010-1234-5678')
  -> 'hong@example.com:010-1234-5678'               # 그대로
_safe_ref('고객 홍길동 연락처: 010-1234-5678')
  -> 'sha256:0ceea00ca23be0adb405640901c3e7b9e1e027ac1435232525bcbf099bfdbe1e'   # 공백 있어 해싱
_safe_ref('plain output without colon')
  -> 'sha256:d0ad7a42a46191818d23661210ac88995f2a9c49da5e340a36b00ad682bb3c47'
```

압축 JSON은 `:`를 포함하고 공백이 없다. 그리고 이 레포는 **정본 직렬화가 `separators=(",", ":")`** 다 (`runtime_trace.py:248`의 `_canonical`, `gateway.py:520`) — 즉 "공백 없는 JSON"은 이 시스템의 기본 형태다.

**연결 사슬 4단계 (전부 확인함)**:

1. `storeos.payload_ref`는 **무조건** 나간다 — `data_class`·`trace_policy` 무관.
   `src/domain/services/observability.py:168-169`. 기존 보안 테스트가 이를 못박고 있다:
   `test/security/test_trace_redaction.py:82` → `data_class="restricted"`에서도
   `attributes["storeos.payload_ref"] == "payload-1"`.
   즉 `payload_ref`는 시스템에서 **가장 넓은 무조건 export 채널**이다.
2. `ModelResult.output_ref`는 `output_schema_ref`가 `None`이면 **모델 원문 텍스트**다.
   `src/infrastructure/model/gateway.py:918-919` (`durable_output_ref = output_ref`)
   vs `:963` (스키마 있을 때만 `sha256:` 해싱).
3. **production에 그 경로가 실재한다**: `src/application/mon03_dossier.py:162` → `output_schema_ref=None`.
4. PLAN_51 §8은 이렇게 지시한다 — *"발화 순서의 정답이 레포에 이미 있다 — `shadow_runtime.py:155-215`.
   … 그 순서를 실경로로 옮기는 일이다."* 그 코드는
   `src/infrastructure/evaluation/shadow_runtime.py:175-188`에서 **`payload_ref=output_ref`를 그대로 넘긴다**:

```python
# shadow_runtime.py:175-188 — 플랜이 "정답"이라고 지목한 코드
self._tracer.record(
    ctx, "model.turn", f"shadow:model:{...request_id}",
    payload_ref=output_ref,        # ← ModelResult.output_ref = 스키마 없으면 원문
    payload_ref_acl=acl, cost_ref=cost_ref,
)
```

**🚨 그리고 T5.9는 이것을 잡지 못한다.** T5.9의 성공 조건이 문자 그대로
*"`payload_ref`가 **ref 형태**(`_safe_ref` 규약: `:` 포함, 공백 없음)"* 인데,
누출본이 **정확히 그 조건을 만족**한다. `[[existence-check-is-not-correctness]]` 그 자체다 —
센서가 자기가 못 보는 것을 근거로 통과시킨다.

**코드로 막는 법** (거부목록이 아니라 화이트리스트로 뒤집는다):

```python
# runtime_trace.py — 제안
_REF_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/=-]{1,128}$")
_ALLOWED_REF_SCHEMES = frozenset({
    "sha256", "payload", "outbox", "model-budget", "cost", "eval", "tenant", "audit",
})

def _safe_ref(value: str | None) -> str | None:
    """ref가 아닌 것은 **전부** 해싱한다. '해석 못 하니 통과'는 우회로다."""
    if value is None:
        return None
    if _REF_PATTERN.fullmatch(value) and value.split(":", 1)[0] in _ALLOWED_REF_SCHEMES:
        return value
    return "sha256:" + sha256(value.encode()).hexdigest()
```

DB CHECK도 같이 좁힌다 — 지금은 `payload_ref LIKE '%:%' AND payload_ref !~ '[[:space:]]'`
(`0030_runtime_trajectory_eval_canary.sql:68`)로 파이썬과 **같은 느슨한 규칙**이라 이중화가 되지 않는다.

**T5.9 대체 문구 (필수)**:

```
- [ ] T5.9 🚨 payload_ref가 원문을 실어 보내지 않는다 (SC-8)
  시나리오 A: raw_payload에 PII를 넣고 호출 → 발화 봉투의 payload_ref가
    `_REF_PATTERN` + 허용 스킴을 만족한다 (단순히 ":" 포함이 아니다)
  시나리오 B: 🚨 모델 provider가 `{"name":"홍길동","phone":"01012345678"}` 를 반환
    (output_schema_ref=None) → payload_ref가 `sha256:` 로 시작한다
  시나리오 C: 발화된 전 속성 값에 대해 PII 정규식(_SENSITIVE_VALUE_PATTERNS) 스캔 0건
  시나리오 D: 속성 값 중 `{`·`}`·`"`·`@`·비-ASCII 를 포함한 것이 0건
```

---

### F-2 [CRITICAL] `_record_event`는 정제본이 아니라 **원문**을 손에 쥔 지점이다 — 발화 choke point로 쓰면 안 된다

**카테고리**: A04 Insecure Design (경계 안쪽에 원문을 두는 seam 설계)
**위치**: `src/infrastructure/model/gateway.py:987-1039` (T5.13이 지목한 지점)
**Exploitability**: 구현 방식이 곧 취약점 — 가장 자연스러운 구현이 곧 유출
**Blast radius**: 모델 입력 원문 + `actor_id` 전량

`_record_event`가 받는 인자는 `request` **하나**다:

```python
# gateway.py:987-1005
def _record_event(self, event, request: ModelRequest, *, decision, reason=None, usage=None, ...):
    entry = {
        "event": event,
        "request": request.request_id,
        "tenant_id": request.identity.tenant_id,
        "actor_id": request.identity.actor_id,      # 🚨 사람 식별자가 이미 여기 있다
        "run_id": request.identity.run_id,
        ...
    }
```

`request.raw_payload`는 **redaction 이전 원문**이다. 정제본은 `_run`의 **지역변수**
(`gateway.py:780-784`)이고 `_record_event`에 **전달되지 않는다.**

> 즉 플랜이 "단일 choke point"라고 고른 지점은 **정제본에 접근할 수 없고 원문에만 접근할 수 있는**
> 지점이다. 원하는 것과 정확히 반대다.

**그리고 `entry`를 그대로 trace sink에 넘기는 것이 가장 짧은 구현이다.** 그러면 SC-8이 즉시 깨진다.
`_redact_mapping`이 구제해 주지도 않는다 — `_SENSITIVE_KEY_PARTS`(`observability.py:86-98`)에
`actor`도 `actor_id`도 **없다**:

```python
_SENSITIVE_KEY_PARTS = ("address","api_key","credential","email","oauth",
                        "password","phone","secret","signed_url","ssn","token")
# actor_id 는 이 목록에 없다 → payload 로 넘어가면 마스킹되지 않는다
```

**같은 문제가 `ToolPolicyGateway`(T5.15)에 더 크게 있다** — `_emit` payload는
`actor_id` **와** `actor_role`을 **둘 다** 담는다:

```python
# src/infrastructure/kernel/policy_hook.py:731-740
payload = MappingProxyType({
    "event": event, "tenant_id": identity.tenant_id, "store_id": identity.store_id or "",
    "actor_id": identity.actor_id,        # 🚨
    "actor_role": identity.actor_role,    # 🚨
    ...
})
```

추가로 `PolicyBoundExecutor.execute`가 핸들러 예외 메시지를 그대로 담는다:
`error=f"{type(exc).__name__}: {exc}"[:500]` (`policy_hook.py:783`). 핸들러가 DB를 만지면
**psycopg 예외 메시지에 컬럼 값이 실린다** — M-6에서 실측으로 증명한다.

**코드로 막는 법** — trace 발화 함수가 `request`·`entry`를 **볼 수 없게** 한다:

```python
# src/infrastructure/model/gateway_tracing.py (T5.18이 만들 파일) — 제안
@dataclass(frozen=True)
class ModelSpanFacts:
    """트레이스가 볼 수 있는 전부. request·raw_payload·entry 는 여기 없다."""
    identity: RuntimeIdentity
    event_name: str          # REQUIRED_SPAN_NAMES 중 하나
    logical_key: str
    cost_ref: str | None     # None 이면 model.turn 미발화

def emit_model_span(sink: RuntimeTraceSink, facts: ModelSpanFacts) -> None: ...
```

그리고 AST 센서로 고정한다 (T5.10과 같은 파일):

```python
# test/harness/test_observability_wiring.py — 추가 제안
_FORBIDDEN_IN_TRACING_MODULE = ("raw_payload", "request.raw_payload", "entry", "audit")

def test_gateway_tracing_never_touches_the_raw_payload() -> None:
    """🔒 트레이스 코드가 원문을 참조할 자리 자체를 만들지 않는다.
    _record_event 는 정제본이 아니라 원문에 접근 가능한 지점이다(F-2)."""
    tree = ast.parse(_read("src/infrastructure/model/gateway_tracing.py"))
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not (names & set(_FORBIDDEN_IN_TRACING_MODULE))
    assert len(names) >= 5, "열거가 공허하다 — 파일이 비었거나 경로가 틀렸다"
```

---

### F-3 [HIGH] self-host 강제가 **코드에 없다** — env 한 줄이면 hosted Langfuse(국외)로 인증까지 붙어서 간다

**카테고리**: A05 Security Misconfiguration / A10 SSRF (검증 없는 outbound 목적지)
**위치**: `src/infrastructure/composition.py:3585-3602`, `:3609-3641`
**Exploitability**: 로컬(env 오설정·오타·복붙) — CI 시크릿 유출 시 원격
**Blast radius**: 전 tenant의 전 span이 외부 사업자로. AGENTS.md §5가 막으려던 국외이전 표면이 그대로 열림

```python
# composition.py:3585-3599 — scheme 검증 0, 호스트 allowlist 0
endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
if not endpoint:
    return OtelTraceExporter(tracer=None)
...
exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers) if headers else ...
```

```python
# composition.py:3605-3628
_LANGFUSE_OTLP_PATH = "/api/public/otel"
...
if _LANGFUSE_OTLP_PATH not in endpoint:
    return None
public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")   # → Basic 인증 파생
```

**hosted Langfuse 통과 경로**: `https://cloud.langfuse.com/api/public/otel` 도
`_LANGFUSE_OTLP_PATH not in endpoint` 검사를 **통과한다**(substring 매칭이다). 즉
**hosted Langfuse로 Basic 인증까지 붙어 정상 전송된다.** `http://` 도 막지 않으므로
평문 전송도 가능하다. self-host 인스턴스인지 확인하는 코드가 **0줄**이다.

AGENTS.md §5는 self-host를 고른 이유를 *"싱크가 둘이면 국외이전 표면이 두 배"*라고 명시한다.
그 결정을 **지키는 코드가 없다.** PLAN_51은 이 파이프에 훨씬 많은 데이터를 붓는 계획이므로,
게이트를 넣을 시점은 지금이다.

**패턴이 레포에 이미 있다** — outbox는 같은 검증을 갖고 있다 (`composition.py:1916-1932`):

```python
# _outbox_dispatcher_configured — 이 형태를 트레이스 싱크에 복사한다
parsed = urlsplit(endpoint)
if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query:
    return False
```

**코드로 막는 법**:

```python
# composition.py — 제안
_TRACE_SINK_ALLOWED_HOSTS_ENV = "TRACE_SINK_ALLOWED_HOSTS"

def _validated_otlp_endpoint(endpoint: str) -> str:
    """🔒 self-host 결정을 env 신뢰가 아니라 코드로 지킨다 (AGENTS.md §5).
    hosted Langfuse(cloud.langfuse.com)로 보내는 것은 국외이전 결정이지
    관측 설정이 아니다 — 여기서 사고로 일어나면 안 된다."""
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" and not _is_loopback(parsed.hostname):
        raise RuntimeError("trace sink endpoint must be https (loopback 예외만)")
    if parsed.username or parsed.password or parsed.query:
        raise RuntimeError("trace sink endpoint must not carry credentials or query")
    allowed = {h.strip() for h in os.environ.get(_TRACE_SINK_ALLOWED_HOSTS_ENV, "").split(",") if h.strip()}
    if is_prod() and parsed.hostname not in allowed:
        raise RuntimeError(f"trace sink host {parsed.hostname} is not in {_TRACE_SINK_ALLOWED_HOSTS_ENV}")
    return endpoint
```

추가로 harness 센서: `"cloud.langfuse.com"` / `"us.cloud.langfuse.com"` /
`"eu.cloud.langfuse.com"` 문자열이 `src/`·`deploy/`·`.github/`에 **0건**임을 상시 고정.

---

### F-4 [HIGH] tenant 국외이전 옵트아웃 게이트에 **공급자가 0건**이다 (플랜이 등재조차 안 함)

**카테고리**: A01 Broken Access Control (동의 기반 통제 미집행)
**위치**: `src/infrastructure/observability/runtime_trace.py:974-980`
**Exploitability**: 해당 없음 — **집행이 아예 없다**
**Blast radius**: 국외이전을 거부한 tenant의 데이터도 나간다. 개인정보보호법 대응(W0.4)과 직접 충돌

`tenant_trace_enabled`는 domain → publisher → exporter 3층을 관통한다:

```
observability.py:341   tenant_trace_enabled: bool = True
observability.py:350   external_export = tenant_trace_enabled and payload_mode != "off"
runtime_trace.py:729   tenant_trace_enabled: bool = True
runtime_trace.py:747   tenant_trace_enabled: bool = True
otel_exporter.py:47    tenant_trace_enabled: bool = True
```

그런데 **어디서도 실제 tenant 상태로 계산되지 않는다.** 전수 확인 결과 기본값이 아닌 값을
넘기는 production 호출자는 **0건**이다(내부 릴레이만 서로 넘긴다).
`_record_snapshot`은 아예 인자를 넘기지 않는다:

```python
# runtime_trace.py:974-980 — 옵트아웃 인자가 없다 → 항상 True
return self._publisher.publish_next(
    envelope, identity, policy, baseline_ref=baseline_ref, payload=None,
)
```

`[[hard-fail-default-needs-a-supplier]]` — 옵션 인자를 안 넘기면 "미설정"이 아니라 **동작**이 된다.
Phase 5는 발화 지점을 3개에서 12개 이상으로 늘린다. 공급자 없는 게이트에 트래픽을 12배 붓는 것이다.

---

## 2. 조건부 위험 (구현 방식에 따라 갈림)

각 항목: 안전한 구현 / 위험한 구현 / 코드로 막는 방법.

### C-1 Phase 7 T7.6 선택지 A — 봉투에 사용량 필드 추가

**🔑 봉투는 durable store에도 간다.** `agent_trajectory_events`는 `trajectory_append_only`
트리거로 UPDATE·DELETE가 **거부**된다 (`0030_runtime_trajectory_eval_canary.sql:101-103`).
봉투에 넣은 것은 **영구**다. 플랜은 T7.6에서 "계약 변경, 단일 PR 동기화"만 말하고
이 영구성을 언급하지 않는다.

| | |
|---|---|
| **안전한 구현** | 평평한 스칼라 4개 — `input_tokens: int \| None`, `output_tokens: int \| None`, `latency_ms: int \| None`, `estimated_cost_krw: int \| None`. 전부 정수. DB 컬럼 추가 여부를 **명시적으로 결정**하고 근거를 §17에 남긴다 |
| **위험한 구현** | `usage: Mapping[str, Any] \| None` 하나. provider가 돌려주는 임의 키가 통째로 들어간다 — DeepSeek은 `prompt_cache_hit_tokens`를 주고, provider에 따라 `prompt` 에코가 실리는 경우도 있다. 한 번 들어가면 append-only라 **못 지운다** |
| **코드로 막는 법** | `test/unit/domain/test_runtime_contracts.py`에 `ObservabilityEnvelope`의 **전 필드 이름 집합**을 고정하는 sentinel 추가. **지금 그 sentinel이 없어서 필드 추가가 무성비용이다** |

```python
# test/unit/domain/test_runtime_contracts.py — 추가 제안 (마커 없음, 상시 GREEN)
def test_observability_envelope_field_set_is_frozen() -> None:
    """🔒 봉투는 append-only 표에 그대로 앉는다 — 필드 추가는 되돌릴 수 없다.
    새 필드를 넣으려면 이 목록을 고치면서 프라이버시 영향을 함께 판단하게 만든다."""
    assert {f.name for f in fields(ObservabilityEnvelope)} == { ...현재 30개... }
```

그리고 **T7.3의 허용목록은 키 이름만 본다 — 값 형식 검사가 없다.** 허용목록에 타입/정규식을 함께 건다:

```python
_ALLOWED_TRACE_ATTRS: dict[str, re.Pattern[str]] = {
    "langfuse.session.id": re.compile(r"^[A-Za-z0-9:_-]{1,128}$"),
    "storeos.payload_ref": _REF_PATTERN,          # F-1 과 같은 패턴
    "storeos.input_tokens": re.compile(r"^\d{1,9}$"),
    ...
}
def test_every_exported_attribute_matches_its_allowed_shape() -> None:
    attrs = to_langfuse_otlp_attributes(_envelope())
    assert set(attrs) <= set(_ALLOWED_TRACE_ATTRS), f"미등재 속성: {set(attrs) - set(_ALLOWED_TRACE_ATTRS)}"
    assert len(attrs) >= 19, "열거 하한 — 투영이 비어도 통과하는 공허한 센서 방지"
    for key, value in attrs.items():
        assert _ALLOWED_TRACE_ATTRS[key].fullmatch(value), f"{key} 값 형식 위반"
```

### C-2 `prompt_ref`·`output_ref`류 ref가 간접 식별자가 되는 문제

`payload_ref_acl`은 `"tenant:read"` 또는 `f"tenant:{tenant_id}"`로 나간다
(`observability.py:170-171`, `runtime_trace.py:970`) — `storeos.tenant_id`와 중복이라
신규 정보는 아니다.

| | |
|---|---|
| **안전한 구현** | ref = `sha256:<hex>` 또는 `<scheme>:<uuid4>`. 순번·의미 있는 내부 id 금지 |
| **위험한 구현** | 현재 형태 — `f"outbox:{job['id']}"`(`runtime_trace.py:989`), `f"shadow:model:{request_id}"`, `f"model-budget:{request_id}"`. Langfuse **읽기 권한만** 있으면 내부 job/case/request id를 수집하고 그것으로 다른 API를 열거할 수 있다 |
| **코드로 막는 법** | F-1의 화이트리스트에 `uuid` 형식 요구 추가. 이미 `run_id`·`tenant_id`가 나가므로 신규 식별자를 더하지 않는 것이 최소 기준 |

### C-3 Phase 3 traceparent 파생

**원 식별자 역산 가능성**: sha256은 일방향이지만 **입력에 엔트로피가 없다.**

```python
# src/infrastructure/runtime/run_factory.py:125, 346
run_id   = str(uuid5(NAMESPACE_URL, f"store-os:run:{tenant_id}:{idempotency_key}"))
trace_id = f"trace:{run_id}"
```

`uuid5`는 **난수가 아니라 공개 namespace의 SHA-1**이다. 비밀이 0건이다. 그리고 `tenant_id`는
이미 `storeos.tenant_id`로 나간다. 남은 미지는 `idempotency_key` 하나이고, 그것도 구조화돼 있다 —
예: `f"f03:schedule-confirm:{preparation_id}"` (`src/infrastructure/runtime/schedule_approval.py:245`).

→ **T3.6의 `sha256(identity.trace_id)[:32]`는 역산 방지가 아니라 형식 변환이다.**
플랜은 이를 보안 속성으로 오해할 여지가 있다.

**tenant 충돌/식별**: 충돌은 문제 없다(128비트). tenant를 식별하게 되는가? — `tenant_id`가
파생 입력에 들어 있고 `storeos.tenant_id`도 함께 나가므로 **이미 식별된다.**
trace_id 파생이 상황을 악화시키지는 않는다.

**span_id 결정론 — 위협 모델이 있는가**: 있다.
Langfuse **ingest 키는 프로젝트 단위**다. 그 키를 가진 누구나(다른 서비스, 유출된 CI 시크릿,
개발자 로컬)가 임의 `traceparent`로 span을 POST할 수 있다. id가 결정론적이면
**무작위 trace가 아니라 "그 tenant의 그 run"에 위조 span을 붙일 수 있다.**
관측 기록 위조(A08 Integrity / A09 Logging).

완화 요인: `validate_terminal`·canary·eval은 **DB의 `agent_trajectory_events`를 읽는다**
(`runtime_trace.py:659-698`, `src/infrastructure/runtime/canary.py:280-290`) — Langfuse를 읽지 않는다.
그래서 위조가 판정을 오염시키지는 않는다. 오염되는 것은 **사람이 보는 화면**이고,
사고 조사 때 그 화면을 근거로 쓰면 문제가 된다.

| | |
|---|---|
| **안전한 구현** | `hmac_sha256(TRACE_ID_SALT, identity.trace_id)[:32]`. 결정론(A-2 요구) 유지 + 추측 불가. salt는 Secret Manager, **환경 수명** 고정(배포마다 바뀌면 trace가 갈라진다 — R-3) |
| **위험한 구현** | 계획대로의 bare `sha256`. 비밀 없는 해시를 보안 경계로 오독하게 만든다 |
| **코드로 막는 법** | 파생 함수를 순수 함수로 분리(T3.10 그대로) + salt 미설정 시 **prod에서 조립 실패**. §17에 *"이 해시는 기밀성 장치가 아니다"* 명시 |

T3.4(all-zero 방지)와 T3.5(형식 깨진 traceparent가 조용히 root로 안 떨어지게)는 **둘 다 옳다**.
특히 T3.5는 `TraceContextTextMapPropagator().extract()`가 잘못된 carrier에 빈 context를
조용히 돌려주는 실제 동작(`otel_exporter.py:56-59`)을 정확히 겨냥한다.

### C-4 Phase 4 드라이버 span의 예외 무보호 + R-1이 로컬에서 재현되지 않는다

**플랜의 R-1 대응 #2(`try/except` 감싸기)는 Phase 5(게이트웨이)에만 걸려 있다.
Phase 4(드라이버)에는 그 요구가 없다.**

현재도 첫 발화가 `try:` **밖**이다:

```python
# composition.py:2312 — try 블록 앞
tracer.record(ctx, "agent.run", f"agent:run:{claimed.run_id}:start")
checkpointer = checkpointer_for(scope.tenant_id)
try:
    ...
```

`record` → `publish_next` → `append_next`는 **실 DB 쓰기**다(`SELECT … FOR UPDATE` 포함).
psycopg 예외가 tick을 죽인다. Phase 4가 여기에 span 4종을 더 붙이면 실패 표면이 4배가 된다.

**R-1은 플랜이 쓴 것보다 한 층 깊다** — DB CHECK로도 이중화돼 있다:

```sql
-- 0030_runtime_trajectory_eval_canary.sql:75
CHECK (event_name <> 'model.turn' OR cost_ref IS NOT NULL)
```

파이썬 `_validate_envelope:296`을 지워도 INSERT가 실패하고, `append_next`의 트랜잭션이 통째로 롤백된다.

**🚨 그리고 R-1은 로컬에서 절대 재현되지 않는다**:

```python
# runtime_trace.py:884 — 비-prod 에서는 항상 ref 를 준다
if cur.fetchone() is not None or not is_prod():
    return f"model-budget:{request_id}"
return None
```

T5.7의 시나리오(`cost_ref is None`)는 `is_prod()`를 강제로 True로 만들지 않으면
**단위 테스트에서도, §14.2 관통 스모크에서도 한 번도 발생하지 않는다.**
플랜이 "유일한 실증"이라고 선언한 스모크가 정확히 이 최악 위험을 못 본다.
`[[red-gate-hides-defects]]`의 뒤집힌 형태다.

| | |
|---|---|
| **안전한 구현** | 발화를 전부 `_try_record()` 헬퍼로 통과시키고, 그 헬퍼가 `Exception`을 잡아 Phase 1 로깅으로 넘긴다. T5.7 테스트는 `is_prod`를 **명시 패치**하고, 패치 사실을 테스트 이름에 넣는다 |
| **위험한 구현** | 게이트웨이만 감싸고 드라이버는 맨몸. T5.7을 `is_prod` 패치 없이 작성 → 항상 GREEN인 공허한 테스트 |
| **코드로 막는 법** | AST 센서: `composition.py`·`gateway_tracing.py`·`policy_hook.py`에서 `record(`/`record_run(` 호출이 **모두** `try` 블록 안(또는 `_try_record` 경유)에 있음을 검사 + 열거 하한 |

### C-5 `_fan_out`이 sink에 정제본이 아니라 **원문**을 넘긴다

```python
# runtime_trace.py:770-790
try:
    projection = prepare_trace_export(envelope, payload, tenant_trace_enabled=...)
except (TypeError, ValueError) as exc: ...
if not projection["external_export"]:
    return result
try:
    if not self._otel.export(
        envelope,          # ← 원본 봉투 (actor_id 포함)
        payload,           # ← 원본 payload
        span_name=envelope.event_name, ...
```

`projection`에서 **`external_export`만 쓰고** `attributes`·`payload`(정제본)는 **버린다.**

지금은 무해하다 — `OtelTraceExporter.export`가 스스로 `prepare_trace_export`를 **다시** 부른다
(`otel_exporter.py:50-52`). 즉 **경계는 exporter가 기억해 준 덕에** 성립한다.
규약이 아니라 우연에 가깝다.

위험: 플랜 T1.10이 *"Phase 5에서 sink가 늘 수 있다"*며 `_fan_out`을 헬퍼로 쪼갠다. 그리고
클래스 docstring이 fan-out 복원을 **명시적으로 초대**한다(`runtime_trace.py:704-707`:
*"다시 둘이 되면 이 클래스가 fan-out을 되살릴 자리다"*). 새 sink 작성자가
`prepare_trace_export`를 스스로 다시 불러야 한다는 것을 알 방법이 코드에 없다.

| | |
|---|---|
| **안전한 구현** | `_fan_out`이 `projection`을 sink에 넘긴다. sink 인터페이스는 `(attributes: Mapping[str,str], payload: Mapping \| None, span_name: str)` 만 받고 **`ObservabilityEnvelope`를 보지 않는다** → 정제를 잊는 것이 구조적으로 불가능 |
| **위험한 구현** | 현 형태 유지 + sink 추가. 각 sink가 redaction을 재구현/재호출해야 하고, 하나만 잊으면 원문이 나간다 |
| **코드로 막는 법** | `RuntimeTraceSink` Protocol(T5.11)을 정의할 때 **`envelope`을 인자로 두지 않는다.** harness 센서로 sink Protocol 시그니처에 `ObservabilityEnvelope` 타입이 없음을 고정 |

---

## 3. 계획의 프라이버시 판단 평가

### D-1 — Phase 7에서 비용 값을 관측에 실을 것인가 → **동의 (조건 2개)**

토큰 수·모델명·지연·비용은 사람 데이터가 아니다. `model_name`은 이미 나간다
(`observability.py:166-167`)므로 신규도 아니다.

조건:
1. **집계 축을 tenant로 잡지 말 것을 문서화**. run 단위 비용은 무해하지만 tenant별 누적 비용은
   그 tenant의 **영업 규모 대리지표**다. F-3(목적지 미검증)·M-3(접근제어 없음)과 결합하면
   사업 정보 노출이 된다. `build_cost_budget_evidence`가 이미 `dimension_rows`에
   `tenant_id`+`total_cost_krw`를 함께 담는다(`observability.py:256-268`) —
   그 구조를 span 속성으로 그대로 옮기지 말 것.
2. C-1의 스칼라 4개 제한을 계약으로 못박을 것.

### D-2 — 모델 input/output 본문 노출을 비범위로 → **판단은 동의, 그러나 플랜이 그 결정을 지키지 못한다**

D-2의 논리는 정확하다: `data_class="confidential"` 기본을 바꾸는 것은 관측 작업이 아니다.
§11의 자기경계 문장 — *"관측을 풍부하게 만들자는 압력이 프라이버시 경계를 넓히는 구실이
되면 안 된다"* — 은 이 플랜에서 가장 좋은 문장이다.

**그러나 "비범위로 선언하는 것"과 "코드로 막는 것"은 다르다.** F-1이 D-2를 우회로로 실현한다.
지금 그것을 막는 코드는 0줄이다. 게다가 `data_class`가 **기본 인자**라서 게이트가
호출자 성의에 달려 있다:

```python
# runtime_trace.py:828, 854 — payload 본문 게이트가 기본 인자에 달려 있다
data_class: str = "confidential",
```

`PAYLOAD_REF_ONLY_CLASSES = {"confidential","restricted"}`이므로, Phase 5가 늘리는 발화 지점 중
**한 곳이라도 `data_class="internal"`을 넘기면 payload 본문 게이트가 열린다.**
privacy 판정에서 파생되지 않는다.

**나중에 열려면 선행되어야 할 조건 — 7개 중 0개 충족**:

| # | 선행 조건 | 현재 상태 |
|---|---|---|
| ⓐ | `data_class`가 기본 인자가 아니라 **privacy 판정에서 파생** | ❌ 기본 인자 |
| ⓑ | tenant별 국외이전 동의가 `tenant_trace_enabled`에 **실제로 공급** | ❌ 공급자 0건 (F-4) |
| ⓒ | Langfuse 프로젝트 RBAC(EE) 또는 **tenant별 프로젝트 분리** | ❌ EE 미라이선스 (M-3) |
| ⓓ | retention 강제 수단 | ❌ EE 기능, 명시적 포기 (M-1) |
| ⓔ | 파기 요청 처리 경로 (DB + Langfuse 양쪽) | ❌ DB는 트리거로 삭제 차단 (M-2) |
| ⓕ | 목적지가 self-host임을 **코드가** 보증 | ❌ env 신뢰 (F-3) |
| ⓖ | `_safe_ref` 화이트리스트 | ❌ 통과형 (F-1) |

**7개 중 0개가 충족돼 있다.** 그러므로 D-2를 비범위로 두는 것은 옳고, 오히려
**그 결정을 코드로 잠그는 작업을 이 플랜에 넣어야 한다.**

### SC-8 — 나가는 필드 집합이 넓어지지 않는다 → **문구는 맞지만 측정 대상이 좁다**

SC-8은 *"`actor_id`·`actor_role`·원문 본문은 계속 나가지 않는다"*로 쓰였고, 그것을 검증하는
T7.3은 **키 이름 집합**만 본다. F-1은 **기존 키(`storeos.payload_ref`)의 값**으로 본문을
실어 보낸다 → **키 집합은 안 넓어지고 SC-8은 GREEN이 된다.**

**개정 문구 제안**:

```
- [ ] SC-8 🔒 나가는 정보가 넓어지지 않는다 — 3중으로 검사한다
      (a) 속성 **키 집합**이 허용목록 안 (기존 T7.3)
      (b) 속성 **값 형식**이 키별 정규식을 만족 (신규 — payload_ref 는 _REF_PATTERN)
      (c) 전 속성 값에 대해 PII 정규식 스캔 0건 + 비-ASCII/JSON 문자 0건 (신규)
```

### T5.9 — **반대 (현 문구로는)**

성공 조건이 `_safe_ref` 규약(`:` 포함, 공백 없음)인데 누출본이 그 조건을 만족한다.
실측으로 확인했다. 대체 문구는 F-1에 제시했다.

이것은 이 플랜에서 유일하게 **정반대 신호를 주는** 항목이다 — 통과하면 안전하다고 믿게 되는데,
통과와 안전이 무관하다.

### T7.3 — **동의하되 불충분 (3가지)**

1. **값 형식 미검사** (위와 동일).
2. **fixture 값에 결합돼 있다.** 현재 센서는 이렇다:

```python
# test/unit/observability/test_trace_schema.py:111-113
assert not [key for key, value in attrs.items() if value in {"actor-1", "owner"}], (
    "actor 신원이 트레이스 속성으로 새고 있습니다."
)
```

`_envelope()` 헬퍼가 `actor_id="actor-1"`·`actor_role="owner"` **고정 리터럴**을 쓴다(`:35-36`).
실제 `actor_id`는 UUID다. 누군가 fixture 값을 바꾸거나 실 envelope로 테스트를 옮기면
**이 검사는 실패 0건으로 조용히 무력화**된다. `[[refactor-blinds-the-sensor]]`.

→ 값 리터럴 대조 대신 **필드 자체를 열거**해서 검사한다:

```python
def test_no_person_identifying_envelope_field_reaches_the_wire() -> None:
    """🔒 fixture 리터럴이 아니라 **필드**를 근거로 검사한다.
    리터럴 대조는 fixture 를 바꾸면 조용히 무력화된다."""
    forbidden = ("actor_id", "actor_role")
    envelope = _envelope(actor_id="9f2c…-uuid", actor_role="store_mgr")
    attrs = to_langfuse_otlp_attributes(envelope)
    leaked = [
        (name, key) for name in forbidden
        for key, value in attrs.items() if value == getattr(envelope, name)
    ]
    assert leaked == [], f"사람 식별 필드가 와이어로 나갑니다: {leaked}"
    assert all(hasattr(envelope, name) for name in forbidden), "필드가 사라졌다 — 센서가 공허하다"
```

3. **하한 assert 없음.** `to_langfuse_otlp_attributes`가 빈 dict를 돌려줘도
   전 negative assertion이 통과한다.

---

## 4. 놓친 보안 고려사항

### M-1 [HIGH] retention — Langfuse는 `retention_class`를 존중하지 않고, 이 레포는 강제 수단을 **명시적으로 포기했다**

```yaml
# deploy/local/langfuse/compose.yaml:90-94
# `LANGFUSE_INIT_PROJECT_RETENTION`은 **설정하지 않는다.** 보존 정책은 EE 기능이라
# 여기 값을 넣어도 실제로 강제되는지 확인하지 못했다 — 강제되지 않는데 설정돼 있으면
# "보존이 걸려 있다"는 **거짓 안심**이 된다. 우리 통제 지점은 데이터셋 입구의
# redaction(`require_ref_only`·`FeedbackFlywheelEntry`)이다(8.0a).
```

그 판단은 당시 맞았다. **그런데 그 논거는 평가/데이터셋 경로용이다.** PLAN_51은
**OTLP 트레이스 경로**를 대량으로 연다 — 그 경로에는 "데이터셋 입구"가 없다.
즉 이 플랜은 **보존 무제한 + 강제 수단 없음 + EE 미라이선스**인 싱크에 데이터를
3종에서 12종 이상으로 늘린다. 플랜에 이 문장이 **한 줄도 없다.**

### M-1b [MEDIUM] 게다가 나가는 `retention_class` 값 자체가 지금 틀렸다 — 키가 어긋나 있다

```python
# 소비자 (runtime_trace.py:968)
retention_class=policy.trace_retention_policy.get("runtime", "trace_standard")

# 생산자 (src/infrastructure/policy/postgres_policy_provider.py:228)
trace_retention_policy={"retention_class": "trace_standard"}
```

**키가 다르다** — 소비자는 `"runtime"`을 찾고 생산자는 `"retention_class"`를 넣는다.
항상 fallback 리터럴이 나간다. 즉 `storeos.retention_class`는 정책을 반영하지 않는 **상수**다.
아무도 읽지 않으니 아무도 몰랐다 — 그리고 Phase 7이 이 속성을 "정책이 반영된 값"으로
취급하면 거짓 근거가 된다.

### M-2 [HIGH] 파기(개인정보 삭제) 요청 시 관측 데이터가 어떻게 되는가 — **양쪽 다 경로가 없다**

```sql
-- 0030_runtime_trajectory_eval_canary.sql:101-103
CREATE TRIGGER trajectory_append_only
  BEFORE UPDATE OR DELETE ON agent_trajectory_events
  FOR EACH ROW EXECUTE FUNCTION reject_append_only_mutation();
```

`graph_runs`에 `ON DELETE CASCADE` FK가 걸려 있지만(`:62`), cascade의 DELETE도
**같은 트리거에 막힌다** → run을 지울 수도 없다. 감사 무결성으로는 올바른 설계지만,
파기 의무와 정면 충돌한다.

Langfuse 쪽은 더 나쁘다 — 삭제 경로가 **설계돼 있지 않다.** 플랜 §13은
*"과거 궤적을 지우는 것이 오히려 감사 위반"*이라고만 쓰고 파기 의무를 언급하지 않는다.

이것은 F-1과 결합하면 심각해진다: **원문 PII가 지울 수 없는 두 곳에 앉는다.**

### M-3 [HIGH] tenant 격리 비대칭 — RLS는 DB에만, Langfuse에는 없고 **프로젝트 RBAC은 EE**

DB에는 RLS가 걸려 있다(`0030_runtime_trajectory_eval_canary.sql:283, 299`에
`agent_trajectory_events` 등재). 전 접근이 `GucTenantScope`를 통과한다.

Langfuse에는 없다. 전 tenant의 span이 **한 프로젝트**로 가고, `storeos.tenant_id`는
**필터일 뿐 접근제어가 아니다.** 그리고 프로젝트 RBAC는 EE 기능이고 라이선스를 쓰지 않는다
(`deploy/local/langfuse/compose.yaml:31-34`:
*"EE는 SCIM·확장 audit·retention 정책·**프로젝트 RBAC**"*).

**플랜은 이 비대칭을 인지하지 않는다** — §11 결정표에도, §12 위험표에도,
어느 Phase 게이트에도 없다.

### M-4 [HIGH] OTLP 인증 실패는 fail-open이고, **Phase 1이 그것을 잡지 못한다** — 플랜의 핵심 검증 수단이 무효

```python
# composition.py:3631-3637 — 키가 없으면 경고 1줄 남기고 그대로 전송한다
if not public_key or not secret_key:
    _log.warning("OTLP endpoint가 Langfuse인데 LANGFUSE_PUBLIC_KEY/SECRET_KEY가 없습니다 — …")
    return None      # ← 익명으로 전송. 401 은 배치 안에서 조용히 쌓인다
```

**그리고 Phase 1의 설계로는 이것을 볼 수 없다.** Phase 1은 `RuntimeTracePublisher._fan_out`에
로깅을 넣는다. 그런데 `OtelTraceExporter.export`는 span을 **BatchSpanProcessor 큐에 넣기만 하고
`True`를 돌려준다**(`otel_exporter.py:60-69`). 실제 HTTP 전송은 배경 스레드에서 나중에 일어난다 →
**전송 실패는 `_fan_out`에 도달하지 않는다.**

> 🚨 **T1.1 · SC-5 · §14.2 Phase 1 스모크("잘못된 `LANGFUSE_SECRET_KEY`로 `/tick` 1회 →
> 로그에 실패가 보인다")가 현 설계로는 성립하지 않는다.** 잘못된 키를 넣어도 `_fan_out`은
> 성공을 본다. 플랜 §0이 *"Phase 1을 가장 먼저 두는 이유"*로 세운 근거가
> 그 Phase 자체로 충족되지 않는다.

잡으려면 `SpanExporter` 층을 감싸야 한다:

```python
# src/infrastructure/observability/otel_exporter.py — 제안
class CountingSpanExporter:
    """🔒 배치 전송 실패는 호출부에 도달하지 않는다 — 여기가 유일한 관측 지점이다.
    OTLPSpanExporter.export 의 반환값(SpanExportResult)만이 401/타임아웃을 본다."""
    def __init__(self, inner: Any) -> None:
        self._inner, self.failures, self.successes = inner, 0, 0
    def export(self, spans: Any) -> Any:
        result = self._inner.export(spans)
        if getattr(result, "name", "") == "FAILURE":
            self.failures += len(spans)
        else:
            self.successes += len(spans)
        return result
```

이것은 T7.7(readiness를 "설정됨"에서 "도달함"으로)의 재료도 된다 — 즉 Phase 1과 Phase 7이
같은 카운터를 공유해야 하고, 그 카운터가 있어야 할 곳은 `_fan_out`이 아니라 exporter 층이다.
**플랜의 Phase 1 구현 위치가 틀렸다.**

### M-5 [MEDIUM] 로그가 어디로 가는가 — 로깅 설정이 **레포에 전무**하다

`logging.basicConfig`/`dictConfig` **0건**(전수 확인, 감사 G9도 *"logging 설정 전무"*로 적었다).
Cloud Run stdout → Cloud Logging `_Default` 버킷.

Cloud Run은 `asia-northeast3`(`deploy/gcp/bootstrap-production.sh:5`)이지만
**Cloud Logging 버킷 위치는 별도 설정**이고 지금 어디에도 없다.
즉 **로그가 국외 리전에 앉을 수 있다** — 그것도 데이터 목적지다.

Phase 1은 로그를 **진단의 정본**으로 세우면서 그 목적지를 묻지 않는다. Supabase를 Seoul로
고정하고(W0.6) Langfuse를 self-host로 고른 레포가, 관측의 fallback 채널은 리전 미지정으로 둔다 —
그게 비대칭이다.

### M-6 [MEDIUM] 예외 메시지에 PII가 실린다 — **실측으로 확인**

psycopg 예외 문자열에 컬럼 값이 들어간다. 로컬 PG(`postgresql://app:app@127.0.0.1:5433/storeos`)에서
직접 재현했다:

```
--- str(exc) ---
duplicate key value violates unique constraint "t_pii_pkey"
DETAIL:  Key (email)=(hong@example.com) already exists.
--- diag.message_detail ---
Key (email)=(hong@example.com) already exists.
```

`error_from_result`는 `result.get_error_message(encoding)`(= libpq `PQresultErrorMessage`,
기본 verbosity에 **DETAIL 포함**)을 예외 인자로 쓴다
(`.venv/Lib/site-packages/psycopg/errors.py:553-556`). 즉 **`str(exc)`에 컬럼 값이 들어간다.**

→ **Phase 1의 "예외 타입만 남긴다" 규약은 옳고 필요하다.** 근거를 §17에 위 실측과 함께 적어야
다음 사람이 *"타입만으로는 진단이 안 되니 메시지도 넣자"* 로 되돌리지 않는다.

다만 균형이 안 맞는다 — 옆에서 이미 traceback 전문이 나간다:
- `src/infrastructure/api/main.py:359` `_log.exception("unhandled error: %s %s", ...)`
- `src/infrastructure/model/gateway.py:1050` `_log.warning("audit sink record failed and was isolated: %s", exc)`
- `src/infrastructure/kernel/policy_hook.py:783` `error=f"{type(exc).__name__}: {exc}"[:500]` → **감사 기록에 저장**

그리고 `tracer.record`가 `try:` 밖(`composition.py:2312`)이라 trajectory 쓰기 실패가
`main.py`의 `_log.exception` 경로로 흐른다. Phase 1이 `tenant_id`·`run_id`조차 금지하면서
그 옆에서 psycopg DETAIL이 나가는 것은 앞뒤가 안 맞는다.
**Phase 1의 범위에 기존 로그 경로 점검을 넣어야 한다.**

### M-7 진단 가능성 — 식별자 없이 가능한가

**부분적으로만.** T1.6이 남기는 것(사유 · `event_name` · `capability`)으로 알 수 있는 것:
*"어느 종류의 이벤트가 얼마나 실패하는가"*. 억제 카운터(T1.7)가 있으니 비율도 안다.

알 수 없는 것: *"특정 tenant만 실패하는가"*. 이건 가상 시나리오가 아니다 —
`src/infrastructure/policy/static_policy_provider.py:106`이 `trace_policy_ref="static-tp"`를 쓰고,
그 값은 `TRACE_POLICY_PAYLOAD_MODE`에 **없다** → `prepare_trace_export`가 `ValueError`를 던진다 →
`privacy:ValueError`가 무한히 쌓이는데 **어느 정책 구성이 원인인지 알 수 없다.**

**옳은 선**: 식별자 대신 **저카디널리티 분류자**를 남긴다. 다음은 전부 **정책 어휘**이고
사람 데이터가 아니다:

```python
_log.warning(
    "trace sink failed: reasons=%s event=%s capability=%s "
    "trace_policy=%s data_class=%s retention=%s env=%s (suppressed=%d)",
    ",".join(sorted(failures)), envelope.event_name, envelope.capability,
    envelope.trace_policy_ref, envelope.data_class, envelope.retention_class,
    envelope.deployment_env, suppressed_count,
)
```

그리고 결정적 논거를 §17에 적는다: **`run_id`가 정말 필요한 순간엔 이미
`agent_trajectory_events`에 있다.** DB가 식별자 있는 사본을 append-only로 갖고 있으므로
**로그는 무식별로 충분하다.** 이 문장이 없으면 다음 사람이 "진단이 안 되니 넣자"로 되돌린다.

### M-8 [MEDIUM] 의존성 — `pip-audit` 6건, 하나는 `/tick` 실경로

```
Name                          Version  ID              Fix
cryptography                  49.0.0   PYSEC-2026-3552 50.0.0
langgraph-checkpoint-postgres 3.1.0    PYSEC-2026-3635 3.1.1   ← /tick 체크포인터 실경로
pyasn1                        0.6.3    PYSEC-2026-3456 0.6.4
pyasn1                        0.6.3    PYSEC-2026-3457 0.6.4
pyasn1                        0.6.3    PYSEC-2026-3455 0.6.4
```

`langgraph-checkpoint-postgres`는 `build_graph_checkpointer`가 쓰는 실경로다
(`composition.py:2411`). PLAN_51 범위 밖이지만 같은 PR 창에서 올릴 것 —
그리고 §14.1 게이트 명령에 `pip-audit`가 **없다**. 추가해야 한다.

### M-9 [MEDIUM] `data_class`가 기본 인자라 payload 게이트가 호출자 성의에 달려 있다

D-2 절에서 설명. `runtime_trace.py:828, 854`의 `data_class: str = "confidential"`.
Phase 5가 발화 지점을 4배로 늘리므로 노출 확률도 4배가 된다.

**막는 법**: AST 센서로 `record(`/`record_run(` 호출에서 `data_class=` **명시 전달을 금지**하고,
값은 `policy`/`privacy_decision`에서만 파생하게 한다.

---

## 5. 계획서에 추가해야 할 보안 게이트 항목

### §0.1 성공 기준 — 개정 + 신규

```
- [ ] SC-8 🔒 (개정) 나가는 정보가 넓어지지 않는다 — 3중 검사
      (a) 속성 키 집합 ⊆ 허용목록  (b) 키별 값 형식 정규식  (c) 값 PII 스캔 0건
- [ ] SC-9 🔒 (신규) 목적지가 코드로 보증된다 — https + 호스트 allowlist.
      prod 에서 미등재 호스트면 **조립 실패**. hosted Langfuse 도메인 문자열 repo 전체 0건
- [ ] SC-10 🔒 (신규) `payload_ref` 는 허용 스킴 화이트리스트만 통과한다.
      압축 JSON·이메일·전화번호가 ref 자리에 앉지 않는다
- [ ] SC-11 🔒 (신규) tenant 국외이전 옵트아웃(`tenant_trace_enabled`)에 공급자가 있다
- [ ] SC-12 (신규) 싱크 **전송** 실패(401·타임아웃)가 카운터에 잡힌다 —
      큐 적재 성공과 구분된다 (M-4: `_fan_out` 로깅으로는 안 잡힌다)
```

### Phase 0 (신규 — Phase 1보다 먼저, 2h)

> Phase 1의 목적은 "실패를 보이게 하는 것"이다. 그런데 **막을 수 있는 유출을 열어 둔 채로
> 관을 넓히면** 보이게 만든 것이 유출뿐이다. 순수 축소 작업이라 단독 머지 가능하다.

```
- [ ] P0.1 🚨 `_safe_ref` 를 화이트리스트로 뒤집는다 (F-1)
      RED: `_safe_ref('{"name":"홍길동","phone":"01012345678"}')` 가 `sha256:` 로 시작
      RED: `_safe_ref('hong@example.com:010-1234-5678')` 가 `sha256:` 로 시작
      마커: @pytest.mark.security
      기대: **FAIL** — 실측으로 현재 둘 다 무변환 통과함을 확인했다
- [ ] P0.2 DB CHECK 를 같은 규칙으로 좁힌다 (payload_ref·payload_ref_acl·cost_ref·eval_ref)
      ⚠️ 신규 마이그레이션. 기존 행 위반 여부를 먼저 SELECT 로 센다
- [ ] P0.3 🚨 OTLP endpoint 검증 (F-3) — `_outbox_dispatcher_configured` 패턴 복사
- [ ] P0.4 harness 센서: hosted Langfuse 도메인 문자열이 src/·deploy/·.github/ 에 0건
- [ ] P0.5 🚨 `tenant_trace_enabled` 공급자 배선 (F-4). 공급자가 없으면 prod 조립 실패
```

### Phase 1 게이트 — 추가

```
- [ ] 🚨 (M-4) 전송 실패 카운터가 **exporter 층**에 있다 — `_fan_out` 이 아니다.
      증거: 잘못된 `LANGFUSE_SECRET_KEY` 로 스모크 → 로그에 실패. **이 스모크가 실제로
      실패를 보여줬다는 출력**을 §17 에 붙인다. 안 보이면 구현 위치가 틀린 것이다
- [ ] 🔒 (M-6) 로그 인자에 예외 **객체**를 넘기지 않는다 — `type(exc).__name__` 만.
      근거(psycopg DETAIL 실측)를 §17 에 기록
- [ ] 🔒 (M-7) 저카디널리티 분류자만 남긴다: trace_policy_ref·data_class·retention_class·
      deployment_env·event_name·capability. 식별자(tenant_id·run_id·actor_id) 0건
- [ ] (M-5) 로그 목적지를 §17 에 적는다 — Cloud Logging 버킷 **리전**을 명시.
      미지정이면 PLAN_34 에 항목을 남긴다
- [ ] AST 센서: `src/infrastructure/observability/` 의 로깅 호출 인자에 `exc`·`str(exc)`·
      `%s % exc` 가 0건 + 열거 하한
```

### Phase 3 게이트 — 추가

```
- [ ] 🔒 (C-3) traceparent 파생이 HMAC 이다 — `sha256(identity.trace_id)` 는 **엔트로피를
      더하지 않는다**: run_id = uuid5(공개 NAMESPACE_URL, f"…:{tenant_id}:{idempotency_key}")
      이고 tenant_id 는 이미 나간다. salt 미설정 시 prod 조립 실패
- [ ] §17 에 명시: "이 파생은 기밀성 장치가 아니다" (다음 사람이 여기 기대지 않게)
- [ ] 🔒 salt 는 환경 수명 시크릿 — 배포마다 바뀌면 resume 에서 trace 가 갈라진다(R-3)
```

### Phase 4 게이트 — 추가

```
- [ ] 🚨 (C-4) 드라이버 발화도 전부 try/except — R-1 대응 #2 를 Phase 4 에도 적용.
      `composition.py:2312` 는 지금 try **밖**이다
- [ ] AST 센서: record(/record_run( 호출이 모두 try 안(또는 `_try_record` 경유) + 열거 하한
```

### Phase 5 게이트 — 추가/개정

```
- [ ] 🚨 (F-2) 트레이스 발화 함수가 `request`·`raw_payload`·`entry` 를 **인자로 받지 않는다**.
      `_record_event` 는 정제본이 아니라 **원문**에 접근 가능한 지점이다
- [ ] 🚨 AST 센서: `gateway_tracing.py` 에 raw_payload·entry·audit 식별자 0건 + 열거 하한
- [ ] 🚨 (F-2) `policy_hook.py` 의 `_emit` payload 를 trace sink 에 **재사용하지 않는다** —
      그 dict 는 actor_id **와** actor_role 을 둘 다 담는다(`:735-737`)
- [ ] 🚨 (개정) T5.9 를 F-1 의 4-시나리오 문구로 교체. 현 문구는 누출본을 통과시킨다
- [ ] 🚨 (C-4) T5.7 은 `is_prod()` 를 **명시 패치**한다 — 안 하면 `model_cost_ref`(`:884`)가
      비-prod 에서 항상 ref 를 주므로 R-1 이 재현되지 않고 테스트가 공허하게 통과한다
- [ ] 🔒 (C-5) `RuntimeTraceSink` Protocol 이 `ObservabilityEnvelope` 를 인자로 두지 않는다.
      sink 는 `(attributes, payload, span_name)` 만 받는다 → 정제를 잊는 것이 구조적으로 불가능
- [ ] 🔒 (M-9) AST 센서: record(/record_run( 호출에 `data_class=` 명시 전달 0건
```

### Phase 7 게이트 — 추가

```
- [ ] 🔒 (C-1) `ObservabilityEnvelope` 전 필드 이름 집합 sentinel 이 있다.
      봉투는 append-only 표에 앉는다 — 필드 추가는 되돌릴 수 없다
- [ ] 🔒 (C-1) 신규 필드가 평평한 스칼라 4개다. `Mapping[str, Any]` 금지
- [ ] 🔒 (T7.3 개정) 값 형식 정규식 + 열거 하한 + fixture 리터럴 비의존 형태
- [ ] (D-1) tenant 별 비용 집계 축을 span 속성으로 옮기지 않는다 —
      `build_cost_budget_evidence` 의 `dimension_rows` 형태를 그대로 쓰지 말 것
```

### §11 사람 결정 — 신규 3건

```
| D-5 | 🚨 여러 tenant 의 span 이 한 Langfuse 프로젝트에 접근제어 없이 앉는 것을 수용하는가?
       프로젝트 RBAC 은 EE 기능이고 라이선스를 쓰지 않는다(compose.yaml:31-34).
       선택지: (a) 수용 + 접근자 최소화 문서화  (b) tenant 별 프로젝트 분리  (c) EE 라이선스
       | Phase 5 착수 전 | 기본 가정 없음 — **결정 없이 진행 금지** |
| D-6 | 🚨 트레이스 보존 무제한을 수용하는가? retention 정책도 EE 기능이고, "우리 통제 지점은
       데이터셋 입구"라는 기존 논거는 **평가 경로용**이라 OTLP 트레이스 경로에 전이되지 않는다
       | Phase 5 착수 전 | 기본 가정 없음 |
| D-7 | 파기 요청 시 관측 데이터를 어떻게 하는가? `agent_trajectory_events` 는 트리거로
       UPDATE·DELETE 가 차단되고(cascade 도 막힌다), Langfuse 삭제 경로는 설계 부재
       | 이 플랜 비범위로 두되 **등재** | 별도 플랜 |
```

### §12 위험표 — 신규 4건

```
| R-10 | 🚨 `_safe_ref` 통과형이라 모델 원문이 payload_ref 로 나간다. T5.9 가 그것을 통과시킨다
        | **높음** | **치명** | Phase 0 로 선행 축소. T5.9 문구 교체 |
| R-11 | 🚨 목적지 미검증 — env 한 줄로 hosted Langfuse(국외)로 인증까지 붙어서 간다
        | 중간 | **치명** | Phase 0 P0.3·P0.4 |
| R-12 | 🚨 Phase 1 의 실패 로깅이 배치 전송 실패를 못 본다 → SC-5 와 §14.2 스모크가 무효
        | **높음** | 높음 | 카운터를 exporter 층에. 스모크 출력을 §17 에 증거로 |
| R-13 | tenant 격리·보존이 싱크에 없다(EE 미라이선스). 데이터를 4배로 늘리며 비대칭 확대
        | 확정 | 높음 | D-5·D-6 결정 없이 Phase 5 진행 금지 |
```

### §14.1 자동 검증 — 추가

```bash
uv run --with pip-audit pip-audit --progress-spinner off   # (M-8) 현재 6건 미해결
```

---

## 최종 판정

**핵심 질문에 대한 답: 예, 넓어진다 — 그런데 필드가 늘어서가 아니다.**

플랜의 프라이버시 자기규율은 이 레포에서 본 것 중 가장 좋다. SC-8·D-2·§11의 자기경계 문장은
정확히 옳은 곳을 겨눈다. 그런데 **감시 대상이 "필드 집합"이라서, 실제 유출 경로가
그 감시망 아래로 지나간다.**

F-1은 새 필드를 만들지 않는다. `storeos.payload_ref`라는 **기존 필드의 값**으로 모델 원문을
실어 보낸다. 키 집합은 그대로다 → SC-8 GREEN, T7.3 GREEN, T5.9 **도** GREEN(성공 조건이
누출본과 일치하기 때문에). 세 센서가 전부 통과하고 D-2("본문은 비범위")가 우회로로 실현된다.

그리고 F-2가 그 경로를 편하게 만든다. 플랜이 고른 choke point(`_record_event`)는 정제본에
접근할 수 없고 **원문에만** 접근할 수 있는 지점이며, 그 지점의 `entry`에는 `actor_id`가
이미 들어 있다. 가장 짧은 구현이 가장 위험한 구현이다.

플랜 §17이 스스로 적은 문장이 정확하다 — *"가장 큰 위험이 '구현이 어렵다'가 아니라
'이미 있는 것을 잘못 이어서 기존 경로를 깨는 것'"*. 다만 깨지는 것은 R-1(모델 호출 실패)이
아니라 **프라이버시 경계**다. R-1은 DB CHECK로 이중화돼 있어
(`0030_runtime_trajectory_eval_canary.sql:75`) 플랜이 쓴 것보다 오히려 잘 지켜지고 있고,
반대로 유출 경계는 `_safe_ref`의 통과형 분기 하나에 걸려 있다.

**권고**: Phase 0(순수 축소, 단독 머지 가능)을 먼저 넣고, T5.9·SC-8·T7.3 문구를 교체하고,
D-5·D-6 결정 없이 Phase 5로 진행하지 말 것. Phase 1~4는 그 세 문구를 고친 뒤라면 안전하게
진행할 수 있다 — 단 M-4 때문에 Phase 1의 카운터 위치를 `_fan_out`에서 exporter 층으로
옮겨야 하고, 그러지 않으면 Phase 1이 자기 목적(실패를 보이게 하기)을 달성하지 못한다.

---

## Security Checklist

- [x] 하드코딩 시크릿 없음 — 트레이스 경로 확인. `compose.yaml`의
      `local-dev-only-not-a-secret`·`pk-lf-local-dev-0000`은 로컬 전용이며 그렇게 명명돼 있다
- [ ] **모든 입력 검증** — ❌ `OTEL_EXPORTER_OTLP_ENDPOINT` 미검증 (F-3)
- [ ] **출력/내보내기 정제 검증** — ❌ `_safe_ref` 통과형 (F-1)
- [x] Injection — 전 SQL이 파라미터화(`cur.execute(..., (params,))`). 문자열 연결 0건
- [ ] **인증/인가 검증** — ❌ 관측 싱크에 tenant 접근제어 없음 (M-3), 옵트아웃 미집행 (F-4)
- [x] 의존성 감사 실행 — `pip-audit` 6건 (M-8)

---

## 주요 파일 경로

- `docs/plans/PLAN_51_langfuse_observability_completion.md`
- `src/infrastructure/observability/runtime_trace.py`
  (`_safe_ref:258`, `_fan_out:759`, `_record_snapshot:902`, `model_cost_ref:873`, `_validate_envelope:296`)
- `src/infrastructure/observability/otel_exporter.py`
- `src/domain/services/observability.py`
  (`to_langfuse_otlp_attributes:122`, `prepare_trace_export:337`, `_SENSITIVE_KEY_PARTS:86`)
- `src/infrastructure/model/gateway.py` (`_record_event:987`, `durable_output_ref:918`)
- `src/infrastructure/kernel/policy_hook.py` (`_emit:731`, `PolicyBoundExecutor.execute:783`)
- `src/infrastructure/composition.py`
  (`build_trace_exporter:3575`, `_otlp_auth_headers:3609`, `_trace_sink_configured:1907`,
  드라이버 조립 `:2312`·`:2434`·`:2809`)
- `src/infrastructure/evaluation/shadow_runtime.py:155-215` (플랜이 "정답"으로 지목한 코드)
- `src/infrastructure/runtime/run_factory.py:125,346` (trace_id 파생 근원)
- `src/application/mon03_dossier.py:162` (`output_schema_ref=None` production 경로)
- `src/infrastructure/policy/postgres_policy_provider.py:209,228`
- `src/infrastructure/persistence/migrations/0030_runtime_trajectory_eval_canary.sql:29-107`
- `deploy/local/langfuse/compose.yaml:31-34,90-94` (EE 미라이선스 = RBAC·retention 부재)
- `test/security/test_trace_redaction.py:82`
- `test/unit/observability/test_trace_schema.py:105-115`
