# 이전 스크립트 적대적 감사 · migrate_supabase_to_cloudsql.py

감사일 2026-09-03. 스크립트를 실행하지 않았고, 데이터베이스에 접속하지 않았으며, 파일을
고치지 않았다. 판단 근거는 소스 코드, 마이그레이션 106개, kp_migrations 4개, Terraform,
통합테스트, PLAN·운영 문서다.

**판정: 현재 상태로 실행하면 안 된다.** 치명적 2건과 높음 6건이 실행 전에 닫혀야 한다.

---

## 1. 데이터가 조용히 사라지는 경로

### [심각도: 치명적] 원본 DSN이 빈 데이터베이스를 가리키면 "전부 일치"로 성공 종료한다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:61-81` ·
  `src/infrastructure/persistence/data_migration.py:124-147, 163-175, 228-247`
- **무엇이 잘못되나**: `real_tables(source)`가 빈 튜플을 반환하면 모든 방어가 차례로
  공허하게 통과한다. `src_tables = set()` 이므로 `missing = []` 이 되어 거부가 없고,
  `shared = ()` 이므로 `before = {}` 가 되며, `assert_target_is_empty({})`는 `occupied`가
  비어 통과하고, `transfer(source, target, ())`는 반복을 0회 수행하며, `verify({}, {})`는
  `mismatched = []` 로 통과한다. 그 결과 `carried = 0` 으로 "옮겼다: 행 0개" 와
  "표마다 행 수를 견줬고 전부 일치한다." 를 출력하고 `return 0` 한다.

  이 상태를 만드는 입력은 세 가지다. 첫째, 원본 DSN의 데이터베이스 이름이 틀린 경우다.
  스크립트 자신의 사용 예시(`:7-9`)가 원본과 대상 모두에 `/postgres`를 적어 두었으므로
  복사해 쓰다가 어긋나기 쉽다. 둘째, Supabase 브랜치나 복원본을 가리킨 경우다. 셋째,
  가장 위험한 경우로 대상 DSN을 원본 칸에도 붙여넣었고 대상이 아직 비어 있는 경우다.

  `assert_can_bypass_rls`는 이것을 막지 못한다. 그 단언은 연결과 역할을 보는 검사이므로
  어떤 데이터베이스에서도, 빈 데이터베이스에서도 통과한다. 이 모듈의 방어는 전부
  '역할이 RLS를 우회하는가'를 향해 있고, '원본에 옮길 것이 실제로 있는가'를 묻는 단언은
  하나도 없다. 따라서 관측되는 결과가 이 모듈이 막으려던 것과 완전히 같아진다. 성공을
  보고하고 0행을 옮긴다. 그리고 `docs/plans/PLAN_62_production_platform_v2.md:805`의
  Phase 8이 그 뒤에 레거시를 정리한다.
- **고치는 법**: `assert_source_is_not_empty(before, tables)`를 추가해 `len(tables) == 0`
  또는 `sum(before.values()) == 0` 이면 거부한다. 그 위에 `--expect-tables 173`
  `--expect-rows-at-least N`을 필수 인자로 두고, 사전 점검이 출력한 값을 실제 실행이 다시
  단언하게 한다. 최소 조치는 `scripts/db/migrate_supabase_to_cloudsql.py:61` 다음 줄에
  `if not tables: raise MigrationRefused(...)` 하나다.

### [심각도: 치명적] 문서화된 대안 경로를 쓰려면 유일한 방어를 꺼야 하고, 끄면 원본 쪽 방어까지 함께 사라진다

- **위치**: `src/infrastructure/persistence/data_migration.py:79-100` ·
  `scripts/db/migrate_supabase_to_cloudsql.py:58-59` ·
  `docs/operations/REMAINING_WORK_20260903.md:191-194`
- **무엇이 잘못되나**: 운영 문서가 대안을 이렇게 정해 두었다. cloudsqlsuperuser 가
  우회하지 못하면 '대상 표의 소유자가 NO FORCE ROW LEVEL SECURITY 로 잠시 풀고
  되돌리는 경로로 바꾼다'.

  그런데 NO FORCE 는 `rolbypassrls` 값을 바꾸지 않는다. 따라서 그 대안을 택해도
  `data_migration.py:94`의 조건 `not (is_super or bypasses)`가 여전히 참이라 대상 연결이
  거부된다. 즉 문서가 정한 대안은 코드가 허용하지 않는 경로이고, 전환 창 안에서 이것을
  마주한 운영자는 단언을 지우거나 우회하게 된다.

  핵심은 그다음이다. `assert_can_bypass_rls`는 함수 하나이고
  `scripts/db/migrate_supabase_to_cloudsql.py:58-59`에서 원본과 대상 양쪽에 같은 함수로
  걸린다. 따라서 대상을 통과시키려고 그 단언을 무력화하면 원본 쪽 검사가 함께 사라진다.
  그리고 원본 쪽 검사가 바로 조용한 손실을 막는 유일한 장치다. 결과적으로 대상 권한
  문제를 풀려는 조치가 원본 손실 방어를 제거한다.

  덧붙여 NO FORCE 를 표 173개에 걸고 되돌리는 절차에는 도구도, 테스트도, 사후 확인도
  없다. 되돌림이 일부라도 빠지면 `storeos-migration-dsn` 자격증명이 테넌트 경계를 넘는
  접근을 영구히 보유하게 되고, 그것을 발견하는 센서가 없다.
- **고치는 법**: 첫째, 단언을 `assert_source_can_bypass_rls`와
  `assert_target_can_accept_writes` 둘로 나눈다. 대상 쪽 우회가 원본 쪽 검사를 구조적으로
  건드리지 못하게 하는 것이 목적이다. 둘째, NO FORCE 경로를 `--target-owner-no-force`
  모드로 코드에 구현한다. 이 모드는 `pg_class.relforcerowsecurity`의 사전 상태를 기록하고,
  해제하고, 적재하고, 복원한 뒤, 표 173개 전부에 대해 `relforcerowsecurity = true`를 다시
  단언해야 하며, 하나라도 어긋나면 0으로 끝내지 않아야 한다. 셋째, 그 재단언을 상시 센서
  테스트로도 남긴다.

---

## 2. 높음

### [심각도: 높음] 지식 플레인 구분을 코드가 강제하지 않는다. 겨누면 AGE 그래프가 통째로 보이지 않는다

- **위치**: `src/infrastructure/persistence/data_migration.py:103-112`(특히 106행의
  `schemaname='public'` 과 109행의 `lightrag[_]%` 제외) ·
  `src/infrastructure/okf/age_adapter.py:150, 159, 175` · `.infra/context.md:73` ·
  `scripts/ops/provision_db_credentials.py:55`
- **무엇이 잘못되나**: 지식 플레인은 별도 데이터베이스다. 마이그레이션이 `kp_migrations/`
  로 분리돼 있고, 역할이 `kp_app`(읽기)과 writer로 분리돼 있으며, 연결 문자열이
  `KP_APP_DATABASE_URL` 과 `KP_DATABASE_URL` 로 분리돼 있다.
  `scripts/ops/provision_db_credentials.py:55`가 'OKF(외부 지식) LightRAG 4-store 가 사는
  데이터베이스. kp_migrations/ 가 여기에 간다'라고 명시한다.

  그런데 이 스크립트에는 '이 DSN이 상태 플레인인가'를 확인하는 단언이 없다. 구분이
  지켜지는 이유는 우연이다. 지식 플레인을 원본으로 겨누면 대상에 `okf_embeddings` 와
  `okf_source_audit` 가 없으므로 `assert_schemas_match`가 `missing` 을 채워 거부하고,
  대상으로 겨누면 상태 플레인 표 173개가 없어 역시 거부한다. 즉 표 집합이 다르다는 부수
  효과가 막아 주는 것이지, 설계가 막는 것이 아니다.

  그리고 재사용하면 조용히 깨진다. AGE는 그래프의 정점과 간선을 `ag_catalog` 및 그래프별
  스키마에 둔다(`age_adapter.py:175`의 `create_graph(okf)`, 150행과 159행의
  `SET search_path = ag_catalog, public`). 그런데 `real_tables`는 `schemaname='public'` 으로
  고정돼 있다(`data_migration.py:106`). 따라서 이 도구를 지식 플레인에 쓰면 okf 그래프
  전체가 목록에 잡히지 않고, 첫 번째 항목의 기전에 따라 그 누락이 '전부 일치'로 보고된다.

  마지막으로 109행의 `lightrag[_]%` 제외가 플레인 구분을 흐린다. LightRAG의 4-store 표는
  지식 플레인에 살지 상태 플레인에 살지 않는다(`deploy/local/ingest-worker/smoke_ingest.py`
  135행과 143행이 kp-db에서 그 표를 센다). 상태 플레인 이전 코드에 그 제외가 들어 있으면,
  다음 사람은 '이 도구가 LightRAG도 다룬다'라고 읽고 지식 플레인까지 덮는다고 오해할 수
  있다. 실제로는 덮지 않는다.
- **고치는 법**: 첫째, 양쪽 DSN이 상태 플레인인지 확인하는 단언을 추가한다. 예를 들어
  `to_regclass('storeos_meta.schema_migrations')`가 대상에 존재하고
  `to_regclass('public.okf_embeddings')`가 양쪽 모두에 존재하지 않을 것을 요구하면 플레인
  오지정이 즉시 거부된다. 둘째, 109행의 `lightrag[_]%` 제외를 지우고, 대신 '이 도구는
  상태 플레인 전용이며 지식 플레인은 다른 계획이 소유한다'를 문서 첫 줄에 적는다. 셋째,
  지식 플레인 이전을 별도 작업으로 등재한다. `docs/operations/REMAINING_WORK_20260903.md`
  그룹 6의 항목 4개는 전부 Cloud SQL 대상이고, 지식 플레인 데이터를 `storeos-kp-db` 로
  옮기는 작업을 소유한 항목이 없다.

### [심각도: 높음] 열의 자료형을 대조하지 않은 채 BINARY COPY를 쓴다

- **위치**: `src/infrastructure/persistence/data_migration.py:115-121`(`SELECT column_name`
  만 조회) · 124-147(대조) · 192-201(전송) · 주장은 같은 파일 27행
- **무엇이 잘못되나**: 모듈 문서가 'assert_schemas_match 가 이름과 순서까지 본다(BINARY
  COPY 전제)'라고 적었는데, 순서는 필요조건이지 충분조건이 아니다. 바이너리 COPY는 스칼라
  열에 자료형 표지를 싣지 않고 받는 쪽이 자기 열의 자료형으로 해석한다. 따라서 폭이 같은
  자료형 사이의 교체는 오류를 내지 않고 값만 바뀐다. 예를 들어 timestamp 와 timestamptz
  (둘 다 8바이트 정수 마이크로초), int8 과 float8, int4 와 date(둘 다 4바이트), bool 과
  1바이트 문자형이 그런 짝이다.
- **완화 근거(등급 하향 사유)**: 위험한 자료형이 이 스키마에 없다. 마이그레이션 106개에
  CREATE TYPE 과 CREATE DOMAIN 이 하나도 없어 열거형과 복합형의 OID 불일치 문제가 없고,
  CREATE EXTENSION 도 없으며, bytea 열이 0개이고, 파티션 표와 저장 생성열도 없다.
  배열은 `text[]` 와 `uuid[]` 뿐이라 원소 OID가 내장형으로 안정적이고, jsonb(참조 161건)의
  바이너리 표현은 판을 넘어 안정적이다. 따라서 남는 노출은 Supabase 실물과 마이그레이션
  파일 사이의 드리프트 하나다. 다만 드리프트가 한 건이라도 실측되면 이 항목은 곧바로
  치명적이며, `numeric(4,3)`(`migrations/0031_agent_soft_memory.sql:21`)과
  double precision 열이 실재하므로 손상 대상이 금액과 지표에 인접한다.
- **고치는 법**: `_columns`를 `pg_attribute`에서 attname, `atttypid::regtype::text`,
  atttypmod, attnotnull 을 함께 읽도록 바꾸고 튜플 전체를 대조한다. 그리고
  `test/integration/test_supabase_to_cloudsql_migration.py:180`의 열 순서 거부 테스트와 짝이
  되는 자료형 변경 거부 테스트를 추가한다. 지금 그 테스트가 없는 이유는 코드가 자료형을
  보지 않기 때문이다.

### [심각도: 높음] `_columns`가 권한으로 걸러지는 뷰를 쓴다. 양쪽이 함께 비면 대조가 공허하게 통과한다

- **위치**: `src/infrastructure/persistence/data_migration.py:115-121`, 대조는 142-146
- **무엇이 잘못되나**: `information_schema.columns`는 현재 역할이 어떤 권한이라도 가진 열만
  보여 준다. 그런데 BYPASSRLS 는 역할 속성이지 권한이 아니므로 SELECT 권한을 주지
  않는다. 따라서 `assert_can_bypass_rls`를 통과한 역할이 특정 표에 대해 열을 0개로 볼 수
  있다. 양쪽이 모두 빈 튜플을 반환하면 `src_cols != dst_cols`가 거짓이 되어 그 표는 아무
  열도 대조하지 않은 채 통과한다. 비어 있는 기준이 '전부 통과'로 읽히는 자리다. 같은
  모듈의 `real_tables`는 권한으로 걸러지지 않는 `pg_tables`를 쓰므로, 두 조회가 구조적으로
  서로 다른 가시성을 본다.
- **고치는 법**: `pg_attribute`와 `pg_class`에서 `attnum > 0 AND NOT attisdropped`
  `ORDER BY attnum` 으로 읽는다. 이 경로는 권한으로 걸러지지 않고 삭제된 열도 정확히
  제외한다. 그리고 `pg_tables`가 나열한 표에 대해 `_columns`가 빈 튜플을 반환하면 거부한다.

### [심각도: 높음] 전 구간 트랜잭션이 없다. 중간 실패는 되돌릴 수 없는 부분 이전을 남기고 복구 도구가 없다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:53-54`(양쪽 `autocommit=True`) ·
  `src/infrastructure/persistence/data_migration.py:192-201`
- **무엇이 잘못되나**: 표마다 COPY FROM 이 독립적으로 커밋된다. 173개 중 90번째에서
  실패하면 89개는 적재되고 1개는 부분 적재이며 83개는 비어 있는 상태가 남는다. 그리고 그
  89개는 전부 `session_replication_role = replica`(185행)로 외래키 검사를 끈 채 들어갔고,
  이후 어디에서도 재검증되지 않는다.

  재실행은 `assert_target_is_empty`가 거부하며 이것은 옳은 동작이다. 그런데 그 오류 문장이
  지시하는 '대상을 비운 뒤 실행하라'를 수행할 도구가 없다. 외래키로 얽힌 표 173개를
  비우려면 TRUNCATE CASCADE 가 필요한데, 문서 어디에도 그 명령이나 Cloud SQL 시점 복구
  경로가 적혀 있지 않다.
- **완화 근거(등급 하향 사유)**: `infra/terraform/modules/data/main.tf:58-66`에 시점 복구가
  켜져 있고(`point_in_time_recovery_enabled = true`, 트랜잭션 로그 7일, 백업 14개), 이
  시점의 대상에는 다른 데이터가 없다. 실패는 0이 아닌 종료 코드로 즉시 드러난다.
- **고치는 법**: 대상 연결만 `autocommit=False`로 열고 `verify` 통과 뒤 한 번 커밋한다.
  그러면 중간 실패가 구조적으로 빈 상태로 되돌아가고 재실행이 안전해진다. 단일 트랜잭션이
  너무 크면 `truncate_target()` 보조 함수와 `--resume`을 두고, 시점 복구 지점을 되돌림
  경로로 문서에 명시한다.

### [심각도: 높음] `verify`가 실패하면 이미 커밋된 상태인데 "이전하지 않았다"라고 보고한다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:74-76` · 97-100 ·
  `src/infrastructure/persistence/data_migration.py:243-246`
- **무엇이 잘못되나**: `verify`는 `transfer`(74행)와 `sync_sequences`(75행)가 이미 커밋된 뒤
  76행에서 돈다. 그것이 던지는 `MigrationRefused`를 사전 점검 단계의 거부와 같은 처리부가
  받아서 "이전하지 않았다:" 를 출력하고 종료 코드 2를 낸다.

  실패 시나리오는 이렇다. 살아 있는 원본에서 62행의 행 수 집계와 그 표의 COPY 사이에 행
  하나가 들어오면 대상 수가 커지고 `verify`가 발화한다. 운영자는 '이전하지 않았다'와 종료
  코드 2를 읽고 대상이 손대지 않은 상태라고 판단한다. 그 판단은 정반대다. 종료 코드 2를
  '아무 일도 없었으니 재시도해도 안전하다'로 해석하는 자동화가 있다면 그 해석도 틀린다.
- **고치는 법**: 전송 이후의 실패를 `MigrationIncomplete` 같은 별도 예외와 별도 종료
  코드(예를 들어 3)로 분리한다. 문장에는 '행이 이미 커밋돼 있다'와 필요한 정리 절차를
  명시한다.

### [심각도: 높음] 행 수 일치는 내용 일치가 아니다. 원본을 멈추라는 요구가 어디에도 없다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:62`(사전 집계) 대 74행(전송) ·
  `src/infrastructure/persistence/data_migration.py:150-160, 185, 228-247`
- **무엇이 잘못되나**: 원본 행 수는 전부 앞에서 세는데 `autocommit=True` 이므로 표 173개의
  집계가 각각 다른 스냅숏이다. 전송도 표마다 또 다른 스냅숏이다. 일관된 읽기를 고정하는
  장치가 없다. REPEATABLE READ 도, 내보낸 스냅숏도, 자문 잠금도, 원본을 읽기 전용으로
  만들라는 지시도 없다.

  조용한 경로는 이렇다. B 표의 집계와 복사 사이에 행 하나가 지워지고 하나가 들어오면 행
  수는 그대로 일치한다. 그런데 새로 들어온 자식 행이 참조하는 부모 행은 A 표가 이미 복사된
  뒤에 생겼다. 외래키 트리거가 꺼져 있으므로(185행) 그 고아 행은 오류 없이 커밋되고,
  트리거를 되살린 뒤에도 재검증이 없다. 결과적으로 참조 무결성이 깨진 대상 위에 '표마다
  행 수를 견줬고 전부 일치한다'가 출력된다.

  계획서가 정한 완화책도 코드에 없다. `docs/plans/PLAN_62_production_platform_v2.md:866`은
  '읽기 전용 이중 기록 기간을 두고 대조한다'라고 적었는데, 스크립트에는 읽기 전용 기간도
  이중 기록도 대조 재실행도 없다.
- **완화 근거(등급 하향 사유)**: 같은 계획서 747행 이하가 대상 환경이 아직 아무에게도
  열려 있지 않다고 적었고, 로컬 관통 실행이 옮긴 총량이 24행이므로 현재 원본의 쓰기 압력이
  낮다. 그리고 행 수가 어긋나는 흔한 경우는 시끄럽게 잡힌다.
- **고치는 법**: 두 연결을 REPEATABLE READ 로 열고 집계와 복사를 같은 스냅숏 안에 두는
  것이 정공법이다. 더 간단한 대안은 원본을 그 시간 동안 읽기 전용으로 두도록 요구하고
  그것을 단언하는 것이다. 어느 쪽이든 트리거를 되살린 뒤 외래키별 고아 행 수를 세는 확인
  절차를 추가해야 한다. 실행 기록에 적힌 '고아 행 0건'은 24행에 대한 수작업 확인이지
  코드의 단계가 아니다.

---

## 3. 중간

### [심각도: 중간] `--dry-run`이 Cloud SQL 고유의 미지수 두 가지를 건드리지 않는다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:70-72` · 약속한 문장은 같은 파일
  12-13행
- **무엇이 잘못되나**: 사전 점검은 `transfer`(74행) 앞에서 반환한다. 따라서
  `SET session_replication_role = replica`(`data_migration.py:185`, 상위 권한이 필요한
  매개변수)를 한 번도 실행하지 않고, 대상에 COPY FROM STDIN 을 한 번도 시도하지 않는다.
  그런데 그 둘이 바로 `docs/operations/REMAINING_WORK_20260903.md:192-194`가 미지수로 적어
  둔 Cloud SQL 권한이다. 문서는 '권한과 스키마 일치를 확인할 수 있다. 전환 당일에 처음
  알게 되는 것을 줄인다'라고 약속하는데, 스키마 쪽은 지켜지고 권한 쪽은 절반만 지켜진다.
- **고치는 법**: 사전 점검 모드에서 둘을 추가로 수행한다. 먼저
  `SET session_replication_role = replica`를 걸고 곧바로 되돌린다. 다음으로 자동 커밋을 끈
  트랜잭션 안에서 실제 표 하나에 빈 바이너리 스트림으로 COPY FROM STDIN 을 수행하고 그
  트랜잭션을 되돌린다.

### [심각도: 중간] `finally`의 복원문이 원인 예외를 덮고, 실패한 표 이름이 어디에도 남지 않는다

- **위치**: `src/infrastructure/persistence/data_migration.py:185-189` ·
  `scripts/db/migrate_supabase_to_cloudsql.py:101-103`
- **무엇이 잘못되나**: 가장 흔한 실패는 전송 도중 연결이 끊기는 것이다. 그때 188-189행의
  `finally`가 이미 끊긴 그 연결에 `SET session_replication_role = DEFAULT`를 실행하므로 새
  `psycopg.OperationalError`가 `finally` 안에서 발생한다. 그 새 예외가 전파되고 원래의 COPY
  오류는 `__context__`로 밀려난다. 그런데 101-103행의 처리부는 `type(exc).__name__`과
  exc 만 출력하고 역추적도 `__context__`도 내지 않는다. 따라서 운영자는 '연결이 이미
  닫혔다'만 보고 진짜 원인을 보지 못한다. 여기에 더해 `transfer`(195-201행)는 표 단위
  진행 상황을 하나도 출력하지 않으므로, 173개 중 어디까지 갔는지 알려 주는 기록이 남지
  않는다.
- **고치는 법**: 표마다 이름과 이동 행 수를 즉시 출력한다. `finally`의 복원문을 자체
  `try/except`로 감싸 원래 예외를 대체하지 못하게 한다. 그리고 현재 표 이름을 붙여 다시
  던진다.

### [심각도: 중간] 시퀀스는 스키마 대조 대상이 아니다. 양쪽 어느 방향의 불일치도 사전에 걸리지 않는다

- **위치**: `src/infrastructure/persistence/data_migration.py:204-225` · 스키마 대조는
  124-147(표만 본다)
- **무엇이 잘못되나**: 두 방향 모두 사전에 잡히지 않는다. 원본에만 있는 시퀀스는
  221-223행의 `setval`이 UndefinedTable 로 죽는데, 그 시점은 `transfer`가 이미 커밋된
  뒤이므로 종료 코드 1과 함께 부분 이전이 남는다. 반대로 대상에만 있는 시퀀스는 아무도
  설정하지 않아 1에 머물고, 운영 첫 삽입이 기본키 충돌로 죽는다. 후자는 이 함수 자신의
  문서(207-208행)가 경고하는 바로 그 실패가 검사되지 않는 방향에서 오는 경우다.
- **완화 근거(등급 하향 사유)**: 이 스키마의 시퀀스는 2개뿐이다
  (`migrations/0084_okf_upload_rate_events.sql:15`의 bigserial,
  `migrations/0003_durable.sql:23`의 항등 열). 계획서 실행 기록의 '시퀀스 2개'와 일치한다.
  다만 bigserial 이 하나 늘 때마다 노출도 함께 늘어난다.
- **고치는 법**: `assert_schemas_match` 안에서 양쪽 `pg_sequences`를 대조하고 차이가 있으면
  쓰기 전에 거부한다.

### [심각도: 중간] 연결 문자열 두 개를 명령줄 인자로 받는다. 도구 자신의 규칙과 배치 방식 양쪽에 어긋난다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:86-87`(둘 다 `required=True`,
  환경변수 대체 경로 없음) · 주장은 같은 파일 22-24행
- **무엇이 잘못되나**: 문서는 암호가 들어 있으므로 연결 문자열을 출력하지 않는다고 밝힌다.
  그런데 명령줄 인자는 출력보다 노출이 크다. 셸 이력과 ps 출력에 남고, 문서가 지정한
  방식대로 Cloud Run Job으로 돌리면 Job 명세와 감사 로그에 남는다. 그 저장소들은 Secret
  Manager와 다른 보존 기간과 접근 권한을 갖는다. 이 레포의 다른 데이터베이스 작업은 전부
  Secret Manager에서 환경변수로 받는다(`infra/terraform/modules/runtime/main.tf:78-81`).
  이 스크립트만 예외다. 더구나 Supabase의 Postgres 연결 문자열은 시크릿으로 존재하지도
  않는다. `infra/terraform/envs/prod/main.tf:127-129`에 있는 셋은 REST API 자격증명이지
  연결 문자열이 아니다.
- **고치는 법**: `STOREOS_SOURCE_DSN` 과 `STOREOS_TARGET_DSN` 환경변수를 1차 입력으로 받고
  명령줄 인자는 로컬 개발용으로만 남긴다. `supabase-db-dsn` 시크릿을 신설하고 Job에
  마운트한다.

### [심각도: 중간] 실행 환경이 실제로는 준비돼 있지 않다. 문서가 가리키는 Job은 다른 스크립트를 돌린다

- **위치**: `docs/operations/REMAINING_WORK_20260903.md:196-198` 대
  `infra/terraform/modules/runtime/main.tf:66-82, 395-421`
- **무엇이 잘못되나**: 운영 문서는 'store-os-migrate Cloud Run Job 이 이미 만들어져
  있으므로 그것을 쓴다'라고 적었다. 그런데 그 Job의 args 는
  `["scripts/db/migrate_storeos.py"]`(72행)로 스키마 마이그레이션이라는 다른 프로그램이고,
  마운트된 시크릿에 원본 연결 문자열이 없다. `infra/terraform/` 전체에서
  `migrate_supabase_to_cloudsql.py`를 참조하는 Job은 하나도 없다.

  따라서 전환 창 전에 세 가지를 정해야 한다. 첫째, Job을 새로 만들거나
  `gcloud run jobs execute --args` 로 돌려야 하는데 후자는 바로 앞 항목의 노출 경로다.
  둘째, 형제 Job들은 `timeout_seconds = 1200`(20분)과 `max_retries = 0`을 쓴다(75-76행).
  공용 인터넷 구간을 지나는 표 173개 전송이 20분을 넘으면 COPY 도중에 종료되고, 그것이 앞의
  부분 이전 상태다. 셋째, 송신이 PRIVATE_RANGES_ONLY 이므로 Supabase에는 Cloud NAT가
  아니라 기본 인터넷 경로로 나간다. Supabase 쪽에 네트워크 제한이 켜져 있으면 그 송신
  주소는 고정되지 않아 거절된다.
- **고치는 법**: Job을 Terraform에 명시적으로 추가하고, 전량 전송을 한 번 실측한 값으로
  timeout_seconds 를 잡으며, 두 연결 문자열을 시크릿으로 마운트한다. 그리고 창을 열기 전에
  Supabase의 네트워크 제한 설정을 확인한다.

### [심각도: 중간] 서버 인증서를 검증하지 않는다. 실사용자 데이터가 공용 인터넷 구간을 지난다

- **위치**: `scripts/db/migrate_supabase_to_cloudsql.py:53-54` · sslmode 를 지정하거나
  요구하는 코드가 없음
- **무엇이 잘못되나**: 양쪽 서버가 암호화를 강제하므로
  (`infra/terraform/modules/data/main.tf:55`의 `ssl_mode = "ENCRYPTED_ONLY"`) 연결 자체는
  TLS다. 그러나 libpq의 기본값 `sslmode=prefer`는 인증서도 호스트명도 검증하지 않는다.
  그리고 Supabase 구간은 사용자 데이터 전량이 공용 인터넷을 지나는 구간이다.
- **고치는 법**: sslmode 가 verify-full 이 아닌 연결 문자열을 거부한다. 파싱은
  `scripts/db/migrate_storeos.py:33-38`이 이미 쓰는 `psycopg.conninfo.conninfo_to_dict`를
  그대로 쓴다. Supabase의 CA 번들을 sslrootcert 로 지정한다.

---

## 4. 낮음

- `data_migration.py:158, 197-198, 216, 222`가 식별자를 f-string으로 끼워 넣는다. 값의
  출처가 `pg_tables`와 `pg_sequences`이므로 주입 경로는 아니다. 다만 같은 레포의
  `scripts/db/migrate_storeos.py:69-74`가 `psycopg.sql.Identifier`와 Literal 을 쓰므로
  일관되지 않다.
- `assert_target_is_empty`가 shared 로 호출되므로
  (`scripts/db/migrate_supabase_to_cloudsql.py:63-64`) 대상에만 있는 표는 비어 있는지
  검사하지 않는다. 이전 시도가 남긴 표가 조용히 데이터를 유지한다.
- `run()`이 사전 점검과 실제 이전 모두에 0을 반환한다(72행, 81행). 자동화가 종료
  코드만으로 둘을 구분하지 못한다.
- `test/integration/test_supabase_to_cloudsql_migration.py:135`가 공용 개발 데이터베이스
  storeos 에 `setval(..., 4242, true)`를 걸고 되돌리지 않는다.

---

## 5. 지식 플레인 구분에 대한 직답

결론부터 말하면, 이 스크립트는 구분을 지키기는 하지만 강제하지는 않는다.

지식 플레인이 별도 데이터베이스라는 사실은 레포 전체에 일관되게 기록돼 있다.
`.infra/context.md:73`이 'self-host PG16+AGE+pgvector, 별도 DB'라고 적었고,
`scripts/ops/provision_db_credentials.py:55`가 `kp_migrations/`의 목적지를 명시하며,
`deploy/local/README.md:6`이 Supabase 관리형에 AGE를 설치할 수 없어 분리했다는 근거까지
남겼다. 이전 스크립트가 실수로 지식 플레인을 건드리면 `assert_schemas_match`가 표 집합
차이로 거부하므로, 오늘 당장 잘못 겨눈다고 데이터가 사라지지는 않는다.

문제는 그 보호가 설계가 아니라 부수 효과라는 점이다. 2절의 첫 높음 항목에 적은 대로 세
가지가 남는다. 첫째, 플레인 신원을 확인하는 단언이 없다. 둘째, `real_tables`가
`schemaname='public'` 으로 고정돼 있어 이 도구를 지식 플레인에 재사용하면 AGE 그래프가
통째로 목록에서 빠지고 그 누락이 성공으로 보고된다. 셋째, `lightrag[_]%` 제외가 상태 플레인
코드에 들어 있어 다음 사람이 이 도구의 적용 범위를 넓게 오해할 여지를 만든다. 그리고 지식
플레인 데이터를 `storeos-kp-db`(10.20.0.2) 로 옮기는 작업을 소유한 계획 항목이 없다.
`REMAINING_WORK_20260903.md` 그룹 6의 4개 항목은 전부 Cloud SQL을 향한다.

---

## 6. 봤고 문제 없다

다음 영역은 확인했고 결함을 찾지 못했다. 이 항목들은 잘 설계돼 있다. 특히 앞의 네 가지는
따로 확인을 요청받은 것이라 결론을 먼저 적는다.

### 6.1 큰 표를 메모리에 전부 올리는가 · 트랜잭션이 얼마나 긴가

**올리지 않는다.** `transfer`(`data_migration.py:192-201`)는 원본의 COPY TO 를 반복자로
받아 청크 단위로 대상의 COPY FROM 에 그대로 쓴다. `fetchall()`도, 리스트 누적도, 임시 파일도
없다. 두 연결 사이를 직접 잇는 이 형태는 psycopg 공식 문서가 제시하는 표준 방식이고, 헤더와
트레일러를 이중으로 쓰는 결함도 없다. 표가 아무리 커도 메모리 사용은 청크 하나 크기다.

**트랜잭션은 오히려 너무 짧다.** 두 연결 모두 `autocommit=True`이므로
(`scripts/db/migrate_supabase_to_cloudsql.py:53-54`) 표 하나의 COPY 가 각각 독립적으로
커밋된다. 즉 173개를 감싸는 트랜잭션이 없다. 길어서 문제가 아니라 없어서 문제이며, 그
결과가 2절의 '전 구간 트랜잭션이 없다' 항목이다. 잠금 유지 시간이나 WAL 팽창 같은 긴
트랜잭션 위험은 이 스크립트에 없다.

### 6.2 시퀀스 채번을 옮기는가

**옮긴다.** `sync_sequences`(`data_migration.py:204-225`)가 원본의 `pg_sequences`에서
`schemaname='public'` 인 시퀀스를 나열하고, 각 시퀀스 관계에서 `last_value`와 `is_called`를
직접 읽어 대상에 `setval(name, last_value, is_called)`를 건다. 통계 추정이 아니라 실제
값이며, `is_called`까지 옮기므로 다음 채번이 한 칸 어긋나는 문제도 없다.

동작은 실증돼 있다. `test_sequences_are_carried_over`
(`test/integration/test_supabase_to_cloudsql_migration.py:129-142`)가 원본에 4242를 걸고
대상에서 되읽어 확인하며, `PLAN_62` 실행 기록도 '시퀀스 2개' 이동과 되읽기 확인을 남겼다.
이 스키마의 시퀀스는 실제로 2개다(`migrations/0084_okf_upload_rate_events.sql:15`의
bigserial, `migrations/0003_durable.sql:23`의 항등 열). 남은 결함은 옮기지 못하는 것이
아니라 스키마 대조가 시퀀스를 보지 않는 것이며, 그것은 3절에 중간으로 적었다.

### 6.3 부분 실패 시 되돌리는 경로가 있는가

**코드에는 없다.** 되돌리는 함수도, `--rollback` 인자도, 대상을 비우는 도구도 없다.
`assert_target_is_empty`의 오류 문장이 '대상을 비운 뒤 실행하라'라고 지시하지만 그것을
수행할 코드가 레포에 없고, 외래키로 얽힌 표 173개를 비우려면 TRUNCATE CASCADE 가 필요한데
그 명령도 문서에 없다.

**인프라에는 있다.** `infra/terraform/modules/data/main.tf:58-66`에 시점 복구가 켜져 있고
(`point_in_time_recovery_enabled = true`, 트랜잭션 로그 7일, 백업 14개) 인스턴스에
`deletion_protection = true`가 걸려 있다(34행). 그리고 이 스크립트는 원본에 쓰지 않으므로
Supabase 자체가 사실상의 되돌림 지점이다. 다만 그 셋 중 어느 것도 스크립트나 운영 문서의
복구 절차로 적혀 있지 않다. 즉 되돌릴 수단은 있는데 그것을 가리키는 문장이 없다.

### 6.4 시간대·숫자 정밀도·NULL 취급에서 값이 손상되는가

**이 스키마 안에서는 손상 자리를 찾지 못했다.** 근거는 다음과 같다.

- **시간대**: 마이그레이션 106개에 `timestamp without time zone` 열이 0개다. 전부
  timestamptz 다. 따라서 바이너리 COPY가 같은 8바이트를 다른 시간대 의미로 해석하는
  가장 위험한 짝이 실재하지 않는다.
- **숫자 정밀도**: `numeric(4,3)`과 double precision 이 실재하지만, 바이너리 COPY의 numeric
  전송 형식은 십진 자릿수를 그대로 싣는 무손실 형식이고 float8 도 IEEE754 8바이트를 그대로
  옮긴다. 문자열을 거치지 않으므로 반올림이 끼어들 자리가 없다.
- **NULL**: 바이너리 COPY는 NULL을 길이 -1로 싣는다. 빈 문자열과 구분되며, 이 스크립트는
  값을 파이썬으로 역직렬화하지 않고 바이트를 그대로 통과시키므로 변환 계층 자체가 없다.
- **JSON**: jsonb 참조가 161건인데 jsonb 바이너리 형식은 판 바이트 1 + 텍스트 표현이고
  PG 9.4 이후 안정적이다. 원본이 PG 15나 17이고 대상이 PG 16이어도 호환된다.
- **바이너리**: bytea 열이 0개다.
- **배열**: `text[]`와 `uuid[]` 뿐이다. 배열 바이너리는 원소 자료형 OID를 함께 싣는데,
  내장형이라 두 데이터베이스에서 OID가 같다. 사용자 정의형 배열이었다면 OID가 달라 거절됐을
  것인데, `CREATE TYPE`이 0건이라 그 경우가 없다.

**다만 이 결론은 마이그레이션 파일 기준이다.** Supabase 실물에 파일에 없는
`ALTER TABLE ... TYPE` 이 적용돼 있으면 위 근거가 전부 무너지고, 그때는 자료형을 대조하지
않는 2절 항목이 곧바로 치명적이 된다. 그 대조는 8절에 적은 대로 하지 못했다.

### 6.5 그 밖에 확인하고 문제를 찾지 못한 것

- **디스크 노출**: 덤프 파일을 만들지 않는다. 파일 수명과 권한을 따로 관리할 필요가 없다.
- **행 수 대조가 걸러지지 않는가**: `table_counts`가 원본과 대상 모두
  `assert_can_bypass_rls`를 통과한 같은 연결로 센다. 대조 자체가 RLS로 걸러지는 함정을
  피했다. 이것이 이 도구에서 가장 잘된 판단이다.
- **통계값 오용**: `pg_class.reltuples` 대신 실제 `count(*)`를 쓴다(150-160행).
- **중복 생성**: `assert_target_is_empty`(163-175행)가 두 번째 실행을 거부하므로 행이 두
  배가 되는 경로가 없다. 재실행 안전성은 멱등이 아니라 거부로 확보돼 있다.
- **외래키 순서와 순환**: 외래키 358개의 순서를 풀지 않고
  `session_replication_role = replica`로 넘긴 판단은 타당하다. 참조 대상 분포가 tenants
  147건, stores 68건으로 중심이 뚜렷하고 순환 참조가 보이지 않는다. 파티션 표도 없다.
- **다른 스키마로의 참조**: 마이그레이션 106개에 `auth.` 와 `storage.` 참조가 0건이다.
  Supabase Auth 스키마를 옮기지 않아 외래키가 깨지는 문제는 없다. Auth 이전은 `PLAN_63`이
  소유한다. `app` 스키마는 함수만 담고 표가 없으므로 옮길 데이터가 없다.
- **마이그레이션 이력 표**: `storeos_meta.schema_migrations`
  (`scripts/db/migrate_storeos.py:136-146`)가 public 밖에 있으므로 대상에 마이그레이션을
  먼저 적용해도 `assert_target_is_empty`가 잘못 발화하지 않는다. 준비 절차와 방어가
  충돌하지 않는다.
- **마이그레이션 내부의 INSERT**: 0045와 0046의 INSERT는 기존 표에서 읽어 오는 소급
  채움이므로 빈 대상에서는 0행을 넣는다. 대상 비어 있음 검사를 방해하지 않는다.
- **트리거 억제**: `migrations/0046_soft_memory_retention_health.sql:70-72`의 tenants
  AFTER INSERT 트리거는 복제 모드에서 정확히 억제된다. 대상 표의 행은 원본에서 그대로
  복사되므로 이 억제가 옳다.
- **거부 경로의 테스트**: 권한 없는 역할, 비어 있지 않은 대상, 대상에 없는 표, 열 순서
  차이, 행 수 불일치의 다섯 가지 거부가 전부 실 데이터베이스로 검증돼 있다
  (`test_supabase_to_cloudsql_migration.py:146-200`). 축소판 스키마가 아니라 실 스키마
  173개를 쓴다. 대역으로 때우지 않은 판단이 옳다.

---

## 7. 빠져 있는 것

- 원본이 비지 않았다는 단언. 1절의 첫 항목이다.
- 자료형 대조와 그 테스트. 열 순서 거부 테스트는 있고 자료형 거부 테스트는 없다. 코드가
  자료형을 보지 않기 때문이다.
- 전송 자체의 검증 범위. `PLAN_62:764`가 '로컬 실 DB 두 개로 관통 검증했다'라고 적었고 실행
  기록은 '행 24개'다. 통합테스트의 `_seed`(76-91행)는 tenants 와 stores 에만 행을 넣는다.
  즉 173개 중 171개는 0 대 0 으로 대조됐다. jsonb 값 하나, `text[]` 와 `uuid[]` 배열 하나,
  `numeric(4,3)` 하나, 큰 한글 본문 하나, 항등 열 하나도 이 코드의 FORMAT BINARY 를 통과한
  적이 없다. 114-117행의 양성 대조는 실재하지만 표 2개를 덮는다.
- 부분 실패 테스트. 전송을 중간에 끊고 무엇이 남는지와 재실행이 무엇을 하는지 확인하는
  테스트가 없다.
- 동시 쓰기 테스트. 전송 중에 원본에 쓰는 테스트가 없다.
- 트리거를 되살린 뒤의 외래키 재검증. 코드의 단계로 존재하지 않는다.
- 대상을 비우는 도구. 오류 문장이 지시하는 절차를 수행할 코드가 없다.
- 무엇이 옮겨졌는지의 기록. 표 단위 로그가 없어 중단 뒤 복구 지도가 남지 않는다.
- `assert_can_bypass_rls`의 통과 분기가 Cloud SQL에서 실행된 적이 없다. 지금까지 통과
  분기가 본 것은 로컬 진짜 superuser 하나뿐이다
  (`test_supabase_to_cloudsql_migration.py:40`).
- 지식 플레인 데이터 이전을 소유한 작업 항목.

---

## 8. 확인하지 못한 것

아래는 읽기 전용 제약과 '데이터베이스에 붙는 명령을 실행하지 말라'는 지시 때문에 보지 못한
것이다. 각 항목에 왜 못 봤는지와 그것이 어느 판단을 흔드는지를 함께 적는다.

1. **Cloud SQL 쪽 역할이 `rolsuper` 또는 `rolbypassrls`를 갖는가.** 데이터베이스에 접속하지
   않았다. 이 한 가지가 스크립트가 돌기라도 하는지, 아니면 1절 두 번째 항목의 대안 경로가
   발동하는지를 결정한다. `REMAINING_WORK_20260903.md`의 6.2 항목이 30분을 배정해 둔
   실측이며, 지금 가장 먼저 해야 할 일이다. 확인 방법은
   `SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user`
   한 줄이다.
2. **Supabase 원본 역할이 `rolbypassrls`를 갖는가.** 같은 이유로 확인하지 못했다. 갖지
   못하면 스크립트는 원본에서 거부하며 멈추므로 안전하게 실패한다.
3. **`cloudsqlsuperuser`가 `session_replication_role`을 설정할 수 있는가.** 이것은 상위
   권한이 필요한 매개변수인데 Cloud SQL 문서가 명시하지 않는다. 못 한다면
   `data_migration.py:185`에서 실패하는데, 그 지점은 데이터가 한 행도 움직이기 전이므로
   안전한 실패 지점이다. 다만 `--dry-run`은 그 지점에 도달하지 않으므로 미리 알려 주지
   못한다.
4. **Supabase 실물 스키마.** 마이그레이션 106개와 대조했을 뿐 살아 있는 데이터베이스와
   대조하지 않았다. 6.4에 적은 시간대·정밀도·NULL 결론은 전부 파일 기준이며, 파일에 없는
   ALTER 가 실물에 적용돼 있으면 그 결론이 무너진다. 확인 방법은 양쪽에서
   `information_schema.columns`가 아니라 `pg_attribute`로 자료형 목록을 뽑아 비교하는
   것이다.
5. **지식 플레인 데이터의 현재 위치.** `storeos-kp-db`(10.20.0.2)에 이미 있는지, 아니면
   옮겨 와야 하는지 확인하지 못했다. 후자라면 그것을 옮길 도구와 계획 항목이 둘 다 없다.
   AGE 그래프는 `ag_catalog` 에 있어 이 스크립트로는 옮길 수 없다.
6. **Supabase 프로젝트의 네트워크 제한 설정.** 켜져 있으면 Cloud Run Job의 송신 주소가
   고정되지 않아 거절된다. Supabase 콘솔에서만 확인할 수 있다.
7. **원본의 실제 행 수와 용량.** 20분 제한이 충분한지, 단일 트랜잭션으로 감쌀 수 있는
   크기인지를 결정하는 값이다. 사전 점검을 한 번 돌리면 표 수와 행 수가 나온다.
8. **로컬 통합테스트를 실제로 돌린 결과.** 테스트 파일을 읽었을 뿐 실행하지 않았다. 테스트가
   요구하는 로컬 PostgreSQL 두 개(포트 5433)가 이 기계에 떠 있는지도 확인하지 않았다.
   따라서 '테스트가 통과한다'는 `PLAN_62`의 자기신고를 그대로 옮긴 것이며 직접 관측한 것이
   아니다.

---

## 9. 총평

이 도구는 흔한 실패 대부분을 이미 막아 두었다. 특히 청크 단위 스트리밍, RLS를 우회하는 같은
연결로 하는 행 수 대조, 대역이 아닌 실 데이터베이스 두 개와 실 스키마를 쓰는 통합테스트, 이
셋은 분명히 잘돼 있다.

그런데 방어의 형태가 한쪽으로 쏠려 있다. '역할이 RLS를 우회하는가'에는 여러 겹으로 걸었고,
'원본에 옮길 것이 실제로 있는가'와 '이 DSN이 옳은 플레인인가'에는 한 겹도 걸지 않았다.
그래서 이 모듈이 막으려던 관측 결과, 즉 성공 보고와 0행이 다른 입력으로 그대로 재현된다.
게다가 운영 문서가 적어 둔 대안 경로는 그 여러 겹을 걷어내야 실행할 수 있고, 걷어내면 원본
쪽 방어까지 함께 사라진다.

실행 전에 반드시 닫아야 하는 것은 치명적 2건과 높음 6건이다. `--dry-run`을 먼저 돌리는
절차는 유지하되, 지금 상태의 사전 점검은 Cloud SQL 권한 두 가지를 확인해 주지 못한다는 점을
알고 돌려야 한다.

---

## 참고 파일 경로

- `C:\Users\aquap\Desktop\내 가게 매니저\scripts\db\migrate_supabase_to_cloudsql.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\persistence\data_migration.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\test\integration\test_supabase_to_cloudsql_migration.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\persistence\kp_migrations\0001_okf.sql`
- `C:\Users\aquap\Desktop\내 가게 매니저\src\infrastructure\okf\age_adapter.py`
- `C:\Users\aquap\Desktop\내 가게 매니저\docs\operations\REMAINING_WORK_20260903.md`
- `C:\Users\aquap\Desktop\내 가게 매니저\infra\terraform\modules\runtime\main.tf`
- `C:\Users\aquap\Desktop\내 가게 매니저\infra\terraform\modules\data\main.tf`
