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
