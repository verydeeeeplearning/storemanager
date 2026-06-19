-- PLAN_03 EXE-01 · SPEC §12.2 · 진단 §D-3 — manual_checks 무결성(append-only).
-- 사진 인증 기록은 수정/삭제 불가: app role은 INSERT/SELECT만, UPDATE/DELETE 권한 회수.
-- (0002에서 ALL을 부여했으므로 여기서 좁힌다.)
REVOKE UPDATE, DELETE ON manual_checks FROM app;
