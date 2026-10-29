> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN_66 구현 인계 — 2026-09-09

> **2026-09-10 정정:** 이 문서 아래의 로컬 완료·외부 검증만 잔여라는 표현은 [완료 주장 감사](completion-claim-audit.md)로 정정한다. 17개 완료 판정을 철회했고, 기존 제품 caller 미연결과 파기 효과 미검증 등 구현 작업이 남아 있다. 과거 테스트 수치는 당시 국소 증거이며 최신 변경 전체 회귀 결과가 아니다.

전체 목표는 [PLAN_66](../../plans/PLAN_66_franchise_b2b_commercial_readiness.md)의 **45개 작업·8개 출시 게이트**다. 현재 변경 묶음으로 범위를 축소하지 않는다. 2026-09-10 감사 후 native goal을 재개하여 실제 연결·정합성 결함을 수리 중이다. 현재 보강 범위와 추가 발견은 [수정 검증 기록](repair-verification-20260910.md)을 따른다. 과거의 “실행 중인 에이전트 없음”은 감사 당시의 상태이며 현재 진행 상황을 뜻하지 않는다.

## 이전 실행 증거 — 현재 소스 전체 통과 판정 아님

- 이전 전체 백엔드 실행 `2465`는 **7,169 passed / 9 failed / 34 errors / 50 skipped**로 종료했다. 실패는 checkpoint 격리·stale test double·Knowledge Plane fresh DB 선행 조건으로 분류해 국소 수정했고, 해당 7개 회귀는 `backend-seven-repair-final.xml`에서 **7 passed**로 재검증했다.
- 이후 PG 실행은 전부 순차로 진행했다. `bil02-pg-final.xml` 29 passed, `pos02-pg-final.xml` 13 passed, `iam02-role-claim-final.xml` 33 passed, `claim-sync-multiprojection-final.xml` 7 passed, `retry-fairness-final.xml` 12 passed다.
- marker 보정 후 최종 clean-full `backend-final-clean.xml`은 **7,471 passed / 40 skipped / 9 warnings**, JUnit `failures=0, errors=0`이다. warnings는 psycopg_pool destructor cleanup에서 발생한 기존 logging warning이며 pytest 실패가 아니다.
- 웹 전체 Vitest는 **2,288 passed / 5 skipped**, typecheck·lint·OpenAPI drift check가 통과했다. `web-unit-final.log`와 각 결과 로그가 정본이다.
- 전체 `pnpm run verify:static`는 기존 별도 주문앱 문서의 `build_report.py` E501 **25건**으로 중단됐다. 해당 미추적 디렉터리는 수정하지 않았다. 이번 프로그램 범위 `ruff check src test scripts`, format 1,516파일, configured mypy 588소스는 통과했다. 전체 명령 성공과 구분한다.

## 구현과 증거

작업 상태 정본은 [implementation-status.json](implementation-status.json), 누적 로그는 [execution-log.jsonl](execution-log.jsonl)다. 2026-09-10 완료 주장 감사에서 17개 완료 판정을 철회했다. 아래 표는 작성했던 코드와 과거 국소 실행 범위의 기록이며, 작업별 전체 수용 조건의 완료를 뜻하지 않는다.

| 영역 | 현재 변경 | 실제 증거와 남은 확인 |
|---|---|---|
| QA | JUnit 최악 결과 집계, 25개 발견 분류 | root 36 passed, 독립 승인, 관련 정적 검사. 분류 JSON은 runtime readiness schema가 아니다 |
| POS | POS-01의 정확한 정수·행/합계 대사와 POS-02의 v2 signed envelope·legacy 전환 차단, POS-04 append-only 대사 | POS-01 PG 19 passed, POS-02 PG 13 passed, POS-04 PG 6 passed, normalization unit 21·security/migration unit 통과 | 외부 POS 업체 계약·실 서명 알고리즘·취소/반품·보존/반환 runbook은 D66-02/07 및 GOV에 남음 |
| RUN | 동기 checkpoint, 공개 pinned checkpoint 조회, 실패 격리·outer retry/backoff·fairness, canonical 승인/nonce ack | 7-case repair 7 passed, outer retry/fairness PG 12 passed, final clean-full 7,471 passed/40 skipped | 운영 처리창/SLO·외부 효과·독립 최종 검토 증거 필요 |
| IAM | 소속 종료·역할 변경·중복 grant 보호·user-scope claim projection·초대 수락 token refresh | role/claim PG 33 + multiprojection 7 passed, member-role live 3 passed, web full 2,288 passed | 실제 Identity Platform/Supabase 왕복과 CS 인수, 실 초대 accept refresh는 staging 증거 필요 |
| BIL | F05/F06 entitlement enforcement, BIL-02 subscription operation ledger, BIL-03 recurring ledger, BIL-04 policy/roster snapshot | grants PG 24 passed, BIL-02/onboarding PG 29 passed, BIL-03 PG 9 passed, BIL-04 PG 3 passed, 관련 unit·static 통과 | 실제 결제 provider·가격/세금·반복 charge 활성화·환불/credit은 D66-03 정책과 외부 staging에 남음 |
| BUD | run/runless 공통 tenant·KST 월 예산 reservation, atomic cap admission, UNKNOWN reconciliation queue, immutable 계약 원가표 | `bud01-pg-final.xml` 28 passed, BUD-02 shared bundle 32 passed, BUD-03 shared PG 3·pure unit 6 passed, ruff/format/mypy 통과 | 실제 provider/customer invoice·settlement, 승인 labor rate/timesheet, pilot contribution margin은 REL-03에 남음 |
| OBS | 자체 호스팅 Langfuse OSS key/secret 분리와 버전 고정 compose·production secret map | `obs01-02-focused.xml` 21 passed, compose config·terraform fmt 통과 | 실제 stack 수신·조회·키 회전·retention·backup/restore는 OBS-03/04 외부 staging에 남음 |
| OBS-03/04 | accepted/received/query_verified synthetic delivery probe, redacted evidence, rotation/retention/permission/backup/upgrade runbook | `.omx/plan66/obs03-04-focused.xml` 21 passed, ruff/format/mypy 통과 | 실제 OSS project key·OTLP/query·폐기·storage restore·upgrade는 external staging/operator evidence |
| DEP | API·tick worker 동일 digest/runtime manifest 후보, worker URL Scheduler/tick, API·worker·Scheduler rollback snapshot; web rollback finalizer | DEP focused deployment 47 passed + GitHub variable coverage 7 passed, web rollback 6 passed including fake gcloud success/failure, YAML parse·bash -n·ruff/format/mypy 통과 | 실제 GCP candidate/traffic switch·IAM·Secret Manager·staging 복원시간은 아직 외부 증거 |
| GOV | 동의 history/projection, store offboarding manifest/write fence, purge legal hold/reconciliation/tombstone | GOV integration 4 passed, pure/API unit 7 passed, migration `0117_governance_lifecycle.sql`, ruff/mypy 통과 | 법무 승인 문안·보존기간과 외부 object/KP/trace/backup 물리 파기·복원 후 재삭제는 PRIV/SRE 외부 증거 |
| SUP | 역할 기반 지원 수신·사건번호·durable lifecycle·append-only event/message·CS handoff | SUP integration 2 passed, support-inquiry web unit 21 passed, migration `0118_support_inquiry_lifecycle.sql` | 실제 티켓 receiver·on-call·응답 SLO·외부 escalation은 D66-08/CS sign-off |

런타임 마지막 분리 PG 결과는 `.omx/plan66/runtime-recovery-final-pg.xml`이다. 이전 runtime 18 + IAM 50 = **68 passed**는 `.omx/plan66/runtime-iam-pg.xml`이며, 마지막 두 pending-write marker 경계 및 시작 경계의 완성 증거로 재사용하지 않는다.

### 런타임의 중요한 계약

`AgentGraphDriver._checkpoint_state`는 `next=()`·잔존 tasks가 있는 모호한 결과를 `snapshot.config`의 checkpoint ID로 **공개 `get_state` 재조회**한다. invoke에는 그 ID를 넣지 않고 원래 최신 config를 사용한다. 이렇게 성공한 노드의 결과·이전 ERROR/INTERRUPT·시작 작업의 저장 경계를 framework가 정산하며, 자체 pending-write 파서를 만들지 않는다.

실제 task가 없는 완료 checkpoint 이후 canonical 승인/outbox를 다시 검증하고 nonce를 소비한 다음 queue 완료 CAS를 허용한다. ack 전/후 응답 유실도 완료 노드를 다시 실행하지 않는다. 손상되어 복구할 입력이 없는 경우는 재시드·무한 재시도 대신 FAILED로 종결한다.

`PostgresApprovalResumeAcknowledger`는 read-only `prepare`와 명시적 `acknowledge`를 제공한다. 기존 `decision_for_run`은 읽기 전용이다. nonce UNIQUE 충돌은 tenant/run/approval/nonce/consumed_at의 동일 결속이 확인된 경우에만 멱등 성공이다.

고아 회복은 기존 만료 sweeper의 제한된 추가 scan이다. 기존 승인 0행·오래된 waiting·live·stop 없음·유효 lease 없음만 재큐잉하며 승인이나 nonce를 만들지 않는다. lease 판단은 **DB now()**를 사용한다. scan 성능 및 더 넓은 반복 실패/기아는 RUN-03의 후속이다.

### IAM의 남은 범위

현재 구현은 `POST /v1/control/members/{membership_id}/end`·`.../role`과 웹 종료/역할 변경 흐름이다. IAM-02는 DB authority에서 active grant를 고르고 provider subject를 user-scope 진입에서 갱신하는 경계를 구현했지만, IAM-03의 조직 범위와 실제 provider 왕복은 완료가 아니다.

Owner는 tenant-wide, manager는 자기 매장의 staff만 종료한다. 동일 권한 중복행을 함께 회수하며 다른 매장·다른 권한은 보존한다. 종료·초대 발급·수락은 tenant lifecycle lock으로 직렬화한다. 종료 기록이 없는 과거 inactive 행의 재활성화는 임의 허용하지 않는다.

웹 검사는 `/api/members/.../end`의 Origin·JSON 가드까지 포함한다. 실제 GCP/custom proxy의 Host 보존은 외부 증거로 남는다. 최종 CSS는 실재하는 `button primary/secondary`, `field`, `decision-actions`를 사용한다. 센서 allowlist를 늘리지 않았다.

## 로컬 환경의 보존

- `storeos-db`는 localhost:5433에서 실행 중이다. pytest는 `storeos`, live E2E는 `storeos_live`다. PG 테스트에는 `STOREOS_REQUIRE_PG=1`을 설정했고 `.env`를 로드하지 않았다.
- 기존 `storeos_live`는 93개 migration ledger 중 내용/줄바꿈 checksum 불일치가 있었다. 접속 세션 0을 확인한 뒤 **DB 전체를 `storeos_live_plan66_preserved_20260909`로 보존**했고, 새 `storeos_live`에 107 migration·checkpoint RLS·합성 시드를 적용했다. 삭제한 DB는 없다. `.omx/plan66/live-db-isolation.json`에 기록했다.
- 기존 `storeos_dev`와 로컬 8080 API는 변경·종료하지 않았다. live 하네스의 3100/8100 서버는 테스트가 소유한다.
- `제거된 고객 자료`는 별도 작업이다. 전체 정적 검사 오류를 지우기 위해 변경하지 않는다.
- 실제 GCP rollout·시크릿 회전·LAB 전문가 서명의 기존 보류는 유지한다. 로컬 검증을 외부 증거로 올리지 않는다.

## 2026-09-10 로컬 구현 증거

- BUD-02는 `model_budget_reconciliation_queue`에 provider/settlement UNKNOWN을 남기고 원래 KST 월·run/runless 원장에 exactly-once로 정산한다. 공유 PG 번들 32건과 focused commercial unit 41건이 통과했다.
- BIL-03은 opaque commercial reference를 고정한 recurring charge ledger와 worker lease/query-first recovery를 연결했다. 공유 PG 9건과 focused commercial unit 41건이 통과했다. 숫자 가격·세금·환불·credit은 의도적으로 BIL-04에 남겼다.
- POS-04는 `create_app`에 서비스 builder/router를 연결하고, 원본 webhook/sales를 수정하지 않는 backfill·correction 원장과 read model을 추가했다. 공유 PG 6건이 통과했다. append-only 테이블에서 `FOR UPDATE` 권한 요구를 피하기 위해 기존 작업 조회는 plain SELECT와 tenant/idempotency key별 transaction advisory lock을 사용한다.
- DEP-02/03은 API와 tick worker를 같은 immutable digest·`SERVICE_VERSION`·runtime manifest 후보로 함께 만들고 Scheduler/active `/tick`를 worker URL에 결속했다. worker `internal` ingress의 candidate/active route는 scheduler OIDC를 사용하는 같은 VPC 임시 Job(`scripts/checks/smoke_worker_route.py`)에서 확인하고 EXIT trap으로 정리한다. backend snapshot/restore는 두 서비스의 traffic/IAM/revision과 Scheduler를 보존하며, web workflow는 후보 전 snapshot과 실패·취소 finalizer를 실행한다. `test_release_target_reachability.py` 포함 배포 focused 48건과 `test_web_rollback_paths.py` 6건(제한된 jq shim을 사용하는 fake gcloud success/failure)이 통과했다.

## 바로 다음 순서

1. [완료 주장 감사](completion-claim-audit.md)의 코드 공백부터 재현한다. 동의의 기존 제품 경로, 파기 효과 없는 완료 기록, 반복 청구 caller, 배부 version 불일치를 우선 확인한다.
2. 제품 경로별 최소 수정과 회귀를 끝낸다. helper 추가만으로 수용 조건을 충족했다고 보고하지 않는다.
3. SUP의 본사 지원 담당 경로와 HQ/IMP의 본사 도입·업무 흐름을 연결하고 브라우저/API/저장을 함께 검증한다.
4. OBS probe를 후보 검증에 연결하고 배포의 필수 Job·snapshot·복구 범위를 확인한다. 실제 staging provider/인증/Langfuse/GCP 인수는 계획의 외부 조건에 따른다.
5. 새 migration과 전체 변경이 안정된 뒤 최신 영향/전체 회귀를 실행한다. 이전 전체 테스트 통과 수치로 현재 변경을 승인하지 않는다.
6. PLAN_66의 AT와 출시 게이트가 요구하는 증거를 모아 판정한다. 국소 시험·문서만으로 게이트를 닫지 않는다.

## 다음 구현을 위한 조사 결과

### RUN-03

`run_tick`은 driver 예외 시 현재 lease를 반납하고 rethrow하므로 같은 tenant의 후속 매장과 마지막 outbox 처리가 생략된다. `claim_due`는 created_at 순이며 release는 즉시 다시 claim 가능하다. outer tenant loop는 다른 tenant를 계속하지만 실패한 TickReport가 없어 실제 driven 집계도 빠질 수 있다.

기존 exclude_run_ids·lease/version/stop CAS·FAILED 상태·graph_checkpoints를 재사용한다. graph_runs에 내구 retry_count/not-before는 없고, RetryPolicy/FailureEnvelope는 현재 node 계약이다. 작은 additive migration과 fenced 실패 기록·backoff 메서드가 후보이며, exception 문자열로 분류하지 않는다. `updated_at`은 heartbeat에도 바뀌므로 실제 진행 시각이 아니다. 일반 claim/orphan용 인덱스 추가는 EXPLAIN·분포 확인 후 판단한다.

### BIL-01

현재 자격은 STORE_ACTIVE + PAYMENT_ACTIVE이며 plan_ref는 불투명 참조, next_billing_at은 표시값이다. 가격/등급/유료 만료일로 임의 해석하지 않는다. finance의 `_require_access`만 수정하면 부족하다: 네 manual writer, 관측 replay/case projection, `rate_rows`의 대화 내부 호출도 같은 transaction의 자격 검사가 필요하다.

AccountRole과 API 역할은 다르므로 기존 전체 feature gate를 그대로 호출해 manager/auditor 권한까지 바꾸지 않는다. 매장·결제 단계만 재사용하고 현재 RBAC는 보존한다. app은 billing_subscriptions SELECT만 가능하므로 row lock을 위해 UPDATE 권한을 넓히지 않는다. 취소 경합·유예·보존 조회/반출 정책은 BIL-02와 D66-03/07의 범위를 구분한다. 결제 복구·등록·해지 API에 유료 가드를 걸지 않는다.
