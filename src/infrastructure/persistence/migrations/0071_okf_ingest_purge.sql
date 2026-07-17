-- OKF 인입 잡 파기 lifecycle (PLAN_32 #7 full lifecycle delete/reindex).
-- delete(GDPR/파기)는 행 즉시 삭제 대신 purge_pending 마킹 → 워커가 KP측 인덱스
-- (LightRAG adelete_by_doc_id)를 파기(purging)한 뒤 행을 제거한다. 행을 바로 지우면
-- 워커가 파기 대상을 잃어 kp-db 인덱스가 영구 잔존한다.

ALTER TABLE okf_ingest_jobs DROP CONSTRAINT okf_ingest_jobs_status_check;
ALTER TABLE okf_ingest_jobs ADD CONSTRAINT okf_ingest_jobs_status_check
  CHECK (status IN ('pending','parsing','analyzing','processing',
                    'preprocessed','processed','failed',
                    'purge_pending','purging'));

CREATE INDEX okf_ingest_jobs_purge_due_idx
  ON okf_ingest_jobs (created_at) WHERE status = 'purge_pending';
