# 보안 검토 보고서: migration 0293 (writer 정리와 책임 접수 표 제거)

**결론: 차단 결함은 없습니다.** 중간 결함 1건과 낮은 결함 2건이 있습니다. 모두 migration, 시험, 이전 migration을 읽어서 확인했습니다. DB에 접속하지 않았고 시험도 실행하지 않았습니다. 작성자가 적은 통과 수치(12, 14 passed 등)는 재현하지 못했습니다.

**검토 범위.** 아래 경로 아래의 파일을 읽었습니다.
- 대상 트리: `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/`
- migration: `src/infrastructure/persistence/migrations/0293_p71_writer_cleanup_responsibility_acceptance_drop.sql`과 비교용 이전 migration(0139, 0140, 0155, 0156, 0170, 0172~0176, 0183, 0186, 0192, 0275~0279, 0290~0292)
- 시험: `test/integration/test_acceptance_old_shape_rls_pg.py`, `test/integration/test_manager_writer_cleanup_pg.py`, `test/support/removed_writer_objects.py`
- 코드: `scripts/db/migrate_storeos.py`, `src/infrastructure/persistence/manager_repository_access.py`, `src/infrastructure/persistence/tenant_scope.py`, `src/infrastructure/governance/manager_data.py`
- 보고서: 작성자 보고서와 앞선 검토

작성자는 다른 작업 트리(`p71-p8h3`)에서 작업했다고 적었습니다. 이번에는 지정된 `plan70-phase6` 트리의 파일을 직접 읽었고, 0293과 새 시험 3개가 이 트리에 존재함을 확인했습니다.

## 결함

### 1. MEDIUM: 행이 있을 때의 유일한 해제 경로가 보존 대상 표 2개를 전 테넌트에 걸쳐 통째로 비웁니다

- 위치: `0293:41-46`(머리말의 운영자 경로), `0293:72`(오류 메시지), `0293:81`(조건 없는 FK 제거), 시험 `test_manager_writer_cleanup_pg.py:429-434, 452-469`
- 시나리오:
  - 0293은 두 접수 표에 행이 하나라도 있으면 55000으로 거부합니다. 이 거부는 올바른 동작입니다.
  - 그러나 해제 방법으로 제시된 문장은 `TRUNCATE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots, agent_responsibilities, agent_responsibility_commands;`입니다.
  - 이 문장은 지우지 않는 표 2개를 모든 테넌트에 걸쳐 전부 비웁니다. 스냅샷과 무관한 PROPOSED, STOP_REQUESTED 행과 그 명령 행도 함께 사라집니다.
  - 거버넌스 분류는 `agent_responsibilities`를 사용자에게 반환하는 원천으로 둡니다(`manager_data.py:179-181`, 열거 SQL은 `:372-376`). `agent_responsibility_commands`는 변경 불가 감사 원장이고 삭제에 보존 결정이 필요하다고 적혀 있습니다(`manager_data.py:231`).
  - 0293 자신도 같은 규칙을 근거로 들었습니다(`0293:40-42`). 그런데 해제 경로가 그 규칙을 어기는 삭제를 요구합니다.
  - 이유는 TRUNCATE가 FK로 이어진 표를 함께 비우라고 요구하기 때문입니다. 그 FK(`accepted_responsibility_snapshot_fk`)는 0293 자신이 끊을 대상입니다. 조건 없는 `DROP CONSTRAINT`(`0293:81`) 때문에, 운영자가 FK를 먼저 끊고 접수 표 2개만 비우는 길은 막혀 있습니다(작성자가 보고서 43행에서 이 경로를 알고도 채택하지 않았습니다).
  - 지난 단계 0291과 0292는 이런 연쇄가 없었습니다. 이번에는 해제 경로의 피해 범위가 지우려는 표 밖으로 넓어졌습니다.
- 가능성: 낮습니다. 이 경로는 접수 표에 옛 행이 남은 DB에서만 열립니다. 운영자가 오류 문구를 따라야 하고, `pg_dump`를 먼저 하라는 안내도 있습니다. 다만 안내대로 실행하면 보존 결정이 끝나기 전에 감사 원장이 삭제됩니다.
- 부수 영향(확인하지 못함): 부모 행이 사라지면 `agent_wakeup_commitments`의 `responsibility_round` 약속이 부모 없이 남을 수 있습니다. FK가 없으므로 DB가 막지 않습니다. 이 약속을 소비하는 작업자가 있는지는 읽지 않았습니다.
- 권고: FK 제거를 존재할 때만 실행하게 바꾸고, 해제 경로를 둘로 나눠 문서화합니다. 이 방식은 "IF EXISTS 없음" 원칙(`0293:48-52`)과 부딪히므로 `pg_constraint` 존재 검사 DO 블록으로 구현하고, 그 예외를 주석에 적습니다.
```sql
-- BAD (0293:81): FK가 이미 없으면 migration이 멈추므로 운영자가 FK를 먼저 끊을 수 없다
ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk;

-- GOOD: 존재할 때만 끊는다. 운영자는 FK를 먼저 끊고 접수 표 2개만 비울 수 있다
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_constraint
             WHERE conrelid = 'public.agent_responsibilities'::regclass
               AND conname = 'accepted_responsibility_snapshot_fk') THEN
    ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk;
  END IF;
END $$;
```
  운영자 경로는 `ALTER TABLE agent_responsibilities DROP CONSTRAINT accepted_responsibility_snapshot_fk; TRUNCATE agent_accepted_responsibility_links, agent_accepted_responsibility_snapshots;`로 안내합니다. 이 경우 `accepted_snapshot_id`가 있는 옛 부모 행이 남습니다. 그 행은 결함 4의 분석대로 UPDATE가 트리거에 막히므로 안전합니다. 오류 메시지(`0293:72`)와 시험(`:431-434, :466-469`)도 함께 고쳐야 합니다.

### 2. LOW: 교체한 트리거 함수의 `search_path`에 `pg_temp`가 없습니다

- 위치: `0293:85`. 원래 정의는 `0170:339`이고 최초 정의는 `0139:669`입니다.
- 사실: 교체본의 `search_path`는 원본과 같은 `pg_catalog, public, app`입니다. SECURITY INVOKER도 같습니다. 따라서 "원본과 같거나 더 안전한가"라는 질문에는 같다가 답입니다.
- 시나리오:
  - `pg_temp`를 경로에 적지 않으면 임시 스키마가 관계 조회에서 맨 앞에 옵니다.
  - `app` 역할이 `TEMP` 권한을 가졌다면(회수한 migration은 찾지 못했습니다), 같은 이름의 임시 표 `agent_responsibility_commands`와 `agent_manager_events`에 맞는 가짜 행을 넣을 수 있습니다.
  - 그러면 `agent_responsibilities`에 PROPOSED 행을 넣을 때 "원자적 명령과 감사" 검사(`0293:96-118`)를 통과합니다. 이 트리거는 호출자 권한으로 실행되므로 감사 대상 본인이 감사 근거를 위조하는 구조입니다.
  - 영향은 작습니다. 행 자체는 RLS와 CHECK를 통과해야 하고, 이 표는 PLAN_70이 제거 예정으로 적은 옛 표입니다(`0192:4`).
  - 같은 시리즈의 0276이 같은 문제를 이미 고쳤습니다. 거기서는 `SET search_path TO 'pg_catalog','public','app','pg_temp'`를 씁니다(`0276:22-25`).
  - 0293 머리말도 지우는 조회 함수들의 같은 약점을 근거 중 하나로 듭니다(`0293:15-16`). 그런데 같은 파일에서 교체하는 함수에는 같은 조치를 하지 않았습니다.
- 권고: 어차피 `CREATE OR REPLACE`를 하므로 한 줄만 바꿉니다.
```sql
-- BAD (0293:85)
SET search_path TO 'pg_catalog', 'public', 'app'
-- GOOD (0276의 규약)
SET search_path TO 'pg_catalog', 'public', 'app', 'pg_temp'
```

### 3. LOW: 새 시험이 결함 4의 "앱 역할은 못 만든다"를 직접 고정하지 않습니다

- 위치: `test_manager_writer_cleanup_pg.py:236-286`
- 내용:
  - 이 시험은 `pg_admin`(관리자)으로 ACTIVE 행을 넣어 트리거의 새 거부 메시지를 확인합니다. 트리거는 세 겹 중 마지막 겹이고, 시험은 그 겹만 증명합니다.
  - `app` 역할은 RLS와 CHECK에서 먼저 막힙니다(결함 4 분석 참조). 그러나 그 사실을 고정하는 시험은 없습니다.
  - 나중에 RLS 정책이나 CHECK가 바뀌면 트리거 하나만 남는데, 그것을 알려 주는 센서가 없습니다.
  - 원래 정의의 보존 분기(NULL 행의 명령 및 감사 검사)를 새 migration 시험이 직접 고정하지도 않습니다. 이 부분은 기존 시험 파일들(`test_manager_native_responsibilities_pg.py` 등, 작성자가 통과로 보고)에 의존합니다. 해당 파일의 통과는 재현하지 못했습니다.
- 권고: `app` 문맥으로 두 시험을 추가합니다.
  - ACTIVE 행 INSERT가 RLS(`manager_responsibility_create`)에 거부된다.
  - PROPOSED 행에 `acceptance_ref`를 넣으면 CHECK에 거부된다.

## 질문별 답

### 질문 1: 교체본의 보존과 새 허용 경로

**나머지 분기는 그대로입니다.**
- `0170:364-391`과 `0293:92-119`를 공백을 정리해 diff했습니다. 차이는 종결자 `END $$;`와 `END $function$;` 하나뿐입니다.
- 이 함수의 정의는 `0139:667`과 `0170:337` 두 곳뿐이고 최신은 0170입니다(`grep`). 따라서 원본은 0170입니다.

**SECURITY와 `search_path`.**
- 원본은 `SECURITY INVOKER`와 `search_path=pg_catalog,public,app`입니다. 교체본은 SECURITY를 쓰지 않으므로 기본값 INVOKER이고, `search_path`는 같습니다. 같음이며, 결함 2대로 더 안전하지는 않습니다.
- `CREATE OR REPLACE`는 소유자와 권한 목록을 바꾸지 않습니다. `REVOKE ALL ... FROM PUBLIC`과 `GRANT EXECUTE ... TO app`(`0139:703-704`)이 유지됩니다.
- 이 함수는 지연 제약 트리거 `manager_responsibility_requires_audit`(`AFTER INSERT OR UPDATE`, `DEFERRABLE INITIALLY DEFERRED`, `0139:700-702`)가 부릅니다. 트리거 정의는 바뀌지 않았습니다.

**새로 허용되는 경로는 없습니다.**
- 바뀐 분기는 `accepted_snapshot_id IS NOT NULL`일 때입니다. 원래는 INSERT이면서 지금 지우는 스냅샷 표와 맞는 행이 있을 때만 통과했고, 그 외에는 23503으로 거부했습니다(`0170:341-363`).
- 교체본은 이 분기를 항상 23503으로 거부합니다(`0293:88-91`). 거부만 늘었습니다.
- 두 번째 증거로, 스냅샷 표가 비어 있어야 0293이 통과합니다. 그 상태에서는 원래 분기를 통과할 행이 없었습니다.

### 질문 2: writer 역할의 남은 권한과 결함 3

**이 DB 안에서 결함 3은 닫혔다고 판단합니다.** 근거는 모든 migration의 writer 부여를 열거한 것입니다. DB 카탈로그를 직접 읽은 것이 아니므로, 실제 DB 상태는 확인하지 못한 항목에 따로 적었습니다.

- 부여 목록(`grep manager_decision_writer`):
  - 0139:1096-1103, 1115
  - 0140:211, 298, 310, 313, 523-528
  - 0155:81-95, 395
  - 0156:82-101, 458
  - 0170:69, 74, 124, 286-289
  - 0172:45, 48
- 처리 결과:
  - 표 권한과 정책은 대상 표가 이미 지워졌습니다. 결정, 현재 위치, 선택, 서명 키는 0291이, 재할당 3표, 가족 5표, 라운드 표는 0279가 지웠습니다.
  - 남은 표 권한은 0293이 회수합니다. 접수 명령과 스냅샷의 INSERT는 `0293:139`, 정책은 `0293:134-137`입니다.
  - 소유 함수는 0277, 0291, 0293이 지웠습니다.
- 남는 3개 함수 `manager_reassign_value_hash`, `require_manager_reassign_current`, `require_intent_family_fence`:
  - 0155:390-395는 `REVOKE ALL ... FROM PUBLIC,app,authenticated` 뒤 writer에게만 EXECUTE를 줍니다. 0156:451-458도 같은 모양으로 읽혔지만 `FROM` 절 전체는 읽지 않았습니다.
  - 0293:140-142가 그 EXECUTE를 회수하므로 소유 계정만 실행할 수 있습니다. 소유자는 writer가 아닙니다(`ALTER ... OWNER`가 없었고, 시험이 소유 의존 0건을 확인한다고 적었습니다).
- 상속 방향:
  - `GRANT app TO manager_decision_writer`(`0139:1096`)이므로 writer가 `app` 권한을 얻습니다. 반대로 `app`이 writer 권한을 얻는 부여는 없습니다. `app` 로그인 역할이 `SET ROLE`로 올라갈 수 있는 경로도 읽지 못했습니다(`grep`).
  - writer의 구성원은 `GRANT manager_decision_writer TO CURRENT_USER`(`0139:1097`)의 적용 계정뿐입니다. 그 계정은 이미 소유자급이므로 새 권한 상승이 아닙니다.
  - `app`의 정책이 writer에게도 적용되지만 `agent_responsibilities` INSERT는 PROPOSED만 허용합니다(`0139:712-717`). 결함 4와 같은 이유로 문제가 되지 않습니다.
- 시험(`test_manager_writer_cleanup_pg.py:204-216`)은 `pg_shdepend`로 이 DB의 writer 의존이 0건임을 확인하고, 같은 질의가 `app` 의존은 본다는 양성 대조를 둡니다. 질의가 눈먼 것이 아닙니다.
- 역할을 지우지 않은 판단은 타당합니다. 같은 서버의 0291 이전 DB는 writer가 `app`에서 상속한 권한으로 함수를 실행합니다. 이 서버 사정은 저장소에서 확인하지 못했고 작성자 보고서의 설명(`stream-p8h3-report.md:32`)에 따랐습니다.

### 질문 3: 행 검사와 TRUNCATE 경로

**거부 시 아무것도 바뀌지 않습니다.**
- 순서는 `SET LOCAL lock_timeout`(`0293:53`), `LOCK TABLE`(`:57`), 행 검사 DO 블록(`:61-78`), 첫 DDL(`:81`)입니다. 거부 전에 변경이 있는 문장이 없습니다.
- 러너는 파일 전체를 `conn.transaction()` 안에서 실행합니다(`migrate_storeos.py:159-167`). 검사 실패 시 전체가 롤백되고 기록도 남지 않습니다.
- `LOCK ... ACCESS EXCLUSIVE`가 검사보다 앞서므로 검사와 DROP 사이에 다른 세션이 행을 커밋할 틈이 없습니다. 앞선 검토 결함 1과 같은 모양으로 반영됐습니다.
- `row_security=off`는 BYPASSRLS가 없고 FORCE RLS가 걸린 역할에게 거짓 0행 대신 오류를 냅니다. 안전한 쪽으로 틀립니다.
- 시험은 두 표 각각의 행으로 55000 거부를 확인하고, 거부 뒤 카탈로그가 그대로임을 단언합니다(`:452-469`).
- 잠금 순서에 의한 교착 가능성: 다른 세션이 `agent_responsibilities`를 먼저 잡고 스냅샷 표를 기다리면 교착이나 5초 잠금 시간 초과로 migration이 중단됩니다. 안전한 방향의 실패입니다.

**TRUNCATE 경로.** 결함 1에 적었습니다. 필요한 집합은 맞지만(FK로 이어진 표는 위 4개가 전부이고, `0139:766`의 표는 0291이 지웠습니다), 그 집합 중 2개는 지우지 않는 표입니다.

### 질문 4: FK를 끊은 뒤 존재하지 않는 스냅샷을 가리키는 행

**앱 역할은 새로 만들 수 없다고 판단합니다.** 세 겹입니다.
1. RLS INSERT 정책 `manager_responsibility_create`는 `state='PROPOSED' AND version=1 AND stop_epoch=0`만 허용합니다(`0139:712-717`). `accepted_snapshot_id`가 필요한 ACTIVE, SCHEDULED는 `app`이 만들 수 없습니다. writer 전용 정책은 0293이 지웁니다(`:137`).
2. CHECK `responsibility_owner_states`는 PROPOSED, STOP_REQUESTED에서 `accepted_snapshot_id IS NULL`을 요구합니다(`0170:93-96`). 후속 migration이 이 CHECK나 표 권한과 정책을 바꾸지 않았습니다(`grep`).
3. 지연 제약 트리거가 `accepted_snapshot_id`가 있는 모든 행을 커밋 때 23503으로 거부합니다(`0293:88-91`). BYPASSRLS 역할도 트리거는 피하지 못합니다. 우회하려면 `session_replication_role=replica`가 필요하고, 이는 슈퍼유저 전용입니다.

UPDATE 경로도 막힙니다. UPDATE 정책은 `STOP_REQUESTED`만 허용하고(`0139:718-723`), 갱신 펜스 트리거는 `payload` 변경을 막으며(`0139:593-607`), 생성 컬럼은 `payload.acceptance_ref`로만 정해집니다. 따라서 `app` 역할은 기존 행을 바꿔서 스냅샷 참조를 만들 수도 없습니다.

위 분석은 정책과 제약을 읽은 결과입니다. 이를 고정하는 시험이 없다는 점은 결함 3에 적었습니다.

### 질문 5: 새 RLS 시험의 증명력

**주장한 것을 대체로 증명합니다.**

- 통제 단언:
  - 명령 표는 같은 문맥에서 native 행이 실제로 INSERT되고 개수 1을 확인합니다(`test_acceptance_old_shape_rls_pg.py:212-220`). 거부 시험 `:205-209`은 오류가 RLS 위반이고 표 이름이 맞는지까지 단언합니다. 가장 강한 쌍입니다.
  - 스냅샷 표는 거부(`:231-236`)와 통제(`:239-246`)를 짝지었습니다. 통제는 외래 키에서 멈추지만, RLS 쓰기 검사가 CHECK와 외래 키보다 먼저 평가된다는 PostgreSQL의 실행 순서(WCO가 CHECK 제약 앞, 참조 무결성은 문장 끝의 AFTER 트리거)에 의존합니다. 작성자도 같은 한계를 적었습니다(보고서 114행). 이 순서는 제가 알고 있는 PostgreSQL 동작과 일치하지만 이 서버에서 실행해 확인하지는 않았습니다.
  - 링크 표는 RLS가 스냅샷 가시성만 보므로(`0140:305`) 스냅샷을 시드해 가시성을 확인하고(`:284-290`), 옛 모양은 `native_link_only`, 혼합 모양은 `autonomous_link_provenance`가 거부하는지를 단언합니다. 단언이 CheckViolation이므로 RLS를 이미 통과했음을 함께 보입니다.
  - UPDATE와 DELETE 거부는 권한 단계 메시지를 단언하므로 행 유무에 의존하지 않습니다(`:335-347`).
- 변이 증거(M1~M4)는 보고서의 서술이고 재현하지 못했습니다. 다만 거부 시험이 정책 절을 지우면 실패하도록 짜였다는 점은 코드로 확인했습니다.
- GUC 동일성:
  - 시험은 `GucTenantScope(...).apply`(`tenant_scope.py:33-44`)로 `app.tenant_id`와 `request.jwt.claims`를 쓰고, `app.manager_principal_kind`와 `app.manager_membership_ref`를 직접 씁니다(`:64-71`). 운영 경로 `bind_in_transaction`은 6개를 씁니다(`manager_repository_access.py:127-170`).
  - 빠진 둘, `app.manager_credential_version`과 `app.manager_revocation_epoch`는 사람 주체에서 ''와 '0'입니다. 이를 읽는 곳은 정책 함수의 service 분기뿐이므로(`0139:433-434`) 사람 문맥에서는 영향이 없습니다. 전제 시험이 정책 함수가 True를 돌려줌을 확인합니다(`:86-98`).
  - 알려 줄 점은 service 주체 문맥에서의 거부는 시험하지 않았다는 것입니다. 거부가 모양 조건(`producer_run_id`, `producer_kind`, `initial_decision_id`)에서 나오므로 주체 종류와 무관할 가능성이 높지만, 시험으로 확인된 것은 아닙니다.

## 확인했지만 문제없던 항목

- **조회 함수 5개의 호출처 없음.** `src`, `scripts`, `web/lib`, `deploy`, `test`, `e2e`를 `grep`한 결과 정의와 권한 부여(0139, 0140, 0170), 이름 목록(`removed_writer_objects.py`), 낡은 `.pyc`뿐입니다. 이 함수를 부르던 함수는 0277과 0291이 지웠고, 0276이 다시 쓴 가드에는 이름이 없습니다.
- **지운 표를 본문에서 읽던 함수.** 책임 스냅샷 표를 읽던 함수는 `append_accepted_manager_responsibility`(0291:73), `append_manager_responsibility_round`, `manager_responsibility_round_owner`, `manager_round_child_owner`, `manager_round_child_source_event_targets`(0277), `validate_manager_business_capability_binding`(0291:84), `require_wakeup_commitment_binding`과 `validate_round_decision_handoff`(0276이 재작성)입니다. 남은 SQL 정의는 위 목록으로 모두 설명됩니다. 이 확인은 migration 텍스트 기준이고 카탈로그 질의는 못 했습니다.
- **Python과 TypeScript.** 대상 트리에서 두 표 이름을 가진 운영 코드는 없습니다. `manager_data.py`는 이 트리에서 새 파일로 스테이징돼 있고 두 표를 담지 않습니다. 시험 지원 파일과 정확한 이름 시험 파일에만 남습니다.
- **DROP 구문.** `CASCADE`와 `IF EXISTS`가 없어서 예상하지 못한 정책, 기본값, 제약 의존이 있으면 migration이 멈춥니다(`DROP TABLE`은 `0293:131`). 시그니처 5개는 `0140:316, 324`, `0139:1066`, `0170:134, 142`와 일치합니다.
- **0293 파일 자체.** CRLF가 없고 LF입니다.
- **한 가지 아쉬운 점.** `0293:20-31` 머리말이 이 migration의 `DROP FUNCTION`은 적용 계정이 writer 구성원이거나 슈퍼유저여야 한다고 적었고(0291과 같은 조건), 시험도 슈퍼유저 연결로만 적용합니다. 이는 결함이 아니라 다음 항목과 같은 미확인 사항입니다.

## 확인하지 못한 항목

- **실제 DB 상태.** 카탈로그(`pg_proc`, `pg_policy`, `pg_shdepend`)와 hosted DB의 권한을 읽지 못했습니다. 위 열거는 migration을 순서대로 읽은 추정입니다. Supabase의 `anon`, `service_role`, `authenticated`에 기본 권한이 남는지도 보지 않았습니다.
- **적용 계정.** hosted 적용 계정이 writer 구성원인지, `INHERIT` 옵션이 있는지 모릅니다. 구성원이 아니면 `DROP FUNCTION`이 권한 오류로 멈춥니다. 안전한 쪽의 실패입니다.
- **행 수.** 개발 DB와 hosted DB의 두 접수 표 행 수를 모릅니다. 결함 1의 해제 경로를 쓸 가능성은 이 값에 달려 있습니다.
- **시험 실행.** 작성자의 통과 수치, 변이 M1~M4, `pg_shdepend` 질의의 실제 결과를 재현하지 않았습니다.
- **TRUNCATE 뒤 부수 영향.** 결함 1 후반의 `agent_wakeup_commitments` 잔여 약속을 소비하는 작업자 유무를 읽지 않았습니다.
- **다른 PostgreSQL 버전.** RLS 쓰기 검사가 CHECK보다 먼저 평가된다는 순서가 다른 주 버전에서도 같은지 확인하지 않았습니다.
- **BYPASSRLS 역할.** 앞선 검토에서 이어진 질문, 즉 BYPASSRLS 역할이 접수 표에 직접 쓸 수 있는지는 이번에도 확인하지 못했습니다. 접수 트리거를 지운 영향은 `app` 역할 기준으로만 판단했습니다.
- **작업 트리 상태.** 이 트리는 많은 migration이 미추적 상태입니다(예: 0211이 번호 순서와 다르게 존재). 0293과 이어지는 번호 충돌은 이번 검토 밖입니다.

## 앞선 검토 결함과의 관계

- 결함 1(0291 잠금): 0293은 같은 규칙을 따랐고 시험이 순서를 확인합니다(`test_manager_writer_cleanup_pg.py:81-94`).
- 결함 2(앱 역할 RLS 시험): 새 시험으로 닫혔다고 판단합니다. 위 질문 5의 한계 두 가지(스냅샷과 링크 통제가 끝까지 성공하지 못함, service 문맥 미시험)가 남습니다.
- 결함 3(writer 권한과 조회 함수): 이 DB 안에서 닫혔다고 판단합니다. 서버 관리자가 모든 DB 적용 후 `DROP ROLE manager_decision_writer`를 해야 완전히 끝나며, 그때까지는 `app` 상속만 남습니다.

관련 파일 (모두 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/` 아래):
- `src/infrastructure/persistence/migrations/0293_p71_writer_cleanup_responsibility_acceptance_drop.sql`
- `src/infrastructure/persistence/migrations/0170_manager_recurring_acceptance.sql`
- `src/infrastructure/persistence/migrations/0139_manager_conversation_foundation.sql`
- `src/infrastructure/persistence/migrations/0276_p71_rewrite_stage_guards.sql`
- `test/integration/test_acceptance_old_shape_rls_pg.py`
- `test/integration/test_manager_writer_cleanup_pg.py`
- `test/support/removed_writer_objects.py`
- `src/infrastructure/governance/manager_data.py`
- `scripts/db/migrate_storeos.py`
