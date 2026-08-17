-- PLAN_51 Phase 0 (P0.2) — trace ref 는 **모양이 정해진 불투명 참조**여야 한다.
--
-- 🔴 **왜 지금 생기나**: 기존 `CHECK` 은 `payload_ref LIKE '%:%' AND payload_ref !~ '[[:space:]]'`
--    였다 — 블랙리스트다. 이 레포의 정본 직렬화가 `separators=(",", ":")` 이라서
--    **압축 JSON 이 그 조건을 정확히 만족한다**:
--      `{"name":"홍길동","phone":"01012345678"}`  → 콜론 있음 · 공백 없음 → 통과했다.
--    그리고 `payload_ref` 는 `data_class` 와 무관하게 **무조건** OTLP 로 나가는 유일한
--    속성이다(`observability.to_langfuse_otlp_attributes`). 즉 이 컬럼은 관측 파이프의
--    가장 넓은 구멍이었고, 지키는 것은 통과형 조건 하나뿐이었다.
--
-- 🔒 **파이썬과 DB 가 같은 규칙을 두 층에서 본다.** `observability.has_ref_shape` 가 정본이고
--    여기의 정규식이 그 미러다. 파이썬 층은 `payload_ref` 를 **변환**하고(위반 시 sha256
--    해싱 — fail-safe), DB 는 **거부**한다(fail-loud). 변환 경로가 우회되거나 다른 writer 가
--    생기면 DB 가 막는다. 한쪽만 있으면 그 한쪽이 유일한 문지기가 된다 — 방금 그 상태였다.
--
-- ⚠️ **PII 패턴 검사는 여기 없다.** 이메일·주민번호·전화 판정은 파이썬 층이 소유한다
--    (`is_opaque_ref`). DB 에 넣으면 정상 ref 오탐이 **INSERT 실패**가 되고, 그건 tick 을
--    죽인다(`tick.py:196-206` 은 lease 를 반납하고 raise 하므로 결정론적 무한 재시도가 된다).
--    DB 는 구조만 본다 — 원문·JSON·비ASCII·공백을 막는 데는 구조로 충분하다.
--
-- 🔒 **`NOT VALID` 인 이유**: `agent_trajectory_events` 는 append-only 이고 트리거가 UPDATE·DELETE
--    를 거부한다(`0030…sql:101-103`). 기존 행이 새 규칙을 위반하면 **고칠 수단이 없다** —
--    검증을 강제하면 마이그레이션이 영구 실패한다. `NOT VALID` 는 신규 INSERT 에는 그대로
--    적용되므로 앞으로의 유출은 막힌다. 과거 행은 `M-2`(파기 경로)가 소유한다.
--
-- 규칙: `<namespace>:<body>`
--   namespace = 소문자 식별자 1~32자           → `{"name` · `hong@example.com` · `결론` 거부
--   body      = ASCII 토큰 1~223자(콜론 허용)  → `payload:notify:<hash>` 같은 계층 ref 허용
--   전체 길이 = 최대 256자 (32 + 1 + 223)

ALTER TABLE agent_trajectory_events
  ADD CONSTRAINT agent_trajectory_events_payload_ref_opaque
    CHECK (
      payload_ref IS NULL
      OR payload_ref ~ '^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}$'
    ) NOT VALID,
  ADD CONSTRAINT agent_trajectory_events_payload_ref_acl_opaque
    CHECK (
      payload_ref_acl IS NULL
      OR payload_ref_acl ~ '^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}$'
    ) NOT VALID,
  ADD CONSTRAINT agent_trajectory_events_cost_ref_opaque
    CHECK (
      cost_ref IS NULL
      OR cost_ref ~ '^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}$'
    ) NOT VALID,
  ADD CONSTRAINT agent_trajectory_events_eval_ref_opaque
    CHECK (
      eval_ref IS NULL
      OR eval_ref ~ '^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}$'
    ) NOT VALID,
  ADD CONSTRAINT agent_trajectory_events_baseline_ref_opaque
    CHECK (baseline_ref ~ '^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}$')
    NOT VALID;

ALTER TABLE agent_trace_baselines
  ADD CONSTRAINT agent_trace_baselines_baseline_ref_opaque
    CHECK (baseline_ref ~ '^[a-z][a-z0-9_-]{0,31}:[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}$')
    NOT VALID;
