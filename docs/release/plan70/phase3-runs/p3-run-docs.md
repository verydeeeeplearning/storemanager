# PLAN_70 Phase 3 문서 묶음 실행 보고

상태: 완료 (맡은 14개 항목 전부 처리, 되돌림과 보류 항목 없음)

## 요약

| 항목 | 커밋 | 바꾼 경로 |
|---|---|---|
| D-15, P2-4 | `6f6c3b9e` | PLAN_33, PLAN_27, PLAN_01, PLAN_26 |
| D-17 | `b339d922` | PLAN_03, PLAN_04, PLAN_05, PLAN_05B |
| D-18 | `e3de9622` | REMAINING_WORK_20260906, PLAN_64, 센서 주석 |
| D-26 | `11d831b1` | `docs/qa/README.md` 신설 |
| D-32 | `fbac4c71` | `subagent_authority.py` docstring, PLAN_45 |
| D-41 | `f2d1b8c5` | 센서 `test_declared_surface_has_a_runtime_path.py` 주석 |
| D-48, D-50 | `027aff9c` | `scripts/README.md` |
| P2-1 | `f1e48289` | `e2e/specs/mon-02-margin.md`, `exe-01-manual-check.md`, `e2e/SSOT.md` |
| P2-2 | `98216ee5` | `p2-manifest-routes.md` |
| P2-3 | `4e330e56` | `docs/specs/TECH_SPEC.md` |
| P2-5 | `f1d5afa8` | PLAN_28 |
| D-43 | `af41fb2a` | PLAN_68A |

- 하지 않은 항목(지시대로): D-27(주 세션이 PLAN_70을 수정), D-35(D-23 결정 뒤), D-36(Q-MA-1 결정 뒤). `docs/plans/PLAN_70_autonomous_manager_agent.md`는 수정하지 않았습니다.
- PG 재실행 필요: 없음. 이 묶음은 PG 시험을 실행하지 않았고, PG 환경 변수도 주지 않았습니다.
- 마지막 확인(모든 커밋 뒤): `mypy` 전체 `Success: no issues found in 697 source files`. `ruff check`, `ruff format --check`(바꾼 `.py` 2개) 통과. 문서 시험 4개 파일, 센서, `test_subagent_authority`, `test_e2e_kit_liveness_guard`, `test_scripts_are_runnable` 합계 `90 passed`.
- 커밋 메시지의 마지막 줄은 지시서의 `Claude Opus 5.5`가 아니라 이 세션에 주어진 attribution 지시에 따라 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`로 적었습니다. 실제 실행 모델과 맞추기 위해서이며, 다른 표기를 원하면 주 세션이 정합니다(이 묶음의 커밋은 amend하지 않았습니다).
- 편집 방식: CRLF 파일과 혼합 줄 끝 파일은 Edit 도구 대신 줄 단위 바이트 편집 스크립트(앵커 줄의 줄 끝을 그대로 따름)로 고쳤습니다. 모든 커밋에서 `git diff --stat`이 변경 줄만 보여 주었고 줄 끝 형식은 `git ls-files --eol`로 유지됨을 확인했습니다.
- 표 행에 덧붙인 개정 괄호(PLAN_26 `:94`, PLAN_64 `:322`, PLAN_28 `:54`, `e2e/SSOT.md:18`)는 마크다운 표가 깨지지 않도록 행 끝이 아니라 마지막 칸 안에 넣었습니다.
- 문체: 새로 쓴 문서 본문은 '~입니다/~합니다'로, 코드 주석(`.py`)은 해당 파일의 기존 '~다' 체를 따랐습니다. 줄표는 쓰지 않았습니다.

### 계획서(PLAN_70)에 반영할 내용 모음

- 3.0 표: D-15, D-17, D-18, D-26, D-32, D-41, D-48, D-50, P2-1, P2-2, P2-3, P2-4, P2-5는 문서 정정 완료로 표시하고, D-16, D-31, D-34는 조사 보고서대로 '해소(Phase 2)'로 옮깁니다.
- D-41: 상한 상수 시험(선택 B)은 하지 않았습니다. 필요하면 3.3과 묶어 다시 판단합니다.
- D-43, D-46: 선행 조건 문장을 PLAN_68A K14에 넣었습니다. PLAN_70에는 '기록 위치: PLAN_68A K14' 한 줄만 두면 됩니다.
- Phase 4 입력: 종료 사유 기록(max-turn, step, token, wall-clock, per-tool timeout)을 재는 시험이 없다는 공백(P2-4)과, `apps.py:44-45` docstring이 `max_no_progress_turns`를 runaway 제동이라 적지만 이 값을 읽어 정지를 판정하는 코드가 `src`에 없다는 점(D-15 절 참조).
- 사용자 결정으로 남은 것: Q-MA-2(정기 청구 Scheduler Job을 만들 계획이 있는가, D-50 절 참조).
- `[impl-unwired-4]` 체크박스는 D-03(마감 통지) 결정 뒤 3.7에서 닫습니다(D-18 절 참조).

## D-15

- 커밋: `6f6c3b9e` (P2-4와 한 커밋으로 묶음. PLAN_27 `:1488` 뒤 개정 문단을 D-15와 P2-4가 함께 쓰므로 나눌 수 없었습니다.)
- RED 시험: 없음(문서 항목). 재확인으로 대신했습니다. `grep -n awaiting_impl test/security/test_gate_placement_runtime.py` 0건, `src/domain/services/`에 `gate_placement.py`, `progress.py`, `flywheel.py` 없음, `automation.py` 있음.
- 확인한 시험: `PYTHONUTF8=1 uv run --frozen --no-sync pytest test/security/test_gate_placement_runtime.py` 결과 `2 passed`. 이것으로 PLAN_33 행을 GREEN으로 바꾸는 근거를 실행으로 확인했습니다(조사 보고서는 실행하지 못했던 부분).
- 수정:
  - `docs/plans/PLAN_33_edd_loop_synthesis_overlay.md:141` 행의 마지막 칸 `🔴 RED`를 `✅ GREEN (2026-10-08 확인: security 표시 시험 2개, awaiting_impl 아님)`으로 치환(표 행 한 줄 안).
  - 같은 파일 `:146` 아래에 개정 문단 1개 추가(삭제된 3개 파일, 남은 것은 `automation.py`).
  - `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md` `:1488` 아래에 개정 문단 1개(D-15 몫: BudgetLedger 블록과 구현 위치가 맞지 않고, 필드는 `RuntimeControlKnobs`와 `run_context.py`에 있으며 판정 코드는 없음).
- 실행한 명령과 결과: 문서 시험 4개 파일(`test_memory_citations_resolve`, `test_plans_are_registered`, `test_entry_points_cite_paths_that_exist`, `test_testing_md_paths_exist`) `26 passed`. `git diff --stat`: PLAN_33 `+3 -1`, PLAN_27 `+2`. 줄 끝은 PLAN_27 CRLF 유지, PLAN_33 LF 유지(`git ls-files --eol`).
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-15를 '해소(Phase 3 문서 정정 완료)'로 표시.
- 남은 문제: `src/infrastructure/agents/apps.py:44-45` docstring이 'max_no_progress_turns가 예산을 푼 뒤 남은 유일한 runaway 제동'이라 적습니다. 그런데 `git grep -w max_no_progress_turns -- src`로 보면 값을 읽어 정지를 판정하는 코드가 없습니다(`run_context.py`와 `runtime_control.py`는 필드를 옮기기만 하고, `postgres_policy_provider.py:73`은 기본값 20을 공급할 뿐입니다). 이 docstring도 같은 종류의 낡은 주장일 수 있습니다. 이 묶음 범위 밖이라 고치지 않았고, Phase 4(에이전트 실행 경로) 판단 대상으로 넘깁니다.

## D-17

- 커밋: `b339d922`
- RED 시험: 없음(문서 항목). 재확인: `src/infrastructure/graph/nodes/` 디렉터리 없음, `git grep -w detect_repeat_miss -w improve_matching -w improve_scheduling -- src` 0건, 삭제 커밋 `a862d48d`(C4), `e6781502`(C3), `296412ff`(C5), `b714b35a`(C2) 확인.
- 조사 보고서와 달라진 점: `PLAN_03:117`의 `grader_node.py`는 Phase 2에서 지운 것이 아니라 `git log`에 한 번도 나타나지 않는 경로입니다(만든 적이 없습니다). 그래서 '(PLAN_70 Phase 2에서 제거)'라고 적지 않고 '이 경로의 grader_node.py는 만든 적이 없습니다. 채점 재시도 루프는 grade_manual_check.py와 grader.py로 구현했다가 C4에서 제거'라고 적었습니다.
- 수정:
  - 네 문서의 `**SPEC**` 줄 아래에 개정 문단 1개씩(PLAN_03/04/05/05B). 보고서는 'Status 줄 다음'이라 했으나 Status, 상위, SPEC 세 줄이 한 문단이라 중간에 인용 블록을 넣으면 뒤 줄이 인용에 딸려 들어가므로 SPEC 줄 아래(빈 줄 앞)로 옮겼습니다.
  - `PLAN_03:117`, `:132`, `:151` 줄 끝 표시.
  - `PLAN_03:169`, `PLAN_04:144`, `PLAN_05:144`, `PLAN_05B:108` 진척 줄 아래에 들여쓴 하위 항목 1개씩(블록 인용을 쓰면 목록이 끊겨서 하위 항목으로 바꿨습니다).
  - `PLAN_04:120` 줄 끝에 호출처 없음(D-03 처리 대상).
- 실행한 명령과 결과: 문서 시험 4개 파일 `26 passed`. `git diff --stat`: PLAN_03 `+6 -3`, PLAN_04 `+4 -1`, PLAN_05B `+3`, PLAN_05 `+3`. PLAN_03/04/05B CRLF 유지, PLAN_05 혼합 줄 끝 그대로(앵커 줄의 줄 끝을 따라 삽입).
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-17은 '체크박스를 진척 정본으로 읽지 않는다는 개정 문단 4개와 잔여 줄 표시'로 해소. 일괄 체크는 하지 않음.
- 남은 문제: `PLAN_04:120`의 문구는 D-03(마감 통지) 결정에 따라 바뀔 수 있습니다. 결정 뒤 '호출처 없음' 문구를 최신화해야 합니다. `PLAN_05B` 개정 문단의 '연계 구간' 해석은 보고서의 추정(연계 신호 부분)을 따랐습니다.

## D-18

- 커밋: `e3de9622`
- RED 시험: 없음(문서와 주석 항목). 재확인: `document_revisions.py:16` import, `:624` 호출, `test_distribution_engine_gaps.py:79-93`이 호출처 집합과 `drain_document_revisions` 호출 수 2를 단언합니다.
- 수정:
  - `docs/operations/REMAINING_WORK_20260906.md:646` 줄 끝에 개정 문장 1개. 줄 번호 대신 'impl-unwired-1부터 4까지 근거 줄'이라고 적어 줄이 밀려도 맞도록 했습니다. 현재 센서 등재 3건과 ④ 묶음 1건을 적었습니다.
  - `test/harness/test_declared_surface_has_a_runtime_path.py:82-84` 주석 2줄을 3줄로 교체(철회 문장). 보고서는 `:81-83`이라 했으나 Phase 2 이후 한 줄 아래였습니다. 동작 변화 없음.
  - `docs/plans/PLAN_64_agent_ready_remediation.md:322`는 표 행이라 마지막 칸 안(닫는 `|` 앞)에 개정 괄호를 넣었습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check`(센서 파일) 통과. 센서, `test_distribution_engine_gaps`, 문서 시험 4개 파일 `40 passed`. `git diff --stat`: RW 1줄, PLAN_64 1줄, 센서 `+3 -2`.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-18 해소. `[impl-unwired-4]` 체크박스는 D-03(마감 통지) 결정 뒤 3.7 REFACTOR에서 닫습니다(이 항목은 닫지 않았습니다).
- 남은 문제: `mypy` 전체는 실행하지 않았습니다(주석만 바꿨고 문서 묶음 범위라 `ruff`와 시험으로 갈음). `drain_document_revisions`가 운영에서 스케줄되는지(배포 Job 존재)는 확인하지 못했습니다(보고서와 같음).

## D-26

- 커밋: `11d831b1`
- RED 시험: 없음(신규 문서). 재확인: `generated.ts`를 직접 파싱해 255경로, 287오퍼레이션, 변경 오퍼레이션 174개를 얻었습니다. `endpoints.json` 머리는 189경로, 212오퍼레이션, 해시 `90fafea9...`입니다. `freeze.json:4008-4064`가 docs/qa 15개 파일의 해시를 기록합니다.
- 수정: `docs/qa/README.md` 신설(권고 A). 기존 15개 파일은 수정하지 않았습니다.
- 보고서와 달라진 점: 보고서는 '시험과 스크립트가 읽지 않는다'고 했으나 `e2e/qa/frontend/smoke.spec.ts:341`, `e2e/qa/screens.manifest.ts:15` 주석이 `screen-coverage.json`, `surface-coverage.json`을 함께 보라고 인용합니다(코드가 읽는 것은 아님). README에 '단언하는 곳은 찾지 못했고 주석 인용 3곳이 있다'고 정확히 적었습니다. 또한 디렉터리에는 6개가 아니라 15개 파일이 있으므로 화면 관련 JSON도 측정일 기준이라고 함께 적었습니다.
- 실행한 명령과 결과: 문서 시험 4개 파일 `26 passed`.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-26은 'README 신설로 스냅샷 표시(JSON은 증거 해시 때문에 수정 안 함)'로 해소.
- 남은 문제: 'freeze.json 해시를 대조하는 소비자가 없다'는 레포 안 검색 범위의 확인입니다.

## D-32

- 커밋: `fbac4c71`
- RED 시험: 없음(주석과 문서 항목). 재확인: `runtime.py`의 `build_agent_subagents`(`:2689`), `build_analyst`(`:2706` import, `:2710` 호출), `build_searcher`(`:2707`, `:2720`, Tavily 키가 있을 때만), `subagents_for=build_agent_subagents`(`:2592`), `analyst.py:92`와 `searcher.py:68`이 `seal_subagent`를 호출함을 읽어 확인했습니다.
- 수정:
  - `src/infrastructure/agents/subagent_authority.py:5-7` 모듈 docstring 3줄 중 뒤 2줄(`:6-7`)을 4줄로 교체. 동작 변화 없음.
  - `docs/plans/PLAN_45_donor_transplant.md`의 배선 실측 지도 표 마지막 행 아래(`:977` 뒤)에 개정 문단 1개. 보고서는 '`:979` 앞'이라 했고 표 안에 끼우면 표가 깨지므로 표 끝 다음에 넣었습니다. 표는 2칸 들여쓴 목록 안에 있어 개정 문단도 2칸 들여썼습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check`(해당 .py) 통과. `test_subagent_authority.py`, `test_donor_reachability.py`, `test_execute_tool_name_is_one_name.py`, `test_donor_tool_registry.py`와 문서 시험 4개 파일 합계 `56 passed`.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-32 해소.
- 남은 문제: 같은 PLAN_45 표의 `PolicyBoundSearch` · `TavilySearcher` 행('호출처 0, 검색 미도달')과 그 아래 '좋은 소식' 문단(Tavily 미도달)도 같은 이유로 낡았을 가능성이 큽니다. `build_agent_subagents`가 `TavilySearcher`를 만들기 때문입니다. 보고서 범위 밖이라 고치지 않았고, 이 개정 문단이 searcher 조건부 조립 사실만 적었습니다. `src/` 파일을 고쳤으므로 executable digest 입력이 바뀝니다(다른 담당의 `src` 수정과 같은 영향이며, 로컬 dev DB를 쓰는 사람은 refresh가 필요).

## D-41

- 커밋: `f2d1b8c5`
- RED 시험: 없음(주석과 docstring 항목, 권고 A). 재확인: `_UNWIRED_USE_CASES` 3건(`confirm_schedule`, `run_labor_eligibility`, `notify_deadline`), `_PORTS_WITHOUT_AN_ADAPTER` 2건. 보고서가 말한 `:18`, `:373-376`, `:401` 외에 사전 뒤 설명(`:93`)과 포트 설명(`:254`)의 '늘 수 없다', '3번째가 생기면 실패한다'도 보고서의 처리안대로 정정했습니다.
- 수정(모두 `test/harness/test_declared_surface_has_a_runtime_path.py` 안의 주석과 docstring, 동작 변화 없음): `:18` '4번째(use case)와 3번째(포트)', 사전 뒤 설명 3줄, 포트 사전 뒤 설명 2줄, `test_every_unwired_use_case_says_why_it_is_not_wired` docstring의 건수(당시 실측과 현재 ①1 ②0 ③1 ④1), `test_every_reason_cites_something_that_exists` docstring의 '소비자 미정 9건'을 1건으로.
- 하지 않은 것: 상한 상수 시험(선택 B). 보고서 권고 A를 따랐습니다.
- 실행한 명령과 결과: `ruff check`, `ruff format --check` 통과. 센서와 문서 시험 4개 파일 합계 `37 passed`. git diff --stat `+12 -9`.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-41은 '산문 정정으로 해소, 상한 시험은 하지 않음'(Q: 사용자 선택 A 가정). 사전 크기 상한을 단언으로 만들지는 3.3과 묶어 다시 판단할 수 있음.
- 남은 문제: `:9`, `:13`, `:21`, `:95`, `:210`의 '21개'는 '실측 2026-09-04' 날짜가 붙은 과거 측정값이라 그대로 두었습니다.

## D-48

- 커밋: `027aff9c` (D-50과 같은 파일이라 한 커밋)
- RED 시험: 없음(문서 항목, 목록 일치 시험은 하지 않기로 했습니다). 대신 수정 전후에 `git ls-files -z scripts`와 README 이름 대조 스크립트를 돌렸습니다. 수정 전 빠진 파일 23개(보고서는 hq probe를 6개라 했으나 HEAD에서 5개이며 fixture 하나가 따로), 수정 후 0개.
- 수정: `scripts/README.md` '7개 폴더'를 '8개 폴더'로, 절 제목의 건수 (8), (4), (7+1), (4), (3), (3), (4)를 지움(다시 어긋나기 때문), 행 23개 추가, `ops/` 절 신설(9개). workers 새 행은 '마지막 둘은 이미지에 없다' 문장이 맞도록 `run_law_ingest.py` 행 앞에 넣었습니다. e2e 표는 2열이라 소비자를 '하는 일' 칸 끝 괄호에 적었습니다.
- 실행한 명령과 결과: 문서 시험 4개 파일과 `test_scripts_are_runnable.py` 합계 `61 passed`. `git diff --stat` `+36 -8`, LF 유지.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: D-48 해소(목록 일치 시험 미추가). 재발 방지 시험은 3.3과 묶어 판단할 수 있습니다(basename 일치, 건수는 단언하지 않음).
- 남은 문제: 소비자 열은 `git grep -F 파일명` 결과이므로 파일명을 쓰지 않는 호출(모듈 import 등)은 놓쳤을 수 있습니다. README 첫머리의 '경로를 바꾸면 337곳이 따라온다' 같은 수치는 건드리지 않았습니다.

## D-50

- 커밋: `027aff9c` (D-48과 같은 커밋)
- RED 시험: 없음(문서 항목). 재확인: `deploy/api/Dockerfile:24-26`에 세 `COPY`(`run_recurring_billing.py`, `manage_cost_evidence.py`, `reconcile_model_budget.py`)가 있고 `git grep`으로 `.github`, `infra`, `deploy`에서 Job, Scheduler, 워크플로 호출이 없음을 확인했습니다. `docs/operations/BILLING_RECONCILIATION.md:27-28,48`이 앞의 둘을 사람이 실행하는 CLI로 적고, `docs/release/plan66/recurring-billing-worker.md:24`가 별도 Cloud Run Job의 주기 실행을 요구합니다.
- 수정: `scripts/README.md`의 `run_recurring_billing.py` 행 소비자 칸에 '이미지에 실리지만 실행 Job 이 없다(Scheduler 배포 전, 문서 경로)', ops 표의 두 행에 '사람이 직접 실행하는 운영 CLI. 이미지에 실리지만 Job 이 없다', ops 표 아래에 세 파일을 설명하는 ⚠️ 문단 1개.
- 하지 않은 것: `deploy/api/Dockerfile`은 고치지 않았습니다(`executable_digest.py`가 해시 입력으로 쓰고 줄 끝이 혼합이라 '보류'). Job 설계는 하지 않았습니다.
- 실행한 명령과 결과: D-48과 같음.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: Q-MA-2(정기 청구 Scheduler Job을 만들 계획이 있는가) 사용자 결정이 남아 있습니다. (a) 유지하고 PLAN_66 후속이면 README 표시로 충분합니다. (b) 범위를 줄여 `run_recurring_billing.py`와 시험 3개와 `Dockerfile:24`를 지우면 executable digest가 바뀌어 digest 핀 갱신이 따릅니다.
- 남은 문제: `BILLING_COLLECTION_ENABLED` 기본값이 운영 배포에서 0인지는 배포 설정을 읽지 않아 README에 적지 않았습니다.

## P2-1

- 커밋: `f1e48289`
- RED 시험: 없음(문서 항목). 재확인: `test/e2e/test_mon02.py`, `test/e2e/test_exe01_loop.py` 부재와 삭제 커밋(`b714b35a`, `a862d48d`), `git grep -w ParkingReserve -w suggest_parking_reserve -- src web test e2e` 결과가 spec 한 줄뿐, `seedTo('mon02:recipe-seeded')`가 `a0592aa5`에서 spec에 들어온 뒤 어디에도 정의되지 않음.
- 수정: `e2e/specs/mon-02-margin.md:4` 줄 끝 개정 괄호, 같은 파일 `:22` 아래 개정 문단 1개(Flow 한 줄 설명과 성공 기준의 파킹통장 리포트도 같다는 문장을 더함), `e2e/specs/exe-01-manual-check.md:5` 줄 끝 개정 괄호, `e2e/SSOT.md:18`.
- 보고서와 달라진 점: SSOT 18행은 표 행이므로 보고서의 '행 끝'이 아니라 마지막 칸 안(닫는 `|` 앞)에 넣어 표가 깨지지 않게 했습니다.
- 실행한 명령과 결과: `test_e2e_kit_liveness_guard.py`와 문서 시험 4개 파일 `27 passed`. `git diff --stat`: mon-02 `+3 -1`, exe-01 1줄, SSOT 1줄. mon-02와 exe-01은 CRLF, SSOT.md는 혼합 그대로.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: P2-1 해소.
- 남은 문제: `exe-01-manual-check.md`의 1.4 '누락 항목은 미완료로 남고 알림 표시'도 `notify_missing` 삭제(C4)와 어긋날 수 있으나, 이 spec 은 계획 스텁이고 보고서가 지정한 범위 밖이라 고치지 않았습니다. `/e2e-gen` 스킬이 낡은 stub 를 읽고 없는 시드를 쓰려 할 수 있다는 점은 보고서의 추정을 따릅니다.

## P2-2

- 커밋: `98216ee5`
- RED 시험: 없음(문서 항목). 재확인: `git grep -w fold_consent_events -w ConsentEvent -w ConsentProjection -w validate_consent_transition -- src test web scripts` 결과는 `governance.py:8-9` docstring 두 줄뿐(정의와 사용 없음), `p2-run-pb.md:71,169`와 `p2-followups.md:22`가 불일치를 기록, 삭제 커밋 `24eedb10`(C1c).
- 수정: `docs/release/plan70/phase2-manifests/p2-manifest-routes.md:316` 아래에 개정 문단 1개.
- 실행한 명령과 결과: 문서 시험 4개 파일 `26 passed`. `git diff --stat` `+2`, LF 유지.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: P2-2 해소(별도 계획서 문구 없음).
- 남은 문제: 이 파일의 다른 문장에 비슷한 낡음이 더 있는지는 316행 외에는 읽지 않았습니다(보고서와 같음). `p2-run-pb.md:169`의 다른 항목(`ApprovalGate.stage` 사용, C6)은 이 항목 범위 밖입니다.

## P2-3

- 커밋: `4e330e56`
- RED 시험: 없음(문서 항목). 재확인: 포트 모듈 목록과 클래스 수를 AST로 측정(`model_gateway` 13, `runtime_control` 10, `tool_execution` 16 등), `inner_agent.py` 부재, `git ls-files`로 계층별 `.py` 229/59/352, `web` 720(ts/tsx 701), `archive/mobile` 31, `capability_tick.py`와 `kernel.py` 삭제(`d009c83a`), `composition.py` 부재와 `composition/` 패키지 존재.
- 수정(선택 B, 보고서 권고): `docs/specs/TECH_SPEC.md` 개정 문단 3개(§3.1 제목 아래, §3.2 표 아래, §9.1 제목 아래), 제목 3곳(`### 3.1`, `### 9.1`, `### 9.2`) 끝에 '(2026-09 시점 값, 현재와 다름)'. 원문 표와 문단은 지우지 않았습니다.
- 보고서와 달라진 점: 보고서는 '삽입 위치 :134, :345, :85'였으나 §3.1 개정 문단은 제목 바로 아래(첫 굵은 줄 위)에 넣었습니다. 측정값이 작업 중에 달라졌고(web 719에서 720, 포트 모듈 38에서 37) 이것이 옵션 B(명령으로 대체)를 택한 이유를 다시 확인해 줍니다. 그래서 새 숫자에는 '약'과 측정일을 붙였습니다.
- 실행한 명령과 결과: 문단에 적은 `git ls-files` 명령과 AST 명령을 그대로 실행해 결과가 나옴을 확인. `test_spec_capability_table_matches_the_catalog.py`와 문서 시험 4개 파일 합계 `30 passed`. `git diff --stat` `+9 -3`, CRLF 유지.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: P2-3 해소(방식 B: 숫자 대신 측정 명령).
- 남은 문제: §3.1 하위 표의 하위 폴더별 수는 개정 문단에 일일이 적지 않고 명령으로 대체했습니다. 106이 어떤 정의로 나온 값인지, 포트 표 '클래스 수'가 Protocol만 센 것인지는 보고서와 같이 재현하지 못했습니다.

## P2-4

- 커밋: `6f6c3b9e` (D-15와 같은 커밋)
- RED 시험: 없음(문서 항목). 재확인: `test/unit/kernel/test_run_budgets.py`는 HEAD에 없음(`test/unit/kernel/`에 파일 목록 확인), 삭제 커밋 `d009c83a`(PLAN_44 Phase 3) 확인, `test/unit/model/test_run_budget_allows_many_calls.py`와 `test/integration/test_model_budget_ledger.py` 실재 확인.
- 수정:
  - PLAN_27 `:1488` 아래 개정 문단(D-15와 합침): 삭제 시점, 'PLAN_45 인수' 미확인, 현재 예산 시험 2개, 종료 사유 기록 시험 공백은 Phase 4.
  - `docs/plans/PLAN_01_foundation.md:234` 줄 끝에 `(PLAN_44 Phase 3에서 제거, 현재 시험 없음. PLAN_27 CS-6의 2026-10-08 개정 참조)`.
  - `docs/plans/PLAN_26_agentops_cloudnative_revision.md:94`는 표 행이라 행 끝이 아니라 마지막 칸 안(닫는 `|` 앞)에 같은 괄호를 넣었습니다.
- 확인: D-15와 같음(문서 시험 `26 passed`). PLAN_01 CRLF, PLAN_26 LF 유지.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: '종료 사유 기록(max-turn, step, token, wall-clock, per-tool timeout) 시험 공백'을 Phase 4 입력으로 등재. 이 항목 자체는 해소.
- 남은 문제: `PLAN_01_foundation.md:206`(미체크 `[ ]` 줄)도 같은 삭제된 파일을 인용하지만 보고서가 `:234`만 지정했고 미체크라 '만들 시험' 목록으로 읽히므로 고치지 않았습니다. `TESTING.md`의 'PLAN_45 인수' 문구(`:395,396,477`)는 보고서 지침대로 Phase 4에서 공백을 확정한 뒤 정정합니다.

## P2-5

- 커밋: `f1d5afa8`
- RED 시험: 없음(문서 항목). 재확인: `git grep -w VersionSnapshot -w VersionRegistry -- src test web` 0건, `PolicySnapshotRef`는 `src/domain/interfaces/ports/policy.py:94`, `VersionBundle`은 `src/domain/entities/phase2_foundations.py:339`이며 `src/application/use_cases/phase2_foundations.py`가 롤백과 canary 판정에 씀.
- 수정: `docs/plans/PLAN_28_agentops_control_plane_ready_kernel.md` 기존 2026-10-07 개정 문단(`:95`) 아래에 개정 문단 1개, `:54` `VersionRegistry` 행의 마지막 칸 안에 계획용 이름 표시(선택 항목까지 처리). `:92`와 검증 명령 줄은 지우지 않았습니다.
- 실행한 명령과 결과: 문서 시험 4개 파일 `26 passed`. `git diff --stat` `+3 -1`, CRLF 유지.
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: P2-5 해소.
- 남은 문제: `VersionBundle`이 PLAN_28이 의도한 `VersionSnapshot`과 같은 개념이라는 판단은 보고서와 마찬가지로 필드 이름의 일치에서 낸 추정입니다.

## D-43

- 커밋: `af41fb2a`
- RED 시험: 없음(문서 항목, 코드 변경 없음). 재확인: `tick_maintenance.py:76`의 `retention_sweeper` 분기, `runtime.py:2744,2787,3163,3396`(`memory_sweeper` 인자와 `soft_memory_retention_configured`), 운영 호출자 부재, 마이그레이션 `0041_soft_memory_subject_authority.sql`의 트리거 `restrict_soft_memory_approval`, `restrict_soft_memory_consent_update`.
- 수정: `docs/plans/PLAN_68A_agent_manager_contracts.md` K14 Dependencies 줄(`:497`) 아래에 'M4 선행 조건(2026-10-08 PLAN_70 개정)' 항목 1개. 보고서가 'K14 Dependencies 옆'이라 했으므로 따랐습니다. K15 행동(`:512`)의 '옛 sweeper를 살아있다고 가정하지 않음'과 맞물리도록 현재 훅이 항상 꺼져 있다는 사실도 적었습니다.
- 실행한 명령과 결과: 문서 시험 4개 파일 `26 passed`. `git diff --stat` `+1`, LF 유지(`git ls-files --eol` `w/lf`).
- PG 재실행 필요: 없음.
- 계획서에 반영할 내용: PLAN_70 3.6 또는 3.0 표에 'D-43, D-46 선행 조건은 PLAN_68A K14에 기록함'을 한 줄 적으면 됩니다. D-43과 D-46의 분류(라)는 바뀌지 않습니다.
- 남은 문제: '함수 10개, 표 3개' 수치는 조사 보고서(p3-triage-etc.md D-43)를 따른 것이고 이 작업에서 다시 세지 않았습니다(트리거 이름과 일부 함수는 grep 으로 확인). hosted DB의 `agent_soft_memories` 행 수는 확인하지 못했습니다(PLAN_44:641도 미확인).

