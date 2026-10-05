# PLAN68 인계 세션 — 통합 검증 실패 3건 수정

전체 실행의 원래 실패 사실은 [owner-full qualification](evidence/owner-full-20261005/qualification.md)을 따른다. f9073c52 기준 backend10883/3fail/40skip, 웹 이후 미실행이며 결과를 성공으로 바꾸지 않았다.

실제 큐 SQL의 `IN (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1)`이 Nested Loop Semi Join에서 다시 평가되어 **2개 실제 lease**를 만들었다. 합성5000행으로 통계를 만든 후 빈 테이블을 ANALYZE하고 실제 active snapshot run2개를 생성한 조건에서 재현했다: [RED](evidence/queue-limit-20261005/queue-limit-stats2.txt) **1 failed/7 passed**, [실제 계획](evidence/queue-limit-20261005/actual-red-plan.json). 첫 두 실행의6pass는 실패 재현이 아니며, 최초 EXPLAIN 관측기의 재귀 오류도 제품 RED로 세지 않는다.

`PostgresRunQueue.claim_due`의 잠금·LIMIT 선택을 `WITH due AS MATERIALIZED`로 한 번 계산했다. 기존 lease/CAS/RLS/exclusion/current product-preparation linkage 조건과 tick의 single-claim 불변식은 유지했다. [PostgreSQL16 materialization 정본](https://www.postgresql.org/docs/16/queries-with.html#QUERIES-WITH-CTE-MATERIALIZATION)은 별도 계산 계약을 설명한다. 추가8건은 batch limit1/3·실제 lease 수·잠긴 head 건너뜀·제외·타 tenant·동시4worker disjoint·신규/낡은 통계를 검증한다.

실제 원래 settlement 실패(3 reason), hard death2경계, queue/동시성, QA route/title/no-log 센서를 함께 실행: [GREEN](evidence/queue-limit-20261005/queue-limit-green.txt) **47 passed/0 skipped**, exit0, 55.78s. [source](evidence/queue-limit-20261005/source-manifest.json). 전체 verify 재통과는 아직 주장하지 않는다.

새 owner-review 페이지의 실제 제목·실제 seed 미제공 공백을 QA manifest에 넣었다. 임의 UUID를 넣거나 coverage를 완료로 표시하지 않았다. 내가 추적한7개 실행 `.log`는 제한된 credential 패턴 검사 각0 확인 후 동일 bytes/hash `.txt`로 보존하고 링크를 변경했다([retention](evidence/resume-20261006/retention-map.json)). no-log 센서나 ignore에 면제를 추가하지 않았다. 압축 node metadata는 lossless gzip/해시 매핑으로 원래 결과를 유지한다.

공식49와21요구, LOCAL/PILOT/EXPAND gate는 미승격. 다음 실제 구현: 직원 새 응답의 현재 권한 커밋 경합 → 승인 F03 확정 근무의 owner/staff read와 receipt 복구 → 일부 가능 시간 조정/확정/참여자 확인 → M3후속 및 M4/M5/M6. 외부 발송·egress·운영·push/PR/merge/deploy는 미실행/승인대기 범위다.
