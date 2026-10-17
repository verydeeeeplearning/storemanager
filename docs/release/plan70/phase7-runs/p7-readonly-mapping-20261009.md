# Phase 7 읽기 검토

2026-10-09 coordinator 요청으로 PLAN_70 Phase 7, 제품 계약, 관련 routing 문서와 현재 primary·Phase 6 worktree의 코드를 읽었습니다. 이 검토에서 소스·DB·브라우저를 바꾸거나 시험을 실행하지 않았습니다. 기존 시험은 존재와 시나리오만 확인했습니다.

| 계획 | 재사용 경계 | 새 경로에 남은 연결 |
|---|---|---|
| 7.1~7.2 회차 | `latest_reviewed_slot`, `ResponsibilityRound.key`, `round_business_date`, 정본 Case 생성 | native responsibility-kind 선언은 현재 intent snapshot과 Case로 접수됩니다. 실제 parent로 인수하는 경계와 parent·epoch·ordinal·slot·child를 묶은 회차 생성이 필요합니다. `PostgresResponsibilityRounds`, `ManagerRoundConsumer`, `PostgresManagerRoundRuns`는 옛 signed Decision·frozen round plan을 요구하므로 native 조립에 쓰지 않습니다 |
| 7.3 조회·중지 | 정본 책임 전이, 현재 역할·매장 인가, Case cancellation | 책임 API가 없고 기존 저장소는 accepted 참조가 있는 책임의 제어를 지원하지 않습니다. metadata 조회와 원 접수자 전용 검토를 분리하고, stop epoch CAS·약속 취소·진행 중 회차 중지를 같은 트랜잭션에 묶어야 합니다 |
| 7.4 준비 | 후보의 현재 자격, 준비본, 승인·outbox 원자성, 실 APP publisher | 기존 준비 저장소는 selected Decision과 옛 work evidence를 읽습니다. native run·Case 버전·준비본 hash를 검증하는 새 경계와 durable한 run당 1회 제한이 필요합니다 |
| 7.5 결속 | 수신자·문구·기간·후속 횟수의 정확한 검토 | 기존 public binding과 웹 파서는 Decision/head 필드를 필수로 요구합니다. 새 schema를 추가하고 기존 v1/v2 hash와 저장 자료는 보존해야 합니다 |
| 승인 후 실행 | 승인 processor와 aggregate saga, actual APP 발송·receipt | 승인함은 waiting_approval run만 조회하고 발송 claim은 소비된 graph resume를 요구합니다. 준비 기록 뒤 종료하는 native producer에는 검증된 별도 branch가 필요합니다. 상태 조건을 전체 완화하지 않습니다 |
| 결정 7 | 정본 KST, DB clock, 만료·취소 | 직원 연락의 22:00~08:00 보류가 없습니다. campaign의 08~21 규칙은 다른 계약입니다. 승인 뒤 실제 발송 전에도 보류해야 하고 reviewed not_before를 바꾸지 않는 durable defer가 필요합니다. 오전 8시 전에 window가 끝나면 만료로 닫습니다 |
| 7.8~7.9 | 기존 scheduler·ModelGateway 예산, goal/item 연결과 private review | 기존 기본 자동화는 exe01·mon03입니다. mgr01 기본 책임, 끄기, store/day 멱등성이 필요합니다. manager_goals에는 완료 계약이 없어 child 완료나 기간 종료를 목표 달성으로 올릴 수 없습니다 |

native parent를 인수할 때는 이미 사람이 접수한 responsibility-kind snapshot의 schedule과 hash를 그대로 사용합니다. 재승인을 요구하거나 부모 검토를 자식 Case ID·회차 날짜로 다시 쓰지 않습니다. 현재 접수된 Case를 실제 round child라고 표시하지 않습니다. 기존 접수·Case 이력과 새 parent 연결의 처리 계약을 forward adapter에서 정해야 합니다.

Phase 6 operational binding은 intent snapshot 또는 deadline만 허용하고 snapshot의 Case ID가 현재 Case와 같아야 합니다. 새 round child에는 별도의 parent·stop epoch·ordinal·slot·child witness가 필요합니다. 인간 확인도 같은 회차 witness에 묶어야 이전 회차의 확인을 재사용할 수 없습니다. D5의 업무 날짜는 원 검토 날짜가 아니라 slot의 KST 날짜를 immutable metadata로 고정합니다.

연락 준비는 기존 mgr01 Decision이나 planner를 만들어 연결하지 않습니다. source·Case·현재 수신자·주간 기간을 native 접수와 run에서 확인하고 새 binding을 만들어야 합니다. 서비스 주체가 requester이며 원 접수자는 acting_for로 남습니다. 문구·대상·기간을 바꾸면 새 준비본과 새 승인이 필요합니다. 승인, 앱 게시 가능 상태, 직원의 실제 회신, 업무 완료는 다른 증거입니다. 승인 결과나 발송 결과를 새 깨우기에 쓰려면 실제 producer와 같은 commit의 source receipt를 먼저 구현해야 합니다.

소유 묶음은 native 책임·회차, 책임 제어·화면, 연락 준비·승인 연결, 야간 보류, 기본 아침 점검, 목표 진척으로 나눌 수 있습니다. coordinator가 0188 이후 forward migration 번호를 예약해 native parent/round FK·guard, native contact schema·서비스/source binding·승인 증거, quiet defer·발송 guard, 기본 점검 설정을 분리합니다. 목표 진척은 기존 자료의 read model로 시작할 수 있습니다.

필요한 새 시험은 native 접수부터 실제 회차, latest-only·KST 날짜·중복, stop 경합과 active promise 0건, 승인 전 발송 0건, 승인 후 야간 발송 0건, 08시 이후 단일 발송, window 만료·중지·재시작, 정확한 직원 회신의 새 run, 기간 종료의 미검증 완료입니다. 기존 회차·연락·회신 PG 시험은 보존하며 새 native 경로를 따로 검증합니다.
