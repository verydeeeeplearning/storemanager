# PLAN68 Q03 로컬 인수 계획

사용자의 PLAN68 계속 구현 지시를 따라 Q03의 현재 로컬 인수 공백을 확인한다. 정본은 PLAN68C §6이며 K08-A만 M2 범위에 포함한다. K08-B/C와 새 승인·부모 중단·직원 응답은 M3에서 이어간다. 이 문서는 인수 통과 기록이 아니다.

## 현재 증거와 공백

| 인수 기준 | 기존 소스·시험 | 이번에 확인할 공백 |
|---|---|---|
| claim/run/link 절단 뒤 회복 | `test_manager_wakeup_recovery_pg.py`의 BaseException 절단, K04의 실제 `os._exit(137)` 메시지 복구 | wake 단계의 실제 별도 PID 종료, 새 프로세스·lease 회복 뒤 회차당 run 1개·결과 1개 |
| 두 worker 경합·오래된 lease | wake claims/recovery PG | 현 코드의 새 실행 결과와 키·원장 대조 |
| 중복·역순 source 사건 | source inbox와 margin entry PG | 같은 scope/인과 키, 부분 commit, current authority 결과 대조 |
| 브라우저를 닫은 뒤 입력 보완·재관찰 | source event tick PG. 일부 resolve 시험은 human attestation을 제거하는 seam 사용 | `/store/margin` 실제 입력과 BFF/API commit→새 사건→실제 tick→같은 case의 새 자료 판정을 브라우저와 독립적으로 대조. 자동 완료를 인수하지 않음 |
| 다음 확인 등록·worker 지연 | U05의 실제 manager E2E, 원장·heartbeat PG | 미등록·지연 성공 오인 없음, stale 사용자 화면의 충돌·새 액션 갱신 |
| full gate | 테스트 격리·label parity·기존 pnpm pin 오류를 진단해 보완 중 | 최신 고정 코드에서 전체 센서/웹/빌드/보안. KP 확장 DB는 02:11 UTC 사용자 승인 후 별도 합성 DB에서 22건 통과 |

## 진행 순서

1. U05 확장 PG·기존 중단/약속/aggregate·DB 격리를 단일 세션에서 확인한다. 직접 구현한 기능과 gate 판정을 분리해 기록한다.
2. Q03 wake hard-exit 검증 파일을 추가한다. 자식 프로세스의 지정 절단점에서만 `os._exit(137)`을 호출하며 다른 프로세스는 종료하지 않는다. before claim, after claim, after run commit, after link commit을 원장과 별도 읽기로 대조한다. 재개 시점은 lease 만료로 판정한다.
3. 기존 새 자료 경로를 실제 입력 UI와 연결한 M2 재관찰 시험을 추가한다. demo Gateway의 고정 날짜가 현재 날짜 입력 화면과 맞지 않는 문제는 개발용 시험 설정으로만 해소하고 기본 시연 계약은 유지한다. 고정 모델과 실제 source/tool 기록을 분리한다. 사람 확인 필요 조건을 제거하지 않는다.
4. 기존 Q03 관련 회귀를 묶어서 재실행하고 closure matrix를 작성한다. 시험이 발견한 앱 결함은 앱 코드에서 수정하고 실패 단언을 제거하지 않는다.
5. verify/simplify 검토, TESTING·실행 대장·M2 gate 기록을 갱신한다. 실제 model L2·실기 모바일·hosted/파일럿이 미검증이면 그 상태를 유지한다. 이후 K08-B/C, K09~K11과 관련 M3 UI로 이어간다.

## 경계

핵심 PG는 `127.0.0.1:55468/storeos_k05`, 브라우저 E2E는 같은 격리 서버의 별도 `storeos_dev_plan68_e2e`다. PG pytest는 한 세션만 실행한다. 기존 dev/live/qa DB·다른 프로젝트·env 파일은 사용하지 않는다. 추가 KP 자원은 사용자 승인(2026-10-05 02:11 UTC)을 받아 전용 loopback 55469의 합성 kp DB로 구성했다. AGE/vector 어댑터 시험 22건을 직접 통과했다. 다른 프로젝트의 DB나 컨테이너는 변경하지 않는다. 외부 공급자 효과와 실제 모델 비용·인증·배포는 이번 로컬 검증에서 발생시키지 않는다.

## 완료 기준

각 절단 위치에서 실제 PID의 exit 137, 회복 후 동일 occurrence와 단일 run·단일 결과, 현재 인가·중복 방지, UI 입력 commit과 source receipt·재조회 hash의 독립 대조가 기록되어야 한다. L0/L1 증거를 L2·고객 효과로 확장해 표시하지 않는다. 완성된 마진 조사 결과·자동 완료는 U09/K11의 M3 인수다.


## 2026-10-05 current 통합 checkpoint — 역사 본문 보존

As of `2026-10-05T14:44:14.366397+00:00`. Primary HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85` + 승인된 통합 delta; historical M3 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`. 이 추가 기록은 root/소유자의 실행 artifact를 읽어 연결하며 기존 본문·날짜·checkbox·실패/완료 이력을 다시 쓰지 않는다. 작성자 제품 실행0이다.

원래52/6/browser11 및 당시 환경·completion criteria는 historical baseline으로 보존한다. F1 [attention·K08 common isolation](../../../../evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json)은 owning29/related36, [worker liveness12](../../../../evidence/plan68-m3-pg/q03-liveness-k08-race-progress.json)는 actual12로 각각 exit0이다. F2 [F2 Phase1](../../../../evidence/plan68-m3-pg/q03-message-phase1-passed-result.json) owning39/related48, [F2 Phase2](../../../../evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json) new11/related151, [F2 Phase3](../../../../evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json) owning18/shared173/default producer·handoff·tick21도 각각 exit0이다. 서로 다른 run 숫자는 합산하지 않는다. Phase1/2 artifact의 후속 phase pending은 당시 이력이고, Phase3의 expired new/prior/preview는 final helper 이전 RLS/기존 source guard 거절이라 helper actual coverage로 확대하지 않는다. [G5-A actual1](../../../../evidence/plan68-q03-g5a-current/result.json)는 default60 lease·실제 B source→A claim wait 뒤 original generation1/run1/result1 인수다. arbitrary DB reversal/PITR, 모든 policy/source writer coherence와 last-check→commit TOCTOU는 별도 미완료다.

후속 contact clock은 [clock v1 실제21pass1fail](../../../../evidence/plan68-contact-clock-owning-unit.json)을 보존한 뒤 root session49230의 [contact clock v2 owning22](../../../../evidence/plan68-contact-clock-v2-owning-unit.json)에서 22passed/6.01초/exit0이다. [clock v2 test-only 적용](../../../../evidence/plan68-contact-clock-v2-primary-apply.json)의 v2는 test callback3줄·matcher38 보존 경계이며 제품/fixture expiry 변경0이다. 이는 owning 수리 인수이고 다음 전체 gate 통과가 아니다. K08-B/C broader lock/actual producer를 이 annotation으로 M2 core 범위에 추가하지 않는다.

[통합 full83857 최종 결과](../../../../evidence/plan68-integrated-current-full-web-failure/result.json)은 실제 exit1이다. 당시 source3005/digest `df6be10ac97219fb24988469d665704d71fe2de48fed11c1d32ccec493849b34`에서 backend10801passed/40skipped는 exit0, web2998passed/1failed/6skipped는 exit1이었다. [required47/expanded68 실제 node 결속](../../../../evidence/q03-current-backend-required-nodes-actual.json)의 base47/expanded68은 모두 실제 setup/call/teardown passed이며 전체 gate 승격과는 구분한다. 후속 source/test delta나 owning 수리 통과를 이 full의 통과로 바꾸지 않는다. 중간 literal full93943은 문서 링크4개 dangling citation 실패를 관측한 뒤 root가 중단했다. 실제 exit2/1failed1185passed31skipped/189.48초, 당시 frozen3007 변경0이며 통과가 아니다. [중단 및 링크4개 수리 기록](../../../../evidence/plan68-final-full-document-citation-repair.json)과 root가 통보한 owning sensor4passed/0.02초/exit0를 구분한다. Root는 네 TESTING evidence 링크만 고쳤으며 이를 제품 동작 수리나 전체 gate 통과로 바꾸지 않는다. [링크 수리 후 full79285 최종 결과](../../../../evidence/plan68-integrated-full-after-citation-repair-result.json)는 actual exit1이며 backend6failed/10842passed/40skipped/2365.19초로 종료했다. Frozen3007/digest `ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5` 변경0이다. [79285 node 결속 기록](../../../../evidence/q03-required-nodes-full79285-backend-failure-actual.json)의 required47/expanded68 개별 사례는 통과했으나 전체 backend 실패 때문에 metadata_valid/required_binding_complete는 false이고 gate 승격은 없다. Runner가 `DATABASE_URL`, `STOREOS_APP_DSN`, `STOREOS_SERVICE_DSN` 세 production DSN alias를 주입해 미구성 거절 시험에서 서비스를 실제 autowire한 환경 문제는 alias3만 제거했다. [환경 수리 owning6](../../../../evidence/plan68-unconfigured-owning-after-env-correction-result.json)는 root session85158 actual6passed/3.81초/exit0/변경0이다. 제품·시험은 바꾸지 않았고 검증용 합성 test profile과 실제 guard는 유지했다. [수정 runner](../../../../run_plan68_integrated_full_after_env_correction.py) SHA `51015f0e948218d25bff9c42d97c04dd46a539d67e1a50b82d2e8f2ae41cc8b1`로 같은 [동결3007](../../../../evidence/plan68-integrated-full-after-citation-repair-freeze.json)에서 새 literal full root session80891을 실행했다. [새 full 실행 기록](../../../../evidence/plan68-integrated-full-after-env-correction-result.json)의 started2026-10-05T14:37:45.367710+00:00, status running/exit null이며 최종 결과는 pending이다. Owning6을 전체 gate 통과나 미래 예상 통과로 바꾸지 않는다. G68-M2·task 완료·counts·holds는 유지한다.
