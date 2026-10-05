# PLAN68 K08-C 초안 교정과 명시 채택 구현 계획

상태는 설계와 독립 계약 준비다. 사용자 지시의 PLAN68 전체 로컬 계속 범위에 속하며 production 구현·M3 통과 기록이 아니다. U05/Q03의 전체 게이트 동안 src/test/runtime을 동결한다. 이 문서의 안을 production으로 옮기기 전에 아래 owning RED를 작성한다. 외부 모델·발송·principal 설정·배포 보류를 유지한다.

## 현재 결론과 근거

첫 production 범위는 **교정 메시지가 기존 live intake를 통해 자기 immutable v1 candidate와 자기 producer run을 만들고, 별도 논리 계열의 최신 후보를 사람이 CAS 채택하는 방식**을 추천한다. 원래 draft/publication/decision의 바이트와 provenance를 보존할 수 있다. 논리 계열 버전과 실제 candidate draft 버전은 다른 값이다. 이 추천은 기존 입력이 부분 교정의 문맥을 처리한다고 가정하지 않는다.

- `manager_intent_repository.py`는 initial claim에서 version 1만 발행한다. `0140_manager_intent_pipeline.sql`의 initial claim·immutable source binding을 완화하지 않는다.
- `ManagerIntentDraft`는 basis 시각을 자신의 created_at까지로 제한한다. 최초 draft에 뒤늦은 basis만 더하는 방식은 허용되지 않는다.
- `manager_intent_acceptance_repository.py:_accept_item`은 publication의 initial decision을 읽고, SQL acceptance는 decision과 draft version의 일치를 요구한다.
- `manager_run_producer.py`와 accepted handoff SQL은 run의 `manager_draft_preview_hash`를 고정한다. 기존 run에 새 preview를 덧씌우지 않는다.
- private draft의 명시 채택은 Case decision head 선택이나 외부 효과 승인이 아니다. K09의 기존 승인/outbox 경계가 따로 필요하다.

예를 들어 논리 버전1은 `candidate A / 실제 draft v1 / hash A`, 논리 버전2는 `candidate B / 실제 draft v1 / hash B`다. 기존 confirm에는 B의 실제 버전1과 hash B를 보낸다. 논리 버전2를 기존 confirm의 draft_version2로 보내지 않는다.

## 첫 작은 범위

아직 접수하거나 제외하지 않은 private TASK 항목 하나를 수정한다. owner·conversation·매장·feature·target·정책 범위는 확대하지 않는다. 형제 항목은 바꾸지 않는다. 이미 접수한 업무의 변경은 기존 Case/Responsibility writer와 K08-B/K09가 소유하며 이 경로로 다시 열지 않는다.

첫 교정은 매장·날짜·대상·목표가 명확한 새 입력 또는 현재 검토 material의 제한된 구조화 변경으로 준비한다. 부분 발화나 대명사의 의미를 기존 pipeline이 복원한다고 약속하지 않는다. 구조화 변경을 새 메시지로 만들 때도 현재 원본·교정 source·권한·head/hash를 서버에서 검증하고, 정제된 업무 요약과 실제 변경만 private message에 저장한다. 모델 호출은 DB transaction 밖에서 기존 gateway와 ToolStrategy를 사용한다. 원문·개인 사유를 새 감사 원장에 복사하지 않는다.

## 포트와 저장 경계

1. 논리 계열의 원본·owner·conversation·item·고정 만료시각과 immutable candidate link를 저장한다. 각 link는 실제 draft ID/version/hash와 source message/content witness, 자기 initial decision/run을 가리킨다. 기존 draft 테이블의 일반 UPDATE 권한을 열지 않는다.
   교정 source는 처리 전에 exact family/head/hash와 prepared content witness에 예약한다. 새 user message·processing row·예약의 공개는 원자적이어야 한다. 기존 append를 끝낸 뒤 예약을 추가하거나, 공개된 candidate를 나중에 family에 붙이는 방식은 허용하지 않는다. reserved source의 최초 candidate publication과 family link도 같은 transaction에서 저장한다. 별도 저장 사이에 no-family direct confirm 창이 없어야 한다. 원본 confirm이 예약 도중 terminal로 이겼다면 publication/link 전체를 거절하거나 별도 계약의 명시 무효 후보로 종결한다.
2. 사람의 명시 채택은 expected 논리 버전·현재 candidate ID/hash·선택 candidate ID/hash·계열 preview hash·멱등키에 결속한다. immutable adoption/history/receipt와 좁은 head CAS를 같은 transaction에서 저장한다. candidate 준비만으로 head를 바꾸지 않는다.
3. 현재 human membership/owner/full conversation stores와 원본·교정의 현재 readable refs/hash/sequence/retention을 lock 뒤 DB 시각으로 재검증한다. candidate는 동일 매장·feature·target·정책 범위 안에 있어야 한다. source 또는 정책이 바뀌면 새 후보/검토가 필요하다.
4. 만료는 original family·conversation·원본·교정·candidate의 현재 만료시각 중 최솟값이다. 새 교정이나 재시도로 private 보존기간을 늘리지 않는다. 논리 계열의 private history와 operational acceptance history는 보존 계약이 다르다.
5. 현재 confirm/dismiss의 공통 fence는 `PostgresManagerIntentAcceptanceRepository._fence`의 tenant-local `:intent-confirm` advisory lock이다. correlation lock만 공유해서는 이 경계를 대체하지 못한다. family 준비·reserved source publication·adopt·confirm·dismiss가 이 fence와 conversation/processing/target lock을 일관된 순서로 얻도록 한다. 현재 `_publish`는 conversation/processing을 먼저 잠그므로 뒤에서 tenant fence를 추가하면 역순 deadlock이 가능하다. 실제 호출 경계와 membership 잠금까지 확인한 뒤 순서를 확정하며, 모델 호출은 계속 잠금 밖이다. family가 아직 없는 original/candidate의 confirm과 family 생성도 경합한다. 잠금 안에서 연결·source·terminal을 다시 읽고 여러 항목의 순서를 고정한다.
6. 모든 기존 confirm/dismiss 진입점에서 superseded candidate의 신규 쓰기를 거절한다. API URL이나 source별 조회를 우회해 old ID를 호출해도 current family head를 검증한다. UI 버튼만 숨기는 변경으로 완료하지 않는다. accepted/dismissed family의 새 채택도 거절한다.
7. 이미 성공한 동일 명령의 receipt는 기존 현재 권한과 operational retention 계약으로 재조회할 수 있다. private TTL이 끝났다는 이유로 정당한 acceptance receipt를 없애거나 과거 receipt 재생으로 head를 되감지 않는다. 신규 쓰기와 과거 receipt 읽기를 구분한다.
8. operational acceptance에 선택한 논리 버전과 candidate/hash의 provenance를 보존한다. private family purge가 기존 accepted snapshot/Case/승인/완료 이력을 cascade 삭제하지 않도록 FK·tombstone·K15 purge 순서를 함께 검증한다.

현재 마지막 migration은0154다. forward migration0155를 사용하기 직전에 목록을 다시 확인한다. 신규 RLS/writer/proof의 정확한 범위는 owning PG RED로 확정하며 app 일반 UPDATE나 superuser 우회를 사용하지 않는다.

## 화면과 롤백

원래 항목 ID와 source별 과거 이력은 유지한다. 과거 검토 카드에는 수정본이 있다는 상태와 최신 후보 링크를 표시한다. 최신 후보·검토 전 후보·과거 후보를 구분하고, 두 탭 충돌은409 뒤 최신 계열을 다시 읽는다. 논리 버전과 실제 API 검토 버전을 사용자가 혼동하지 않도록 제품 화면에는 필요한 수정 이력만 표시한다.

새 revision 진입 flag를 끄더라도 이미 만들어진 계열의 current-head guard와 조회는 유지한다. flag rollback으로 old ID의 신규 confirm을 되살리지 않는다. 기존 업무·실행된 효과·provider receipt를 수정본으로 취소되었다고 표시하지 않는다.

## 단계와 완료 기준

1. RED: typed family/candidate/hash 계약, current owner/full stores/원본·교정 source, 만료 최솟값, logical/actual version 혼동, policy/target 확대 거절, candidate 준비의 무효과, immutable history와 exact replay를 먼저 작성한다.
2. PG RED→GREEN: app 직접 UPDATE/DELETE·다른 owner/tenant/store·철회·expired source 거절, 두 탭 CAS 한 승자, source append/reservation 및 candidate publication/link의 원자 공개, publication↔confirm의 잠금 순서, original/candidate confirm↔family 등록/adopt/dismiss race, accepted/dismissed 재개 금지, old ID 직접 confirm 차단, transaction rollback과 purge/receipt 보존을 실 DB로 검증한다. core PG pytest는 한 세션만 실행한다.
3. runtime 연결: 교정 입력이 자기 source/run/decision/hash로 기존 publication을 통과하고, 사람 채택 뒤 새 candidate의 기존 confirm이 실제 Case를 하나 만들도록 한다. 원래 v1 metadata와 run identity/hash는 불변이어야 한다. 고정 모델 결과는 live 모델 품질 증거로 사용하지 않는다.
4. API/웹: source별 조회·기존 deep link·수정/후보 선택·두 탭409·접수 후 수정 거절을 검증한다. 새 승인 원장은 만들지 않는다. 과거 승인 재사용과 Case 변경/외부 효과는 K08-B/K09의 별도 경계다.
5. owning scoped checks와 관련 manager PG/browser가 통과하면 verify/simplify review와 계약 변경 묶음 전체 게이트를 실행한다. 실제 source→candidate→human CAS→confirm 및 old-ID 차단이 연결되기 전 K08-C/M3 완료를 기록하지 않는다.

독립 준비물은 작업 루트 `m3-draft/k08c/`와 `k08c-port-progress.md`에 있다. 같은 intent의 v2 방식에 대한 축소 fake는 상태 RED36실패/5통과 후 GREEN41통과, retention RED1실패 후 최종42통과다. 이 숫자는 위 추천 방식의 production family guard·SQL·runtime·E2E 증거가 아니다.


## Historical M3 추가 기록 — 원문 37–71행

아래는 별도 checkout의 당시 기록을 원문으로 보존한 것이다. 현재 production/source/PG/gate 판정은 뒤의 current annotation을 따른다.

<!-- PLAN68 historical-M3 k08c-implementation-plan-20261005-macmini.md:37-71 -->
## 첫 backend slice의 실제 쓰기·잠금 계약

신규 `manager_intent_family.py` domain, `manager_intent_families.py` port/usecase와 `manager_intent_family_repository.py`를 추가했다. 공통 seam 변경은 `manager_intent_repository.py`의 initial publication과 `manager_intent_acceptance_repository.py`의 confirm/dismiss에 한정한다. 기존0140 initial claim·실제version1·accepted producer hash 계약을 수정하지 않는다. 실제 acceptance repository를 family repository에 주입하지 않으면 prepare/adopt는 failclosed한다. mgr01에는 기존 current source reader가 함께 필요하다. root가 port export와 composition을 소유한다.

| 경로 | 잠금 순서 | 원자 쓰기/재생 경계 |
|---|---|---|
| prepare correction | 현재 membership/store binding → tenant intent-confirm advisory → conversation → family/원본 source → 기존 correlation/run/policy | 서버 content/user message/pending + exact head/source reservation을 같은 transaction에서 공개한다. 동일 key 재생은 새 메시지나 head 변경을 만들지 않는다. |
| initial publication | 현재 membership/store binding → 같은 advisory → conversation → processing → family/reservation/원본·교정 source → 기존 producer 검증 | reserved source의 실제 v1 draft/publication/items + candidate link를 같은 transaction에 저장한다. exact publication 재생은 기존 callback을 건너뛰되 immutable family link를 검사한다. |
| human adopt | 현재 membership/store binding → 같은 advisory → conversation → family/원본·교정 source → 기존 target/correlation/run/policy | immutable adoption receipt/history + head CAS가 같은 transaction이다. 준비 시점 head도 현재 head여야 하므로 stale candidate에 fresh CAS만 붙여 채택할 수 없다. exact 과거 adoption receipt 재생은 head를 되감지 않는다. |
| new confirm/dismiss | 기존 membership와 같은 advisory → family guard의 conversation/family/source → 기존 target/correlation/run/policy/decision | superseded/unselected/reserved-unlinked ID를 차단한다. terminal/provenance trigger가 기존 accepted snapshot SAVEPOINT 또는 dismissal transaction에 참여한다. |
| 기존 accepted receipt/alias 재생 | 기존 현재 권한·operational retention | 새 private TTL/head guard 앞에서 기존 receipt를 복원한다. family를 다시 열거나 선택하지 않는다. |

SQL BEFORE guard는 tenant advisory를 뒤늦게 취득하지 않고 현재 backend의 보유 여부를 검사한다. catalog는 bigint advisory 보유를 확인하며 session/xact 구분까지 증명하지는 않는다. 서버 경로는 `pg_advisory_xact_lock`만 사용한다. 직접 구 SQL writer가 이 fence를 보유하지 않으면 failclosed하므로 기존 conversation→advisory 역순을 새로 만들지 않는다. 기존 manager decision writer의 current transaction·caller·current membership-bound HMAC와 RLS scope를 재사용하며, GUC 입력만으로 권한을 부여하지 않는다. app의 family tables 권한은 SELECT만이다.

교정 메시지는 서버가 저장된 원본에서 매장/typed target을 취하고 사람이 지정한 날짜·완전한 objective를 bounded canonical body로 만든다. body 전체(메타데이터 포함)는 기존 private content 2000-byte 정제 경계를 유지한다. family/conversation/원본·교정 content의 최솟값을 지나면 신규 쓰기는 거절하며 교정으로 deadline을 늘리지 않는다. operational provenance는 accepted snapshot만 FK로 참조하고 private family/source/adoption을 참조하지 않는다. 실제 K15 purge job의 순서/receipt 복원 검증은 아직 필요하다.

## 실행한 검증과 남은 인수 범위

- 신규 domain collection RED: 1 error, exit2; 최초 domain GREEN:24 passed, exit0.
- 상태 fake에서 오래된 준비 candidate에 fresh CAS를 붙이는 행동 RED:1 failed/34 passed, exit1 → GREEN35 passed, exit0.
- objective만 2000-byte 이내이나 canonical metadata를 더하면 한도를 넘는 경계 RED:1 failed/35 passed, exit1 → GREEN36 passed, exit0.
- domain/application/기존 intent 계약·usecase·composition·clean architecture owning scoped 결과:93 passed, exit0, 0.80s. 로그 `/tmp/storemanager-k08c-scoped-unit-final.txt`.
- owning source6개 mypy exit0. Ruff/format owning9개 최종 결과는 작업 progress에 기록한다. PG tests는 작성만 했으며 collection도 실행하지 않았다.

### 작은 API slice

승인받은 `src/infrastructure/api/manager_intents.py`와 신규 `test/unit/api/test_manager_intent_families_api.py`만 추가로 변경했다. router는 `families:ManagerIntentFamilies|None=None`으로 기존 호출과 호환되며 root가 기존 composition/main에서 주입한다. 동일 AGENT_MANAGER_CONVERSATION prefix 아래 canonical original URL의 family GET, correction POST, family/adoptions POST를 제공한다. shared manager_contracts·composition·ports·TESTING·OpenAPI 생성은 root 소유로 남겼다.

GET은 현재 logical/head/hash/state/expiry와 original ID만 반환하며 family:null을 교정 가능 보장으로 표시하지 않는다. POST body는 origin·expected head/version/hash와 명시 날짜/완전한 objective 또는 stored candidate review ref/hash로 닫는다. store/typed target·stable message ID·family ID는 verified 원본과 header에서 서버가 산출한다. actor/tenant/provider/run/client-chosen source ID 입력은 거절한다. body/URL origin 또는 stored family의 original/candidate URL 불일치는422, 잘못 결속된 service의 intent/owner/tenant는403이다. 현재 권한·만료·CAS는 port의 transaction에서 다시 검증한다.

prepare202은 `correction_queued` 접수증이며 draft를 선택하지 않는다. adopt200은 `draft_selected` historical receipt로 selected logical version과 실제 candidate draft version1을 분리하며 과거 receipt를 현재 head로 주장하지 않는다. 두 명령 응답은 execution_approved/operationally_accepted를 false로 명시한다. 기존 confirm/dismiss/accepted receipt DTO는 바꾸지 않는다. 초안 선택 후 실제 업무 접수와 효과 승인은 기존 confirm/K09 경계를 따른다.

신규 API RED는57 failed/3 passed, exit1 → 초기 새/기존 API GREEN72 passed, exit0이었다. exact current identity·origin/head/hash·closed authority fields·header idempotency·bounded canonical input·기존 status mapping·flag 경계를 더 확인한 최종 API/기존 API/flag 결과는87 passed, exit0,1.53s(`/tmp/storemanager-k08c-api-final.txt`)다. API 포함 source7 mypy와 API2 ruff/format은 exit0다. API fake는 실제 DB/browser/model 검증이 아니며 root main/composition/OpenAPI와 웹 흐름 배선은 남았다.

PG의 실제 RLS/SECURITY DEFINER/privilege/SQL syntax, atomic reservation/link rollback, old/current/candidate 직접 confirm/dismiss, concurrency·lock-wait TTL와 private purge 후 receipt 보존은 인수 전 차단 항목이다. 작성한 controlled mon03 producer 테스트는 실제 mgr01 source→worker/model 경로 또는 live 모델 품질을 증명하지 않는다. 여러 item/mixed-kind 교정은 첫 slice에서 거절한다. API/웹 사용자 흐름과 실제 current original/candidate review는 이어서 연결하며 전체 K08-C 완료는 그 뒤 관련 PG/browser·독립 검토·묶음 게이트 결과로만 판단한다.
<!-- end historical-M3 -->

## Historical M3 추가 기록 — 원문 88–89행

아래는 별도 checkout의 당시 기록을 원문으로 보존한 것이다. 현재 production/source/PG/gate 판정은 뒤의 current annotation을 따른다.

<!-- PLAN68 historical-M3 k08c-implementation-plan-20261005-macmini.md:88-89 -->

Root DI 첫 slice: MANAGER_INTENT_FAMILIES_ENABLED는 명시적 opt-in이며 기본false다. actual publication/acceptance 같은owner가 없으면 새 family builder는 실패한다. 초기 intent와 family review는 같은 current private access를 사용하며 main은 explicit 주입 또는 실제 ManagerIntents companion만 연결한다. runtime 기본 prerequisites OFF이면 기존처럼 None/503 closed다. RED14→관련128pass(경계7 포함), source mypy4/전체 static742와OpenAPI current/typecheck exit0이다. 실제PG/기동/권한철회/동시성은 미검증이다. 독립 composition 검토 blocker0이며 전체K08-C/M3 완료가 아니다. 증거 `/Users/second_brain/Documents/Codex/2026-10-05/task-4/evidence/plan68-m3-shared/`.
<!-- end historical-M3 -->

## 2026-10-05 current 통합 checkpoint — 역사 본문 보존

As of `2026-10-05T14:44:14.366397+00:00`. Primary HEAD `07a0e5b7291823859ac130e94921eb1dfe6a3c85` + 승인된 통합 delta; historical M3 HEAD `9d0e960864f2f0fc13b4aa2f5ee5e53618d9078d`. 이 추가 기록은 root/소유자의 실행 artifact를 읽어 연결하며 기존 본문·날짜·checkbox·실패/완료 이력을 다시 쓰지 않는다. 작성자 제품 실행0이다.

위 초기 설계와 아래 backend/API·DI 블록은 당시 M3 역사로 보존한다. 원문의 PG0/원본 동결/미주입 문구를 현재 결과로 사용하지 않는다. production family 저장·direct-ID/current-head guard·immutable receipt는 C19를 포함한 [K08 최초 actual53](../../../../evidence/plan68-m3-pg/k08-actual-pg-result.json)/[attention·K08 common isolation](../../../../evidence/plan68-m3-pg/q03-attention-k08-common-isolation-result.json)의 실제 owning 인수가 있으며 후속 settlement/final TTL 범위는 [F2 Phase2](../../../../evidence/plan68-m3-pg/q03-message-phase2-new-pg-passed-result.json), [F2 Phase3](../../../../evidence/plan68-m3-pg/q03-message-phase3-new-pg-passed-result.json)의 실제 source snapshot과 제한을 따른다. default opt-in은 유지된다. controlled historical producer는 actual mgr01 source→model→candidate→human adopt→confirm 성공이나 교정 의미 품질의 증거가 아니다. 실제 correction producer/UI, purge 전체 순서·넓은 shared locks는 남는다.

[통합 full83857 최종 결과](../../../../evidence/plan68-integrated-current-full-web-failure/result.json)은 실제 exit1이다. 당시 source3005/digest `df6be10ac97219fb24988469d665704d71fe2de48fed11c1d32ccec493849b34`에서 backend10801passed/40skipped는 exit0, web2998passed/1failed/6skipped는 exit1이었다. [required47/expanded68 실제 node 결속](../../../../evidence/q03-current-backend-required-nodes-actual.json)의 base47/expanded68은 모두 실제 setup/call/teardown passed이며 전체 gate 승격과는 구분한다. 후속 source/test delta나 owning 수리 통과를 이 full의 통과로 바꾸지 않는다. 중간 literal full93943은 문서 링크4개 dangling citation 실패를 관측한 뒤 root가 중단했다. 실제 exit2/1failed1185passed31skipped/189.48초, 당시 frozen3007 변경0이며 통과가 아니다. [중단 및 링크4개 수리 기록](../../../../evidence/plan68-final-full-document-citation-repair.json)과 root가 통보한 owning sensor4passed/0.02초/exit0를 구분한다. Root는 네 TESTING evidence 링크만 고쳤으며 이를 제품 동작 수리나 전체 gate 통과로 바꾸지 않는다. [링크 수리 후 full79285 최종 결과](../../../../evidence/plan68-integrated-full-after-citation-repair-result.json)는 actual exit1이며 backend6failed/10842passed/40skipped/2365.19초로 종료했다. Frozen3007/digest `ada34bf4e8533f7182256b44ba8e43ad21e62f41f43e772607c30b7729451bd5` 변경0이다. [79285 node 결속 기록](../../../../evidence/q03-required-nodes-full79285-backend-failure-actual.json)의 required47/expanded68 개별 사례는 통과했으나 전체 backend 실패 때문에 metadata_valid/required_binding_complete는 false이고 gate 승격은 없다. Runner가 `DATABASE_URL`, `STOREOS_APP_DSN`, `STOREOS_SERVICE_DSN` 세 production DSN alias를 주입해 미구성 거절 시험에서 서비스를 실제 autowire한 환경 문제는 alias3만 제거했다. [환경 수리 owning6](../../../../evidence/plan68-unconfigured-owning-after-env-correction-result.json)는 root session85158 actual6passed/3.81초/exit0/변경0이다. 제품·시험은 바꾸지 않았고 검증용 합성 test profile과 실제 guard는 유지했다. [수정 runner](../../../../run_plan68_integrated_full_after_env_correction.py) SHA `51015f0e948218d25bff9c42d97c04dd46a539d67e1a50b82d2e8f2ae41cc8b1`로 같은 [동결3007](../../../../evidence/plan68-integrated-full-after-citation-repair-freeze.json)에서 새 literal full root session80891을 실행했다. [새 full 실행 기록](../../../../evidence/plan68-integrated-full-after-env-correction-result.json)의 started2026-10-05T14:37:45.367710+00:00, status running/exit null이며 최종 결과는 pending이다. Owning6을 전체 gate 통과나 미래 예상 통과로 바꾸지 않는다. G68-M2·task 완료·counts·holds는 유지한다.
