# Phase 3 3.1 분류 확정: 묶음 '마' (문서·표시 정정)

기준: 브랜치 `codex/plan70-agent-manager`, HEAD `fbb25dc7`, 조사일 2026-10-08. 읽기 전용 조사이며 시험은 실행하지 않았습니다. '확인'은 파일을 읽거나 `git grep`, 스크립트로 직접 본 것이고 '추정'은 읽지 못했거나 추론한 것입니다.

## 요약

- 맡은 13건 중 3건(D-16, D-31, D-34)은 Phase 2에서 이미 해소되었습니다. 나머지 10건과 추가 5건(P2-1~P2-5)은 정정이 필요합니다.
- '바'로 분류를 바꿀 항목은 없습니다. D-16은 처분 재검토가 이미 Phase 2에서 '삭제'로 끝났습니다(남은 `plan_memory_egress`는 '라'로 이관).
- 사용자 결정이 필요한 부속 질문이 둘 있습니다. Q-MA-1(D-36, `PendingWiring` 컴포넌트와 센서의 처리), Q-MA-2(D-50, 정기 청구 Job). 둘 다 해당 항목의 문서 정정 자체를 막지 않지만 D-36은 Q-MA-1 응답 전에 착수하지 않기를 권합니다.
- 코드·시험 변경이 따르는 항목은 D-36(웹 + vitest 3곳 + e2e 1곳), D-32와 D-41(주석만, 동작 변화 없음), D-18(센서 주석)입니다. 나머지는 문서 변경입니다.

## 요약 표

| 번호 | 초기 분류 | 확정 분류 | 현재 상태(한 줄) | 처리안(한 줄) | 줄 끝 형식 |
|---|---|---|---|---|---|
| D-15 | 마 | 마 (잔여 3곳) | PLAN_33/27 개정 문단은 Phase 2에서 들어감. PLAN_33 `:141`, `:146`, PLAN_27 `:1488` 블록이 남음 | 개정 문단 2개와 셀 1개 정정 | PLAN_33 LF, PLAN_27 CRLF |
| D-16 | 마 | 해소됨 | 도너 학습 7모듈과 `authorize_subagent_tool`, `debit_parent_ledger`를 Phase 2에서 삭제하고 PLAN_44/46에 개정 | 수정 없음. PLAN_70 표에 '해소' 표시 | 해당 없음 |
| D-17 | 마 | 마 (범위 축소) | 지운 코드 줄은 주석됨. 체크박스 자체가 진척 정본이 아님(PLAN_03 43개 중 체크 0) | 개정 문단 4개, 주석 4줄. 일괄 체크 금지 | PLAN_03/04/05B CRLF, PLAN_05 혼합 |
| D-18 | 마 | 마 | `flag_revised_standards`가 `document_revisions.py:624`에서 호출되는데 RW와 센서 주석, PLAN_64가 '미배선' | RW `:646` 개정, 센서 주석 3줄, PLAN_64 `:322` | RW CRLF, 센서 LF, PLAN_64 CRLF |
| D-26 | 마 | 마 (스냅샷 표시) | `docs/qa` JSON 3개가 2026-08-24 스냅샷(212/189 대 HEAD 287/255), 삭제 route 잔존, 해시가 PLAN68 증거에 고정 | `docs/qa/README.md` 신설(권고 A). JSON은 수정 금지 | 신규 파일 |
| D-31 | 마 | 해소됨 | PLAN_60 `:2004`, PLAN_49 `:1194`에 Phase 2 GS-6 개정 완료 | 수정 없음 | 해당 없음 |
| D-32 | 마 | 마 | `subagent_authority.py:5-7` 주석이 '미배선'인데 `runtime.py:2689`가 조립 | 주석 교체, PLAN_45 `:975` 아래 개정 | .py LF, PLAN_45 CRLF |
| D-34 | 마 | 해소됨 | `InquiryPort`를 삭제하고 센서 사유도 갱신 | 수정 없음 | 해당 없음 |
| D-35 | 마 | 마 (문구는 D-23 후) | PLAN_32A `:144`, PLAN_61 9.4/9.4a가 운영 조립을 암시하나 `build_vision_gateway` 호출 0건 | 사실만 적는 개정 문단 2개 | PLAN_32A LF, PLAN_61 CRLF |
| D-36 | 마 | 마 + Q-MA-1 | '준비 중' 표시가 거짓. 응답·철회 BFF 4종, 화면, 시험이 이미 있음 | `staffPending` 삭제, vitest 3곳과 e2e 1곳과 문서 3곳 동시 수정 | 혼합(D-36 절 참조) |
| D-41 | 마 | 마 (주석 정정) | 등재 3건/포트 2건. 집합 일치는 이미 단언되나 숫자 산문 3곳이 낡음 | 산문 정정(권고 A). 상한 시험은 선택(B) | LF |
| D-48 | 마 | 마 | README가 7개 폴더라 적으나 8개, `ops/` 절 없음, 누락 파일 23개 | 행 추가, 선택으로 목록 일치 시험 | LF |
| D-50 | 마 | 마 (+Q-MA-2 후속) | Dockerfile `:24-26` COPY 3줄, 실행 Job 없음. 둘은 수동 CLI, 하나(정기 청구)만 Job이 필요 | README 행으로 표시. Dockerfile은 digest 때문에 수정 금지 | README LF |
| P2-1 | (추가) | 마 | `mon-02-margin.md:4`가 지운 `test_mon02.py` 인용. `exe-01-manual-check.md:5`도 같은 오류 | 줄 끝 개정 2곳과 문단 1개 | CRLF |
| P2-2 | (추가) | 마 | `p2-manifest-routes.md:316`이 `fold_consent_events`를 '공유라서 유지'라 적었으나 C1c가 삭제 | 개정 문단 1개 | LF |
| P2-3 | (추가) | 마 | `docs/specs/TECH_SPEC.md`의 포트 표(9모듈/69), 웹 106파일, §3 계층 수치가 모두 낡음 | 개정 문단 3개(측정 방식을 명령으로 대체, 권고 B) | CRLF |
| P2-4 | (추가) | 마 | `test_run_budgets.py`는 PLAN_44에서 삭제. PLAN_27 `:1482` 개정은 있으나 PLAN_01 `:234`는 [x]로 남음 | 개정 문단 1개와 괄호 2곳. 종료 사유 시험 공백은 Phase 4로 | PLAN_27/01 CRLF, PLAN_26 LF |
| P2-5 | (추가) | 마 | `VersionSnapshot`은 구현된 적 없음. 실제 타입은 `VersionBundle` | 개정 문단 1개 | CRLF |

## 사용자 확인이 필요한 선택

| 질문 | 선택지 | 권고 | 영향 |
|---|---|---|---|
| Q-MA-1 (D-36) '준비 중' 절이 비면 `PendingWiring`(사용처 0건)과 점선 규칙, 센서 3개를 어떻게 하나 | A 함께 삭제 / B 남기고 센서 단언 완화 / C 실제로 없는 직원 기능을 채움 | A | `design-tokens.test.ts` 4곳, `globals.css:1087`, `PendingWiring.tsx` |
| Q-MA-2 (D-50) 정기 청구 Scheduler Job을 만들 계획이 있나 | a 유지하고 PLAN_66 후속 / b 범위 축소해 3파일 삭제 | a | b는 `deploy/api/Dockerfile` 변경으로 executable digest가 바뀜 |
| (D-26) 스냅샷 처리 | A README 신설 / B JSON 부분 정정 / C 생성기 신설 후 재생성 | A | B는 PLAN68 증거 해시와 어긋남 |
| (D-41) 등재 사전 상한 시험 | A 산문 정정만 / B 상한 상수 시험 추가 | A | B는 `test_security_gate_scope.py`가 피한 '숫자만 고치는 손짓'을 부름 |
| (P2-3) TECH_SPEC 수치 | A 2026-10-08 실측값을 적음 / B 측정 명령으로 대체 | B | A는 곧 다시 낡음 |

## 같은 줄을 여러 항목이 건드리는 자리 (한 번에 처리)

- `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md:1488` 뒤: D-15와 P2-4가 같은 위치에 개정 문단을 넣습니다. 한 문단으로 합칩니다(문구는 P2-4 절에 D-15의 BudgetLedger 문장을 더함).
- `scripts/README.md`: D-48의 행 추가와 D-50의 소비자 칸 문구를 같은 편집에서 처리합니다.
- `docs/operations/REMAINING_WORK_20260906.md`: D-18(`:646-647`)과 D-36(`:571-575`)이 다른 줄을 고치므로 충돌하지 않습니다. 3.7 REFACTOR의 RW 갱신과 합칩니다.
- `docs/plans/PLAN_70_autonomous_manager_agent.md:242`: 3.0 표에서 D-16, D-31, D-34를 '해소'로 옮기고 나머지 확정 분류를 반영합니다.

## 줄 끝 형식 (작업 트리 `git ls-files --eol`, 인덱스는 모두 LF, `core.autocrlf=true`)

| 형식 | 파일 |
|---|---|
| CRLF | PLAN_00, 01, 03, 04, 05B, 27, 28, 37, 44, 45, 46, 49, 60, 61, 64, `REMAINING_WORK_20260906.md`, `docs/specs/TECH_SPEC.md`, `docs/specs/SPEC_화면_배선.md`, `e2e/specs/mon-02-margin.md`, `e2e/specs/exe-01-manual-check.md`, `docs/qa/*.json`, `web/app/work/more/page.tsx`, `web/lib/design-tokens.test.ts`, `web/components/PendingWiring.tsx`, `web/app/globals.css` |
| LF | PLAN_26, 32A, 33, `scripts/README.md`, `web/lib/staff-nav.ts`, `web/lib/staff-nav.test.ts`, `e2e/tests/staff-attendance.spec.ts`, `docs/release/**`(`.gitattributes`), `*.py`(`.gitattributes`), PLAN_70(작업 트리 LF) |
| 혼합(`w/mixed`) | `PLAN_05_cap_PEO-01.md`, `e2e/SSOT.md`, `deploy/api/Dockerfile` |

CRLF 파일을 `Edit`으로 고칠 때는 여러 줄 `old_string`이 줄 끝 때문에 실패하거나 표 행을 깨뜨릴 수 있으므로, 줄 하나의 끝에 덧붙이는 방식이나 줄 단위 삽입을 씁니다. 혼합 파일은 편집 전후 `git diff --stat`으로 변경 줄 수가 예상과 같은지 확인합니다.

## 항목별 절

### D-15 계획 문서가 낡음 (PLAN_33, PLAN_27)
- 현재 상태: 대부분 Phase 2에서 이미 개정 문단으로 해소되었습니다(확인).
  - PLAN_33 `docs/plans/PLAN_33_edd_loop_synthesis_overlay.md:166`에 '2026-10-07 PLAN_70 개정' 문단이 있고, `:137`, `:138`, `:169`, `:170`, `:172`에 '(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)'이 붙어 있습니다.
  - PLAN_27 `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md:1374`, `:1376`, `:1482`에 개정 문단 3개가 있습니다. `:1482`는 `application/kernel.py`, `progress.py`, `test/unit/kernel/test_run_budgets.py`가 없다고 적습니다.
  - 목록이 인용한 `application/kernel.py`, `capability_tick.py`는 PLAN_33에는 이제 한 번도 나오지 않습니다(`grep` 0건). PLAN_27에서는 개정 문단 안에서만 '삭제됨'으로 나옵니다.
  - 남은 불일치 3곳(확인): ① PLAN_33 `:146`이 '`src/domain/services/{gate_placement,progress,automation,flywheel}.py`'를 현재 구조처럼 적는데, HEAD의 `src/domain/services/`에는 `automation.py`만 있습니다. ② PLAN_33 `:141`이 `test/security/test_gate_placement_runtime.py`를 'security, awaiting_impl | 🔴 RED'로 적는데 파일은 `pytestmark = [pytest.mark.security]`뿐이고 시험 2개(`:12`, `:54`)가 있어 `awaiting_impl`이 아닙니다. ③ PLAN_27 `:1470-1473`의 `BudgetLedger` 코드 블록과 `:1488`의 '구현 위치: progress.py + kernel.py'는 개정 문단(`:1482`) 아래에 있어 문맥상 덮이지만 블록 자체는 원문 그대로입니다. 참고로 `max_no_progress_turns`, `max_repeated_tool_calls` 필드는 `src/domain/interfaces/ports/runtime_control.py:264-265`의 `RuntimeControlKnobs`와 `src/application/run_context.py:37-38,163-164`에 남아 있어 '필드는 있고 판정 함수가 없다'가 정확한 표현입니다.
- 분류: 마 유지. 새 코드 결함이 아니고 문서 잔여 정정입니다.
- 처리안(원문 보존, 개정 문단 덧붙이기):
  - `PLAN_33_edd_loop_synthesis_overlay.md:146` 다음 줄에 `> **2026-10-08 PLAN_70 Phase 3 개정.** 위 서비스 파일 중 gate_placement.py, progress.py, flywheel.py는 PLAN_70 Phase 2에서 삭제했다. 현재 src/domain/services/에는 automation.py만 있다.` 추가(LF 파일).
  - `PLAN_33_edd_loop_synthesis_overlay.md:141`은 표 행입니다. 행 아래에 줄을 덧붙이면 표가 깨지므로, 같은 줄 마지막 칸의 `🔴 RED`를 `✅ GREEN (2026-10-08 확인: security 표시 시험 2개, awaiting_impl 아님)`으로 바꿉니다(줄 하나 안에서의 치환). 적용 직전에 `grep -n awaiting_impl test/security/test_gate_placement_runtime.py`가 0건인지 다시 확인합니다.
  - `PLAN_27_...contract.md:1488` 바로 뒤(`:1489`는 빈 줄)에 개정 문단을 넣되, P2-4와 같은 위치이므로 한 문단으로 합칩니다. D-15 몫의 문장은 `위 '구현 위치'와 1470-1473행의 BudgetLedger 블록은 현재 코드와 맞지 않는다. 같은 이름의 필드는 RuntimeControlKnobs(runtime_control.py:264-265)와 run_context.py(:37-38)에 있고, 판정 함수는 없다.`입니다(CRLF 파일).
- 줄 끝 형식: PLAN_33 LF(작업 트리 `w/lf`), PLAN_27 CRLF(`w/crlf`, 인덱스는 LF, `core.autocrlf=true`).
- 확인과 추정: 개정 문단 존재와 파일 부재는 확인. 'PLAN_33 `:141`을 GREEN으로 바꾸어도 되는가'는 TESTING.md `:89`, `:510`이 같은 시험을 GREEN 센서로 적는 것을 근거로 한 추정이며, 게이트 시험 2개의 통과 여부는 시험을 실행하지 않아 확인하지 못했습니다.

### D-16 처분이 빠진 채 닫힘 (PLAN_00/44/46)
- 현재 상태: Phase 2에서 코드 삭제와 문서 개정으로 해소되었습니다(확인). '처분 재검토'는 이미 끝났고 결론은 '존치'가 아니라 '삭제'였습니다.
  - 도너 학습 7모듈: `test/harness/test_donor_reachability.py`의 `_SOURCE_HEALTH_AXIS`가 빈 dict입니다(주석 '학습/복기 절반 7모듈을 지웠다', 2026-10-07 PLAN_70 Phase 2 C13). 목록이 말한 '판정 대기 센서'는 더 이상 없습니다. PLAN_46 `docs/plans/PLAN_46_donor_activation.md:262`, `:739`에 '(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)'이 붙어 있습니다.
  - `authorize_subagent_tool`, `debit_parent_ledger`: `git grep`으로 `src`, `test`, `scripts`, `web`에서 호출 0건이고, 정의도 없습니다(두 이름은 `src/domain/services/subagent.py:6`과 `test/unit/kernel/test_subagent_runtime_manifest.py:7` docstring에만 '지웠다'는 문맥으로 남음). PLAN_44 `docs/plans/PLAN_44_agent_layer_removal.md:66`의 '2026-10-07 PLAN_70 개정' 문단이 4행 표의 '분할'과 분할 표의 '존치' 판정을 '삭제'로 정정해 두었고, `:453` 근처 분할 표 뒤에도 같은 개정 문단이 있습니다.
  - PLAN_00 `docs/plans/PLAN_00_index.md:114`(PLAN_46 행)는 '코드 잔여 0'이라 적는데, 이제 사실과 맞습니다. 이 행은 고칠 필요가 없습니다.
- 분류: 변경. 마에서 '해소됨(Phase 2 처리)'으로 옮깁니다. '바'(제품 판단)로 바꿀 필요는 없습니다. 존치 판정 재검토가 요구한 판단은 Phase 2 `p2-run-pb.md:127-137`에서 이미 '삭제'로 내려졌습니다.
- 남은 부분: PLAN_44가 같은 표에서 '제품 결정 종속'으로 보류한 `plan_memory_egress`(`src/domain/services/subagent.py:22`)와 포트 `SubagentRuntimeManifest`(`src/domain/interfaces/ports/state_runtime.py:45`)는 `src` 호출 0건, 시험 1파일(`test/unit/kernel/test_subagent_runtime_manifest.py:37-43`)만 부릅니다. 이는 분류 '라'(결정 6, 소프트 메모리 보류)의 대상이고 목록 §8.5에 이미 걸려 있어 새 질문을 만들지 않습니다. PLAN_70 Notes에 'D-16 잔여: plan_memory_egress는 라(결정 6)로 이관'이라고 한 줄 적으면 됩니다.
- 처분안: 추가 문서 수정 없음. PLAN_70 Phase 3 표(`docs/plans/PLAN_70_autonomous_manager_agent.md:242`)에서 D-16을 '마(해소됨, Phase 2 B7b/B7c/C13/pb)'로 표시합니다. PLAN_70은 작업 트리 기준 LF이지만 `git` 경고(LF will be replaced by CRLF)가 나오므로 편집 후 `git diff --stat`에 줄 끝 전체 변경이 섞이지 않는지 확인합니다.
- 확인과 추정: 삭제 사실과 개정 문단은 확인. `plan_memory_egress`를 '라'로 이관하는 것이 사용자 의도와 맞는지는 추정입니다(`p2-manifest-a1.md:185`는 '보류, 목록 §8.5 소프트 메모리 재사용 후보와 연결'이라고만 적습니다).

### D-17 계획서 체크박스가 코드와 어긋남 (PLAN_03/04/05/05B)
- 현재 상태: 모양이 둘로 갈라졌습니다(확인).
  - (가) Phase 2가 `detect_repeat_miss`, `improve_matching`, `improve_scheduling`, `notify_missing`, `distribute_manual`, `suggest_parking_reserve`를 지우면서 해당 체크박스 줄 뒤에 '(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)'을 붙였습니다. 예: `docs/plans/PLAN_03_cap_EXE-01.md:134`, `:116`, `docs/plans/PLAN_04_cap_MON-03.md:128`, `docs/plans/PLAN_05_cap_PEO-01.md:103`, `docs/plans/PLAN_05B_cap_MON-02.md:82`. 이 줄들은 '미체크인데 코드가 있다'에서 '미체크이고 코드를 지웠다고 적혀 있다'로 바뀌어 일치합니다. 센서 `REG ④`도 `test/harness/test_declared_surface_has_a_runtime_path.py:49-89`에서 `notify_deadline` 1건만 남았고 나머지는 '지웠다'는 주석으로 바뀌었습니다.
  - (나) 원래 문제의 큰 부분은 줄 단위가 아니라 문서 단위입니다. PLAN_03 체크박스 43개 중 [x]가 0개, PLAN_04 23개 중 0개, PLAN_05B 17개 중 0개, PLAN_05 20개 미체크와 7개 체크입니다(`grep -c`). 그런데 네 문서 모두 `Status` 줄이 '✅ Impl Complete'이고(`PLAN_03:5`, `PLAN_04:5`), 존재 확인 스크립트로 보면 `src/domain/entities/manual.py`, `src/application/use_cases/receive_manual_photo.py`, `evaluate_manual_check.py`, `ingest_grants.py`, `match_and_draft.py`, `generate_schedule.py`, `confirm_schedule.py` 등 미체크 줄이 가리키는 파일 대부분이 HEAD에 있습니다(약 40줄). 즉 체크박스는 '착수 시점의 작업 목록'으로만 쓰였고 진척의 정본이 아닙니다.
  - 지운 코드를 가리키지만 주석이 빠진 줄이 남아 있습니다(확인): `PLAN_03:132`, `:151`(둘 다 `detect_repeat_miss`), `:117`(`src/infrastructure/graph/nodes/grader_node.py`는 HEAD에 없음), `:169`('P5 Learn/E2E ✅ (telemetry·detect_repeat_miss·e2e loop)'). `PLAN_03:177`과 `:134`, `:116`은 이미 주석이 있습니다.
  - 네 문서의 진척 줄도 같은 모양으로 낡았습니다(확인): `PLAN_03:169`, `PLAN_04:144`, `PLAN_05:144`는 'P5 Learn/E2E 100%'(또는 ✅)라 적는데 Learn 루프 use case(`detect_repeat_miss`, `improve_matching`, `improve_scheduling`)는 Phase 2에서 지웠습니다. `PLAN_05B:108`의 'P4 연계/E2E 100%'도 `emit_margin_signal` 삭제(C2)와 어긋납니다(추정: 연계 신호 부분).
  - `PLAN_04:120`의 `notify_deadline.py`는 HEAD에 있고 호출처가 없습니다(`git grep -w notify_deadlines -- src scripts`는 정의 한 곳뿐). 이 줄의 미체크는 오히려 실제와 맞습니다. 분류 '바'의 D-03(마감 통지 미발송)과 같은 사실입니다.
- 분류: 마 유지. 범위는 '줄 단위 정정'이 아니라 '체크박스를 진척 정본으로 읽지 말라는 개정 문단 4개와 잔여 줄 6곳 주석'으로 좁히기를 권합니다.
- 처리안(원문 보존, 일괄 체크 금지):
  - 일괄로 [x] 치환하지 않습니다. 줄마다 코드·시험·통과 여부가 달라 일괄 치환은 조용히 틀립니다(메모리 '일괄 치환은 조용히 틀린다').
  - `PLAN_03:5`(Status 줄) 다음 줄에 `> **2026-10-08 PLAN_70 Phase 3 개정.** 이 문서의 Phase별 체크박스는 착수 시점의 작업 목록이며 구현 상태를 반영하지 않는다. 구현 상태의 정본은 Status 줄, 6절 Progress Tracking, 센서이다. 2026-10-07 PLAN_70 Phase 2에서 지운 코드는 해당 줄에 '제거'로 표시했다.`를 넣습니다. `PLAN_04`, `PLAN_05`, `PLAN_05B`도 같은 위치에 같은 문단을 넣습니다.
  - `PLAN_03:132`, `:151`, `:117` 줄 끝에 '(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)'을 붙입니다. `:169`는 줄 아래에 `> 2026-10-08 개정: P5의 detect_repeat_miss와 telemetry 이벤트는 PLAN_70 Phase 2에서 제거했다.`를 덧붙이고, `PLAN_04:144`, `PLAN_05:144`에도 같은 취지의 한 줄('P5 Learn 구간의 코드는 PLAN_70 Phase 2에서 제거')을 덧붙입니다. 진척 줄이 단락 안의 한 줄이라 표가 깨질 위험은 없습니다.
  - `PLAN_04:120`에는 '(호출처 없음, PLAN_70 D-03 처리 대상)'을 덧붙입니다. D-03 결정(바)에 따라 문구를 바꿉니다.
- 줄 끝 형식(작업 트리, `git ls-files --eol`): `PLAN_03` CRLF, `PLAN_04` CRLF, `PLAN_05B` CRLF, `PLAN_05` 혼합(`w/mixed`). `PLAN_05`는 편집 도구가 일부 줄만 맞추면 혼합이 더 늘 수 있으므로, 편집 전에 `file`과 `git ls-files --eol`로 확인하고 편집 후 `git diff --stat`에서 변경 줄 수가 예상(문단 1개 + 주석 몇 줄)과 같은지 확인합니다. 인덱스는 모두 LF라 커밋 때 정규화됩니다.
- 확인과 추정: 체크박스 개수, 파일 존재, 주석 유무는 스크립트와 `grep`으로 확인. '체크박스는 작업 목록이었다'는 해석은 네 문서의 Status 줄과 체크 0개라는 사실에서 낸 추정입니다. 시험 통과 여부는 실행하지 않았습니다.

### D-18 낡은 문서 표시 (REMAINING_WORK impl-unwired-4)
- 현재 상태: 부분 해소. Phase 2가 삭제한 다섯 use case 표시는 갱신되었고, `flag_revised_standards` 표시는 그대로 낡아 있습니다(확인).
  - `docs/operations/REMAINING_WORK_20260906.md:646`은 `detect_repeat_miss`, `distribute_manual`, `improve_matching`, `improve_scheduling`, `notify_deadline`, `notify_missing`, `flag_revised_standards` '일곱'을 소비자 미정으로 적고, 줄 끝에 '이 중 detect_repeat_miss, improve_matching, improve_scheduling, notify_missing, distribute_manual 다섯은 PLAN_70 Phase 2에서 제거'를 덧붙였습니다. 그러나 `flag_revised_standards`는 HEAD에서 `src/infrastructure/persistence/document_revisions.py:16`이 import하고 `:624`가 호출합니다. 호출 경로는 `scripts/workers/run_okf_ingest_worker.py`의 `drain_document_revisions` 호출 2곳(`test/harness/test_distribution_engine_gaps.py:79-93`이 호출처 집합과 호출 수 2를 단언)입니다.
  - `REMAINING_WORK_20260906.md:647`(근거)은 `test/harness/test_declared_surface_has_a_runtime_path.py:103-137`의 ④ 묶음과 '`_unwired_use_cases()` 출력 21건에 일곱이 모두 포함'이라고 적습니다. 센서의 현재 등재는 3건(`confirm_schedule`, `run_labor_eligibility`, `notify_deadline`, 같은 파일 `:49-89`)이고 ④ 묶음은 `notify_deadline` 1건입니다. 줄 번호와 건수가 모두 낡았습니다. impl-unwired-1, -2, -3의 근거 줄(`:631`, `:636`, `:641`)도 같은 센서의 옛 줄 번호(`:49-77`, `:78-95`, `:96-102`)를 인용합니다. 이 세 줄은 건수 '21'도 함께 적으므로 같은 개정 문장(현재 3건)으로 묶어 처리합니다.
  - 같은 오류가 두 곳에 더 있습니다(확인). 센서 주석 `test/harness/test_declared_surface_has_a_runtime_path.py:81-83`은 `flag_revised_standards`를 '개정→재승인 경로가 없다'며 제자리로 판정하는데, 실제로는 `document_revisions.py`가 그 경로입니다. `docs/plans/PLAN_64_agent_ready_remediation.md:322` 표 행도 같은 문장입니다.
- 분류: 마 유지. 목록 §7 '조치' 칸의 "`_UNWIRED_USE_CASES` 쪽은 이미 갱신됨"은 사전 항목(dict)만 맞고 주석은 갱신되지 않았습니다.
- 처리안(원문 보존, 줄 끝에 덧붙임):
  - `REMAINING_WORK_20260906.md:646` 끝의 괄호 뒤에 ` (2026-10-08 PLAN_70 Phase 3 개정: flag_revised_standards 는 document_revisions.py:624 가 부르며 drain_document_revisions 로 도달하므로 소비자 미정이 아니다. 이 항목에서 호출처가 없는 use case 는 notify_deadline 하나이고, D-03 처리에 따른다.)`를 붙입니다. 제목의 '7건'과 `:647`의 '21건'은 원문을 두고 같은 개정 문장에 '현재 3건, ④ 묶음 1건'을 적습니다.
  - 센서 주석 `test_declared_surface_has_a_runtime_path.py:81-83`의 세 줄을 `flag_revised_standards  - 제자리 판정을 철회한다. persistence/document_revisions.py 가 부르므로 미배선이 아니다(test_distribution_engine_gaps.py 가 호출처를 단언).`로 바꿉니다(시험 파일 변경, 주석만, 동작 변화 없음).
  - `PLAN_64_agent_ready_remediation.md:322` 행 끝에 ` (2026-10-08 개정: document_revisions.py:624 가 호출한다. 개정→재승인 경로가 있다.)`를 덧붙입니다.
  - Phase 3의 3.7(REFACTOR)이 RW 해당 항목 상태를 갱신하므로 `[impl-unwired-4]` 체크박스는 D-03(마감 통지) 결정 뒤에 닫습니다.
- 줄 끝 형식: `REMAINING_WORK_20260906.md` CRLF, `PLAN_64_agent_ready_remediation.md` CRLF(둘 다 `git ls-files --eol`의 `w/crlf`), 센서 `.py`는 `.gitattributes`의 `*.py text eol=lf`로 LF.
- 확인과 추정: 호출 경로와 센서 단언은 코드를 읽어 확인. `drain_document_revisions`가 운영에서 실제로 스케줄되는지(배포 Job 존재)는 확인하지 못했습니다. 센서는 worker 스크립트의 호출 수만 셉니다.

### D-26 낡은 QA 인벤토리 (docs/qa/endpoints.json, coverage-raw.json, axis-coverage.json)
- 현재 상태: 그대로입니다(확인). 세 파일은 2026-08-24 Phase 1 QA 측정 결과로 한 번 생성된 스냅샷이고 이후 갱신되지 않았습니다(`git log`: 마지막 커밋 `b3ac0f84` 하나). `docs/qa/endpoints.json` 머리에 `total_operations: 212`, `total_paths: 189`, `openapi_sha256: 90fafea9...`가 있는데, HEAD의 `web/lib/api/generated.ts`는 `OPENAPI_PATH_COUNT = 255`, 경로 255개/오퍼레이션 287개(`API_OPERATIONS` 항목을 파싱해 센 값), 해시 `57c89bbf...`입니다. 목록 작성 시점의 296/262에서 Phase 2 route 삭제로 더 줄었습니다.
  - Phase 2에서 지운 route가 세 파일에 그대로 남아 있습니다(확인): `/v1/pos/connections`, `/v1/pos/events`, `/v1/control/stores`가 `endpoints.json`과 `coverage-raw.json`에 각 1건 이상 있고, `/assign` 포함 항목 3건, `customer-segments` 2건, `dispatch-preview` 1건도 있습니다.
  - 이 파일을 읽는 코드는 없습니다(확인). `git grep`으로 `scripts`, `e2e`, `web`, `test`, `package.json`을 찾으면 `e2e/qa/api/01-idor.spec.ts:13`의 주석 하나뿐이며, 그 문장은 'Phase 1 측정: 변경 오퍼레이션 128건 중 36건'이라고 측정 시점을 이미 적습니다. 따라서 어떤 시험도 실패하지 않습니다.
  - 중요한 제약(확인): PLAN68 증거 묶음 `docs/release/plan68/evidence/binding-full-20261005/freeze.json:4012-4036` 등이 `docs/qa/axis-coverage.json`, `coverage-raw.json`, `endpoints.json`, `idor-shapes.json`, `inventory.md`, `matrix-backend.md`의 해시를 기록합니다. 그 해시를 현재 파일과 대조하는 시험이나 스크립트는 찾지 못했습니다(`git grep freeze.json`은 `test/harness/test_security_gate_scope.py:98` 주석 하나). 그러나 `docs/qa` 파일을 고치면 동결된 증거의 기록과 어긋납니다. Phase 2 `p2-manifest-routes.md:111-117`(C.4)도 같은 이유로 'route 제거와 같은 커밋에 넣지 말고 소유자 결정에 따라 별도 처리'를 권했습니다.
  - 이 파일들을 만든 생성 스크립트는 레포에 없습니다(확인: `endpoints.json` 머리가 출처로 `web/lib/api/generated.ts`를 적지만 `git grep`에 생성기가 나오지 않음). 재생성할 수 없습니다.
- 분류: 마 유지. 다만 '정정'이 아니라 '스냅샷 표시'로 처리하는 것이 안전합니다.
- 처리안: 선택지 셋 중 A를 권고합니다.
  - A(권고): 새 파일 `docs/qa/README.md`를 한 개 두어 '이 디렉터리는 2026-08-24 측정 스냅샷이다. 현재 route 목록의 정본은 web/lib/api/generated.ts이며, 스냅샷은 경로 189개/오퍼레이션 212개 시점이고 이후 route 삭제와 추가를 반영하지 않는다. 시험과 스크립트가 읽지 않는다'고 적습니다. 기존 6개 파일의 해시를 건드리지 않습니다. 신규 파일이라 CRLF/LF 선택이 자유이므로 이 레포 `docs/` 관례인 작업 트리 CRLF(`autocrlf=true`)에 맡깁니다.
  - B: 세 JSON에서 삭제된 route 항목을 지움. `freeze.json` 해시 기록과 어긋나고, 목록이 HEAD보다 66경로 낡은 상태는 그대로라 부분 정정이 됩니다. 비권고.
  - C: 생성기를 새로 쓰고 전체 재생성. 범위가 커서 Phase 3 밖입니다.
  - 어느 쪽이든 `e2e/qa/api/01-idor.spec.ts:13` 주석은 이미 측정 시점을 적으므로 고치지 않습니다.
- 줄 끝 형식: 세 JSON과 `matrix-backend.md`, `report-20260824.md` 모두 작업 트리 CRLF(`w/crlf`, 인덱스 LF). A안은 신규 파일이라 해당 없음.
- 확인과 추정: 수치와 해시, 삭제 route 잔존, 소비 코드 부재는 확인. 'freeze.json 해시를 대조하는 소비자가 없다'는 `git grep` 범위(scripts, test, e2e, web, .github, package.json) 안에서의 확인이며 레포 밖 도구는 확인하지 못했습니다.

### D-31 구 표면 정리 전제로 쓰인 롤백 표 (PLAN_60, PLAN_49)
- 현재 상태: Phase 2 GS 묶음이 이미 해소했습니다(확인).
  - `docs/plans/PLAN_60_production_transition.md:2004`(옛 `:2002`에서 줄이 밀림)의 P6 행 끝에 '(2026-10-07 PLAN_70 Phase 2 GS에서 구 [surface] 표면 16개 키를 제거했다. P6이 승격한 화면 여섯(labor, monitoring, forecast, franchise, social, location)은 남아 있으므로 이 절차는 그대로 성립한다)'가 덧붙어 있습니다. 같은 파일 `:1470`과 `:1576`에도 2026-10-07 각주가 있습니다.
  - `docs/plans/PLAN_49_mypaiso_frontend.md:1194`에 '2026-10-07 PLAN_70 개정' 문단이 있습니다(옛 `:1180`은 표가 아니라 서술이라 절 끝에 문단으로 추가). `:278` 표 행에도 삭제 사실이 괄호로 붙었습니다.
  - 기록: `docs/release/plan70/phase2-runs/p2-run-web-gs.md:104-107`(GS-6, 커밋 `1145c302`)과 같은 파일 '롤백 표 덧붙임 (4.6)' 절.
  - 전제가 실제로 성립하는지도 확인했습니다. `web/lib/surfaces.ts`에 키 8개가 남아 있고(`owner`, `hq`, `labor` 등, 파일의 `SURFACES` 항목), P6의 롤백 절차가 가리키는 '승격한 화면 여섯'은 그중 여섯입니다. 따라서 '내비 등록 제거로 되돌린다'는 절차는 지금도 성립합니다.
  - `AGENTS.md`의 `/agent-ops`·`/store-onboarding` 서술(`AGENTS.md:98`)은 GS 실행 기록 시점에는 낡아 있었으나(`p2-run-web-gs.md:112`), HEAD의 `AGENTS.md:98`에는 '2026-10-07 PLAN_70 Phase 2 에서 구 표면 16개 키와 함께 지웠다. 남은 [surface] 키는 8개'가 이미 들어 있습니다(확인).
- 분류: 변경. 마에서 '해소됨(Phase 2 GS-6)'으로 옮깁니다.
- 처리안: 추가 수정 없음. PLAN_70 3.0 표(`docs/plans/PLAN_70_autonomous_manager_agent.md:242`)에서 D-31을 '해소됨'으로 표시하고, 3.6 대상에서 뺍니다.
- 줄 끝 형식: `PLAN_60`, `PLAN_49` 모두 작업 트리 CRLF(수정하지 않으므로 참고용).
- 확인과 추정: 두 계획서의 덧붙임 문구와 키 8개는 확인. 새 셸에서 '내비 등록 제거' 롤백을 실제로 수행해 보지는 않았습니다(읽기 전용).

### D-32 낡은 주석 (subagent 권한)
- 현재 상태: 그대로입니다(확인).
  - `src/infrastructure/agents/subagent_authority.py:5-7`의 모듈 docstring이 '`build_analyst`/`build_searcher`는 아직 production에 배선되지 않았다 - 봉인은 배선 전에 해야 의미가 있다'고 적습니다(두 문장이 줄바꿈으로 갈려 있어 `grep`에는 한 줄로 안 잡힘).
  - 실제로는 `src/infrastructure/composition/runtime.py:2689`의 `build_agent_subagents`가 `build_analyst`(`:2710`)와 `build_searcher`(`:2720`)를 부르고, 같은 파일 `:2592`에서 `subagents_for=build_agent_subagents`로 조립에 꽂힙니다. 두 함수는 만들 때 `seal_subagent`를 부릅니다(`src/infrastructure/agents/subagents/analyst.py:92`, `searcher.py:68`). `test/harness/test_donor_reachability.py:72-74`도 'subagent_authority는 Phase 6.1에서 도달했다'고 적습니다.
  - `docs/plans/PLAN_45_donor_transplant.md:975`의 표 행 '`build_searcher`·`build_analyst` | ❌ 호출처 0 | subagent 미도달'도 낡았습니다. 이 표는 '배선 실측 지도 (2026-08-15)'라는 날짜 제목 아래 있어 당시 기록으로는 정확합니다.
- 분류: 마 유지(주석 정정).
- 처리안:
  - `subagent_authority.py:5-7`을 다음으로 바꿉니다(주석만 변경, 동작 변화 없음): `` `build_analyst`/`build_searcher`는 PLAN_46 Phase 6.1에서 production에 배선됐다(composition/runtime.py 의 `build_agent_subagents`). 봉인은 두 함수가 `seal_subagent`를 불러 만들 때 적용된다. 그 전에는 봉인이 배선보다 먼저여야 의미가 있다는 이유로 이 모듈을 먼저 만들었다. ``
  - `PLAN_45_donor_transplant.md:975` 표 아래(`:979` '→ 좋은 소식' 줄 앞)에 `> **2026-10-08 PLAN_70 Phase 3 개정.** 위 표의 build_searcher·build_analyst 행은 2026-08-15 시점 기록이다. PLAN_46 Phase 6.1 이후 composition/runtime.py:2689 build_agent_subagents 가 둘을 조립한다.`를 덧붙입니다.
  - 시험 파일 변경 없음. 이 docstring을 읽는 시험은 없습니다(`subagent_authority` 인용은 `test_donor_reachability.py:72`, `test_execute_tool_name_is_one_name.py:112,117`, `test_donor_tool_registry.py:3,30`이고 모두 문구가 아니라 심볼을 씁니다).
- 줄 끝 형식: `subagent_authority.py` LF(`.gitattributes`의 `*.py text eol=lf`), `PLAN_45` CRLF(`w/crlf`).
- 확인과 추정: 조립 경로와 `seal_subagent` 호출은 코드를 읽어 확인. `/tick` 등 운영 경로에서 `build_agent_subagents`가 실제로 실행되는지(`use_tavily` 키 유무에 따라 searcher는 조건부)는 시험을 실행하지 않아 확인하지 못했습니다. analyst는 조건 없이 만들어집니다(`runtime.py:2710`).

### D-34 센서 등재 사유가 낡았을 수 있음 (InquiryPort)
- 현재 상태: Phase 2에서 해소되었습니다(확인).
  - `InquiryPort`, `InquiryThread`, `InquiryResult`는 `src`, `test`, `web`에 정의와 사용이 없습니다(`git grep -w`). 남은 같은 이름은 `web/lib/support-inquiry.ts:94`의 웹 타입 `InquiryThread`뿐이며 이것은 별개의 웹 타입입니다.
  - 센서 `test/harness/test_declared_surface_has_a_runtime_path.py`의 `_PORTS_WITHOUT_AN_ADAPTER`(`:232-249`)에는 `LaborerOutsourcingPort`와 `PolicyProviderPort` 두 건만 있고, 낡았던 사유('문의 라인의 웹 화면이 아직 없다')는 사라졌습니다. 같은 파일 docstring `:271-274`가 '2026-10-07 PLAN_70 Phase 2 에서 InquiryPort 도 빠졌다. 구현과 소비자가 모두 0이었고, 실제 문의 기능은 domain/services/support_inquiry.py, api/internal_operations.py, web/components/SupportInquiry.tsx 가 다른 설계로 수행하므로 포트를 지웠다'고 적습니다.
  - 근거 기록: `docs/release/plan70/phase2-manifests/p2-manifest-a1.md:364`, `p2-manifest-dg.md:345`(U-12).
- 분류: 변경. 마에서 '해소됨(Phase 2 C12)'으로 옮깁니다.
- 처리안: 추가 수정 없음. 문서 쪽도 이미 정리되었습니다. `docs/plans/PLAN_37_phase1_feedback_amendments.md:25`와 `:49`는 `InquiryPort`를 언급하는데 둘 다 '(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원)'이 붙어 있습니다(확인, 작업 트리 CRLF). PLAN_70 3.0 표(`docs/plans/PLAN_70_autonomous_manager_agent.md:242`)에서 D-34를 '해소됨'으로 표시하고 3.6 대상에서 뺍니다.
- 줄 끝 형식: 수정 대상 없음. 참고로 센서 `.py`는 LF, `PLAN_37`은 CRLF.
- 확인과 추정: 포트 삭제, 센서 사유 갱신, PLAN_37 주석은 모두 읽어서 확인했습니다. `SupportInquiry.tsx`가 문의 기능을 실제로 수행하는지(화면 동작)는 시험을 실행하지 않아 확인하지 못했고, Phase 2 기록(`p2-manifest-dg.md:345`)의 판단을 따랐습니다.

### D-35 계획서의 표시가 실제 배선과 어긋남 (vision 외)
- 현재 상태: 그대로입니다(확인). Phase 2가 사진 판정 사슬을 '보류(규칙 7, D-23·D-35)'로 남겼기 때문입니다(`docs/release/plan70/phase2-manifests/p2-manifest-dg.md:347,439`, `p2-manifest-a1.md:61,331`).
  - `docs/plans/PLAN_32A_ingest_quality_agnostic.md:144`가 '`build_okf_openai_vision`→`build_rag_anything(vision_model_func=…)` 배선'을 실배선으로 적습니다. HEAD에서 운영 인입은 `src/infrastructure/composition/runtime.py:3989`가 `parts.build_okf_ingest_vision(...)`을 `vision_model_func`로 넘깁니다. `build_okf_openai_vision`(`src/infrastructure/composition/parts.py:1752`)은 `build_okf_ingest_vision`(`:1666`)을 감싸는 래퍼(`:1826`)이고, `src`와 `scripts`에 호출처가 없으며 `composition/__init__.py:78,291` 재수출과 시험(`test/unit/okf/test_vision_provider.py:82`, `test/unit/model/test_run_budget_allows_many_calls.py:167,175`)만 씁니다.
  - `docs/plans/PLAN_61_workflow_engine.md` 9.4(`:1786` 부근)와 9.4a(`:1801`)가 `[x]` 완료인데, `build_vision_gateway`(`parts.py:3079`)의 `src` 호출처는 0건입니다(재수출 `composition/__init__.py:101,323`과 시험 `test/unit/model/test_vision_gateway_build.py`만). `VisionDriver`(`src/infrastructure/drivers/vision.py:41`)도 `src`에서 생성하는 곳이 없습니다(docstring 언급뿐). 같은 문서 사진 판정 절의 표(`:2356`)는 'VisionDriver production 조립 | 0건'이라 적는데, 이 문장은 2026-08-31 기록이면서 HEAD에서도 여전히 참입니다. 즉 `[x]`가 '함수가 구현되고 시험이 있다'는 뜻이고 '운영에서 조립된다'는 뜻이 아닙니다.
  - 9.4a가 말하는 센서 파일 `test/harness/test_vision_driver_carries_no_image.py`는 HEAD에 없고(커밋 `cdd6f516`에서 삭제) `test/unit/drivers/test_vision_driver_carries_the_image.py`가 대체했습니다(그 파일 docstring `:3` '이 파일은 … 를 대체한다'). 9.4a 본문 `:1808`은 옛 이름을 그대로 적습니다.
- 분류: 마 유지이나 문구 확정은 D-23('바', 사진 판정 경로를 배선할지 지울지) 결정 뒤에 합니다. 사실만 적는 개정 문단은 지금 넣어도 됩니다(어느 결정에도 참인 사실이므로).
- 처리안(원문 보존, 사실만 덧붙임):
  - `PLAN_32A:144` 줄 끝에 ` (2026-10-08 PLAN_70 Phase 3 개정: 운영 인입은 build_okf_ingest_vision 을 부른다(composition/runtime.py:3989). build_okf_openai_vision(parts.py:1752)은 src 호출처가 없고 시험만 쓴다.)`
  - `PLAN_61` 9.4a 블록(`:1801-1810`) 끝에 `> **2026-10-08 PLAN_70 Phase 3 개정.** 9.4, 9.4a 의 [x] 는 build_vision_gateway 와 VisionDriver 의 사진 전송 구현과 시험을 뜻한다. 운영 조립은 없다(build_vision_gateway 의 src 호출 0건, VisionDriver 생성 0건). 9.4a 가 언급한 test_vision_driver_carries_no_image.py 는 test/unit/drivers/test_vision_driver_carries_the_image.py 로 대체되었다. 조립 여부는 D-23 결정에 따른다.`를 넣습니다.
  - D-23이 '배선'으로 결정되면 위 문단을 '배선 완료'로 바꾸고, '삭제'로 결정되면 `[x]`를 `[ ]`로 되돌리고 '(PLAN_70 Phase N에서 제거)'를 붙입니다.
- 줄 끝 형식: `PLAN_32A` LF(`w/lf`), `PLAN_61` CRLF(`w/crlf`).
- 확인과 추정: 호출처 0건과 래퍼 구조는 `git grep -w`와 코드 읽기로 확인. 목록의 `parts.py:1843,1757,3313`은 Phase 2로 줄이 바뀌어 위 번호로 대체했습니다. `PLAN_61:2350`의 옛 번호는 `:2356`(표 행)으로 이동했습니다.

### D-36 낡은 표시('준비 중' 목록)
- 현재 상태: 그대로입니다(확인). 화면이 사용자에게 거짓을 말합니다.
  - `web/lib/staff-nav.ts:92-99`의 `staffPending`은 항목이 하나뿐인 배열이고 '공석 지원 · 철회 - 지원·철회 기능은 준비 중입니다. 지금은 점주나 매장 관리자에게 알려 주세요.'를 담습니다. `web/app/work/more/page.tsx:51-66`이 이것을 `PendingWiring`(점선 상자)과 '준비 중' 배지로 그립니다.
  - 기능은 이미 있습니다(확인): BFF `web/app/api/vacancies/[[...operation]]/route.ts:29-33`(GET `/{id}/me`), `:59-69`(POST `responses`, `withdrawals`, `objections`가 각각 `/v1/vacancies/{id}/…/me`로 프록시), 화면 `web/components/StaffAvailabilityReply.tsx`(`operation: 'responses' | 'withdrawals' | 'objections'`), 페이지 `web/app/work/vacancies/[vacancyId]/page.tsx`, 근무표에서의 진입 링크 `web/components/StaffSchedule.tsx:113`(`/work/vacancies/${id}`). 시험은 `web/app/api/vacancies/[[...operation]]/route.test.ts`, `web/app/work/vacancies/[vacancyId]/page.test.tsx`, `web/components/StaffAvailabilityReply.test.tsx`, `StaffAvailabilityReply.partial.test.tsx`가 있습니다.
  - 같은 낡은 서술이 주변에도 있습니다(확인): `staff-nav.ts:36-41`(`staffMoreLinks` 머리 주석: 근무표 백엔드가 '아예 없으므로' 링크가 아니라 `staffPending`으로 그린다), `:70-75`(근무표 항목 주석: '지원 버튼은 아직 없다'), `web/app/work/more/page.tsx:9-15`, `:30-32`, `:41-50`의 주석, `docs/specs/SPEC_화면_배선.md:187-189`('지원·철회 버튼은 달지 않았다 … staffPending 에 사유로 남겼고'), `:660`('근무표는 링크가 아니라 staffPending 사유로 그린다'), `docs/operations/REMAINING_WORK_20260906.md:571-575`([web-wire-8]).
- 분류: 마 유지(웹 표시 정정). 단 부속 결정 1건(Q-MA-1)이 있어 그 답 전에는 착수하지 않습니다.
- 고칠 컴포넌트와 함께 고쳐야 할 시험(웹 코드 변경):
  - `web/lib/staff-nav.ts`(LF): `StaffPendingItem` 타입과 `staffPending`(`:80-99`)을 삭제하고, 위 주석 두 곳(`:36-41`, `:70-75`)을 현재 상태로 고칩니다. 근무표 항목 설명 '이번 주 내 근무와 관련 공석'은 지원·철회를 포함하도록 '이번 주 내 근무와 관련 공석 지원·철회'로 넓힐 수 있으나, 문구 제약을 거는 시험이 있는지는 확인하지 못했으므로 선택 사항으로 둡니다.
  - `web/app/work/more/page.tsx`(CRLF): `PendingWiring`/`staffPending` import(`:4`, `:7`)와 JSX 블록(`:41-66`)을 삭제하고 주석(`:9-15`, `:30-32`의 '아래 아직 준비 중 절이 h2')을 고칩니다. 이 화면에 남는 것은 `staffMoreLinks` 목록뿐입니다.
  - vitest `web/lib/staff-nav.test.ts`(LF) `:84-95`('아직 못 만든 것은 링크가 아니라 사유로 그린다')와 `:97-104`('staffPending 의 항목은 링크로도 존재하지 않는다')를 삭제합니다. 두 시험 모두 `staffPending`에 '공석'이 있다는 낡은 상태를 고정하고 있었고(`:93`), 그래서 공백이 채워졌는데도 초록이었습니다. 주석(`:82-92`)은 '채워질 때 갱신을 강제하는 것이 이 패턴의 목적'이라 적지만, 시험이 공백 자체(공석 경로가 없음)가 아니라 목록의 존재를 단언했기 때문에 강제가 일어나지 않았습니다. 대체 시험이 필요하면 '`/work/more` 페이지 소스에 `PendingWiring`이 없다'가 아니라 '근무표 화면이 `/work/vacancies/` 링크를 낸다'를 `web/components/StaffSchedule.acknowledgement.test.tsx` 쪽에서 이미 다루는지 확인한 뒤 중복이면 추가하지 않습니다.
  - vitest `web/lib/design-tokens.test.ts`(CRLF) `:683-699`('그 표시를 실제로 다는 곳이 있다')은 `jsxUsersOf('PendingWiring')`이 비어 있지 않아야 통과합니다. `PendingWiring`의 JSX 사용처는 `web/app/work/more/page.tsx`가 유일하므로(`git grep`) 위 삭제 즉시 빨개집니다. `:701-705`(대조)와 `:707-736`(NoStoreYet 대조)도 같은 컴포넌트 파일을 읽습니다. 처리는 Q-MA-1에 따릅니다.
  - e2e `e2e/tests/staff-attendance.spec.ts`(LF) `:98-116`('아직 없는 기능을 숨기지 않고 사유를 말한다 [F3a]')은 `:113-115`에서 heading '아직 준비 중', heading '공석 지원 · 철회', 텍스트 '지원·철회 기능은 준비 중입니다'가 보인다고 단언합니다. 삭제 후 이 단언은 실패합니다. 테스트 제목과 주석을 '근무표는 링크로 승격됐고 준비 중 목록이 없다'로 바꾸고 `:113-115`를 `await expect(page.getByRole('heading', { name: '아직 준비 중' })).toHaveCount(0)`으로 바꿉니다. `:110`의 `근무표` 링크 단언은 그대로 둡니다. 시드 `staff-clock-idle`에는 공석이 없어 e2e에서 응답 흐름을 직접 열 수는 없으므로, 응답 흐름은 위 vitest 4개가 맡습니다(추정: e2e 시드에 공석을 더하려면 `e2e` 시드 코드 변경이 필요).
  - 문서(CRLF): `docs/specs/SPEC_화면_배선.md:189` 아래에 `> **2026-10-08 PLAN_70 개정.** 지원·철회는 이후 /work/vacancies/[vacancyId] 화면과 BFF 의 /api/vacancies/{id}/(me|responses|withdrawals|objections) 로 열렸다. staffPending 은 삭제했다.`를 넣고, `:660`에도 같은 취지의 한 줄을 덧붙입니다. `docs/operations/REMAINING_WORK_20260906.md:575` 아래에 '처리(2026-10-08 PLAN_70 Phase 3): 4종이 BFF 에 배선되어 있고 /work/vacancies/[vacancyId] 화면이 있다. 체크박스는 PLAN_70 소유자가 확인한 뒤 바꾼다'를 한 줄 넣습니다(`[web-wire-7]`과 같은 방식).
- 부속 결정 Q-MA-1 - '준비 중' 절이 비면 점선 컴포넌트 `PendingWiring`을 어떻게 하는가:
  - A(권고): `web/components/PendingWiring.tsx`, `web/app/globals.css:1079-1087`의 `.pending-wiring[data-pending='true']` 규칙, `design-tokens.test.ts`의 점선 시험 3개(`:677-681`, `:683-699`, `:701-705`)와 `:707-736`의 `PendingWiring` 쪽 단언을 함께 지웁니다. 사용처 0건이 되는 컴포넌트와 규칙은 이 계획의 제거 기준(Phase 2 등급 1)과 같고, 필요하면 git 이력에서 복원합니다. `NoStoreYet`의 실선 시험(`.pending-wiring` 기본 규칙)은 유지합니다.
  - B: 컴포넌트와 CSS를 남기고 `design-tokens.test.ts:695-698`의 '사용처가 비어 있지 않다' 단언만 완화합니다. 센서를 약화하는 선택이라 비권고입니다.
  - C: `staffPending`을 비우지 않고 실제로 아직 없는 직원 기능을 채웁니다. 어떤 기능이 정말 없는지는 제품 판단입니다(AGENTS.md는 푸시·오프라인 큐를 포기했다고 적으므로 그것들을 '준비 중'으로 적으면 약속이 됩니다).
- 줄 끝 형식(작업 트리): `staff-nav.ts` LF, `staff-nav.test.ts` LF, `staff-attendance.spec.ts` LF, `more/page.tsx` CRLF, `design-tokens.test.ts` CRLF, `PendingWiring.tsx` CRLF, `globals.css` CRLF, `SPEC_화면_배선.md` CRLF, `REMAINING_WORK_20260906.md` CRLF.
- 확인과 추정: 기능 존재와 단언 위치는 코드를 읽어 확인. 위 시험이 현재 통과하는지, 삭제 뒤 정확히 어떤 시험이 빨개지는지는 시험을 실행하지 않아 추정입니다(`git grep`으로 찾은 사용처 기준). `jsxUsersOf`의 구현(`design-tokens.test.ts:137`)은 읽지 않았으므로 '사용처 1곳' 판단은 `git grep -n PendingWiring` 결과에 의존합니다.

### D-41 센서 docstring 과 등재 사전의 항목 수가 다름
- 현재 상태: 원래 불일치(21 대 19)는 Phase 2 삭제로 모양이 바뀌었고, 숫자 산문이 낡은 상태는 그대로입니다(확인).
  - `test/harness/test_declared_surface_has_a_runtime_path.py`의 `_UNWIRED_USE_CASES`(`:49-89`)는 3건(`confirm_schedule`, `run_labor_eligibility`, `notify_deadline`), `_PORTS_WITHOUT_AN_ADAPTER`(`:232-249`)는 2건(`LaborerOutsourcingPort`, `PolicyProviderPort`)입니다. 사전 뒤 docstring(`:90-105`)은 이미 묶음별 건수를 ①1 ②0 ③1 ④1로 갱신했습니다.
  - 아직 낡은 숫자 산문(확인, 줄 번호는 HEAD 기준): `:18` '지금 값을 고정하고 22번째·6번째를 막는다'(지금은 4번째·3번째), `:373-376`(시험 `test_every_unwired_use_case_says_why_it_is_not_wired` docstring)의 '21개의 이름만 … 갈아 끼우는 것(8), 기능 신설(5), 노무사 서명 대기(1), 소비자 미정(7)'(날짜 없는 실측 건수), `:401`(시험 `test_every_reason_cites_something_that_exists` docstring)의 '④묶음(소비자 미정 9건)'(같은 파일 안에서 7, 1과도 어긋남). `:9`, `:13`, `:21`, `:95`, `:210`의 '21개'는 '실측 2026-09-04'로 날짜가 붙은 과거 측정값이라 틀린 것이 아닙니다.
  - 목록이 인용한 `:9,13,54-139`는 Phase 2로 줄이 이동해 더는 맞지 않습니다.
- 센서가 정확한 수를 단언하도록 바꿀 수 있는가: 두 가지로 나눠 답합니다.
  - 이미 사전과 실제 스캔의 집합 동일성은 정확히 단언됩니다(확인). `test_no_new_use_case_is_left_without_a_caller`(`:182`)가 '실제 미배선 - 등재 = 공집합', `test_the_unwired_list_does_not_outlive_the_problem`(`:198`)가 '등재 - 실제 미배선 = 공집합'을 요구하므로 `len(등재) == len(실제)`는 이미 보장됩니다. 포트도 같은 구조입니다(`:340`, `:355`). 따라서 `assert len(...) == 3` 같은 단언을 더해도 새 보증이 생기지 않습니다.
  - 새로 보증되지 않는 것은 '이 집합은 늘 수 없고 줄기만 한다'(사전 뒤 docstring)와 '3번째가 생기면 실패한다'(`:253`)라는 문장입니다. 사전에 이름을 더하면 두 시험이 모두 통과합니다. 실제로 2026-10-07 B5가 `PolicyProviderPort`를 이 사전에 더했습니다. 즉 이 두 문장은 산문일 뿐 단언이 아닙니다(메모리 '산문 규칙은 가드가 아니다'에 해당).
  - 단언으로 만들려면 상한 상수 `_USE_CASE_REGISTER_CEILING = 3`, `_PORT_REGISTER_CEILING = 2`를 두고 `assert len(_UNWIRED_USE_CASES) <= _USE_CASE_REGISTER_CEILING`, `assert len(_PORTS_WITHOUT_AN_ADAPTER) <= _PORT_REGISTER_CEILING`을 새 시험 하나로 추가합니다. 상한 초과 시 메시지는 '사전에 더하지 말고 상한 상수를 올리는 이유를 PLAN_70 Notes에 남겨라'로 합니다. 이 시험은 `security` 표시를 붙이지 않습니다(붙이면 `test/harness/test_security_gate_scope.py`의 기준선 228파일/956함수가 바뀝니다).
  - 다만 권고하지 않는 이유가 하나 있습니다. `test/harness/test_security_gate_scope.py:88-110` 주석이 '더할 때마다 빨개지면 사람들이 숫자만 고쳐 넘기는 손짓을 익힌다'고 등식 단언을 일부러 피했습니다. 상한 상수는 같은 부담을 만듭니다. 등재가 드물고(Phase 2 전체에서 1건) 사유를 사람이 읽는 사전이라 이 부담은 작지만, 필요성은 낮습니다.
- 분류: 마 유지(시험 파일의 docstring 정정). 상한 단언 추가는 선택이며, 하면 '가' 성격의 시험 보강이 되므로 3.3과 묶어 판단합니다.
- 처리안(권고 A, 동작 변화 없음):
  - `:18`을 '지금 값을 고정하고 4번째(use case)와 3번째(포트)를 막는다.'로 바꿉니다.
  - `:373-376`의 건수 앞에 '2026-09-04 실측 당시'를 붙이고 현재 건수는 '현재는 ①1 ②0 ③1 ④1'로 적습니다. `:401`의 '9건'을 '1건'으로 바꿉니다.
  - 사전 뒤 docstring의 '이 집합은 늘 수 없고 줄기만 한다'와 `:253`의 '3번째가 생기면 실패한다'는 '늘리려면 이 사전을 직접 고쳐야 하므로 diff에 드러난다. 시험은 늘어남 자체는 막지 않는다'로 정직하게 고칩니다. 단언을 더하는 B안을 택하면 이 문장은 그대로 둡니다.
  - 권고 B(선택): 위 상한 시험 1개 추가.
- 줄 끝 형식: LF(`.gitattributes`의 `*.py text eol=lf`, `git ls-files --eol` `w/lf`).
- 확인과 추정: 사전 크기, 집합 동일성 시험, 낡은 문장의 위치는 코드를 읽어 확인. 시험을 실행해 통과를 확인하지는 않았습니다. 상한 시험 추가가 기준선 센서에 영향을 주지 않는다는 판단은 `security` 표시가 없다는 사실(`pytestmark` 0건)에서 낸 추정입니다.

### D-48 scripts/README.md 색인이 실제와 다름
- 현재 상태: 그대로이고, 목록이 센 것보다 어긋남이 더 큽니다(확인, `git ls-files scripts` 대조).
  - `scripts/README.md:3`이 '용도별 7개 폴더'라고 적지만 실제는 `checks`, `db`, `dev`, `e2e`, `ops`, `seed`, `tools`, `workers` 8개이고 `ops/`는 절 자체가 없습니다(9개 파일: `emit_github_variables.py`, `import_manual_sales_csv.py`, `manage_cost_evidence.py`, `propose_fix.py`, `provision_db_credentials.py`, `put_secrets.py`, `reconcile_model_budget.py`, `remediation_gate.py`, `seed_structural_config.py`). 목록은 10개라 적었으나 HEAD에서 센 값은 9개입니다(차이의 원인은 확인하지 못했습니다).
  - 절 제목의 건수와 실제 파일 수: workers '(8)' 대 10, db '(4)' 대 6, seed '(7+1)' 대 7+2, e2e '(4)' 대 11, checks '(3)' 대 5. dev '(3)'과 tools '(4)'만 맞습니다.
  - README에 없는 파일(확인, 모두 HEAD에 있음): workers `run_recurring_billing.py`, `run_sandbox_task.py` / db `migrate_kp.py`, `migrate_supabase_to_cloudsql.py` / checks `smoke_langfuse_delivery.py`, `smoke_worker_route.py` / seed `_qa_operation_screens.py` / e2e `hq02_distribution_probe.py`, `hq03_execution_probe.py`, `hq04_staff_b_probe.py`, `hq_authoring_probe.py`, `hq_revision_probe.py`, `manager_test_profile.py`, `process_document_revision_fixture.py` / ops 9개 전부. 목록이 말한 hq probe 6개는 HEAD에서 5개입니다(`process_document_revision_fixture.py`는 probe가 아니라 fixture).
  - README에 적힌 파일은 모두 실재합니다(삭제된 파일을 가리키는 행은 없음). 이 README를 파일 목록과 대조하는 시험도 없습니다(`test/harness/test_scripts_are_runnable.py`는 `src` import preamble만 봄).
- 분류: 마 유지(문서 정정).
- 처리안(`scripts/README.md`, LF):
  - `:3` '7개 폴더'를 '8개 폴더'로 바꿉니다. 절 제목의 건수는 고치기보다 지우는 것을 권합니다(건수는 다시 어긋납니다). 지우지 않을 때는 workers (10), db (6), seed (7+2), e2e (11), checks (5)로 바꿉니다.
  - 추가할 행(하는 일은 각 파일 docstring, 소비자는 `.github`, `deploy`, `infra`, `package.json`, `test`, `e2e`를 `git grep -F 파일명`으로 센 결과):
    - workers: `run_recurring_billing.py` | BIL-03 정기 청구 Job 진입점 | ⚠️ 이미지에는 실리나 실행 Job 없음(D-50). `run_sandbox_task.py` | 샌드박스 러너, Cloud Run Job 안에서 신뢰할 수 없는 명령을 실행(PLAN_65 Phase 4) | 배포 이미지 · CI(`backend-deploy.yml`, `infra/terraform/modules/runtime/main.tf`).
    - db: `migrate_kp.py` | 지식 플레인(kp) 마이그레이션 러너 | Terraform data 모듈(`infra/terraform/modules/data/main.tf`). `migrate_supabase_to_cloudsql.py` | Supabase 데이터를 Cloud SQL로 이전(PLAN_62 Phase 7) | 사람(레포 안 호출처 0건, 문서 3곳이 언급).
    - checks: `smoke_langfuse_delivery.py` | self-host Langfuse 합성 trace 점검(PLAN_66 OBS-03/04) | 레포 안 코드 호출처 0건, 문서 언급만. `smoke_worker_route.py` | Cloud Run 내부 Job에서 tick worker readiness·route 확인 | 배포 이미지 · CI(`backend-deploy.yml`).
    - seed: `_qa_operation_screens.py` | 진입점 아님. 현재 제품 API로 QA 운영 화면을 만든다 | `seed_qa_screens.py`가 import(`:41`), `test/unit/test_qa_operation_screens_seed.py`.
    - e2e: hq 프로브 5개(`hq02_distribution_probe.py`, `hq03_execution_probe.py`, `hq04_staff_b_probe.py`, `hq_authoring_probe.py`, `hq_revision_probe.py`) | HQ 브라우저 검증 보조 | `e2e/hq/*.spec.ts`와 `e2e/hq/*-helper.ts`. `manager_test_profile.py` | 격리 매니저 E2E 프로파일의 접속과 가드 | `e2e/manager/fixtures/*.py`, `test/unit/test_manager_demo_guard.py`. `process_document_revision_fixture.py` | 문서 개정 브라우저 시험의 로컬 공급자 대역 | `e2e/hq/hq-document-revision.spec.ts`, `e2e/SSOT.md`.
    - ops 절 신설(9개): `emit_github_variables.py`(Terraform 출력에서 GitHub 변수 파생, 소비자 `infra/terraform/envs/prod/outputs.tf`와 시험 3), `import_manual_sales_csv.py`(수동 매출 CSV 재생, `docs`·`scripts` 밖 언급 2곳), `manage_cost_evidence.py`와 `reconcile_model_budget.py`(⚠️ 이미지에 실리나 실행 Job 없음, D-50), `propose_fix.py`와 `remediation_gate.py`(`.github/workflows/ops-remediation.yml`), `provision_db_credentials.py`(`infra/terraform/modules/data`), `put_secrets.py`와 `seed_structural_config.py`(사람, 코드 호출처 0건).
  - 재발 방지(선택): `test/harness/`에 시험 하나를 추가해 `scripts/*/*` 파일의 basename이 모두 `scripts/README.md`에 나오는지 단언합니다(`.py`와 `.mjs`, `__pycache__` 제외, `Path.rglob` 사용으로 추적 전 파일도 봄). 양성 대조로 알려진 파일 3개가 README에 있는지 확인합니다. 새 스크립트가 README 없이 들어오면 빨개집니다. 건수는 단언하지 않습니다.
- 줄 끝 형식: `scripts/README.md` LF(`git ls-files --eol` `w/lf`).
- 확인과 추정: 파일 목록, 건수, 누락은 `git ls-files`와 README 대조로 확인. '하는 일'은 각 파일 docstring 첫 줄이고, 소비자 열은 `git grep -F 파일명`의 파일 수입니다. 파일명만으로 찾으므로 파일명을 쓰지 않는 호출(모듈 import 등)은 놓칠 수 있습니다(예: `manager_test_profile`은 `import` 구문으로 찾았음).

### D-50 이미지에는 실렸으나 실행 Job 이 없는 스크립트
- 현재 상태: 그대로입니다(확인).
  - `deploy/api/Dockerfile:24-26`이 `scripts/workers/run_recurring_billing.py`, `scripts/ops/manage_cost_evidence.py`, `scripts/ops/reconcile_model_budget.py`를 `COPY`합니다. `infra`, `.github`, `deploy`, `package.json`을 `git grep -i`로 찾으면 이 세 이름은 Dockerfile 세 줄 외에 나오지 않습니다(Job, Scheduler, 워크플로 호출 0건).
  - 세 파일의 성격이 다릅니다(확인). `manage_cost_evidence.py`와 `reconcile_model_budget.py`는 문서가 사람이 실행하는 CLI로 적습니다(`docs/operations/BILLING_RECONCILIATION.md:27-28,48`, `docs/release/plan66/cost-evidence-operations.md:3,26-44`). 즉 Job이 없는 것이 설계에 맞습니다. 반면 `run_recurring_billing.py`는 `docs/release/plan66/recurring-billing-worker.md:21`이 '동일 배포 bundle을 가진 별도 Cloud Run Job을 주기적으로 실행해야 한다. CLI의 존재 자체는 Scheduler 배포 증거가 아니다'라고 적습니다. 그 Job은 레포에 없고, 기본값 `BILLING_COLLECTION_ENABLED=0`이라 청구가 나가지 않는 상태로 안전합니다.
  - 이 세 파일을 건드리는 시험이 있습니다: `test/unit/deploy/test_recurring_worker_packaging.py:9,14`(이미지 패키징 확인), `test/unit/test_recurring_billing_job.py`, `test/integration/test_billing_worker_pg.py`.
- 분류: 마 유지(문서 정정). 단 `run_recurring_billing.py`의 Scheduler Job 부재는 PLAN_66 상업화 범위에 달린 사항이라 Phase 3에서 결정하지 않고 '후속 확인'으로 기록합니다.
- 처리안:
  - README 행(D-48의 처리안에 포함): `manage_cost_evidence.py`, `reconcile_model_budget.py`는 소비자 칸에 '사람이 직접 실행하는 운영 CLI(이미지에 실림, Job 없음)'로, `run_recurring_billing.py`는 '⚠️ 이미지에 실림, 실행 Job 없음(Scheduler 배포 전, `docs/release/plan66/recurring-billing-worker.md`)'로 적습니다.
  - 🔴 `deploy/api/Dockerfile`의 주석이나 `COPY` 줄을 고치지 않습니다. `src/infrastructure/runtime/executable_digest.py:24`가 이 Dockerfile을 실행 digest 입력으로 해시하므로 주석 한 줄도 digest를 바꿉니다(메모리 'executable_digest 핀이 로컬을 깨뜨린다'). 설명은 README와 `docs/` 쪽에만 둡니다. `Dockerfile`의 작업 트리 줄 끝은 혼합(`w/mixed`)이라 편집 도구가 줄 끝을 건드릴 위험도 있습니다.
  - 후속 확인(사용자 질문 Q-MA-2): '정기 청구 Scheduler Job을 만들 계획이 있습니까?' 선택지 (a) 상업화 범위를 유지하고 Job 설계를 PLAN_66 후속으로 둔다(현 상태 유지, README에 표시만). (b) 범위를 줄여 `run_recurring_billing.py`와 관련 시험 3개, `Dockerfile:24`를 지운다(digest가 바뀌므로 digest 핀 갱신이 따른다). 이 질문은 D-50의 문서 정정을 막지 않습니다.
- 줄 끝 형식: `scripts/README.md` LF, `deploy/api/Dockerfile` 혼합(`w/mixed`, 수정하지 않음), `docs/release/plan66/recurring-billing-worker.md` LF(`.gitattributes`의 `docs/release/** text eol=lf`).
- 확인과 추정: Job 부재와 문서의 기대는 확인. `BILLING_COLLECTION_ENABLED` 기본값이 운영 배포에서 0으로 유지되는지는 배포 설정을 읽지 않아 추정입니다(`recurring-billing-worker.md`의 표 기준).

### P2-1 e2e/specs/mon-02-margin.md 4행 (지운 test/e2e/test_mon02.py 인용)
- 현재 상태: 확인했고, 불일치가 4행 한 곳보다 많습니다.
  - `e2e/specs/mon-02-margin.md:4`가 '백엔드 전체 루프는 `test/e2e/test_mon02.py`'를 인용하는데 이 파일은 Phase 2 C2 커밋 `b714b35a`('MON-02 마진 use case 묶음과 POS 매출 수집 포트를 지운다')가 지웠습니다. `test/e2e/`에는 `test_mon03_loop.py` 등만 남아 있습니다. 같은 4행의 `test/unit/mon/test_margin_calc.py`는 실재합니다.
  - 같은 종류의 인용 오류가 한 곳 더 있습니다(확인, 스크립트로 `e2e/specs/*.md`의 `test/`, `src/`, `web/`, `e2e/`, `scripts/` 경로 인용을 존재 검사): `e2e/specs/exe-01-manual-check.md:5`가 지운 `test/e2e/test_exe01_loop.py`를 인용합니다(Phase 2 C4 커밋 `a862d48d`가 삭제). 다른 spec 파일과 `e2e/SSOT.md`의 경로 인용은 모두 실재합니다.
  - `mon-02-margin.md`의 계획 스텁 내용도 낡았습니다(확인). `:12`의 `seedTo('mon02:recipe-seeded')`는 레포 어디에도 정의가 없고, `:18`, `:22`의 '파킹통장 적립액 리포트(L1, 면책)'와 `ParkingReserve` 참조는 C2, C8a가 `suggest_parking_reserve`와 `ParkingReserve`를 지우면서 사라졌습니다(`web`에서 '파킹' 문자열 0건). `/store/margin` 화면은 `web/app/store/margin/page.tsx`가 `MarginMenuBoard`, `MarginEntryForm` 등으로 구성하고 손실 구간 표시(`zone === 'loss'`)는 남아 있습니다. `e2e/SSOT.md:18` 행도 '파킹통장 적립액 참고 리포트 표시'라 적습니다.
  - 이 spec은 '계획 스텁(앱 미구현)'으로 표시되어 있고(`:3`) 실제 마진 화면 e2e는 다른 파일이 맡습니다: `e2e/demo/tests/07-margin-drilldown.spec.ts`, `e2e/live/tests/04-margin-completion.spec.ts`, `e2e/manager/tests/agent-margin-reobserve.spec.ts`, 그리고 `/store/margin`을 여는 `e2e/tests/error-boundary.spec.ts`, `focus-visible.spec.ts`.
- 분류: 마 유지(문서 정정, 시험 영향 없음). `e2e/specs/*.md`를 읽는 시험은 `test/harness/test_e2e_kit_liveness_guard.py:10`의 'specs 디렉터리가 비어 있지 않다' 하나뿐이라 내용 변경이 실패를 만들지 않습니다(확인).
- 처리안(원문 보존, 덧붙임):
  - `mon-02-margin.md:4` 줄 끝에 ` (2026-10-08 PLAN_70 Phase 3 개정: test/e2e/test_mon02.py 는 PLAN_70 Phase 2 C2 에서 마진 use case 와 함께 지웠다. 화면 흐름은 e2e/demo/tests/07-margin-drilldown.spec.ts 와 e2e/live/tests/04-margin-completion.spec.ts 가 본다.)`를 붙입니다.
  - `:22` 아래에 `> **2026-10-08 PLAN_70 개정.** 파킹통장 적립액 리포트(1.4)와 기대결과 둘째 줄의 ParkingReserve 참조는 PLAN_70 Phase 2 C2, C8a에서 코드와 함께 제거되어 현재 /store/margin 화면에 없다. seedTo('mon02:recipe-seeded')는 정의된 적이 없는 계획용 이름이다.`를 넣습니다.
  - `e2e/SSOT.md:18` 행 끝에 '(파킹통장 적립액 리포트는 PLAN_70 Phase 2 C2에서 제거)'를 덧붙입니다(표 행 안이라 줄바꿈 없이 같은 줄 끝에).
  - `e2e/specs/exe-01-manual-check.md:5`는 줄 끝에 ` (2026-10-08 개정: test/e2e/test_exe01_loop.py 는 PLAN_70 Phase 2 C4 에서 지웠다.)`를 붙입니다.
- 줄 끝 형식(작업 트리): `mon-02-margin.md` CRLF, `exe-01-manual-check.md` CRLF, `e2e/SSOT.md` 혼합(`w/mixed`). `SSOT.md`는 편집 전 `file`로 줄 끝 비율을 확인하고, 줄 끝 덧붙임 한 곳만 바꾸는 방식을 씁니다.
- 확인과 추정: 삭제 커밋, 파일 부재, 시드 정의 부재, `web`의 '파킹' 0건은 확인. 'e2e/specs를 읽는 시험이 하나뿐'은 `git grep "e2e/specs" -- test e2e/SSOT.md` 범위의 확인입니다. `/e2e-gen` 스킬이 spec 내용을 읽어 코드를 생성하므로 낡은 stub를 두면 생성기가 없는 시드를 쓰려 할 수 있다는 점은 추정입니다.

### P2-2 p2-manifest-routes.md 316행 (fold_consent_events 를 '공유라서 지우지 않음'으로 적음)
- 현재 상태: 확인했고 정정되지 않았습니다.
  - `docs/release/plan70/phase2-manifests/p2-manifest-routes.md:316`은 '공유라서 지우지 않는 것: `domain/services/governance.py`(`fold_consent_events` 등, `governance/consent.py:15`, `return_artifact.py:26`, `store.py:27`이 사용)'이라 적습니다. HEAD에서 `fold_consent_events`, `ConsentEvent`, `ConsentProjection`, `validate_consent_transition`은 `src`, `test`, `web`, `scripts`에 정의도 사용도 없습니다(`git grep -w`). `src/domain/services/governance.py:9-12` docstring이 'GOV-01 consent-event fold … was removed because nothing called it. 현재 동의 판단은 SQL 뷰 `current_consent_records`(0125)가 계산한다'고 적고, `__all__`(`:153-163`)에는 `ALLOWED_MANIFEST_KINDS`, `ConsentEventType`, `PurgeCounts` 등 9개만 남았습니다. 삭제는 커밋 `24eedb10`(C1c)입니다.
  - 같은 줄의 나머지 주장은 지금도 맞습니다(확인): `PostgresConsentStore`는 `src/infrastructure/api/control_plane.py:30,340,362,372,375`가 사용하고 `build_governance_service`는 `src/infrastructure/api/main.py:163,408`과 `composition/__init__.py:62`에 있습니다. 틀린 부분은 `fold_consent_events` 등 '도메인 서비스의 동의 이벤트 접기' 한 묶음뿐입니다.
  - 불일치는 Phase 2 실행 기록이 이미 알고 있습니다: `docs/release/plan70/phase2-runs/p2-followups.md:22`('라우트 명세의 해당 문장은 낡음'), `p2-run-pb.md:71`, `:169`. 명세 쪽 문장만 고치지 않은 상태입니다. `p2-manifest-routes.md`는 실행 전 계획 문서이고 실행 결과는 run 기록이 정본입니다.
- 분류: 마 유지(문서 정정, 영향 없음).
- 처리안(원문 보존): `p2-manifest-routes.md:316` 바로 아래(빈 줄 앞)에 `> **2026-10-08 PLAN_70 Phase 3 개정.** 위 문장 중 governance.py 의 fold_consent_events, ConsentEvent, ConsentProjection, validate_consent_transition 은 공유가 아니었다. governance 인프라 3개 파일이 import 하지 않아 Phase 2 C1c(24eedb10)에서 지웠다. 나머지(PostgresConsentStore, store.py 반출 부분, build_governance_service)는 그대로 남아 있다. 근거: p2-run-pb.md:71.`를 넣습니다. 파일 안의 다른 '공유라서' 목록(다른 route 묶음)에도 같은 오류가 있는지 확인하려면 `p2-run-pb.md:169`의 '매니페스트가 놓친 의존 두 곳' 항목을 먼저 읽습니다(두 곳은 이 항목과 `ApprovalGate.stage` 사용).
- 줄 끝 형식: LF(`.gitattributes`의 `docs/release/** text eol=lf`, `git ls-files --eol` `w/lf`). 이 파일은 LAB-01 검수 목록(`LAB01_REVIEW_PATHS`)에 없고(`git grep plan70 -- src/infrastructure/persistence/lab01_rules.py` 0건) 시험이 읽지 않습니다.
- 확인과 추정: 삭제, 잔존 심볼, 기록의 존재는 확인. 이 파일의 다른 문장에 비슷한 낡음이 더 있는지는 316행 외에는 읽지 않았습니다.

### P2-3 TECH_SPEC.md 포트 표와 'web/, 106 파일' 수치
- 위치: 파일은 레포 루트가 아니라 `docs/specs/TECH_SPEC.md`입니다(작업 트리 CRLF, 인덱스 LF). 루트에는 `TECH_SPEC.md`가 없습니다(`ls`).
- 현재 상태: 확인했고, Phase 2 이전부터 틀렸으며 범위가 노트가 말한 두 곳보다 넓습니다.
  - 포트 표 `docs/specs/TECH_SPEC.md:123-134`(§3.2): 모듈 9개, 합계 69라고 적습니다. HEAD의 `src/domain/interfaces/ports/`에는 `__init__.py`와 `common.py`를 뺀 모듈이 38개이고 최상위 클래스가 160개입니다(`ast`로 센 값). 표의 `inner_agent.py`(6)는 파일이 없습니다(PLAN_44 Phase 3 커밋 `d009c83a`가 삭제). 표에 없는 모듈이 많습니다: `assistant`(12), `work_plan`(12), `manager_wakeups`(10), `manager_reassessment`(8), `onboarding`(7), `manager_source_events`(6), `manager_instruction_conflicts`(5) 외 다수. 표에 있는 모듈의 수도 달라졌습니다: `model_gateway` 12에서 13, `runtime_control` 7에서 10. 나머지(`tool_execution` 16, `eval_automation` 8, `state_runtime` 11, `adapters` 3, `knowledge` 3, `policy` 3)는 클래스 수가 같습니다. '클래스 수'가 Protocol만인지 모든 최상위 클래스인지 표가 정의하지 않아, 위 값은 모든 최상위 클래스 기준이고 Protocol/ABC만 세면 값이 더 작습니다(예: `tool_execution` 16 중 6).
  - `docs/specs/TECH_SPEC.md:345`: '9.1 웹 (`web/`, 106 파일)'. HEAD의 `git ls-files -- web`은 719개, 그중 `.ts`/`.tsx`가 700개입니다. 106이 어떤 정의로 나온 값인지 재현하지 못했습니다(추정: 초기 `web/components`나 `app` 일부의 파일 수). 같은 절의 `:355` '9.2 모바일 (`mobile/`, 20 파일)'도 `mobile/`이 `archive/mobile/`로 옮겨져 동결됐고 현재 31개 파일(ts/tsx 16개)입니다.
  - 같은 §3 도입부 수치도 낡았습니다(확인): `:79`(그림)의 'domain 107 py, application 50 py, infrastructure 148 py'와 `:85`, `:97`, `:101`의 제목은 HEAD에서 각각 229, 59, 352개 `.py`입니다. §3.1 표(`:87-117`)의 하위 수도 다릅니다. 예: `services/` 53에서 84, `entities/` 21에서 50, `value_objects/` 15에서 19, `interfaces/` 12에서 40, `use_cases/` 34에서 39, `api/` 25에서 45, `runtime/` 20에서 39, `persistence/` 10에서 62. `:98`의 'capability_tick', 'kernel'은 PLAN_44 Phase 3에서 삭제되었고, `:117`의 `composition.py`는 `composition/` 패키지(4개 파일)로 갈렸습니다(`src/infrastructure/composition/`).
  - 이 표들을 읽는 시험은 없습니다(확인): `TECH_SPEC` 인용은 capability 표를 보는 `test/harness/test_spec_capability_table_matches_the_catalog.py`와 용어 표를 가리키는 `e2e/demo/jargon.ts:35`뿐입니다.
- 분류: 마 유지(문서 정정). 다만 '숫자를 맞추는 정정'은 같은 방식으로 다시 낡으므로 방식을 정해야 합니다.
- 처리안(두 가지, 권고 B):
  - A: 개정 문단 한 개로 2026-10-08 실측값을 모두 적습니다. 즉시 정확해지지만 곧 다시 낡습니다.
  - B(권고): 개정 문단에서 '이 절의 파일 수와 클래스 수는 작성 시점의 측정값이며 현재값은 아래 명령으로 잰다'고 적고, 명령을 함께 둡니다. `git ls-files -- src/domain | wc -l` 같은 한 줄, 포트는 `ports/`의 최상위 클래스를 AST로 세는 명령(위 조사에 쓴 방식). 원문 표는 지우지 않고 제목 줄 끝에 '(2026-09 시점 값, 현재와 다름)'을 붙입니다. 포트 표에는 `inner_agent.py` 삭제 사실과 신규 모듈 요약을 개정 문단에 적습니다.
  - 삽입 위치: `docs/specs/TECH_SPEC.md:134` 아래(포트 표 직후)와 `:345` 아래, `:85` 아래(§3.1). 문단 형식은 이미 `:351`의 '> **2026-10-07 PLAN_70 개정.**' 문단을 따릅니다.
- 줄 끝 형식: CRLF(`git ls-files --eol` `w/crlf`). `.gitattributes`가 이 파일을 고정하지 않으므로 편집 도구가 CRLF를 보존하는지 확인합니다(PLAN_70 Phase 2 GS-6이 같은 파일에 개정 문단을 넣었으므로 선례가 있습니다).
- 확인과 추정: 클래스 수, 파일 수, 모듈 부재, 삭제 커밋은 확인. 106의 정의와 포트 표의 '클래스 수' 정의는 추정할 수 없어 '재현하지 못함'으로 적었습니다.

### P2-4 PLAN_27 인용 test/unit/kernel/test_run_budgets.py
- 현재 상태: 대부분 Phase 2에서 개정 문단으로 처리되었고, 삭제 시점과 대체 시험의 서술이 빠져 있습니다(확인).
  - 파일은 HEAD에 없습니다. 삭제는 Phase 2가 아니라 PLAN_44 Phase 3 커밋 `d009c83a`('에이전트 구현 층을 제거한다')입니다. `TESTING.md`는 이미 취소선으로 '(PLAN_44 제거 → PLAN_45 인수)'를 적습니다(`TESTING.md:395,396,477`).
  - `docs/plans/PLAN_27_agent_runtime_orchestration_contract.md:1482`에 'PLAN_70 개정' 문단이 있고 '`test/unit/kernel/test_run_budgets.py`는 레포에 없다. 따라서 무진전/오실레이션 정지 센서는 GREEN이 아니라 현재 존재하지 않는다'고 적습니다. 그 아래 `:1484` 항목(세 시험 파일을 'active GREEN'이라 부름), `:1485-1486`(케이스 이름), `:1488`('구현 위치: progress.py + kernel.py')은 원문 그대로이며 개정 문단 아래에 있어 문맥상 덮입니다.
  - 같은 파일을 인용하는 다른 문서(확인, `git grep`): `docs/plans/PLAN_01_foundation.md:206`(미체크)과 `:234`(**[x] 체크됨**: 'max-turn/step/token/wall-clock/per-tool timeout 초과 시 종료 사유 기록'), `docs/plans/PLAN_26_agentops_cloudnative_revision.md:94`(표 행 `max_turns | 무한 LLM loop 차단 | test/unit/kernel/test_run_budgets.py`), `docs/plans/PLAN_44_test_triage.md:107,507`, `docs/audits/llm_agent_readonly_20260627/CONSOLIDATED.md:37`(감사 실행 기록, 고치지 않음). `PLAN_01:234`와 `PLAN_26:94`는 주석이 없어 삭제된 시험이 여전히 보증하는 것처럼 읽힙니다.
  - 'PLAN_45 인수'는 뒷받침을 찾지 못했습니다(확인): `test_run_budgets`는 `PLAN_45_donor_transplant.md`, `PLAN_46_donor_activation.md`에 나오지 않습니다. 예산 상한의 현재 근거는 `RuntimeControlKnobs`(`src/domain/interfaces/ports/runtime_control.py:253`), `src/application/run_context.py:32,161`의 caps 해석, `src/infrastructure/agents/manager_intelligence.py:226`(`ModelCallBudget(max_model_calls=min(ctx.control.max_turns, 4))`)이고, 관련 시험은 `test/unit/model/test_run_budget_allows_many_calls.py`, `test/integration/test_model_budget_ledger.py`, `test/integration/test_run_context_resolver.py` 등입니다. 이 시험들이 옛 `test_run_budgets.py`의 '종료 사유 기록' 보증(max-turn, step, token, wall-clock, per-tool timeout)을 모두 대신하는지는 확인하지 못했습니다(추정: 대신하지 않음, `evaluate_budget`이 사라졌으므로).
- 분류: 마 유지(문서 정정). 단 '종료 사유 기록 시험이 없다'는 사실은 Phase 4(에이전트 실행 경로) 판단 대상으로 넘깁니다. 문서가 시험을 지어내 인용하는 문제와, 시험이 없다는 제품 공백은 다른 문제입니다.
- 처리안(원문 보존):
  - `PLAN_27...md:1488` 다음 줄에(D-15와 같은 위치이므로 두 항목의 문장을 한 문단으로 합칩니다. D-15 몫은 BudgetLedger 블록 문장입니다) `> **2026-10-08 PLAN_70 Phase 3 개정.** 위 test/unit/kernel/test_run_budgets.py 는 PLAN_44 Phase 3(d009c83a)에서 지웠다. TESTING.md 가 적은 'PLAN_45 인수'는 확인되지 않는다. 예산 상한의 현재 시험은 test/unit/model/test_run_budget_allows_many_calls.py, test/integration/test_model_budget_ledger.py 이고, max-turn, step, token, wall-clock, per-tool timeout 의 종료 사유 기록을 재는 시험은 없다. 이 공백은 PLAN_70 Phase 4 에서 다룬다.` (CRLF 파일)
  - `PLAN_01_foundation.md:234` 줄 끝에 `(PLAN_44 Phase 3에서 제거, 현재 시험 없음. PLAN_27 1488행 개정 참조)`, `PLAN_26...md:94` 행 끝에 같은 취지 괄호를 덧붙입니다. `PLAN_01`은 CRLF, `PLAN_26`은 LF입니다.
  - `TESTING.md`의 'PLAN_45 인수'는 이 조사에서 고치지 않습니다(Phase 4에서 공백을 확정한 뒤 '인수 없음'으로 정정).
- 줄 끝 형식: `PLAN_27` CRLF, `PLAN_01` CRLF, `PLAN_26` LF, `PLAN_44_test_triage` CRLF(수정하지 않음).
- 확인과 추정: 파일 부재, 삭제 커밋, 인용 위치, PLAN_45/46에 인용 없음은 확인. 대체 시험이 무엇을 보증하는지는 시험을 읽거나 실행하지 않았으므로 이름과 위치만 적었고, 보증 범위는 추정입니다.

### P2-5 PLAN_28 VersionSnapshot
- 현재 상태: 확인했고, 처음부터 구현된 적이 없는 이름입니다.
  - `VersionSnapshot`은 `src`, `test`에 한 번도 정의된 적이 없습니다(`git log -S'VersionSnapshot' -- src`가 빈 결과). 이 이름은 `docs/plans/PLAN_28_agentops_control_plane_ready_kernel.md:92`(acceptance: `rg -n "RunTransition|VersionSnapshot|PolicySnapshotRef" src docs test` finds all three in ports, tests, SPEC/PLAN)와 `:220`(검증 명령 블록)에만 나오고, PLAN_31 흡수 커밋 `cd71b680`에서 들어왔습니다.
  - `docs/plans/PLAN_28_...md:95`에 Phase 2의 'PLAN_70 개정' 문단이 있으나 `RunTransition` 삭제(커밋 `3d4821d6` C12)만 다룹니다. 이 문단에 '`VersionSnapshot`도 원래 없었다'는 말이 없다는 점은 Phase 2 기록이 이미 인정합니다(`docs/release/plan70/phase2-runs/p2-run-pc.md:116`, `p2-followups.md:28`).
  - 그 개념에 가장 가까운 실제 타입은 `VersionBundle`입니다(`src/domain/entities/phase2_foundations.py:339`, 필드 9개: `graph_version`, `executable_digest`, `prompt_version`, `agent_version`, `tool_registry_version`, `model_policy_version`, `policy_version`, `okf_commit_sha`, `ruleset_version`). `src/application/use_cases/phase2_foundations.py:221-222,287,322-323`이 롤백과 canary 판정에서 씁니다. 이것은 포트가 아니라 엔티티라서 PLAN_28의 'in ports' 요구와도 다릅니다. 같은 표(`:54`)의 `VersionRegistry`도 `src`에 없습니다(확인: `git grep -w VersionRegistry -- src test` 0건). 이것은 '2단계 control-plane 표면' 열의 계획용 이름입니다.
  - PLAN_28 `:92`의 acceptance는 `RunTransition` 삭제로 이미 깨졌고, `VersionSnapshot` 때문에 처음부터 만족한 적이 없습니다.
- 분류: 마 유지(문서 정정, 시험 영향 없음). 이 `rg` 명령을 실행해 단언하는 시험은 찾지 못했습니다(`git grep 'VersionSnapshot' -- test` 0건).
- 처리안(원문 보존): `PLAN_28_...md:95` 문단 아래(`:96` 빈 줄 뒤)에 `> **2026-10-08 PLAN_70 Phase 3 개정.** 위 acceptance 와 :220 의 검증 명령이 찾는 VersionSnapshot 은 src, test 어디에도 정의된 적이 없다(PLAN_31 흡수 때 이름만 들어왔다). 같은 개념의 실제 타입은 VersionBundle(src/domain/entities/phase2_foundations.py:339, 엔티티)이다. 따라서 이 acceptance 는 'RunTransition|VersionSnapshot|PolicySnapshotRef 가 모두 ports 에 있다'가 아니라 'PolicySnapshotRef 는 ports(policy.py:94)에, VersionBundle 은 domain/entities 에 있다'로 읽는다.`를 넣습니다. `:220`의 명령 줄 자체는 지우지 않습니다.
  - 선택: `PLAN_28:54`의 `VersionRegistry` 행에 '(2026-10-08: 계획용 이름, 코드에 없음. 롤백 판정은 VersionBundle 이 맡는다)'를 덧붙입니다.
- 줄 끝 형식: `PLAN_28` CRLF(`git ls-files --eol` `w/crlf`, 인덱스 LF).
- 확인과 추정: 이름 부재, 도입 커밋, 대체 타입 위치, 소비 use case는 확인. `VersionBundle`이 PLAN_28이 의도한 `VersionSnapshot`과 같은 개념이라는 판단은 필드 이름의 일치에서 낸 추정입니다.
