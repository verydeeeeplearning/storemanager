---
name: e2e-debug
description: CI에서 실패한 PR 또는 Actions 실행 링크를 받아, 테스트 결과/trace 아티팩트를 로컬에 다운로드하고 분석까지 한 번에 엮는다. 원격 실패를 로컬 디버깅으로 연결하는 다리.
---

# e2e-debug

CI 실패를 healer가 고칠 수 있도록 **원격 실패 → 로컬 분석**으로 연결한다.

## 입력
- 실패한 PR 링크, 또는 실패한 CI 실행(예: GitHub Actions run) 링크.

## 절차 (GitHub Actions 기준)
1. 실행에서 업로드된 **trace 아티팩트(zip)**를 받는다.
   - `gh run download <run-id> -n <artifact-name> -D <dir>` (gh CLI) 또는 API.
2. 압축을 풀어 실패 테스트의 trace.zip을 찾는다.
3. `trace-debug` 스킬로 분석한다(스냅샷/액션/네트워크/콘솔).
4. PR 코멘트의 실패 메시지와 trace를 대조해 원인을 확정한다.
5. `agents/healer.md`로 수정 → 재실행 → 통과 시 수정 PR/커밋.

## 다른 provider
- GitLab/기타: 동일하게 아티팩트 다운로드 경로만 provider에 맞춘다. provider 정보는 `harness.config.yaml`의 `ci.provider` 참조.

## 산출
- 로컬에 정리된 trace + 원인 한 줄 요약 + 수정 계획.
