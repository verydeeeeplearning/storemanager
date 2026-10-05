# PLAN68 Q03 시간 경계 중간 체크포인트

2026-10-05 Mac mini, 기준 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`, 작업 브랜치 `codex/plan68-u05`의 미커밋 변경이다. PLAN68 전체·M2 gate 완료 기록이 아니다.

## 관측과 재현

이전 일반 hard-exit 시험에서 2건이 초기 맡김의 초안 생성 전에 실패했다. manager E2E 전체에서도 320px 재접수 1건이 실패했다. PostgreSQL 로그의 메시지는 `message run request requires current private claim/source`이며, SQL 함수가 직접 `40001`을 발생시킨 것이다. 그 일반 실패 시점의 어느 SQL 조건이 거짓이었는지는 저장된 로그만으로 확정하지 못했다. 이를 일반적인 serializable 동시 충돌이나 flake로 분류하지 않는다.

같은 전용 합성 PG에 준비 시각을 실제 워커보다 1초 앞·뒤로 주입한 시험은 2건 모두 RED였다. 앞선 시각은 위 SQL 오류를 재현했고, 뒤처진 시각은 새 메시지가 준비 시각보다 미래라는 도메인 검증에서 거절됐다. 별도로 미래 retry를 빠른 워커 시계로 조기 claim하는 시험은 processing SQL guard에서 RED였다. 이 결과는 시간 경계 결함의 통제된 재현이며, 과거 일반 실패 전체의 원인 확정은 아니다.

## 수정과 직접 확인한 범위

- PG private input은 원문·대상 조회와 잠금 뒤 DB 시간을 다시 읽어 claim·대화·내용·입력 TTL의 전체 만료를 확인한다. frozen 입력의 준비 시각과 digest는 그 DB 시각을 사용한다.
- frozen handoff 재사용과 interpretation 복원은 현재 source의 canonical 시각과 대조한다. SQL의 현재 owner·역할·generation·lease·내용·불변 run 결속 검증은 유지한다.
- PG claim의 due와 lease 길이는 잠금 뒤 DB 시간으로 판정한다. 미래 retry는 대기하며 빠른 워커 시계로 조기 claim하지 않는다.
- 기존 주입 미래 시각의 PG 만료 시험은 실제 1초 lease 만료로 바꾸고, 느린 워커 시각으로도 만료를 우회할 수 없음을 확인했다. 입력 TTL의 실제 만료 시험도 추가했다.
- 준비·입력·처리 3개 파일 52 passed, 29.41초다. 로그는 `/tmp/storemanager-q03-clock-fence-canonical.txt`다. 이전 51 passed 실행 뒤 더 단순한 DB 시간 계약과 실제 만료 시험으로 다시 확인한 숫자다.

heartbeat의 renew 선택과 complete/fail/result/conversation 기록에는 host 시각 경로가 남아 있다. 이번 변경을 PG processing 전체의 시계 차이 대응 완료로 해석하지 않는다. SQL은 최종 권한·lease 검증을 유지하지만 시계 차이 아래 진행 안정성은 후속 범위다.

## 다음 검증 순서

1. 현재 코드의 sleep 후 정책 철회·자료 만료, 실제 worker 종료 4곳과 다른 PID 복구를 정규 pytest로 묶어 확인한다. 보조 진단 플러그인은 사용하지 않는다.
2. 별도 `storeos_dev_plan68_e2e` DB에서 manager 브라우저 전체를 재시도 0으로 확인한다. 320px 흐름, 중지·다른 탭 409, 실제 margin 입력 성공·부분 실패의 원천/receipt/재조회 대조를 포함한다.
3. 독립 review와 정적 오류를 처리한 뒤 src/runtime digest를 고정하고 `verify:full`을 새로 실행한다. 실패한 이전 full run이나 일부 파일 통과를 전체 통과로 바꾸어 기록하지 않는다.
4. 로그·manifest·TESTING·실행 대장에 실제 결과와 남은 게이트를 기록한다. K08-B Case 필드의 순수 충돌 판단은 별도 파일에서 병렬 진행했으며, DB·서비스·공유 파일은 사용하지 않았다.

## 외부 게이트

실 모델 L2·실기 모바일·3D 자산 검수·직원 채널 활성화·음성 공급자·LAB·hosted 배포·고객 파일럿은 미검증이며 기존 승인 보류를 유지한다. 로컬 고정 모델과 합성 DB 통과로 이 게이트를 대체하지 않는다.

## 이후 직접 관측한 체크포인트

sleep 후 정책 철회·자료 만료와 실제 종료 4곳/다른 PID 회복 묶음은 6 passed, 50.00초다. manager 브라우저 전체는 11 passed, 재시도 0이다. 앞의 검증 순서 1·2의 owning 결과이며 M2 전체 판정은 아니다.

새 full 실행은 실패 관측과 독립 review의 연결 환경 수리 항목 때문에 소유 pytest에 SIGINT를 보내 진단으로 보존했다. exit 2, 2 failed, 2423 passed, 36 skipped다. 두 실패는 시연 tick의 composition patch target과 영업일 env 템플릿 누락이며, 정의 모듈 import/patch·템플릿 보완 뒤 관련 Python 43건이 통과했다. TS child 환경 회귀 8건도 통과했다. 그 실행 동안 frozen 2904 파일의 hash 변경은 0이다. `/tmp/storemanager-plan68-verify-full-clean.txt`는 통과 로그가 아니다.

manager E2E의 seed/fixture/tick 자식은 libpq 서비스·options 상속을 삭제하고 4개 DSN을 검증된 전용 합성 DB로 설정한다. Playwright가 env를 재상속하는 API 경로는 E2E 전용 Python launcher에서 production·DSN을 먼저 거절하고 삭제/설정한다. 일반 demo script와 운영 연결 프로필은 바꾸지 않는다. 가짜 서비스 설정을 주입한 manager 전체와 새 full gate는 별도로 확인한다.

04:18 UTC 후속: 재사용한 E2E DB의 quota100/100은 진단 DB 이름으로 보존했다. 새 전용 합성 DB에서 같은 quota100과 가짜 libpq service 환경으로 manager 전체11 passed, 1.3분, 재시도0이다. 현재2905코드 파일을 고정한 새 `verify:full`을 `/tmp/storemanager-plan68-verify-full-final.txt`에 실행 중이며 최종 결과는 아직 없다.


05:14 UTC 후속 검증: 두 번째 full은 backend9failed9975passed40skipped로 종료(exit1)했으며 이후 단계는 실행되지 않았다. Bash3.2/label/정확 DB 센서/fixture import shadow 수리는 owning128 passed다. 별도 verify:web는2870passed6skipped/mobile61/mock7/type/OpenAPI current/lint0errors33warnings로 exit0이다. 추가로 해석 저장 adapter의 host authoring clock ±1초 RED2건을 재현했다. source/run 잠금 검증과 원래 replay 조회 뒤 DB 시각으로 최초 checkpoint를 저장하여 관련 PG5파일70passed1warning/exit0을 확인했다. SQL/초기 claim/source/run/digest/expiry를 완화하지 않았다. 최초 full사건의 정확한 SQL predicate는 로그 조회가 자동review에서 거절돼 미확정이다. 현재 static은 실제 lock/Ruff/format1896/mypy734 통과다. 변경된 runtime의 manager E2E와 새 full gate 결과는 별도로 기록한다.

2026-10-05T05:54:22.164221+00:00: 코드2925파일 hash변경0이다. 전체 gate51498은 exit1, backend2failed/9989passed/40skipped다. Root가 추가한 PYTEST_ADDOPTS=-v가 nested collection의 node-id 형식을 바꿔 count sensor가 0으로 읽었다. 동일 code에서 해당 env를 제거한 owning3passed/1.24s/exit0이다. 원래9실패는 이번에 재현되지 않았고 web/build/security는 short-circuit되어 full 통과를 선언하지 않는다. 표준 env의 literal full을 이어간다. M3 U08 관련104passed/typecheck exit0/scoped lint exit0·warning1이며 PG/browser는 미검증이다.

2026-10-05T06:36:15.503556+00:00: 표준 환경 full71326은 exit1, backend 1 failed/9990 passed/40 skipped/10 warnings/1903.42s로 종료했다. 유일 실패는 governance 반환 파일의 source drift가 Conflict를 일으키지 않은 것이다. static은 통과했고 root2925 파일 hash변경은 0이다. 후속 web/build/security는 실행되지 않았으며 전체 게이트 통과가 아니다. M3 별도 worktree는 K08-B109+경계7, K08-C93/API87, K09관련185, U08backend33/web111 단위 검증을 마쳤다. M3 PG/browser 실행은0이고 migration0155~0157은 미적용이다. 현재 guard/producer 연결과 UI 인수가 남는다. 완료2/진행16/대기30/검증1을 유지하며 새 완료나 커밋을 선언하지 않는다. 외부 배포/push/PR/인증/운영설정/유료모델/외부발송 보류를 유지한다.


2026-10-05T07:38:54.866856+00:00 최신 전체 게이트: 실제 literal `pnpm run verify:full` session38879 exit0이다. Backend9991/40skip,web2870/6skip,security1184(부분집합),static1896/mypy734,모바일61/mock7,타입/OpenAPI/Next build 통과다. 최신 manager browser11/retries0도 별도로 통과했다. 제품·시험 코드 변화0이고 빌드 생성 next-env 경로1만 바뀌었다. 정확한 로그 SHA·환경 플래그·정리 경고·미완료 범위는 `q03-full-gate-20261005-macmini.md`에 있다. awaiting_impl collection은10031deselected/0selected/exit5이며 미구현 마커 인벤토리0을 뜻한다. U05/Q03 전체 인수와 M2 게이트 판정은 별도 독립 기준 감사로 확인한다. 진행19/완료2/대기27/검증1이며 새 완료는 없다.


2026-10-05T08:37:05.286432+00:00 M3 전용 합성 DB 후속 인수: attention 최초 PG28pass1fail(child ConnectionInfo.dsn의 password 생략 시험오류) 뒤 exact fixture DSN을 child env로 공급하고 current_user app를 확인하여 owning29pass25.87s/exit0, 기존 Q03 영향6files36pass159.67s/exit0이다. default3/60 durable pre-handover admission, 재시작/hard-exit137/budget소진 active미결/정상due 유한진행/현재basis·원runfact 인수를 지원한다. liveness PG12pass11.74s/exit0은 별도다. source/SQL 핵심 수리의 독립검토와 F2 lease/settlement clock은 진행 중이며 현재 M3 full/browser 미실행, M2 full0만 보존한다. M2gate나 task 완료는 올리지 않는다. 실제 log SHA와 source digest는 task-4/evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json이다.


## 2026-10-05 current 통합 checkpoint — 역사 본문 보존

As of `2026-10-05T14:44:14.366397+00:00`. Primary HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85` + 승인된 통합 delta; historical M3 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`. 이 추가 기록은 root/소유자의 실행 artifact를 읽어 연결하며 기존 본문·날짜·checkbox·실패/완료 이력을 다시 쓰지 않는다. 작성자 제품 실행0이다.

F1 [attention·K08 common isolation](../../../../evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json)은 owning29/related36, [worker liveness12](../../../../evidence/plan68-m3-pg/q03-liveness-k08-race-progress.json)는 actual12로 각각 exit0이다. F2 [F2 Phase1](../../../../evidence/plan68-m3-pg/q03-message-phase1-passed-result.json) owning39/related48, [F2 Phase2](../../../../evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json) new11/related151, [F2 Phase3](../../../../evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json) owning18/shared173/default producer·handoff·tick21도 각각 exit0이다. 서로 다른 run 숫자는 합산하지 않는다. Phase1/2 artifact의 후속 phase pending은 당시 이력이고, Phase3의 expired new/prior/preview는 final helper 이전 RLS/기존 source guard 거절이라 helper actual coverage로 확대하지 않는다. [G5-A actual1](../../../../evidence/plan68-q03-g5a-current/result.json)는 default60 lease·실제 B source→A claim wait 뒤 original generation1/run1/result1 인수다. arbitrary DB reversal/PITR, 모든 policy/source writer coherence와 last-check→commit TOCTOU는 별도 미완료다.

과거 full38879 exit0와 통합73789 backend11fail의 이력은 그대로 둔다. [current manager11](../../../../evidence/plan68-integrated-browser/manager-11-result.json)11pass, [critical v3five/v4S4one 구분](../../../../evidence/plan68-integrated-browser/m3-v4-s4/result.json)의 v3five+v4S4one, [직원 검토 요청 browser actual1](../../../../evidence/plan68-u08-browser-actual-result.json)1pass/8.5초/retry0는 별도 실행이며 단일 combined pass로 표기하지 않는다. 후속 contact clock은 [clock v1 실제21pass1fail](../../../../evidence/plan68-contact-clock-owning-unit.json)을 보존한 뒤 root session49230의 [contact clock v2 owning22](../../../../evidence/plan68-contact-clock-v2-owning-unit.json)에서 22passed/6.01초/exit0이다. [clock v2 test-only 적용](../../../../evidence/plan68-contact-clock-v2-primary-apply.json)의 v2는 test callback3줄·matcher38 보존 경계이며 제품/fixture expiry 변경0이다. 이는 owning 수리 인수이고 다음 전체 gate 통과가 아니다.

[통합 full83857 최종 결과](../../../../evidence/plan68-integrated-current-full-web-failure/result.json)은 실제 exit1이다. 당시 source3005/digest `df6be10ac97219fb24988469d665704d71fe2de48fed11c1d32ccec493849b34`에서 backend10801passed/40skipped는 exit0, web2998passed/1failed/6skipped는 exit1이었다. [required47/expanded68 실제 node 결속](../../../../evidence/q03-current-backend-required-nodes-actual.json)의 base47/expanded68은 모두 실제 setup/call/teardown passed이며 전체 gate 승격과는 구분한다. 후속 source/test delta나 owning 수리 통과를 이 full의 통과로 바꾸지 않는다. 중간 literal full93943은 문서 링크4개 dangling citation 실패를 관측한 뒤 root가 중단했다. 실제 exit2/1failed1185passed31skipped/189.48초, 당시 frozen3007 변경0이며 통과가 아니다. [중단 및 링크4개 수리 기록](../../../../evidence/plan68-final-full-document-citation-repair.json)과 root가 통보한 owning sensor4passed/0.02초/exit0를 구분한다. Root는 네 TESTING evidence 링크만 고쳤으며 이를 제품 동작 수리나 전체 gate 통과로 바꾸지 않는다. [링크 수리 후 full79285 최종 결과](../../../../evidence/plan68-integrated-full-after-citation-repair-result.json)는 actual exit1이며 backend6failed/10842passed/40skipped/2365.19초로 종료했다. Frozen3007/digest `ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5` 변경0이다. [79285 node 결속 기록](../../../../evidence/q03-required-nodes-full79285-backend-failure-actual.json)의 required47/expanded68 개별 사례는 통과했으나 전체 backend 실패 때문에 metadata_valid/required_binding_complete는 false이고 gate 승격은 없다. Runner가 `DATABASE_URL`, `STOREOS_APP_DSN`, `STOREOS_SERVICE_DSN` 세 production DSN alias를 주입해 미구성 거절 시험에서 서비스를 실제 autowire한 환경 문제는 alias3만 제거했다. [환경 수리 owning6](../../../../evidence/plan68-unconfigured-owning-after-env-correction-result.json)는 root session85158 actual6passed/3.81초/exit0/변경0이다. 제품·시험은 바꾸지 않았고 검증용 합성 test profile과 실제 guard는 유지했다. [수정 runner](../../../../run_plan68_integrated_full_after_env_correction.py) SHA `51015f0e948218d25bff9c42d97c04dd46a539d67e1a50b82d2e8f2ae41cc8b1`로 같은 [동결3007](../../../../evidence/plan68-integrated-full-after-citation-repair-freeze.json)에서 새 literal full root session80891을 실행했다. [새 full 실행 기록](../../../../evidence/plan68-integrated-full-after-env-correction-result.json)의 started2026-10-05T14:37:45.367710+00:00, status running/exit null이며 최종 결과는 pending이다. Owning6을 전체 gate 통과나 미래 예상 통과로 바꾸지 않는다. G68-M2·task 완료·counts·holds는 유지한다.
