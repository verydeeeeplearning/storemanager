# R0 실행 보고: 도구 거부 사유 코드와 실행 증거 검사

작성일: 2026-10-15
상태: 코드와 시험은 완료했고, 미커밋 상태입니다. R0 전체는 아래 미결 항목이 남아 완료가 아닙니다.

## 1. 이번에 끝낸 일

### 1.1 S1: 도구 거부 사유를 닫힌 코드로 남김

R-1 평가에서 `max_tool_calls: 8`에 걸린 run이 `policy_denied`로 끝났지만, 어떤 거부였는지 감사 기록과 trace 어디에도 없었습니다. 거부 문장은 영어 문장이라 집계가 어렵고 도구 이름 같은 값을 담을 수 있습니다. 그래서 문장은 그대로 두고, 닫힌 어휘의 코드를 따로 실었습니다.

| 지점 | 변경 |
|---|---|
| 정책 게이트웨이 | 거부 지점 25곳이 각각 고정 코드를 반환합니다. 코드 어휘는 `TOOL_DENY_REASON_CODES`이며 특정 사유 20개와 기본값 `policy_violation`, 모두 21개입니다. |
| 영속 감사 | `audit_log.diff_ref`에 `reason_code`가 들어갑니다. 거부 문장은 기존처럼 영속하지 않습니다. |
| 실행 경계 | `ToolPolicyViolation.reason_code`가 코드를 나릅니다. 코드가 없는 기존 호출은 `policy_violation`입니다. |
| trace | 거부된 도구 호출의 `guardrail.block` span이 `storeos.termination_reason`에 코드를 담습니다. |
| run 실패 로그 | `ToolPolicyDenied`(`PermissionDenied`의 하위 예외)가 코드를 나르고, 로그에는 `ToolPolicyDenied:tool_quota_exceeded`처럼 이름과 코드만 찍힙니다. |

기존 소비자는 영향을 받지 않습니다. `ToolPolicyDenied`가 `PermissionDenied`의 하위 예외이므로 실패 분류는 그대로 `policy_denied`입니다.

### 1.2 실제 실행으로 확인한 결과

평가 환경(전용 PG 컨테이너, self-host Langfuse)에서 모델 비용이 없는 고정 응답 게이트웨이로 실행했습니다. 게이트웨이는 답하지 않고 조회 도구만 반복 호출해 run당 도구 호출 한도(8회)에 닿게 합니다. 증거는 이 폴더의 `candidate-A-1.json`입니다.

| 확인 대상 | 결과 |
|---|---|
| run 상태 | `policy_denied`, 모델 호출 9회(9번째 도구 호출이 거부됨) |
| 영속 감사 | `tool_policy.deny` 행 1건, `reason_code = tool_quota_exceeded` |
| Langfuse span | `termination_reasons = [policy_denied, tool_quota_exceeded]`, span 58건 내보내기 성공, 실패 0건 |
| 실패 로그 | `failure_class=policy_denied error=ToolPolicyDenied:tool_quota_exceeded` |

첫 실행(`first-run-wrapper-gap/`)에서는 감사 기록과 trace에는 코드가 있었지만 실패 로그가 `PermissionDenied`로만 찍혔습니다. 조회 도구 래퍼(`manager_reads.py`)가 거부 예외를 코드 없이 다시 올리고 있었기 때문입니다. 단위 시험이 예외를 손으로 만들어 이 구간을 지나가지 않아 잡지 못한 결함입니다. 래퍼를 고쳤고, 같은 모양을 소스 전체에서 찾는 AST 센서를 추가했습니다. 센서가 옛 모양을 실제로 잡는지 대조 시험도 있습니다.

### 1.3 실행 증거 일관성 검사

R-1에서 만든 평가 증거(JSON)를 기계가 읽어 증거가 끊겼는지, 제품 동작에 문제가 보이는지 알려 주는 검사를 추가했습니다.

| 구분 | 코드 | 뜻 |
|---|---|---|
| integrity | `trace_not_received`, `span_export_failed`, `trace_not_flushed` | 관측이 끊겼습니다. |
| integrity | `denial_without_code`, `denial_code_not_in_trace` | 거부 사유 코드가 없거나 trace에 나타나지 않습니다. |
| outcome | `no_user_reply`, `run_not_terminal`, `policy_denied_without_tool_denial` | 증거는 온전하고 제품 동작에 문제가 보입니다. |

저장된 증거 파일 50건에 적용한 결과는 아래와 같습니다. integrity 항목은 0건입니다. 월 예산 gate 때문에 잘린 증거 6건과 공급자 재시도 중 중단한 1건은 R-1 보고서에 사유가 있어 회귀 시험 대상(43건)에서 사유와 함께 제외했습니다.

| 항목 | 건수 |
|---|---|
| `no_user_reply` | 21건 |
| `run_not_terminal` | 1건(중단한 실행) |

`no_user_reply` 21건은 R-1에서 R1 이후로 넘긴 도구 호출 한도 문제와 같은 현상을 숫자로 보여 줍니다. 다만 21건에는 잘린 증거 6건과 이번 고정 응답 실행 1건이 포함됩니다. 실제 모델 실행 기준은 14건이며, 이 숫자를 R1 이후 개선의 비교 기준으로 씁니다.

## 2. 검증

| 항목 | 결과 |
|---|---|
| 신규 시험 `test/security/test_tool_deny_reason_code.py` | 29개 통과 |
| 신규 시험 `test/unit/evaluation/test_run_evidence.py` | 통과(저장된 실제 증거 43건 포함) |
| 보안, kernel, observability, runtime, agents 단위 시험과 구조 센서 | 통과 |
| PG 통합 시험(도구 감사, 조회 도구, 반복 행동 그래프), 전용 컨테이너 | 13개 통과 |
| ruff 형식과 검사, mypy | 변경 파일 모두 통과 |

기존 시험 중 한 건이 실패했다가 고쳤습니다. 추적 대역은 운영 코드가 부르는 모든 메서드를 갖춰야 한다는 센서(`test_every_tracer_double_implements_what_production_calls`)가, 새로 만든 대역에서 `record_many_guarded` 누락을 잡았습니다.

## 3. R0에서 아직 끝나지 않은 일

| 항목 | 상태와 이유 |
|---|---|
| S2: 불투명 참조에서 허용된 원문으로 가는 조회 경로 | 미착수. 현재 trace 정책은 모델 입출력 본문을 싣지 않는 `metrics-only-v1`입니다. 본문을 어디에 얼마나 보관할지는 개인정보와 보존 기간 결정이라 사용자 결정이 필요합니다. |
| 결원 흐름의 실제 모델 실행 관찰 | 미수행. 평가용 시드에 직원, 가용시간, 결원 데이터가 없습니다. 시드는 R3-A의 첫 작업으로 만듭니다. |
| Decision shadow 호출과 검토 모델 결과의 연결 | 미수행. 평가 환경은 Decision을 끄고 있고, 연결 계약은 R2의 Decision 소비자 계약과 함께 다룹니다. |
| ECO-01 의존성 묶음의 격리 평가 | 미수행. 격리 환경에서 패키지를 새로 설치하는 작업이라 네트워크 설치에 대한 사용자 확인이 필요합니다. |
| 운영 경보 | 작동 중이라고 표시하지 않습니다. 담당자와 수신 확인이 정해진 경보가 아직 없습니다. |
| sink, exporter, flush를 실제 프로세스와 맞추는 일 | 코드 변경 없이 확인했습니다. API와 worker가 종료 시 flush와 shutdown을 호출하고, 평가 실행에서는 실제 Langfuse 수신까지 확인했습니다. |

## 4. 다음 묶음에 넘기는 사항

- 도구 호출 한도(`max_tool_calls: 8`, 답변 도구 포함)와 `manager_propose_intents`의 `InvalidValue` 실패는 R1 이후 과제입니다. 이번에 만든 거부 사유 코드와 증거 검사로 개선 전후를 비교할 수 있습니다.
- 소스에 남은 `except ToolPolicyViolation` 중 비동기 dispatch, MCP, sandbox 경로는 각자 고정된 오류 문자열(`tool_authorization_receipt_invalid` 등)을 씁니다. 이 경로의 거부 사유를 같은 코드 어휘로 합칠지는 R1의 dispatch 경계 작업에서 정합니다.
