# PLAN_70 Phase 5 선행 예산 검증 (2026-10-09)

이 기록은 인계 문서 4.1절과 PLAN_70 Notes 8.8절의 미확인 항목을 검증한 결과입니다. Phase 5 전체 구현이나 품질 게이트의 완료 기록은 아닙니다.

## 1. 확인 결과

운영 조립 함수가 만든 `analyst`를 실제 Deep Agents `task` 도구로 실행했습니다. 부모 호출과 하위 호출은 같은 `graph_runs.run_id`의 `model_budget_reservations`에 정산됩니다. 하위 호출의 출력 토큰과 비용도 이 원장에 남습니다. worker를 다시 조립해도 합산 사용량이 유지됩니다. 이 검증에서 운영 코드 결함은 발견하지 않았고 운영 코드는 바꾸지 않았습니다.

시험은 `test/integration/test_tick_gateway_budget_pg.py`에 매개변수화 시험 3건을 추가했습니다. 게이트웨이는 `build_tick_runtime`이 driver에 전달한 실제 객체이고, 하위 에이전트는 `build_agent_subagents`가 만든 spec입니다. 그래프는 `build_patrol_agent`와 단일 조립 함수 `assemble_deep_agent`를 지납니다. 공급자만 고정 응답으로 바꿉니다. 유료 모델과 검색 서비스는 호출하지 않습니다.

| 출력 토큰 상한 | 실제 공급자 호출 | 확인한 보장 |
|---|---|---|
| 150 | 부모 1회 | 부모가 55토큰을 쓰면 하위 호출의 100토큰 예약이 거부됩니다 |
| 200 | 부모 1회, analyst 1회 | 합계 110토큰을 쓰면 부모의 다음 100토큰 예약이 거부됩니다 |
| 300 | 부모 2회, analyst 1회 | 같은 run에 정산 3행, 출력 합계 165토큰, 비용 합계 3원이 남습니다. 새 worker에서 1회 더 호출한 뒤 다음 예약이 거부됩니다 |

상한에 막힌 호출은 공급자에 도달하지 않습니다. 공급자 요청의 도구 스키마에서 `task`가 있는지 확인해 부모와 하위 호출을 구별합니다. 원장 행의 run ID, 정산 상태, 출력 토큰, 비용을 직접 읽습니다.

## 2. 시험 범위와 한계

- DB는 이 PC의 시험용 컨테이너 `storeos-plan68-db-20261003`, `127.0.0.1:55468`, `storeos_k05`입니다. 시작할 때 꺼져 있어 다시 시작했고, 검증을 마친 뒤 원래대로 중지했습니다. pytest fixture가 이 시험 DB에 migration을 적용하고 시험 간 데이터를 비웁니다. 브라우저 DB와 hosted DB는 건드리지 않았습니다.
- `app` 역할을 쓰는 실제 PostgreSQL 예산 원장과 테넌트 저장소를 사용합니다. 이 시험의 실행 확인 callback은 대역입니다. 접수자의 현재 권한과 원문 보존 기한은 Phase 5의 5.4에서 별도로 검증합니다.
- 현재 운영의 `analyst` 1개를 대상으로 확인합니다. Phase 5의 마진 조사와 지원사업 조사 spec은 아직 없습니다. 이 새 spec을 조립할 때도 같은 모델 팩토리와 게이트웨이 문맥을 쓰는지 확인해야 합니다.
- run 전체 모델 호출 횟수 400은 부모 그래프의 메시지를 셉니다. 이 시험이 닫은 것은 하위 호출의 토큰·비용 원장 합산입니다. 호출 횟수 계수의 범위를 바꾸지 않습니다.

## 3. 실패 대조

레포 소스를 바꾸지 않고 별도 Python 프로세스에서 예산 원장 클래스를 교체했습니다. 부모는 실제 PG 원장을 쓰고, 하위 호출만 별도 `InMemoryModelBudgetLedger`를 쓰게 했습니다. 새 시험 3건이 모두 실패했습니다.

| 시험 | 결함을 주입했을 때의 실패 |
|---|---|
| 부모 사용량이 하위 호출을 막음 | 하위 공급자 호출이 실행되어 예상 호출 수를 넘습니다 |
| 하위 사용량이 부모 호출을 막음 | 예상한 `ModelCallBlocked`가 발생하지 않습니다 |
| 같은 원장에 합산 | 원장에 정산 3행 대신 부모 2행만 남습니다 |

임시 교체는 이 프로세스 안에서만 적용됩니다. 종료 뒤 운영 코드는 원래 상태입니다. 변이 실행 결과는 `3 failed, 4 deselected`, 종료 코드 1입니다. 최종 정상 실행 결과는 아래 검증 기록에 적습니다.

첫 시험 실행은 `TAVILY_API_KEY`를 환경에서 제거해도 설정 클래스가 로컬 설정 파일의 값을 다시 읽는 탓에 예상하지 않은 `searcher`가 조립되어 3건이 실패했습니다. 시험 프로세스에 빈 값을 명시해 외부 검색을 끄고 다시 실행했습니다. 인증 파일은 수정하거나 출력하지 않았습니다.

## 4. 검증 기록

| 검사 | 실제 명령 | 결과 |
|---|---|---|
| 실제 PG 원장 | `uv run --frozen --no-sync pytest -rs test/integration/test_tick_gateway_budget_pg.py --tb=short` | 7 passed, 0 skipped, 18.27초, 종료 코드 0 |
| 관련 회귀와 하네스 | `uv run --frozen --no-sync pytest test/unit/agents/test_subagent_inheritance.py test/unit/agents/test_model_seam.py test/unit/agents/test_run_limits.py test/harness --tb=short` | 896 passed, 2 skipped, 270.62초, 종료 코드 0 |
| 정적 게이트 | `pnpm run verify:static` | lock 확인, ruff 통과, 포맷 1,927파일 통과, mypy 702파일 통과, 종료 코드 0 |
| 미구현 표시 수집 | `uv run --frozen --no-sync pytest -m awaiting_impl --collect-only --tb=short` | 해당 표시 시험 0건, 11,633 deselected, 종료 코드 5(수집 대상 없음) |
| 결과 기록 뒤 문서 센서 | `uv run --frozen --no-sync pytest test/harness/test_plans_are_registered.py test/harness/test_memory_citations_resolve.py test/harness/test_harness_selfcheck.py --tb=short` | 28 passed, 1.88초, 종료 코드 0 |

각 명령은 `PYTHONUTF8=1`로 실행했습니다. PG 시험에만 인계 문서 6절의 시험 DB 접속 문자열을 프로세스 환경에 넣었습니다. 회귀·하네스 검사에는 이 3개 시험 DSN 환경 변수를 제거했습니다. 변이 프로세스가 끝난 뒤 실제 원장으로 전체 파일을 다시 실행해 7건 통과를 확인했습니다.

하네스의 건너뛴 2건은 통과 수에 넣지 않습니다. 전체 `verify:full`과 웹 Playwright는 실행하지 않았습니다. 이번 작업은 Phase 5의 선행 검증이며 운영 코드·포트·migration·웹을 바꾸지 않았습니다. Phase 5 본 구현을 마칠 때 계획의 전체 품질 게이트를 실행해야 합니다.
