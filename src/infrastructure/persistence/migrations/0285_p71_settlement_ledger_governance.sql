-- P71-F024 정산·입금 원장: 매장 이용 종료·자료 반환·파기 분류.
--
-- 원장은 표 하나이고 반환·파기 종류도 하나(`settlement_ledger_entries`)다. 종류 이름이 표 이름과
-- 같아야 하는 이유는 `app.reject_purged_resource_restore`가 종류를 `TG_TABLE_NAME`에서 얻기
-- 때문이다. 코드 쪽 등재는 governance.py, store.py, return_artifact.py에 있다.
--
-- 여기서는 DB 쪽 두 울타리를 건다.
-- - store_offboarding_write_fence: 이용 종료가 시작된 매장에 새 정산·입금 행이 쓰이지 않게 한다.
-- - purged_resource_restore_fence: 파기를 마친 행을 백업 복원으로 되살리지 못하게 한다.

CREATE TRIGGER store_offboarding_write_fence
  BEFORE INSERT OR UPDATE ON public.settlement_ledger_entries
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();

CREATE TRIGGER purged_resource_restore_fence
  BEFORE INSERT OR UPDATE ON public.settlement_ledger_entries
  FOR EACH ROW EXECUTE FUNCTION app.reject_purged_resource_restore();
