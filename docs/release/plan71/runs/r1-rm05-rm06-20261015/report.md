# R-1 첫 구현 보고: RM-05 최종 답변 검증 통합, RM-06 고객 사건 원자 전이

작성일: 2026-10-15 · 대상: [구현 계획 v3.3](../../AUTONOMOUS_REDESIGN_EXECUTION_20261015.md) R-1.3~R-1.5 · 작업 위치: W 작업 트리 `codex/plan70-phase6` (미커밋)

## 1. 요약

R-1의 첫 실제 교체 대상 두 가지를 구현했습니다. 두 변경 모두 먼저 실패하는 테스트로 반례를 재현한 뒤 고쳤습니다.

- **RM-05:** 도구 없이 끝난 run의 마지막 자유 문장이 근거 대조 없이 게시되던 경로를 막았습니다. 마진 근거를 조회한 run은 도구 답변과 종료 문장 모두 같은 대조를 지납니다.
- **RM-06:** 고객 사건 원장 저장과 매니저 Case 전이를 한 transaction으로 묶었습니다. 두 저장 사이에서 worker가 죽어도 사건만 앞서가지 않습니다.

이 변경은 정적·대역·실제 PG 검증을 마쳤습니다. 이후 사용자 승인을 받아 실제 모델과 self-host Langfuse로 변경 전과 변경 후를 비교했습니다. [비교 보고](../r1-live-trace-20261015/report.md)를 함께 읽습니다. trace 수신은 확인했습니다. 자료가 오래된 경우의 응답이 변경 전보다 나빠지는 문제가 처음 구현에서 드러났고, 사용자 결정에 따라 보류 사유 문장화와 반복 시도 중단을 추가해 해소했습니다. Agent 동작 인수(G-Compare)의 최종 판정은 사용자 결정으로 남겼습니다.

## 2. RM-05 최종 답변 직접 게시 우회

### 변경 전

`manager_answer` 도구는 `margin_claims`가 선언되면 근거와 대조한 뒤 게시합니다. 반면 두 runner는 도구가 게시하지 않고 끝난 run의 마지막 AI 문장을 `_final_answer()`로 읽어 그대로 게시했습니다. 마지막 도구 시도가 보류였을 때만 고정 안내로 바꿨습니다.

실제 반례 테스트 5건이 실패했습니다.

- 마진 조회 뒤 `margin_claims` 없이 `manager_answer`를 호출해 "마진은 150000원이고 단가 상승이 원인입니다."를 보내면 그대로 저장됩니다. 조회 결과의 마진은 132000원입니다.
- 마진 조회 뒤 도구 없이 같은 문장으로 끝나면 runner가 `final-answer`로 그대로 게시합니다.

### 변경 후

- `withheld_margin_response()`가 이번 run에서 마진 근거를 읽었는지 먼저 확인합니다. 읽었는데 주장을 선언하지 않았다면 `no_claims` 사유로 보류합니다. 도구 답변 두 가지(대화용, 운영용)가 모두 이 함수를 씁니다.
- `unverified_terminal_notice()`를 추가했습니다. 답변 도구를 한 번도 거치지 않은 종료 문장에 같은 함수를 적용하고, 보류 대상이면 고정 안내로 바꿉니다.
- `_final_answer()`가 이 두 판정을 거칩니다. 두 runner는 `_final_answer()`의 결과만 게시합니다. 이 구조는 AST 센서 테스트로 고정했습니다.
- 자유 문장에서 숫자를 정규식으로 다시 읽지 않습니다. 근거 있는 문장은 선언된 주장의 정해진 문장에서만 나옵니다.
- 마진 근거를 읽지 않은 run의 일반 답변은 이전과 같이 게시됩니다.
- 보류 사유 코드를 한국어 문장으로 풀어 고정 안내에 넣었습니다. 자료가 낡았거나 불완전한 경우(`stale_evidence`, `incomplete_evidence`)는 보류 응답에 `retryable: false`와 "다시 저장하지 말고 마치세요"라는 지시를 담아 모델의 반복 시도를 멈추게 합니다. 읽은 근거가 모두 낡았거나 불완전하면 주장 없는 답변도 첫 응답부터 같은 판정을 받습니다. 먼저 실패하는 테스트 15종을 쓴 뒤 구현했습니다.
- 실제 모델 실행에서 모델이 허용된 `claim_key` 이름을 알지 못해 답변을 게시하지 못한 사례가 나왔습니다. 도메인에 `MARGIN_CLAIM_KEYS`를 추가하고, `manager_answer` 설명과 `claim_outside_vocabulary`·`no_claims` 보류 응답(`allowed_claim_keys`)에 이름 전체를 담았습니다. 먼저 실패하는 테스트 4종을 쓴 뒤 구현했습니다.

### 의도한 동작 변경과 남는 한계

마진 조회 결과를 읽은 run은 `margin_claims`를 선언한 답변만 저장됩니다. 근거가 부분적이어서 수치를 선언할 수 없는 경우에는 "자료가 부족하다"는 설명도 고정 보류 안내로 대체됩니다. 자유 문장을 읽지 않고 이를 구분할 방법이 현재 계약에는 없습니다. 실제 모델 실행에서 이 한계가 확인되었습니다. 자료가 오래된 질문 3건 중 변경 전은 3건 모두 설명을 게시했고, 처음 구현은 고정 안내 1건만 게시했으며 2건은 답변이 가지 않았습니다. 보류 사유 문장화와 반복 중단을 넣은 뒤에는 6건 모두 사유를 풀어 쓴 고정 안내가 게시되었습니다. 다만 안내는 변경 전의 설명보다 정보가 적습니다. 이 한계는 F025 인수(AR-F025-E)에서 사용자 결정이 필요합니다. 최종 판정에 필요한 결정은 비교 보고 6절에 있습니다.

## 3. RM-06 원장 저장과 Case 전이의 분리

### 변경 전

`customer_cases.py`의 `resolve`, `reopen`, `respond_to_facts`는 사건 저장(`compare_and_set`)을 먼저 확정하고 매니저 Case 전이를 별도 transaction으로 실행했습니다. 실제 PG에서 전이 직전에 worker가 죽는 상황을 주입하자 사건은 `resolved/6`, `reopened/6`, `triaged/4`로 앞서갔고 매니저 Case는 이전 상태였습니다. 같은 요청을 다시 보내면 사건 버전 충돌이나 "이미 저장됨" 응답으로 끝나 Case 전이가 다시 만들어지지 않습니다.

### 변경 후

- `PostgresCustomerCaseRepository.compare_and_set_in_transaction()`을 추가했습니다. 호출자의 transaction 안에서 한 상태를 적용합니다.
- `PostgresCustomerCaseService._commit_with_case_transition()`이 한 transaction 안에서 사건 저장과 `transition_in_transaction()`을 함께 실행합니다. 둘 중 하나가 실패하면 모두 되돌아갑니다.
- 세 경로 모두 이 함수를 씁니다. 새 migration은 없습니다. 기존 `transition_in_transaction` 원시 함수를 재사용했고 같은 방식이 `schedules.py`에 이미 있습니다.
- `intake`는 바꾸지 않았습니다. 재접수가 같은 사건을 찾아 다시 투영하므로 재시도로 수렴합니다.

## 4. 실행한 검사와 실제 결과

| 검사 | 범위 | 결과 |
|---|---|---|
| RM-05 RED | 신규 테스트 | 실패 5건. 반례 재현 |
| RM-05 GREEN | 마진 근거·runner·답변 도구 단위 (어휘 공개 4종, 사유 문장화와 반복 중단 15종 포함) | `test_manager_margin_grounding.py` 47건 통과 |
| RM-05 영향 범위(최종) | `test/unit/agents`, `test/unit/domain`, 종속규칙 가드 | 3,416건 통과, xfail 1건 |
| RM-05 PG 연동 | `test_manager_margin_grounding_pg.py` (전용 컨테이너, `STOREOS_REQUIRE_PG=1`) | 통과 |
| RM-05 영향 범위 | `test/unit/agents` 전체 외 5개 파일·경로 | 약 1,280건 통과 |
| RM-06 RED | 실제 PG, 신규 3건 | 실패 3건. 사건만 앞서간 상태 확인 |
| RM-06 GREEN | 실제 PG 사건 18건 + API 단위 4건 | 22건 통과, skip 0 |
| RM-06 인접 | 유료 기능 문, 사건 보안, 사건 단위, projector | 75건 통과, skip 0 |
| 정적 | 변경한 파일 6개 ruff check·format, 변경한 src 4개 mypy, 최종 소스 기준 | 통과 |
| 하네스 전체 | `test/harness` 948건, 소스 고정 후 한 번 실행 | 1건 실패(위 기존 문서 예산), 2건 skip |

## 5. 하지 못한 검증

- 실제 모델 실행과 trace 수신은 사용자 승인 뒤 수행했습니다. 결과는 [비교 보고](../r1-live-trace-20261015/report.md)에 있습니다. 표본이 코드당 12건이라 비율은 일반화할 수 없고, 사례 A는 실행 한도(`max_tool_calls: 8`)로 두 코드 모두 6건이 답변을 게시하지 못했습니다.
- 모델 입출력 본문은 trace에 없으므로(`metrics-only-v1`) trace 내용 대조는 도구·판정 이벤트의 존재와 수신 여부까지만 했습니다.
- 하네스 전체(`test/harness`)는 948건 중 1건이 실패하고 2건이 skip됐습니다. 실패는 `test_agent_docs_routing.py::test_auto_loaded_context_stays_within_budget`로, 자동 적재 지침이 21,941바이트라 한도 20,000바이트를 넘었습니다. 이번 작업은 `AGENTS.md`·`CLAUDE.md`를 수정하지 않았고 두 파일은 작업 시작 전부터 미커밋 변경 상태였으므로 이번 변경과 무관한 기존 실패로 봅니다. skip 2건의 사유는 확인하지 않았습니다.

## 6. RM-01~04 호출처 (R-1.3)

| 대상 | 현재 코드 위치 | 비고 |
|---|---|---|
| RM-01 초안·검토 기본값 | `manager_propose_intents.py:103,124`의 `"status": "draft"`, `"review_required": True` | 모델에 돌려주는 JSON 문자열일 뿐 `src`와 테스트 어디서도 소비하지 않습니다. 실제 기본값은 초안 저장과 별도 승인 흐름입니다. `source_event_receipts.py`의 `review_required`는 직원 이의 제기 용도이며 이 항목과 무관합니다. |
| RM-02 운영 run 도구 | `composition/manager_agent.py:545-707`의 `operational` 분기, `required` 집합 | 운영 run은 `manager_answer`만 필수이고 `manager_propose_intents`는 대화 run에만 있습니다. |
| RM-03 고정 업무 목록 | `manager_workload_catalog.py`를 `src`의 15개 파일이 참조 | domain 5개, infrastructure 10개입니다. R2에서 소비처별로 전환합니다. |
| RM-04 기억 전체 주입 | `ManagerMemoryService.context()` → `tools/manager_memory.py:43`의 `memory_query` | R1에서 정확 조회와 선택 조회로 나눕니다. |

## 7. 환경과 재현

- 실제 PG: 이번 작업 전용 컨테이너 `storeos-r1-pg-20261015`(postgres:16.15, 127.0.0.1:55470, DB `storeos`)입니다. 기존 평가 컨테이너와 볼륨은 사용하지 않았습니다. Docker Desktop을 이번에 시작했습니다.
- 55468 포트는 Postgres가 아니라 NVIDIA Web Helper이므로 건드리지 않았습니다.
- 실행: `STOREOS_REQUIRE_PG=1`과 `STOREOS_TEST_ADMIN_DSN`·`STOREOS_TEST_APP_DSN`·`STOREOS_TEST_SANDBOX_CONTROL_DSN`을 위 컨테이너로 지정한 뒤 `uv run --frozen --no-sync pytest ...`를 한 세션씩 실행합니다.

## 8. 변경 파일

- `src/domain/services/margin_explanation.py` (어휘 공개 상수)
- `src/infrastructure/agents/tools/manager_margin_grounding.py`
- `src/infrastructure/agents/manager_runner.py`
- `src/infrastructure/persistence/customer_case_repository.py`
- `src/infrastructure/api/customer_cases.py`
- `test/unit/agents/test_manager_margin_grounding.py`
- `test/integration/test_customer_case_api_pg.py`
- `scripts/dev/r1_live_trace_eval.py`, `r1_compare_evidence.py`, `r1_run_table.py`, `r1_reset_eval_db.sh` (평가 하네스, 제품 코드가 아님)

커밋하지 않았습니다. W의 다른 미커밋 변경은 그대로 두었습니다.

## 9. R-1 게이트 상태와 이관

2026-10-15에 사용자가 RM-05를 수용으로 판정했습니다. 게이트별 상태는 다음과 같습니다.

| 게이트 | 상태 | 근거 |
|---|---|---|
| G-Build | 충족 | RM-05, RM-06 모두 먼저 실패하는 테스트를 쓴 뒤 구현했고, 정적 검사와 단위·PG 테스트가 통과했습니다. |
| G-Trace | RM-05 충족, RM-06 미수행 | RM-05 경로는 실제 모델 실행 24건 이상에서 trace 수신을 확인했습니다. RM-06(고객 사건 API)은 모델 경로가 아니어서 trace 비교를 하지 않았고, 실제 PG의 crash 주입 테스트로 대신했습니다. |
| G-Compare | RM-05 충족(사용자 판정), RM-06 결정론 비교 | RM-06은 변경 전후의 crash 주입 결과(사건만 앞서감, 함께 되돌아감)를 비교했습니다. |
| G-Retire | RM-05, RM-06 충족 | 두 경로의 옛 분기를 제거했습니다. RM-01~04는 6절의 호출처 목록과 함께 R1, R2로 넘깁니다. |

R1 이후로 넘긴 과제는 다음과 같습니다. 각각 [비교 보고](../r1-live-trace-20261015/report.md) 6절에 근거가 있습니다.

- 도구 호출 한도(`max_tool_calls: 8`)가 답변 도구를 포함해, 조회가 많은 run에서 사용자가 응답을 받지 못하는 문제
- `manager_propose_intents`의 `InvalidValue`가 run 전체를 실패시키는 문제
- 월 예산 gate가 정산 뒤에도 호출당 최악 비용(약 750원)을 합산해, 실제 비용이 4~10원이어도 13호출 만에 닫히는 동작. 설계 의도(미확인 결과가 용량을 풀지 않게 함)가 문서화되어 있어 결함으로 단정하지 않았고, 한도 설정 때 알아야 할 사실로 기록합니다.
