# PLAN68 내구 판단 저장·선택 경계 — 2026-10-03

이 기록 이후 private intent publication과 draft-subject 초기 판단을 구현했다. 최신 현재 상태는 [후속 게시 기록](intent-publication-implementation-20261003.md)을 따른다.

전체 48개 기반 작업과 20개 기반 요구, SMB01~12·PLUS01~05·8개 Seamless 시나리오 목표를 유지한다. 이번 증분은 **실제 생산자·subject·정책·배포·관련 사건에 결속한 판단 저장과 선택**이다. 실제 메시지/intent/mgr01 소비자, 업무 실행과 새 화면의 완성을 의미하지 않는다.

## 구현

- `ManagerNextAction`에 필수 producer run ID/version을 추가했다. 실제 `graph_runs` schema v4의 frozen identity/policy와 tenant/store/capability/subject/version을 읽고 현재 생산자 membership 또는 service credential/epoch를 확인한다. 실제 runtime manifest와 executable tool registry에서 배포/model/prompt/toolset을 읽는다. 정책의 `allowed_tools` 값은 실제 provider가 공급하는 risk tier이며 schema ref가 아니므로 reader를 수정했다.
- `PostgresManagerDecisionRepository`와 migration0143에 immutable payload, selected head CAS, source-key selection receipt를 구현했다. 판단 저장·선택과 bound audit는 한 transaction이며 재시작한 adapter에서 읽고 같은 요청을 재생한다. Case/Responsibility는 실제 canonical row/FK로 연결한다. private intent draft는 아직 owner가 없으므로 선택을 열지 않는다.
- 선택 및 선택 결과 재조회·replay는 현재 subject 상태/version/stop epoch, 생산자 권한, 전체 compiled authorization, 배포와 도구, 전체 관련 normalized source basis/freshness를 다시 검증한다. 취소된 Case, 신규 관련 정보, model allowlist 변경, 권한 철회, 정책/배포 변경은 재판단 또는 거절로 연결된다. 최신 effective 정책과 최신 source generation을 먼저 고른 뒤 만료를 판정하므로 과거 버전이 부활하지 않는다.
- 새 source 사건 INSERT와 판단 선택은 DB 함수가 정의한 동일 correlation advisory lock을 사용한다. raw app INSERT에도 DB trigger를 적용한다. 선택이 잠금을 가진 동안 새 사건 게시가 대기하고, 게시 후 기존 selected reader는 새 근거를 보고 stale 판단을 거절한다. delegation scope-stream 및 안전 revocation 잠금도 실제 writer의 key를 재사용한다.
- app의 세 판단 테이블 직접 쓰기는 철회했다. 두 SECURITY DEFINER 함수만 mutation을 수행하며, DB가 정의한 canonical JSONB envelope 전체 body·operation·transaction ID·tenant·principal·role·membership/service credential/epoch에 대한 서버 HMAC를 요구한다. 이 증명은 repository 검증의 provenance이며 **승인·도구 실행·외부 효과 권한을 부여하지 않는다**. 별도의 gateway/outbox 경계는 계속 필수다.
- 함수 소유자는 `manager_decision_writer` NOLOGIN/NOSUPERUSER/NOBYPASSRLS다. app 읽기를 상속하지만 app는 writer 역할을 맡을 수 없다. FORCE RLS와 명시적 scoped writer 정책을 사용한다. app는 서명 키 표를 읽거나 만들 수 없고 writer는 키 SELECT만 가진다. 키 변경과 verifier는 같은 tenant-key 잠금으로 직렬화한다.
- production assembly는 실제 runtime artifact resolver/registry를 인자로 받는다. `MANAGER_DECISIONS_ENABLED`, 명시적 retention, tenant validation keys, source freshness가 있어야 구성한다. DB key와 앱 key가 다르면 mutation이 fail closed한다. 이 constructor는 worker를 시작하거나 conversation intake를 활성화하지 않는다.

## 키·만료 운영 계약

`MANAGER_DECISION_VALIDATION_KEYS_JSON`은 tenant UUID→hex key mapping이며 key는 최소 32 bytes다. 기본 키·자동 provision 경로는 없다. operator가 각 tenant의 `manager_decision_signing_keys`를 구성하고 앱 설정과 일치시켜야 실제 쓰기가 가능하다. 이 기록은 기존 시크릿 교체 보류를 해제하지 않으며 실제 환경 키를 변경하지 않았다.

키 교체/삭제는 DB trigger의 tenant-key 잠금을 취한다. 진행 중 검증 transaction이 끝난 뒤 교체가 반영된다. 교체 후 앱 설정이 일치하기 전에는 새 mutation을 거절한다. 실패한 transaction에는 새 head/receipt/audit 일부만 남지 않는다. 재시도는 실제 현재 상태를 다시 검증한다.

만료된 selected decision은 `get`에서 보이지 않고 selected reader에서 unavailable/conflict가 된다. 자동 dispatch로 연결하지 않는다. expired latest source는 identifier/version/time metadata만 제한적으로 읽어 old source 부활을 차단하며 expired payload의 일반 조회 권한은 열지 않는다. 실제 물리 purge·active 책임의 snapshot/tombstone·복구 예약은 별도 K02/K05/K08/K10 lifecycle 작업이다.

## 검증

최종 검증 결과는 [candidate 기록](evidence/decision-storage-candidate.json)과 [최종 회귀 XML](evidence/decision-storage-final.xml)을 따른다. 중간 실패는 fixture 시각/미존재 column 및 head의 FOR UPDATE 권한 변경을 교정하는 진단이며 최종 후보와 합산하지 않는다.

최종 session74271은 **347 passed, 0 skipped, 0 failures/errors**다. 이 중 신규 판단 저장 PG 인수는 32건이다. 새 source/latest expiry·selected head expiry·writer privilege·매장/tenant 격리까지 포함한 최종 후보를 검증했다.

- 실제 전용 PG/app 역할에서 저장·재시작·멱등·CAS·현재 정책/권한/subject/source·동시 선택·만료를 검증한다.
- raw DML/함수 proof 누락, 다른 transaction/사용자/body 재사용, 키 누락/불일치, 키 읽기/수정/role 상승, 잘못된 감사 사건, 매장·tenant 격리를 실제로 시도한다.
- 기존 대화 PG/API/RLS, 메시지 processing, 책임 draft/stop, 사건 저장과 domain/runtime/composition/architecture 회귀를 함께 돌린다.
- 전체 mypy 655 source files와 영향 Python 12파일 Ruff check/format은 통과했다. 포트/소비자 reachability 센서 12건도 통과했다. 이 센서는 실제 소비자 완성을 의미하지 않는다.
- `pnpm run verify:full`은 기존 문서/tmp 생성 스크립트 lint182건에서 exit1이다. [전체 명령 로그](evidence/decision-storage-full-gate.log)를 따른다. 그 이후 전체 backend/web/build/security gate가 돌았다고 주장하지 않는다.
- 독립 보안 lane은 blocker0/COMMENT, architect는 이번 저장 경계 CLEAR다. 실제 worker/dispatch/UI는 심사 범위 밖이다. [독립 리뷰 기록](evidence/decision-storage-independent-review.md)을 따른다.

## 이어서 구현할 범위

1. K04 private intent draft의 실제 owner/lifecycle·review hash/current basis·accepted snapshot/tombstone을 구현한다. 초기 intent 판단은 비실행 상태이며 confirm이 실제 Case/책임과 새 판단을 원자적으로 연결해야 한다. 기존 public receipt 또는 일반 ref registry로 승인 authority를 흉내내지 않는다.
2. K01 mgr01 catalog/graph/instruction/tools/artifact/sensor와 K04 실제 message consumer를 연결한다. producer run version이 바뀌면 저장된 판단이 stale이므로 실제 consumer가 사용할 durable run handoff 시점을 정하고 인수한다. 현재 adapter의 테스트 provenance는 실제 graph run row이지만 모델 worker의 end-to-end 인수는 아니다.
3. typed acceptance/wakeup/control/completion owners와 활성 책임의 운영 보존, selected decision→run/preparation/outbox 유일 연결, 중지·복구·재판단을 구현한다. normalized source metadata reader가 있다는 사실로 원래 업무 데이터의 전체 observation scope를 수집했다고 간주하지 않는다. K07 실제 producer/reader 인수가 남아 있다.
4. 새 manager UI와 전체 SMB/PLUS·Seamless 연결 및 LOCAL/PILOT/EXPAND 인수를 계속한다. intake gate와 기존 외부 보류를 유지하며 K01/K02를 완료로 올리지 않는다.
