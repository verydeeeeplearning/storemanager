# Phase 7 native 반복 회차 경계 제안

2026-10-09 읽기 전용 검토입니다. 범위는 PLAN_70 7.1~7.3과 7.8입니다. 기존 [읽기 탐색 메모](p7-readonly-mapping-20261009.md)를 출발점으로 사용했습니다. 소스·DDL·DB·PG·브라우저를 수정하거나 실행하지 않았습니다. 아래 이름과 서명은 구현 제안이며 구현 완료를 뜻하지 않습니다.

## 먼저 고정할 경계

사람이 접수한 native responsibility 선언은 원래 `ManagerAgentAcceptedIntentSnapshot` 그대로 부모의 근거로 사용합니다. 원래 snapshot, reviewed payload, review hash와 command receipt의 JSON을 바꾸지 않습니다. 이미 만들어진 접수 Case는 부모의 원접수 이력입니다. 그 Case를 첫 회차라고 표시하거나 child Case ID·회차 날짜를 넣은 가짜 접수 snapshot을 만들지 않습니다.

실제 부모·회차·자식·run을 잇는 별도 immutable witness가 필요합니다. 이 witness가 원접수의 검토 범위를 특정 회차에 적용했다는 증거입니다. `ManagerAgentOperationalSource`의 기존 accepted branch에서 `accepted.case_id == current_case.case_id` 검사를 제거하는 방식은 사용하지 않습니다. 새 round branch가 부모 snapshot과 child Case를 따로 검증합니다.

`latest_reviewed_slot`, `ResponsibilityRound.key/round_id/case_id`, `round_business_date`의 순수 계산은 재사용할 수 있습니다. 기존 `open_round_case`, `PostgresResponsibilityRounds`, `ManagerRoundConsumer`, `PostgresManagerRoundRuns`의 signed Decision·frozen plan 경로는 native 조립에 연결하지 않습니다. 회차 witness는 실행 사실의 원장이지 다음 행동을 선택하는 결정 원장이 아닙니다.

## 부모 인수와 회차 witness

| 저장 대상 | 반드시 결속할 값 | 기존 자료에 미치는 영향 |
|---|---|---|
| native 부모 원천 | 실제 responsibility ID, 원 snapshot ID·review hash·command/link, 원접수 Case ID, tenant/store, 원접수자와 원 역할, 검토 schedule의 hash, 보존 기한 | 기존 `agent_responsibilities`를 정본 부모 metadata로 사용하고 native 원천 binding만 추가합니다 |
| 회차 witness | parent ID, 원 snapshot ID·hash, stop epoch, ordinal, slot_at, KST business_date, child Case ID, 실제 소비한 commitment/claim, 현재 서비스 주체, 고정 보존 기한 | 원접수를 다시 저장하거나 다시 서명하지 않습니다 |
| Case-run binding | 실제 round ID, child Case ID·초기 버전, run ID, source hash, 원접수자 acting_for, 서비스 credential/epoch | 기존 Phase 6 binding에 round 원천을 명시적으로 추가합니다 |

부모 인수는 responsibility-kind의 실제 접수 snapshot·link·command가 모두 저장된 뒤 같은 confirm 트랜잭션의 callback으로 수행합니다. Phase 5에서 이미 접수한 선언에는 같은 callback을 호출하는 bounded adoption pass를 둡니다. 두 경로의 unique key는 원 snapshot ID이며 두 번째 사람이 접수하지 않습니다. 현재 서비스, 원접수자의 원 역할·매장 권한, schedule과 운영 보존 기간이 유효하지 않으면 parent/run을 만들지 않고 실제 사유를 보고합니다.

원접수 Case는 그대로 유지하고 새 binding에서 부모와 연결합니다. 실제 책임 ID는 새 read model이 이 binding으로 조회합니다. 과거 accepted outcome에 있던 `responsibility_id=None`을 덮어써 과거 검토·응답 바이트를 바꾸지 않습니다.

회차 key는 원 snapshot ID·stop epoch·ordinal을 포함합니다. 동일 key의 replay는 같은 child와 run을 반환하고 현재 권한을 다시 확인합니다. 다른 slot/hash/Case/store를 같은 key에 넣으면 conflict입니다. 밀린 미실행 구간은 DB clock으로 계산한 최신 slot 한 개만 엽니다. 이미 실행한 과거 child의 자료를 최신 날짜로 다시 쓰지 않습니다.

회차 날짜는 `round_business_date(slot_at)`이며 SQL에서도 `timezone('Asia/Seoul', slot_at)::date`와 같아야 합니다. F05 조회·계산은 그 날짜를 사용합니다. F03은 그 날짜가 속한 정본 근무 주간을 server reader가 계산하고 회신은 해당 회차의 실제 vacancy/preparation에 결속합니다. 원 검토의 예전 business_date를 미래 회차에 반복 복사하거나 모델이 날짜·부모·epoch를 정하게 하지 않습니다.

## 최소 포트와 실제 실행 경로

| 제안 포트·메서드 | 책임 |
|---|---|
| `ManagerAgentResponsibilityActivationPort.activate_in_transaction(cur, snapshot_id, access)` | actual native 검토를 parent와 첫 반복 약속으로 인수합니다. 동일 snapshot replay를 보존합니다 |
| `ManagerAgentResponsibilityRoundsPort.ensure_due(due, owner, salt_version)` | 현재 claim과 parent를 잠그고 최신 회차를 계산해 witness·Case·canonical mgr01 run·다음 약속·claim 결과를 원자 저장합니다 |
| `ManagerAgentRoundSourcesPort.lock_parent_prefix_in_transaction(cur, context)` | round run의 서버 binding으로 부모를 찾아 child Case보다 먼저 잠급니다 |
| `validate_round_in_transaction(cur, access, context, case_id, finalize_only=False)` | 현재 parent/epoch, 원접수의 immutable source, exact witness/child/run, 현재 역할·서비스·TTL과 자기 Case receipt chain을 확인합니다 |
| `ManagerAgentResponsibilitiesPort.list_metadata/get_private_review/stop` | 공동 관리 metadata, 원접수자 전용 검토, version·epoch CAS 제어를 분리합니다 |

실제 반복 약속과 claim은 기존 `RESPONSIBILITY_ROUND`, `PostgresWakeupLedger`, `PostgresManagerWakeupClaims`를 재사용합니다. native intake는 실제 native-parent binding이 있는 약속만 claim하도록 조회를 한정합니다. 옛 부모를 native consumer에 넘기거나 옛 consumer를 mgr01 runtime에 다시 붙이지 않습니다.

run은 `PostgresAgentRunFactory`에서 실제 서비스 주체와 현재 native 정책으로 생성합니다. 새 wakeup kind `responsibility_round`를 제안합니다. source ID는 실제 round witness이고 그 witness에 실제 commitment/claim이 결속됩니다. root가 operational dispatch에 이 kind를 추가합니다. 가짜 사람 메시지, message publication, planning run 또는 Decision을 만들지 않습니다.

source 모델 입력에는 원래 검토한 업무·완료 조건과 이번 회차 날짜·현재 자료만 제공합니다. 원접수자 ID·정책 봉투·서명·원천 권위는 모델 도구 인자가 아닙니다. 기존 bounded Deep Agent, read adapters, current guards, checkpoint driver와 exact terminal-only END 경계를 재사용합니다.

회차의 completion reader는 별도 `RoundCompletionSource`를 반환합니다. 이 값에는 변경하지 않은 부모 CompletionContract와 실제 witness가 함께 들어갑니다. 부모 snapshot의 `case_id`만 child ID로 바꾼 객체를 반환하지 않습니다. 필요한 사람 확인은 parent review hash·contract hash·round ID·child Case/version·epoch·회차 날짜에 결속한 새 schema로 저장합니다. 이전 회차나 부모 원접수 Case의 확인은 사용할 수 없습니다. Phase 6의 실제 positive-confirmation receipt 경로는 exact round witness를 검사하는 forward branch로 확장하고 v1 hash는 보존합니다.

## 중지 CAS와 잠금 순서

중지와 새 회차가 같은 관측 버전에서 모두 성공하지 않으려면 부모 잠금만으로는 부족합니다. 기존 회차는 부모를 쓰지 않으므로 회차 commit 뒤에도 같은 `expected_version`의 stop이 성공할 수 있습니다. native 회차를 처음 등록할 때 parent의 activity version을 CAS로 1 올리는 좁은 분기를 제안합니다. 검토·state·stop epoch는 그대로이며 실제 다음 약속 ref와 updated_at만 정본으로 기록합니다. replay는 이 버전을 다시 올리지 않습니다. 같은 관측 head로 시작한 stop 또는 round 중 늦은 쪽은 409입니다. 사용자는 새 head를 읽고 중지를 다시 요청할 수 있습니다. 옛 회차의 부모 불변 규칙은 바꾸지 않습니다.

child의 실행 guard는 현재 parent의 active state와 같은 stop epoch를 요구합니다. 이후 정상 회차가 parent activity version을 올렸다는 이유만으로 기존 child를 취소하지 않습니다. witness에는 admission 당시 parent version도 감사값으로 보존합니다.

잠금 prefix는 **parent → 모든 대상 child Case(정렬) → 원천/witness → 약속·claim → run(정렬)**로 통일합니다. 회차 생성, parent stop, child 도구, output, completion confirmation과 새 source 재깨우기가 같은 prefix를 사용해야 합니다. 현재 followup `_command`는 Case를 먼저 잠그므로 round인 경우에만 parent-prefix guard를 먼저 호출하는 공용 변경이 필요합니다. Case를 잠근 뒤 parent를 잡으면 stop과 deadlock이 생깁니다.

stop은 현재 store_manager의 정확한 매장 또는 owner/HQ의 tenant-wide 권한으로 허용합니다. 원접수자 전용 권한으로 좁히지 않습니다. expected_version·expected_stop_epoch·idempotency key를 받아 정본 STOP_REQUESTED→STOPPED 전이, epoch 증가와 audit를 같은 트랜잭션에 기록합니다. 같은 트랜잭션에서 parent의 반복 약속, 모든 활성 child의 followup 약속과 claim을 `responsibility_stopped`로 닫고, immutable round/Case-run binding에서 찾은 모든 진행 run을 canonical cancellation helper로 중지합니다. pending approval/outbox도 기존 helper로 취소합니다. 완료 child와 실제 외부 receipt 이력은 수정하지 않습니다.

원접수자의 권한이 사라져 회차가 실행되지 않더라도 다른 현재 매장 관리자는 metadata만으로 중지할 수 있습니다. `resume`은 409로 거부하고 새 검토가 필요합니다. 만료된 과거 private 본문은 중지 cleanup의 선행조건이 아닙니다. 중지가 성공한 뒤 기존 claim replay·provider·도구·새 약속은 0건이어야 합니다.

마지막 slot 뒤에도 부모를 즉시 STOPPED로 만들면 마지막 child가 실행되지 못합니다. 마지막 child는 검토 끝 시각까지 현재 권한으로 진행하고, 별도의 실제 end-boundary 약속이 기간 종료 cleanup을 수행하게 합니다. 기간 종료는 목표 달성이 아닙니다. cleanup은 fresh 모델 없이 남은 약속·run을 닫고 미검증 결과를 표시합니다. 원문 만료 시점에도 metadata cancellation은 가능해야 합니다.

## DDL 범위

migration 번호는 coordinator가 Phase 6 최종 번호 뒤에 예약합니다. 이 메모에서 0188 이후 번호를 임의로 선점하지 않습니다.

1. `agent_manager_responsibility_sources`: 기존 `agent_responsibilities`와 실제 native accepted snapshot·parent Case·command/link를 composite FK로 연결합니다. snapshot별 인수는 한 번이며 parent/acceptor/role/schedule hash/expiry는 변경 불가입니다. 실제 declaration이 responsibility-kind인지와 finite schedule·완료 조건·원 정책을 검증하는 전용 writer를 둡니다.
2. `agent_manager_native_rounds`: accepted 책임은 parent/snapshot/epoch/ordinal unique, 기본 아침 점검은 실제 setting/generation/KST date unique로 결속합니다. 두 원천은 discriminator와 XOR로 구분하며 기본 설정에 snapshot ID를 만들어 넣지 않습니다. child Case unique, 실제 commitment/claim unique와 exact KST date도 저장합니다. 현재 서비스가 작성한 witness이며 사람 recorded_by나 human acceptance를 요구하는 옛 `agent_responsibility_rounds`에 억지로 넣지 않습니다. 소스 binding은 변경 불가입니다.
3. 기존 wakeup/Case-run binding에 `round_id`와 새 kind를 추가합니다. accepted snapshot·deadline source·round 중 정확히 하나만 원천이어야 합니다. direct accepted branch의 Case 동일성, deadline guard와 기존 RLS를 그대로 남깁니다. native round Case와 receipt의 삽입·업데이트에는 exact witness와 부모 epoch를 요구합니다.
4. native parent의 activity CAS, STOP 전이, 약속 취소와 child run link를 정본 writer에 추가합니다. legacy accepted-responsibility branch를 삭제하거나 app의 임의 UPDATE 권한을 넓히지 않습니다. 읽기 권한은 현재 metadata와 private 원접수 본문을 구분합니다.

## 기본 아침 점검 7.8의 별도 권한 원천

기본 아침 점검은 사람이 접수한 responsibility와 같은 권한 원천이 아닙니다. `agent_manager_morning_settings`의 실제 제품 설정을 source variant `default_morning`으로 둡니다. store별 stable ID, enabled/off, version·stop epoch, 제품 정책 ref/hash, KST 시각, 매장 비용 상한과 현재 채택 정보를 저장합니다. 사람 accepted snapshot·accepted_by·가짜 접수 command를 만들지 않습니다. 기존 `ManagerResponsibility.ACTIVE`의 human-acceptance 불변식을 이 설정 때문에 전역 완화하지 않습니다. 기본 설정은 별도 typed parent source로 같은 round witness/run/stop 경계를 소비합니다.

새 매장의 최초 설정은 제품 기본값으로 enabled를 기록합니다. 기존 매장은 bounded adoption pass가 실제 활성 매장·현재 mgr01 정책·서비스·현재 권한자를 확인해 한 번만 인수합니다. 서비스 audit actor와 선택 점주의 acting_for를 분리합니다. 현재 owner의 최저 UUID를 선택하고 owner가 없을 때만 HQ를 선택하는 정본 선택 규칙을 재사용할 수 있습니다. 권한자·서비스가 없거나 manager flag가 꺼져 있으면 run/Case/약속을 만들지 않고 dormant 사유를 보고합니다. 나중의 adoption도 stable ID와 off 상태를 보존합니다.

점주의 off는 설정 version·epoch CAS 뒤 실제 parent/day witness의 모든 약속·진행 run을 같은 트랜잭션에서 닫습니다. 새 worker, 재시작, 새 점주가 이 off를 기본값으로 덮어쓰지 않습니다. 자동 재활성화와 옛 epoch resume는 허용하지 않습니다. 일반 접수 책임의 공동 관리자 stop과, 제품 기본값을 끄는 owner/HQ 설정 권한은 API에서 명시적으로 구분합니다.

회차 key에는 setting ID·generation/epoch·KST 날짜가 들어갑니다. 같은 store/date는 adoption·restart·동시 claim에도 점검 한 번입니다. 당일 미실행만 latest-only로 인수하고 과거 날짜 run을 줄줄이 만들지 않습니다. 기본 점검 시각은 PLAN_70에 '아침'만 확정돼 있습니다. 기존 EXE-01의 09:30 KST를 신규 mgr01 제품 정책 시각으로 재사용하는 안을 권고하지만, 기존 EXE-01 일정을 mgr01 권한 근거로 삼지는 않습니다.

결과는 제안·앱 안 기록만 허용하고 policy/registry에서 외부효과 도구를 제외합니다. 실제 제안 저장도 message 전용 권한을 우회하지 않도록 native intent repository에 default/round producer의 exact witness branch가 필요합니다. proposal은 실제 producer run과 그 회차의 private review record에 연결하며 가짜 사람 메시지로 기존 message FK를 채우지 않습니다. 새 업무의 사람 검토는 이후에 실제로 받습니다. 앱 기록·제안의 private 수신자는 그 회차에 기록한 acting_for이며 현재 권한·보존 기한을 다시 확인합니다.

매장별 비용 상한은 서버 정책으로 freeze하며 실제 ModelGateway의 매장 budget 경계에서 검사해야 합니다. 하루 한 run이라는 멱등성만으로 모든 mgr01 모델 비용이 매장 상한에 들어간다고 주장하지 않습니다. 현재 budget port에 store 범위가 없다면 root가 그 계약을 먼저 확장해야 합니다. 입력 TTL과 기록 보존 TTL은 분리하고 새 tick이 과거 output의 보존 기한을 연장하지 않습니다.

## 구현 순서와 완료 시험

| 순서 | RED·실제 PG에서 증명할 것 |
|---|---|
| 부모 인수 | native 책임 접수→actual parent/promise; 같은 callback/backlog adoption 1회; snapshot/hash/JSON 불변; 원접수 Case를 child로 오인하지 않음; 원 역할·service·TTL 철회 시 새 실행 0 |
| 회차 | latest-only·미래 없음·기간 밖 없음; UTC 14:59/15:00 경계의 KST 날짜; exact F05 날짜·F03 주간; 동시 claim의 Case/run/witness 1개; 실제 provider 입력과 원천 조회 날짜 일치 |
| current guard | 다른 parent/store/slot/epoch/Case/run/hash, parent stop, source TTL·서비스·원 역할 변경 거부; round 초기 checkpoint/출력 privacy; 자기 terminal receipt의 durable END 후 provider/tool 0 |
| stop | 동일 head의 round/stop 경합은 한쪽 CAS만 성공; 여러 child 중 하나만 멈추는 누락 없음; parent/child active promise 0; pending run·approval/outbox 중지; stop commit 뒤 claim replay가 새 Case/run을 만들지 않음 |
| private·API | 원접수자 현재 역할/매장/TTL로만 title·완료 조건 조회; 다른 관리자는 generic metadata와 stop만 가능; owner/HQ의 다른 매장 membership pin 허용; store_manager는 정확한 매장만; stale CAS와 resume 409 |
| 완료 근거 | 원 부모 snapshot을 child ID로 복제하지 않음; 과거 회차 positive confirmation 재사용 거부; 현재 child/witness/version의 실제 확인만 새 receipt/run; 조회 결과·기간 종료만으로 부모/goal 성공을 주장하지 않음 |
| 기본 아침 | 실제 store provisioning/adoption→current owner/service→하루 1회 Case/run; manager off·권한자 없음·service 없음은 0; owner off와 claim 경합; 재시작·owner 교체 후 off 보존; 외부효과·외부발송 0; 실제 매장 비용 상한 |

소유권은 native parent·round witness·DDL, 공동 제어 API/웹, default morning setting/adoption, root의 composition/operational source·completion/budget 연결로 나누는 것이 적절합니다. 연락 준비·승인·야간 발송은 이 메모의 구현 범위 밖이며, stop에 필요한 기존 cancellation helper 연결만 공통으로 합의합니다. 구현 전 공용 포트와 잠금 prefix부터 고정해야 합니다.
