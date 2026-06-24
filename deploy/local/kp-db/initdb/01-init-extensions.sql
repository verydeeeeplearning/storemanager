-- 지식 플레인 DB 최초 기동 시 1회 실행 (fresh volume).
-- pgvector + Apache AGE 활성화. PLAN_32 §1.3 / PLAN_34 A.12.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS age;

-- AGE는 세션마다 LOAD 'age' + ag_catalog search_path가 필요하다.
-- DB 기본 search_path에 ag_catalog를 넣어 신규 세션이 자동으로 그래프 함수를 본다.
-- (LightRAG PGGraphStorage는 연결 시 LOAD 'age'도 수행한다 — PLAN_32 §1.3)
ALTER DATABASE kp SET search_path = ag_catalog, "$user", public;
