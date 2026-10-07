# PLAN_51 — Langfuse 관측 완결 (Observability Completion)

**Status**: In Progress — **Phase 0 완료**(2026-08-17), Phase 1 다음
**Started**: 2026-08-17
**Last Updated**: 2026-08-17
**근거 감사**: [`docs/audits/AUDIT_langfuse_observability_20260817.md`](../audits/AUDIT_langfuse_observability_20260817.md)
**교차 검토**: [`review_plan51_SYNTHESIS.md`](../audits/review_plan51_SYNTHESIS.md) — 독립 검토 5건, 판정 **REVISE**, 필수 수정 22건 → §0.3에 반영
**소유 범위**: 코드 배선만. 운영 Langfuse 인스턴스 배포는 `PLAN_34` 소유.

> **CRITICAL — Phase 진행 규약** (`docs/HARNESS_PROTOCOL.md §2·§7`)
> 각 Phase 완료 시: ① 체크박스 갱신 → ② 품질 게이트 명령 전부 실행 → ③ 전 항목 통과 확인
> → ④ `Last Updated` 갱신 → ⑤ §12 Notes에 학습 기록 → ⑥ **그 다음에만** 다음 Phase.
> 게이트를 건너뛰거나 실패를 안고 진행하지 않는다.

---

## 0. 왜 이 플랜이 필요한가

감사 결론은 한 줄이다: **파이프는 서 있는데 물을 붓는 쪽이 비어 있다.**

관측 자산 — fail-closed redaction 경계, 속성 투영, OTLP exporter, 인증 파생, 내구
trajectory 저장, SIGTERM drain, 배포 env — 은 **전부 구현돼 있다.** 그런데 실 에이전트
경로가 발화하는 span은 3종뿐이고, 그마저 서로 **다른 trace로 흩어져** 도착한다.

지금 Langfuse에서 실 tenant run은 이렇게 보인다:

```
trace A: [agent.run]        ← span 1개
trace B: [agent.step]       ← span 1개   (같은 run인데 별개 trace)
trace C: [trace.persist]    ← span 1개
```

보여야 하는 것:

```
trace: run-abc123
└─ agent.run
   ├─ privacy.policy_decision
   ├─ redaction.apply
   ├─ model.turn          (모델·토큰·비용)
   ├─ output.sanitize
   ├─ eval.sample_decision
   ├─ tool.call
   ├─ approval.gate  /  driver.call  /  guardrail.block
   └─ trace.persist
```

**그리고 그것이 도착하지 않았을 때 우리가 알 수 있어야 한다.** 지금은 알 수 없다 —
그것이 Phase 1을 가장 먼저 두는 이유다.

### 0.1 성공 기준 (Success Criteria)

- [ ] **SC-1** 실 tenant run 1건이 Langfuse에서 **trace 1건**으로 보이고, span이 계층을 이룬다
- [ ] **SC-2** 모델을 호출한 run에 `model.turn` span이 있고 **모델명·토큰·비용**이 붙어 있다
- [ ] **SC-3** 도구를 호출한 run에 `tool.call`이, 차단된 run에 `guardrail.block`이 남는다
- [ ] **SC-4** 승인 대기에 걸린 run에 `approval.gate`가, 실행된 run에 `driver.call`이 남는다
- [ ] **SC-5** 싱크가 죽으면(잘못된 키·미설정·타임아웃) **로그에 사유가 남는다**
- [ ] **SC-6** 모델·도구를 쓴 run이 `validate_terminal`에서 `no_action`으로 판정되지 **않는다**
- [ ] **SC-7** 🔒 위 전부가 **트랜잭션을 죽이지 않고** 달성된다 — 관측 실패로 모델 호출이 실패하지 않는다
      ⚠️ **이것은 현존 위반이다**(X-1). 드라이버 3개 발화가 무보호이므로 Phase 1이 봉쇄한다
- [ ] **SC-8** 🔒 나가는 것이 넓어지지 않는다 — **3중 검사**다(F-1으로 개정, 구 문구는 키 집합만 봤다)
      - (a) **키 집합** — `actor_id`·`actor_role` 키가 없다
      - (b) **키별 값 형식** — `payload_ref`가 `is_opaque_ref`를 만족한다
      - (c) **값 PII 스캔** — 전 속성 값에 이메일·주민번호·전화·API 키 패턴이 없다
      > 누출은 새 키가 아니라 **기존 키의 값**으로 나간다. (a)만 보면 통과한다
- [x] **SC-9** 🔒 목적지가 코드로 고정된다 — hosted Langfuse·평문·미등재 호스트로는 **조립이 실패**한다 ✅ Phase 0
- [x] **SC-10** 🔒 테넌트 국외이전 옵트아웃에 **production 공급자가 있다** ✅ Phase 0

### 0.2 비범위 (Out of Scope — 명시적으로 하지 않는 것)

| 항목 | 이유 | 소유 |
|---|---|---|
| 운영 Langfuse 인스턴스 배포 | 인프라 rollout | `PLAN_34` A.13 |
| trace **본문**(input/output) 노출 | 프라이버시 결정이지 관측 작업이 아니다 (§9 D-2) | 사용자 결정 |
| 애플리케이션 **로그** 수집(G9) | Langfuse OTLP는 span만 받는다. 별개 층 (§9 D-3) | 미정 |
| Langfuse 평가 어댑터 배선 | **등재된 공백**이며 결함이 아니다 | `PLAN_46` Phase 8 |
| 승격 게이트 연동 | 단일 소유자 = `PLAN_11` | `PLAN_11` |

#### D-2("본문 비노출")를 나중에 열려면 — 선행조건 7개 (현재 **0/7**)

프라이버시 검토가 만든 표다. 비범위 판단이 옳았음을 보여주는 근거이자, 이 결정을
**되돌릴 때 무엇이 먼저 와야 하는지**의 정본이다.

| # | 선행조건 | 상태 |
|---|---|---|
| 1 | `data_class`가 실제 판정에서 파생된다(하드코딩 아님) | ❌ |
| 2 | 테넌트 옵트아웃 공급자 | ✅ **Phase 0(P0.5)** |
| 3 | Langfuse 프로젝트 RBAC | ❌ EE 기능·라이선스 없음 → **D-5** |
| 4 | retention 강제 | ❌ EE 기능 → **D-6** |
| 5 | 파기 요청 경로 | ❌ append-only 트리거가 cascade까지 막는다 → **D-7** |
| 6 | 목적지 코드 보증 | ✅ **Phase 0(P0.3/P0.4)** |
| 7 | `_safe_ref` 화이트리스트 | ✅ **Phase 0(P0.1/P0.2)** |

### 0.3 교차 검토 반영 (2026-08-17) — 이 플랜의 개정 사항

독립 검토 5건(사실검증·적대적 비평·아키텍처·테스트 전략·보안/프라이버시)이 **REVISE**로
판정했고 필수 수정 22건을 냈다. 정본은 [`review_plan51_SYNTHESIS.md`](../audits/review_plan51_SYNTHESIS.md)다.
진단(무엇이 비어 있는가)은 유지되고, **처방(어떻게 채우는가)이 여러 곳에서 교체됐다.**

#### 구조를 바꾼 것 (7건)

| # | 원안 | 개정 | 왜 |
|---|---|---|---|
| 1 | — | 🚨 **Phase 0 신설** | 유출 축소는 관측 확대보다 먼저다. 관을 넓히기 전에 막을 수 있는 구멍을 닫는다 |
| 2 | Phase 1 계측 = `_fan_out` | **`SpanExporter` 래퍼** | 배치 전송 실패(401·타임아웃)는 `export()`가 `True`를 돌려준 **뒤** 워커 스레드에서 일어난다. `_fan_out`은 그것을 볼 수 없다 — 플랜 전체의 검증 수단이 작동하지 않았다 (X-4) |
| 3 | T3.8 선택지 A(합성 root) | **선택지 B(국소 `IdGenerator`)** | 실측: 같은 traceparent를 주면 계층이 아니라 **형제 N개**가 된다(dangling parent). `start_span`은 `span_id`를 받지 않는다. 기각 사유("전역 영향")도 틀렸다 — `set_tracer_provider` 호출 0건이라 provider 스코프다 (X-10) |
| 4 | T5.13 `_record_event` choke point | **`TracingModelGateway` 데코레이터** | `_record_event`는 성공 경로에서 **1회**만 호출된다(AST 전수) → 5단 순서를 낼 수 없다. 게다가 그 지점이 받는 것은 정제본이 아니라 **원문**이고 `entry`에 `actor_id`가 들어 있다 (X-6 · F-2) |
| 5 | Phase 4가 `driver.call`을 완료 신호로 | **매핑에서 제거** | `SPEC:1290`의 `driver.call` 필수 속성은 *외부 드라이버 호출*(endpoint class·retry·degraded)이다. "tick이 끝났다"에 붙이는 것은 **SPEC 위반**이고 Phase 6을 영구 실패로 만든다 (V-3) |
| 6 | T7.6 선택지 A(봉투 필드 추가) | **대안 D(투영 인자)** | `PLAN_29:433` — *"본 매핑은 투영일 뿐 **필드 추가/변경을 하지 않는다**"*. `to_langfuse_otlp_attributes(envelope, *, usage: ModelUsage \| None = None)` (V-2) |
| 7 | D-4 = `eval.sample` 제거 | **반전 — 유지** | `SPEC:1299` 필수 span 표 + `SPEC:1284`(*"PLAN_29는 SPEC을 대체하지 않는다"*) + DB `CHECK` + `test_trace_schema.py` 정확집합. 제거하면 어휘가 **DB 14/코드 13/SPEC 14**로 3분열한다 (V-1) |

#### 위계 정정

- **D-1은 열린 결정이 아니었다** — `SPEC:1288`이 `agent.run`에 total latency/tokens/cost를
  **MUST**로 요구한다. 사람 결정표에 올린 것이 위계 역전이었다. 결정표에서 내린다.
  부수적으로 T7.5의 *"`model.turn`에만 붙인다"* 도 불완전하다 — **합계는 `agent.run`이 소유**한다.
- `PLAN_29 §B:427`이 아직 `ls_provider`/`ls_model_name`(**LangSmith 방언**)을 사용량 매핑
  정본으로 적고 있다. LangSmith는 2026-08-15에 제거됐다 → Phase 7에서 함께 정정한다.

#### 신설 위험

- **R-10 카나리 승격 회귀** — `canary.py:323`이 `execution_mode='live'` run에
  `trajectory_coverage`를 호출하고 `trace_complete`가 `errors`/`successes`를 만들어
  `promote|hold|rollback`을 결정한다. **Phase 4만 적용하면** 완료 run이 `no_action`(3종)에서
  `sync_success`(9종)로 옮겨져 **전부 카나리 error**가 된다. §13의 *"Phase 4 잔여 영향: 없음"*
  은 거짓이었다. → Phase 4는 Phase 5 뒤, 그리고 매핑 수정과 함께여야 한다.

#### 앵커·수치 정정

| 원안 | 실제 |
|---|---|
| `policy_hook.py:756` = 게이트웨이 클래스 | `:756`은 `self.audit_sink.record(payload)`. 클래스는 `StaticToolPolicyGateway:394`, 필드 `:401`, executor `PolicyBoundExecutor:761`, Protocol은 `ports/tool_execution.py:124` |
| `DriveOutcome` 필드 3개 | `runtime/tick.py:26-32`, **4개**(`payload_ref` 포함) |
| `estimate_cost_krw` 위치 | `model_pricing.py:36` |
| `storeos.*` 19종 | **24종**(무조건 18 + 조건 6) |
| DB 왕복 "~4회" | **3 커넥션 / 9 statement**(첫 이벤트 4/12). 커넥션 풀이 **없다** → Phase 2 선결 |
| T4.3 근거 *"failed run은 `trace.persist`도 안 낸다"* | 거짓 — `_terminal`이 `failed`에도 `done=True`를 준다 |
| §16 검색어 `PLAN_43까지` | `PLAN_00 §1.1.1`은 이미 *"PLAN_50까지"* — 그 편집은 무효 |

#### 개정 Phase 순서

```
Phase 0 ✅  유출 축소 + 목적지 보증          (완료 2026-08-17)
Phase 1     싱크 실패 가시화 (SpanExporter 층) + SC-7 현존 위반 봉쇄
Phase 2     exporter 단일화 + 커넥션 풀 + run 스코프 캐시   (2~3h → 4~5h)
Phase 3S    traceparent 스파이크 (2h 타임박스)
Phase 3     trace 계층: 국소 IdGenerator + 시간 전달
Phase 5a    포트 + 게이트웨이 모델 span(데코레이터) + R-1 회귀 3종
Phase 5b    도구 span — 조립 지점 전수
Phase 5c    도너 도구 경계 tool.call 결정
Phase 4     드라이버 span — driver.call을 완료 신호에서 제거
Phase 6     커버리지 판정 — 도달 가능한 경로만
Phase 7     비용·토큰·지연(투영 인자) + readiness 3상태
```

---

## 0.5 Phase 0 — 유출 축소 + 목적지 보증 ✅ 완료 (2026-08-17)

**Goal**: 관을 넓히기 **전에** 오늘 열려 있는 구멍을 닫는다. 순수 축소이므로 단독 머지 가능.
**Status**: **Complete**

> 이 Phase는 원안에 없었다. 검토가 찾은 것은 *"계획이 PII 유출을 지시한다"* 였다 — §8이
> 발화 순서의 정답으로 지목한 `shadow_runtime.py:155-215`가 `payload_ref=output_ref`를 넘기고,
> `output_ref`는 `output_schema_ref=None`일 때 **모델 원문**이며(`gateway.py:918-919`),
> production에 그 경로가 실재한다(`mon03_dossier.py:162`). 그리고 그것을 막으려 둔 센서 셋
> (SC-8·T7.3·T5.9)이 **전부 통과했다** — T5.9의 성공 조건이 결함 있는 판별식 그 자체였기 때문이다.

### P0.1 ✅ `_safe_ref`를 화이트리스트로 뒤집는다 (F-1)

- [x] RED 측정 — 4/4 유출 형태가 **무변환 통과**함을 실측
      ```
      PASSTHRU '{"name":"hong","phone":"01012345678"}'
      PASSTHRU 'hong@example.com:010-1234-5678'
      PASSTHRU 'owner:sk-live-abcdefghijklmnop'
      PASSTHRU 'note:hong@example.com'
      ```
- [x] GREEN — `src/domain/services/observability.py`: `is_opaque_ref` / `has_ref_shape`
      - 규칙: `<namespace>:<body>` · namespace = 소문자 식별자 ≤32 · body = ASCII 토큰(콜론 허용) · 전체 ≤256 · PII 패턴 0
      - 🔑 **네임스페이스 열거를 하지 않는다** — 구조 규칙이다. 열거는 drift가 곧 결함이 된다(`[[grep-shaped-conclusions]]`)
      - 판별식 둘로 나눈 이유: 구조 위반(원문·버그)과 PII 적중(정상 ref 오탐)은 **대가가 다르다**
- [x] `runtime_trace._safe_ref` — 구조는 맞는데 PII로 해싱된 경우 **경고**를 남긴다(조인 단절이 조용하지 않게)
- [x] 테스트 `test/security/test_trace_ref_opacity.py` — **33 tests**
      - 유출 6형태 × 2(레코딩·판별식) · production ref **19종** 무해싱 통과 · 이중 해싱 없음
      - production ref 19종은 전부 `src/` 실코드에서 출처를 달았다 — 추측한 모양을 넣지 않았다

### P0.2 ✅ DB `CHECK`을 같은 규칙으로 좁힌다

- [x] `src/infrastructure/persistence/migrations/0079_trace_ref_opacity.sql`
      - `agent_trajectory_events` 5개 ref 컬럼 + `agent_trace_baselines.baseline_ref`
      - ⚠️ 테이블 이름은 `agent_trace_events`가 아니라 **`agent_trajectory_events`** 다.
        컬럼만 grep해서 이름을 추정했다가 마이그레이션이 죽었다(`[[grep-shaped-conclusions]]` 8번째)
      - `NOT VALID` — append-only 트리거가 UPDATE·DELETE를 거부하므로 기존 행 검증을 강제하면 **영구 실패**한다
      - **PII 검사는 DB에 넣지 않는다** — 오탐이 INSERT 실패가 되고 그건 tick을 죽인다(`tick.py:196-206` 무한 재시도)
- [x] 짝 센서 — 파이썬 정규식 문자열이 마이그레이션에 **6회** 등장(컬럼 수 하한). 한쪽만 고치면 실패한다
- [x] 실 Postgres 검증 `test/integration/test_trace_ref_opacity_pg.py` — 유출 4형태 `CheckViolation`, 정상 ref 통과, 제약 6개 이름으로 고정

### P0.3 ✅ OTLP 목적지 검증 (F-3 — self-host 강제가 코드에 0줄이었다)

- [x] RED 측정 — hosted endpoint가 **Basic 인증까지 받는다**:
      `_otlp_auth_headers('https://cloud.langfuse.com/api/public/otel')` → `Basic cGstbG...`
- [x] GREEN — `src/infrastructure/observability/trace_destination.py`(신규)
      | 검사 | 규칙 |
      |---|---|
      | 형식 | `http(s)` + 호스트 필수, 자격증명·쿼리·프래그먼트 금지 |
      | 벤더 SaaS | `cloud.langfuse.com`(+서브도메인) **거부 — allowlist로도 열리지 않는다** |
      | 평문 | 로컬 호스트 + 비-prod 에서만 |
      | allowlist | `STOREOS_TRACE_SINK_HOSTS` — **prod 필수**, 미설정이면 조립 실패 |
- [x] `build_trace_exporter`가 **인증 헤더를 붙이기 전에** 검증한다
- [x] `_trace_sink_configured()`가 같은 판정을 쓴다 — readiness가 "설정됨"이라고 답하는데 조립이 거부하면 롤아웃이 거짓 초록으로 통과한다
- [x] 배포 배선 — `LANGFUSE_OTLP_HOSTS` var + 필수 검증 루프 + runtime env.
      🔒 endpoint에서 호스트를 **파생하지 않는다** — 그러면 오타 난 endpoint가 자기를 허용한다
- [x] `.env.example` · `docs/HUMAN_ACTIONS.md` 정정(*"env 3개면 된다"* → allowlist 포함 4개)

### P0.4 ✅ hosted 도메인 문자열 센서

- [x] `src/` 전체에서 `cloud.langfuse.com` 0건 — **면제는 거부 목록 파일 하나**
      (면제가 늘면 센서가 그만큼 약해진다)

### P0.5 ✅ `tenant_trace_enabled` 공급자 (F-4)

- [x] RED — 3층(domain→publisher→exporter)을 관통하는 인자에 **production 공급자 0건**. 값을 넘기는 곳은 테스트 2개뿐
- [x] GREEN — `tenant_trace_enabled(policy.trace_retention_policy)`를 `_record_snapshot`이 공급
      - 새 포트 필드를 만들지 않았다 — `PolicySnapshot.trace_retention_policy`가 이미 운반자다(`policy.py:62`)
      - 기본값은 **허용**이다. 거부로 두면 정책 미기입 테넌트의 관측이 조용히 사라진다 — 다른 방향의 무음 실패
- [x] **M-1b 함께 수정** — `retention_class`가 정책이 아니라 상수였다. 생산자는 `"retention_class"` 키를 넣고 소비자는 `"runtime"`을 읽었다 → 상수(`TRACE_RETENTION_CLASS_KEY`) 공유
- [x] 테스트 `test/security/test_trace_tenant_optout.py`
      ⚠️ **처음엔 잘못된 이유로 통과했다** — 빌더 기본 `trace_policy_ref="tp1"`이 도메인 allowlist에
      없어 `prepare_trace_export`가 `ValueError`를 내고 `_fan_out`이 그걸 삼켰다. 실 정책 ref로
      교체해 export 다리가 실제로 열린 상태에서 옵트아웃을 검증한다(§3.1 센서 자기점검 적용)

### P0.6 ✅ 로컬 Langfuse — 차단이 아니었다

- [x] 실측: `storeos-langfuse-*` 6컨테이너가 **43시간째 가동 중**(`localhost:3001`).
      검토의 M-4("기동 고장, 차단 선결")와 제 메모리는 **낡은 정보**였다 — `HUMAN_ACTIONS.md`가 맞았다
- [x] **관통 스모크 실행** — 이 플랜에서 처음으로 실제로 돌았다:
      ```
      [1] 목적지 검증   accepted: http://localhost:3001/api/public/otel/v1/traces
                        refused:  cloud.langfuse.com(vendor-hosted) · http 원격(plaintext)
      [2] 인증 헤더     Authorization present: True
      [3] 동기 export   OtelTraceExporter.export -> True
      [4] Langfuse API  GET /api/public/traces → name=agent.run
                        storeos.run_id=smoke-run-p0 · storeos.payload_ref=sha256:aaa…
                        payload.redacted={"note":"smoke","email":"[REDACTED]"} · sessionId=s1
      ```
      🔑 **`export -> True`는 배달 증거가 아니다** — X-4가 경고한 그 값이다(HTTP 결과가 아니다).
      그래서 Langfuse API로 **반대편에서** 확인했다. Phase 1이 이 간극을 계측한다.
      부수 확인: `storeos.trace_id=tr1`(우리 값) vs Langfuse trace id `d030f5a6…`(무작위) —
      **SC-1 간극이 실재**하고 Phase 3이 소유한다.

### 품질 게이트 — Phase 0 ✅

- [x] TDD 준수 — RED를 **실측으로** 기록한 뒤 GREEN (P0.1 4/4 통과, P0.3 Basic 헤더)
- [x] `ruff check src test` — All checks passed
- [x] `ruff format --check src test scripts` — 1030 files already formatted
- [x] `mypy src` — Success: no issues found in 421 source files
- [x] `pytest -m security` — 전량 통과(신규 51 포함)
- [x] `pytest test/unit/deploy test/harness` — 282 통과(clean-arch·미러·workflow env parity 포함)
- [x] Clean Architecture — 판정은 domain, 목적지 정책은 infrastructure, 경계 위반 0
- [x] 관통 스모크 1회 — 위 P0.6
- [x] 순수 축소 확인 — 새로 나가는 필드 **0종**. 이 Phase는 나가는 것을 **줄이기만** 한다

---

## 1. 아키텍처 결정 (Clean Architecture)

### 1.1 레이어 매핑

| 레이어 | 이 플랜이 만지는 것 | 책임 |
|---|---|---|
| **Domain** | `ports/state_runtime.py` — `RuntimeTraceSink` Protocol 신설<br>`services/observability.py` — 속성 투영 확장(Phase 7) | 계약·어휘. 외부 의존 0 유지 |
| **Application** | 없음 (의도적) | — |
| **Infrastructure** | `observability/runtime_trace.py`(G2·G3)<br>`observability/otel_exporter.py`(G2 검증)<br>`model/gateway.py`(G1-b)<br>`kernel/policy_hook.py`(G1-b)<br>`composition.py`(G1-a·G4·G6·G7) | 어댑터·발화·조립 |
| **Presentation** | 없음 | — |

🔒 **도메인은 여전히 외부 의존 0이다.** `RuntimeTraceSink`는 Protocol(구조적 타이핑)이고
`ObservabilityEnvelope`·`RuntimeIdentity`처럼 stdlib만 쓴다.
`test/harness/test_clean_arch_boundaries.py`가 이를 강제한다.

### 1.2 핵심 설계 결정

| # | 결정 | 근거 | 대가 |
|---|---|---|---|
| **A-1** | 게이트웨이는 **`RuntimeTraceSink` Protocol**에만 의존한다 (구체 `ActiveRuntimeTracer` 금지) | `AuditSink`(`model_gateway.py:235`)가 이미 같은 문제를 같은 방식으로 풀었다. 패턴을 하나 더 만들지 않는다 | 포트 하나 추가 → 단일 PR 동기화 의무(§5) |
| **A-2** | traceparent는 **결정론적으로 파생**한다 (랜덤 생성 금지) | 재개(resume)·재시도에서 trace가 갈라지면 안 된다. `_span_id`가 이미 sha256 결정론을 쓴다 | 파생 규칙을 테스트로 고정해야 한다 |
| **A-3** | 트레이스 실패는 **절대 호출자 트랜잭션을 죽이지 않는다** | 관측은 텔레메트리다. `fail_closed=False`가 이미 그 판단이다 | 실패가 보이지 않으므로 **로깅이 필수 전제**(Phase 1이 먼저인 이유) |
| **A-4** | `model.turn`은 **정산(settle) 이후**에만 발화한다 | `_validate_envelope:296`이 `cost_ref` 없는 `model.turn`을 **예외**로 막는다 → §8 R-1 참조 |  발화 지점이 provider 호출 직후가 아니다 |
| **A-5** | span 발화는 **경계(gateway/driver)** 가 하고, 그래프 내부는 건드리지 않는다 | `test_langfuse_boundary.py`가 고정한 규약. 콜백을 달면 redaction을 우회한다 | 그래프 내부 세부는 관측되지 않는다(의도) |
| **A-6** | `ACTIVE_TRACE_BASELINE` **내용을 바꾸지 않는다**(Phase 1–6) | 이미 `revision=3`으로 **frozen**이다. 내용이 바뀌면 `register_baseline`이 기존 tenant에서 예외를 던진다 | 새 span 어휘 추가는 Phase 7에서 **ref 승번**과 함께 (§8 R-4) |
| **A-7** | 감사 sink와 트레이스 sink를 **합치지 않는다** | 감사는 법적 기록(보존·무결성), 트레이스는 운영 관측(샘플링·만료). 수명주기가 다르다 | 두 경로가 같은 지점에서 발화 → 순서 규약 필요 |

### 1.3 🔑 왜 게이트웨이에 트레이서를 다는가 (콜백이 아니라)

`test_langfuse_boundary.py`는 Langfuse `CallbackHandler`를 에이전트 트리에 다는 것을 금지한다.
이유는 **목적지가 아니라 경로**다 — 콜백은 그래프 내부에서 발화하므로 `trace_policy` 판정을
지나지 않는다.

이 플랜은 그 규약을 **위반하지 않고 오히려 완성한다**: 그 센서의 docstring이
*"트레이스는 `ModelGateway` 경계가 소유하고 OTLP로 나간다"* 고 선언하는데, 지금 그 경계에는
트레이서가 없다. Phase 5가 그 선언을 사실로 만든다.

---

## 2. 의존성

### 2.1 착수 전 선결

- [x] `PostgresTrajectoryStore` 실 PG 배선 — 완료
- [x] OTLP exporter + 인증 파생 — 완료
- [x] 배포 env(`LANGFUSE_OTLP_ENDPOINT`·`PUBLIC_KEY`·`SECRET_KEY`) — 완료
- [ ] **로컬 Langfuse 기동 확인** — `deploy/local/langfuse/compose.yaml` (Phase 1 검증에 필요)
- [ ] **사람 결정 D-1**(§9) — Phase 7 착수 전까지만 필요, Phase 1–6은 비차단

### 2.2 외부 패키지

신규 없음. `opentelemetry-*` · `psycopg` 기설치본 사용.
⚠️ 버전 확인은 **반드시 `uv run`** 으로 한다(맨 `python`은 다른 인터프리터일 수 있다 — 실측).

### 2.3 Phase 종속 그래프

```
Phase 0 ✅ (유출 축소·목적지 보증)  ← 순수 축소. 단독 머지 가능
   │
Phase 1 (G3 실패 가시화 — SpanExporter 층) + SC-7 현존 위반 봉쇄
   │      ← 독립. 이후 모든 Phase의 검증 수단
   ├─→ Phase 2 (G6 exporter 단일화 + 커넥션 풀 + run 스코프 캐시)
   │      │     ← 주입 가능해야 3·4·5를 테스트할 수 있다. 풀·캐시는 Phase 5 선결
   │      ├─→ Phase 3S (traceparent 스파이크, 2h 타임박스)
   │      │      └─→ Phase 3 (G2 국소 IdGenerator + 시간 전달)
   │      │             │
   │      └─────────────┴─→ Phase 5a (포트 + 게이트웨이 모델 span·데코레이터 + R-1 회귀)
   │                           └─→ Phase 5b (도구 span — 조립 지점 전수)
   │                                  └─→ Phase 5c (도너 도구 경계 tool.call 결정)
   │                                         └─→ Phase 4 (G1-a 드라이버 span)
   │                                                └─→ Phase 6 (G4 + G8)
   └───────────────────────────────────────────────────────────┴─→ Phase 7 (G5 + G7)
```

🔒 **Phase 3이 Phase 4보다 먼저인 이유**: 순서를 바꾸면 span만 늘고 전부 흩어져 도착해
진단이 더 어려워진다. 계층 없는 span 12개는 계층 없는 span 3개보다 **읽기 어렵다.**

🔒 **Phase 6이 Phase 5보다 뒤인 이유**: 지금 `validate_terminal`을 붙이면 **통과한다**
(false green). 이벤트가 3개면 terminal_path가 `no_action`으로 추론되고 `no_action`의 요구가
정확히 그 3개다. 먼저 붙이면 **결함을 코드로 고정**하게 된다.
아키텍처 검토는 근거를 **더 강하게** 봤다 — Phase 4가 `driver.call`을 내면 false green이
아니라 **영구 실패**다.

🔴 **Phase 4가 Phase 5 뒤로 간 이유**(개정, R-10): `canary.py:323`이 라이브 run에
`trajectory_coverage`를 호출하고 그 결과가 `promote|hold|rollback`을 만든다. Phase 4만
적용하면 완료 run이 `no_action`(3종)에서 `sync_success`(9종)로 옮겨져 **전부 카나리 error**가
된다. 매핑 수정(§0.3-5)과 Phase 5 완료가 함께 와야 한다.

🔴 **Phase 3S(스파이크)를 끼운 이유**: T3.8은 플랜이 스스로 "가장 까다롭다"고 표시한 곳이고,
원안의 선택지 A는 **실측으로 불가**했다. 결론을 먼저 사고 본 작업에 들어간다.

---

## 3. 테스트 전략

**TDD 원칙**: 테스트를 **먼저** 쓰고, 실패를 확인한 뒤 구현한다.

| 유형 | 대상 | 목표 |
|---|---|---|
| Unit | 발화 순서·traceparent 파생·실패 로깅·주입 짝 | ≥90% (관측 로직) |
| Integration | exporter 계층·PG trajectory·게이트웨이 seam | 임계 경로 |
| E2E (`test/e2e/`) | run 1건의 전체 궤적 + terminal 판정 | 주요 경로 |
| Harness (AST 센서) | 주입 짝 강제·어휘 정합 | 상시 GREEN |
| 관통 스모크 (수동) | 로컬 Langfuse 실 도착 | Phase별 1회 |

### 3.1 ⚠️ 센서 자기점검 규칙

각 Phase의 RED 테스트는 **현재 코드에서 반드시 실패해야 한다.**
실패하지 않으면 **그 테스트가 틀린 것**이다. 구현 전에 실패를 눈으로 확인하고 §12에 기록한다.

이 규칙이 필요한 이유: 이 플랜이 고치려는 결함들이 전부 "테스트가 통과하는데 기능이 없는"
형태다. 같은 함정에 다시 빠지지 않으려면 **RED를 먼저 본 증거**가 필요하다.

### 3.2 ⚠️ `pytest` 전체 GREEN은 완료가 아니다

현재 2,400+ 테스트가 전부 통과하면서도 이 갭들이 전부 살아 있다.
각 Phase의 **관통 스모크**(§11)가 유일한 실증이다.

---

## 4. Phase 1 — 싱크 실패를 보이게 한다 (G3) ✅ 완료 (2026-08-17)

**Goal**: 트레이스가 도착하지 않으면 **로그에 사유가 남는다.** + SC-7 현존 위반 봉쇄.
**Status**: **Complete**
**예상**: 2–3h · **독립** (다른 Phase 없이 단독 머지 가능)

> 🔴 **원안의 계측 지점이 틀렸다(X-4).** 아래 RED/GREEN 은 `_fan_out` 을 대상으로 썼는데,
> 실제 전송 실패는 그 지점에 **도달하지 않는다** — `BatchSpanProcessor` 가 span 을 큐에 넣고
> `True` 를 돌려주므로 401·타임아웃은 **워커 스레드**에서 일어난다. 계측을 `SpanExporter`
> 안쪽으로 옮겼다. 아래 §4-원안은 기록으로 남기고, **실제 구현은 §4.5** 다.

### 4.5 실제 구현 (개정본)

#### P1.A ✅ `CountingSpanExporter` — 계측을 `SpanExporter` 층으로

- [x] `src/infrastructure/observability/span_export_metrics.py`(신규)
      - `BatchSpanProcessor(CountingSpanExporter(OTLPSpanExporter(...)))` — 실 exporter 를 감싼다
      - 스레드 안전(워커가 쓰고 readiness 가 읽는다)
      - 로그 = `span_id`(조인 키) + 결과 코드 + 개수 + 예외 **타입 이름**
      - 🔒 **예외 객체를 로그에 넣지 않는다** — psycopg 예외 문자열에 컬럼 값이 실린다(M-6 실측)
- [x] `OtelTraceExporter.export_counts` — Phase 7 readiness 3상태의 입력
- [x] `build_trace_exporter` 배선
- [x] 테스트 `test/unit/observability/test_span_export_visibility.py` — 4 tests
      - **X-4 그 자체를 고정**: `sink.export(...) is True` **이면서** `counts.failed == 1`
      - 예외 던지는 exporter 격리 + 예외 본문 미노출
      - 성공 경로는 경고 0(신호가 묻히지 않게)
      - 세는 단위는 **span** 이다 — 빈 배치는 배달 증거가 아니다

#### P1.B ✅ SC-7 현존 위반 봉쇄 (X-1)

- [x] `ActiveRuntimeTracer.record_guarded` + `dropped_events`
      - `record` 계약은 **바꾸지 않았다** — 삼키면 게이트가 결함을 못 본다.
        특히 `register_baseline` 의 내용 불일치 raise 는 보호 장치다(A-6)
      - 봉쇄는 **관측이 부수 효과인 호출 지점**의 결정이다
- [x] tick 발화 3곳(`agent.run`·`agent.step`·`trace.persist`)을 `record_guarded` 로 교체
- [x] 짝 센서 — `build_agent_tick_driver` 의 `tracer.*` 호출이 **`record_guarded` 뿐**임을 AST 로 고정.
      호출자가 기억해야 하는 규약은 지켜지지 않는다(Phase 3~5에서 발화 지점이 늘어난다)
- [x] 테스트 `test/unit/observability/test_trace_record_is_not_fatal.py` — 5 tests
- [x] **outbox 경로는 이미 보호돼 있었다**(범위 확인, 전수). `record_outbox` 는 `trace_hook` 으로
      들어가고 `OutboxWorker.drain_traces`(`worker.py:712-724`)가 `try/except` 로 감싼 뒤
      `_mark_trace_failed(error_code=…)` 로 **내구 기록까지** 남긴다. 다른 두 호출 지점
      (`:307`·`:333`)도 그 함수를 지난다. → SC-7의 실제 공백은 tick 직접 발화 3곳뿐이었다

#### 관통 스모크 — Phase 1 (실 401/타임아웃 재현)

로컬 Langfuse에 **틀린 secret key**로 보냈다:

```
LOG ERROR   otlp.trace_exporter: Failed to export span batch code: None,
            reason: HTTPConnectionPool(host='localhost', port=3001): Read timed out
LOG WARNING span_export_metrics: trace span export failed: result=FAILURE spans=1
            span_ids=span-smoke-p1
counts before: SpanExportCounts(succeeded=0, failed=0)
OtelTraceExporter.export -> True        ← 호출부는 성공으로 본다
counts after : SpanExportCounts(succeeded=0, failed=1)
```

🔑 **두 줄이 같은 화면에 있다는 것이 이 Phase의 결론이다** — `export -> True` 와 `failed=1`.
원안의 계측 위치로는 아래쪽 줄이 존재하지 않았다.

⚠️ **부수 발견**: 틀린 키의 실패 모드는 깔끔한 401이 아니라 **10초 read timeout** 이었다.
즉 계측이 없으면 배치마다 10초를 조용히 태운다 — 401보다 더 안 보인다.

#### 품질 게이트 — Phase 1 (개정본) ✅

- [x] `ruff check src test` · `ruff format --check` · `mypy src`(422 files) 전부 통과
- [x] `pytest test/unit/observability` — 21 통과
- [x] 관통 스모크 1회 — 위 (실 싱크, 실 실패)
- [x] 짝 센서가 대상을 **찾는지** 확인(빈 열거로 통과하지 않는다 — `assert calls`)

---

### 4.9 원안 기록 (X-4 이전) — 참고용

> **왜 가장 먼저인가.** 지금은 무엇을 고쳐도 **도착했는지 알 방법이 없다.**
> Phase 2–7의 검증 수단을 먼저 만드는 것이다.
>
> 현재 상태: `_fan_out`이 `failures`를 모아 놓고 `fail_closed=False`(production 기본)면
> **그대로 버린다**(`runtime_trace.py:793-795`). 모듈 로거 `_log`(`:22`)는 **한 번도
> 사용되지 않는다** — 선언만 있는 죽은 로거다.
>
> 🔒 더 나쁜 갈래: `export()`가 `False`를 돌려주는 경우는 **`tracer is None`(= endpoint
> 미설정)** 뿐이다(`external_export`는 `_fan_out`이 앞에서 이미 검사했다). 즉
> **"싱크 없음"과 "싱크 정상"이 앱 관점에서 구분되지 않는다.**

### RED — 실패하는 테스트 먼저

- [ ] **T1.1** 싱크 예외 시 사유가 로그에 남는다
  - 파일: `test/unit/observability/test_runtime_trace_publisher.py` (확장)
  - 시나리오: `otel_exporter.export`가 `RuntimeError`를 던지는 fake → `caplog`에
    싱크 이름(`otel`)과 예외 타입이 남는다. **반환값은 정상**(트랜잭션 생존)
  - 기대: **FAIL** (현재 `failures`를 버린다)
- [ ] **T1.2** 싱크 미설정과 싱크 실패가 **다른 신호**다
  - 시나리오: `tracer=None` exporter → "미설정" 계열 1회 경고.
    실패하는 exporter → "실패" 계열 경고. 두 메시지가 구분 가능하다
  - 기대: **FAIL** (현재 둘 다 무음)
- [ ] **T1.3** 🔒 반복 실패가 로그를 폭주시키지 않는다
  - 시나리오: 동일 사유 100회 → 로그 레코드가 100건 미만(억제 동작)
  - 기대: **FAIL** (억제 로직 없음)
- [ ] **T1.4** 🔒 privacy 경계 예외도 로그에 남는다
  - 시나리오: `prepare_trace_export`가 `ValueError`(미상 policy) → `privacy:ValueError` 기록
  - 기대: **FAIL**
- [ ] **T1.5** 🚨 **트레이스 실패가 반환값을 바꾸지 않는다** (회귀 방지)
  - 마커: `@pytest.mark.security`
  - 시나리오: 모든 싱크가 죽어도 `TrajectoryAppendResult.created is True`
  - 기대: **PASS 예상** — 현재 동작을 **고정**하는 테스트다 (Phase 5에서 깨질 수 있다)

### GREEN — 최소 구현

- [ ] **T1.6** `RuntimeTracePublisher._fan_out`에 실패 로깅 추가
  - 파일: `src/infrastructure/observability/runtime_trace.py:759-795`
  - `failures`가 비지 않고 `not self._fail_closed` → `_log.warning`
  - 메시지에 포함: 실패 사유 목록 · `event_name` · `capability`
  - 🔒 **`tenant_id`·`run_id`는 로그에 넣지 않는다** — 로그는 redaction 경계 밖이다
- [ ] **T1.7** 억제 카운터 도입
  - 인스턴스 dict `{사유: 횟수}`. 1·10·100·1000번째만 기록(지수 백오프)
  - 🔒 무제한 증가 방지 — 사유 키는 유한 집합(`otel` · `otel:<ExcType>` · `privacy:<ExcType>`)
- [ ] **T1.8** "미설정" 신호 분리
  - `OtelTraceExporter`에 `configured` 속성(= `self._tracer is not None`) 노출
  - `RuntimeTracePublisher.__init__`에서 미설정이면 **기동 시 1회** `_log.info`
  - 🔒 매 이벤트마다 경고하지 않는다 — 개발 환경에서는 미설정이 정상이다

### REFACTOR

- [ ] **T1.9** 로그 메시지 문구를 한 곳(모듈 상수)으로 모은다
- [ ] **T1.10** `_fan_out`의 실패 수집 분기를 작은 헬퍼로 추출(Phase 5에서 sink가 늘 수 있다)

### 품질 게이트 — Phase 1

- [ ] RED→GREEN→REFACTOR 순서 준수 (T1.1–T1.5 **실패 확인 증거**를 §12에 기록)
- [ ] `ruff check src test` · `ruff format --check src test scripts` 통과
- [ ] `mypy src` 통과
- [ ] `uv run pytest -m "not awaiting_impl"` 전체 통과
- [ ] `uv run pytest -m security` 통과
- [ ] Clean Arch: domain 외부의존 0, application→infrastructure import 0
- [ ] 🔒 로그에 `tenant_id`·`run_id`·`actor_id`·payload 원문이 **없다**(육안 + 테스트)
- [ ] **관통 스모크**: 잘못된 `LANGFUSE_SECRET_KEY`로 `/tick` 1회 → 로그에 실패가 보인다

---

## 5. Phase 2 — exporter를 하나로 만든다 (G6)

**Goal**: 주입한 exporter가 **에이전트 경로에도** 적용되고, drain이 **모든** 버퍼를 비운다.
**Status**: ✅ **Complete** (2026-08-17) — exporter 단일화 · baseline 캐시 · 커넥션 풀
**예상**: 2–3h → **4–5h**(X-8로 범위 확대)

### 5.1 ✅ exporter 단일화 (완료)

- [x] RED — `_build_default_agent_driver` 가 `build_active_runtime_tracer(app_factory)` 를
      **인자 없이** 불러 `build_trace_exporter()` 가 env 를 다시 읽고 두 번째 provider 를 만들었다
- [x] GREEN — `_build_default_agent_driver(app_factory, *, tracer)` — **기본값 없는 필수 인자**.
      호출 지점에서 이미 만든 `runtime_tracer` 를 넘긴다
      > 기본값(`tracer=None` → fallback)을 두지 않은 이유: 그러면 잊었을 때 조용히 두 번째
      > provider 가 생긴다 — 방금 고친 결함과 **똑같은 형태**다(`[[hard-fail-default-needs-a-supplier]]`)
- [x] 테스트 2건(`test/unit/agents/test_tick_driver_composition.py`)
      - 주입한 트레이서가 그대로 닿는지(**identity** 비교) + 새로 만들면 `pytest.fail`
      - tracer 없이 조립하면 `TypeError`
- [x] 부수 수정 — fake tracer 2곳에 `record_guarded` 추가.
      🔒 `test_tick_driver_tracing.py` 의 대역은 **실물과 같은 봉쇄 의미**를 갖게 했다
      (그냥 `record` 로 위임하면 예외가 새서 실패 경로 테스트가 실물보다 관대해진다)
      ⚠️ 이 4건은 Phase 1 변경이 만든 RED 였고 **targeted run 에서는 안 보였다**
      (`test/unit/observability` 만 돌렸다) — 전체 스위트가 잡았다

### 5.2 ✅ run 스코프 baseline 캐시 (완료)

- [x] RED — 같은 run 이벤트 5건에 조회 **5회**
- [x] GREEN — `ActiveRuntimeTracer._baseline_ref` + LRU(`BASELINE_CACHE_MAX=256`)
      - 🔒 **`None` 은 캐시하지 않는다** — 첫 이벤트는 항상 `None`(행 없음)을 받아 fallback 으로
        떨어지는데 그것을 캐시하면 다른 baseline 으로 등록된 run 이 영원히 fallback 을 쓴다.
        캐시가 성능이 아니라 **의미**를 바꾸면 안 된다
      - 🔒 키에 `tenant_id` 포함 — `run_id` 만으로는 프로세스가 여러 테넌트 tick 을 도는
        상황에서 캐시가 **테넌트 경계를 넘는 통로**가 된다
      - 상한 있음 — 프로세스는 오래 살고 run 은 계속 새로 생긴다
- [x] 테스트 4건(`test/unit/observability/test_baseline_ref_cache.py`) — 조회 1회 · None 미캐시 ·
      테넌트 키 분리 · 상한 준수

### 5.3 ✅ 커넥션 풀

검토가 잰 실측(X-8): `_conn_factory`(`composition.py:1537-1543`)가 호출마다
`psycopg.connect(dsn)` 한다 — **풀이 없다.** ReAct recursion limit 60이면 run 하나가
150~200 커넥션을 새로 연다.

🔴 **이 세션에서 착수하지 않았다. 이유가 둘이고 둘 다 실측이다:**

1. `psycopg_pool` 은 설치돼 있지만(3.3.1) **`pyproject.toml` 에 선언이 없다** — 전이 의존이다.
   선언 없이 쓰면 상류가 의존을 바꿀 때 조용히 사라진다(이 레포가 `langsmith` 로 겪은 형태).
   선언 + `uv.lock` 갱신이 선행돼야 한다.
2. **컨텍스트 매니저 의미가 다르다.** 지금 팩토리는 `with self._connect() as conn` 에서
   커넥션을 **닫는다**. 풀의 `pool.connection()` 은 **반납**한다. `app_factory` 는 수십 개
   어댑터에 전달되므로, `with` 없이 쓰는 소비자가 하나라도 있으면 그곳이 조용히 깨진다 —
   **전수 확인 없이 바꾸면 안 된다**(`[[grep-shaped-conclusions]]`).

#### ✅ 선결 감사 완료 (2026-08-17) — 위험이 두 개 다 닫혀 있었다

풀링에서 무서운 것은 두 가지인데 **둘 다 이미 방어돼 있다.** 그래서 이 작업은
"위험한 리팩터"가 아니라 **선언 + 좁은 교체**다.

| 위험 | 실측 결과 |
|---|---|
| `with` 없이 팩토리를 호출하는 소비자 (풀에 반납되지 않는다) | 🔴 **감사 결론이 틀렸다.** `self._connect()` 267건은 전부 `with` 였으나 `conn = conn_factory()` 형태 **1건**(`_list_tenant_ids`)을 놓쳤다 — grep 제외 조건에 `= ` 를 넣어 증거를 지웠다(`[[grep-shaped-conclusions]]`). 전체 스위트가 잡았고 이제 **AST 센서**가 지킨다 |
| 🔒 **세션 GUC 누수 = cross-tenant** (재사용된 커넥션이 앞 차용자의 테넌트를 물고 있다) | **닫혀 있다.** `GucTenantScope.apply` 가 `set_config(..., true)` = **트랜잭션 로컬**이고 주석이 이유를 *"풀링 누수 방지"* 로 명시한다(`tenant_scope.py:33-35`). 레포가 풀링을 미리 예상했다 |

부수 확인: `is_local=true` 는 트랜잭션 안에서만 유효하므로 autocommit 커넥션에서는 no-op 이
된다 → GUC 미설정 → RLS 0행 = **fail-closed**(안전한 방향).

#### ✅ 구현 완료 (2026-08-17, 사용자 지시 "지금 진행")

- [x] `psycopg-pool>=3.2,<4` 를 `pyproject.toml` **직접 의존**으로 선언 + `uv.lock` 갱신
      (설치본 3.3.1은 전이 의존이었다 — 상류가 바꾸면 런타임이 죽는다)
- [x] `_conn_factory` → DSN당 풀 하나(`_CONNECTION_POOLS`), `pool.connection()` 반환
      - 반환값이 커넥션이 아니라 **컨텍스트 매니저**다. `with` 의미는 같고 종료가 **반납**이다
      - `min_size=0` — CLI·스크립트가 커넥션을 미리 열지 않는다
      - `STOREOS_DB_POOL_MAX`(10) · `STOREOS_DB_POOL_TIMEOUT_S`(30) 로 조절
- [x] `close_connection_pools()` 를 SIGTERM drain 에 배선 — **span flush 뒤**다(flush 가 커넥션을 쓴다)
- [x] 테스트 `test/integration/test_connection_pool_pg.py`(4) — 실 PG
      - 작동 · **같은 백엔드 재사용**(`pg_backend_pid()` 동일) · DSN당 풀 1개
      - 🔒 **테넌트 GUC 미누수** — 가정(트랜잭션 로컬)이 깨지면 cross-tenant 이므로 테스트로 고정
      > 이 파일이 필요한 이유: 픽스처(`app_conn_factory`)는 자기 팩토리를 만들어서
      > production `_conn_factory` 를 **한 번도 실행하지 않는다**(`[[wiring-exists-vs-wiring-runs]]`)
- [x] 센서가 잡은 것 2건 — `.env.example` 미문서 키(env parity 센서) · 주석 줄길이(ruff)

#### ⚠️ 아직 풀을 타지 않는 경로 (PLAN_51 범위 밖)

제품 API 서비스 **17곳**이 인라인 `lambda: psycopg.connect(dsn)` 으로 조립된다
(`composition.py` 의 manager·dashboard·finance·incidents 등). 커넥션 생성 경로가 **둘**이고
이 작업은 그중 하나(`_conn_factory`, tick·에이전트 경로)만 덮었다. 제품 표면 전수 확인이
따로 필요하므로 남겼다 — 별도 작업으로 분리한다.

#### 남은 작업

- [ ] `append_many` — 이벤트 배치 기록
- [ ] ⚠️ 락 메커니즘 검토 — 이벤트당 `graph_runs` 배타 락을 **별도 커넥션**으로 잡으면 교착

> **현재 상태.**
> ```python
> composition.py:2809   runtime_tracer = build_active_runtime_tracer(app_factory, trace_exporter=trace_exporter)   # 주입 사용
> composition.py:2434   tracer=build_active_runtime_tracer(app_factory)   # ← 미전달 → build_trace_exporter()가 env를 다시 읽음
> ```
> **결과 둘.** ① `create_app(trace_exporter=…)`로 주입한 exporter가 에이전트 경로에
> 적용되지 않는다 → 그 경로는 exporter 관점에서 **무검증 구간**이다.
> ② SIGTERM drain(`main.py:186-192`)은 `app.state.trace_exporter` **하나만** flush한다 →
> 에이전트가 만든 두 번째 provider 버퍼는 비워지지 않아 **scale-to-zero에서 span 유실**.
> drain을 넣은 이유가 정확히 그것이었다.
>
> `[[hard-fail-default-needs-a-supplier]]` — 옵션 인자를 안 넘기면 "미설정"이 아니라 **동작**이 된다.

### RED

- [ ] **T2.1** 주입한 exporter가 **에이전트 경로 span**을 받는다
  - 파일: `test/unit/test_composition.py` (확장)
  - 시나리오: in-memory exporter 주입 → 에이전트 driver 구동 → 그 exporter가 span을 받는다
  - 기대: **FAIL** (현재 별개 exporter로 간다)
- [ ] **T2.2** exporter 인스턴스가 **하나**다
  - 시나리오: 조립 후 tick runtime의 exporter와 에이전트 tracer의 exporter가 **동일 객체**
  - 기대: **FAIL**
- [ ] **T2.3** 🚨 **짝 센서** — `build_active_runtime_tracer` 호출 지점은 반드시 exporter를 넘긴다
  - 파일: `test/harness/test_observability_wiring.py` (**신규**)
  - 방식: **AST** 로 `src/` 전체에서 호출을 열거하고 `trace_exporter` 키워드 존재를 검사
  - ⚠️ **grep이 아니라 AST**로 한다 — `[[grep-shaped-conclusions]]`
  - ⚠️ **열거가 0건이면 공허하게 통과**한다 → 하한(`>= 2`)을 함께 assert (`[[refactor-blinds-the-sensor]]`)
  - 기대: **FAIL** (현재 1곳이 안 넘긴다)

### GREEN

- [ ] **T2.4** `_build_default_agent_driver` 시그니처 확장
  - 파일: `src/infrastructure/composition.py:2391`
  - `trace_exporter` (또는 조립된 `tracer`) 를 인자로 받아 `build_agent_tick_driver`에 전달
- [ ] **T2.5** 호출 지점에서 exporter를 넘긴다
  - `build_tick_runtime` 안에서 이미 만든 `runtime_tracer`를 **재사용**하는 것이 가장 단순하다
  - 🔒 `ActiveRuntimeTracer`는 상태(`_registered` set)를 가지므로 **공유가 오히려 이득**이다
    (baseline 재등록 DB 왕복이 줄어든다)
- [ ] **T2.6** drain이 단일 exporter를 비우는지 확인
  - `main.py:326` `_install_drain_handler(app, trace_exporter)` 는 그대로 — 이제 그 하나가 전부다

### REFACTOR

- [ ] **T2.7** `build_active_runtime_tracer`의 `trace_exporter=None` 기본값을 재검토
  - 🔒 기본값 제거가 이상적이나 테스트 호출부가 많다 → **센서(T2.3)로 짝을 강제**하는 편이 안전
  - 결정과 이유를 §12에 기록

### 품질 게이트 — Phase 2

- [ ] Phase 1 게이트 전부 재통과
- [ ] T2.3 센서가 **열거 하한**을 함께 검사한다(공허한 통과 방지)
- [ ] 🔒 SIGTERM drain 후 span 유실 0 — 통합테스트로 확인
- [ ] **관통 스모크**: `/tick` 후 SIGTERM → 마지막 span이 Langfuse에 도착한다

---

## 5.5 Phase 3S — traceparent 스파이크 ✅ 완료 (2026-08-17)

**Goal**: T3.8("가장 까다롭다"고 스스로 표시한 곳)의 **결론만 먼저 산다.** 2h 타임박스.
**Status**: **Complete** — 결론이 원안을 뒤집었다.
**측정 대상**: `opentelemetry-sdk 1.43.0`(설치본. 문서가 아니라 설치본이 근거다 — `AGENTS.md` §3)

### 선택지 A(합성 root) — **불가**

모든 span에 같은 traceparent를 주면 계층이 아니라 **형제 N개**가 된다. 부모로 지목한
span_id는 트레이스 안에 존재하지 않으므로 **dangling parent**다:

```
[1] extract(traceparent) 로 trace_id 지정      → 성공. 단 parent 가 None 이 아니다(진짜 root 아님)
[2] 같은 traceparent 로 span 3개               → 같은 trace ✓  전부 같은 부모 ✓  = 형제 3개
[4] 자식의 span_id 를 우리가 지정할 수 있는가   → **불가**. SDK 가 IdGenerator 로 만든다
```

진짜 부모-자식을 만들려면 root의 **실제 span_id**를 런타임에 알아야 하는데, 그것은
A-2(결정론 파생)와 양립하지 않는다 — 재시도 시 같은 값이 나와야 하기 때문이다.

🔒 **그리고 T3.1은 통과한다.** 즉 원안대로 하면 **테스트는 초록이고 목적은 미달**이었다.

### 선택지 B(국소 `IdGenerator`) — **동작 확인**

```
agent.run      trace=4bf92f35… span=aaaa…a1 parent=None      ← 진짜 root
model.turn     trace=4bf92f35… span=bbbb…b2 parent=aaaa…a1
trace.persist  trace=4bf92f35… span=cccc…c3 parent=aaaa…a1
단일 trace: True / root 정확히 1개: True / 자식 전부가 root 를 부모로: True
```

**기각 사유가 틀렸다.** 원안은 B를 *"전역 영향"* 으로 기각했는데:

- `set_tracer_provider` 호출이 레포 전수 **0건**이다 — 전역 provider를 쓰지 않는다
- `build_trace_exporter`가 **자기 provider만** 만든다
- 실측: `id_generator` 미지정 provider는 **오염되지 않았다**(다른 span_id를 받았다)

즉 `TracerProvider(id_generator=...)`는 **provider 스코프**다.

### 부수 확인 (T3.5·T3.6의 전제)

| 입력 | 결과 |
|---|---|
| all-zero trace_id | **무음으로 새 root** (예외 없음) |
| 깨진 traceparent(`"쓰레기"`) | **무음으로 새 root** (예외 없음) |

→ 잘못된 traceparent는 조용히 트레이스를 쪼갠다. 검증 없이 넘기면 안 된다.

### ⚠️ 계획에 없던 요구사항 하나

pinned 값이 generator **인스턴스 상태**다. 스레드 2개가 동시에 `start_span`하면 서로의 값을
집는다 → **`threading.local()` 또는 contextvar 필요.** Phase 3 구현에 포함한다.

### Phase 3 착수 조건 (스파이크 결론)

- [x] T3.8을 **선택지 B**로 확정 — 계획 문서의 "권장 = A"는 폐기
- [x] `IdGenerator`는 우리 provider에만 붙인다(전역 설정 금지 — 지금도 0건이므로 유지만 하면 된다)
- [x] pinned 상태는 **스레드 로컬**로 격리한다
- [x] traceparent 형식 검증을 발화 쪽에 둔다 — 깨진 값이 무음 root가 되는 것을 막는다

---

## 6. Phase 3 — trace 계층을 만든다 (G2)

**Goal**: 한 run의 span들이 **같은 trace 아래 계층**으로 도착한다.
**Status**: ✅ **Complete** (2026-08-17) — 실 Langfuse 에서 trace 1건·계층 확인
**예상**: 3–4h (스파이크로 불확실성 제거됨). ⚠️ 아래 원안의 "선택지 A 권장"은 **폐기**됐다

### 6.9 실제 구현 (개정본) ✅

| 층 | 산출물 |
|---|---|
| 도메인 | `otel_trace_hex` · `otel_span_hex` · `traceparent_for` · `TRACEPARENT_PATTERN` |
| 인프라 | `observability/pinned_ids.py` — `PinnedIdGenerator`(스레드 로컬, 소비형) |
| exporter | 발화 직전 pin → `start_span` → `finally: clear()` |
| 발화 | `_record_snapshot` 이 자식에게만 traceparent 를 싣는다(root 는 `None`) |
| 조립 | `TracerProvider(id_generator=…)` — **우리 provider 에만** |

- [x] 파생을 **도메인 단일 출처**로 뒀다 — exporter 와 발화 쪽이 각자 계산하면 어긋나는
      순간 형식 위반이고, 그 증상은 예외가 아니라 **무음 새 root** 다
- [x] pin 은 **소비형**이다 — 쓰고 지운다. 남기면 다음 span 이 같은 id 를 받아 트레이스가 깨진다
- [x] `finally: clear()` — 예외 경로에서 pin 이 남지 않게
- [x] 스레드 로컬(3S 부수 발견) — 워커와 요청 스레드가 같은 provider 를 쓴다
- [x] **끄는 쪽으로 안전** — generator 미배선이면 무작위로 떨어지고 export 는 계속된다

#### 테스트 (9건)

- `test_otel_id_derivation.py`(6) — 폭 불변식(32/16 hex) · 결정론 · all-zero 금지 ·
  propagator 수용 · 🔒 **raw 값으로 만든 헤더가 거부되는지**(회귀 방지)
- `test_trace_hierarchy.py`(3) — trace 1건 · root 정확히 1개 · 자식 전부가 그 root 를 부모로 ·
  재실행 시 id 동일(멱등) · pin 없이도 export 성립
  > 🔑 단언 대상은 `storeos.*` **속성이 아니라** `span.context.trace_id` / `span.parent` 다.
  > "traceparent 가 실렸다"만 보면 형식 위반이 통과한다 — 3S가 본 거짓 초록과 같은 형태

#### 관통 스모크 — Phase 3 (실 Langfuse)

`GET /api/public/traces/d70aa825be12951045bfd34f19a5fa35`:

```
trace d70aa825…  name=agent.run   spans=6
  agent.run                 parent=ROOT
  privacy.policy_decision   parent=agent.run
  redaction.apply           parent=agent.run
  model.turn                parent=agent.run
  output.sanitize           parent=agent.run
  trace.persist             parent=agent.run
root 개수: 1
```

§0의 *"보여야 하는 것"* 그림이 실제로 그렇게 나왔다. 이전은 span 3개가 **trace 3개**였다.

#### 품질 게이트 — Phase 3 ✅

- [x] `ruff check` · `ruff format --check`(1037) · `mypy src`(423) 통과
- [x] `pytest test/unit/observability` + trace 관련 integration 51건 통과
- [x] 관통 스모크 1회 — 반대편(Langfuse API)에서 계층 회수
- [x] ⚠️ **공유 DB 교란 1회 겪었다** — 백그라운드 full suite 와 동시 실행으로
      `tenants_pkey` UniqueViolation. 코드 결함이 아니었다. 스위트는 **동시 1개**만
      (`[[windows-loopback-splitbrain-20260718]]`)

### 🚨 6.0 착수 전 필수 — 폭이 맞지 않는다 (2026-08-17 실측)

우리 식별자를 traceparent 에 **그대로 넣으면 조용히 실패한다.** 실측:

```
our span_id  : 50c1bd6967739779e2a6d7e57664ee71   len 32   ← W3C span-id 는 16 hex(8바이트)
our trace_id : 'tr1' (빌더) / 'trace:<uuid>' (실경로)      ← W3C trace-id 는 32 hex(16바이트)

00-tr1-50c1bd6967739779-01  →  parent=None   ← **무음으로 새 root**. 계층 실패
```

즉 `identity.trace_id` 를 raw 로 쓰면 traceparent 가 형식 위반이라 propagator 가 **예외 없이**
버리고 새 trace 를 만든다. 그러면 T3.1(“traceparent 가 실려 나간다”)은 통과하고 SC-1(“trace
1건·계층”)은 미달이다 — Phase 3S가 선택지 A에서 본 것과 **같은 형태의 거짓 초록**이다.

**설계 계약(도메인이 소유한다 — 두 층이 같은 파생을 써야 한다):**

| 값 | 파생 | 폭 |
|---|---|---|
| OTel trace-id | `sha256(identity.trace_id)[:32]` | 32 hex |
| OTel span-id | 기존 `_span_id(...)` 의 **앞 16자** | 16 hex |
| root 여부 | `event_name == "agent.run"` → traceparent **없음**(진짜 root) + id 를 pin |
| 자식 | `00-{trace32}-{root_span16}-01` + 자기 span-id 를 pin |

- [ ] 파생 함수는 `src/domain/services/observability.py` 에 둔다 — exporter 와 발화 쪽이
      **같은 함수**를 써야 한다. 각자 계산하면 어긋나는 순간 무음 새 root 다
- [ ] traceparent 형식 검증을 발화 쪽에 둔다(정규식) — 깨진 값이 조용히 새 trace 가 되는 것을 막는다
- [ ] pinned id 는 `threading.local()` 로 격리(3S 부수 발견)
- [ ] RED 는 **`parent is not None` + 단일 trace_id + root 정확히 1개**를 단언한다.
      "traceparent 가 있다"만 보면 안 된다

> **현재 상태.** `_record_snapshot`이 `traceparent=None`으로 고정하고
> (`runtime_trace.py:941`), exporter는 traceparent가 있을 때만 context를 복원한다
> (`otel_exporter.py:55-60`). `None`이면 `start_span(context=None)` → **새 root span**.
>
> `storeos.trace_id`·`storeos.parent_span_id`는 **문자열 속성**일 뿐이다.
> Langfuse(및 모든 OTLP 백엔드)는 **OTel span context**로 trace를 묶는다.
>
> 🔑 **exporter는 이미 이 기능을 지원한다** — `test_export_links_valid_traceparent_context`
> (`test/integration/test_otel_exporter.py:91-101`)가 고정하고 있다. **공급자만 없다.**

### RED

- [ ] **T3.1** 한 run의 span들이 **같은 OTel trace_id**를 갖는다
  - 파일: `test/integration/test_otel_exporter.py` (확장) + `test/integration/` 신규
  - 시나리오: 같은 `RuntimeIdentity`로 3개 이벤트 발화 → `span.context.trace_id` 3개가 동일
  - 기대: **FAIL** (현재 전부 다르다)
- [ ] **T3.2** `agent.run`이 root이고 나머지가 그 자식이다
  - 시나리오: `agent.run`의 `span.parent is None`, 나머지의 `parent.span_id == agent.run의 span_id`
  - 기대: **FAIL**
- [ ] **T3.3** 🔒 파생이 **결정론적**이다
  - 시나리오: 같은 identity·logical_key로 두 번 → 동일한 traceparent 문자열
  - 이유: 재개(resume)·프로세스 재시작에서 trace가 갈라지면 안 된다
  - 기대: **FAIL**
- [ ] **T3.4** 🔒 파생 값이 **W3C 규격**을 만족한다
  - 시나리오: `00-<32 hex>-<16 hex>-01` 형식, trace_id·span_id가 **all-zero가 아니다**
  - 이유: OTel은 all-zero id를 invalid로 보고 **조용히 무시**한다 → 다시 root span이 된다
  - 기대: **FAIL**
- [ ] **T3.5** 🚨 잘못된 traceparent가 **조용히 root로 떨어지지 않는다**
  - 마커: `@pytest.mark.security`
  - 시나리오: 형식이 깨진 traceparent → 예외 또는 경고. 무음 root 생성 금지
  - 이유: 이 결함의 **재발 형태**가 정확히 그것이다 — 무음 실패
  - 기대: **FAIL** (현재 `extract()`가 조용히 빈 context를 준다)

### GREEN

- [ ] **T3.6** 결정론적 traceparent 파생 함수
  - 파일: `src/infrastructure/observability/runtime_trace.py`
  - 규칙(테스트로 고정):
    - `trace_id(32 hex)` = `sha256(identity.trace_id)[:32]`
    - `parent_span_id(16 hex)` = `_span_id(identity, "run:start")[:16]`
    - flags = `01` (sampled)
  - 🔒 all-zero 방지: 파생 결과가 all-zero면 고정 대체값 사용(발생 확률 무시 가능하나 **무음 실패 지점**이므로 막는다)
  - ⚠️ `identity.trace_id`를 그대로 쓰지 않는다 — UUID 문자열은 32 hex가 아니다(하이픈 포함)
- [ ] **T3.7** `_record_snapshot`이 traceparent를 채운다
  - 파일: `runtime_trace.py:937-973`
  - `agent.run` 이벤트: traceparent **없음**(자기가 root) — 대신 exporter가 root span 생성 시
    파생 trace_id를 쓰도록 처리 필요 → **T3.8**
  - 나머지 이벤트: 파생 traceparent(부모 = `agent.run`의 span)
- [ ] **T3.8** root span도 파생 trace_id를 쓰게 한다
  - ⚠️ 이것이 이 Phase의 **가장 까다로운 부분**이다. OTel `start_span`은 부모 context가 없으면
    trace_id를 **자기가 생성**한다 — 우리가 지정할 수 없다.
  - 선택지 A: `agent.run`에도 traceparent를 주되 부모를 자신으로 두지 않고 **합성 root**를 만든다
    (trace_id는 파생값, parent_span_id는 별도 합성값) → 모든 span이 균일하게 자식이 된다
  - 선택지 B: OTel `IdGenerator`를 커스터마이즈한다 → 전역 영향, 권장하지 않음
  - **권장 = A.** 단순하고 국소적이다. 결정과 근거를 §12에 기록
- [ ] **T3.9** traceparent 형식 검증
  - `_validate_envelope`(`runtime_trace.py:266`)에 형식 검사 추가
  - 🔒 계약 변경이므로 `test/unit/domain/test_runtime_contracts.py` 동기화 (§HARNESS_PROTOCOL 5)

### REFACTOR

- [ ] **T3.10** 파생 규칙을 모듈 상수 + 순수 함수로 분리(단위 테스트 용이)
- [ ] **T3.11** exporter의 무음 fallback 제거 후 문서 주석 갱신

### 품질 게이트 — Phase 3

- [ ] Phase 1–2 게이트 전부 재통과
- [ ] 🔒 재개(resume) 시나리오에서 trace가 갈라지지 않는다 — 통합테스트
- [ ] 계약 변경(`_validate_envelope`) 단일 PR 동기화 확인
- [ ] **관통 스모크**: `/tick` 1회 → Langfuse UI에서 **trace 1건에 span 3개가 계층으로** 보인다
      (이것이 SC-1의 첫 실증이다)

---

## 7. Phase 4 — 드라이버 결과를 span으로 (G1-a)

**Goal**: 승인·실행·실패가 관측에 남는다.
**Status**: Pending
**예상**: 3–4h

> **왜 이것이 먼저인가.** `AgentGraphDriver`는 이미 결과를 **완전히 알고 있다** —
> `DriveOutcome(done, event_name, termination_reason)`(`tick_driver.py:69-119`). 호출자
> (`composition.py:2332-2345`)가 그 `outcome`을 손에 쥐고 있으면서 `trace.persist`만
> 기록한다. **한 함수 안에서, 이미 있는 값으로** 4종 span을 더 낼 수 있다.
>
> 비용 대비 관측 이득이 가장 크다.

### 매핑 표 (구현 정본)

🔴 **아래 원안 표의 둘째 줄이 SPEC 위반이었다** — 개정본은 그 아래 §7.5다.

| `DriveOutcome` | span | 근거 |
|---|---|---|
| `termination_reason="waiting_approval"` (`agent.waiting`·`agent.interrupted`) | `approval.gate` | HITL 대기 진입 |
| ~~`done=True, termination_reason="completed"`~~ | ~~`driver.call` → `trace.persist`~~ | **폐기**(V-3·R-10) |
| `done=True, termination_reason="failed"` | `guardrail.block` → `trace.persist` | 실패 종결 |
| `done=False, termination_reason="running"` | (없음) | 🔒 아직 도는 run에 종결 이벤트를 찍지 않는다 |
| 승인 후 재개 성공 | `approval.gate` → `driver.call` | `resume_approve` 경로 |
| 승인 거부 | `approval.gate` | `resume_reject` 경로 |

⚠️ **`resume_approve`/`resume_reject` 경로의 baseline은 `agent.step`을 요구하지 않는다**
(`runtime_trace.py:105-106`). 현재 드라이버는 재개에서도 `agent.step`을 낸다 — 여분 이벤트는
커버리지를 깨지 않지만(순서 부분수열 매칭), Phase 6에서 경로 추론과 함께 재확인한다.

### RED

- [ ] **T4.1** 승인 대기 run이 `approval.gate`를 낸다
  - 파일: `test/unit/agents/test_tick_driver_tracing.py` (확장)
  - 기대: **FAIL**
- [ ] **T4.2** 완료 run이 `driver.call` → `trace.persist` 순서로 낸다
  - 기대: **FAIL**
- [ ] **T4.3** 실패 run이 `guardrail.block` → `trace.persist`를 낸다
  - 기대: **FAIL** (현재 실패 run은 `trace.persist`조차 내지 않는다 — `outcome.done` 분기)
- [ ] **T4.4** 🔒 진행 중(`running`) run은 종결 이벤트를 **내지 않는다**
  - 이유: 기존 주석(`composition.py:2340-2343`)이 지키던 불변식. 회귀 방지
  - 기대: **PASS 예상** — 현재 동작 고정
- [ ] **T4.5** 🚨 노드 예외로 죽어도 착수 흔적(`agent.run`)이 남는다
  - 마커: `@pytest.mark.security`
  - 기대: **PASS 예상** — 기존 테스트(`test_the_run_event_comes_before_the_graph_moves`) 유지

### GREEN

- [ ] **T4.6** `build_agent_tick_driver` 내부에 outcome→span 매핑 추가
  - 파일: `src/infrastructure/composition.py:2332-2345`
  - 위 매핑 표를 그대로 구현
  - 🔒 `trace.persist`는 **종결일 때만** — 기존 불변식 유지
- [ ] **T4.7** 실패 경로에도 종결 이벤트를 낸다
  - ⚠️ 현재 `outcome.done`이 True인 `failed`에서도 `trace.persist`가 나가지 **않는다**
    (`if outcome.done:` 안에 있으므로 나간다 — 재확인 필요). 테스트로 확정한다
- [ ] **T4.8** 예외(`AgentNodeFailure`) 경로 처리
  - `try/finally`로 예외 시에도 `guardrail.block` + `trace.persist`를 남길지 결정
  - 🔒 결정 기준: **run이 끝났는가**. 예외로 tick이 죽어도 run은 다음 tick이 재개할 수 있다 →
    종결 이벤트를 찍으면 안 된다. **찍지 않는 쪽을 권장**하고 이유를 §12에 기록

### REFACTOR

- [ ] **T4.9** 매핑을 모듈 상수 dict로 추출 — 표와 코드가 한 곳에서 대응되게
- [ ] **T4.10** `composition.py`의 driver 조립 함수가 길어진다 → span 발화를 작은 헬퍼로 분리

### 품질 게이트 — Phase 4

- [ ] Phase 1–3 게이트 전부 재통과
- [ ] 🔒 진행 중 run에 종결 이벤트가 없다(T4.4)
- [ ] **관통 스모크**: 승인 필요한 run → Langfuse에 `approval.gate`가 보인다

---

## 8. Phase 5 — 게이트웨이·도구 경계를 관측한다 (G1-b)

**Goal**: 모델 호출과 도구 호출이 관측에 남는다.
**Status**: Pending
**예상**: 5–7h · **이 플랜에서 가장 큰 Phase**

> **현재 상태.** `StaticModelGateway`(`gateway.py:552`)에는 트레이서 주입 자체가 없다.
> `audit_sink`(`:564`)만 있다. `ToolPolicyGateway`(`policy_hook.py:756`)도 마찬가지다.
>
> 🔑 **발화 순서의 정답이 레포에 이미 있다** — `shadow_runtime.py:155-215`.
> 그림자 경로가 production 경로보다 관측이 풍부한 상태다. 그 순서를 실경로로 옮기는 일이다.

### 🚨 R-1 — 이 Phase의 가장 큰 위험 (먼저 읽을 것)

`_validate_envelope`(`runtime_trace.py:296`)는 **`cost_ref` 없는 `model.turn`을 예외로 막는다**:

```python
if envelope.event_name == "model.turn" and envelope.cost_ref is None:
    raise ValueError("model.turn requires a durable cost_ref")
```

그리고 이 검증은 `append_next` → `publish_next` 경로에서 **`_fan_out`의 try 바깥**에 있다.
즉 **호출자에게 예외가 그대로 올라간다.**

`model_cost_ref`(`:873`)는 production에서 원장 행이 `status='settled'`이고
`actual_cost_krw IS NOT NULL`일 때만 ref를 준다. 정산 전에 `model.turn`을 발화하면:

**모델 호출이 관측 때문에 실패한다.** SC-7 위반이자, 이 플랜이 만들 수 있는 최악의 결과다.

**대응(반드시 전부):**
1. **A-4 준수** — `model.turn`은 정산 **이후** 발화 지점에서만 낸다
2. 게이트웨이의 트레이스 호출을 **전부 `try/except`로 감싼다** — 관측 예외가 모델 경로로 새지 않는다
3. 삼킨 예외는 **Phase 1의 로깅으로 반드시 남긴다** (무음 금지)
4. `cost_ref`가 `None`이면 `model.turn`을 **발화하지 않고 경고**한다 (예외를 유발하지 않는다)
5. T5.9 회귀 테스트로 고정한다

### RED

- [ ] **T5.1** `RuntimeTraceSink` 포트 계약 sentinel
  - 파일: `test/unit/domain/test_runtime_contracts.py` (확장, 마커 없음 — 상시 GREEN 대상)
  - 시나리오: Protocol이 존재하고 `record_run(...)` 시그니처를 갖는다
  - 기대: **FAIL**
- [ ] **T5.2** 게이트웨이가 privacy→redaction→model.turn→sanitize→eval 순서를 낸다
  - 파일: `test/unit/model/test_gateway_tracing.py` (**신규**)
  - 시나리오: fake trace sink 주입 → `complete()` 1회 → 순서 검증
  - 🔑 기대 순서의 정본 = `MODEL_TRACE_EVENT_ORDER`(`observability.py:34-41`) — 이미 있다.
    `has_model_trace_event_order()` 헬퍼도 이미 있다. **그것으로 검증한다**
  - 기대: **FAIL**
- [ ] **T5.3** BLOCK 결정이 `guardrail.block`을 낸다
  - 시나리오: `ModelDecision.BLOCK` 유발 → `guardrail.block` 1건
  - 기대: **FAIL**
- [ ] **T5.4** `REDACT_AND_EXECUTE`가 `redaction.apply`를 낸다
  - 기대: **FAIL**
- [ ] **T5.5** 도구 호출이 `tool.call`을 낸다
  - 파일: `test/unit/kernel/test_policy_hook_tracing.py` (**신규**)
  - 기대: **FAIL**
- [ ] **T5.6** 도구 거부가 `tool.call` → `guardrail.block`을 낸다
  - 기대: **FAIL**
- [ ] **T5.7** 🚨 **`cost_ref` 없으면 `model.turn`을 내지 않는다** (R-1 대응)
  - 마커: `@pytest.mark.security`
  - 시나리오: `model_cost_ref`가 `None` → `model.turn` 미발화 + 경고 로그. **예외 없음**
  - 기대: **FAIL**
- [ ] **T5.8** 🚨 **트레이스 예외가 모델 호출을 죽이지 않는다** (R-1 대응)
  - 마커: `@pytest.mark.security`
  - 시나리오: trace sink가 모든 호출에서 예외 → `complete()`는 **정상 결과**를 반환하고
    로그에 사유가 남는다
  - 기대: **FAIL**
- [ ] **T5.9** 🚨 **본문이 나가지 않는다** (SC-8)
  - 마커: `@pytest.mark.security`
  - 시나리오: `raw_payload`에 PII를 넣고 호출 → 발화된 봉투의 `payload_ref`가
    **ref 형태**(`_safe_ref` 규약: `:` 포함, 공백 없음)이고 원문이 아니다
  - 기대: **FAIL** (구현 전이므로 발화 자체가 없다 — 구현 후 반드시 통과해야 한다)
- [ ] **T5.10** 🚨 **주입 짝 센서** — production 게이트웨이 조립은 trace sink를 넘긴다
  - 파일: `test/harness/test_observability_wiring.py` (Phase 2에서 만든 파일에 추가)
  - 방식: AST. 열거 하한 함께 검사
  - 기대: **FAIL**

### GREEN

- [ ] **T5.11** `RuntimeTraceSink` Protocol 신설
  - 파일: `src/domain/interfaces/ports/state_runtime.py` (`ObservabilityEnvelope` 옆)
  - `AuditSink`(`model_gateway.py:235`) 패턴을 그대로 미러
  - `__init__.py` 재수출
  - 🔒 **단일 PR 동기화**(HARNESS_PROTOCOL §5): 포트 + `test_runtime_contracts.py` + `TESTING.md`
- [ ] **T5.12** `StaticModelGateway`에 `trace_sink` 필드 추가
  - 파일: `src/infrastructure/model/gateway.py:552-566`
  - `trace_sink: RuntimeTraceSink | None = None` — `audit_sink`와 같은 모양
  - ⚠️ 기본값 `None`은 "미설정이 동작이 된다"는 함정이지만, 테스트·평가 조립부가 많아
    제거가 비현실적이다 → **T5.10 센서로 production 짝을 강제**한다
- [ ] **T5.13** 발화 지점 배선
  - `_decide` 결과 직후 → `privacy.policy_decision`
  - `REDACT_AND_EXECUTE` 분기 → `redaction.apply`
  - **정산 이후** → `model.turn`(+`cost_ref`)
  - 응답 정제 후 → `output.sanitize`
  - `_with_sampling_envelope`(`:1432`) → `eval.sample_decision`
  - `ModelDecision.BLOCK` 모든 분기 → `guardrail.block`
  - 🔑 `_record_event`(`:987`)가 이미 **모든 결정이 지나는 단일 choke point**다.
    가능하면 거기 한 곳에서 매핑한다 — 발화 지점을 20곳에 흩지 않는다
- [ ] **T5.14** run 식별자 확보
  - `ModelRequest.identity: RuntimeIdentity`(`model_gateway.py:64`)에 `run_id`·`tenant_id`가 있다
  - → `ActiveRuntimeTracer.record_run(run_id, tenant_id, ...)`(`:844`)를 쓴다
  - ⚠️ **성능**: `record_run`은 매 호출마다 `run_store.load()` + `baseline_ref_for_run()` +
    `append_next()`(SELECT FOR UPDATE 포함) → 이벤트당 **약 4회 DB 왕복**. §10 R-2 참조
- [ ] **T5.15** `ToolPolicyGateway`에 같은 seam
  - 파일: `src/infrastructure/kernel/policy_hook.py:756` 주변
  - 허용 → `tool.call` · 거부 → `tool.call` + `guardrail.block`
- [ ] **T5.16** 전 발화를 `try/except`로 감싸고 실패는 Phase 1 로깅으로 (R-1 #2·#3)
- [ ] **T5.17** composition에서 두 게이트웨이에 trace sink 주입

### REFACTOR

- [ ] **T5.18** 게이트웨이의 span 매핑을 별도 모듈(`model/gateway_tracing.py`)로 분리
  - 이유: `gateway.py`는 이미 1,400+ 줄이다. 관측을 섞으면 읽기 어려워진다
- [ ] **T5.19** `shadow_runtime.py`와 발화 순서 로직 중복 제거 검토
  - ⚠️ 성급한 통합 금지 — 그림자 경로는 dry-run 규약(`tool.call` 뒤 항상 `guardrail.block`)이
    달라 무리하게 합치면 둘 다 틀어진다. **하지 않는 결정**도 §12에 기록

### 품질 게이트 — Phase 5

- [ ] Phase 1–4 게이트 전부 재통과
- [ ] 🚨 **R-1 회귀 3종(T5.7·T5.8·T5.9) 전부 통과**
- [ ] `uv run pytest -m security` 통과
- [ ] 계약 변경 단일 PR 동기화 확인(포트 + sentinel + `TESTING.md`)
- [ ] Clean Arch: 게이트웨이가 **구체 tracer가 아니라 Protocol**에 의존한다
- [ ] `test/harness/test_langfuse_boundary.py` **여전히 GREEN** (콜백을 달지 않았다는 증거)
- [ ] 성능: 실 PG 통합테스트에서 run당 추가 지연 측정·기록 (§10 R-2)
- [ ] **관통 스모크**: 모델을 호출한 run → Langfuse에 `model.turn`이 보인다

---

## 7.5 Phase 4 — 드라이버 span (개정본) ✅ 완료 (2026-08-17)

**Status**: **Complete** — 핵심은 span 을 **더 내는 것이 아니라 하나를 빼는 것**이었다.

### 🚨 `driver.call` 을 완료 신호에서 제거했다

`SPEC:1290` 의 `driver.call` 필수 속성은 driver name·external endpoint class·retry count·
degraded-mode·latency 다 — **외부 드라이버 호출**을 뜻한다. "tick 이 끝났다" 에 붙이는 것은
SPEC 위반이고, 대가가 구체적이다: `canary.py:323` 이 라이브 run 에 `trajectory_coverage` 를
호출하고 그 결과가 `promote|hold|rollback` 을 만드는데, 완료 run 이 `sync_success`(9종 요구)로
분류되면 **전부 카나리 error** 가 된다(R-10).

### 실측 — 에이전트 run 은 `driver.call` 을 낼 수 없고, 낼 필요도 없다

| 확인 | 결과 |
|---|---|
| 외부 드라이버 경계 | `BaseDriver.call` **하나** — 이미 attempts·degraded·latency 를 `DriverObservation` 으로 기록한다 |
| 그 호출자 | `ingest_bizinfo_grants`·`run_source_watch` = **배치 경로**. 전역 행이고 **run 컨텍스트가 없다**(`batch_env.py:5`) |
| `DriverResult`·`DriverObservation` 소비처 | **0건** — 생산만 되고 아무도 읽지 않는다 |

즉 에이전트 run 은 구조적으로 외부 드라이버를 부르지 않는다(이미 적재된 카탈로그를 읽는다).
그리고 **커버리지 추론이 이미 그 경우를 처리한다**(`runtime_trace.py:232-233`):
`model.turn` 이 있고 `driver.call` 이 없으면 → **`model_no_action`**.

그 baseline 7종은 `agent.run` + Phase 5a 의 5종 + `trace.persist` 와 **정확히 일치한다.**
즉 원안이 `driver.call` 을 억지로 넣은 이유(=`sync_success` 를 만족시키려는 것)가 애초에
불필요했다. 도구를 쓴 run 의 여분 `tool.call` 은 부분수열 매칭이라 커버리지를 깨지 않는다.

### 채운 것 — 종결 어휘를 **종료 사유**에 맞춘다

`_terminal` 이 실패에도 `done=True` 를 주므로(X-3) `trace.persist` 만 보면 실패 run 이 성공
경로로 읽힌다. 그래서:

| 종료 | 발화 |
|---|---|
| `termination_reason="failed"` | **`guardrail.block`** → `trace.persist` |
| `done=False`(승인 대기) | **`approval.gate`**, `trace.persist` 없음 |
| `completed` | `trace.persist` |

`approval.gate` 는 `ACTIVE_TRACE_BASELINE["interrupt"]` 가 요구한다 — 없으면 대기 run 의
커버리지가 **영구 미달**이고 왜 멈췄는지 트레이스에서 읽을 수 없다(SC-4).

### 테스트 3건 (`test_tick_driver_tracing.py`)

- 승인 대기 → `approval.gate` 있고 **`trace.persist` 없다**(아직 도는 run)
- 실패 종결 → `guardrail.block` 이 `trace.persist` **앞에**
- 🔒 완료 → **`driver.call` 을 내지 않는다**(회귀 방지 — 이 span 을 다시 넣으면 카나리가 깨진다)

---

## 8.5 Phase 5a — 게이트웨이 모델 span ✅ 완료 (2026-08-17)

**Goal**: 모델 경계가 `MODEL_TRACE_EVENT_ORDER` 앞 5단을 낸다. **게이트웨이 본문은 0줄 변경.**
**Status**: **Complete**

### 무엇을 만들었나

`src/infrastructure/observability/tracing_gateway.py` — `TracingModelGateway`,
`ModelGatewayPort` 를 감싸는 데코레이터.

원안의 `_record_event` choke point 는 **철회**했다(§0.3-4). 그 지점은 성공 경로에서 1회만
불리고(5단 순서 불가), 받는 것이 정제본이 아니라 **원문**이며 감사 `entry` 에 `actor_id` 가
이미 들어 있다 — 가장 짧은 구현이 가장 위험한 구현이었다.

| 항목 | 결정 |
|---|---|
| 발화 | `record_guarded` **만** 쓴다(Phase 1) — 관측이 모델 호출을 죽이지 않는다 |
| `payload_ref` | `output_ref` 를 **경계에서 해싱**한다(`model-output:sha256:…`) |
| `cost_ref` 없음 | `model.turn` 을 **내지 않고** `guardrail.block` 으로 흔적을 남긴다 |
| 모델 실패 | **삼키지 않는다** — 흔적만 남기고 그대로 올린다 |
| `embed` | 위임만 한다 — 임베딩은 텍스트 생성 경로가 아니므로 `model.turn` 어휘를 쓰지 않는다 |

🔒 **왜 경계에서 해싱하나(D-7 제약)**: `ModelResult.output_ref` 는 `output_schema_ref` 가
없으면 **모델 원문**이다. D-7("ref 만 남기면 충분")의 전제가 관측에 원문이 없다는 것이므로,
`_safe_ref` 가 발화 쪽에서 한 번 더 걸러 주더라도 **경계에서 먼저 좁힌다**. 이미 ref 모양이어도
해싱한다 — "이건 ref 겠지" 를 판정하는 순간 Phase 0이 닫은 통과형 분기가 다시 생긴다.

### 조립 — run 스코프로 감싼다

게이트웨이는 driver 조립 시 한 번 만들어지지만 `ctx`(identity·policy·capability)는 run 마다
다르다. 그래서 `GatewayBoundModelFactory` 바로 앞, `ctx` 가 해석된 뒤에 씌운다.

### 테스트 (6건)

`test/unit/observability/test_tracing_model_gateway.py`(5) +
`test/unit/agents/test_tick_driver_tracing.py` 의 AST 짝 센서(1).

- 앞 5단 순서 · 실 호출 1회(대신하거나 반복하지 않는다)
- 🚨 **R-1 회귀**: `APP_ENV=prod` + 정산 행 없음 → `model.turn` 미발화 · `guardrail.block` 발화 ·
  **모델 결과는 살아 있다**. `prod` 를 강제하지 않으면 `or not is_prod()` 로 공허하게 통과한다
- provider 실패는 전파된다(관측 실패와 제품 실패는 다르다)
- 🔒 **원문 미노출** — span ref 에 모델 원문·전화번호가 없다
- AST 센서 — 조립이 `gateway=traced_gateway` 를 넘기는지. 데코레이터를 만들고 **꽂지 않는** 것이
  이 레포의 반복 실패 형태다(P0-A·P0-B)

### 정정 2건 (작업 중)

1. `has_model_trace_event_order` 는 **run 수준** 판정이라 `trace.persist` 까지 요구한다. 그건
   tick 종결 이벤트이므로 모델 경계의 것이 **아니다**(함께 내면 아직 도는 run 이 완결로 보인다).
   단언을 "앞 5단 + tick 이벤트를 이어붙이면 성립" 으로 바꿨다.
2. 처음 쓴 배선 테스트가 `or True` 로 끝나 **공허했다.** 삭제하고 AST 센서만 남겼다 —
   공허한 초록은 없는 것보다 나쁘다.

## 8.6 Phase 5b — 도구 경계 🟡 부분 완료 (2026-08-17)

**Status**: ✅ **Complete** (2026-08-17) — 경계·테스트·배선 완료

`src/infrastructure/observability/tracing_tools.py` — `TracingToolExecutor`.
`PolicyBoundExecutor` 본문을 고치지 않는다.

| 결과 | span | 왜 |
|---|---|---|
| 정책 거부 | `guardrail.block` **만** | 도구가 **발화하지 않았다.** `tool.call` 을 내면 커버리지가 실행으로 읽는다 |
| 실행 실패 | `tool.call` → `guardrail.block` | 발화는 있었다 |
| 성공 | `tool.call` | — |

`ACTIVE_TRACE_BASELINE` 이 `policy_deny` 와 `tool_failure` 를 **다른 경로**로 갖고 있으므로
이 구분이 곧 커버리지 판정의 입력이다.

🔒 `ToolResult.payload_ref` 는 자유 문자열이 올 수 있다 — `notify_boundary.py:136`(2026-10-07 PLAN_70에서 제거) 이
`result.detail`(사람이 읽는 실패 문장)을 넣는다. 그래서 경계에서 해싱한다(D-7 제약).

### ✅ 배선 — `tracer` 를 3층으로 관통시켰다

`build_search_axis` ← `build_agent_subagents` ← tick 호출 지점. `subagents_for` 가 주입되는
callable 이지만 타입이 `Callable[..., list[Any]]` 이고 **테스트 대역이 0건**이어서(전수 확인)
kwarg 추가가 계약을 깨지 않았다 — 위험 산정을 열거로 먼저 했다.

### 🔑 센서가 "등재된 공백" → "배선 검증" 으로 뒤집혔다

이 센서는 먼저 *"호출자 0건"* 을 단언하는 형태로 태어났다. 죽은 코드를 초록 테스트와 함께
두면 "됐다" 로 읽히기 때문이다(P0-A·P0-B·읽는 곳 16 쓰는 곳 0). 그리고 배선하는 순간
**설계대로 빨개졌다**:

```
AssertionError: 도구 경계가 배선됐다 — PLAN_51 Phase 5b 를 완료로 갱신하고 이 센서를
배선 검증으로 바꿔라: ['infrastructure/composition.py:2719']
```

위치까지 지목했으므로 그대로 뒤집었다. 지금은 *"조립에 꽂혀 있는가"* 를 본다.
이 왕복이 이 Phase 에서 가장 재사용할 만한 부분이다 — **공백을 문서가 아니라 센서로
등재하면, 공백이 메워질 때 문서 갱신이 강제된다.**

⚠️ **OKF vision 조립은 면제다** — `tenant_id=""` 이고 `graph_runs` 행이 없어 run 컨텍스트가
없다(X-7). 그래서 하한은 "1건 이상" 이지 "모든 도구 조립" 이 아니다.

---

## 8.7 Phase 5c — 도너 도구 경계 결정 ✅ 완료 (2026-08-17)

**결론: `tool.call` 은 정책 경계의 것이다. 다른 접합부에는 붙이지 않는다.**
**Status**: **Complete** — 이 Phase 의 산출물은 코드가 아니라 **의도된 부재 + 그것을 지키는 센서**다.

검토가 남긴 질문은 *"도너 도구 경계에 `tool.call` 을 붙일 것인가"* 였다. 답의 근거는 취향이
아니라 **실측된 배선**이다 — 접합부 8개 중 `ToolPolicyGateway`(`PolicyBoundExecutor`)를 지나는
것은 **`search_seam` 하나**다(전수 grep).

| 접합부 | 권위 메커니즘 | 대응 span | 소유 |
|---|---|---|---|
| `search_seam` | `ToolPolicyGateway` | **`tool.call`** | Phase 5b ✅ |
| `model_seam` | `ModelGatewayPort` | **`model.turn`** | Phase 5a ✅ |
| `executor_seam` | 승인 기록 → approval-linked outbox | `approval.gate` · `outbox.dispatch` | Phase 4 / `record_outbox` ✅ |
| `notifier_seam` | 인앱 직접 · 그 외 outbox | `outbox.dispatch` | `record_outbox` ✅ |
| `mcp_seam` | **실행하지 않는다** — job handle 반환 | `outbox.dispatch` | `record_outbox` ✅ (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| `store_seam` | RLS 스코프(권위 아님) | 없음 | — |
| `dossier_draft_seam` · `dossier_link_seam` | 상태 쓰기 | 없음 | — |

### 왜 채우지 않는 것이 답인가

`tool.call` 은 SPEC 어휘에서 **정책 게이트를 지난 도구 발화**다. 승인 대기로 job 을 적재한 것에
붙이면 커버리지 판정이 *"도구를 실행했다"* 로 읽는다 — `ACTIVE_TRACE_BASELINE` 의
`policy_deny`·`tool_failure`·`interrupt` 가 서로 다른 경로이므로 그 오독은 곧 **잘못된 terminal
path 판정**이다. 즉 빈 칸을 채우려는 압력이 판정을 망가뜨리는 자리다.

### 센서 3종 (`test/unit/agents/test_seam_span_ownership.py`)

- 접합부 열거 하한(≥8) — 열거가 비면 아래 둘이 공허하게 통과한다
- 🔒 **정책 경계를 지나는 접합부가 `search_seam` 하나**임을 고정 — 늘어나면 이 결정을 다시 봐야
  하고, 그때 빨개진다
- 접합부가 소유하지 않은 어휘(`tool.call`·`model.turn`)를 **직접 발화하지 않는다** —
  다음 사람이 "도구인데 왜 tool.call 이 없지?" 하고 붙이는 것을 막는다

### 남은 것

없다. Phase 5(a·b·c) 종료.

---

## 9. Phase 6 — 커버리지 판정을 실제로 돌린다 (G4 + G8)

**Goal**: 종결 커버리지가 **판정되고**, 미달이면 신호가 남는다.
**Status**: Pending
**예상**: 2–3h

> **현재 상태.** `validate_terminal`(`runtime_trace.py:888`)은 **정의만 있고 호출자가 0건**이다
> (repo 전수 확인 — production·테스트 모두). `composition.py:2433` 주석은
> *"커버리지가 성립한다"* 고 적혀 있으나 판정을 실행하는 코드가 없다.
>
> 🔒 **그리고 Phase 5 이전에는 붙여도 통과한다.** 이벤트가 3개면 terminal_path 추론
> (`:189-228`)이 `no_action`으로 떨어지고, `no_action`의 요구가 정확히 그 3개다.
> `[[existence-check-is-not-correctness]]` — 센서가 자기가 못 보는 것을 근거로 통과시킨다.

### RED

- [ ] **T6.1** 🚨 모델·도구를 쓴 run이 `no_action`으로 판정되지 **않는다**
  - 파일: `test/e2e/agents/test_agent_trace_coverage.py` (**신규**)
  - 마커: `@pytest.mark.security`
  - 시나리오: 모델+도구를 호출한 run → `coverage_for_run(...).terminal_path != "no_action"`
  - ⚠️ **이 테스트는 Phase 5 이전 코드에서 반드시 실패해야 한다.**
    실패하지 않으면 테스트가 틀린 것이다 (§3.1)
  - 기대: **FAIL**
- [ ] **T6.2** 커버리지 미달이 감지된다
  - 시나리오: 중간 이벤트를 일부러 빠뜨린 궤적 → `validate_terminal`이 `TracePublishError`
  - 기대: **FAIL** (호출자가 없다)
- [ ] **T6.3** 🔒 커버리지 미달이 **run을 죽이지 않는다** (A-3)
  - 시나리오: 미달 상태로 tick 종료 → run 상태는 정상 종결, 로그에 경고
  - 기대: **FAIL**
- [ ] **T6.4** 각 terminal path가 실제로 추론된다
  - 시나리오: `sync_success`·`interrupt`·`resume_approve`·`tool_failure` 4종을 각각 재현
  - 기대: **FAIL**

### GREEN

- [ ] **T6.5** `/tick` 종결 지점에서 `validate_terminal` 호출
  - 파일: `src/infrastructure/composition.py` (드라이버 종결 분기)
  - `terminal_status`를 **넘긴다** — 경로를 관측이 아니라 **상태**로 결정하게 한다
    (인자가 이미 설계돼 있다: `:888-900`)
- [ ] **T6.6** 미달 처리 정책 구현
  - `TracePublishError`를 잡아 `_log.warning` (Phase 1 규약과 동일)
  - 🔒 run 트랜잭션은 건드리지 않는다 (A-3)
- [ ] **T6.7** `eval.sample` 어휘 정리 (G8)
  - 선택 A: `REQUIRED_SPAN_NAMES`(`observability.py:29`)에서 **제거**
  - 선택 B: baseline에 편입 → ⚠️ **`ACTIVE_TRACE_BASELINE_REF` 승번 필요** (§10 R-4)
  - **권장 = A.** 발화 계획이 없는 어휘는 다음 사람이 "어딘가 있겠지"로 읽는다
  - 결정과 이유를 §12에 기록

### REFACTOR

- [ ] **T6.8** terminal path 추론 로직(`:189-228`)에 각 분기의 근거 주석 보강
- [ ] **T6.9** 커버리지 결과를 구조화 로그(경로·요구·관측·누락)로 남긴다

### 품질 게이트 — Phase 6

- [ ] Phase 1–5 게이트 전부 재통과
- [ ] 🚨 T6.1이 Phase 5 **이전** 코드에서 실패했다는 증거를 §12에 기록
- [ ] 🔒 커버리지 미달이 run을 죽이지 않는다(T6.3)
- [ ] **관통 스모크**: 4개 terminal path를 각각 재현하고 판정을 육안 확인

---

## 10. Phase 7 — 비용·토큰을 Langfuse에 보이게 한다 (G5 + G7)

**Goal**: Langfuse UI에서 모델별 토큰·비용·지연이 집계된다.
**Status**: Pending — **⚠️ D-1 결정 필요** (§11)
**예상**: 3–5h

> **현재 상태.** 나가는 속성은 `langfuse.session.id` 1개 + `storeos.*` 19개뿐이다
> (`observability.py:139-172`). Langfuse가 **generation(LLM 호출)** 으로 인식해 토큰·비용을
> 집계하려면 관측 타입과 사용량 속성이 필요하다.
>
> **Phase 5를 끝내도 이 Phase 없이는 비용이 0으로 보인다.**
>
> 🔑 **재료는 이미 다 있다** — `estimate_cost_krw` · `build_cost_budget_evidence`
> (`observability.py:193-297`) · `model_budget_reservations` 원장 ·
> `ModelUsage(input_tokens/output_tokens)`. **관측으로 흘려보내는 다리만 없다.**

### ⚠️ 착수 전 필수 — 공식 속성 이름을 live로 확인한다

`AGENTS.md` 규약: **context7 MCP**(`resolve-library-id` → `query-docs`)가 1차,
없으면 공식 docs WebFetch.

🔒 **이 플랜은 속성 이름을 지정하지 않는다.** 지정하면 그 자체가 미검증 근거가 되고,
모델 weight의 지식은 낡는다. 확인 결과를 §12에 **출처와 함께** 기록한 뒤 구현한다.

확인해야 할 것: ① generation(관측 타입) 표기 방법 ② 토큰 사용량 속성 이름
③ 모델명 속성 이름 ④ 비용을 직접 넣을 수 있는지(아니면 모델 가격표로 계산하는지)

### RED

- [ ] **T7.1** `model.turn` span이 generation으로 인식되는 속성을 갖는다
  - 파일: `test/unit/observability/test_trace_schema.py` (확장)
  - 기대: **FAIL**
- [ ] **T7.2** 토큰 수·모델명이 속성으로 나간다
  - 기대: **FAIL**
- [ ] **T7.3** 🚨 **필드 집합이 넓어지지 않는다** (SC-8 회귀 방지)
  - 마커: `@pytest.mark.security`
  - 시나리오: 속성 키 집합의 **허용 목록**을 고정. `actor_id`·`actor_role`·`langfuse.user.id`·
    원문 본문 키가 **없다**
  - 🔑 `test_trace_schema.py`가 이미 이 역할을 한다 — **확장**한다
  - 기대: 기존은 PASS, 신규 키 추가 후에도 **PASS 유지**여야 한다
- [ ] **T7.4** readiness `trace_sink`가 **도달 실패**를 반영한다 (G7)
  - 시나리오: endpoint는 설정됐으나 export 실패 누적 → `trace_sink` not ready
  - 기대: **FAIL** (현재는 `bool(env)`만 본다)

### GREEN

- [ ] **T7.5** `to_langfuse_otlp_attributes`에 LLM 의미 속성 추가
  - 파일: `src/domain/services/observability.py:122-172`
  - 🔒 **`model.turn` 이벤트에만** 붙인다 — 모든 span에 붙이면 의미가 없다
  - 🔒 `actor_id`·`langfuse.user.id`는 **계속 주지 않는다**(`:130-132` 결정 유지)
- [ ] **T7.6** 토큰·비용을 봉투까지 운반한다
  - ⚠️ `ObservabilityEnvelope`에 사용량 필드가 없다. 선택지:
    - A: 봉투에 선택 필드 추가 → **계약 변경**, 단일 PR 동기화
    - B: `cost_ref`로 참조만 보내고 Langfuse는 집계 못 함 → 목적 미달
    - C: `publish_next(payload=...)` 경로로 메타데이터만 전달
  - **권장 = A.** 목적이 집계이므로 값이 가야 한다. 🔒 단 **토큰·모델·지연·비용 4종만**
- [ ] **T7.7** readiness 판정 강화 (G7)
  - Phase 1의 실패 카운터를 사용 → "설정됨"이 아니라 **"도달함"** 으로 판정
  - ⚠️ 기동 직후 카운터가 비어 있을 때의 판정 규칙을 정한다(무근거 ready 금지)

### REFACTOR

- [ ] **T7.8** 속성 이름 상수를 한 곳으로 모으고 **출처 주석**(docs URL + 확인 날짜)을 단다
  - 이유: 이 레포는 `langsmith.*` → `storeos.*` 개명을 이미 겪었다. 다음 사람이 근거를 찾을 수 있어야 한다

### 품질 게이트 — Phase 7

- [ ] Phase 1–6 게이트 전부 재통과
- [ ] 🚨 T7.3 필드 허용 목록 통과 — **나가는 정보가 넓어지지 않았다**
- [ ] 속성 이름의 **live 확인 근거**가 §12에 출처와 함께 기록됐다
- [ ] 계약 변경(봉투 필드) 단일 PR 동기화 확인
- [ ] **관통 스모크**: Langfuse UI에서 모델별 **토큰·비용이 0이 아닌 값**으로 보인다 (SC-2 실증)

---

## 10.5 Phase 6 — 커버리지 판정 ✅ · Phase 7 — 사용량·readiness ✅ (2026-08-17)

### Phase 6 — `validate_terminal` 에 호출자가 생겼다

`validate_terminal` 은 **정의만 있고 호출자가 0건**이었다. `ACTIVE_TRACE_BASELINE` 이 요구를
갖고 있는데 그것을 확인하는 코드가 실행되지 않았다.

🚨 **그 메서드를 그대로 부르지 않았다.** 미달 시 `TracePublishError` 를 raise 하는데, tick 이
잡지 않으면 lease 반납 + 재raise 로 **관측 미달 하나가 제품을 무한 재시도로 만든다.**
그래서 `check_terminal_coverage` 를 새로 뒀다 — 경고 + `coverage_shortfalls` 카운터로 끝난다.
**커버리지는 관측 게이트이고 제품 게이트가 아니다.**

판정은 **종료된 run 에만** 붙인다. `interrupt` baseline 이 `trace.persist` 를 요구하는데 승인
대기는 `done=False` 라 그것을 내지 않으므로 **구조적 도달 불가**다(M-1) — 대기 run 을 판정하면
영구 미달로 보인다.

#### 🔒 이 메커니즘의 한계를 테스트로 적었다

경로는 **관측된 이름으로 추론**된다. 그래서 `model.turn` 이 빠지면 *"model 경로에서 model.turn
이 없다"* 가 아니라 **경로 자체가 `no_action` 으로 얕아지고**, 누락 보고가 `('agent.step',)` 이
되어 실제로 빠진 것을 가리키지 않는다.

즉 이 게이트가 답하는 질문은 *"추론된 경로의 요구를 채웠는가"* 이고 *"내야 할 span 을 다
냈는가"* 가 **아니다**. 후자를 원하면 run 이 무엇을 했는지에 대한 독립 근거가 필요하고 지금은
없다. 이 차이를 모르면 초록 커버리지를 "관측 완비" 로 읽는다 — 그래서 사실로 고정했다
(`test_the_gate_cannot_see_a_span_whose_absence_reclassifies_the_run`).

### Phase 7 — 사용량은 **투영 인자**로, readiness 는 **3상태**로

`to_langfuse_otlp_attributes(envelope, *, usage: ModelUsage | None = None)`.
`PLAN_29:433` 이 봉투 필드 추가를 금지하므로 대안 D(투영 인자)를 택했다 — `ModelUsage` 는 이미
도메인 포트이고 이 모듈이 이미 import 한다.

🔒 **값이 없으면 속성을 넣지 않는다.** `0` 을 실으면 대시보드가 *"토큰 0개로 답했다"* 로 읽는다 —
미지와 0 은 다르다.

readiness 는 `trace_sink_health.trace_sink_state` 로 **4상태**다:

| 상태 | 판단 |
|---|---|
| `unconfigured` | 미설정 **또는 거부된 목적지**(P0.3) |
| `configured_unverified` | 방금 뜬 인스턴스 — 실패로 접으면 롤아웃을 막는다(M-3) |
| `failing` | 🚨 전송 실패 관측 — 조용한 401 이 초록으로 통과하면 안 된다 |
| `healthy` | 실제로 배달됐다 |

2상태로 접으면 둘 중 하나가 망가진다: `configured_unverified` 를 실패로 보면 막 뜬 인스턴스가
롤아웃을 막고, 성공으로 보면 `failing` 이 통과한다.

### 센서가 두 번 나를 잡았다 (기록)

1. **Phase 1 AST 짝 센서** — `check_terminal_coverage` 를 tick 에 넣자마자 빨개졌다. 그래서
   *"이 메서드가 raise 하지 않는가"* 를 먼저 확인하고 `NON_FATAL_TRACER_CALLS` 에 등재했다.
   센서가 **추가를 정당화하게 만드는** 것이 설계 의도다.
2. **readiness 매니페스트 정확집합 센서** — 새 테스트에 `readiness` 마커를 달았더니 잡혔다.
   등재는 **blocking 게이트 + 소유자(사람 이름)** 선언이므로 코딩 에이전트가 정할 수 없다 →
   마커를 내리고 §10.9 잔여로 남겼다.
3. 부수: 대역(fake) 2곳이 새 메서드를 빼먹어 tick 이 `AttributeError` 로 죽었다 — 조립 지점의
   메서드가 늘면 **다른 디렉터리의 대역**이 먼저 깨진다(`[[narrow-test-runs-hide-broken-doubles]]`,
   이 세션 3번째).

### ✅ 10.8 `usage` 3층 운반 + span 지속시간 (2026-08-17)

투영 함수만 있고 **그 인자를 채우는 경로가 없었다** — `[[readers-without-a-writer]]` 의
거울상이다(쓰는 함수는 있고 부르는 쪽이 없다). 대시보드에는 여전히 숫자가 0개였다.

운반 경로: `TracingModelGateway` → `record`/`record_guarded(usage=)` → `_record_snapshot` →
`publish_next` → `_fan_out` → `OtelTraceExporter.export(usage=)` → `prepare_trace_export` →
`to_langfuse_otlp_attributes(envelope, *, usage)`.

**지속시간은 같은 값에서 나온다**(C-6). `_record_snapshot` 이 `ended_at = started_at +
latency_ms` 로 두고 exporter 가 그것을 OTel `start_time`/`end_time` 으로 옮긴다.
🔒 **지연을 모르면 폭을 지어내지 않는다** — `latency_ms` 가 없으면 `ended_at == started_at` 이고
exporter 는 SDK 시계에 맡긴다.

#### 🔴 정정 — 이 절은 "usage 가 보인다"고 잘못 적혀 있었다 (2026-08-17)

원래 이 자리에 스모크 출력이 이렇게 적혀 있었다:

```
model.turn   latency=0.872  usage={input_tokens: 1200, ...}   ← 이것은 Langfuse 의 값이 아니다
```

**내가 보낸 속성을 되읽은 것**이었다. Langfuse 자기 필드를 조회하니 전부 0이었다:

```
model.turn  type=SPAN  usage={input:0, output:0, total:0}
                       usageDetails={}  costDetails={}  latency=0.872
```

값이 문자열(`'1200'`)이었던 것이 단서였다 — Langfuse 의 usage 는 정수다. 동작한 것은
`latency` 뿐이고 그건 **span 폭**에서 나오므로 속성 이름과 무관하다. 즉 C-6(지속시간)은
참이었고 **토큰·비용은 거짓이었다.**

`[[true-return-value-is-not-delivery]]` 의 새 형태다. 반대편 시스템을 조회하긴 했으나
**내가 채운 칸**을 읽었다. 배달 주장은 *반대편이 스스로 만든 값*에서 회수해야 한다.

#### 무슨 이름이어야 하나 — 실측 (2026-08-17, self-host Langfuse)

| 보낸 이름 | type | model | 토큰 | costDetails |
|---|---|---|---|---|
| `storeos.usage.*` (구) | SPAN | – | 0 | `{}` |
| `gen_ai.*` (벤더 중립 semconv) | GENERATION | ✅ | ✅ | **`{}`** |
| `langfuse.observation.cost_details` | GENERATION | ✅ | ✅ | **✅** |

🔑 **§5 예외는 비평(M-7)이 예상한 4~5개가 아니라 1개다.** 타입·모델·토큰은 벤더 중립
이름으로 전부 되고, `costDetails` 만 벤더 접두사를 요구한다. → **결정 D-8 = A안**(§11.1).

비용 키는 **`total`** 이어야 한다. `{"krw": 47}` 로 보내면 `costDetails` 에는 남지만
`calculatedTotalCost` 가 **0** 이 되어 집계·알림이 죽는다(실측). 따라서 단위를 이름에 담을 수
없고, KRW 표기의 정본은 `storeos.usage.cost_krw` 가 함께 실려 유지한다.
`gen_ai.usage.*` 는 문자열·정수 둘 다 파싱되므로 투영의 `dict[str, str]` 계약은 안 넓혔다.

§5 는 지금까지 **주석**이었다(`observability.py:230`) — 다음 벤더 접두사를 막지 못한다.
그래서 예외 집합을 센서로 등재했다(`test_sink_readable_usage.py`, 양성 대조 포함).

#### 관통 스모크 — 프로덕션 조립 → 실 Langfuse (SC-2 실증)

```
model.turn   type=GENERATION  model=deepseek-chat
             usage={'input': 1200, 'output': 340, 'total': 1540}
             cost={'total': 47}  calculatedTotalCost=47  latency=0.872
agent.run    type=SPAN         usage={}  cost={}  latency=0
```

이번에는 **Langfuse 가 스스로 만든 값**이다(`total: 1540` 은 우리가 보내지 않았다 — 싱크가
합산했다). `agent.run` 이 비어 있는 것은 아래 잔여이고, 설계가 그대로 보인다.

⚠️ **합계는 아직 `agent.run` 에 없다.** `SPEC:1288` 이 total latency/tokens/cost 를 MUST 로
요구하는데 지금은 `model.turn` 단위로만 나간다. run 단위 합산은 잔여다.

### ✅ 10.8.1 run 단위 종결 정보 — 잔여의 모양이 내가 적어둔 것과 달랐다 (2026-08-17)

§10.9-1 에 *"`agent.run` 에 합계를 붙일 곳이 필요하다(설계 결정)"* 로 적었다. 두 가지가
틀렸다.

**1. 합계는 이미 보인다 — 싱크가 합산한다.** trace 엔드포인트를 조회하니:

```
GET /api/public/traces/<id>  →  totalCost = 47   latency = 0.872
```

Langfuse 가 자식 GENERATION 에서 **스스로 롤업**한다. 즉 §10.8 의 `gen_ai.*` 작업이 run
합계까지 함께 열었고, 메모리에 누적기를 둘 필요가 없었다. `[[readers-without-a-writer]]`
를 찾으러 갔는데 이미 writer 가 있었던 셈이다 — 세는 곳이 우리가 아니라 싱크였다.

⚠️ `latency` 는 span 범위에서 파생되므로 **첫 turn 이전·마지막 turn 이후 시간은 빠진다.**
`agent.run` 이 0폭인 한 이것은 run wall time 의 근사다.

**2. 정작 빠진 것은 `termination_reason` 이었다.** `SPEC:1288` 이 `agent.run` 필수 속성
**첫째**로 드는 값인데 `src/infrastructure/observability/` 전체에서 **0회** 등장했다.
값이 없어서가 아니다 — 발화 지점(`composition.py:2447`)이 `outcome.termination_reason` 을
**분기 조건으로 쓰면서** 발화에는 싣지 않았다. 그리고 이것은 싱크가 대신 채울 수 없다:
토큰·비용은 자식에서 합산되지만 *왜 끝났는가* 는 우리만 안다.

운반은 `usage` 와 같은 경로다. 발화 3분기 전부가 사유를 싣는다:

| 분기 | 종결 이벤트 | 사유 출처 |
|---|---|---|
| 실패 | `guardrail.block` | `_terminal` 이 실패에도 `done=True` 를 준다 |
| 승인 대기 | `approval.gate` | 대기 run 은 `trace.persist` 를 내지 않는다(미완이므로) |
| 완료 | `trace.persist` | 14 경로 전부의 마지막 |

실 Langfuse 확인 — `metadata.attributes` 아래에 앉는다:

```
trace.persist  storeos.termination_reason = "completed"
trace 롤업      totalCost = 31   latency = 0.64
```

#### 🔴 SPEC 문자에서 벗어난 지점 — 사람 결정으로 남긴다

`SPEC:1288` 은 이 속성들을 **`agent.run`** 에 요구한다. 그런데 frozen baseline v3
(`trace-baseline:runtime-v3`)이 14 경로 **전부**에서 `agent.run` 을 **첫 번째**로 고정한다
— 계약상 시작 표지이므로 그 시점에 종료 사유·합계가 존재하지 않는다. `register_baseline`
은 내용 불일치에 raise 하도록 동결돼 있다(A-6).

문서 위계(`HARNESS_PROTOCOL §0`)는 **제품SPEC > PLAN_27/28/29** 이므로 문자대로 맞추려면
**베이스라인 v4 에서 `agent.run` 을 run 종료 시점 span 으로 바꾸는** 것이 맞다. 그것은
frozen ref 개정이라 코딩 에이전트가 단독으로 할 결정이 아니다 → **D-10**(§11.1).
그 전까지 벗어난 사실은 센서로 등재돼 있다
(`test_termination_reason_carriage.py`, `[[register-gaps-as-sensors]]`).

### 10.9 남은 것

- [x] ~~**run 단위 합계**(`SPEC:1288` MUST)~~ — ✅ **§10.8.1**. 싱크가 롤업하므로 누적기가
      필요 없었다. `termination_reason` 을 3분기에 배선했다. 잔여는 붙는 **자리**(D-10)
- [x] ~~**readiness 매니페스트 등재**~~ — ✅ **완료(2026-08-17)**: 합격선 = `failing` 만 불합격,
      소유자 = `taehwan+minsuu+jinyoung`, 7행 등재(`pytest -m readiness` 43개).
      등재는 곧 차단이다(매니페스트 32행 **전부** `blocking: true` — "비차단 등재"라는
      형태가 없다). `healthy` 를 요구하면 아직 span 을 안 보낸 새 인스턴스가
      `configured_unverified` 라 **배포가 자기 자신을 막는다**. `unconfigured` 는 prod 에서
      조립 시점에 이미 죽으므로 도달할 수 없다 → 실질 판정은 `failing` 하나다.
      `healthy` 를 요구하는 더 강한 검사는 **배포 후 스모크**의 것이고 PLAN_34 가 소유한다.
      🔑 배선하려니 `trace_sink_state` 가 readiness probe 에 **꽂혀 있지 않았다**
      (2상태 boolean 을 보고 있었다) — 만든 4상태에 소비자가 없었다
- [x] ~~`append_many` — 이벤트 배치 기록~~ — ✅ **구현했다(2026-08-17, 사용자 지시로 재결정).**
      아래 "만들지 않는다" 판단을 사용자가 뒤집었다. 반대 근거였던 **쓰기 경로 2개**는 설계로
      없앴다 — `append_next` 가 `append_many([e])` 의 특수 케이스이고 자기 INSERT 를 갖지
      않는다(`test_trajectory_append_many_pg.py` 가 코드로 고정). 봉투 빌더도 하나다
      (`_build_snapshot` — 단건·배치 공용).
      🔒 **크래시 흔적은 배치에 넣지 않았다.** 검토는 `agent.run` 만 제외하라고 했으나 그 근거
      ("착수 흔적은 위험한 동작 **전에** 남긴다")는 모델 호출 **전** 2건
      (`privacy.policy_decision`·`redaction.apply`)에도 적용된다 — 5건을 다 묶으면 호출 중
      죽었을 때 "정책을 보고 정제까지 했다"는 흔적이 사라진다. 그래서 **호출 후 3건만** 묶었다.
      실측: 3건 15쿼리 → **7**(모델 턴 전체 25 → 17).
      🔑 **센서가 대역 3+6개를 더 찾았다.** 대역 누락이 이 세션 4번째라 whack-a-mole 대신
      센서를 만들었더니 **유닛 스위트가 초록인데 tracer 대역 3개·store 대역 6개가 미완**이었다
      — 그 경로를 아직 아무 테스트도 밟지 않았을 뿐이다. 센서는 두 계열(표지 =
      `record_guarded` / `append_next`)을 AST 로 본다
- [x] ~~`append_many`(구 판단)~~ — ❌ 아래는 **뒤집힌 판단의 기록**이다(측정 근거는 유효하다).
      검토(대안 4)의 전제가 틀렸다: *"run 당 락 1회로 만든다"* 가 **불가능**하다 —
      `trajectory_sequence` 가 `BEFORE INSERT … FOR EACH ROW` 트리거이고 그 함수가
      `graph_runs … FOR UPDATE` 를 직접 잡으므로 **행마다 잡는 주체가 DB** 다. 게다가 그
      락은 그 run 자신의 행이라 run 간 경합도 아니다.
      실측(이벤트 9개 = 최장 경로): 커넥션마다 189.7ms → **풀 적용 31.6ms** → 배치 9.5ms.
      즉 **풀(Phase 2)이 절감의 대부분을 이미 가져갔고** `append_many` 추가 절감은
      run 당 **약 22ms**, 모델 호출 1~3초 대비 1~2% 미만이다.
      만들지 않은 결정적 이유는 성능이 아니라 **두 번째 쓰기 경로**다 — 검토 자신이
      `agent.run` 을 배치에서 제외하라고 하므로(크래시 대비 불변식) 경로가 둘로 갈리는 것이
      설계상 확정된다. 이 레포는 그 형태로 이미 물렸다(`[[upsert-tests-half-the-code]]`).
      재결정 조건 2개(run 당 이벤트 수 · 트리거 단위)를 센서로 박았다:
      `test_trajectory_append_cost_budget.py`
- [x] ~~누락 RED 4종~~ — ✅ **완료(2026-08-17)**. 넷 다 **뮤테이션으로 검증**했다(통과하는
      테스트는 그 자체로 증거가 아니다). 각 테스트에 양성 대조를 함께 뒀다.
      - 재개 후 traceparent 연속성 · SIGTERM drain 유실 0 · export 정확히 1회 →
        `test/unit/observability/test_trace_delivery_guarantees.py`(6). 뮤테이션 3종(root span
        비결정론화 · `force_flush` no-op · `created` 검사 제거) 각각 해당 테스트만 빨개졌다.
        🔑 drain 테스트는 `BatchSpanProcessor(schedule_delay=600s)` 로 **버퍼링을 실제로 만든다**
        — `SimpleSpanProcessor` 로 쓰면 drain 을 지워도 통과하는 공허한 테스트가 된다
      - 쿼리 예산 → `test/integration/test_trajectory_query_budget_pg.py`(3).
        지연이 아니라 **`execute` 호출 수**를 센다(CI 에서 흔들리지 않는다). 대역을 손으로
        만들지 않고 **실 커넥션에 위임하는 계수 프록시**를 썼다 — fake 를 새로 쓰면 실물보다
        관대해진다(`[[narrow-test-runs-hide-broken-doubles]]`).
        🔴 **게이트로 만들자마자 문서 숫자가 틀렸다는 것이 드러났다**: 검토는 "이벤트당 ~4
        쿼리"라 적었으나 실측은 **5**다(GUC · `graph_runs FOR UPDATE` · 멱등 판정 ·
        `max(event_seq)+1` · INSERT). 4번은 트리거가 **다시** 계산하는 값인데 낭비가 아니라
        설계다 — 클라이언트가 배정하고 DB 가 연속성을 검증한다.
        이것이 "측정·기록"을 pass/fail 로 바꾼 이유의 실례다
- [x] ~~`gen_ai.*` 벤더 중립 속성(검토 M-7)~~ — ✅ **완료(2026-08-17, §10.8)**. live 확인 결과
      예외는 4~5개가 아니라 **비용 1개**였고 D-8=A안으로 결정됐다
- [ ] 제품 API 17곳 커넥션 풀(PLAN_51 범위 밖)
- [ ] 🟡 후속 관찰 — `usage_provenance`(`measured` | `estimated`)가 관측에 나가지 않는다.
      A안이 **돈 숫자를 대시보드 집계로 올렸으므로** 추정값이 실측처럼 읽힐 여지가 생겼다.
      우리 네임스페이스 한 줄이면 되지만 이번 범위에 넣지 않았다 — 별건으로 판단

---

## 11. 사람 결정 필요 (Human Decisions)

| # | 결정 | 차단 범위 | 기본 가정(무응답 시) |
|---|---|---|---|
| **D-1** | Phase 7에서 **비용 값**을 관측에 실을 것인가 | Phase 7만 | **실는다** — 토큰·모델·지연·비용 4종. 사람 데이터가 아니다 |
| **D-2** | trace에 **모델 input/output 본문**을 노출할 것인가 | 이 플랜 **비범위** | **하지 않는다.** `data_class="confidential"` 기본을 바꾸는 것은 관측 작업이 아니라 프라이버시 결정이다 |
| **D-3** | 애플리케이션 **로그 수집**(G9)을 별도 플랜으로 세울 것인가 | 이 플랜 **비범위** | **세우지 않는다.** 필요하면 별도 플랜 |
| **D-4** | `eval.sample` 어휘를 제거할 것인가 편입할 것인가 (G8) | Phase 6 소분 | 🔴 **반전됨 — 유지한다**(§0.3-7, `SPEC:1299` 위반) |

🔒 **D-2가 이 플랜에서 가장 중요한 비결정이다.** 관측을 풍부하게 만들자는 압력이
프라이버시 경계를 넓히는 구실이 되면 안 된다 — `AGENTS.md §5`가 싱크를 하나로 줄인 이유가
정확히 그것이다.

**D-1은 결정표에서 내렸다** — `SPEC:1288`이 `agent.run`에 total latency/tokens/cost를
**MUST**로 요구한다. 사람 결정으로 올린 것이 위계 역전이었다(§0.3).

### 11.1 검토가 새로 세운 결정 (D-5 ~ D-9)

| # | 결정 | 상태 |
|---|---|---|
| **D-5** | 전 tenant span이 **한 Langfuse 프로젝트에 접근제어 없이** 앉는 것을 수용하는가 | ✅ **결정됨 (2026-08-17, 사용자)** — 아래 |
| **D-6** | 트레이스 **보존 무제한**을 수용하는가 | ✅ **결정됨 (2026-08-17)** — 수용. 보존 정책을 바꾸지 않는다 |
| **D-7** | 파기 요청 시 관측 데이터를 어떻게 하는가 | ✅ **결정됨 (2026-08-17)** — **ref만 남기면 충분**. 현 상태 유지 |
| **D-8** | 비용을 싱크가 집계하게 하려면 `AGENTS.md §5` 벤더 접두사 예외를 넓혀야 한다 | ✅ **결정됨 (2026-08-17, 사용자)** — **A안: 예외 1개 허용**. 아래 |
| **D-9** | 관측 싱크를 출시 점검표에 등재할 때의 합격선·소유자 | ✅ **결정됨 (2026-08-17, 사용자)** — 합격선 `failing` 만 불합격 · 소유자 `taehwan+minsuu+jinyoung` |
| **D-10** | `SPEC:1288` 대로 **`agent.run`** 이 종결 정보를 실으려면 frozen baseline v3 를 v4 로 개정해야 한다 | ✅ **결정됨 (2026-08-17, 사용자)** — **A안: 현 배선 유지.** 아래 |

#### ✅ D-10 결정 — A안(현 배선 유지) · SPEC 문자와의 차이를 **의도적으로** 남긴다

`SPEC:1288` 은 `termination_reason`·total latency/tokens/cost 를 **`agent.run`** 의 필수
속성으로 든다. baseline v3 은 `agent.run` 을 14 경로 전부의 **첫 이벤트**로 고정하므로
그 시점에 종결 정보가 존재하지 않는다 — 즉 SPEC 을 문자대로 지킬 수 없는 구조다.

`HARNESS_PROTOCOL §0` 위계는 **제품SPEC > PLAN_27/28/29** 다. 따라서 정공법은 baseline
v4 에서 `agent.run` 을 **run 종료 시점 span** 으로 옮기는 것이고, 그것이 OTel 의 root span
모델과도 맞는다(root 가 마지막에 끝난다).

검토한 세 안:

| 안 | 얻는 것 | 대가 |
|---|---|---|
| **A (선택)** | 제품 영향 0 — 대시보드에서 사유·합계 **둘 다 읽힌다** | `agent.run` 이 0폭이라 **run 소요시간이 근사**다. 사유는 마지막 span 에서 읽는다 |
| B | `agent.run` 하나로 run 전체 요약 · 정확한 wall time · OTel root 모델 정합 | 14 경로 튜플 전부 변경 · `register_baseline` 재동결 · 커버리지 판정 재검토 — **동결을 여는 작업** |
| C | 계약을 안 건드리고 B 의 이점 (exporter 가 root span 을 늦게 닫는다) | exporter 가 run 별 상태를 든다 → **끝나지 않는 run 의 span 이 영구 미전송 + 누수** |

**A 를 고른 이유**: 실익과 위험이 비대칭이다. B·C 가 주는 것은 실질적으로 *run 소요시간
정확도* 하나인데 trace 롤업이 이미 근사값을 준다(§10.8.1). 그 정확도가 실제로 필요해지는
시점에 다시 본다 — 그때는 필요 이유가 분명해져 B/C 선택도 쉬워진다.

🔒 **받아들인 대가를 여기 적어 둔다 — 나중에 버그로 재발견되지 않게.**
`agent.run` 의 `latency` 는 **0** 이고, trace 수준 `latency` 는 자식 span 범위에서 파생되므로
**첫 모델 호출 이전·마지막 이후 시간이 빠진다**. 이는 결함이 아니라 A 안의 알려진 한계다.
`termination_reason` 을 `agent.run` 에서 찾으면 없다 — 종결 이벤트에 있다.

#### ✅ D-8 결정 — A안(예외 1개) · 🔑 측정이 결정을 좁혔다

비평 M-7은 예외를 **4~5개** 늘려야 한다고 봤다. 실측 결과 **1개**였다 — 타입·모델·토큰은
`gen_ai.*`(OTel semconv, 벤더 중립)로 전부 되고 `costDetails` 만 벤더 이름을 요구한다(§10.8 표).
그래서 결정의 크기 자체가 달라졌고, `langfuse.session.id` 선례와 같은 규모가 됐다.

**A안을 고른 이유**: 이 변경은 **새 정보를 내보내는 것이 아니다.** 비용은 이미
`storeos.usage.cost_krw` 로 나가고 있었고, 여기서 바뀌는 것은 싱크가 읽을 수 있는 **이름**이다.
§5가 국외이전 논거로 삼는 것은 *필드 집합*(무엇이 나가는가)이며 그 집합은 불변이다.

**대가**: 싱크를 바꾸면 이 이름 1개가 거짓말이 된다. 그때 고칠 지점이 어디인지는
`LANGFUSE_COST_DETAILS_ATTR` 상수 하나이고, 허용 목록 센서가 그것을 열거한다.

🟡 **남은 관찰**: A안이 돈 숫자를 대시보드 **집계**로 올렸다. 그 숫자가
`usage_provenance="estimated"` 일 수 있는데 관측에는 그 구분이 나가지 않는다(§10.9).

#### ✅ D-6 결정 — 보존 무제한 수용

Langfuse 보존 정책이 EE 기능이므로 주기적 삭제 잡도 만들지 않는다. 통제 수단은 **D-5의
접근자 제한**(개발자 한정)과 **아래 D-7의 ref-only 불변식** 둘이다.

#### ✅ D-7 결정 — "ref만 남기면 충분" · 🔒 그 전제를 코드가 지켜야 한다

> 관측에는 원문이 없고 해싱된 ref만 있으므로 파기 대상이 아니다.

**이 결정은 조건부다.** 전제는 *"관측 데이터에 원문이 없다"* 이고, 그것이 참인 이유는
Phase 0이 `_safe_ref`를 화이트리스트로 뒤집었기 때문이다. 즉 **결정의 유효성이 불변식 하나에
걸려 있다.** 전제가 깨지면 지울 수 없는 곳에 원문이 앉는다(`trajectory_append_only` 트리거가
UPDATE·DELETE를 cascade까지 막는다).

그래서 이 결정은 다음 Phase에 **제약**을 만든다:

| 제약 | 왜 |
|---|---|
| Phase 5의 새 span(`tool.call`·`model.turn` 등)도 **ref만** 싣는다 | 하나라도 본문을 실으면 D-7 전제가 무효가 되고, 그 사실은 **조용히** 일어난다 |
| **SC-8 3중 검사가 이제 하중을 받는다** — 키 집합만이 아니라 **값 정규식 + 값 PII 스캔** | D-7이 그 검사를 신뢰의 근거로 삼기 때문이다. Phase 7 T7.3에서 반드시 구현 |
| D-2(본문 노출) 재검토는 **D-7 재검토를 동반한다** | 본문을 열면 "지울 것이 없다"가 거짓이 된다 |

⚠️ 이 세 줄이 D-7을 *결정*에서 *검증 가능한 계약*으로 바꾼다. 결정만 적어 두면 다음 사람이
전제를 모른 채 본문을 실을 수 있다.

#### ✅ D-5 결정 — 단일 프로젝트 유지, 접근자는 **개발자(관리자)로 한정**

> *"관리자만 접근하는 방향으로 하자 — 여기서 관리자라 함은 이 앱을 만든 개발자를 의미한다."*
> (사용자, 2026-08-17)

즉 tenant별 프로젝트 분리도, EE 라이선스도 지금은 하지 않는다. 대신 **Langfuse 콘솔 접근을
개발팀으로 제한**하는 것이 통제 수단이다.

🔒 **이것은 코드가 아니라 운영 통제다.** 프로젝트 RBAC이 EE 기능이라 코드로 강제할 레버가
없다 — 그래서 두 곳에 남긴다:

- 계정 발급·회수 책임: `docs/HUMAN_ACTIONS.md` §6(관측 싱크 호스팅)
- 성질: 관측 데이터는 **개발팀이 열람 가능**하다. 그래서 `payload_ref` 유출 축소(Phase 0)와
  `actor_id` 미노출이 더 중요해진다 — 접근자가 좁아도 **나가는 내용은 계속 좁게** 유지한다

⚠️ **D-6·D-7은 여전히 미결이다.** D-5는 *누가 보는가*를 정했고 *얼마나 오래 남는가*·
*파기 요청에 어떻게 답하는가*는 정하지 않았다. `trajectory_append_only` 트리거가 UPDATE·
DELETE를 cascade까지 막으므로(M-2) 파기 경로는 설계가 필요하다.

---

## 12. 위험 평가

| # | 위험 | 확률 | 영향 | 완화 |
|---|---|---|---|---|
| **R-1** | 🚨 `model.turn`의 `cost_ref` 검증이 예외를 올려 **모델 호출이 실패**한다 | 높음 | **치명** | §8 대응 5종. T5.7·T5.8로 고정. 🔒 Phase 5 게이트의 필수 항목 |
| **R-2** | 트레이스가 DB 왕복을 늘려 tick 지연·커넥션 압박 | 중간 | 높음 | `record_run`이 이벤트당 ~4 쿼리. ① tracer 인스턴스 공유(Phase 2)로 baseline 재등록 제거 ② run별 identity/baseline 캐시 도입 ③ 통합테스트에서 **지연을 측정하고 기록** |
| **R-3** | traceparent 파생이 재개에서 갈라져 trace가 쪼개진다 | 중간 | 중간 | A-2 결정론. T3.3으로 고정. resume 통합테스트 |
| **R-4** | baseline 승번 없이 어휘를 바꿔 기존 tenant에서 `register_baseline` 예외 | 낮음 | 높음 | A-6. Phase 1–6은 **내용 불변**. Phase 7에서 필요하면 `runtime-v4` + `revision=4` 신규 등록 |
| **R-5** | 로그 폭주로 운영 로그 비용·가독성 악화 | 중간 | 중간 | T1.7 억제 카운터. 사유 키를 유한 집합으로 |
| **R-6** | 게이트웨이 seam이 **redaction을 우회**하는 경로를 연다 | 낮음 | **치명** | T5.9. `test_langfuse_boundary.py` 상시 GREEN 유지. 🔒 봉투는 항상 `prepare_trace_export`를 지난다 |
| **R-7** | 짝 센서(T2.3·T5.10)가 리팩터로 실명한다 | 중간 | 중간 | AST 기반 + **열거 하한** assert. `[[refactor-blinds-the-sensor]]` |
| **R-8** | Phase 5가 커서 중간에 머지 불가 상태가 길어진다 | 중간 | 중간 | Phase 5를 5a(게이트웨이)·5b(도구)로 쪼갤 수 있게 설계. 각각 독립 머지 가능 |
| **R-9** | Langfuse 공식 속성 이름을 잘못 짚어 UI에 안 뜬다 | 중간 | 중간 | Phase 7 착수 전 **context7 live 확인 필수**. 확인 없이 구현 금지 |

---

## 13. 롤백 전략

각 Phase는 **독립 롤백 가능**하도록 설계했다.

| Phase | 롤백 방법 | 잔여 영향 |
|---|---|---|
| 1 | 로깅 추가분 revert | 없음 — 순수 추가 |
| 2 | 조립 인자 revert | 없음 — 동작 동일, exporter만 둘로 돌아감 |
| 3 | `traceparent=None` 복귀 + `_validate_envelope` 검사 제거 | 계약 변경 revert 필요(sentinel 동기화) |
| 4 | outcome→span 매핑 revert | trajectory에 남은 과거 이벤트는 유지(append-only) |
| 5 | `trace_sink` 주입 제거(필드는 남겨도 무해) | 포트 추가는 revert 불필요(미사용 Protocol) |
| 6 | `validate_terminal` 호출부 revert | 없음 |
| 7 | 속성 추가분 + 봉투 필드 revert | 계약 변경 revert 필요 |

🔒 **공통 주의**: `agent_trajectory_events`는 **append-only**다. 롤백해도 이미 쌓인 이벤트는
남는다. 이는 정상이다 — 과거 궤적을 지우는 것이 오히려 감사 위반이다.

⚠️ **`agent_trace_baselines`는 frozen**이다. Phase 7에서 새 `baseline_ref`를 등록했다면
롤백해도 그 행은 남는다. 새 run이 구 ref를 쓰게 되므로 **혼재 baseline 예외**
(`baseline_ref_for_run`의 "mixed frozen baselines")를 확인할 것.

---

## 14. 검증 (Verification)

### 14.1 자동 — 각 Phase 게이트에서 실행

```bash
uv run ruff check src test && uv run ruff format --check src test scripts && uv run mypy src
```
```bash
uv run pytest -m "not awaiting_impl" -q
```
```bash
uv run pytest -m security -q
```

### 14.2 관통 스모크 — Phase별 1회 (⚠️ 유일한 실증)

로컬 Langfuse 기동:

```bash
docker compose -f deploy/local/langfuse/compose.yaml up -d
```

`.env`에 주입 후 API 기동 → `/tick` 1회 → Langfuse UI에서 확인:

| Phase | 확인 사항 | 실패 시 신호 |
|---|---|---|
| 1 | 잘못된 키로 바꿔 재실행 → **로그에 실패가 보인다** | 아무 일도 안 일어나면 미구현 |
| 2 | SIGTERM 후 마지막 span 도착 | 유실되면 exporter가 여전히 둘 |
| 3 | **trace 1건에 span 3개가 계층으로** | span 1개짜리 trace 3건이면 미구현 |
| 4 | 승인 run에 `approval.gate` | — |
| 5 | 모델 호출 run에 `model.turn` | — |
| 6 | terminal path 4종 판정 | — |
| 7 | 모델별 **토큰·비용이 0이 아니다** | 0이면 속성 이름이 틀렸다 (R-9) |

⚠️ **`pytest` 전체 GREEN은 이 중 무엇도 실증하지 않는다.** 현재 2,400+ 테스트가 전부
통과하면서 갭 9개가 살아 있었다.

---

## 15. 진척 추적

| Phase | 갭 | 상태 | 진척 |
|---|---|---|---|
| **0 — 유출 축소·목적지 보증** | F-1·F-3·F-4·M-1b | **Complete** (2026-08-17) | **100%** |
| **1 — 싱크 실패 가시화 (SpanExporter 층)** | G3 + SC-7 | **Complete** (2026-08-17) | **100%** |
| **2 — exporter 단일화 + 풀·캐시** | G6 | **Complete** (2026-08-17) | **100%** |
| **3S — traceparent 스파이크** | — | **Complete** (2026-08-17) | **100%** |
| **3 — trace 계층 (국소 IdGenerator)** | G2 | **Complete** (2026-08-17) | **100%** |
| **5a — 게이트웨이 모델 span (데코레이터)** | G1-b | **Complete** (2026-08-17) | **100%** |
| **5b — 도구 span** | G1-b | **Complete** (2026-08-17) | **100%** |
| **5c — 도너 도구 경계 결정** | G1-b | **Complete** (2026-08-17) | **100%** |
| **4 — 드라이버 span (`driver.call` 매핑 제거)** | G1-a | **Complete** (2026-08-17) | **100%** |
| **6 — 커버리지 판정** | G4·G8 | **Complete** (2026-08-17) | **100%** |
| 7 — 비용·토큰·readiness (투영 인자) | G5·G7 | **Partial** — 투영·3상태·**3층 운반·지속시간** ✅ / run 합계·등재 ⬜ | **80%** |

**Overall: 약 93%** (Phase 0·1·2·3S·3·4·5a·5b·5c·6 완료 + 7 80% — §10.9 잔여 6건)

**▶ 다음 실행 작업**: **Phase 5a** — 포트 + 게이트웨이 모델 span(데코레이터) + R-1 회귀 3종.
✅ 사람 결정 **D-5·D-6·D-7 전부 확정**(2026-08-17) — 착수 게이트 해제됐다. §11.1 참조.
🔒 단 D-7이 **ref-only 불변식**을 신뢰 근거로 삼으므로 Phase 5의 새 span 도 ref 만 싣는다.

**Phase 5a 착수 지점(다음 세션이 바로 집을 수 있게)**:
1. 🚨 **R-1 을 먼저 재현한다.** `model.turn` 은 `cost_ref` 없이 발화하면 raise 하고
   (`_validate_envelope` + DB CHECK 이중), `model_cost_ref` 는 정산 행이 없으면 `None` 이다 —
   단 **`or not is_prod()` 때문에 non-prod 에서는 항상 ref 를 준다.** 그래서 RED 는
   `APP_ENV=prod` 를 강제해야 공허하지 않다(X-2).
2. `TracingModelGateway(ModelGatewayPort)` **데코레이터**로 감싼다 — `_record_event` choke
   point 는 철회됐다(성공 경로 1회 호출이라 5단 순서를 낼 수 없다, X-6). 게이트웨이 본문은
   0줄 변경이 목표다.
3. 발화 지점은 **경계**다(A-5). `shadow_runtime` 과 성급히 통합하지 않는다 — 그 코드는
   `tool.call` 뒤에 **항상** `guardrail.block` 을 내고 termination 을 덮는 dry-run 규약이다.
4. 봉쇄는 `record_guarded` 를 쓴다(Phase 1). AST 짝 센서가 이미 tick 조립을 지키고 있으니
   새 발화 지점도 같은 규약으로 들어간다.
커넥션 풀(§5.3)은 의존 선언 + `app_factory` 소비자 전수 감사가 선행되므로 **별도 작업**이며
Phase 5 착수 전까지 닫아야 한다.

남은 시간 전달(C-6: 모든 span 이 0ms — `started_at == ended_at`, exporter 가 `start_time`/
`end_time` 을 넘기지 않는다)은 **Phase 7**(비용·토큰·지연)로 합친다 — 같은 투영 인자를 쓴다.

### 성공 기준 추적

- [x] SC-1 trace 1건·계층 (Phase 3) ✅ 실 Langfuse 확인 — 6 span / trace 1건 / root 1개
- [x] SC-2 모델·토큰·비용 ✅ 실 Langfuse 확인(latency=0.872 · 토큰 · 비용) — run 단위 **합계**는 잔여
- [x] SC-3 tool.call·guardrail.block (Phase 5b) ✅ — 거부/실패 구분 포함
- [x] SC-4 approval.gate (Phase 4) ✅ — `driver.call`은 완료 신호에서 **제거**됐다(§7.5)
- [ ] SC-5 실패가 로그에 (Phase 1 — **`SpanExporter` 층**)
- [x] SC-6 no_action 오판정 없음 (Phase 6) ✅ — 완료 run 은 `model_no_action` 으로 판정된다
- [ ] SC-7 🔒 트랜잭션 무해 (**Phase 1**로 이동 — 현존 위반이다, X-1)
- [ ] SC-8 🔒 3중 검사 (Phase 7 T7.3 — 키 집합·값 형식·값 PII 스캔)
- [x] SC-9 🔒 목적지 코드 보증 (Phase 0) ✅
- [x] SC-10 🔒 옵트아웃 공급자 (Phase 0) ✅

---

## 16. 레지스터 등록 (착수 시 함께)

- [x] `docs/plans/PLAN_00_index.md §1.1 Active Plan Registry`에 PLAN_51 행 추가 ✅ (2026-08-17)
- [x] `docs/plans/PLAN_00_index.md §1.1.1` 플랜 번호 범위 갱신 ✅ (`PLAN_50까지` → `PLAN_51까지`)
      ⚠️ 원안의 검색어(`PLAN_43까지`)는 본문에 없었다(X-11) — 실제 문자열을 먼저 확인하고 고쳤다
- [x] `TESTING.md`에 신규 테스트 파일·마커 등재 ✅ (Phase 0~7 전량)
- [x] `PLAN_29`(관측 계약)에서 이 플랜을 **구현 소유자**로 상호 참조 ✅
      함께 `§B:427` stale LangSmith 방언(`ls_provider`/`ls_model_name`) 정정 —
      ⚠️ 같은 문자열이 `PLAN_06:265` 에도 있었다(제가 처음 "한 곳" 이라고 셌던 것보다 하나 많다). 둘 다 고쳤다
- [ ] `PLAN_25` 현재 포인터와의 관계 정리 — 이 플랜이 현재 차단 게이트를 밀어내는지 확인

⚠️ 이 문서는 아직 **레지스터에 없다.** 등록 전에는 `/next`가 이 플랜을 찾지 못한다.

---

## 17. Notes & Learnings

> 각 Phase 완료 시 여기에 기록한다. **특히**:
> - RED 테스트가 실제로 실패한 증거(출력 일부)
> - 계획과 달라진 점과 그 이유
> - Phase 3 T3.8(root span 처리) 선택지 A/B 중 무엇을 골랐고 왜인지
> - Phase 7 속성 이름의 **출처 URL + 확인 날짜**
> - Phase 5 R-2 성능 측정 실측치

### 착수 전 기록 (2026-08-17)

- 감사에서 확인된 사실: 실 에이전트 경로 span **3종**, 전부 **별개 trace**, 실패 **무음**,
  `validate_terminal` 호출자 **0건**.
- 🔑 이 플랜의 작업 대부분은 **새 기능이 아니라 이미 있는 것을 잇는 일**이다:
  exporter는 traceparent를 지원하고(T3), `MODEL_TRACE_EVENT_ORDER`는 이미 정의돼 있고(T5.2),
  `model_cost_ref`도 있고(T5.13), `validate_terminal`도 있다(T6). **공급자와 호출자만 없다.**
- ⚠️ 그래서 가장 큰 위험이 "구현이 어렵다"가 아니라 **"이미 있는 것을 잘못 이어서 기존 경로를
  깨는 것"** 이다 — R-1이 정확히 그 형태다.
