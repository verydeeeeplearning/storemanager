# PLAN_70 Phase 4 하위 에이전트 상한 실행 결과

상태: 진행 중 (시작 2026-10-08). 항목 1 완료(커밋 `bb773ce7`), 항목 2 진행 중.

표기: 커밋 trailer는 공통 지침이 정한 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`를 썼습니다(시스템 지침의 Sonnet 5.5 표기와 다릅니다).

## 절 목록
1. 상한 20 변경 (SUBAGENT_MAX_MODEL_CALLS)
2. 원장 합산 PG 시험 (H2)
3. 확인 결과
4. 커밋
5. PLAN_70 / 설계 문서에 반영할 내용
6. 남은 문제

## 1. 상한 20 변경 (`bb773ce7`)

### RED (수정 전 HEAD에서 실패 확인)

`pytest test/unit/agents/test_subagent_inheritance.py test/unit/agents/test_run_limits.py`: 3 failed, 59 passed.

- `test_each_subagent_has_its_own_smaller_model_call_cap`: `assert 100 == 20`
- `test_a_subagent_that_loops_is_cut_by_its_own_cap`: `Failed: DID NOT RAISE GuardrailError`. 시험은 상수가 아니라 리터럴 20을 씁니다(`_SUBAGENT_CAP = 20`). 상수를 읽으면 상수만 바꿔도 초록이 되기 때문입니다. 20번 호출 뒤 멈추고 도구 실행과 하위 모델 호출이 정확히 20회임을 단언합니다.
- `test_one_subagent_task_and_a_piece_fit_the_tick_request_window`(새 시험, `test_run_limits.py`): `조각 4회 + 하위 100회 = 104회가 요청 제한 900초에 들려면 호출당 평균 8.4초 이하여야 한다 / assert 8.365 >= 30`.

### 수정

- `src/infrastructure/agents/apps.py:68` `SUBAGENT_MAX_MODEL_CALLS = 20`. 근거 주석: 사용자 결정(2026-10-08)과 시간 근거.
  - 시간 근거: 조각은 부모 모델 호출 4회이고, `task` 도구 한 단계 안에서 하위 에이전트가 20회까지 더 부릅니다. 합계 24회가 tick 요청 제한 900초에서 안전 여유 30초를 뺀 870초 안에 들려면 호출당 평균 지연이 약 36초(870/24) 이하여야 합니다. 100회였다면 104회라서 약 8초 이하여야 했습니다.
  - 한계 두 가지를 주석에 적었습니다. (a) 공급자 호출 제한의 최악(호출당 120초 = 60초 x 재시도 포함 2회)에서는 24회가 요청 제한을 넘습니다. (b) 한 조각 안에서 `task`를 여러 번 부르면 하위 호출 수가 그 횟수만큼 곱해집니다.
  - 상한이 낮아진 만큼 정상 조사가 끊길 가능성이 커졌고, 끊기면 `GuardrailError`가 부모 `invoke`까지 올라와 run 전체가 한도 초과로 끝납니다(2차 묶음 남은 문제 3 그대로).
- `src/infrastructure/agents/tick_driver.py:90` `AGENT_PIECE_MODEL_CALLS` 문서의 H1 한계 문장을 새 값(20, 합계 24회, 약 36초)에 맞게 고쳤습니다.
- 새 시험 `test_run_limits.py::test_one_subagent_task_and_a_piece_fit_the_tick_request_window`: 조각 + 하위 1회의 호출당 평균 지연 허용치(요청 제한 - 안전 여유을 호출 수로 나눈 값)가 30초 이상임을 지킵니다. 30초는 공급자 호출 제한 60초의 절반이며 제품 판단입니다(시험 상수 `_MIN_AVERAGE_CALL_SECONDS_FOR_ONE_SUBAGENT_TASK`). 상한을 올리다가 이 관계가 깨지면 빨개집니다(상한 30까지는 초록, 약 34 이상에서 빨강).

### 부모 상한 대비 조립 검사 확인 (2차 묶음 남은 문제 13)

`deep_agent_assembly._assert_carries_parent_guards`(:221)는 하위 `ModelCallBudget` 상한이 실제 부모 `ModelCallBudget` 상한보다 크면 `SubagentPolicyError`입니다. `inherited_subagent_middleware`의 `min(20, 기본 부모 400)`은 호출자가 부모 상한을 따로 낮춘 조립을 모릅니다. 그 경우 조립 검사가 잡습니다(닫히는 방향). 기존 시험은 부모 400 + 1만 쟀으므로 부모 상한 쪽을 낮춘 경우를 새 시험 `test_assembly_compares_the_subagent_cap_with_the_actual_parent_cap`으로 고정했습니다: 부모 19는 `부모 상한 19`로 거부, 부모 20은 조립됩니다. 운영 영향은 없습니다(운영 부모 상한은 400).

### 변이 확인 (모두 빨개지고 원상복구, `cmp`/`git diff --quiet`로 확인)

| 변이 | 빨개진 시험 |
|---|---|
| `SUBAGENT_MAX_MODEL_CALLS`를 100으로 되돌림 | `test_each_subagent_has_its_own_smaller_model_call_cap`, `test_a_subagent_that_loops_is_cut_by_its_own_cap`, `test_assembly_compares_the_subagent_cap_with_the_actual_parent_cap`, `test_one_subagent_task_and_a_piece_fit_the_tick_request_window` |
| 조립 검사의 `>`를 `>=`로 | `test_assembly_compares_the_subagent_cap_with_the_actual_parent_cap` |
| 조립 검사의 `if larger:`를 `if False and larger:`로 | `test_assembly_refuses_a_cap_larger_than_the_parents`, `test_assembly_compares_the_subagent_cap_with_the_actual_parent_cap` |

### 실행한 확인

- `ruff check src test scripts` 통과, 바꾼 4개 파일 `ruff format --check` 통과, `mypy` 702개 파일 통과.
- `pytest test/unit/agents test/integration/agents test/harness test/security`(PG 환경 변수 없이): 2455 passed, 161 skipped.

## 2. 원장 합산 PG 시험 (H2)

(진행 중)

## 3. 확인 결과
(진행 전)

## 4. 커밋
- `bb773ce7` 항목 1

## 5. PLAN_70 / 설계 문서에 반영할 내용
(진행 전)

## 6. 남은 문제
(진행 전)
