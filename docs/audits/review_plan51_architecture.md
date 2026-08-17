# PLAN_51 아키텍처·계약 검토 (architect)

**검토 대상**: `docs/plans/PLAN_51_langfuse_observability_completion.md`
**검토일**: 2026-08-17
**방법**: 읽기 전용. 상위 문서(제품SPEC·PLAN_29·HARNESS_PROTOCOL) 대조 + AST 전수 + file:line 실측

---

## 1. 종속규칙 판정

| 항목 | 판정 | 근거(file:line) |
|---|---|---|
| `RuntimeTraceSink`를 `ports/state_runtime.py`에 두는 것 | **준수 · 올바른 선택** (단 A-1의 논거는 틀렸다) | `src/domain/interfaces/ports/state_runtime.py:1-2` docstring이 이미 `PLAN_29 §5`를 앵커로 선언하고 `ObservabilityEnvelope`(`:126-169`)를 소유한다. 반면 `model_gateway.py:1` docstring은 "모델 게이트웨이·예산 계약 … audit seam"이라 `AuditSink`(`:234-242`)는 **게이트웨이 전용** seam이다. 트레이스 sink는 게이트웨이(Phase 5)·드라이버(`composition.py:2312`)·`ToolPolicyGateway`·outbox(`runtime_trace.py:982`) **4개 서브시스템**이 쓴다. 한 서브시스템 이름의 모듈에 넣으면 안 된다 |
| 게이트웨이(infra) → 도메인 Protocol 의존 방향 | **준수** | `domain ← application ← infrastructure`. infra→domain은 허용 방향 |
| `test_clean_arch_boundaries.py`가 이 변경을 통과시키는가 | **⚠️ 통과시킨다 — 그런데 검사하지 못한다** | `test/harness/test_clean_arch_boundaries.py:11` "infrastructure(어댑터)는 외부 의존이 합법이라 **검사 대상에서 제외**한다". 검사 대상은 `domain`(`:70`)·`application`(`:80`)뿐. Phase 5 품질게이트의 *"게이트웨이가 구체 tracer가 아니라 Protocol에 의존한다"* 는 **이 센서로 강제 불가**다. `trace_sink: ActiveRuntimeTracer`로 써도 GREEN |
| 🚨 `RuntimeTraceSink` 반환형 | **위반 위험 — 계획이 열어둔 함정** | `ActiveRuntimeTracer.record_run`(`runtime_trace.py:844-856`)은 `TrajectoryAppendResult`를 돌려주고 그 타입은 **infrastructure**(`runtime_trace.py:138-142`)에 있다. "기존 시그니처 그대로 미러"하면 domain이 infra를 import → `test_domain_has_no_outward_or_external_imports` **RED**. T5.11은 반환형을 지정하지 않았다 |
| `test_langfuse_boundary.py` | **통과 · 빨개지지 않는다** | 금지 토큰(`langfuse`·`CallbackHandler`) 검사 범위는 `src/{domain,application,infrastructure}/agents`(`:38-42`). `build_agent_tick_driver`는 `composition.py:2198` — **agent 트리 밖**. Phase 3(`observability/`)·Phase 4(`composition.py`)·Phase 5(`model/gateway.py`·`kernel/policy_hook.py`) 전부 밖 |
| ⚠️ T5.19의 숨은 경계 위험 | **모호 — 계획 미명시** | `shadow_runtime.py` 실제 경로는 `src/infrastructure/evaluation/shadow_runtime.py` = `test_langfuse_boundary.py:44`의 **`_EVAL_HOME`**(langfuse가 살아도 되는 유일한 곳). 공통화 시 production 게이트웨이가 `evaluation/`을 import하면 평가 홈이 실경로 의존이 된다. 계획의 금지 사유는 "dry-run 규약 차이"뿐 |
| 미러 불변식(§6) | **영향 없음** | `test_harness_selfcheck.py:99-101`의 대상은 `.claude/{agents,commands,skills}` ↔ `.codex/prompts/`. PLAN_51은 거기에 자산을 추가하지 않는다. 신규 `test/harness/test_observability_wiring.py`는 미러 대상이 아니다 |

---

## 2. 결정 A-1~A-7 평가

### A-1 (게이트웨이는 Protocol에만 의존) — **조건부 동의**

Protocol 도입은 옳다. 현재 tracer는 전 경로에서 `tracer: Any = None`(`composition.py:2211`) 순수 덕타이핑이다.

**반대 지점 — `AuditSink`에서 베낀 절반이 틀렸다.** `AuditSink`의 가치는 Protocol 선언이 아니라 **호출 규율**이다:

```python
# src/infrastructure/model/gateway.py:1041-1050
def _record(self, entry: dict[str, str]) -> None:
    self.audit.append(entry)
    if self.audit_sink is None:
        return                                    # 미설정 = 무동작
    try:
        self.audit_sink.record(entry)
    except Exception as exc:
        if self.audit_required:                   # 필수 sink는 승격
            raise RuntimeError("required model audit persistence failed") from exc
        _log.warning("audit sink record failed and was isolated: %s", exc)
```

이 한 함수에 PLAN_51이 **세 곳에 흩어 재발명한 것**이 다 있다 — Phase 1의 실패 로깅, R-1 #2의 try/except 격리, T5.10의 짝 강제(= `audit_required`). 계획은 `AuditSink`를 **형태만** 인용하고 이 규율은 인용하지 않는다.

**대안**: `trace_required: bool = False`를 `audit_required`(`gateway.py:565`)와 같은 모양으로 추가하되, 승격 지점을 호출당 raise가 아니라 **조립 시점 fail-fast**로 둔다(prod + sink 부재 → composition에서 `RuntimeError`). SC-7(트랜잭션 무해)과 짝 강제를 동시에 만족하고 **T5.10의 AST 센서가 불필요해진다** — 계획 스스로 R-7("짝 센서가 리팩터로 실명한다")로 올려둔 위험을 회피하는 길이다.

참고: 기존 `_record`에는 T1.7의 억제 카운터가 없다. Phase 1이 publisher에만 억제를 넣으면 같은 문제를 두 규약으로 다루게 된다.

### A-2 (결정론적 traceparent 파생) — **조건부 동의**

W3C·OTel 규격과는 **충돌하지 않는다**(version `00`, lowercase hex 32/16, all-zero 금지는 T3.4가 덮음, flags `01`). `hexdigest()`는 lowercase hex라 안전.

**세 가지 미해결 지점**:

1. **표기 오류**: T3.6의 `sha256(identity.trace_id)[:32]`는 hash 객체 슬라이싱이다. `.hexdigest()[:32]`여야 한다(기존 `_span_id`(`runtime_trace.py:817`)는 올바르다).
2. **🚨 모순된 부모 그래프가 셋 생긴다.** `envelope.parent_span_id`는 **32 hex**(`:934, :940`)이고 `storeos.parent_span_id`로 나간다(`observability.py:161`). T3.6은 traceparent parent-id를 그 앞 **16 hex**로 만든다. 실제 OTel span id는 `start_span`이 자체 생성한다(`otel_exporter.py:60`). 즉 Phase 3 후 Langfuse에는 ①속성이 말하는 부모(32 hex) ②OTel 트리가 말하는 부모(16 hex 파생) ③실제 span id(무관) 가 공존한다. 다음 사람은 반드시 여기서 헤맨다. → 속성을 W3C 형태로 좁히거나 `storeos.logical_span_id`로 개명.
3. **T3.8 선택지 A의 부작용 미기록**: `agent.run`에 합성 부모를 주면 **존재하지 않는 부모를 참조하는 orphan root**가 된다. 선택지 A는 여전히 옳지만(export가 이미 전부 이미-종료된 remote-parent span이라 균일해진다) "orphan root가 정상 상태"임을 §12(Notes)에 기록해야 오진을 막는다.

### A-3 (트레이스 실패가 트랜잭션을 죽이지 않는다) — **반대 (전제가 코드와 다르다)**

근거로 든 `fail_closed=False`(`composition.py:3564`)는 `_fan_out`, 즉 **export 다리 하나**만 지배한다(`runtime_trace.py:793-794`). raise가 호출자로 올라가는 다리가 **셋 더** 있다:

| 다리 | 위치 | 현재 동작 |
|---|---|---|
| ① 봉투 검증 | `runtime_trace.py:266-335` (`model.turn` cost_ref `:296`) | **무조건 raise** — try 바깥 |
| ② baseline 등록 | `:925-933` → `:394-397` | **무조건 raise** — try 없음 |
| ③ 영속(append) | `:731, :749` | **무조건 raise** — try 바깥 |
| ④ export | `:783-794` | 조용히 삼킴(Phase 1 대상) |

**A-3과 A-6의 충돌 지점 = 다리 ②다.** A-6은 "내용을 바꾸지 마라"(예방)이고 그 실패 형태가 정확히 **트레이스 실패가 호출자를 죽이는 것**(A-3 위반)이다. A-6은 봉쇄가 아니라 회피이므로 A-3의 원칙으로 A-6의 위험을 감쌀 수 없다.

게다가 계획은 봉쇄를 **Phase 5 게이트웨이에만** 넣는다(R-1 #2). Phase 4가 손대는 `composition.py:2312·2331·2344`의 `tracer.record(...)`는 **맨 호출**이고 `record_outbox`(`:990-1011`)도 그렇다. 즉 Phase 4 이후에도 드라이버 경로는 A-3을 만족하지 않는다.

**권고**: A-3을 원칙이 아니라 **네 다리별 현행/목표 표**로 다시 쓰고, 봉쇄를 `record`/`record_run`/`record_outbox` **호출자 전체**로 확대(Phase 1 또는 신설 Phase 1.5). Phase 1의 로깅만으로는 SC-5·SC-7이 성립하지 않는다.

### A-4 (`model.turn`은 정산 이후) — **동의, 단 테스트가 결함을 볼 수 없다**

정산 지점은 `gateway.py:706`(embed)·`:897`(complete)이고 그 뒤 `_record_event`가 있으므로(`:900, 923, 945, 965`) A-4는 구현 가능하다.

🚨 **그러나 R-1의 실패 모드는 prod 전용이다**:

```python
# runtime_trace.py:884
if cur.fetchone() is not None or not is_prod():
    return f"model-budget:{request_id}"
```

`is_prod()`는 `app_env()=="prod"`(`app_env.py:107-108`). 로컬 테스트·§14.2 관통 스모크에서 `model_cost_ref`는 **항상 ref를 돌려준다** → `_validate_envelope:296`의 raise가 **재현되지 않는다**. T5.7(cost_ref가 None인 경우)은 `is_prod`를 강제로 참으로 만들거나 `model_cost_ref`를 스텁하지 않으면 **자기가 막으려는 치명 결함을 못 본다**. 계획은 이 조건을 적지 않았다 — 레포 자신의 `[[red-gate-hides-defects]]` 형태다.

### A-5 (경계에서만 발화) — **동의 · 센서 정합**

`test_langfuse_boundary.py`의 금지 대상은 목적지가 아니라 **redaction을 우회하는 경로**(`:14-18`)이며 검사 범위는 agent 트리 3곳(`:38-42`). Phase 3–5가 손대는 파일은 전부 그 밖이므로 **센서는 빨개지지 않는다**. §1.3의 "규약을 위반하지 않고 오히려 완성한다"는 정확하다.

**단 한 가지 좁힘을 계획이 등재하지 않았다**: `PLAN_29:196-207` Required propagation surfaces는 `deepagents subagent span`(`:199`)·`context load and OKF/RAG admission`(`:202`)도 요구한다. A-5는 그것을 "그래프 내부 세부는 관측되지 않는다(의도)"로 접는데, 이는 **상위 문서 요구의 축소**다. §0.2 비범위 표에 소유자와 함께 올라가야 한다.

### A-6 (baseline 내용 불변) — **동의 · freeze 의미를 정확히 읽었다**

`register_baseline`(`runtime_trace.py:370-397`)은 `ON CONFLICT DO NOTHING` 후 저장된 행을 다시 읽어 `revision`과 `_canonical(required_events_by_path)`를 비교하고 다르면 `ValueError("baseline_ref is already frozen to another revision")`. 그 raise는 `_record_snapshot`에서 봉쇄되지 않으므로 **기존 tenant의 모든 run이 죽는다**. 판독은 맞다.

**Phase 1–6이 내용을 바꾸지 않는지 실제 검증**: Phase 4·5가 내는 span(`approval.gate`·`driver.call`·`guardrail.block`·`privacy.policy_decision`·`redaction.apply`·`model.turn`·`output.sanitize`·`eval.sample_decision`·`tool.call`)은 **전부 `ACTIVE_TRACE_BASELINE`(`runtime_trace.py:25-114`)에 이미 있다.** ✅ A-6 성립.

**Phase 7 승번 판단도 맞다 — 단 조건부다.** Phase 7의 변경이 *속성 추가*에 그치면 baseline 내용은 안 바뀌므로 **승번이 불필요**하다. 승번이 필요해지는 것은 T6.7 선택 B(`eval.sample` 편입)나 새 span 어휘를 baseline 경로에 넣을 때뿐이다. 즉 A-6의 "새 span 어휘 추가는 Phase 7에서 ref 승번과 함께"는 **Phase 7에 그런 계획이 없으므로** 현재는 공허한 조항이고, §13 롤백 표의 "Phase 7에서 새 `baseline_ref`를 등록했다면" 주의도 발동 조건이 없다.

### A-7 (감사 sink와 트레이스 sink 분리) — **동의 · 논거를 보강해야 한다**

계획의 논거("수명주기가 다르다")는 참이지만 약하다. **결정적 논거는 형상과 프라이버시 계약이다**: `AuditSink.record(entry: Mapping[str, str])`는 평평한 문자열 맵(`model_gateway.py:242`)이고 소비자는 감사 테이블. 트레이스는 `ObservabilityEnvelope` 35필드 + `prepare_trace_export` fail-closed redaction 경계(`observability.py:337-363`)를 반드시 지나야 한다(`PLAN_29:256-266` 단방향 강제). 합치면 **redaction 경계가 감사 경로에도 걸리거나(감사 손실) 트레이스가 경계를 우회한다(R-6 치명)**. 즉 분리는 프라이버시 계약이 강제하는 것이지 취향이 아니다.

**합치는 설계가 아예 없는가**: 하나 있다 — `_record`(`gateway.py:1041`) **한 함수를 관측자 목록으로 일반화**하고 각 관측자가 자기 변환을 소유하는 형태. 이득은 try/except·로깅·required 플래그가 한 벌로 끝나는 것. 대가는 sink별 데이터 요구가 다르다는 것(감사는 entry, 트레이스는 identity+policy+capability). **권고: sink는 둘로 두되 `_record`의 호출 규율을 한 벌로 공유한다** — A-7은 유지, 규율은 통합.

---

## 3. 계약 변경 파급 분석

### Phase 3 — T3.9 `_validate_envelope` traceparent 검증

🚨 **계획이 HARNESS_PROTOCOL §5를 잘못 적용했다.** T3.9는 *"계약 변경이므로 `test/unit/domain/test_runtime_contracts.py` 동기화"* 라고 적지만:

- `_validate_envelope`는 `src/infrastructure/observability/runtime_trace.py:266` — **infrastructure**다. §5의 3종 동기화는 **`ports` 패키지 변경**에 걸리는 규약이다.
- `test_runtime_contracts.py`는 dataclass 필드 집합·Protocol 메서드 존재만 단언한다(`:805-853`, `:101-102`). `_validate_envelope`의 검증 규칙에 대해 **단언할 것이 없다**. 지시대로 하면 무의미한 편집이나 잘못된 위치의 테스트가 나온다.
- Phase 3 품질게이트는 3종 중 **`TESTING.md`를 누락**했다(1종만 나열).

**올바른 대상**: `test/unit/observability/test_runtime_trace_publisher.py`(검증기 단위) + `TESTING.md`. traceparent의 **의미**(W3C·파생 규칙)는 `PLAN_29 §5`의 envelope 서술에 들어가야 한다 — 지금 PLAN_29는 `traceparent: str | None`이라고만 적고 파생 규칙이 없다.

**기존 데이터와 충돌**: `test/unit/observability/test_trace_schema.py:18`의 픽스처는 `traceparent="00-trace-span-01"` — **W3C 비적합 문자열**이다. 형식 검증을 넣으면 이 픽스처가 깨진다. 계획에 없다.

### Phase 5 — `RuntimeTraceSink` 포트 신설

| 대상 | 계획 반영 | 비고 |
|---|---|---|
| `ports/state_runtime.py` 정의 | ✅ T5.11 | 🚨 **반환형 `-> None` 명시 필수**(§1 판정) |
| `ports/__init__.py` import + `__all__`(`:166-289`) | ✅ 재수출 | `__all__`에도 추가해야 한다 |
| `test_runtime_contracts.py` 이름 튜플(`:16-99`) | 🟡 암시 | `"RuntimeTraceSink"` 추가 + `hasattr(ports.RuntimeTraceSink, "record_run")` (AuditSink `:102` 패턴) |
| `TESTING.md` | ✅ T5.11 | |
| `PLAN_29 §5` 상호참조 | 🟡 §16에 구현 소유자 상호참조만 | 새 포트는 PLAN_29 소유 영역이므로 §5에 sink 포트 항목 추가가 옳다 |
| **`_record_event` 매핑의 실현 가능성** | ❌ **미검토** | 아래 참조 |

🚨 **T5.13의 "🔑 `_record_event` 한 곳에서 매핑한다"는 성공 경로에서 성립하지 않는다.** AST로 전수하면 `_record_event` 호출은 17곳이고 인자는 4종뿐이다:

```
line  965  event=decision.value              ← 성공 경로 (complete), 1회
line  728  event=f"embed.{decision.value}"   ← 성공 경로 (embed), 1회
line  589/598/620/647/667/688/709   embed.block    (7)
line  772/800/827/854/879/900        block         (6)
line  923/945                        output.block  (2)
```

즉 **성공 1회 호출로 `privacy → redaction → model.turn → output.sanitize → eval.sample_decision` 5개 순서 span을 낼 수 없다.** T5.2가 요구하는 순서(`MODEL_TRACE_EVENT_ORDER`, `observability.py:34-41`)와 T5.13의 "20곳에 흩지 않는다"가 **정면 충돌**한다. 지금 상태로 착수하면 절반만 구현된 Phase 5가 나온다.

**T5.13의 발화 지점 하나는 순서를 거꾸로 만든다**: `_with_sampling_envelope`는 정의가 `:1432`지만 **호출은 `:843`** — provider 호출·settle(`:897`) **앞**이다. 거기서 `eval.sample_decision`을 내면 `model.turn`보다 먼저 나가 `has_model_trace_event_order`가 False가 된다.

**🚨 R-2가 실제로는 지연 문제보다 락 문제다.** `append_next`는 이벤트마다 `graph_runs`에 `SELECT … FOR UPDATE`(`runtime_trace.py:536-538`)를 잡고, 마이그레이션 `0030_runtime_trajectory_eval_canary.sql:87-93`은 `event_seq` 연속성을 트리거로 강제한다. Phase 5가 모델 호출당 약 6 이벤트를 내면 그 run의 `graph_runs` 행에 **호출당 6회 배타 락**이 걸린다. `record_run`은 **자체 커넥션**(`self._connect()`)을 쓰므로, 외부 tick/도구 트랜잭션이 같은 행을 이미 잠근 상태에서 발화하면 **락 대기(교착)** 다. R-2는 "쿼리 4회"로만 적혀 이 메커니즘을 놓쳤다.

또 하나: 게이트웨이는 `complete(request, policy, budget)`으로 **`policy`를 이미 손에 쥐고 있다**. T5.14가 고른 `record_run`은 그 policy를 얻기 위해 `run_store.load()`를 한 번 더 한다(`runtime_trace.py:857`) — 불필요한 왕복 + 불필요한 스코프 적재.

### Phase 7 — `ObservabilityEnvelope` 필드 추가 (T7.6 선택지 A)

**생성 지점 전수 실측 9건**:

| 파일 | 성격 |
|---|---|
| `src/infrastructure/observability/runtime_trace.py:937` | **production 유일** |
| `test/unit/observability/test_runtime_trace_publisher.py` · `test_trace_schema.py:14` · `test_cost_budget.py` · `test_metric_dimensions.py` | 단위 픽스처 |
| `test/integration/test_otel_exporter.py` · `test_agent_trace_spans.py` · `test_runtime_trajectory_eval_canary_pg.py` | 통합 픽스처 |
| `test/security/test_trace_redaction.py` | 보안 |

전부 kwargs 생성이므로 **기본값 있는 필드를 뒤에 붙이면 생성 지점은 깨지지 않는다.** 깨지는 것은 다른 것들이다:

1. 🚨 `test_runtime_contracts.py:805-853` — `_assert_exact_fields`는 **정확 집합** 단언이고 docstring이 *"canonical 출처 PLAN_29 §5 코드블록(35필드)"* 라고 못박았다. 필드를 늘리면 **PLAN_29 §5 코드블록도 함께 개정**해야 sentinel의 선언이 거짓말이 아니게 된다. 계획 §16에 그 항목이 없다.
2. 🚨 `PLAN_29:433`이 **"§5 ObservabilityEnvelope 형상 불변"** 을 명시한다(§4 참조).
3. `PLAN_29:184-193` — `eval_ref` **다음 자리**는 `policy_event_ref`(proposed)로 예약돼 있고 편입 조건이 *"팀 트리아지 후 확정"* 이다. PLAN_51은 그 자리에 다른 필드를 넣게 되고 예약 항목을 언급하지 않는다.
4. **봉투와 DB 레코드가 갈린다.** `agent_trajectory_events`(`0030_runtime_trajectory_eval_canary.sql:29-70`)에 사용량 컬럼이 없다. 마이그레이션을 안 하면 봉투는 값을 싣지만 durable 레코드는 못 싣는다 — 봉투가 durable 궤적의 표현이라는 전제가 깨진다. `append_next`의 멱등 비교 dict(`runtime_trace.py:556-566`)에도 새 필드가 없어 **토큰 수만 다른 재시도가 동일 이벤트로 통과**한다.
5. `docs/plans/PLAN_01_foundation.md`·`docs/EDD_LoopEngineering_PLAN_SPEC_반영맵_20260624.md`에도 봉투 코드블록이 있다(grep 실측) — 문서 드리프트 대상.

---

## 4. 상위 문서와의 충돌

문서 위계(HARNESS_PROTOCOL §0): `제품SPEC · TESTING.md > ports 패키지 > PLAN_27/28/29 > 개별 PLAN_NN`. PLAN_51은 **최하위**다.

### 🚨 충돌 1 — T6.7/D-4 (`eval.sample` 제거)는 제품SPEC 위반

| 근거 | 내용 |
|---|---|
| `docs/specs/내가게매니저_제품SPEC_v1.0.md:1299` | `eval.sample` 행 = eval dataset/ref, score, rubric version — **필수 span 표의 행** |
| 같은 파일 `:1284` | *"PLAN_29는 본 SPEC의 span schema와 event order를 대체하지 않는다."* |
| 같은 파일 `:1706, :1711` | `eval.sample`에 `gate_kind`·`judge_verdict` 추가까지 지정. *"소유권: SPEC=span schema 정본"* |
| `PLAN_29:209-224` | "Required span names are **inherited from SPEC §15.1.1 and PLAN_06**" — 14개 열거에 포함 |
| `0030_runtime_trajectory_eval_canary.sql:37-41` | DB `CHECK (event_name IN (…))` 목록에 `eval.sample` 포함 |
| `test/unit/observability/test_trace_schema.py:56-70` | `set(REQUIRED_SPAN_NAMES) == {…}` 정확 집합에 `eval.sample` 포함 |

선택지 A는 **SPEC이 정본으로 선언한 어휘를 하위 플랜이 삭제**하는 것이고, 실행하면 어휘가 **DB 14 / 코드 13 / SPEC 14**로 3분열한다. `_validate_envelope:292`가 미래의 `eval.sample` 발화를 거부하게 되므로 PLAN_11(승격/eval)의 여지도 닫는다.

**권고: D-4의 기본 가정을 뒤집는다.** `eval.sample`은 **유지**하고, 계획이 걱정한 "다음 사람이 어딘가 있겠지로 읽는 문제"는 `observability.py:29`에 **소유자 주석**으로 해결한다 — 예: `# eval.sample = SPEC §15.1.1 정본 어휘. 발화 소유자 = PLAN_11(승격 경로). 관측 완결 범위 밖.` 이것이 레포에 이미 있는 등재된 공백 패턴(`test_langfuse_boundary.py:116-129`)과 정합한다.

### 🚨 충돌 2 — T7.6 선택지 A는 PLAN_29의 명시 불변식 위반

`PLAN_29:433`:
> **envelope 필드 정의 자체 = ports.py(35필드 SSOT)**; 본 매핑은 투영일 뿐 필드 추가/변경을 하지 않는다(**§5 ObservabilityEnvelope 형상 불변**).

PLAN_29(런타임/오버레이 계약)는 PLAN_51보다 상위다. 필드를 추가하려면 **PLAN_29 §5·§B를 먼저 개정**하는 것이 순서다.

### ⚠️ 충돌 3 — D-1은 열린 결정이 아니다 (SPEC이 이미 MUST로 정했다)

`SPEC:1288, :1292`:
- `agent.run` 필수 attribute: `termination_reason`, **total latency, total tokens, total cost**, eval score ref
- `model.turn` 필수 attribute: model, prompt_version, model_policy_version, **input/output tokens, TTFT, latency**

즉 "비용·토큰을 관측에 실을 것인가"는 **제품SPEC이 이미 요구**한다. D-1을 사람 결정(무응답 시 기본 가정=실는다)으로 두는 것은 위계 역전이다. **권고: D-1을 결정표에서 내리고 SPEC §15.1.1 이행으로 재분류한다.** 부수 효과로 T7.5의 *"🔒 `model.turn` 이벤트에만 붙인다"* 도 SPEC 대비 불완전하다 — 합계는 `agent.run`이 소유한다.

### ⚠️ 충돌 4 — PLAN_29 §B의 사용량 속성 매핑이 stale인데 PLAN_51이 고치지 않는다

`PLAN_29:427`은 아직 `usage_metadata` + **`ls_provider`/`ls_model_name`**(LangSmith 방언)을 정본으로 적는다. LangSmith는 2026-08-15에 제거됐다. Phase 7이 속성을 추가하면서 이 표를 갱신하지 않으면 **정본이 두 개**가 된다. `SPEC:1711`이 sink export 매핑을 PLAN_29에 위임했으므로 이 갱신은 회피 불가다.

### ⚠️ 충돌 5 — PLAN_29 §6이 A-3보다 정교하다

`PLAN_29:239`: *"If `trace.persist` fails, the run may still finish **only if local audit has the failure evidence** and `trace_policy_ref` allows queued/drop fallback. **If the path is high-risk or release-gate evidence, failure is readiness-blocking.**"*

A-3(절대 죽이지 않는다)은 이보다 강하다. 실제로는 **모순이 아니다** — 트랜잭션 무해 ≠ readiness 무해. Phase 1(증거 로깅) + Phase 7 T7.7(readiness 도달 판정)이 함께 PLAN_29 §6을 만족시킨다. 다만 A-3의 문구가 readiness는 막을 수 있다를 배제하는 것으로 읽히므로 **A-3을 "트랜잭션은 죽이지 않는다. 대신 로그에 증거를 남기고 readiness를 막는다"로 고쳐 써야** PLAN_29와 정합한다.

### ⚠️ 충돌 6 — A-5의 범위 축소가 등재되지 않았다

`PLAN_29:196-207`은 `deepagents subagent span`(`:199`)·`context load and OKF/RAG admission`(`:202`)을 필수 전파 표면으로 요구한다. A-5는 그것을 그래프 내부 세부는 관측되지 않는다(의도)로 접는다. **§0.2 비범위 표에 소유자와 함께 추가**해야 한다.

### 정합 확인 (충돌 아님 — 오히려 이행)

- SC-1(trace 1건)은 창의가 아니라 **`SPEC:1282`의 "run 1개는 trace 1개다" 이행**이다. Phase 3은 SPEC MUST를 채운다.
- Phase 4·5의 발화 지점(ModelGateway request/response · ToolPolicyGateway authorization and tool execution · approval gate and HITL resume · outbox dispatch · BudgetLedger and cost attribution)은 **전부 `PLAN_29:196-207`에 이미 있다.** PLAN_51은 계약을 넓히지 않고 **이행한다** — Phase 7의 봉투 확장만 예외.

### 📌 레지스터 정합 결함 2건

1. `docs/plans/PLAN_00_index.md:66`은 *"계획 문서는 번호상 **PLAN_50까지** 존재한다"* 다. PLAN_51 §16은 *"(`PLAN_43까지` → `PLAN_51까지`)"* 로 적었다 — **검색어가 본문에 없다**. 레포의 `[[blind-bulk-replace]]` 형태로 조용히 무효 편집이 된다.
2. `PLAN_00_index.md:41`의 PLAN_29 행은 *"프로덕션 조립 `build_trace_exporter()`가 실 span을 Langfuse OTLP로 **관통 검증**. Active GREEN"* 이라고 적는다. 감사 결론(span 3종·각기 별개 trace·실패 무음)은 그 주장이 **인접한 참**(`[[self-reported-progress-slips-one-step]]`)임을 보였다. §16은 PLAN_51 행 추가만 지시하고 **PLAN_29 행의 정정을 지시하지 않는다** — `PLAN_00 §1.1`의 동기화 규칙(자식 PLAN 상태를 바꾸는 커밋은 같은 PR에서 해당 행 갱신)에 걸린다.

---

## 5. 더 나은 설계 대안

### 대안 1 (강력 권고) — 게이트웨이 데코레이터 `TracingModelGateway(ModelGatewayPort)`

`gateway.py`(1,445줄)를 열지 않고, `ModelGatewayPort`를 구현하는 얇은 래퍼를 `composition`에서 감싼다.

```
build_model_gateway() → StaticModelGateway                     (무변경)
                      → TracingModelGateway(inner, trace_sink)  ← 신설
```

| 항목 | 계획(T5.12–T5.18) | 데코레이터 |
|---|---|---|
| `gateway.py` 수정 | 필드 추가 + 발화 지점 다수 + try/except 산포 | **0줄** |
| T5.18(추출 리팩터) | 별도 작업 | **불필요** — 처음부터 분리 |
| `trace_sink=None` 함정 | 존재 → T5.10 AST 센서로 보완 | **소멸** — 감싸거나 안 감싼다. 존재가 양성 신호 |
| R-1 봉쇄 | 발화 지점마다 try | **한 곳** |
| 5단 순서 | ❌ `_record_event` 1회로 불가 | ✅ 결과 하나로 고정 순서 발화 |
| A-5 정합 | 경계 | **경계 그 자체** |

5단 순서가 가능한 이유: `MODEL_TRACE_EVENT_ORDER`는 **고정 순서**이고 `ACTIVE_TRACE_BASELINE["model_no_action"]`도 `redaction.apply`를 무조건 요구한다 — 즉 baseline은 이미 "이 단계들은 항상 지나간다"를 전제한다. `ModelResult.decision`(EXECUTE/REDACT_AND_EXECUTE/BLOCK)과 `usage`만으로 어느 시퀀스를 낼지 결정 가능하다. `has_model_trace_event_order`(`observability.py:107-110`)는 순서만 보고 인과를 보지 않는다.

같은 형태를 `ToolPolicyGateway`(`ports/tool_execution.py`에 Protocol이 이미 있다)에도 적용해 T5.15를 대체한다.

### 대안 2 — `trace_required` 조립 fail-fast > AST 짝 센서

T2.3·T5.10의 AST 센서 2종을 `audit_required`(`gateway.py:565`) 패턴으로 대체한다: prod에서 sink 부재면 **조립이 죽는다**. `build_agent_tick_driver`가 이미 `tracer is None`에 대해 정확히 이것을 한다(`composition.py:2295-2300`). 리팩터에 실명하지 않고(R-7 소멸), 열거 하한 같은 방어 장치가 필요 없다.

### 대안 3 — Phase 7: 봉투 확장 대신 **투영 인자** (선택지 D)

T7.6의 A/B/C 모두 문제가 있다. **C는 작동하지 않는다**: `prepare_trace_export`는 `payload_mode=="redacted"` **그리고** `data_class not in {"confidential","restricted"}`일 때만 payload를 내보낸다(`observability.py:349-357, :85`). tracer 기본 `data_class="confidential"`(`runtime_trace.py:828`)이므로 **payload는 버려진다**. 게다가 payload는 `payload.redacted` **단일 JSON 문자열 속성**으로 나가(`otel_exporter.py:66`) Langfuse가 집계할 수 없다.

**대안 D**: 봉투를 건드리지 않고 투영 함수에 선택 인자를 준다.

```python
def to_langfuse_otlp_attributes(
    envelope: ObservabilityEnvelope, *, usage: ModelUsage | None = None
) -> dict[str, str]: ...
```

- `ObservabilityEnvelope` **형상 불변** → `PLAN_29:433` 준수, sentinel 무변경, 생성 지점 9곳 무변경, 마이그레이션 불요, 멱등 비교 문제 없음
- `ModelUsage`는 **이미 도메인 포트**(`model_gateway.py:116-128`)이고 `observability.py:14`가 이미 import한다 → 도메인 순수성 유지
- 운반은 `OtelTraceExporter.export(..., usage=...)` 한 인자 추가로 끝난다(infra→infra)
- 대가: durable 궤적에는 사용량이 남지 않는다. **그러나 그것이 옳다** — 사용량의 durable 정본은 `model_budget_reservations` 원장이고 `cost_ref`가 이미 그것을 가리킨다. 봉투에 값을 복제하면 **한 값에 정본이 둘**이 된다(`[[코드가 둘인데 테스트가 하나]]`)

**"도메인 계약을 관측 목적으로 넓히는 것"의 정당성 판정**: 종속규칙상 문제는 없다(둘 다 도메인). 위계상 문제가 있다(`PLAN_29:433`). 그리고 **불필요하다** — 대안 D가 같은 목적을 계약 변경 없이 달성한다. 따라서 선택지 A는 **정당하지 않다**.

### 대안 4 — R-2를 배치 append로 뿌리부터

캐시(R-2 ②) 대신 `append_many(envelopes)`를 두어 run당 락 1회·insert N회로 만든다. `graph_runs FOR UPDATE`가 이벤트마다 잡히는 것이 병목의 뿌리다.
**단 `agent.run`은 배치에서 제외한다** — "착수 흔적은 그래프가 움직이기 전에 남긴다"(`composition.py:2309-2312`)는 크래시 대비 불변식이라 배치하면 무효가 된다.

### 대안 5 (부정) — outbox/비동기 큐

**권고하지 않는다.** durable 정본이 곧 `agent_trajectory_events`이므로 큐를 두면 쓰기가 2회로 늘고 순서 보장(`0030_runtime_trajectory_eval_canary.sql:87-93` 연속 seq 트리거)이 어려워진다. 지연은 줄지 않는다.

### 🚨 대안 6 — Phase 4 매핑 표를 고쳐야 한다 (설계 결함)

계획의 매핑 `done=True, termination_reason="completed"` → `driver.call`은 **틀렸다**.

- `SPEC:1290`의 `driver.call` 필수 attribute는 *driver name, external endpoint class, retry count, degraded-mode, latency* — **외부 드라이버 호출**을 뜻하는 span이다. tick이 끝났다가 아니다.
- 더 나쁜 것: `trajectory_coverage`의 경로 추론(`runtime_trace.py:219-222`)은 `"driver.call" in names` → **`sync_success`** 로 떨어지고 그 baseline은 9개 이벤트(model 체인 + `tool.call`)를 요구한다(`:64-74`). 따라서 **모델을 부르지 않고 완료된 run**(원래 `model_no_action` 또는 `no_action` 경로)이 `sync_success`로 오판정되어 Phase 6에서 **영구 커버리지 미달**이 된다.
- T6.5가 `terminal_status`를 넘기는 것으로는 해결되지 않는다 — `"completed"`는 상태 분기(`:196-218`)에 없어서 **이름 기반 추론으로 그대로 떨어진다**.

**권고**: `driver.call`은 실제 외부 드라이버/도구 실행 지점이 소유한다. tick 종결은 `trace.persist`만 낸다(현행 유지). 그리고 `trajectory_coverage`에 `terminal_status == "completed"` 분기를 추가해 이름 추론에 기대지 않게 한다.

**부수 발견 A**: `resume_approve` baseline은 4개뿐인데(`:105`) 추론 조건이 `approval.gate and driver.call`이라, **승인 후 재개에서 모델·도구를 다 쓴 run도 4개만 요구**받는다. 보증이 약한 갈래로 떨어지는 형태(레포 기록 사례와 동형)다. Phase 6이 이 판정을 load-bearing으로 만들기 전에 짚어야 한다.

**부수 발견 B**: 실제 `DriveOutcome`(`src/infrastructure/runtime/tick.py:26-32`)은 필드가 **4개**다 — `done`·`event_name`·**`payload_ref`**·`termination_reason`. 계획의 매핑 표는 `payload_ref`를 언급하지 않는데, 그것이 바로 `driver.call`/`trace.persist` span이 실어야 할 참조다(§6 앵커 정정 참조).

---

## 6. 계획 수정 권고

### P0 — 이대로 착수하면 상위 문서 위반 또는 반쯤 구현된 Phase가 나온다

1. **T6.7·D-4 기본 가정 반전.** 선택 A(`eval.sample` 제거)를 **폐기**하고 유지 + 소유자 주석. 근거: `SPEC:1284, :1299, :1711` · `0030_runtime_trajectory_eval_canary.sql:37-41` · `test_trace_schema.py:56-70`.
2. **T7.6 선택지 A 폐기 → 대안 D(투영 인자)로 교체.** 근거: `PLAN_29:433` 형상 불변 + 선택지 C가 `observability.py:349-357`에서 실제로 버려진다는 사실을 §10 현황에 명기.
3. **Phase 4 매핑 표 수정** — `driver.call`을 완료 신호로 쓰지 않는다(대안 6). `trajectory_coverage`에 `"completed"` 분기 추가를 T6.5에 편입. `DriveOutcome.payload_ref`(4번째 필드)를 매핑 표에 반영.
4. **T5.13 재작성** — `_record_event` 단일 choke point로 5단 순서를 낼 수 없다는 실측(호출 17곳/인자 4종, 성공 경로 `:965` 1회)을 §8 현황에 적고 **대안 1(데코레이터)** 로 전환. `_with_sampling_envelope` 호출 위치(`:843`)가 settle 앞이라는 사실도 함께.
5. **A-3 재작성** — 4개 다리 표(검증/baseline/영속/export)로 바꾸고, 봉쇄 범위를 `record`·`record_run`·`record_outbox` **모든 호출자**로 확대. `composition.py:2312·2331·2344`가 맨 호출임을 명기. PLAN_29 §6의 readiness-blocking을 A-3 문구에 흡수.
6. **T5.7 재현 조건 명시** — `runtime_trace.py:884`의 `or not is_prod()` 때문에 로컬에서 R-1이 재현되지 않는다. `is_prod` 강제/스텁을 테스트 조건에 적는다.
7. **T3.9 대상 정정** — `_validate_envelope`는 infrastructure다. `test_runtime_contracts.py` 대신 `test_runtime_trace_publisher.py` + `TESTING.md`. `test_trace_schema.py:18`의 비적합 픽스처(`"00-trace-span-01"`)를 함께 갱신 대상에 넣는다.
8. **T5.11 반환형 `-> None` 명시** — `TrajectoryAppendResult`는 infrastructure(`runtime_trace.py:138`)라 그대로 미러하면 domain clean-arch 센서가 RED.

### P1 — Phase 게이트 보강

9. **Phase 5 게이트의 Protocol 의존 항목에 강제 수단을 붙인다.** `test_clean_arch_boundaries.py`는 infrastructure를 보지 않는다(`:11`) — 어노테이션이 `RuntimeTraceSink`인지 AST로 확인하는 단언을 T5.10에 넣거나, 대안 1로 전환해 항목 자체를 무의미화한다.
10. **T2.3·T5.10 → 대안 2(`trace_required` 조립 fail-fast)로 교체 검토.** 채택하지 않더라도 R-7과의 관계를 §12에 기록.
11. **R-2에 락 메커니즘 추가.** 이벤트당 `graph_runs` 배타 락 + 별도 커넥션 → 외부 트랜잭션과의 교착 위험. 완화안에 대안 4(배치 append, `agent.run` 제외)를 추가. T5.14가 `record_run` 대신 게이트웨이가 이미 가진 `policy`를 쓰는 경로를 검토하도록 수정.
12. **Phase 3에 부모 그래프가 셋 문제를 등재.** `storeos.parent_span_id`(32 hex, `:940`)·traceparent parent-id(16 hex 파생)·실제 OTel span id가 갈린다. 속성 이름을 좁히거나 개명. T3.6의 `sha256(...)[:32]` → `.hexdigest()[:32]` 표기 수정. T3.8 선택지 A의 orphan-root 표시를 정상으로 기록.

### P1 — 문서/레지스터

13. **§16에 3항목 추가**: (a) `PLAN_29 §5` 개정(envelope traceparent 파생 규칙 + sink 포트), (b) `PLAN_29 §B:427`의 stale LangSmith 사용량 속성 표 갱신(`SPEC:1711`이 이 매핑을 PLAN_29에 위임한다), (c) `PLAN_00 §1.1:41` **PLAN_29 행의 관통 검증 문구 정정** — 감사 결론과 어긋난다.
14. **§16 두 번째 항목의 검색어 수정**: `PLAN_43까지` → 실제 본문은 `PLAN_50까지`(`PLAN_00_index.md:66`).
15. **D-1을 결정표에서 내린다** — `SPEC:1288, :1292`가 total tokens/cost·input/output tokens를 이미 MUST로 요구한다. 사람 결정이 아니라 SPEC 이행. 동시에 T7.5의 `model.turn` 이벤트에만을 SPEC과 맞춰 `agent.run` 합계도 범위에 넣는다.
16. **§0.2 비범위에 A-5의 축소를 등재** — `PLAN_29:199, :202`의 `deepagents subagent span`·`context load/OKF admission`을 소유자와 함께.
17. **T5.19에 경계 위험 추가** — `shadow_runtime.py`의 실제 경로는 `src/infrastructure/evaluation/`(= `test_langfuse_boundary.py:44`의 `_EVAL_HOME`). production 게이트웨이가 이 패키지를 import하는 방향의 통합은 금지.

### 긍정 확인 (수정 불요)

- **Phase 순서(1 → 2 → 3 → 4 → 5 → 6 → 7)는 옳다.** 특히 Phase 6이 마지막인 논거는 계획이 적은 것보다 **더 강하다**: Phase 4가 `driver.call`을 내면 `sync_success`(9 이벤트)가 요구되므로 Phase 5 없이 `validate_terminal`을 붙이면 false green이 아니라 **영구 실패**다.
- **`validate_terminal` 호출자 0건** — 전수 확인 결과 정의 1건(`runtime_trace.py:888`) + 주석/문서뿐. **사실**이다.
- **Phase 2 진단도 정확하고 수정은 사소하다**: `runtime_tracer`가 `composition.py:2809`에서 이미 만들어져 있고 `_build_default_agent_driver` 호출은 `:2844` — **같은 스코프**다. `api/main.py:186-192` drain은 `app.state.trace_exporter` 하나만 flush한다(`:326`).

---

### 🔧 앵커 대조 결과 정정 (검토자 교차 지적 반영)

**초판의 *"계획이 인용한 file:line 20여 건을 전수 대조했고 불일치 0건이다"* 는 틀렸다. 철회한다.**

정확한 사실은 이렇다. 내가 대조한 것은 **내 논증에 필요한 앵커 약 20건**이고(`_fan_out:793-795` · `_log:22` · `traceparent=None:941` · `_validate_envelope:266` · `model.turn` cost_ref `:296` · `model_cost_ref:873` · `validate_terminal:888` · 경로 추론 `:189-228` · baseline `:105-106` · `_record_snapshot:937-973` · `otel_exporter.py:55-60` · `MODEL_TRACE_EVENT_ORDER:34-41` · `eval.sample:29` · 속성 `:139-172` · `AuditSink:235` · `ModelRequest.identity:64` · `composition.py:2434/2809` · `gateway.py:552-566` · `shadow_runtime.py:155-215` 등), 그 부분집합에서는 실제로 불일치가 없었다. 그러나 그것은 **계획의 전체 앵커 집합이 아니다** — 내 논증에 쓰이지 않은 앵커는 확인 대상에 들어가지 않았고, 아래 3건이 정확히 거기 속한다.

다른 검토자 2인이 보고한 **앵커 오류 3건은 실측으로 확인됐다**:

| # | 계획의 표기 | 실제 | 확인 명령 |
|---|---|---|---|
| 1 | *"`ToolPolicyGateway`(`policy_hook.py:756`)도 마찬가지다"* (§8 현황) | `:754-757`은 `self.audit.append(payload)` / `if self.audit_sink is not None:` / `self.audit_sink.record(payload)` — **감사 헬퍼 본문**이다. 클래스 정의는 **`StaticToolPolicyGateway`(`:392-394` = `@dataclass`+`class`+docstring)** | `sed -n 392,396p` · `sed -n 754,758p` |
| 2 | *"`DriveOutcome(done, event_name, termination_reason)`(`tick_driver.py:69-119`)"* (§7 현황) | `tick_driver.py:69-119`는 `AgentGraphDriver.__call__` 본문이다. `DriveOutcome` 정의는 **`src/infrastructure/runtime/tick.py:26-32`** 이고 필드는 **4개**(`done`·`event_name`·**`payload_ref`**·`termination_reason`). `tick_driver.py:43`이 그것을 import한다 | `grep -n "class DriveOutcome" -A 8 src/infrastructure/runtime/tick.py` |
| 3 | *"`estimate_cost_krw` · `build_cost_budget_evidence`(`observability.py:193-297`)"* (§10 현황) | `build_cost_budget_evidence`만 `observability.py:193-297`이다. `estimate_cost_krw`는 **`src/domain/services/model_pricing.py:36`** 이고 `observability.py:15`가 import한다 | `grep -n "def estimate_cost_krw" src/domain/services/model_pricing.py` |

**이 3건은 본문의 지적과 같은 방향이다** — 초판 §6의 문장만 본문과 어긋나 있었다:

- **#1**은 §2 A-1·§3 Phase 5와 겹친다. 계획이 `policy_hook.py:756`을 `ToolPolicyGateway`의 위치로 읽은 것은, 그 줄이 실제로는 **`AuditSink` 호출 규율의 두 번째 구현체**(`gateway.py:1041-1050`과 같은 패턴)라는 사실을 놓친 결과다. 즉 T5.15가 "여기에 같은 seam을 만들자"고 가리킨 자리에 **이미 그 패턴이 있다** — A-1의 "규율을 인용하지 않았다"는 지적이 게이트웨이뿐 아니라 도구 경계에서도 성립한다.
- **#2**는 §5 대안 6과 직결된다. `payload_ref`가 4번째 필드라는 사실이 매핑 표에서 빠져 있었고, 그것이 바로 `driver.call`/`trace.persist` span이 실어야 할 참조다.
- **#3**은 §5 대안 3(투영 인자)의 근거를 오히려 **강화한다**. 비용 계산기가 `model_pricing.py`에 독립해 있다는 것은 사용량→비용 변환이 **봉투와 무관한 순수 도메인 함수**라는 뜻이므로, 값을 봉투에 실을 이유가 더 약해진다.

**따라서 §6의 마지막 긍정 확인 항목은 다음으로 대체한다**:

> - 계획의 앵커 중 **내 논증에 사용된 약 20건**은 실측 대조에서 불일치가 없었다. 다만 그것은 전수가 아니다 — **논증에 쓰이지 않은 앵커 3건(`policy_hook.py:756` · `tick_driver.py:69-119` · `estimate_cost_krw@observability.py`)에서 위치 오류가 확인됐다.** 셋 다 "옆의 참인 줄"을 가리키는 형태라 읽는 사람이 오류를 알아채기 어렵다. 착수 전 §7·§8·§10의 현황 인용을 위 표대로 정정할 것.

---

*작성: architect (읽기 전용 검토). `Write`/`Edit` 도구가 이 에이전트에 없어 본 파일은 Bash 리다이렉션으로 기록했다. 이 파일 외에 수정한 파일은 없다.*
