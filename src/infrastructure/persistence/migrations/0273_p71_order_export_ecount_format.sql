-- P71-F034: 발주안 내보내기 형식에 이카운트용 CSV(`ecount_csv`)를 더한다.
--
-- 열 이름은 점주가 정하는 설정이고 기본값은 추정이다. 이 형식도 기존 `csv`, `text`와 같이
-- 제안 전용 산출물이며 외부 주문을 하지 않는다(`external_order_performed = false`는 그대로).
-- 표는 추가 전용이고 행을 바꾸지 않는다. 형식 검사 제약만 넓힌다.

DO $$
DECLARE c text;
BEGIN
  FOR c IN
    SELECT conname FROM pg_constraint
    WHERE conrelid = 'public.order_proposal_exports'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%format%'
      AND pg_get_constraintdef(oid) LIKE '%csv%'
  LOOP
    EXECUTE format('ALTER TABLE public.order_proposal_exports DROP CONSTRAINT %I', c);
  END LOOP;
END
$$;

ALTER TABLE public.order_proposal_exports
  ADD CONSTRAINT order_proposal_exports_format_check
  CHECK (format IN ('csv', 'text', 'ecount_csv'));
