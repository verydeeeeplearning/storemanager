# PLAN68 검증 운영 읽기 전용 감사

기준: 저장소 `/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager`, HEAD `6822f5e5e4c19c7baaaf5f7530b50be678a1ccdb` 및 현재 미커밋 변경. 제품 코드·시험·서버·DB·정책·커밋은 변경/실행하지 않았다. 이 문서만 새 작업공간에 작성했다. 시간은 아래 표에서 UTC이며 한국은 +9시간이다.

**판정:** 모든 단계에 전체 검증을 실행했다는 주장은 기록과 다르다. 그러나 현재 정책의 웹/계약 트리거와 직렬 실행 순서는 개발 루프에 지나친 비용을 부과한다. 전체 검증은 안정된 계약 묶음의 인수 게이트로 유지하고, 중간 RED/GREEN에는 구체적 영향 경로를 검사하는 것이 적절하다. 정책 변경 제안이며 기존 보안 계약을 삭제하거나 결과를 승격하지 않았다.

## 1. 실행 횟수 재분류

작업공간 `*full/result.json` 9건의 시작~종료 경과 합은 **328.35분**이다. 3건 전체 성공, 2건 자연 종료 실패, 4건 의도적 SIGINT 중단이다. `status=completed`는 runner 종료를 뜻하고 모든 게이트 완료를 뜻하지 않는다. 중단 4건 중 3건에는 실제 시험 실패가 이미 있었으며 1건에는 백엔드 실패가 없었다.

| 기록 | UTC 시작 | 경과 분 | 종료 | 실제 해석 |
|---|---|---:|---:|---|
| single-owner-full | 10/05 21:37:40 | 46.61 | 1 | backend 16 failed/10989 passed/40 skipped, 자연 실패 |
| single-owner-repaired-full | 10/05 22:30:58 | 49.22 | 0 | clean full 성공 |
| published-receipt-full | 10/06 00:16:18 | 3.61 | 2 | 3 failed 뒤 SIGINT; harness 실패 관측 후 중단 |
| published-receipt-repaired-full | 10/06 00:24:21 | 11.71 | 2 | 2 failed 뒤 SIGINT; 새 테이블 격리 목록 누락 |
| published-receipt-isolated-full | 10/06 00:38:28 | 13.45 | 2 | 2293 passed/36 skipped, 백엔드 실패 없음; 독립 UI RED 발견으로 중단 |
| calendar-source-full | 10/06 01:07:48 | 39.47 | 1 | backend 11055 passed/40 skipped 뒤 web Vitest 4 failed |
| staff-source-full | 10/06 07:31:45 | 42.98 | 2 | 11 failed/4796 passed/39 skipped 뒤 SIGINT |
| sourceclock-full | 10/06 09:39:13 | 59.66 | 0 | clean full 성공 |
| review-recovery-full | 10/06 12:30:21 | 61.64 | 0 | clean full 성공, 13:31:59 종료 |

각 행의 근거는 동명 디렉터리의 `result.json`·`full-run.txt`다. 중단 이유는 첫 published의 `diagnostic-interruption.json:2`, repaired의 같은 파일 `:52`, isolated의 같은 파일 `:52`, staff-source의 `root-owned-failed-run-interruption.json:6`에 명시된다. 전체의 nonzero 6건을 모두 완결된 회귀 실패나 무의미한 재실행으로 세면 부정확하다.

추가로 `plan68-canonical-phases/staffsource-backend-diagnostic1/result.json:4`는 **pytest test 전량**을 08:36:02~09:21:02에 실행했고 44.99분, exit 0, 11276 passed/40 skipped다. 관측용 플러그인이 있으며 최종 인수 게이트가 아니라고 명시된다. 이를 포함하면 실제 광범위 실행 시도는 **10건, 경과 합 373.34분**이다. 시간 합은 관측 기록의 합이며 사용자 대기 시간·모든 개발 비용·절감 가능한 낭비 시간과 같지 않다.

`plan68-canonical-phases/*/result.json`은 **223건**이다(123 exit0, 98 exit1, 1 exit2, 1 exit4). pytest 157건 중 위 전량 진단을 뺀 156건은 경로/노드/선택식 실행이다. 나머지는 static 42건, web Vitest 15건, verify:web 7건, build 2건이다. 중앙값: pytest 17.13초, static 1.50초, web Vitest 1.59초, verify:web 35.35초, build 9.30초. 이 통계는 각 runner의 실행 경과이며 모든 실행을 포괄하지 않는다. `full-sequence*`, `full-repro*`, `full-collection1` 같은 디렉터리 이름은 전체 검증 횟수가 아니다. 특히 full-collection1은 `pytest test -k <한 시험>`이다.

## 2. 정책의 실제 충돌

`docs/HARNESS_PROTOCOL.md:152`는 사용자 지시로 Phase마다 전체 스위트를 금지한다. `:160`은 영향 파일/디렉터리와 static을 요구한다. 하지만 `:161`은 웹 수정 시 verify:sensors+verify:web, 즉 전체 백엔드까지 요구하고, `:162`는 ports·migration·공유 enum·새 route·배포 변경이면 verify:full을 요구한다. `:163`은 번들 종료에 clean full 한 번을 요구한다. `:185`의 Phase별 빌드·전체 테스트 문구는 다시 전량 의무로 읽힌다.

PLAN68의 실제 수직 슬라이스는 자주 migration·공유 DTO/enum·route·UI를 함께 바꾼다. 따라서 Phase 전량 금지를 선언해도 거의 모든 slice가 예외 트리거를 밟는 구조다. 이를 단순한 운영자 불복종으로 설명할 수 없다. 최신 full의 scope도 여러 계약을 묶은 인수이며 세 성공은 서로 다른 계약 상태다. 반면 prerequisite 빨강 뒤 전체 prefix를 반복하거나, 웹 센서 실패를 39분 백엔드 뒤에 처음 확인하는 운영은 개선 여지가 명확하다.

권고는 **검증 범위를 축소하는 것과 검증 시점을 늦추는 것을 구분**하는 것이다. 전체 `verify:sensors` 범위는 계속 전 묶음이고, 새 테스트/보안 마커/격리 목록의 누락 센서는 유지한다. 중간 단계에서 full을 호출하는 의무를 안정된 계약 번들 종료로 재정의하고, UI 변경은 해당 UI·공유 웹 센서·전체 harness를 먼저 확인하도록 정책을 정리할 수 있다. 계약의 새 불변식 자체는 중간에도 실제 DB/권한 테스트로 즉시 검증한다.

## 3. 실제 비용이 큰 곳

정본 명령은 `package.json:11-15`다. verify:sensors는 이미 `uv run pytest test` 전량이다. verify:full은 이를 다시 전량 실행하지 않고 웹 build와 security 마커만 추가한다. `pyproject.toml:60-88`는 test/ 수집·엄격 marker·durations·live opt-in 계약을 정의한다. verify:full에는 루트 Playwright가 포함되지 않는다.

최신 성공의 `full-run.txt:217`에서 backend는 **2772.22초(46.20분)**, `:1477`에서 security는 **870.54초(14.51분)**다. 둘의 합은 전체 61.64분의 **98.50%**다. 웹 Vitest는 `:736`에서 20.29초다. ruff/build/웹만 줄여서 시간 문제가 해결되지는 않는다. 예전 HARNESS의 8~12분/6797 collected는 2026-09-05 측정이며 이번 11354 collected+실 PG 결과의 예상 시간으로 사용할 수 없다.

관측용 node metadata `plan68-review-recovery-full/node-reports/backend-20261006T123024070585Z-37469.json`의 setup/call/teardown 합:

| 범위 | 건수(call) | 누적 보고 시간 |
|---|---:|---:|
| integration | 3307 | 2561.09초(42.68분) |
| harness | 738 | 89.29초(1.49분) |
| unit | 6476 | 53.37초 |
| security 디렉터리 | 638 | 49.01초 |

integration 중 setup 1468.34초, call 1068.00초, teardown 24.76초다. setup 합만 backend elapsed의 약 53%다. setup 평균 0.443초·중앙값 0.359초·p90 0.521초다. 이 값은 **전체 fixture 체인** 시간이다. clean_db나 연결 비용만으로 원인을 단정할 수 없다.

`test/conftest.py:389-417`는 PG 세션마다 advisory lock을 잡고 public 스키마를 새로 만들며 모든 migration/contract를 적용한다. `:441-463`는 각 DB 시험 전 dirty table probe와 실제 truncate를 수행한다. 과거의 무조건 전 테이블 truncate는 이미 최적화돼 있다(`:422-435`). 따라서 과거 781ms 수치를 현재 비용으로 쓰거나 격리를 없애서 시간을 줄이라는 제안은 근거가 없다. 작은 PG 실행을 여러 번 부르면 스키마 초기화가 반복되지만 이번 로그에서 전체 setup 비용 중 초기 migration만의 몫은 분리돼 있지 않다. 앞으로 fixture별 계측이 필요하다.

공유 DB의 두 세션 병행은 `TESTING.md:229-247` 및 `test/conftest.py:357-385`가 금지/차단한다. PostgreSQL 검증을 같은 DB에서 xdist/여러 에이전트로 병렬화하면 이 계약과 충돌한다. 독립 DB별 worker 설계와 core/KP/역할/초기화 검증 없이는 병렬 속도 향상을 약속할 수 없다.

가장 느린 두 message-recovery 시험은 72.27/71.90초다(`full-run.txt:207-208`). 소스 `test/integration/test_manager_message_recovery_pg.py:150-166,180-201`는 실제 만료와 backoff를 기다린다. hard-exit subprocess도 있다(`:135-147`). 이것은 durable recovery 증거를 얻는 비용이다. 테스트 clock이나 fake로 교체하면 실제 PG clock/lease/복구 보장도 달라진다. 두 시험을 전부 제거해도 약 2.4분에 그쳐 주요 61분 문제가 해결되지 않는다.

security node metadata `security-20261006T131726737939Z-63835.json`의 **1475 nodeid 전부가 backend collection에 포함**된다. 이 격리 재실행은 HARNESS `:123-125`가 의도적으로 남긴 계약이다. 그중 integration 보고 시간은 814.92초다. 이것을 단순 중복이라 지워서는 안 된다. 삭제는 독립 세션에서 보안 통과/zero skip을 확인하는 보장을 바꾸는 정책 변경이며 별도 검증이 필요하다. 현재 제안에서는 번들 마지막의 격리 security를 그대로 유지한다.

추가 backend metadata 두 파일의 selected34/111은 reports가 비어 있다. `test/harness/test_testing_md_counts_match_collection.py:44-64,88-115`가 만드는 collect-only subprocess다. 반복 실제 시험 실행으로 합산할 수 없다. harness 89초는 이번 기록의 주요 병목이 아니다. AST 대조·문서 검증의 적정성 논의는 가능하지만 이를 40분 이상의 원인이라고 말할 근거는 없다.

## 4. 재개한다면 사용할 단계별 루프

아래는 **제안 명령이며 실행하지 않았다**. 지금은 사용자 중단 상태다. PG는 이미 승인된 전용 합성 프로필만 사용한다. 기존 canonical runner는 env의 hosted DSN/pytest plugin 값을 정리하고 55468/55469 사설 프로필·REQUIRE_PG=1·단일 소유자·해시를 강제한다(`run-plan68-canonical-phase.py:18-49`). tag는 기존 기록과 다른 새 이름이어야 한다. wrapper는 시험을 실행하므로 사용자 중단 해제 전에는 호출하지 않는다.

1. **RED/GREEN: 가장 작은 실제 실패를 먼저 확인.** 현재 회차 RED의 원래 제품 기대는 유지한다.

   ```sh
   python3 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-phase.py auditroundred1 pytest test/integration/test_manager_responsibility_rounds_pg.py::test_default_tick_creates_one_genuine_child_for_the_original_latest_reviewed_slot
   python3 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-phase.py auditroundstatic1 static
   ```

   초기 RED에는 exit1이 예상되며 성공으로 승격하지 않는다. `-q`를 추가하지 않고 파일·exit·collected/skip·hash를 보존한다. 새 권한 상실·기간·멱등성의 기대를 바꾸거나 skip/xfail로 덮지 않는다.

2. **같은 계약의 영향을 묶어 한 PG 세션으로 회귀 검증.** migration 생성 직후 isolation 센서를 먼저 포함하고 최대 실패를 제한한 진단 실행으로 공통 fixture 오류를 빠르게 읽는다. 최종 인수에서는 failfast를 제거한다.

   ```sh
   python3 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-phase.py auditroundrelated1 pytest --maxfail=1 test/integration/test_db_isolation_covers_every_table.py test/integration/test_manager_recurring_acceptance_pg.py test/integration/test_manager_recurring_preview_pg.py test/integration/test_manager_responsibility_rounds_pg.py test/integration/test_manager_responsibilities_pg.py test/integration/test_manager_intent_acceptance_pg.py test/integration/test_manager_intent_restore_pg.py test/integration/test_manager_decisions_pg.py test/integration/test_manager_reassessment_requests_pg.py test/integration/test_manager_reassessment_tick_e2e_pg.py test/integration/test_manager_reassessment_source_clock_pg.py
   python3 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-phase.py auditroundunit1 pytest test/unit/domain/test_manager_recurring_acceptance_contracts.py test/unit/domain/test_manager_recurring_review.py test/unit/domain/test_wakeup_commitment.py test/unit/agents/test_manager_recurring_interpretation.py test/harness/test_clean_arch_boundaries.py
   ```

   현재 phase 기록 PG68(69.52초)·unit201(1.23초)·static(0.97초)는 국소 실행 비용의 실제 근거다. 그러나 PG68 선택은 공유 함수의 기존 재판단 회귀를 포함하지 않았으므로 영향 계약의 완전한 검증으로 해석할 수 없다. root·architecture 검토에서 현재 0170의 `validate_manager_business_capability_binding` 교체가 0154의 기존 reassess 분기를 누락한 것을 확인했다. 따라서 제안 목록에 기존 decision·reassessment requests/tick/source-clock 회귀를 포함했다. 파일 수가 달라 과거 수치를 예상 결과로 약속하지 않는다. 실행 consumer를 고칠 경우 호출처 조사로 wakeup/recovery/stop/authority fixture 파일도 영향 묶음에 추가해야 한다.

3. **웹 변경의 값싼 전제부터 완료.** 해당 UI 시험, typecheck/lint/OpenAPI 및 전체 harness를 먼저 확인한다. 웹은 backend 직렬 게이트 뒤에서만 처음 발견하지 않게 한다.

   ```sh
   python3 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-web-phase.py auditroundweb1 web components/ManagerConversationSurface.recurring.test.tsx
   python3 /Users/second_brain/Documents/Codex/2026-10-06/task/run-plan68-canonical-phase.py auditroundharness1 pytest test/harness
   pnpm run verify:web
   ```

   scoped 통과는 다른 기능 회귀를 증명하지 않는다. 위 명령의 범위를 명시하고 full과 이름/결과를 구분한다. `verify:web`는 루트 cwd에서 실행한다. 기존 full wrapper를 재실행하면 덮어쓰기 guard에 걸리므로 새 증거 디렉터리의 동일 프로필 runner가 필요하다.

4. **계약 번들 종료: clean source freeze, 전체 verify:full 한 번 + 해당 실제 브라우저 critical flow.** 격리 security 포함 원래 package command를 사용한다. UI→accept→default tick→child 확인 흐름과 현재 권한/stop/기간 안전 조건이 먼저 안정돼야 한다. `pnpm run verify:full`에는 Playwright가 없다. 기존 `storeos_dev_plan68_e2e` 데이터는 reset/reseed하지 않고 만료된 APP의 출처와 관측 상태를 보존해야 한다. 기존 `e2e:manager` 설정은 seed 프로젝트를 포함하므로 여기서는 실행 명령을 제안하지 않는다. 향후 브라우저 검증은 reset/reseed하지 않는다는 것을 확인한 해당 흐름의 소유 runner를 사용하거나, 별도로 승인되고 검증된 새 합성 DB에서 수행해야 한다. 반복 회차 end-to-end 인수는 현재 네 browser spec만으로 증명되지 않는다. 필요 흐름을 구현/검증해야 완료라고 할 수 있다.

5. **마일스톤/야간:** 안정 상태의 광범위 회귀·관측·불확실한 순서 의존성을 별도로 확인한다. 야간 full은 번들 최종 clean gate를 대신하지 않는다. live model/외부 효과/파일럿/배포는 여전히 별도 인수다. 이번 일감에서 자동화나 외부 실행은 생성하지 않았다.

## 5. 실패를 빨리 읽는 운영 원칙과 한계

새 migration→fresh schema/isolation→관련 실제 authority/RLS→type/OpenAPI/UI prerequisite를 작은 묶음에서 먼저 끝내고, 그 후 frozen full을 시작하면 값싼 오류가 긴 prefix를 소모할 가능성이 줄어든다. 초기 published harness/격리 실패와 calendar web failure는 이 순서 개선을 지지한다. 다만 미래 절감 분을 실제 측정처럼 제시할 수 없다.

`--maxfail=1`은 diagnosis/RED 회전의 중단 비용을 줄이지만 뒤 실패를 관측하지 못한다. 전량 완료라고 쓰지 말고, 성공 후보의 마지막 full에는 그대로 최종 명령을 사용한다. CI의 비싼 시험을 lint 실패 뒤에서 숨기지 않는 규칙(`test/unit/deploy/test_ci_gate_placement.py:78-82`)은 유지한다. 로컬 개발에서 prerequisites를 먼저 확인하는 것이 CI jobs를 serialize하라는 뜻은 아니다.

과거 wakeup 11실패의 초기 private fixture 메시지가 completed 대신 failed였다는 사실만 확정됐다. 후속 전량 진단/전체 성공은 당시 원인 해결 증명이 아니다. 미확정 원인에 DB 경합·flakiness·메모리·migration 원인을 붙이지 않았다. 최신 full은 12:30~13:31UTC 소스까지만 검증했으며 이후 recurring 변경에는 적용할 수 없다. 현재 recurringround RED 2 failed/1 passed는 미구현 소비 경로를 드러낸 결과이고 전체 완료를 의미하지 않는다.
