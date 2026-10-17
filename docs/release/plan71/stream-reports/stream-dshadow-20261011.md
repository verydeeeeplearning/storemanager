# 흐름 dshadow 보고서: Decisions API 그림자 기록 집계와 Decision 호출 추적·비용 분해

상태: 과제 1(그림자 집계)과 과제 2(비용 분해)는 완료했습니다. 과제 3(추적)은 기존 C04 계약과 충돌해서 구현하지 않았고, 선택지를 6절에 적었습니다. 실제 Decisions API, LangSmith, Langfuse는 호출하지 않았습니다.

작업 트리 `C:/Users/aquap/.codex/worktrees/p71-dshadow`, 전용 DB `storeos_p71_dshadow`. dmw 변경은 이 트리에 이미 들어 있습니다. migration은 쓰지 않았습니다(배정된 0289 미사용). 새 환경 변수, 새 라우트, 화면, OpenAPI 변경도 없습니다.

## 1. 목표

1. 그림자 기록 집계: `audit_log`의 `model_gateway.decision.shadow` 행을 소비자별, 기간별로 읽어 일치율, Decision 판단별 건수, 확률 구간별 건수를 내는 읽기 포트, PG 구현, 운영자 스크립트를 만듭니다.
2. 비용 분해(dmw 위험 6): Decision 호출의 월 예산 원장 예약 행이 판정 모델 이름 대신 `gpt-6-luna`로 남게 합니다. 월 예산 합계와 상한 경계는 바뀌지 않음을 함께 단언합니다.
3. 추적(dmw 미완료 2): run 문맥이 없는 점주 질문 경로의 Decision 호출을 `model.turn` 또는 기존 계약에 맞는 span으로 남깁니다. 설계가 C04 계약과 충돌하면 구현하지 않고 선택지를 적습니다.

## 2. 설계 결정

### 2.1 그림자 집계

- 구조는 포트(도메인) → PG 구현(인프라) → 접기 규칙(도메인 서비스) → 스크립트입니다. 읽기 포트는 'SQL로 묶은 건수'만 돌려주고(`ShadowGroup`), 일치율과 구간 통계로 접는 일은 순수 서비스(`build_shadow_report`)가 합니다. 그래서 접는 규칙은 DB 없이 시험하고, SQL은 PG에서 독립 정답과 대조합니다.
- 묶음 키는 소비자, 기간 시작 날짜, Decision 판단, 기존 판단, 일치 표시(`shadow_agree`), 확률 구간입니다. 요청 식별자(`target`, `request`), `actor_id`, `run_id`, `tenant_id`는 SELECT하지 않으므로 출력에 나올 수 없습니다.
- 테넌트 범위는 두 겹입니다. 트랜잭션 로컬 GUC(RLS)와 질의의 `tenant_id = %s`입니다. 서비스 권한 연결(RLS 우회)로 실행해도 다른 테넌트의 행은 세지 않습니다. 읽기 전용 트랜잭션(`SET TRANSACTION READ ONLY`)입니다. 여러 테넌트를 합치는 질의는 만들지 않았습니다.
- 확률 구간은 10개이고(`PROBABILITY_BINS`), 구간 번호는 DB에서 `floor(p * 10)`으로 정합니다(1.0은 마지막 구간). `shadow_probability`는 문자열이므로 숫자 모양 검사를 통과한 값에만 `CASE`로 변환하고, 비었거나 읽을 수 없거나 0~1 밖이면 '구간 없음'으로 따로 셉니다. 읽을 수 없는 행 하나가 보고 전체를 실패시키지 않습니다.
- 기간 단위는 `all`, `day`, `week`(월요일 시작), `month`이고 날짜는 한국 시간(`Asia/Seoul`)입니다. 월 예산 원장이 쓰는 달력과 같습니다. 범위는 `[since, until)`입니다.
- 일치율은 Decision이 의견을 낸 행만 분모로 삼습니다(`agree / (agree + disagree)`). `defer`와 `unavailable`은 `no_opinion`이며, 의견이 없으면 일치율은 `None`입니다. `agree` 값이 `true/false/none`이 아니면 `unrecognized`로 따로 세어 기록 계약이 어긋난 것을 드러냅니다.
- 보정 확인용으로 근거 대조(`grounding`)는 구간마다 기존 판단이 '근거 있음'인 건수(`existing_positive`)를 셉니다. 질문 분류(`intent`)는 이 값이 없고, 구간의 일치율을 봅니다. 기준은 사람 라벨이 아니라 기존 경로의 판단입니다.
- `on` 전환 임계값은 정하지 않았습니다. 스크립트도 보고서도 숫자 기준을 내놓지 않습니다.

### 2.2 비용 분해

월 예산 원장 예약 행(`tenant_monthly_model_budget_reservations.model_name`)은 `PostgresRunlessSpendLedger.reserve`가 `request.identity.model_name`으로 적고 있었습니다. 지출 표(`model_spend_events.model_name`)는 정산 사용량의 이름을 쓰므로 이미 `gpt-6-luna`였고, 틀린 곳은 월 예산 원장 하나였습니다. `request.model_route == "decision"`일 때 `DECISION_MODEL`을 적는 함수 `_booked_model_name`을 두었습니다. 이 이름은 월 합계와 상한 비교에 쓰이지 않아 입장 판정은 같습니다(시험으로 단언). 예약 행은 정산 때 이름을 바꿀 수 없는 트리거가 걸려 있어서 처음부터 맞게 적는 방법뿐입니다. embedding, review 경로는 범위 밖이라 그대로 두었습니다(같은 종류의 이름 흐림이 있을 수 있으나 건드리지 않음).

### 2.3 추적: 구현하지 않은 이유

6절 '과제 3'에 적었습니다.

## 3. 변경 파일

신규 소스

- `src/domain/interfaces/ports/decision_shadow_report.py` 읽기 포트(`ShadowRecordReader`)와 묶음(`ShadowGroup`). 새 모듈이며 `ports/__init__.py`는 바꾸지 않았습니다.
- `src/domain/services/decision_shadow_report.py` 접기 규칙(`build_shadow_report`, `ShadowReport.as_payload`)
- `src/infrastructure/persistence/decision_shadow_reader.py` PG 구현(`PostgresDecisionShadowReader`)
- `scripts/ops/decision_shadow_report.py` 운영자 스크립트

수정 소스

- `src/infrastructure/model/spend_ledger.py` `_booked_model_name` 추가와 `reserve`의 `model_name=` 한 줄. import 한 줄(`DECISION_MODEL`). 파일은 CRLF를 유지했습니다.

신규 시험

- `test/unit/domain/test_decision_shadow_report.py` (14건)
- `test/integration/test_decision_shadow_report_pg.py` (PG, 17건: 독립 정답 대조, 테넌트 격리, 다른 이벤트 제외, 반개방 범위와 한국 날짜, 주·월, 읽을 수 없는 확률, 스크립트 4건과 인자 거부 7건)
- `test/integration/test_decision_spend_model_name_pg.py` (PG, 4건)

수정한 기존 시험, migration, 문서(`TESTING.md` 포함): 없음.

## 4. RED 증거

공통 환경은 preamble 그대로이며 로그는 `scratchpad/dshadow-*.log`입니다.

### 4.1 비용 분해

`uv run --frozen --no-sync pytest test/integration/test_decision_spend_model_name_pg.py --tb=short -p no:cacheprovider` (구현 전) EXIT=1, `1 failed, 3 passed` (`dshadow-red2.log`). 실패는 `test_a_decision_call_is_booked_under_the_decision_model_in_both_spend_tables`의 `assert 'deepseek-chat' == 'gpt-6-luna'`로, 월 예산 원장 예약 행이 판정 모델 이름이던 실제 결함입니다. 나머지 3건(월 합계와 상한 경계 불변, 재시작 뒤 중복 요청 차단, 텍스트 호출의 이름 유지)은 수정 전에도 통과하는 회귀 방지 시험입니다.

### 4.2 그림자 집계

구현 전 `pytest test/unit/domain/test_decision_shadow_report.py test/integration/test_decision_shadow_report_pg.py` EXIT=2, `2 errors`. 포트 모듈과 서비스 모듈이 없어 수집 단계에서 `ModuleNotFoundError`입니다(`dshadow-red1.log`). 구현 뒤 시험 31건이 처음 실행에서 모두 통과했으므로 '시험이 약해서 초록'일 가능성을 변이로 점검했습니다(5절).

## 5. GREEN 증거

| 범위 | 명령 요약 | exit | 결과 | 로그 |
|---|---|---|---|---|
| 비용 분해 | `pytest test/integration/test_decision_spend_model_name_pg.py` | 0 | 4 passed | `dshadow-green-spend.log` |
| 집계 첫 실행 | `pytest test/unit/domain/test_decision_shadow_report.py test/integration/test_decision_shadow_report_pg.py` | 0 | 31 passed in 25.07s | `dshadow-green1.log` |
| dmw 시험과 센서 | `pytest` 새 단위 + `test_decision_circuit_breaker`, `test_runtime_decision_port`, `test_decision_grounding_shadow`, `test_assistant_decision_classifier_shadow`, `test_decision_wiring`, `test_decision_end_to_end`, `test_decision_gateway`, `test_decision_ledger_route`, `test_assistant_call_ceiling`, 센서 `test_clean_arch_boundaries`, `test_domain_import_order`, `test_langsmith_boundary`, `test_reassign_target_source`(actor_id 센서), `test_decision_consumers_are_not_policy`, `test_no_gateway_bypass`, `test_env_key_parity`, `test_legacy_inventory` | 0 | 244 passed, 2 skipped in 56.25s | `dshadow-green2.log` |
| 지출 원장 주변 PG | `pytest test_testing_md_counts_match_collection, test_model_spend_accumulates_pg, test_tenant_monthly_budget_pg, test_runless_spend_recovery_pg, test_budget_recovery_operator_pg, test_decision_policy_grant_pg, test_decision_spend_model_name_pg, test_decision_shadow_report_pg` | 0 | 45 passed in 81.35s | `dshadow-green3.log` |
| 센서 추가 | `test_text_io_names_its_encoding`, `test_revocation_table_has_a_single_writer` | 0 | 9 passed | 터미널 |
| 문서 줄바꿈 정리 뒤 최종 | 새 시험 3개 + 센서 6개 | 0 | 72 passed in 71.40s | `dshadow-green4.log` |
| ruff | `ruff check`, `ruff format --check` 변경 소스·시험 8개 | 0 | All checks passed, 8 files already formatted | 터미널 |
| mypy | 변경 소스 5개와 단위 시험 | 0 | Success: no issues found in 6 source files | 터미널 |

mypy를 통합 시험 2개에도 돌렸을 때 나온 9건 오류는 모두 기존 `test/fakes.py`, `test/conftest.py`(두 파일에서 이 흐름과 무관하게 이미 있던 것)이며 새 파일의 오류는 0건입니다.

변이 대조(`scratchpad/dshadow_mutate.py`, 로그 `dshadow-mutation1.log`): 구현을 한 줄씩 약화하고 관련 시험을 실행했습니다. 14건 모두 KILLED, SURVIVED 0건이고 원본은 sha256으로 복원을 확인했습니다. 항목은 테넌트 필터 제거(운영자 스크립트 시험이 잡음), 감사 `action` 필터 제거, 끝 시각 포함, 시작 시각 제외, `floor` 대신 `round`, 주 단위를 일 단위로, 한국 달력 대신 UTC, 숫자 모양 검사 제거, 0~1 범위 검사 제거, 일치율 분모에 의견 없음 포함, 알 수 없는 일치 값을 의견 없음에 합침, 긍정 건수가 전부 셈, 마지막 구간 상한 제외, 비용 분해 되돌림입니다.

실행하지 않은 것: 전체 스위트, Playwright, 웹 시험(웹 변경 없음), 실제 Decisions API 호출, 외부 관측 sink 호출.

## 6. 미완료·위험

### 과제 3: 점주 질문 경로 Decision 호출 추적 (구현하지 않음)

충돌 지점을 코드로 확인했습니다.

1. 영속이 먼저입니다. `RuntimeTracePublisher.publish*`는 `agent_trajectory_events`에 쓴 뒤 외부로 내보냅니다. 이 표의 `(tenant_id, run_id)`는 `graph_runs`를 가리키는 외래 키입니다(`0030_runtime_trajectory_eval_canary.sql`). 점주 질문은 run이 없습니다.
2. `model.turn`은 `cost_ref`가 필수(파이썬과 DB CHECK)이고, `ActiveRuntimeTracer.model_settlement`는 `model_budget_reservations`의 `(tenant_id, run_id, request_id)` 행을 찾습니다. run 없는 호출은 `model_spend_events`와 `tenant_monthly_model_budget_reservations`(source=`runless`)에 쌓이므로 이 행이 없습니다. 운영에서는 `no-cost-ref`로 `guardrail.block`이 남아, 정상 호출이 '차단'으로 보이게 됩니다.
3. 외부 sink 선택(C08)도 run의 root 시각(`PostgresTraceRootClock`이 `agent_trajectory_events`에서 읽음)에 기대고, 계층(C04)도 root `agent.run`을 전제합니다.
4. `metrics-only-v1`은 매니저 정책에만 붙습니다. 점주 질문 정책(`platform_snapshot_for`)의 trace ref는 `trace-redacted-v1`이라 본문 없는 출력으로 맞추려면 정책 분류를 새로 정해야 합니다.
5. 같은 경로의 텍스트 호출(DeepSeek 점주 질문)도 지금은 span이 없습니다. Decision만 추적하면 같은 질문의 호출 한쪽만 보입니다.
6. 외부 전송 표면을 넓히는 일이라 사용자 결정 사항입니다(C04 결함 G와 같은 종류).

선택지(추천 순):

- A. 지금은 `audit_log`를 사용량 정본으로 유지합니다(추천). `model_gateway.decision` 행에 입력 토큰, 비용, 지연, 모델 이름이 이미 남고(`diff_ref`), 과제 2로 월 예산 원장도 모델별로 맞아졌습니다. 필요하면 이 스크립트에 사용량 요약 절을 더하는 작은 작업으로 '내부에서 보이는' 상태를 만들 수 있습니다. 외부 sink에는 나타나지 않습니다.
- B. run 없는 호출용 추적 저장소를 새로 둡니다. migration 한 개(예: 0289, FK 없는 `runless_trace_events`)와 투영·발행 경로의 run 없는 변형(root 없이 단일 span, `cost_ref`는 `model-spend:{request_id}`), C08 sink 선택이 root 시각 대신 이벤트 시각을 읽도록 확장이 필요합니다. 점주 질문의 텍스트와 Decision 호출을 함께 다룰 수 있습니다. 가장 완전하지만 C03, C04, C08의 계약을 모두 넓힙니다.
- C. 질문마다 `graph_runs` 행을 만듭니다. 비추천입니다. 지출 원장 머리말이 이미 기각했듯 브리핑의 '자동 처리 중'이 질문 수만큼 올라갑니다.
- D. 영속 없이 외부 sink로 바로 내보냅니다. 비추천입니다. '영속이 정본, 외부는 파생'과 C04의 비용 일치 불변식을 깨고, 재시도 중복 제거 근거(영속 행의 `created`)가 사라집니다.
- 별개로 run 안의 근거 대조 Decision 호출은 run 문맥이 있어 span 대상이 될 수 있습니다. 다만 그 호출의 비용은 run 없는 원장(`model_spend_events`)에 쌓이므로 `model_settlement`가 찾는 `model_budget_reservations`와 어긋납니다. 이 호출을 run 범위 원장으로 옮기거나(`ModelRequest.lease_owner`, `run_version`을 어댑터가 채워야 함) `model_settlement`가 두 원장을 읽도록 넓혀야 하며, 둘 다 dmw와 C04의 결정을 다시 여는 일이라 이번 범위에서 하지 않았습니다.

### 과제 1·2의 남은 점

- 집계 단위 한계: 질문 분류에서 임계값 미만이면 고른 의도 값이 기록되지 않고 `defer`만 남습니다. 이 행은 구간 `total`에는 들어가지만 일치율에는 들어가지 않으므로, 질문 분류의 낮은 확률 구간 일치율은 표본이 줄어듭니다. 기록 형식(dmw)을 바꾸면 해결되지만 이번 범위가 아닙니다.
- 기준이 기존 경로의 판단입니다. 일치율이 높아도 기존 경로가 틀렸다면 Decision도 틀린 것을 따라간 것일 수 있습니다. 사람 라벨과의 비교는 `decision_routing.py`의 조정 계획을 따릅니다.
- 비용 분해는 앞으로 생기는 예약 행에만 적용됩니다. 이미 쌓인 예약 행(dmw 이후 그림자 기간에 쌓였다면)의 `model_name`은 판정 모델 이름으로 남아 있고, 예약 행은 수정할 수 없는 트리거가 걸려 있어서 고치지 않았습니다. 모델별 분해는 `model_spend_events`(정산 이름)를 기준으로 하면 처음부터 맞습니다.
- embedding, review 경로의 월 예산 원장 이름이 비용이 실제로 나가는 모델인지는 확인하지 않았습니다(`budget_ledger._request_model`은 이미 이 모델들을 구분함). 같은 방식으로 `_booked_model_name`을 넓힐 수 있지만 범위 밖입니다.
- 스크립트는 `STOREOS_SERVICE_DSN` 연결을 가정합니다. 시험은 admin DSN으로 실행했고, 서비스 역할의 `audit_log` SELECT 권한은 확인하지 않았습니다(reconcile 스크립트와 같은 가정).

## 7. 통합 시 주의

### 7.1 그림자 집계 사용법 (사용자가 `on` 임계값을 정할 때)

```
uv run --frozen --no-sync python -m scripts.ops.decision_shadow_report --tenant-id <테넌트 UUID> --days 7
uv run --frozen --no-sync python -m scripts.ops.decision_shadow_report --tenant-id <테넌트 UUID> --since 2026-10-01 --until 2026-10-08 --period day --format text
```

- `STOREOS_SERVICE_DSN`이 필요합니다. 읽기 전용이고 provider 호출은 0건이며 출력의 `provider_calls`가 0입니다.
- `--days N` 또는 `--since [--until]` 중 하나만 씁니다. 날짜는 한국 시간입니다. `--period`는 all(기본), day, week, month. `--format`은 json(기본), text.
- 읽는 순서: (1) 소비자별 `total`과 `agreement_rate`, `no_opinion` 비율 (2) `by_decision`에서 근거 대조의 `accept`인데 `disagree`인 건수(통과 방향 오판 후보, dmw 7.5절 4번과 같음) (3) 확률 구간별 표에서 근거 대조는 `existing_positive / total`이 구간 범위에 드는지, 질문 분류는 `agree / (agree + disagree)`가 구간 범위에 드는지 (4) `no_probability`와 `unrecognized`가 0에 가까운지. 건수가 작은 구간은 비율을 믿지 않습니다.
- 이 출력은 기준 숫자를 제시하지 않습니다. 임계값 변경은 기존 규칙대로 날짜와 근거 건수를 남기고 환경 변수로만 합니다.

### 7.2 신규 파일 (그대로 옮기면 됨)

- `src/domain/interfaces/ports/decision_shadow_report.py`
- `src/domain/services/decision_shadow_report.py`
- `src/infrastructure/persistence/decision_shadow_reader.py`
- `scripts/ops/decision_shadow_report.py`
- `test/unit/domain/test_decision_shadow_report.py`
- `test/integration/test_decision_shadow_report_pg.py` (PG 필요)
- `test/integration/test_decision_spend_model_name_pg.py` (PG 필요)

### 7.3 공용 파일 변경 구간

| 파일 | 변경 |
|---|---|
| `src/infrastructure/model/spend_ledger.py` | 모듈 상단 import 1줄(`DECISION_MODEL`), 함수 `_booked_model_name` 신설, `PostgresRunlessSpendLedger.reserve` 안 `reserve_monthly_budget_from_cursor(... model_name=...)` 인자 1줄. BUD 흐름이 같은 함수를 고치면 이 한 줄만 맞춥니다. |

`ports/__init__.py`, composition, runtime, `.env.example`, migration은 바꾸지 않았습니다.

### 7.4 문서·센서 연동 (통합 담당)

- `TESTING.md`: dmw 행(74행 부근) 또는 새 행에 위 새 시험 3개를 추가합니다. 이 흐름은 `TESTING.md`를 바꾸지 않았고 `test_testing_md_counts_match_collection`은 통과했습니다(새 파일이 목록에 없으면 센서가 요구하지 않음).
- `scripts/README.md`에 운영 스크립트 목록이 있으면 `scripts/ops/decision_shadow_report.py` 한 줄을 추가합니다(이 흐름에서는 바꾸지 않음).
- `test/harness/test_decision_consumers_are_not_policy.py`는 영향이 없었습니다(새 모듈은 Decision 포트를 import하지 않음).
- 새 시험을 `ruff`의 줄 길이(한글 2칸 계산)에 맞춰 줄바꿈했습니다. 다른 흐름의 시험과 병합해도 충돌 지점은 없습니다.
- 공유 PG에서 여러 흐름이 동시에 setup하면 `out of shared memory`가 날 수 있다는 C08 보고가 있습니다. 이 흐름의 PG 시험은 직렬로 실행해 통과했습니다.
- 통합 후 라이브 확인: 그림자 기간이 끝난 뒤 위 스크립트를 실제 DB에서 한 번 돌려 `unrecognized`, `no_probability`가 0인지와 건수가 `audit_log` 직접 조회(`SELECT count(*) ... action='model_gateway.decision.shadow'`)와 같은지 확인합니다.
