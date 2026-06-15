# P5. Wire — CI + 자가개선 루프 배선

목표: "CI 통과 = 검증"이라는 단일 진실 위에 healer 자가수정을 연결한다. 이게 자가개선 루프의 척추다.

## CI (templates/ci/e2e.yml.tpl 기준)
- PR마다 결정론적 트리거 `e2e:test`로 E2E 실행. 실패 시 **머지 차단**(`ci.block_merge_on_fail`).
  (사람/에이전트/CI가 모두 같은 트리거로 수렴 — 센서 일원화.)
- 실패한 테스트의 **trace.zip을 아티팩트로 업로드**(`ci.upload_trace_artifact`).
- 실패 시 PR에 결과 코멘트(가능하면).

## 자가개선 루프 연결
1. PR/Actions가 실패하면, 에이전트는 `e2e-debug` 스킬로 실패 PR/실행 링크에서 trace.zip을 로컬에 받는다.
2. `trace-debug`/`playwright-cli` 스킬로 trace를 열어 콘솔·네트워크·DOM 스냅샷을 분석(개발자도구 디버깅과 동형).
3. `agents/healer.md` 지침으로 원인을 진단하고 테스트를 수정, 통과할 때까지 재실행.
   - 단, **앱 자체 버그면 테스트를 숨기지 말고 실패를 유지/스킵 표시**하고 사람에게 보고한다.
4. 수정 PR을 다시 올리면 CI가 재검증한다.

## 루프 가동 확인 (수용 기준의 일부)
- 의도적으로 selector를 깨뜨려 테스트를 실패시킨 뒤, healer가 trace 기반으로 1회 자가수정해 다시 green이 되는지 데모.

## 산출
- `.github/workflows/e2e.yml` (또는 해당 provider 설정).
- 루프 동작 확인 결과 보고. 이어서 P6 핸드오프.
