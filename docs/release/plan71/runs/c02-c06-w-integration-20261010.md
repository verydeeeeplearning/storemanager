# C02·C06 F 평가 코드의 W 통합 기록 (2026-10-10)

이 기록은 F 작업 트리의 C02·C06 부분 구현을 C01 수용 후보(cand4) 위에 통합한 결과입니다. 통합 준비는 격리 작업 트리 `C:/Users/aquap/.codex/worktrees/p71-wf`에서 했고, 결과를 W에 옮긴 뒤 W에서 다시 검증했습니다.

## 1. 옮긴 파일

- 새 파일 10개: `src/domain/interfaces/ports/feature_evaluation.py`, `src/infrastructure/evaluation/application_scenarios.py`, `feature_gate_mapping.py`, `feature_registry.py`, `manager_admission_scenario.py`, `test/integration/test_feature_eval_manager_admission_pg.py`, `test/unit/evaluation/test_application_scenarios.py`, `test_feature_evaluation.py`, `test_feature_gate_mapping.py`, `test_manager_admission_scenario.py`.
- 기존 파일 2개: `src/domain/interfaces/ports/__init__.py`(평가 계약 재수출 import 6문과 `__all__` 9개 항목), `test/unit/domain/test_runtime_contracts.py`(평가 계약 시험 1개). 두 파일의 W 내용이 cand4와 같음을 sha256으로 확인한 뒤, cand4 위에 F 변경을 넣은 wf 파일을 그대로 옮겼습니다.

## 2. F 원본에서 바꾼 것

- `test_feature_eval_manager_admission_pg.py` 186행의 `os.environ["STOREOS_TEST_APP_DSN"]`을 같은 파일이 이미 쓰는 `pg_support._APP_DSN`으로 바꿨습니다. 하네스 `test_db_test_dsn_always_has_a_default.py`가 기본값 없는 DSN 읽기를 금지하기 때문입니다. F 원본 줄로 되돌리면 이 하네스가 1 failed로 실패하는 것을 확인했습니다.
- `test_runtime_contracts.py`의 F 시험 블록에 `ruff format`을 적용했습니다. 단언은 바뀌지 않았습니다.
- 소스 코드는 바꾸지 않았습니다. F 코드가 참조하는 Phase 6 대상은 `AutonomousManagerIntents` 하나이며, Phase 6 변경(생성자의 기본값 `None` 인자 추가)과 호환됩니다.

## 3. 검증

| 위치 | 명령 범위 | 결과 |
|---|---|---|
| W | `test_feature_eval_manager_admission_pg.py`(격리 DB `storeos_plan71_eval_w`, `STOREOS_FEATURE_EVAL_DATABASE` 지정), `test/unit/evaluation/`, `test_runtime_contracts.py`, 하네스 5개 파일(clean arch, import order, DSN 기본값, scripts runnable, harness selfcheck) | 230 passed, 70.84초, exit 0 (`tmp/p71-claude-wf-merge-w.log`) |
| W | 변경 경로 `ruff check`, `ruff format --check`, 변경 소스 6개 `mypy` | 모두 통과 |
| wf | 같은 PG 시험(격리 DB `storeos_plan71_eval_wf`) | 3 passed, 21.90초, exit 0 |

PG 시험은 합성 자료와 고정 응답 provider로 정상 접수, 사람 확인 재생, 원래 권한 회수 거절을 확인하는 좁은 범위입니다. 142개 설계 슬롯의 통과나 실제 모델 품질로 합산하지 않습니다. F에서 얻었던 수치(26 passed, 74 passed, PG 3 passed)는 Phase 6 없는 기반의 결과이므로 이번 결과와 합산하지 않습니다.

## 4. 남은 일

C02는 71개 연결 누락 0과 142개 슬롯의 authored/executed 구분, 미지원 workload 허위 접수 0이 수용 기준입니다. C06은 실제 상태 oracle을 가진 실행 사례와 미구현 사례의 분리가 수용 기준입니다. 이번 통합은 그 기반 계약과 매니저 접수 시나리오 1개를 W에 올린 단계이며, 두 작업 모두 `implementing` 상태로 둡니다. 다른 기능 executor, 내구 증거 저장, SDK 평가 연결, 기존 승격 gate mapping이 남아 있습니다.
