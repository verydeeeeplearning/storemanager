# P1 수정 계획: 0170 이 지운 재판단 결정 허용 조건 복구

**Status**: 완료(2026-10-07 사용자 승인, 로컬 커밋)
**Started**: 2026-10-07
**Last Updated**: 2026-10-07
**근거 인계**: [HANDOFF_next_agent_20261007.md](HANDOFF_next_agent_20261007.md) 4절 P1

## 1. 개요

### 1.1 문제

0170 마이그레이션은 반복 책임(responsibility) 결정을 받기 위해 `app.validate_manager_business_capability_binding()` 함수를 다시 정의합니다. 그런데 0170 은 이 함수의 최신 정의인 0154 본문이 아니라 0140 본문을 기준으로 복사했습니다. 따라서 0154 가 추가한 다음 2가지 조건이 사라졌습니다.

1. **재판단 단계의 결정 허용 분기.** 0154 는 `manager_stage='reassess'` 인 run 이 자기 Case 결정을 저장할 수 있게 합니다. 0170 은 `manager_stage='plan'` 만 허용합니다.
2. **search_path 끝의 `pg_temp`.** 0154 는 `search_path=pg_catalog,public,app,pg_temp` 로 설정합니다. PostgreSQL 은 search_path 에 `pg_temp` 가 없으면 임시 스키마를 가장 먼저 조회합니다. 따라서 0170 정의에서는 같은 세션이 만든 임시 테이블(예를 들어 `graph_runs`)이 함수가 읽는 원본 테이블을 가릴 수 있습니다.

반면 Python 생산자 검사(`src/infrastructure/persistence/manager_decision_repository.py` 의 `_producer`)는 지금도 재판단 단계를 허용합니다. 따라서 0170 적용 뒤에는 Python 검사를 통과한 재판단 결정을 DB 트리거가 23503 으로 거절합니다.

### 1.2 재현 결과

2026-10-07 이 PC(HEAD 6b70a39f, `127.0.0.1:55468/storeos_k05`)에서 기존 재판단 PG 시험 3개 파일을 실행했습니다.

| 대상 | 결과 |
|---|---|
| `test_manager_reassessment_tick_e2e_pg.py`, `test_manager_reassessment_requests_pg.py`, `test_manager_reassessment_source_clock_pg.py` | 20건 중 8 failed, 12 passed, exit 1 |

실패 8건은 모두 tick 로그에 `failure_class=tool_error error=ForeignKeyViolation` 이 남고, 재판단 결과가 기대값(`selected`, `reserved_again`) 대신 `escalated` 로 끝납니다. 실패한 시험은 `tick_e2e` 6건과 `source_clock` 2건입니다.

### 1.3 성공 기준

- [ ] 1.2 의 실패 8건이 통과한다.
- [ ] 최신 마이그레이션 적용 뒤 함수 설정의 search_path 가 `pg_temp` 로 끝난다.
- [ ] 반복 책임 접수 시험(`test_manager_recurring_acceptance_pg.py`)이 계속 통과한다. 즉 responsibility 주체의 plan 단계 결정은 계속 허용된다.
- [ ] 재판단 단계 run 은 계속 Case 주체 결정만 만들 수 있다. intent_draft 와 responsibility 주체 결정은 만들 수 없다.

## 2. 결정 사항

| 결정 | 이유 | 대가 |
|---|---|---|
| 0170 을 고치지 않고 0171 을 새로 추가한다 | `scripts/db/migrate_storeos.py` 는 적용된 파일의 checksum 을 대조한다. Mac 의 브라우저 DB(`storeos_dev_plan68_e2e`)에는 0170 이 이미 적용되었을 수 있고, 인계 문서가 그 DB 의 reset 을 금지한다. 0170 을 고치면 그 DB 의 마이그레이션이 checksum 오류로 멈춘다 | 같은 함수 정의가 1개 더 늘어난다 |
| 0171 은 0170 본문에 0154 의 재판단 분기와 `pg_temp` 를 다시 넣는다 | 0170 이 추가한 responsibility 주체 조회는 유지하고, 0170 이 실수로 지운 조건만 되돌린다. 재판단 분기 조건(`subject_kind='case'`, `producer_handoff_ref IS NULL`, 재판단 지시 참조)은 0154 와 같게 둔다 | 없음 |
| Python 생산자 검사는 바꾸지 않는다 | 이미 0154 와 같은 규칙이다. 따라서 DB 규칙을 Python 규칙에 다시 맞추는 수정이다 | 없음 |
| 함수 전체를 공용 helper 로 나누는 구조 변경은 하지 않는다 | 인계 문서는 공용 SQL 함수를 통째로 복사하는 방식의 위험을 지적한다. 그러나 구조 변경은 P1 범위를 넘으므로 Notes 에 후속 후보로만 기록한다 | 다음 재정의에서 같은 실수가 다시 생길 수 있다 |

## 3. 단계

### Phase 1: RED

- [x] 1.1 기존 재판단 PG 시험 8건 실패 확인 (1.2 재현 결과)
- [x] 1.2 새 PG 시험 추가: 최신 마이그레이션 적용 뒤 `pg_proc.proconfig` 에서 `validate_manager_business_capability_binding` 의 search_path 가 `pg_temp` 로 끝나는지 확인한다.
  - 파일: `test/integration/test_manager_reassessment_tick_e2e_pg.py` 끝의 `test_the_decision_binding_never_reads_a_temporary_relation`. 처음 계획은 `test_manager_reassessment_requests_pg.py` 였지만, 그 파일은 재판단 예약을 다루므로 재판단 결정 저장을 다루는 tick e2e 파일로 옮겼습니다.
  - 결과: HEAD 6b70a39f 에서 1 failed (`search_path=pg_catalog, public, app` 로 `pg_temp` 가 없음).

### Phase 2: GREEN

- [x] 2.1 `src/infrastructure/persistence/migrations/0171_manager_decision_reassess_binding.sql` 추가. 함수 본문을 0170·0154 와 diff 하여, 0170 대비 재판단 분기와 `pg_temp` 만, 0154 대비 responsibility 주체 조회만 다른 것을 확인했습니다.
- [x] 2.2 1.1 과 1.2 를 다시 실행해 통과를 확인했습니다(3.1 의 실행에 포함).

### Phase 3: 영향 회귀와 정적 검사

- [x] 3.1 PG 영향 회귀(한 번에 한 세션만 실행한다)
  - 재판단: `test_manager_reassessment_tick_e2e_pg.py`, `test_manager_reassessment_requests_pg.py`, `test_manager_reassessment_source_clock_pg.py`
  - 결정 저장: `test_manager_decisions_pg.py`
  - 반복 책임: `test_manager_recurring_acceptance_pg.py`, `test_manager_recurring_preview_pg.py`
  - 결과(2026-10-07, 55468/storeos_k05): 66 passed, exit 0. 같은 6개 파일의 `--collect-only` 수집 수도 66건(33+9+3+9+8+4)으로 같습니다.
  - 추가: 독립 검증에서 이 트리거의 거절 메시지를 직접 단언하는 `test_manager_business_capability_pg.py` 가 위 목록에 빠진 것을 확인했습니다. 따로 실행한 결과 5 passed, exit 0 이고 수집 수도 5건입니다.
  - 참고 기록: `test_manager_responsibility_rounds_pg.py` 는 다음 작업의 기존 RED 입니다. 결과는 2 failed, 1 passed 로 Mac 기록과 같습니다. 실패 2건은 기본 tick 이 자식 Case 를 만들지 않는 것과 권한 상실 claim 이 생기지 않는 것입니다.
- [x] 3.2 마이그레이션 파일을 읽는 하네스 센서: `test/harness/` 전체와 `test/unit/deploy/test_postgres_regex_limits.py` 를 PG 환경 변수 없이 실행했습니다. 결과는 734 passed, 2 skipped, 3 failed 입니다. 실패 3건은 이번 변경과 무관하며 HEAD 6b70a39f 에 이미 있던 상태입니다(7절 참고).
- [x] 3.3 정적 검사(`uv lock --check`, `ruff check`, `ruff format --check`, `mypy` 를 `--frozen --no-sync` 로 실행): lock, format, mypy(759 files)는 통과했습니다. `ruff check` 는 E501 1건으로 실패했고, 그 위치는 Mac 에서 온 RED 시험 `test/integration/test_manager_responsibility_rounds_pg.py:53` 입니다. 이번 변경 파일에서는 위반이 없습니다.
- [x] 3.4 `verify:full` 은 사용자 결정(2026-10-07)에 따라 반복 책임 회차 완료선 끝에서 1회 실행합니다. P1 커밋에서는 실행하지 않습니다.

### 품질 게이트

- [ ] RED 를 먼저 확인했다
- [ ] 3.1~3.3 통과, 실패를 숨기기 위한 시험 제외 없음
- [ ] Clean Architecture 경계 변경 없음(마이그레이션과 시험만 바뀐다)
- [ ] 커밋 메시지에 실행하지 않은 숫자를 적지 않는다

## 4. 위험

| 위험 | 가능성 | 영향 | 대응 |
|---|---|---|---|
| 0171 이 0170 의 다른 의도적 변경을 되돌린다 | 낮음 | 높음 | 0171 본문을 0170 과 0154 양쪽과 diff 하여 차이가 재판단 분기와 `pg_temp` 뿐임을 확인한다 |
| 0169·0170 이 다른 공용 함수에서도 조건을 지웠다 | 낮음 | 높음 | 2026-10-07 에 0169·0170 이 다시 정의한 공용 함수 7개를 직전 정의와 diff 했다. 조건이 사라진 함수는 이 함수 하나였고, 나머지 6개는 허용 범위를 넓히는 변경이었다 |
| Mac DB 와 이 PC DB 의 마이그레이션 상태가 다르다 | 중간 | 낮음 | 0171 은 forward-only 이므로 두 DB 모두 다음 마이그레이션 실행에서 같은 정의가 된다 |

## 5. 롤백

- 커밋 전: 0171 파일과 추가한 시험 함수를 삭제한다.
- 커밋 뒤: forward-only 원칙에 따라 새 마이그레이션으로 되돌린다.

## 6. 진행 기록

- Phase 1: 100%
- Phase 2: 100%
- Phase 3: 100% (`verify:full` 은 3.4 결정에 따라 완료선 끝으로 미룸)

## 7. Notes

- HEAD 6b70a39f 에 이미 있던 실패는 다음과 같습니다. 모두 Mac WIP 커밋에서 생겼으며 P1 범위 밖이므로 이번 커밋에서 고치지 않았습니다.
  - `test/harness/test_env_key_parity.py`: `MANAGER_RESPONSIBILITIES_ENABLED` 가 `.env.example` 에 없습니다. 이 플래그는 반복 책임 접수 배선(`src/infrastructure/composition/parts.py`)이 읽으므로, 반복 책임 회차 작업에서 함께 정리합니다.
  - `test/harness/test_security_gate_scope.py`: 보안 시험 기준선이 실측보다 11% 뒤처졌습니다(실측 942건, 기준 846건, 허용 10%). 기준선을 다시 고정할지 사용자 확인이 필요합니다.
  - `test/harness/test_tracked_binary_assets_stay_bounded.py`: 추적 이진 자산이 25.34MB 로 상한 25.0MB 를 넘었습니다. Mac 커밋이 `docs/release/plan68/evidence/` 아래 PNG 와 gz 증거 파일을 추가했습니다. 증거를 추적에서 뺄지 상한을 올릴지 사용자 확인이 필요합니다.
  - `ruff check`: `test/integration/test_manager_responsibility_rounds_pg.py:53` E501. 반복 책임 회차 작업에서 그 시험을 고칠 때 함께 정리합니다.
- 독립 검증이 찾은 후속 후보는 다음 2가지입니다. 첫째, 재판단 단계가 intent_draft·responsibility 주체나 `producer_handoff_ref` 가 있는 결정을 만들지 못한다는 것을 DB 에서 직접 단언하는 PG 시험이 없습니다. 이번 수정은 0154 의 조건을 그대로 되돌렸으므로 동작 변화는 없지만, 거절 쪽 증거는 Python 생산자 검사에만 있습니다. 둘째, `pg_temp` 가 search_path 에 없는 다른 트리거 함수(0139 `validate_manager_decision_binding`, 0170 `validate_responsibility_decision_handoff`)도 `graph_runs` 를 읽습니다. 같은 임시 테이블 가림 위험이 있는지 별도로 확인해야 합니다.
- 반복 책임 회차 RED 실행 로그에 `checkpoint retention sweep failed ...: UndefinedTable` 경고가 있습니다. 시험 실패 원인은 아니지만, 회차 작업에서 원인을 확인합니다(`docs/agents/e2e-control.md` §D·§E 의 체크포인터 미설치 증상과 같은지 대조).

- 공용 SQL 함수의 재정의 방식(전체 본문 복사)은 이번과 같은 조건 누락을 다시 만들 수 있다. 후속 후보는 두 가지다. 첫째, 마이그레이션이 공용 함수를 다시 정의할 때 직전 정의와의 diff 를 리뷰 항목으로 두는 방법이다. 둘째, 생산자 단계 조건을 별도 SQL helper 로 분리하는 방법이다. 이번 P1 에서는 둘 다 진행하지 않는다.
