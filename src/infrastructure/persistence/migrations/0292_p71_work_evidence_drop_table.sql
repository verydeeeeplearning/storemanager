-- PLAN_70 Phase 8 8.3 후속, 마지막 보류 표: 업무 근거 표 agent_manager_work_evidence와 그 INSERT 트리거 전용
-- 함수를 지웁니다. 파괴입니다. 사용자가 2026-10-12에 보류 표 5개를 지우기로 결정했고, 앞 4개는 0290~0291이
-- 지웠습니다.
--
-- 이 표에 쓰는 코드는 없습니다. 0276이 INSERT 트리거 함수를 무조건 거부로 바꿨으므로 새 행은 들어올 수
-- 없습니다. 읽는 코드(점주 비공개 검토 목록의 영업일 조회)는 같은 변경에서 지웠습니다. 영업일은 native 제안
-- 선언(autonomous_declaration.business_date)이 채웁니다.
--
-- 되돌릴 수 없습니다. 복구는 이 migration 전에 뜬 `pg_dump`뿐입니다.
--
-- 행 검사 정책. 이 표는 대화에 묶인 반환 대상(governance `manager_conversations`)이고 반환 원천에도 올라
-- 있습니다. 행이 하나라도 있으면 아무것도 지우기 전에 ERRCODE 55000으로 거부합니다(0291과 같은 규칙).
-- 운영자는 표를 `pg_dump`로 보존한 뒤 `TRUNCATE agent_manager_work_evidence;`로 비우고 다시 적용합니다.
-- 이 표를 가리키는 외래 키는 없고 불변 트리거는 TRUNCATE에 발화하지 않으므로 다른 행은 지워지지 않습니다.
--
-- 표와 함께 사라지는 것: 인덱스 2개(기본 키, 유일 제약), 트리거 manager_work_evidence_source, RLS 정책
-- private_work_evidence_read와 private_work_evidence_insert, 권한, CHECK. CASCADE를 쓰지 않으므로 예상하지
-- 못한 의존 객체(뷰, 다른 표의 외래 키)가 남아 있으면 DROP이 거부합니다.
-- 함수 app.require_manager_work_evidence_source()는 이 표의 트리거만 썼으므로 표를 지운 뒤 지웁니다.

SET LOCAL lock_timeout = '5s';

-- 행 검사의 count(*)는 ACCESS SHARE만 잡습니다. 검사 뒤 DROP 전에 다른 세션이 행을 커밋하면 그 행이 검사 없이
-- 사라지므로, 검사 전에 표를 트랜잭션 끝까지 배타 잠금합니다(보안 검토 2026-10-12).
LOCK TABLE agent_manager_work_evidence IN ACCESS EXCLUSIVE MODE;

-- 행 검사. FORCE ROW LEVEL SECURITY는 BYPASSRLS가 없는 역할에게 오류 없이 0행을 보여 주므로 row_security를
-- 끕니다. 그런 역할은 거짓 0 대신 오류를 받습니다. superuser와 BYPASSRLS 역할은 영향이 없습니다.
DO $$
DECLARE
  row_total bigint;
BEGIN
  PERFORM set_config('row_security', 'off', true);
  SELECT count(*) INTO row_total FROM public.agent_manager_work_evidence;
  IF row_total > 0 THEN
    RAISE EXCEPTION 'refusing to drop public.agent_manager_work_evidence: % row(s) present; preserve the table (pg_dump) and TRUNCATE agent_manager_work_evidence before applying 0292',
      row_total
      USING ERRCODE = '55000';
  END IF;
END
$$;

DROP TABLE agent_manager_work_evidence;
DROP FUNCTION app.require_manager_work_evidence_source();
