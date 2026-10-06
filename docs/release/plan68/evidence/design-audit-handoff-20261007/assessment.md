4개 서브에이전트의 독립 검토를 종합한 설계 진단이다. 기준은 한국시간 2026-10-07T00:32:02.532165+09:00, 저장소 /Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager, HEAD 6822f5e5e4c19c7baaaf5f7530b50be678a1ccdb와 현재 미커밋 변경이다. 구현·시험·DB·서버·커밋·외부 작업은 계속 중지되어 있다. 추적 변경 22개와 새 제품/시험 파일 15개를 포함해 이전 정지 시점의 모든 dirty 파일 바이트·Git 상태·HEAD가 유지되는 것을 다시 확인했다. 아래 결과는 소스와 기존 기록을 읽은 판단이며 신규 실행 인수가 아니다.

**판정은 핵심 개념을 유지하면서 확장 방식과 개발 검증 정책을 고쳐야 한다는 것이다.** 전체 아키텍처가 실패했다거나 모든 테이블이 불필요하다는 근거는 없다. 그러나 공통 검증을 여러 계층에서 수동 복사하는 방식은 실제 회귀를 만들었고, 최근 작업은 사용자 흐름을 닫기 전에 저장 계약을 넓혔다. 과잉설계는 개념 수보다 변경 증폭과 미완료 연결에 집중되어 있다.

현재 확인된 가장 강한 결함은 제가 새로 작성한 0170 마이그레이션이 기존 SQL 검증 함수를 교체하며 reassess 허용 분기를 누락한 것이다. [0154의 기존 분기](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/infrastructure/persistence/migrations/0154_manager_reassessment_results.sql:144)는 Case 재판단을 허용한다. [0170의 새 조건](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/infrastructure/persistence/migrations/0170_manager_recurring_acceptance.sql:427)은 plan만 허용한다. [실제 producer](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/infrastructure/runtime/manager_reassess_runs.py:34)는 reassess를 발급하므로 0170 적용 뒤 유효한 기존 재판단 결정이 SQLSTATE23503으로 거절되는 모순이 생긴다. Python의 producer 허용도 유지되어 SQL과 서로 다르다. 높은 확신의 소스 대조 결과다. 현재 미커밋 후보의 결함이며 운영 DB에서 발생했다는 주장이나 새 시험 실패 기록은 아니다. 사용자 중지 요청에 따라 수정하지 않았다.

최근 PG68 통과는 접수·복원·기존 단일 접수와 책임 저장 경계를 검사했지만 기존 재판단 결정 생성까지 포함하지 않았다. 마지막 전체 green은 0170 이전이다. 따라서 새 기능 중심의 영향 시험 목록이 공통 SQL 함수의 기존 caller를 빠뜨린 것도 검증상의 문제다. 재개 시에는 소비자를 추가하기 전에 현재 후보의 이 회귀를 좁게 처리하고 기존 재판단 회귀를 포함해야 한다.

필요한 복잡도와 줄여야 할 복잡도는 다음처럼 구분한다.

| 대상 | 판단 | 근거와 단순화 한계 |
|---|---|---|
| 대화 / 반복 책임 / 구체 Case / 실행 run 구분 | 유지 | 개인정보 수명, 지속 약속, 실제 업무 결과, 실행 복구의 권위가 다르다. run 완료를 업무 완료로 합치면 잘못된 결과 표시가 된다 |
| 현재 권한·정확한 승인 버전·stop epoch·lease·멱등성·불변 영수증 | 유지 | 서로 다른 시점의 권한 철회·중단·재시작 경합을 막는다. 같은 검사처럼 보여도 경계가 다르다 |
| Case와 Parent의 별도 accepted snapshot/link | 추가 자체는 과잉으로 판정하지 않음 | 기존 Case FK/NOT NULL, 원 v2 JSON/hash, 독립 운영 보존·RLS를 유지하는 보수적 migration 선택이다. 표 통합은 새 호환성 위험을 낳는다 |
| 공통 SQL 가드와 업무/producer 매핑의 반복 정의 | 우선 개선 | 현재 실제 reassess 분기 누락으로 drift가 입증됐다. 최신 공통 조건을 작은 helper/보호된 catalog로 공유할 수 있으나 raw DML 방어는 유지한다 |
| 비공개 저장소 객체의 연쇄 참조 | 개선 후보 | acceptance가 intents._decisions와 processing._session을 횡단한다. 좁은 transaction collaborator로 소유 경계를 드러내는 편이 낫다. 새 범용 framework는 만들지 않는다 |
| 부모 전체 lifecycle을 도메인에 정의하고 저장은 v1/epoch0/INSERT만 지원 | 설계 결정을 먼저 명확히 할 부분 | phase-frozen 안전 폐쇄지만 회차·중지·재개는 callback 연결만으로 끝나지 않는다. 안정된 parent ID와 acceptance revision/현재 lifecycle의 관계가 필요하다 |
| 반복 주기는 typed이나 업무 기간의 반복 의미는 미정 | 중요한 미정 계약 | 같은 주의 근무를 매일 확인하는 것과 매주 새 주를 맡는 것은 다르다. fixed scope부터 지원하거나 slot에서 파생되는 기간 규칙을 사람이 검토해야 한다 |
| 접수 활성화 flag와 실제 소비자 readiness의 독립 | 연결 결함 | ACTIVE 부모와 실제 예약을 저장해도 현재 tick에는 소비자가 없다. 사용자 제공 시점에는 실행·중지 가능한 capability로 admission을 결속해야 한다 |
| 후속 보고·개선·음성·3D·rollout | 순서 조정 가능 | 받아들인 최종 목표다. 첫 완결 흐름의 선행으로 전부 만들 필요는 없지만 조용히 삭제하거나 PLAN68 완료로 바꿀 수 없다 |

[책임 상태 저장 제약](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/infrastructure/persistence/migrations/0170_manager_recurring_acceptance.sql:93), [accepted-parent UPDATE 거절](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/infrastructure/persistence/migrations/0170_manager_recurring_acceptance.sql:342), [새 검토를 요구하는 domain resume](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/domain/entities/manager_responsibility.py:250), [parent별 snapshot 하나 제약](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/src/infrastructure/persistence/migrations/0170_manager_recurring_acceptance.sql:24)이 lifecycle 확장의 구체적 판단 자료다. 이는 이미 완성된 resume의 회귀가 아니다. 재개 계약을 아직 구현하지 않은 상태의 확장 제한이다.

사용자 흐름에도 종료 조건을 분명히 해야 한다. 직원 근무표 확정·명시 확인·달력, 일회 텍스트 접수·재방문, 단일 Case 재확인 등 실제 로컬 흐름은 있다. 반복 책임은 검토·접수 저장까지만 구현되었고, 기본 tick의 회차·자식 업무·부모 조회/중지/재개가 없다. 마지막 2실패/1통과는 이 공백을 확인한 기존 RED다.

직원 문의의 브라우저 증거는 더 좁게 표현해야 한다. [시험 코드](/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-contact-app/browser/tests/contact-app.spec.ts:36)가 수신자·본문·기간을 직접 구성해 준비 API를 호출한다. 이후 stage/resume은 [실제 queue·기본 driver·aggregate worker](/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-contact-app/browser/fixtures/contact_app.py:182)를 구동한다. 통합 증거는 유효하다. 다만 현재 소스에서 점주 UI 또는 manager가 그 준비본을 실제로 만드는 producer가 확인되지 않았다. 따라서 UI/API+worker 통합 통과와 화면 또는 agent에서 끝까지 이어지는 사용 가능 흐름을 같은 완료로 취급하면 안 된다.

**개발 중 전체 검증을 반복하는 현재 트리거는 수정하는 것이 맞다.** 기록상 국소 검증이 이미 주를 이루므로 모든 단계에 전체 검증을 돌렸다고 말하면 부정확하다. canonical phase 결과는 223건이며 pytest 국소 실행의 경과 중앙값은 약17초, static은 약1.5초다. 그러나 [HARNESS의 매 Phase 전량 금지](/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager/docs/HARNESS_PROTOCOL.md:152)와 웹 변경 전량 요구(:161), 모든 계약 변경 full 요구(:162), Phase별 전체 테스트 문구(:185)가 충돌한다. PLAN68의 수직 작업은 migration·enum·route·UI를 자주 함께 바꾸므로 실질적으로 예외가 일반적이다. policy가 개발 feedback loop를 인수 gate로 만들고 있다.

완료된 full runner 결과9건은 전체 성공3, 자연 실패2, 의도적 중단4다. 중단 중3건에는 이미 시험 실패가 있었고1건은 독립 UI RED 발견으로 멈췄다. nonzero6건을 모두 완결된 회귀 실패라고 해석하면 안 된다. 별도 전체 백엔드 진단1건을 더하면 광범위 실행은10건·기록상 경과 합373.34분이다. 이는 실행별 시간 합이며 전부 낭비되었다거나 사용자 대기 시간이 그와 같다는 뜻은 아니다.

최신 전체 성공61.64분의 백엔드는46.20분, 격리 보안 재실행은14.51분으로 둘이98.5%를 차지한다. integration fixture setup 합만1468초로 백엔드 경과의 약53%다. 어느 fixture 하나가 이 시간을 전부 차지한다고 확정하지 않았다. harness는89초이며 주요 병목으로 보기는 어렵다. 보안1475개는 backend 수집에도 포함되지만 독립 세션의 보안 확인을 위해 재실행하는 의도적 gate다. 이를 개발 중 매번 할 필요와 최종 인수에서 유지할 필요를 구분해야 한다. 같은 공유DB를 subagent/xdist로 병렬 시험하는 것은 현재 격리 계약과 충돌한다.

권고하는 개발 검증 흐름은 다음과 같다. 이 표는 새 정책 제안이며 실행하거나 기존 문서를 바꾸지 않았다.

| 시점 | 실행 범위 | 남는 한계 |
|---|---|---|
| 수정 중 RED/GREEN | 실패한 node/기능, static, 변경된 실제 권한·DB 불변식 | 다른 기능 전체의 회귀는 아직 모른다 |
| 한 사용자 흐름 후보 | caller 기준 관련 회귀, migration·격리 목록, 기존 producer/stop/recovery, 해당 UI·OpenAPI·공유 센서 | 영향 목록 밖 회귀가 남을 수 있다 |
| 안정된 계약/기능 묶음 종료 | frozen full1회와 실제 브라우저 critical flow | 실제 모델 품질·파일럿/운영 활성화는 별도 |
| 큰 인수/릴리스 경계 및 비동기 광범위 회귀 | 격리 security·전체 범위 유지 | 개발 중 빠른 feedback를 대체하지 않는다 |

값싼 선행 오류를 긴 backend 뒤에서 처음 발견하지 않도록 static·신규 migration 초기화/격리 목록·영향 UI부터 확인한다. 초기 진단에서는 maxfail로 공통 fixture 오류를 빨리 읽되 최종 clean full의 검사나 skip 요구를 바꾸지 않는다. 기존 브라우저 DB는 reset/reseed하지 않으며 만료 APP·원 승인/확정·ACK 증거는 보존해야 한다. 해당 critical flow는 데이터 보존을 확인한 owning runner를 사용해야 한다.

설계를 단순화하는 선택지와 효과/위험은 다음과 같다.

| 선택지 | 기대 효과 | 비용·위험 및 종료선 |
|---|---|---|
| 현재 기능 폭을 동결하고 한 근무 흐름 완결 | 이미 있는 달력/응답/승인 기반을 사용자 가치로 연결 | 문의 준비의 제품 진입과 응답→새 결정→확정→ACK 연결이 필요. 전체 PLAN68 완료가 아니라 특정 업무 완료 |
| 반복 책임의 계약을 제한한 뒤 회차+중지를 완결 | 현재 미커밋 변경을 회수하고 기존 claim/tick/Case control 재사용 | fixed business scope 등 지원 범위를 명시해야 한다. 첫 child만 만들면 기술 checkpoint; 부모 조회·중지·기간·재개 없이는 지속 책임 제공 완료가 아님 |
| 작은 공통 경계 수선 | 같은 가드의 복사와 내부 객체 횡단을 줄임 | acceptance revision/cardinality·producer validator를 먼저 정의. 기존 wire/hash/RLS/영수증을 유지해야 하며 광범위 테이블/서명 통합은 하지 않는다 |

기본 권고는 핵심 모델을 유지하고 현재 공통 SQL 회귀·부모 계약의 미정 의미를 먼저 정리한 후 한 수직 흐름만 끝내는 것이다. 큰 framework를 추가하거나 모든 저장을 하나로 합치는 방식의 재설계 근거는 없다. 빠른 개발 루프와 넓은 최종 인수 범위를 함께 유지할 수 있다. 전체 검증 횟수를 줄이는 것만으로 부족하며, 검증할 사용자 흐름과 영향을 받는 기존 producer를 정확히 정하는 작업이 선행되어야 한다.

독립 보고서: [아키텍처](architecture/architecture-review-independent.md), [과잉설계](overengineering/assessment.md), [검증 운영](verification/read-only-verification-audit.md), [사용자 흐름](flow/independent-flow-audit.md). 과거 wakeup11실패의 최초 원인과 연결403의 최초 원인은 여전히 미확정이다. 이번 진단은 그 원인을 새로 확정하지 않았다. 현재 모든 구현은 계속 중단 상태이며 신규 시험·마이그레이션·배포는0이다.
