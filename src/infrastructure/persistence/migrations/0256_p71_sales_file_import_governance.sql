-- P71-F050 매출 파일 가져오기: 매장 이용 종료·자료 반환·파기 분류.
--
-- 가져온 행은 `sales`에 들어가므로 이미 있는 `sales` 종류의 반환·파기 경로를 지난다. 원본
-- 파일과 행별 결과는 새 표이므로 같은 일반 데이터 경로에 종류 `sales_file_import_batches`로
-- 등재한다(코드 쪽 등재는 governance.py, store.py, return_artifact.py).
--
-- 여기서는 DB 쪽 두 울타리만 같은 방식으로 건다.
-- - store_offboarding_write_fence: 이용 종료가 시작된 매장에 새 가져오기가 쓰이지 않게 한다.
-- - purged_resource_restore_fence: 파기를 마친 배치를 백업 복원으로 되살리지 못하게 한다.
--   함수가 종류를 표 이름으로 정하므로 종류 이름이 표 이름과 같다.

DO $$
DECLARE
  target_table text;
BEGIN
  FOREACH target_table IN ARRAY ARRAY['sales_file_import_batches', 'sales_file_import_rows'] LOOP
    EXECUTE format(
      'CREATE TRIGGER %I BEFORE INSERT OR UPDATE ON public.%I '
      'FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write()',
      'store_offboarding_write_fence', target_table
    );
  END LOOP;
END
$$;

CREATE TRIGGER purged_resource_restore_fence
  BEFORE INSERT OR UPDATE ON public.sales_file_import_batches
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_resource_restore();
