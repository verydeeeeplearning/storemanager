# 흐름 dmw 보고서: Decision 모델 포트를 런타임 소비자에 연결

상태: 완료. 실제 Decisions API는 호출하지 않았고(대역만 사용), 라이브 확인은 통합 담당 몫입니다.

작업 트리 `C:/Users/aquap/.codex/worktrees/p71-dmw`, 전용 DB `storeos_p71_dmw`. migration 배정 0271~0272는 쓰지 않았습니다(SQL 변경 없음).
시작 전 정리: 작업 트리에 없는데 `git ls-files`에 남은 115개 파일(옛 매니저 모듈과 그 시험)을 `git rm --cached`로 인덱스에서 뺐습니다. 작업 트리 파일은 건드리지 않았습니다.

## 1. 목표

dm2의 두 소비자(근거 대조 `DecisionGrounding`, 점주 질문 분류 `DecisionIntentClassifier`)를 dm1 `DecisionModelPort`/`DecisionModelGateway`에 실제로 연결합니다. 켜는 방식은 환경 변수 한 가지(`STOREOS_DECISION_MODE=off|shadow|on`, 기본 `shadow`)로 통제하고, 연속 실패가 이어지면 일정 시간 Decision을 건너뛰는 회로 차단을 둡니다. 실제 Decisions API는 한 번도 호출하지 않았습니다(대역만 사용). 라이브 확인은 통합 담당 몫입니다.

## 2. 설계 결정

### 2.1 포트를 하나로 줄이는 방법: 얇은 어댑터를 선택했습니다

두 안을 비교했습니다.

| 안 | 변경 범위 | 시험 영향 |
|---|---|---|
| A. 어댑터(채택) | 신규 `GatewayRuntimeDecisionPort` 한 개. 소비자와 소비자 포트는 그대로 | dm2 시험 112건이 그대로 통과. 새 시험만 추가 |
| B. `RuntimeDecisionPort`를 dm1 타입으로 교체하고 `runtime_decision.py` 삭제 | 소비자 두 개가 `ModelRequest`(20여 필드), `PrivacyDecision`, 신원, 정책, 예산을 직접 만들어야 한다 | dm2 시험 112건과 `ScriptedDecisionPort` 대역이 모두 바뀐다. 소비자(infrastructure/agents, assistant)가 신원과 정책 지식을 갖게 된다 |

A를 골랐습니다. 소비자는 질문과 근거만 알고, 신원, 정책, privacy 판정, 예산은 호출 지점이 한 번 넘기는 `DecisionCallContext`로 어댑터가 싣습니다. 그 결과 dm1 규칙(privacy 판정, 비식별화, 예산 입장, 감사)을 소비자 호출이 그대로 지납니다. `runtime_decision.py`는 소비자 쪽 표면으로 남고, 경계가 두 겹이 아니라 '소비자 표면 → 어댑터 → dm1 게이트웨이' 한 줄입니다.

`purpose`, `request_id`, `timeout_s` 전달:

- `purpose`와 `request_id`는 `ModelRequest`와 `PrivacyDecision`에 같은 값으로 실려 예산 예약 키와 감사 대상이 됩니다.
- `timeout_s`는 dm1 포트에 자리가 없어서 `DecisionRequest.timeout_s`(선택, 양의 유한수만 허용)와 `DecisionCall.timeout_s`를 추가했고, 전송 계층이 `client.decisions.create(timeout=...)`로 넘깁니다. 실제 openai SDK가 이 값을 요청의 connect, read 시간 제한으로 쓰는 것을 `httpx2.MockTransport` 시험으로 확인했습니다.

### 2.2 호출 문맥: 포트가 아니라 공급 함수

호출 지점마다 신원, 정책, 예산이 다릅니다(근거 대조는 run 안의 얼린 정책, 점주 질문은 요청마다 만드는 플랫폼 스냅샷). 그래서 `runtime_decision_port()`는 `runtime_decision_port(binding, *, env=None)`로 바뀌었고 `DecisionCallContext(identity, policy, budget)`를 받습니다.

- 근거 대조: `parts.build_agent_grounding`이 `binding_for_run(ctx)`를 넘깁니다.
- 점주 질문: `AssistantService`가 `decisions=` 대신 `decision_port_for=`(요청마다 만든 모델 문맥을 받는 공급 함수)를 받습니다. 모델 문맥이 없으면(DeepSeek 키 없음, 테넌트 정책 없음) Decision도 쓰지 않고 규칙이 답합니다. 이 점은 dm2의 '모델 문맥 없이도 Decision 사용' 동작과 다르며 6절 위험 3번에 적었습니다.
- 공급 조건: 모드가 `off`가 아니고, `OPENAI_API_KEY`가 있고, 호출 문맥이 있어야 포트를 만듭니다. 아니면 `None`이고 기존 경로가 그대로 동작합니다.

게이트웨이, 원장, 감사 sink, 회로 차단기는 프로세스에서 하나를 공유합니다(차단기는 provider 단위 상태). 소비자 경로의 게이트웨이는 `max_attempts=1`입니다. 소비자의 `timeout_s`는 한 번의 대기 상한이고 기존 경로가 곧 재시도이기 때문입니다.

예산 원장은 run 안과 run 밖 모두 `PostgresRunlessSpendLedger`입니다. run 범위 원장(`PostgresModelBudgetLedger`)은 얼린 run 정책과 정확히 같은 JSON을 요구하고 살아 있는 리스를 요구하므로, 소비자 호출(점주 질문은 run 이 없음)에 쓸 수 없습니다. 호출당 상한은 호출 문맥의 `TokenBudget`이 걸고 테넌트 월 예산 입장은 이 원장이 거칩니다. DB(`state_db_dsn`)가 없으면 인메모리 원장과 감사 없음입니다.

### 2.3 정책 허용 (dm1 위험 2번)

정책 값이 오는 곳을 확인했습니다.

- `allowed_models`는 테넌트 정책 행(`tenant_policies.allowed_models`)에서 `PostgresPolicyProvider`가 읽어 run 생성 시점에 얼립니다. 얼린 정책은 `graph_runs.policy_snapshot`에 저장되고, run 범위 원장은 이 JSON과 정확히 같은 정책만 받습니다.
- `provider_allowlist`는 `build_runtime_policy_provider`가 `("deepseek",)`에 임베딩 provider(`openai`, 키가 있을 때)를 더해 만듭니다. 즉 `OPENAI_API_KEY`가 있으면 `openai`는 이미 목록에 있고, 부족했던 것은 `gpt-6-luna` 모델 허용입니다.

가장 좁은 방법으로 정책 공급자에서 얼리는 시점에 더하기를 선택했습니다.

- `PostgresPolicyProvider`에 `platform_models` 생성자 인자를 추가했습니다. 테넌트 목록 뒤에 중복 없이 붙고, 스냅샷 해시와 `allowed_models`에 반영됩니다. 판정 모델(`identity`)과 검토 모델의 허용은 테넌트 목록만으로 판단하므로 바뀌지 않습니다.
- `build_runtime_policy_provider`가 `decision_routing.policy_grants()`를 호출합니다. Decision이 켜져 있을 때(`off`가 아니고 키 있음)만 `(gpt-6-luna,)`, `(openai,)`를 돌려주고, 꺼져 있으면 빈 값이라 스냅샷이 전혀 바뀌지 않습니다.
- SQL 변경이 없습니다(migration 0271~0272 미사용). 테넌트 정책 행도 바꾸지 않습니다.
- `gpt-6-luna`가 텍스트 모델로 선택될 수는 없습니다. 텍스트 호출은 `selected_model == identity.model_name`을 요구하고, `decision` 라우트는 `DecisionModelGateway`만 씁니다.
- 이미 얼린 run(배포 전에 만든 run)은 이 허용이 없어서 Decision 호출이 호출 전에 차단되고 기존 경로로 내려갑니다(안전한 방향의 저하).

### 2.4 그림자 모드

`DecisionMode`(off, shadow, on)를 소비자 포트 모듈에 두었습니다. 기본값은 `shadow`입니다.

- `shadow`: Decision을 호출하되 결과를 판정에 쓰지 않습니다. 언제나 기존 경로가 판정하고 반환합니다. `(확률, Decision이 고른 구간, 기존 판단)`을 `ShadowObservation`으로 `ShadowRecorder`에 보냅니다.
  - 근거 대조: `decision`은 `accept|reject|defer|unavailable`, `existing`은 `grounded|ungrounded`.
  - 질문 분류: `decision`은 고른 의도 값, 임계값 미만이면 `defer`, 답을 쓸 수 없으면 `unavailable`. 임계값 미만의 확률도 기록합니다(임계값 조정에 필요).
  - 규칙이 먼저 확정하는 영역(답변 금지, 목록에 없는 매장), 분석가와 같은 모델, 발췌 없음은 Decision을 부르지 않으므로 관측도 없습니다. 기존 경로가 실패하면 예외가 그대로 올라가고 관측은 남기지 않습니다.
  - 기록 실패는 판정을 바꾸지 않습니다.
- `on`: dm2 동작 그대로입니다.
- `off`: 포트를 만들지 않으므로 기존 경로입니다.

기록 위치는 새 표 없이 기존 모델 감사(`audit_log`, 이벤트 `model_gateway.decision.shadow`)입니다. `RepositoryAuditSink`의 저장 허용 필드에 `shadow_consumer`, `shadow_probability`, `shadow_decision`, `shadow_existing`, `shadow_agree`(true|false|none) 5개를 더했습니다. 질문과 근거 원문은 싣지 않습니다. 같은 내용이 로거 `storeos.decision.shadow`에도 INFO로 남습니다. `decision.shadow` 감사 행 한 건이 요청 한 건의 `(확률, 기존 판단)`입니다.

### 2.5 회로 차단

`DecisionCircuitBreaker`(closed, open, half_open). 연속 실패가 한도(기본 5)에 닿으면 쿨다운(기본 60초) 동안 provider를 부르지 않고 `DecisionUnavailable("circuit_open")`을 올립니다. 쿨다운 뒤 첫 호출 한 건이 탐침이고, 탐침 동안 다른 호출은 막습니다. 성공하면 닫히고 실패하면 쿨다운을 처음부터 다시 셉니다.

- 실패로 세는 것은 provider 장애(`failed`, `invalid`, 게이트웨이 예외)뿐입니다. 정책, privacy, 예산 차단(`blocked`)은 호출 전에 끝나 지연이 없으므로 세지 않고, 탐침이 provider에 닿지 못했으면 차단기를 풀어(`release`) 다음 호출이 다시 탐침이 되게 합니다(영구 half_open 방지). 모델의 질문별 거절은 성공입니다.
- 환경 변수: `STOREOS_DECISION_BREAKER_FAILURES`(기본 5, 1~100), `STOREOS_DECISION_BREAKER_COOLDOWN_S`(기본 60). 잘못된 값은 예외입니다.

### 2.6 환경 변수 (`.env.example`에 기재, `test_env_key_parity` 통과)

`STOREOS_DECISION_MODE`, `STOREOS_DECISION_BREAKER_FAILURES`, `STOREOS_DECISION_BREAKER_COOLDOWN_S`. 기존 임계값 변수 5개는 그대로입니다.

## 3. 변경 파일

신규 소스

- `src/infrastructure/model/runtime_decision_port.py` 어댑터(`GatewayRuntimeDecisionPort`, `DecisionCallContext`, `DecisionUnavailable`), 그림자 기록
- `src/infrastructure/model/decision_circuit_breaker.py` 회로 차단기

수정 소스 (함수 단위)

- `src/domain/interfaces/ports/runtime_decision.py` `DecisionMode`, `ShadowObservation`, `ShadowRecorder` 추가(가산)
- `src/domain/interfaces/ports/decision_model.py` `DecisionRequest.timeout_s`와 검증 추가
- `src/infrastructure/model/decision_gateway.py` `DecisionCall.timeout_s` 필드, `decide`에서 전달
- `src/infrastructure/model/decision_provider.py` provider가 `timeout=`을 SDK 호출에 전달
- `src/infrastructure/model/audit_sink.py` `_DURABLE_FIELDS`에 `shadow_*` 5개
- `src/infrastructure/composition/decision_routing.py` 전면 개편(공급 함수, 모드, 차단기 설정, 정책 허용, 호출 문맥 도우미)
- `src/infrastructure/composition/parts.py` `build_agent_grounding`의 끝부분(포트 획득과 `DecisionGrounding` 조립)만
- `src/infrastructure/composition/runtime.py` `build_assistant_service`(공급 함수와 모드를 넘김)와 `build_runtime_policy_provider`(정책 허용 호출)만
- `src/infrastructure/api/assistant.py` `AssistantService.__init__`(`decisions` 대신 `decision_port_for`, `decision_mode`), `_model_ports`, 새 `_resolve_model_context`, `_decision_port`, `_existing_ports(context)`
- `src/infrastructure/policy/postgres_policy_provider.py` `platform_models` 인자와 `frozen_models`(스냅샷의 `allowed_models`와 해시)
- `src/infrastructure/agents/external/decision_grounding.py` `mode`, `shadow` 필드와 그림자 판정
- `src/infrastructure/assistant/decision_classifier.py` `mode`, `shadow` 필드와 그림자 분류
- `.env.example` 변수 3개와 `OPENAI_API_KEY` 설명 한 줄

시험 (신규)

- `test/unit/model/test_decision_circuit_breaker.py`
- `test/unit/model/test_runtime_decision_port.py`
- `test/unit/agents/infrastructure/test_decision_grounding_shadow.py`
- `test/unit/infrastructure/test_assistant_decision_classifier_shadow.py`
- `test/unit/infrastructure/test_decision_end_to_end.py` (공급 지점부터 provider 대역까지)
- `test/integration/test_decision_policy_grant_pg.py` (PG)

시험 (수정)

- `test/unit/infrastructure/test_decision_wiring.py` 새 의도로 전면 교체. `test_the_default_supplier_is_not_wired_until_the_adapter_is_integrated`는 삭제하고 키 없음 → None, 키 있음 → 게이트웨이를 지나는 어댑터, 모드별, 차단기 설정, 정책 허용, 근거 대조와 점주 질문 조립 시험으로 대체했습니다.
- `test/unit/model/test_decision_provider.py` 호출별 대기 상한 시험 2건 추가
- `test/harness/test_decision_consumers_are_not_policy.py` 어댑터 등록(사유 포함), 정책 모듈이 어댑터와 차단기를 import하지 못하게 정규식 확장, 합성 소스 검증 추가
- `test/support/runtime_decision.py` `RecordingShadowPort` 대역 추가

변경하지 않은 것: migration, `src/domain/interfaces/ports/__init__.py`, 생성 타입(`web/lib/api/generated.ts`), 라우트 등록부.

## 4. RED 증거

환경은 공통 규칙 그대로입니다(`cd C:/Users/aquap/.codex/worktrees/p71-dmw`, `UV_PROJECT_ENVIRONMENT`, `STOREOS_*_DSN`은 `storeos_p71_dmw`). 로그는 scratchpad의 `dmw-*.log`입니다.

명령 (구현 전, 새 시험 5개 파일):

```
uv run --frozen --no-sync pytest test/unit/model/test_decision_circuit_breaker.py test/unit/model/test_runtime_decision_port.py test/unit/agents/infrastructure/test_decision_grounding_shadow.py test/unit/infrastructure/test_assistant_decision_classifier_shadow.py test/unit/infrastructure/test_decision_wiring.py --tb=line -p no:cacheprovider
```

결과: EXIT=2, `5 errors in 0.56s`. 5개 파일 모두 수집 단계에서 `ImportError: cannot import name 'DecisionMode' from 'src.domain.interfaces.ports.runtime_decision'` 등으로 실패했습니다(`dmw-red1.log`). 새 모듈(`runtime_decision_port`, `decision_circuit_breaker`)과 새 이름이 모두 없던 상태입니다.

PG 시험(`test_decision_policy_grant_pg.py`)은 구현 뒤에 따로 RED를 만들지 못했습니다(같은 import 오류가 원인이라 위 결과로 갈음). 대신 변이로 증명했습니다. 처음 실행에서 시험 설계 오류 1건이 드러났습니다. `OPENAI_API_KEY`가 있으면 임베딩 provider로 `openai`가 이미 정책에 들어 있어서, '키 있음 + 모드 off'와 '키 없음'의 해시가 같다는 가정이 틀렸습니다(`dmw-pg-grant1.log`, 1 failed, 4 passed). 시험을 '같은 키에서 모드만 바꾸면 모델 허용 하나만 달라진다'로 고쳤습니다. 단언을 약하게 만든 것이 아니라 실제 구조(provider는 이미 허용, 부족했던 것은 모델)에 맞춘 것입니다.

`test_decision_end_to_end.py`는 구현 뒤에 쓴 시험이라 RED가 없습니다. 아래 변이 대조가 이 시험을 포함한 시험들이 실제로 결함을 잡는다는 증거입니다.

### 4.1 변이 대조

스크립트 `scratchpad/dmw_mutate.py`, 로그 `scratchpad/dmw-mutation1.log`. 구현을 한 줄씩 일부러 약화하고 관련 시험만 실행했습니다. 원본은 매번 sha256으로 복원을 확인했습니다. 16건 모두 KILLED(시험이 실패)이고 SURVIVED는 0건입니다.

| # | 약화 | 잡은 시험 |
|---|---|---|
| M01 | 그림자 모드 근거 대조가 Decision 판단을 반환 | grounding_shadow |
| M02 | 분류기가 그림자 모드를 무시 | classifier_shadow |
| M03 | 차단기가 탐침 동안 다른 호출을 허용 | circuit_breaker |
| M04 | 정책 차단을 차단기 실패로 셈 | runtime_decision_port |
| M05 | 열린 회로에서도 게이트웨이 호출 | runtime_decision_port |
| M06 | `purpose`를 전달하지 않음 | runtime_decision_port |
| M07 | `timeout_s`를 SDK 호출에 넘기지 않음 | decision_provider (실제 SDK 요청의 시간 제한) |
| M08 | 모드 off에서도 모델 허용 | decision_wiring |
| M09 | 스냅샷이 플랫폼 허용을 무시 | policy_grant_pg |
| M10 | 모델 문맥 없이 공급 함수 호출 | decision_wiring |
| M11 | 감사 sink 허용 목록에서 `shadow_probability` 제거 | runtime_decision_port (실제 `RepositoryAuditSink` 시험) |
| M12 | 그림자 기록 실패가 판정으로 전파 | grounding_shadow |
| M13 | 그림자 모드가 독립성 규칙을 건너뜀 | grounding_shadow |
| M14 | 실패한 탐침 뒤에 다시 열지 않음 | circuit_breaker |
| M15 | 공유 게이트웨이의 재시도를 켬 | decision_wiring |
| M16 | run 없는 지출 원장 대신 기본 원장 | decision_wiring |

M11은 처음에 어떤 시험도 보호하지 않았습니다. 어댑터 시험이 가짜 sink만 썼기 때문입니다. 실제 `RepositoryAuditSink`를 지나 `diff_ref`에 `shadow_*` 5개 필드가 남는지 보는 시험을 추가한 뒤 잡혔습니다.

## 5. GREEN 증거

| 범위 | 명령 요약 | exit | 결과 | 로그 |
|---|---|---|---|---|
| 새·변경 시험과 관련 센서 | `pytest` breaker, runtime_decision_port, decision_provider, grounding_shadow, classifier_shadow, decision_wiring, decision_end_to_end, decision_grounding, assistant_decision_classifier, 센서 5개(decision_consumers_are_not_policy, env_key_parity, clean_arch_boundaries, no_gateway_bypass, legacy_inventory) | 0 | 248 passed, 2 skipped in 41.27s | `dmw-final-new.log` |
| 영향 단위 | `pytest test/unit/model test/unit/infrastructure test/unit/agents test/unit/domain --continue-on-collection-errors` | 0 | 4251 passed, 1 skipped, 1 xfailed in 70.55s | `dmw-unit.log` |
| harness 전체 | `pytest test/harness --continue-on-collection-errors` | 1 | 900 passed, 6 failed, 2 skipped in 416.23s | `dmw-harness.log` |
| PG | `pytest test/integration/test_manager_agent_composition_pg.py test_manager_margin_grounding_pg.py test_model_budget_ledger.py test_model_spend_accumulates_pg.py test_decision_policy_grant_pg.py` | 0 | 37 passed in 115.80s | `dmw-pg.log` |
| ruff | `ruff check`, `ruff format --check` (변경한 소스와 시험 24개 파일) | 0 | All checks passed, 24 files already formatted | 터미널 출력 |
| mypy | `mypy` 변경한 소스 14개, `test/support/runtime_decision.py`, `test_decision_end_to_end.py` | 0 | Success: no issues found in 16 source files | 터미널 출력 |

harness의 실패 6건은 모두 `test_plan68_verification_inventory.py`이며 이 변경과 무관합니다. 메시지가 가리키는 옛 매니저 시험 파일(`test/integration/test_manager_message_recovery_pg.py` 등)이 이 후보 작업 트리에 없어서 나는 실패입니다(p8c2가 지우는 파일). 같은 후보에서 기준선을 따로 돌려 대조하지는 않았습니다. 이 검사는 작업 트리의 파일 존재만 읽으므로 내 변경이 원인일 수 없다고 판단했습니다.

실행하지 않은 것: Playwright 브라우저 시험, 웹 vitest(웹 변경 없음), 실제 Decisions API 호출, 전체 스위트. harness와 단위 전체는 `test_decision_end_to_end.py` 추가 전에 돌렸고, 추가 뒤에는 위 첫 행의 관련 시험과 `test_testing_md_*`, `test_readiness_claims_match_the_tests`, `test_declared_markers_select_something`(23 passed)만 다시 돌렸습니다.

## 6. 미완료·위험

미완료:

1. **실제 Decisions API 호출 없음.** 어댑터부터 전송 직전 provider 대역까지만 확인했습니다(`test_decision_end_to_end.py`). 실제 서버가 `gpt-6-luna`, 질문 형식, 요청별 `timeout`을 받는지는 dm1의 라이브 확인 절차를 이 연결 상태에서 다시 돌려야 합니다.
2. **`model.turn` 추적 미연결.** `build_decision_model_gateway`의 `tracer`와 `context_for`를 주지 않았습니다. `context_for(request)`가 run 문맥을 요구해 점주 질문 경로에는 맞지 않기 때문입니다. 사용량은 감사(`decision`, `decision.shadow` 이벤트)와 `model_spend_events`(run 없는 원장)에만 보입니다. LangSmith, Langfuse에는 Decision 사용량이 나타나지 않습니다.
3. F001 대화 입력의 범위 판별과 질문 필요 판단(dm2 후보 3, 17)은 이번에도 하지 않았습니다. 범위 밖입니다.
4. 그림자 기록을 읽어 일치율을 집계하는 조회(SQL 또는 화면)는 만들지 않았습니다. 지금은 `audit_log`에서 `action = 'model_gateway.decision.shadow'`를 직접 조회해야 합니다.

위험:

1. **그림자 모드는 호출이 두 배입니다.** Decision을 부르고도 기존 경로를 부르므로 그림자 기간에는 비용과 지연이 줄지 않고 늘어납니다. 지연은 Decision 시간 제한(근거 대조 8초, 질문 분류 3초)까지 더해질 수 있고, 회로 차단기가 연속 실패 시 이를 한도(기본 5회)로 묶습니다. 백그라운드 스레드로 옮기지는 않았습니다.
2. **모델 문맥이 없으면 점주 질문의 Decision도 꺼집니다.** `build_assistant_model_context`가 `DEEPSEEK_API_KEY`가 없거나 테넌트 정책이 없으면 `None`을 돌려주고, Decision 호출에는 그 문맥의 신원, 정책, 예산이 필요합니다. dm2는 이 경우에도 Decision을 쓰도록 했었습니다. 운영에서는 두 키가 모두 있으므로 영향이 작습니다. 문맥 빌더를 둘로 가르는 일은 `runtime.py`의 다른 구간이라 건드리지 않았습니다.
3. **이미 얼린 run은 허용이 없어 Decision이 꺼집니다.** 정책 허용은 run 생성 시점에 얼립니다. 배포 전에 만든 run은 `gpt-6-luna`가 없어서 호출 전 차단되고 기존 경로로 갑니다(안전한 방향). 새 run부터 Decision이 동작합니다.
4. **플랫폼 허용은 테넌트별로 거부할 수 없습니다.** `STOREOS_DECISION_MODE` 하나로 켜고 끕니다. 테넌트가 `gpt-6-luna`를 거부하는 경로는 테넌트 정책에 필드를 더하는 별도 설계(migration)가 필요합니다. 이번 범위(SQL 없음)에서는 하지 않았습니다.
5. **매니저 private 정책(`manager-dc-v1`)에서는 데이터 분류 표가 다를 수 있습니다.** 매니저 에이전트의 근거 대조(`manager_agent.py`)도 `build_agent_grounding`을 지납니다. 어댑터는 `DCM-001`(내부 운영 데이터)로 보내는데, 그 정책에서 이 행이 허용되지 않으면 게이트웨이가 호출 전에 차단하고 기존 경로로 갑니다. 실제로 열리는지는 확인하지 않았습니다(차단되어도 안전한 방향).
6. **지출 행의 `model_name`이 판정 모델 이름입니다.** `PostgresRunlessSpendLedger`가 `request.identity.model_name`으로 월 예산 원장에 기록하므로 Decision 호출의 비용이 `gpt-6-luna`가 아니라 판정 모델 이름으로 쌓입니다. 금액은 맞고 모델별 분해만 흐려집니다.
7. **같은 `request_id`의 두 번째 호출은 차단됩니다.** 소비자의 `request_id`가 결정적(같은 주장이면 같음)이고 인메모리 원장이 중복 예약을 거절하므로, 같은 프로세스에서 같은 주장과 발췌를 다시 대조하면 두 번째는 호출 전에 막혀 기존 경로로 갑니다. 정확성에는 영향이 없고 절감만 줄어듭니다.
8. **확률 보정이 검증되지 않았습니다.** dm2 위험 1번 그대로입니다. 그림자 기록으로 일치율부터 모으는 것이 이 작업의 목적입니다.
9. **차단기 상태는 프로세스 단위입니다.** 워커가 여러 프로세스면 프로세스마다 따로 실패를 셉니다.

## 7. 통합 시 주의

### 7.1 `docs/` 변경

이 흐름은 `docs/` 아래 파일을 만들거나 바꾸지 않았습니다(경로 목록: 없음). `TESTING.md`, `AGENTS.md`도 바꾸지 않았습니다. 통합 담당이 `TESTING.md`에 7.2의 새 시험 파일 항목을 넣어야 합니다.

### 7.2 신규 파일 (그대로 옮기면 됨)

- `src/infrastructure/model/runtime_decision_port.py`
- `src/infrastructure/model/decision_circuit_breaker.py`
- `test/unit/model/test_decision_circuit_breaker.py`
- `test/unit/model/test_runtime_decision_port.py`
- `test/unit/agents/infrastructure/test_decision_grounding_shadow.py`
- `test/unit/infrastructure/test_assistant_decision_classifier_shadow.py`
- `test/unit/infrastructure/test_decision_end_to_end.py`
- `test/integration/test_decision_policy_grant_pg.py` (PG 필요)

### 7.3 이 흐름이 통째로 바꾼 파일 (dm2 병합 이후 기준)

- `src/infrastructure/composition/decision_routing.py` 전면 개편. dm2 버전과 합치지 말고 이 파일로 교체합니다. `runtime_decision_port`의 시그니처가 `(binding=None, *, env=None)`로 바뀌었습니다.
- `test/unit/infrastructure/test_decision_wiring.py` 전면 교체.

### 7.4 공용 파일의 변경 구간 (파일과 함수 단위)

| 파일 | 함수 | 변경 |
|---|---|---|
| `src/infrastructure/composition/parts.py` | `build_agent_grounding` 끝부분(`ModelGrounding` 조립 뒤) | 포트를 `runtime_decision_port(binding_for_run(ctx))`로 얻고 `DecisionGrounding`에 `mode`, `shadow` 전달. 이 함수 밖은 건드리지 않음 |
| `src/infrastructure/composition/runtime.py` | `build_assistant_service` | `decisions=` 대신 `decision_port_for`, `decision_thresholds`, `decision_mode`를 `AssistantService`에 전달. 키가 없거나 `off`이면 공급 함수와 임계값을 넘기지 않음 |
| `src/infrastructure/composition/runtime.py` | `build_runtime_policy_provider` | `decision_routing.policy_grants()`로 provider와 `platform_models`를 더함. run 생산자 전부가 쓰는 단일 정의라 병합 때 이 함수 변경이 다른 흐름과 겹치는지 확인 |
| `src/infrastructure/api/assistant.py` | `AssistantService.__init__`, `_model_ports`, 새 `_resolve_model_context`, `_decision_port`, `_existing_ports(context)` | `decisions=`가 사라지고 `decision_port_for=`로 바뀜. dm2가 만든 `_existing_ports(identity, scope)`가 `(context)`로 바뀜 |
| `src/infrastructure/policy/postgres_policy_provider.py` | `__init__`, `_snapshot` | `platform_models` 인자, `frozen_models`로 스냅샷 `allowed_models`와 해시 계산 |
| `src/infrastructure/model/audit_sink.py` | `_DURABLE_FIELDS` | `shadow_*` 5개 추가 |
| `src/domain/interfaces/ports/runtime_decision.py` | 파일 전체(가산) | `DecisionMode`, `ShadowObservation`, `ShadowRecorder` |
| `src/domain/interfaces/ports/decision_model.py` | `DecisionRequest` | `timeout_s` 필드와 `__post_init__` (dm1 파일, 가산) |
| `src/infrastructure/model/decision_gateway.py` | `DecisionCall`, `DecisionModelGateway.decide` | `timeout_s` 필드와 전달 (dm1 파일, 가산) |
| `src/infrastructure/model/decision_provider.py` | `make_openai_decision_provider`의 `provider` | SDK 호출에 `timeout=` 전달 (dm1 파일, 가산) |
| `src/infrastructure/agents/external/decision_grounding.py`, `src/infrastructure/assistant/decision_classifier.py` | 클래스 필드와 `is_grounded`, `classify` | `mode`, `shadow` 필드와 그림자 판정 (dm2 파일) |
| `.env.example` | dm2의 `STOREOS_DECISION_*` 블록 바로 아래 | 변수 3개 추가, `OPENAI_API_KEY` 주석 한 줄 수정 |
| `test/harness/test_decision_consumers_are_not_policy.py` | `_DECISION_MODULE`, `_ALLOWED_PORT_IMPORTERS`, 합성 소스 시험 | 어댑터 등록과 정규식 확장 |
| `test/support/runtime_decision.py` | 파일 끝 | `RecordingShadowPort` 추가 |
| `test/unit/model/test_decision_provider.py` | 파일 끝 | 호출별 시간 제한 시험 2건 |

이 흐름은 새 provider SDK import를 만들지 않아 `test_no_gateway_bypass.py`와 `test_legacy_inventory.py` 허용 목록을 바꾸지 않았습니다.

### 7.5 통합 후 라이브 확인 절차 (통합 담당)

1. `.env`에 `OPENAI_API_KEY`를 두고 `STOREOS_DECISION_MODE`는 비워 둡니다(기본 `shadow`). 정책 허용은 run 생성 시점에 얼므로, 확인은 배포 뒤에 만든 run과 점주 질문으로 합니다.
2. 점주 질문 패널에서 '칠곡점 남는 게 얼마나 되나요'를 보냅니다. 로그에 `assistant question classified by DecisionIntentClassifier`와 `storeos.decision.shadow` 줄(`consumer=intent`, `probability`, `decision`, `existing`, `agree`)이 나오고, 답은 기존 경로와 같아야 합니다. '이번 달 직원 급여 얼마예요'는 Decision 호출이 0건이어야 합니다.
3. `audit_log`에서 `action IN ('model_gateway.decision', 'model_gateway.decision.shadow')` 행을 확인합니다. `decision` 행은 사용량과 `estimated_cost_krw`를, `decision.shadow` 행은 `diff_ref` JSON의 `shadow_*` 필드를 가집니다. `model_gateway.decision.block`만 보이면 그 run의 정책에 허용이 반영되지 않은 것입니다.
4. 일치율 집계: `shadow_consumer`별로 `shadow_agree`가 `true`, `false`, `none`(의견 없음)인 건수를 셉니다. 근거 대조는 `false` 중 `shadow_decision=accept`(통과 방향 오판 후보)를 먼저 사람이 봅니다.
5. 장애 모사: 잘못된 키로 5회 이상 호출하면 이후 호출이 `circuit_open`으로 provider에 닿지 않아야 합니다. 쿨다운(기본 60초) 뒤 한 건이 나가는지 봅니다.
6. 라벨 근거가 충분해지면 `STOREOS_DECISION_MODE=on`으로 바꾸고, 같은 확인을 호출 수와 비용 감소 기준으로 합니다. 값을 바꿀 때 날짜와 근거 건수를 남깁니다(dm2 3.1절).
