# PLAN76 P6-B 1차: 매니저의 실제 PostgreSQL 소유자 연결

작성·갱신일: 2026-11-04 · 상태: 로컬 매니저 경로·실제 PG·전체 게이트 확인, 운영 전역 조립/배포 미완료

## 1. 구현한 범위

매니저의 기존 비공개 메시지 접수, 현재 회원·서비스 principal 검증, 실행 lease, 답변 게시와 종료 처리를 P3 실행 서비스·P5 dispatcher에 연결했습니다. `build_manager_execution`에 실제 연결·scope·wakeup·Native client를 명시적으로 주입합니다. 원격 실행 기능의 기본값은 계속 OFF입니다. 실제 API와 CLI의 전역 운영 조립·활성화는 후속 작업입니다.

원천의 service principal을 owner로 바꾸지 않습니다. 원래 메시지의 acting identity와 현재 회원 권한을 기존 repository grant로 매 거래마다 검증합니다. `store_manager`는 매장을 명시해야 합니다. 다른 점주의 비공개 실행은 후보 수 제한을 적용하기 전에 제외합니다.

실제 `graph_runs` 행을 잠근 뒤 로컬 미점유 실행만 원격 실행으로 채택합니다. 동일 원격 실행의 lease 갱신은 버전을 올리지 않습니다. 로컬 실행기가 먼저 점유했으면 채택을 거절합니다. 기존 로컬 큐의 만료 lease·구버전·중지 정리도 로컬 실행에만 적용하도록 고쳤습니다.

결과는 실제로 consumed된 Native operation, thread, 원천·정책·버전, 현재 lease와 대조합니다. 기존 메시지 게시, 실행 terminal 전이, 결과 영수증을 같은 PostgreSQL 거래에서 반영합니다. 중간 오류는 전부 rollback합니다. 같은 키·같은 본문의 재시도는 같은 영수증을 반환하며, 다른 본문은 거절합니다. 완료된 결과를 다시 조회하거나 접수해도 Native나 모델을 다시 호출하지 않습니다.

`0383`은 기존 실행 원장에 결과 키·참조·해시·종료 상태·메시지 ID·Native ID·종료 버전만 추가합니다. 답변 본문은 기존 비공개 대화 저장소에만 둡니다. 실제 PG에서 드러난 `0380` 정책의 actor UUID/text 불일치와 중지 요청의 text/UUID 불일치도 고쳤습니다. 기존 설치의 정책은 `0383`에서 함께 바로잡습니다.

## 2. 실행 환경과 검증 경계

- 코드: W의 브랜치 `codex/plan71-handoff-20261017`, HEAD `c87dc5a99ac2b3d7e78eb6ff5e8bd5374ffac0c5` 위 미커밋 변경입니다. 기준은 P6-A 전체 검사 소스입니다. 변경 파일과 설치 버전은 [intake](evidence/intake.json)에 있습니다.
- 환경: P2 독립 venv를 그대로 사용했습니다. root lock·공유 `.venv`를 바꾸지 않았습니다. LangGraph 1.2.11, API 0.13.3, SDK 0.4.2, LangChain 1.3.15, Deep Agents 0.7.5, psycopg 3.3.4입니다.
- DB: 공식 EDB Windows binary PostgreSQL 16.15로 만든 독립 합성 cluster입니다. loopback `20489`, 전용 DB이며 app 역할은 `NOSUPERUSER NOBYPASSRLS`입니다. 출처·SHA-256은 [PG provenance](evidence/postgres-provenance.json)에 있습니다. 시스템 서비스나 기존 DB를 설치·변경하지 않았습니다.
- 실제 경로: Native Server `20288`, 서울 API `20389`, 별도 worker CLI 프로세스, 실제 PG/RLS·입력·권한·lease·operation/RPC 원장·답변·종료·영수증·대화 조회 API입니다.
- 대역: 모델 응답과 사용량은 scripted synthetic 값이며, 지원금 도구의 업무 상태는 SQLite 대역입니다. 이 시험은 모델의 운영 판단 품질이나 실제 지원금 업무를 인수하지 않습니다. 합성 사용량의 `estimated_cost_krw`는 실제 청구액이 아닙니다.
- 관측: 외부 자동 tracing OFF, 선택 sink `none`입니다. 합성 자료의 명시적 로컬 callback과 서울 RPC 기록만 저장했습니다. 새 Cloud 배포·실모델·결제·발송·GCP·Engine 실행은 없습니다.

## 3. 실제 Native trace와 저장 결과

[trace 원문](evidence/traces.jsonl), [검토 결과](evidence/trace-review.json), [서울 RPC](evidence/rpc-trace.jsonl)를 source run·thread·Native ID로 연결해 읽었습니다.

| 시나리오 | Native run | 기대와 실제 결과 |
|---|---|---|
| 정상 | `01a1a42f-9346-7670-866a-55abbd1c5aa7` | 모델 응답 2회 → `draft_grant_match` 1회 → 최종 답변. 실제 PG 대화 답변 1개·completed·lease 해제·결과 영수증을 확인했습니다. 사용자 대화 API의 답변이 DB 본문과 같았습니다. |
| 모델 응답 시점 중지 | `01a1a431-6a7f-78a1-8103-3e4faa154b52` | 실제 중지 요청 후 Native interrupted, 후속 도구 0회·답변 게시 0개, 실제 PG cancelled·lease 해제·취소 영수증을 확인했습니다. |

정상 trace는 17 spans·34 events이고 모든 span의 종료가 수신됐습니다. Native graph 구간은 10.365초입니다. 전체 시험 시간에는 권한 HTTP 대사와 별도 worker 기동이 포함됩니다. 이 값은 Cloud 지연 측정이 아닙니다. [정상 결과](evidence/normal-result.json)에 실제 대화 API 응답을 보존했습니다.

중지는 9개의 span 시작·17 events를 받았습니다. Native root와 model node의 `User interrupted the run` 종료를 받았지만, 하위 model callback 하나는 취소 시 종료 callback이 수신되지 않았습니다. 이를 닫힌 span으로 만들거나 전체 수신으로 계산하지 않았습니다. 같은 source run·operation의 서울 RPC 모델 응답, 전달 전 권한 차단, Native root 중지와 실제 PG 취소 결과를 대조했습니다. 이 하위 callback 관측 제한은 남습니다. [취소 결과](evidence/stop_after_model-result.json)를 함께 봅니다.

두 시나리오 모두 결과 반영 후 별도 worker를 한 번 더 실행해 새 Native start와 중복 답변이 생기지 않음을 확인했습니다. PG의 추가 회귀 검사는 결과가 commit된 뒤 Native client를 사용할 수 없는 상황에서 조회·접수·dispatcher 재시도를 검증합니다.

## 4. 실패에서 수정한 내용

1. 실제 PG migration이 actor UUID/text 비교 오류로 실패했습니다. helper의 설치 계약에 맞췄고 RLS를 우회하지 않았습니다.
2. 단순 tenant GUC만으로 실행 원장을 쓰면 기존 manager repository RLS가 거절했습니다. 기존 현재 회원 grant를 같은 connection에서 바인딩하도록 연결했습니다.
3. 중지 저장의 `COALESCE` text/UUID 오류를 실제 중지 실행에서 확인해 명시적 text 계약으로 고쳤습니다.
4. 최초 Native 접수가 180초 상한을 넘었습니다. 반복된 원천 검증을 거래별 snapshot으로 묶고 회원 grant를 같은 connection에서 구합니다. 요청 간 원천·권한 cache는 추가하지 않았습니다.
5. Native 조립이 scoped Seoul store를 요구해 거절했습니다. 실제 SeoulStore·서울 AgentStoreService·PG tenant store를 연결했고 factory 검사를 제거하지 않았습니다.
6. 첫 정상 graph가 도구 1회 뒤 예산으로 멈췄습니다. 시험 정책에 현재 provider가 요구하는 호출별 output cap이 없었습니다. 원천을 고정하기 전에 합성 정책에 2,000을 명시했습니다. 전체 cap 20,000과 제품 예산 gate는 유지했습니다.
7. 오류로 끝난 Native graph의 `next`가 남아 결과 반영이 막혔습니다. 성공 완료에만 pending/interrupt 검사를 적용하고 error·timeout은 실패로 닫습니다. 답변을 게시하지 않는 PG 회귀 사례를 추가했습니다.
8. 답변 조회 대조 시험이 message ID를 content ID로 조회했습니다. 실제 메시지→본문 FK를 따라 비교하도록 시험 query를 고쳤습니다.
9. 최초 전체 검사는 533 passed 뒤 donor 모듈 직접 import를 잡아 exit 1로 끝났습니다. Agent 초기 입력과 최종 답변의 기존 함수는 composition root에서 주입하도록 바꿨습니다. 구현을 복제하거나 센서를 완화하지 않았습니다. 해당 donor 센서 5개와 실제 PG/Native 연결 16개를 다시 통과했습니다. [최초 게이트](evidence/full-gate-donor-failure.json)는 보존합니다.

## 5. 검사 결과

- Native/HTTP/프로세스/실제 PG 경로의 최초 정상/중지 시험은 2 passed, 233.58초입니다. composition 주입 수정 후 실제 매니저 PG 14개와 Native 2개를 같은 세션에서 재검증해 16 passed, 397.18초를 확인했습니다. [최종 연결 재검증](evidence/checks/composition-qualified.log)을 따릅니다.
- 정적 검사: lock 확인·ruff·format·mypy 통과입니다. 1,064 source files의 타입 검사가 통과했습니다.
- 실제 PG와 영향 회귀 검사: 77 passed, 370.60초입니다. 실제 PG의 신규 소유자 14개 사례와 기존 게시·runner·시간 경계·큐·동시성, dispatcher/projection/CLI의 단위 회귀를 함께 실행했습니다. 최종 로그는 [pg-regressions](evidence/checks/pg-regressions.log)에 보존합니다.
- 묶음 종료 `pnpm run verify:full`: 2026-11-04 11:11:43 대한민국 표준시에 exit 0으로 끝났습니다. 고정 소스 10,286개가 검사 전후 동일했습니다. [게이트](evidence/full-gate.json), [전체 로그](evidence/checks/full-gate.log), [검사 요약](evidence/full-gate-summary.json)이 정본입니다. 비DB 전체 검사에서는 DB DSN을 loopback port 9로 고정하므로 위 실제 PG 실행과 구분합니다.

최종 전체 검사의 세부 수치는 커널 12,842 passed·5,054 skipped·1 xfailed·342 warnings·79 subtests, 웹 4,682 passed·6 skipped, Node 14개·모바일 61개 통과, 보안 1,121 passed·1,049 skipped·15,727 deselected입니다. 웹 타입·lint·API 타입 대조·빌드도 통과했습니다. lint는 오류 0개·경고 35개입니다. 검사 종료 때 출력된 psycopg pool의 thread/closed logging 정리 메시지는 앞선 P6-A 로그에도 있던 유형입니다. 이를 실제 매니저 실행 실패나 경고 없는 실행으로 보고하지 않습니다.

## 6. 남은 작업

P6-B 전체는 미완료입니다. 예약·dossier의 실제 parent/job/lease/result 소유자, 실제 승인/재개 소유자, 현재 운영 principal 목록과 API/CLI 전역 조립, 생산 capability·모델/도구 계약의 인수, 장시간 실행·입력/lease 만료 후 복구, Cloud 저장 암호화·삭제·내구성, Terraform 구 web 선언이 남습니다. `mgr01`의 기존 dev 한정 admission을 production으로 승격하지 않았습니다. store manager의 실제 PG grant는 확인했지만 그 역할의 전체 Native/H8 경로는 인수하지 않았습니다.

P6-C/D의 비용·GCP 해제·Vercel/Dedicated 배포·실모델 대표 업무·배포 trace·화면·복귀 인수도 남습니다. 웹은 P6-A의 null 대상 pin을 유지합니다. PLAN71 R3-B·R4·R5 미결과 기존 배포·운영 승인 경계를 유지합니다. 커밋·푸시·새 배포는 하지 않았습니다.

검증용 Native/API·독립 PostgreSQL은 모두 종료했습니다. 전체 검사 종료 후 구현 소스는 바꾸지 않았고 커밋도 하지 않았습니다. 이번 구현·검증 코드 20개 파일은 [소스 묶음](evidence/delta-sources.zip), 파일 해시는 [manifest](evidence/manifest.json)에 있습니다.

후속 조립은 [매니저 조립 계약](ASSEMBLY_manager_20261104.md)을 따릅니다. 공식 기술 계약은 [Native background run](https://docs.langchain.com/langsmith/background-run), [custom authentication](https://docs.langchain.com/langsmith/custom-auth), [psycopg transactions](https://www.psycopg.org/psycopg3/docs/basic/transactions.html)과 설치본을 대조했습니다. PG binary의 공식 배포 경로는 [PostgreSQL Windows](https://www.postgresql.org/download/windows/)와 [EDB](https://www.enterprisedb.com/download-postgresql-binaries)입니다.
