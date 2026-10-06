# PLAN68 과잉설계 독립 읽기 전용 평가

기준: `/Users/second_brain/Documents/Codex/2026-10-05/task-4/storemanager`, HEAD `6822f5e5e4c19c7baaaf5f7530b50be678a1ccdb`, 현재 dirty tree 포함. 2026-10-06 UTC 조사. 실제 AGENTS.md·HARNESS_PROTOCOL, PLAN68/A/B/C, 제품 설계와 현 소스를 읽었다. 제품 파일 변경·테스트·DB·서버·외부 작업은 실행하지 않았다. 기존 진단의 시험 수치는 이번 검증으로 재사용하지 않았다.

**판정: 제품 목표 전체를 과잉이라고 부를 근거는 부족하다. 구현에는 중간 수준의 변경 증폭과 잘못 놓인 경계가 있고, 실행 순서에는 높은 위험의 폭 확장이 있다. 전면 재작성은 권하지 않는다.** 개인 대화·업무·지속 책임·권한·외부 실행을 다루는 제품에서 내구성·인가·멱등성은 본질적인 비용이다. 다만 “얇은 책임 계층”을 접수하는 작업이 저장소 내부 객체·Case 전용 reader·종류별 SQL 함수를 동시에 건드리게 되는 것은 개선할 구조적 비용이다. 제일 급한 문제는 불필요한 프레임워크가 아니라 접수된 책임의 다음 회차·중지·재개가 아직 실제 사용자 흐름으로 연결되지 않았다는 점이다.

## 유지할 복잡도

| 경계 | 이유와 실제 근거 | 판정 |
|---|---|---|
| Conversation / Responsibility / Case / checkpoint | 개인 원문, 반복 약속, 구체 결과, 실행 재시작은 수명과 권위가 다름. PLAN68A:69–82, PLAN68:138–145. | 합치면 개인정보 보존과 완료 권위가 흐려진다. 유지 |
| current authority·scope·policy·stop_epoch·freshness | 과거 접수자가 지금 권한을 잃었어도 실행하는 문제를 막음. manager_wakeup_store.py:276–306, manager_next_action.py:73–105. | 프롬프트/모델로 대체 불가. 유지 |
| 메시지 processing과 업무 acceptance 구분 | “발화를 저장했다”와 “검토된 업무를 맡았다”는 다른 사건. PLAN68A:211–260. | 두 receipt를 하나의 성공 상태로 줄이면 손실/오인 발생 |
| wakeup claim / graph run / external outbox | 예약 전달, 실행, 외부 효과는 서로 다른 crash 경계. ConsumeManagerWakeups:59–94는 기존 run을 멱등 생성·link하고 실제 실행은 tick이 소유. | 새로운 queue/loop가 아닌 접합 비용. 유지 |
| immutable review/snapshot, selected head, command replay | 과거 승인·접수 결과를 현재 head로 덮으면 replay 의미가 변함. manager_intent_acceptance.py:108–167, PLAN68A:116–127. | 영수증과 현재 상태의 분리 유지 |
| LangChain ToolStrategy / LangGraph runtime | manager_intelligence.py:230–262는 create_agent + ToolStrategy를 사용. 계획은 두 번째 orchestrator를 금지(68A:13, :92–96). | 조사 범위에서 새 자체 agent loop/두 번째 framework 증거 없음 |

정본 위계는 HARNESS_PROTOCOL:10–29다. 보안/제품 계약을 advisory playbook보다 우선한다. 구현 형식까지 모두 SPEC가 강제하는 것은 아니다.

## 구체적 발견

### F1 · 높은 우선순위: 책임 타입 확장이 접수에서 종료되고 소비·제어까지 닫히지 않았다

manager_recurring_acceptance_owner.py:105–139는 ACTIVE/SCHEDULED 책임과 responsibility_round wakeup을 원자 접수한다. 그러나 runtime.py:1307–1333과 :1411–1427은 Case recheck/reassess 두 목적을 구성하며, :1653–1685의 driver에는 recheck/reassess/plan/intake만 있다. manager_wakeup_store.py:252–263의 target은 case_id를 만들고 :295–302는 Case snapshot을 읽는다. `RESPONSIBILITY_ROUND`의 src 사용은 정의·owner 등록이며 실제 목적 consumer는 검색되지 않았다. `latest_reviewed_slot`은 구현되어 있으나 src caller는 없고 단위 시험에서만 호출된다(manager_recurring_intent.py:76).

이는 새 기능이 미완인 것이며 “동작하다 깨졌다”는 판정은 아니다. 하지만 다음 동일 규모의 접수/type 확장을 계속하면서 회차/제어를 미루는 것은 과잉의 실행상 징후다. 먼저 **검토→접수→기본 tick 한 회차→진짜 자식 Case 확인→중복 tick 무증가→권한 상실 차단→부모 중지 차단** 흐름으로 끝내야 한다. 기존 consume/claim/run factory/Case control을 재사용하며 임의 부모 Case나 새 scheduler를 만들지 않는다.

### F2 · 중간: 물리 저장을 감춘 공통 업무 경계가 없어 코드가 저장소 내부 구조를 횡단한다

manager_intent_acceptance_repository.py:149는 `intents._decisions`를 가져오고 :172는 `_intents._processing._session`을 사용한다. manager_message_settlement.py:103은 `preparer._work._interpretations.for_planning`, :88은 `_handoff._inputs.validate_interpretation_in_transaction`을 호출한다. recurring owner의 accept_parent 인수 10개 중 owner/cur/draft/review/access/actor/initial은 Any(:44–54), :59·:160·:163에서 owner의 retention/events/signed writer 내부를 참조한다. 새로운 타입은 이 사슬의 비공개 계약까지 알아야 한다.

이는 clean-architecture AST 위반이라는 뜻은 아니다(모두 infrastructure 내부). 그러나 소유자가 뚜렷한 port라고 표현한 설계에 비해 실제 경계가 약하다. 실행/원자성 검증을 보존한 **좁은 transaction collaborator와 AcceptedWork reader**로 관계를 명시할 가치가 있다. 범용 repository/framework를 추가하지 말고 현재 Case/Responsibility 두 physical adapter를 그대로 둔 경계를 먼저 검토한다.

### F3 · 중간: 업무 매핑과 종류 분기 검증의 변경 증폭

manager_workload_catalog.py:15–22의 F03→peo01/F05→mon02/F06→mon03 매핑은 SQL에서도 반복된다. 최신 유효 함수에는 0169:142(work evidence)와 0170:420(capability binding)에 동일 mapping이 있고, instruction mapping은 0170:428–430에 있다. 앞선 0140:561/778 및 0154:131/140의 같은 구문은 forward migration 역사이며 런타임 중복 함수로 세면 안 된다. 새 업무 종류/feature를 추가할 때 Python catalog와 최신 DB validator·instruction binding·API DTO·cold restore를 모두 바꿔야 한다.

DB가 app raw DML까지 검증하는 방어는 필수다. 그러나 같은 immutable mapping을 여러 active SQL 함수가 독립적으로 갖는 형식은 필수 계약이 아니다. 좁은 SQL mapping helper 또는 검토된 catalog로 교차 결속을 통일할 수 있다. migration을 squash/삭제하거나 app 변수를 정본으로 믿게 만들지 않는다. feature 추가시 의도적으로 매핑이 다르면 실패하는 parity/negative 증거로 판단한다.

### F4 · 낮음/조건부: HMAC 검증 provenance는 추가 운영면이지만 근거 없는 제거 대상이 아니다

0139:954–985와 decision_repository.py:164–182는 DB canonical envelope를 HMAC으로 증명한다. tenant별 앱·DB key를 일치시켜야 하며 자동 provision은 없다(decision-storage 기록:19–21). 상품의 core 요구는 current-authority/정본 writer/변조 방지이지 HMAC이라는 구체적 형식이 아니다. 따라서 이는 구현 선택으로 재평가 가능한 경계다.

그러나 현재 시험은 raw INSERT, proof 생략·다른 transaction·다른 principal·body 위조·writer role 상승을 명시적으로 막는다(test_manager_decisions_pg.py:480–549). HMAC만 빼면 이 보호가 사라진다. 별도 제한 writer 접속으로 같거나 더 강한 격리를 입증하지 않은 상태에서 제거하는 것은 안전한 간소화가 아니다. 현재 최소 흐름 완료 전에 인증/키 체계를 갈아타는 비용은 이득보다 클 가능성이 높다. 측정된 운영 병목이 나오기 전에는 유지한다.

## parent snapshot/link가 과잉이라는 주장에 대한 반례

두 table 추가 자체를 과잉으로 판정하지 않는다. 기존 0140:237–263은 Case snapshot의 case_id NOT NULL/UNIQUE/FK를 가진다. 기존 DTO도 accepted 결과에 snapshot/case/decision을 모두 요구(manager_intent_acceptance.py:126–133), test_manager_recurring_review.py:104–112는 v2 preview hash와 기존 JSON representation을 고정한다. 이를 optional responsibility 필드로 일괄 바꾸면 dataclass serialization·원본 hash·기존 constraints/RLS·cold replay를 건드릴 수 있다.

새 snapshot은 private 발화 TTL과 독립 operational review이고(schedule ends_at까지 보존), 별도 read scope와 signed writer를 가진다(0170:60–82, recurring_acceptance.py:47–97). 두 table이 같은 발화를 두 번 접수하거나 같은 authority를 경쟁적으로 소유한다는 증거는 없다. **보수적인 forward-migration 선택**이다. 잠재 중복 비용은 확인되지만 통합의 안전성이 입증되지 않았다.

가능한 polymorphic 경계는 *저장을 합치는 것*이 아니라 `AcceptedWork(kind, scope, accepted_by, original_receipt_ref, review_hash, subject_ref, operational_valid_until)`의 internal reader/restore 계약이다. Case/parent reader가 각 physical table과 검증을 유지하고 기존 wire serializer를 그대로 쓴다. 원본 immutable receipt/hash/target FK/retention/현재 권한·replay 검증을 모두 보존해야 한다. 이 경계가 코드를 실제 줄이는지 확인하지 못했으므로 새 generic table·class hierarchy를 미리 만들자는 권고는 아니다.

## 도달 불가·계약 전용 상태 구분

- build_manager_responsibility_repository(parts.py:771)는 src에서 함수 정의와 재export만 확인되고 API/runtime의 호출은 없다. repository의 _supported(:159–174)는 PROPOSED/STOP_REQUESTED만 허용한다. 이는 M0/K02의 의도적인 phase-frozen scaffold이며 최종 설계의 dead code로 단정하지 않는다. 새 owner는 generic repository 대신 signed acceptance로 활성 부모를 만든다. 향후 제어 owner와 겹치는지 그때 판정해야 한다.
- responsibility_round·latest_reviewed_slot은 구체 생산자는 있고 소비자는 아직 없는 작업이다. 최종적으로 삭제 가능한 dead path가 아니다.
- 보고/개선/음성/3D는 현재 계획의 후속 범위다. 제안 table/API를 존재하는 코드로 집계하지 않았다.
- D68-15는 subagent 위임을 이미 보류하고 task ID도 만들지 않음(PLAN68:298). D68-17은 호출되지 않는 manager sensor를 만들지 않고 동일 source reader를 쓰게 함(:300). 설계 안에도 과잉 방지 선택이 있다.

## 49개 작업과 최소 완결 흐름

49개는 좁은 기능 하나의 구현 단계가 아니라 persistent conversation·세 업무·보고·학습·privacy·voice·3D·rollout·pilot을 묶은 프로그램이다(PLAN68:34–45, :179–185). 3D는 2026-10-04 사용자 결정이며 코드상의 추측성 scope로 분류하면 틀린다(68B:7, :299–308). PLAN69의 추가 업무는 별도 계획으로 명시되어 있다(PLAN68:73).

다만 첫 가치 인수에 이 전부를 엮을 필요는 없다. 이미 계획은 한 텍스트 업무의 실제 재개를 첫 목표로 둔다(PLAN68:191–201). M4 보고/개선, M5 voice, M6 rollout과 U17 자산은 첫 회차 완결과 기술적으로 독립이다. 순서를 늦추는 것은 현 계획상 가능하지만 영구 삭제/PLAN68 전체 완료 선언은 명시적인 범위 변경이 필요하다. privacy/retention/예산/stop/authority는 첫 데이터와 실행부터 적용하며 후속이라며 미루지 않는다.

관측된 규모: 숫자 migration0139~0170은 32개/6,399행, CREATE TABLE 47개(인접 schedule/contact 포함), 함수 16개가 후속 migration에서 재정의된다. manager_/wakeup_ 파일은 entities20/4,857행, ports18/1,513행, persistence33/11,556행, runtime12/2,006행이다. 기존 Case 코드도 포함하며 PLAN68 net-add 수치가 아니다. **규모 자체는 결함 또는 과잉 근거가 아니다.** 코드 실행·성능·실 고객 비용을 측정하지 않았다.

## 제약된 선택지

1. **권고: 기능 폭을 동결하고 회차·제어 수직 흐름을 종료.** 현재 table/hash/security를 유지하고 기존 wakeup claim와 tick/Case control에 typed 책임 target만 접합. 가장 낮은 migration 위험, 가장 빨리 제품 약속을 검증. 보일러플레이트는 남는다.
2. **작은 내부 간소화: mapping helper + 명시된 transaction collaborator/accepted-work reader.** legacy wire/storage/RLS/receipt를 그대로 유지. 반복 분기·private chaining을 줄일 가능성. 반면 추상화를 과하게 만들면 두 타입 코드보다 커지므로 실제 중복 감소와 역사 replay/부정 인수가 조건이다. 첫 수직 흐름을 방해할 광범위 포트 재설계는 제외한다.
3. **장기 저장/서명 체계 통합은 보류.** polymorphic table이나 HMAC 교체는 별도 migration/threat-model 작업으로 보고, 지금은 하지 않는다. 완결된 흐름과 운영 증거 뒤 종류 확장 비용·key 운영 실패가 실제 병목일 때 재검토. 현 보안시험 삭제/완화로 이득을 만들지 않는다.

남은 한계: source 읽기에 따른 도달 경로 판단이다. tests/DB/runtime를 새로 실행하지 않았고 실제 운영/모델/고객 비용과 사용성을 이번에 검증하지 않았다. 새 코드·설계 구현은 계속 중단 상태다.
