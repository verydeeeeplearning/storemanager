# PLAN68 책임 초안·중지 요청 저장 — 2026-10-03

후속 판단 결속과 latest-policy expiry 수정·최신 검증은 [판단 결속 기록](decision-binding-implementation-20261003.md)을 따른다. 이 문서의 기존 source hash와 검증은 그 이전 후보의 이력이다.

전체 목표는 [실행 대장](implementation-status.json)의 48개 기반 작업·20개 요구와 [확장 인수](expanded-acceptance-matrix.json)의 SMB/PLUS·Seamless 전체다. 이번 구현은 책임 **초안**의 영속 저장과 중지 요청 barrier이며 접수된 업무의 전체 lifecycle 완료가 아니다.

## 구현한 경계

- [저장소](../../../src/infrastructure/persistence/manager_responsibility_repository.py): PROPOSED create/get과 PROPOSED→STOP_REQUESTED CAS. 매 호출 현재 membership/service credential·매장 범위를 다시 검증한다. 모델이나 호출자의 scope/audit actor를 인증으로 사용하지 않는다.
- 같은 actor/operation/idempotency key의 동일 요청은 command의 원본 snapshot을 반환한다. 이후 stop으로 current row가 바뀌어도 최초 접수 결과를 재작성하지 않는다. 변경된 목표·근거·버전·hash는 conflict다. transport event ID/수신 시각만 재전달 차이로 허용한다.
- 책임 snapshot·정확한 audit envelope·command receipt는 한 transaction에 저장한다. 두 요청의 create/stop 경합은 직렬화와 version/stop_epoch CAS로 중복을 차단한다. scope·목표·정책·기간 등 immutable metadata를 상태 변경에 끼워 바꿀 수 없다.
- [migration0142](../../../src/infrastructure/persistence/migrations/0142_manager_responsibility_drafts.sql)는 tenant/store/policy FK와 current actor/scope RLS를 적용한다. deferred constraint가 raw app SQL의 변경도 COMMIT 시 command/audit와 결속한다. bare INSERT/UPDATE, stale policy 또는 잘못된 hash로 만든 matching triplet은 전체 rollback된다.
- 정책 검사에 기존 delegation policy stream lock·실제 정책 version/hash를 재사용한다. 같은 DB guard를 앱과 trigger가 호출하며 읽기 전용 policy table의 UPDATE 권한을 넓히지 않는다. 현재 책임 모델에 feature binding이 없으므로 이 증가분의 정책은 TENANT/STORE만 허용한다. 정책이 바뀌어도 기존 초안의 중지 요청은 가능하다.
- 접수·예약·제어 완료·업무 완료의 문자열 ref만으로 ACTIVE나 COMPLETED 등을 쓸 수 없다. 해당 canonical owner가 아직 연결되지 않았으므로 adapter와 DB가 모두 해당 상태를 거절한다. STOP_REQUESTED는 중지 요청 barrier이며 STOPPED 완료가 아니다.
- 보존 policy/duration은 명시 설정을 요구한다. 초기 expiry는 사건과 책임 설정 중 이른 시각이며 전이·재전송으로 늘리지 않는다. 만료 metadata는 app 조회에서 제외하고 같은 identity/key를 조용히 재생성하지 않는다. 이것은 physical purge나 활성 업무의 lifetime audit/tombstone 구현을 뜻하지 않는다.
- composition의 `build_manager_responsibility_repository`를 public export에 연결했다. metadata 설정 검사를 사건 저장소와 공유한다. 연결을 열지 않고 부품을 조립하며 intake readiness·worker admission은 올리지 않는다. private 대화 열람 권한도 전파하지 않는다.

## 검증과 리뷰

| 검사 | 결과 | 근거 |
|---|---|---|
| 책임·사건·private intake/processing/API/RLS·domain·pool/architecture·table inventory 최종 묶음 | 227 passed, 0 skipped | [최종 XML](evidence/responsibility-storage-final.xml) |
| 책임과 설정·정책/DB backstop 별도 묶음 | 82 passed, 0 skipped | [중간 gate XML](evidence/responsibility-storage-gates.xml) |
| 전체 mypy | 653 source files 통과 | 기본 mypy 전체 범위 |
| 영향 Python Ruff check/format | 6개 파일 통과 | 새 source/test와 composition/conftest |
| 독립 code-reviewer / architect | APPROVE / CLEAR, 로컬 증가분 | [리뷰 기록](evidence/responsibility-storage-independent-review.md) |
| 포트 구현 참조 센서 | Decision adapter 부재로 1 failed | [센서 XML](evidence/responsibility-storage-port-reachability.xml) |
| `pnpm run verify:full` | 기존 문서/tmp generator lint182건에서 exit1 | [로그](evidence/responsibility-storage-full-gate.log) |

실 PG는 기존 전용 container `storeos-plan68-db-20261003`의 `127.0.0.1:55468/storeos_plan68_intake`와 app role이다. test DSN 3개·`STOREOS_REQUIRE_PG=1`·conftest lock을 유지했다. terminal session12532의 최종 결과는 227건이고 session49043의 82건은 별도 중간 측정이다. 두 숫자를 합산하지 않는다. full gate가 중단되어 이후 전체 backend/web/build/security 단계는 이 실행에서 돌지 않았다.

첫 구현의 policy FOR SHARE가 SELECT-only table에서 실패한 것을 실제 오류로 확인하고 stream lock을 재사용하도록 고쳤다. 독립 리뷰의 두 raw SQL 우회 문제도 제약과 실 PG 반례로 수정했다. 이전 failed XML은 진단 이력이며 최종 통과 증거는 위 최종 묶음이다.

## 이어서 구현할 일

1. Decision immutable payload/head 저장과 선택을 현재 canonical subject·basis·policy·admission·실 deployment bundle에 결속한다. 모델이 복사한 version/freshness로 검증을 대신하지 않는다.
2. K04/05/10/11의 실제 accepted-intent·wakeup·기존 Case control·business completion owners를 연결한다. 그와 함께 responsibility state/FK를 확장하고 활성 책임의 retention/tombstone 의미를 정의한다. 현재 draft 저장을 그대로 활성 worker에 연결하지 않는다.
3. mgr01 catalog/instruction/tools/artifact/sensor와 실제 message/intent consumer·재시작 복구를 이어간다. 저장 부품의 존재를 intake readiness로 사용하지 않는다.
4. 첫 K07 실제 writer는 source-ID factory·자료 commit과 event 전달의 복구·별도 source admission을 인수한다. 이후 UI, M2~M6 및 모든 SMB/PLUS·Seamless 인수까지 전체 계획을 계속한다.

명시적 미완: Decision adapter, full Responsibility lifecycle/운영 수명, accepted intent와 실제 예약·소비자, 새 manager UI, 실제 자율 재개·선제 보고·학습·음성·확장 인수. 포트 센서가 Responsibility의 **클래스 참조**를 찾는 것은 이 목록의 완료 증거가 아니다. K01/K02와 모든 전체 gate는 계속 미완이다.

작업 대장 상태는 완료2 / 진행6 / 검증중1 / 미착수39로 유지한다. 이전 [사건 저장 기록](event-storage-implementation-20261003.md)과 [메시지 처리 기록](message-processing-implementation-20261003.md)의 범위를 보존한다. 기존 사용자 변경, GCP·Kakao·LAB·시크릿 관련 보류도 유지한다.
