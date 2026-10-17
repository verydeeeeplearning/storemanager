# R3-B 작업 보고: 주문·입고 원장과 Case 전이를 한 트랜잭션으로 (RM-06)

작성일: 2026-10-15
범위: PLAN71 R3-B의 RM-06(원장 저장과 업무 상태 변경의 분리) 중 발주 준비본의 다섯 경로입니다. 고객 사건의 종결·재개·사실 응답은 R-1에서 이미 바꿨습니다.
상태: 구현, 격리 시험, 변이 점검, 회귀를 마쳤습니다. 같은 결함이 남은 호출처 24곳은 바꾸지 않았고 센서로 등재했습니다. 아직 커밋하지 않았습니다.

## 1. 요약

발주 준비본의 다섯 경로(추천 생성, 새 판 저장, 내보내기, 수기 주문 기록, 입고 기록)는 원장 행을 한 트랜잭션에서 확정한 뒤, 매니저 Case를 만들거나 바꾸는 호출을 별도 트랜잭션으로 실행했습니다. 두 호출 사이에 작업자가 중단되거나 연결이 끊기면 원장 행만 남고 Case가 이전 상태에 머뭅니다. 같은 멱등 키로 다시 보내도 수기 주문 기록과 입고 기록은 저장된 처음 결과를 그대로 돌려주고 끝나므로, Case는 다시 바뀌지 않았습니다.

이제 다섯 경로 모두 원장 INSERT와 Case 반영을 같은 트랜잭션에서 실행합니다. Case 반영이 실패하면 원장 행도 함께 취소되고, 같은 키로 다시 보내면 처음부터 끝까지 정상 처리됩니다. 재생(같은 키의 두 번째 요청)은 처음 저장이 이미 Case 전이와 함께 확정됐으므로 전이를 되풀이하지 않습니다.

## 2. 변경 전과 후

| 경로 | 변경 전 | 변경 후 |
|---|---|---|
| 추천 생성 (`create_order_recommendation`) | `orders`·`order_proposal_versions` 확정 뒤 `project` 호출 | 같은 트랜잭션에서 `project_in_transaction` |
| 새 판 저장 (`create_order_proposal_version`) | 판 행 확정 뒤 `transition(assessing)` | 같은 트랜잭션에서 `transition_in_transaction` |
| 내보내기 (`export_order_proposal`) | 내보내기 행 확정 뒤 `transition(executing)` | 같은 트랜잭션에서 `transition_in_transaction` |
| 수기 주문 기록 (`attest_manual_order`) | 기록 확정 뒤 `transition(executing)`, 재생은 전이 없이 반환 | 같은 트랜잭션에서 `transition_in_transaction`, 재생은 전이 없이 반환 |
| 입고 기록 (`record_order_arrival`) | 입고 행 확정 뒤 `transition(resolved 또는 needs_takeover)` | 같은 트랜잭션에서 `transition_in_transaction` |

전이 목표, 증거 참조, 완료 조건(점주가 전체 입고로 적고 서버가 계산한 누적 수량이 주문과 같을 때만 완료)은 바꾸지 않았습니다. `_validate_scope`와 RLS 범위도 이전과 같은 `GucTenantScope(tenant_id)`를 씁니다.

## 3. 시험

| 구분 | 내용 | 결과 |
|---|---|---|
| RED | Case 반영 진입점 네 개(`project`, `project_in_transaction`, `transition`, `transition_in_transaction`)를 모두 실패하게 하고 요청을 보냅니다. 원장 행이 남지 않아야 하고, 실패를 풀고 같은 키로 재시도하면 201과 기대한 생애주기가 나와야 합니다 | 구현 전 6건 모두 실패했습니다. 실패 원인은 모두 "원장 행이 1건 남음"(`1 == 0`, 새 판은 `2 == 1`)이었습니다 |
| GREEN | 같은 시험 6건(입고는 부분 입고와 전체 입고 두 가지) | 6건 통과 |
| 변이 점검 | Case 반영 호출을 건너뛰는 변이 6개, 실패를 삼키는 변이 6개, 전이 목표 변이 3개, 완료 조건에서 수량 일치를 지우는 변이 1개 | 16개 모두 시험이 잡음 ([mutation.log](mutation.log)) |
| 회귀 | 발주 준비본 관련 9개 파일(주문 기록 무결성, 재고 제안 API, 이카운트 내보내기, 내부 운영 API, 유료 기능 게이트, 세무 인계, 케이스 행동 호출처, F07 보안, 새 센서) | 65건 통과, 실패 0건 ([regression.log](regression.log)) |
| 전체 단위·하네스·보안 | `test/unit`, `test/harness`, `test/security` 전체 | 11,000건 통과, 4건 건너뜀, 예상 실패 1건, 실패 1건, 오류 13건 ([unit-harness-security.log](unit-harness-security.log)). 실패 1건은 이전부터 있던 `test_auto_loaded_context_stays_within_budget`(자동 적재 문서 20,000바이트 초과)이고, 오류 13건은 모두 지식 DB(kp-db, AGE)가 없어서 생기는 OKF 보안 시험의 setup 오류입니다. 이 변경이 만든 실패는 없습니다 |
| 정적 검사 | `ruff check`, `ruff format --check`, `mypy`(`internal_operations.py`) | 오류 0건 |

시험이 구현 방식에 묶이지 않도록 Case 반영 진입점 네 개를 모두 막았습니다. 그래서 같은 시험이 분리 호출 구현에서는 실패하고 같은 트랜잭션 구현에서는 통과합니다.

## 4. 같은 결함이 남은 호출처 (센서로 등재)

저장소 전체에서 `self._case_projector.project(...)`와 `.transition(...)`을 부르는 곳을 AST로 세었습니다. 이 두 메서드는 이름 그대로 자기 연결에서 따로 확정하므로, 원장 저장 뒤에 오는 호출은 같은 결함이 있을 수 있습니다. 주문·입고 다섯 경로를 바꾼 뒤 남은 곳은 다음과 같습니다.

| 파일 | 남은 호출 수 |
|---|---|
| `incidents.py` | 7 |
| `grants.py` | 7 |
| `operations.py` | 4 |
| `schedules.py` | 2 |
| `customer_cases.py` (수동 접수) | 1 |
| `finance.py` | 1 |
| `growth.py` | 1 |
| `operation_sessions.py` | 1 |
| 합계 | 24 |

새 센서 [test_case_projection_commits_with_its_source.py](../../../../../test/unit/test_case_projection_commits_with_its_source.py)가 파일별 개수를 고정합니다. 새 호출을 추가하면 개수가 늘어 실패하고, 호출처를 바꾸면 개수가 줄어 목록을 낮추도록 실패합니다. 따라서 이 목록은 줄어들기만 합니다. 24곳 각각이 원장 저장 뒤에 오는 호출인지, 그리고 바꿀 때 필요한 `*_in_transaction` 저장소 메서드가 있는지는 호출처마다 확인하지 않았습니다.

## 5. 끝내지 못한 일과 이유

| 항목 | 상태 | 이유와 다음 단계 |
|---|---|---|
| 이미 어긋난 과거 행의 복구 | 하지 않음 | 이 변경 전에 원장만 확정되고 Case가 바뀌지 않은 행이 있어도 자동으로 고치지 않습니다. 재생 요청에서 전이를 다시 실행하면, 이미 완료된 Case를 다시 열거나 뒤 단계 Case를 앞 단계로 되돌릴 수 있습니다. 안전하게 하려면 행마다 Case 생애주기와 증거를 보고 판단하는 별도 조정 작업이 필요합니다. 운영 DB에서 어긋난 행이 실제로 있는지는 확인하지 않았습니다 |
| 남은 호출처 24곳 | 미착수 | 4절 참고. 호출처마다 바꿀 수 있는지 확인이 필요합니다 |
| 동시 실행 시험 | 하지 않음 | 두 요청이 같은 준비본에 동시에 들어오는 경우는 이전부터 있던 advisory lock과 행 잠금으로 직렬화됩니다. 이번 변경으로 같은 트랜잭션에서 Case 행 잠금이 추가됐습니다. 발주 준비본 표를 쓰는 곳은 이 서비스뿐이고 세무 인계 저장소는 읽기만 하므로, Case를 먼저 잠그고 준비본을 잠그는 경로는 찾지 못했습니다. 다만 교착이 없다는 것을 동시 실행으로 확인하지는 않았습니다 |
| 오류 응답의 변화 | 의도한 변화 | Case 반영이 실패하면 이전에는 원장이 남은 채 500이 나갔고, 이제는 아무것도 남지 않은 채 500이 나갑니다. 클라이언트는 같은 키로 안전하게 재시도할 수 있습니다 |

## 6. 변경한 파일

바꾼 파일: `src/infrastructure/api/internal_operations.py`(다섯 경로의 Case 반영을 같은 트랜잭션으로 이동, 쓰지 않게 된 `replayed` 변수 제거), `test/integration/test_f07_order_record_integrity_pg.py`(원자성 시험 6건과 보조 함수 추가, `_prepare_proposal`에 `second_version` 인자 추가).

새 파일: `test/unit/test_case_projection_commits_with_its_source.py`.

커밋하지 않았습니다.
