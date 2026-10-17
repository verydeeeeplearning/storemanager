# Phase 6.3 실제 매니저 조립의 선택 기록 시험 작성

2026-10-09에 Phase 6 작업 트리에서 PG 후보를 작성했습니다. 이 agent는 PG, 마이그레이션, 브라우저를 직접 실행하지 않았습니다. 실행 담당자의 첫 실제 PG에서 이 파일의 두 후보가 모델 입력 예산에 막혔으며, fixture를 보정한 뒤 재실행을 기다립니다. 수집·정적 검사 통과는 실제 DB 동작의 통과를 뜻하지 않습니다.

소유 범위는 새 `test/integration/test_manager_agent_action_choice_graph_pg.py`와 이 기록 두 파일입니다. PRIMARY, production source, 적용된 마이그레이션, 기존 시험과 동결된 E2E 후보는 수정하지 않았습니다.

## 확인할 경계

새 시험은 `_drive_manager_agent`가 실제 `build_manager_agent`를 호출하는 전체 조립을 사용합니다. `followup_env`의 실제 사람 검토·접수 CHECK, 원래 접수자, source binding, canonical run과 현재 lease를 재사용합니다. 선택 저장소, 조회 원천, 정책·quota·audit, private memory/profile, operational output과 durable checkpointer도 실제 어댑터를 사용합니다. 고정 provider 응답만 합성입니다.

`grant-research`와 `margin-research` 두 경우를 같은 절차로 확인합니다.

1. Parent가 실제 조회 도구를 한 번 선택합니다.
2. Parent가 실제 Deep Agents `task` 도구로 해당 조사 하위 에이전트를 호출합니다.
3. 하위 에이전트가 같은 조회를 세 번 실행하고 parent에게 보고합니다.
4. Parent가 같은 조회를 두 번째와 세 번째로 선택합니다.

각 provider 진입에서 실제 DB 선택 기록 수와 원천 handler 실행 수를 확인합니다. 하위 에이전트의 세 조회 동안 parent 선택 기록은 1건에 머물러야 합니다. Parent의 첫 두 조회와 child의 세 조회는 실제 원천 handler를 실행합니다. Parent의 세 번째 조회는 원래 handler를 실행하지 않고 정본 인계 기록을 만들어야 합니다.

마지막에는 같은 tenant에 결속한 새 Postgres saver로 저장 상태를 읽습니다. 실제 저장된 parent와 child의 `AIMessage.id`·tool-call ID를 읽어 선택 기록과 감사 기록에 대조합니다. 시험이 미리 정한 selection ID로 저장 결과를 대신하지 않습니다.

단언에는 parent/research 조회 도구가 서로 다른 BaseTool 객체인지, parent 선택 3건의 동일 signature와 세 번째 인계, child 선택 기록 0건, 실제 조회 감사 5건, 세 번째 인계 감사 1건, 실제 Case의 `needs_takeover`, 정본 terminal receipt와 own-run stop, 기존 실제 예약의 active 0건, durable graph의 END, outer stop 소비 후 cancelled 상태, 추가 provider/handler 0회를 포함했습니다. 실행승인 decision이나 완료 결과를 만들지 않았는지도 확인합니다.

기존 `test_manager_agent_repeated_action_graph_pg.py`의 실제 `create_agent`·`record_result` 인계 후보는 수정하지 않았습니다. 새 후보는 전체 매니저 조립과 실제 조사 child의 조회 제외에 집중합니다.

## Fixture의 모델 정책

재사용 fixture의 합성 `make_policy`는 분류 기본값이 `dc1`입니다. 실제 매니저 gateway는 DCM-009와 `manager-dc-v1` 결속을 요구하므로, 새 파일의 준비 fixture가 operational run을 할당하기 전에 정책 provider 반환에 `manager-dc-v1`을 넣습니다. 모델 예산도 같은 준비 단계에서 모두 명시합니다. 실제 factory가 그 정책을 저장하고, resolver가 복원한 정책의 분류·hash·예산이 DB와 같으며 control이 정본 정책으로부터 파생되는지도 단언합니다.

입력 상한은 100,000, 출력 총량은 20,480, 호출당 출력은 512, 비용 상한은 10,000원입니다. 모델 차례 40, step 400, 같은 도구 반복 30, 진전 없는 차례 20을 유지합니다. 이 값은 기존 실제 전체 매니저 조립 fixture의 유한 상한과 같습니다. Provider가 받은 payload에서 admission 뒤에 붙는 서버 sampling envelope를 제외하고, 실제 redaction·도구 schema 합류 뒤 입력을 정본 `estimate_input_tokens`로 계산하여 frozen 입력 상한과 대조합니다. 실제 DB의 model budget 예약량·정책 hash·estimator version·정산량도 요청별로 확인합니다. 서버가 provider에 전달하는 호출당 출력 상한도 512인지 확인합니다.

이미 할당된 producer/native run의 정책을 UPDATE하지 않습니다. 기존 합성 provider의 고정 `snapshot_hash`를 사용하며, 실제 선택 저장소의 frozen policy/control 동일성 검사를 그대로 통과해야 합니다. Privacy gateway나 승인·권한 검사를 우회하지 않습니다.

기존 operational input TTL 30초를 유지했습니다. 실제 실행에서 기한이 소진되면 현재 source 검사가 실패해야 하며, 이를 skip하거나 허위 성공으로 바꾸지 않습니다. Margin 조회는 명시 날짜로 실제 재무 read projection을 읽으며, 비어 있는 자료를 완료 사실로 취급하지 않습니다.

## 실제 실행한 검사

검사는 Phase 6 작업 트리에서 `PYTHONUTF8=1`, PG 환경변수를 제거한 상태, 고정 dependency 환경으로 실행했습니다.

| 명령 | 결과 |
|---|---|
| `uv run --frozen --no-sync pytest test/integration/test_manager_agent_action_choice_graph_pg.py --collect-only -q` | 후보 2건 수집, exit 0 |
| `uv run --frozen --no-sync ruff check test/integration/test_manager_agent_action_choice_graph_pg.py` | 통과 |
| `uv run --frozen --no-sync ruff format --check test/integration/test_manager_agent_action_choice_graph_pg.py` | 통과 |
| `uv run --frozen --no-sync mypy test/integration/test_manager_agent_action_choice_graph_pg.py --follow-imports=silent` | 1개 파일 통과 |

첫 Ruff 검사에서는 긴 줄과 포맷 차이를 확인했고 새 시험 파일만 정리했습니다. PG는 실행 담당자가 측정하며, 아래 보정의 실제 GREEN은 아직 확인하지 않았습니다.

## 첫 실제 PG 뒤 fixture 보정

실행 담당자가 공유한 session 53303 cohort 결과는 `5 failed / 26 passed`, 226.39초입니다. 이 파일의 full-composition 두 후보는 첫 실제 gateway에서 `input token budget admission failed`로 중단되었습니다. 현재 재사용 fixture의 입력 cap은 20,000이고, 정본 estimator는 skills·system·profile과 bound tool schema를 포함한 전체 UTF-8 JSON 크기를 입력량으로 계산합니다. 기존 상한이 전체 조립에 부족하므로 새 파일의 할당 전 wrapper에 위 유한 예산을 넣었습니다. Gateway guard를 완화하거나 할당된 run을 고치지 않았습니다.

실행 담당자가 확인한 정본 중지 계약도 단언에 반영했습니다. ACTIVE lease가 남아 있으면 stop marker와 원래 version을 저장하고 version을 한 번 증가시키면서 현재 `running` 상태를 유지합니다. 실제 queue가 그 fenced stop을 소비한 뒤 cancelled로 바뀌어야 합니다. 두 번째 소비는 false여야 하며, 그 사이 provider/handler가 더 실행되면 안 됩니다.

## 실행 담당자에게 넘길 항목

Forward 0190이 적용된 전용 PG 환경에서 실행 담당자가 다음 새 파일을 실행합니다.

```text
uv run --frozen --no-sync pytest test/integration/test_manager_agent_action_choice_graph_pg.py -q --tb=short
```

후보는 grant/margin 두 건입니다. 기존 인계 후보와 함께 실행할 때는 `test_manager_agent_repeated_action_graph_pg.py`를 추가합니다. 실제 `STOREOS_TEST_ADMIN_DSN`·`STOREOS_TEST_APP_DSN`, fixture의 실제 schema와 tenant-bound saver 준비가 필요합니다. 보호된 PLAN68 DB, hosted DB, PRIMARY에서는 실행하지 않습니다.

남은 일은 실행 담당자의 실제 PG 결과 확인입니다. 이 후보는 아직 실제 DB에서 통과한 시험으로 표시할 수 없습니다.
