# PLAN68 전체 TASK 계획의 메시지 결과 게시 — 2026-10-04

[항목별 계획 요청](manager-message-continuation-20261004.md)에 이어 worker에서 모든 TASK의 실제 계획 결과를 복원하고, 검토 답변·초안·초기 판단·메시지 처리 완료를 함께 게시하는 경로를 연결했다. 이것은 메시지 해석/검토 결과의 완료이며 업무 접수·수행 완료·외부 실행이 아니다. 혼합 요청의 나머지 owner, 기본 worker/caller, 실제 mgr01 admission은 남아 있다.

## 구현

- `ManagerMessageSettlementPort.settle`의 None은 대기, terminal receipt는 실제 저장된 완료/실패다. application은 반환 receipt의 tenant/message/generation을 검사하고 terminal 상태만 받아들인다. opt-in composition은 동일 handoff/results/publication/processing/preparer/producer/reference resolver를 요구한다.
- 실제 settlement adapter가 현재 private request와 처리 claim을 다시 읽고, 연결된 정상 종료 해석의 원 입력/classification을 복원한다. planned/pending index가 모든 항목을 정확히 덮어야 한다. pending 항목이 있는 혼합 요청은 부분 게시하지 않는다.
- 각 child의 실제 frozen schema/capability·actor/caller/role/auth/session·plan instruction·message/generation/processor·원 해석 run/hash·stable subject/item 결속을 검사한다. 모든 계획이 끝나기 전에는 게시하지 않는다. 실패·중지 child는 `manager_plan_failed`의 durable message failure로 남기며 유효한 초안/답변을 부분 게시하지 않는다. item별 실패 응답·재시도 정책은 후속 범위다.
- 모든 child가 성공하면 실제 completed reference와 saved candidate를 기존 source/results 경로로 복원한다. 현재 업무 자료/최신 evidence·원 목표·frozen preview·현재 정책·처리권을 게시 경계에서도 검사한다. 기존 publication writer를 재사용한다.
- runtime presentation이 verified feature/action/missing-input enum으로 2KB 안의 검토 답변을 구성한다. 자유 모델 summary/reason을 수행 완료 문구로 옮기지 않는다. 완료 후보도 ‘완료 근거 검토 필요’로 표현한다. 전체20항목을 생략하지 않고 표현한다.
- `ManagerIntentRepositoryPort.publish_text`는 기존 객체 결과 publish와 공통 `_publish`를 쓴다. 정제 답변 content를 conversation/claim lock 아래 같은 transaction에 준비한다. answer ID는 tenant/message/generation으로 고정한다. content·assistant message·초안/revision·초기 Decision/audit·publication/items·processing COMPLETED가 함께 commit/rollback된다. 저장 실패 후 미사용 답변 content를 남기지 않는다.
- 게시 후 응답을 잃으면 새 worker의 최초 receipt 읽기가 동일 result_message_id를 반환한다. 모델/계획 생산/두 번째 게시를 실행하지 않는다. text replay는 정제 본문과 모든 초안/판단/사건/owner/generation의 hash를 사용한다. 기존 object-message publish의 exact-result 규약을 유지한다.

## 검증과 범위

- [text publication RED](evidence/manager-message-settlement-text-red.xml)에서 신규 method 부재2개, [worker settlement RED](evidence/manager-message-settlement-red.xml)에서 실제 adapter 부재, [resolver-owner RED](evidence/manager-message-settlement-owner-red.xml)에서 잘못된 resolver 조립을 거절하지 않는 반례를 확인했다.
- [핵심 DB7](evidence/manager-message-settlement-pg.xml), session76655 terminal0: 지원 TASK2개의 전체 종료 후 atomic 게시/재방문, commit 뒤 응답 손실, child 실패·mixed pending·source/membership/policy 변경의 게시 차단. [text/기존 publication12](evidence/manager-message-settlement-text-pg.xml), session36106 terminal0: 자동 본문 준비와 rollback 후 orphan content0, 기존 publication 회귀.
- [최종 관련 PG](evidence/manager-message-settlement-pg-final.xml)는 settlement·plan publication·intent publication·기존 continuation을 함께 직렬 실행한 현재 증거다. 이전 시험과 겹치므로 합산하지 않는다. 최종44passed/0skip, session3831 terminal0이다. 이후 새 manifest 누락·순서·cross-item 반례3개만 [별도 시험](evidence/manager-message-settlement-binding-pg.xml), session1776 terminal0에서 통과했다. 서로 다른 시험이며 이전 회귀와의 중복 합산은 하지 않는다. 최종 수치/terminal은 [snapshot](evidence/manager-message-settlement-candidate.json)을 따른다.
- [관련 unit/ports/composition/clean architecture67](evidence/manager-message-settlement-unit-final.xml) 통과. 완료 후보의 문구, 20항목+모든 missing inputs의 2KB 경계, 다른 tenant/message/generation/비terminal receipt 거절, reference owner mismatch를 포함한다.
- 소스/owned tests Ruff·format648·mypy src641·루트 OpenAPI current가 통과했고 [독립 리뷰](evidence/manager-message-settlement-independent-review.md)의 최종 범위는 snapshot에 기록한다. Architecture의 reference owner WATCH는 실제 RED→GREEN으로 고쳤다. Security의 테스트 import/index와 시험 경로 LOW도 해소해 최종 CLEAR/APPROVE issue0이다. 두 lane은 PG/pytest를 실행하지 않았다.
- [전체 gate](evidence/manager-message-settlement-full-gate.log)는 기존 docs/tmp lint182에서 중단해 이후 full backend/web/build/security를 실행하지 못했다. [harness](evidence/manager-message-settlement-harness.xml)는 session28086 terminal1, 685passed/7failed/2skipped다. 실패는 기존 삭제 문서 citation5·tracked scan1·PLAN66 source1이다. 이번 검증 handle은 모두 종료됐다. 기존 사용자 삭제·실패 센서를 보존한다.

실 PG는 기존 DROP/TRUNCATE fixture 때문에 synthetic `127.0.0.1:55468/storeos_plan68_intake`에서 직렬 실행했다. 성공 시험은 controlled allocator와 실제 frozen DB record/policy·실 read projection·실 publication writer를 사용한다. 이는 actual factory/admission/default caller 성공 증거가 아니다. 실제 모델·고객·발신·배포를 호출하지 않았고 staged mgr01 거절은 유지한다. web/3D/voice는 이번 변경 범위가 아니다.

## 다음 작업

질문·미지원·책임/change/stop과 대상 모호 항목의 실제 owner·typed result를 연결하고, 혼합 항목 모두의 답변/검토/실패를 동일 atomic settlement에 결속한다. 지금의 all-task 경로를 전체 mixed 경험 완료로 취급하지 않는다. 실패한 일부 item의 결과와 유효한 다른 item의 결과를 구분하며 bounded retry·human recovery를 인수한다.

default API/tick/message worker caller·claim heartbeat·hard-exit/reclaim·최대 시도/자료 만료·현재 권한 철회·active sensor/artifact와 실제 bounded 모델 경로를 완성한 뒤 mgr01 admission을 판단한다. 그 뒤 책임/wakeup/source/approval/dispatch/stop/completion/report/improvement와 Muse UI/3D MyPAISO/voice, 전체48/SMB12/PLUS5/Seamless·LOCAL/PILOT/EXPAND를 이어간다. task2complete/6in_progress/1verification/39pending, native goal ACTIVE이며 GCP/시크릿/Kakao/LAB 보류를 유지한다.
