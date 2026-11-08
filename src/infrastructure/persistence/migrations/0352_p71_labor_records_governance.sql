-- P71-F060/F061 근무표 이견·필요 인원·직접 입력 근태: 매장 이용 종료의 쓰기 차단.
--
-- 네 표는 모두 추가만 가능한 원장이다. 반환 종류와 파기 분류는 코드(governance.py, store.py,
-- return_artifact.py)에 등재했고, 여기서는 DB 쪽 울타리 하나만 건다.
-- - store_offboarding_write_fence: 이용 종료가 시작된 매장에 새 행이 쓰이지 않게 한다.
--
-- purged_resource_restore_fence는 일부러 걸지 않는다. 이 표들은 로컬 삭제 실행기가 없어 파기가 보존
-- 검토로 보류되므로, 파기를 마친 행이 존재하지 않는다. 실행기를 달 때 그 울타리도 함께 건다.

CREATE TRIGGER store_offboarding_write_fence
  BEFORE INSERT OR UPDATE ON public.schedule_participant_objections
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();

CREATE TRIGGER store_offboarding_write_fence
  BEFORE INSERT OR UPDATE ON public.schedule_objection_responses
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();

CREATE TRIGGER store_offboarding_write_fence
  BEFORE INSERT OR UPDATE ON public.store_staffing_demand_versions
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();

CREATE TRIGGER store_offboarding_write_fence
  BEFORE INSERT OR UPDATE ON public.attendance_manual_entries
  FOR EACH ROW EXECUTE FUNCTION app.reject_offboarded_store_write();
