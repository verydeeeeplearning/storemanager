# PLAN68 owner review 통합 검증 — 실패 증거

HEAD `f9073c52b3c582e7f7d352b189e384bd8f4df3b2`, freeze 4183 files/digest `9602cd64f940adb69a75a621a4bc9373316a683853b7ba5449b51db12233e740`. 2026-10-05 18:20:53–19:02:20 UTC literal `pnpm run verify:full`, exit1. 실행 중 source 변경·누락·예상외 변경 0.

static formatter1936/mypy742 통과. backend **10883 passed /3 failed /40 skipped**, 2480.93s. 웹/type/lint/build/security 단계 미실행. 아래 세 실패는 통과로 소급하지 않는다.

- 실제 PostgresRunQueue `claim_due(limit=1)`가 여러 행을 반환하여 `tick.py`의 single-claim 불변식이 실패했다. 실패 노드: `test_runtime_settlement_recovery_pg.py::test_audit_failure_rolls_back_queue_transition_and_retries_one_attempt[running]`. 실행 순번으로 추정했던 이전 ordering 가설은 실제 traceback과 달라 폐기했다. 해당 초안 미적용.
- 내가 증거 `.log` 7개를 추적해 no-log 보안 센서가 실패했다. 센서/ignore를 약화하지 않는다. 값은 출력하지 않는 제한된 credential 패턴 검사 결과 각 0인 정적 증거를 같은 bytes/hash의 `.txt`로 보존하고 링크·retention-map을 갱신했다. 이전 로컬 커밋 history를 재작성하지 않는다.
- 내가 새 `/ops/schedule/vacancies/[vacancyId]` 페이지를 QA manifest에 누락했다. 실제 화면 제목과 seed 공백을 함께 기재한다. 별도 local BFF/API/PG browser 인수는 QA 전체 시드/전수검사 통과를 뜻하지 않는다.

`result.json`과 `freeze.json`은 원래 실행 사실을 유지한다. `verify-full.txt` SHA256 `0c1c72b7b93cb876f7938461528ad4cf18e0fd70010e2aaa317c6f6d67677804`. metadata-only node reports는 outcome/fixture/selection을 바꾸지 않았다. 실행 후 psycopg_pool interpreter-finalization 경고는 세 실패의 원인이 아니다.

공식49·21요구·LOCAL/PILOT/EXPAND gate 미승격. 외부 모델 품질·실기기·운영 데이터·egress 미검증/미실행. 후속 수정은 별도 scoped 결과로 기록하고 전체 통과로 치환하지 않는다.
