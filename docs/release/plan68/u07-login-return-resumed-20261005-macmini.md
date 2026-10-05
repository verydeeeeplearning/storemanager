# U07 직원 요청 로그인 복귀 — Mac mini 재개 실측

2026-10-05 UTC. 인계 HEAD `1765c4e5ebd803c36e4aeb8bb49b7ec3fa626a9e`, branch `codex/plan68-u05`. 기존 dirty 시험7·생성 next-env와 이후 이전 작업자가 남긴 handoff/status/START 문서를 보존했다. 이전 StoreManager 서버·시험 프로세스는 없었고 다른 프로젝트 서버는 유지했다. Docker loopback55468/55469 기존 컨테이너를 재사용했다.

기존 source8 GREEN 초안을 baseline/candidate SHA 대조 후 적용했다. 로그인 폼·OAuth·OTP/callback·private proxy는 정확한 `/work/vacancies/<UUID>` 상대 경로만 보존한다. absent와 invalid-present를 구분하며 잘못된 입력은 빈 next 표시로 재시도에서도 유지한다. 유효 초대 우선순위·기존 no-next onboarding·callback POST303은 유지한다. 직원 복귀는 검증된 identity/access token 뒤 private 페이지가 현재 권한을 다시 확인하고, 직원 요청에서 owner workspace를 자동 생성하지 않는다.

## 실제 실행

| 실행 | 결과 | 증거 |
|---|---|---|
| owning RED | 71 failed /72 passed /143, exit1 | [RED](evidence/resume-20261006/u07-red.txt) |
| source8 + additive helper25 GREEN | 168 passed, exit0 | [GREEN](evidence/resume-20261006/u07-green.txt), [적용 SHA](evidence/resume-20261006/u07-green-apply.json) |
| web/mobile/e2e typecheck | exit0 | [타입](evidence/resume-20261006/typecheck.txt) |
| fixture browser 첫 시도 | setup1 failed /8 not run, E2E_USER_EMAIL 누락 | [실패 보존](evidence/resume-20261006/u07-browser.txt) |
| fixture browser 환경만 보정 | setup1+staff8 =9 passed, retries0, exit0 | [브라우저](evidence/resume-20261006/u07-browser-v2.txt) |
| literal verify:full | exit1; static1935/mypy742, backend10868 passed/40 skipped; web3144 passed/2 failed/6 skipped | [결과](evidence/resume-20261006/u07-full-result.json), [전체 로그](evidence/resume-20261006/u07-full.txt) |
| 실패한 생산 위치 센서 + 관련 인증 owning | 7 files/173 passed, exit0 | [센서 보정](evidence/resume-20261006/u07-sensor-green.txt) |

전체 동결3011/digest `771085587ad3dedd6712942ccb3da7708c440bb4425db006dd3b6699830be675` 변경0이다. 웹 실패2는 login-reason 정적 생산 위치 탐색이 새 공통 경로와 route-local login(reason) 전달자를 인식하지 못한 것이다. 실제 error query·안내문·분기 시험은 통과했다. 기존 no-silent/no-orphan 검증을 제거하지 않고 탐색 범위만 보강했다. 이후 owning173은 전체 재검증 통과로 대체하지 않는다. 이 full에서는 build/security 단계가 실행되지 않았다. 다음 원자 검토 구현 묶음 뒤 새 full을 실행한다.

실제 인증 공급자·메일 템플릿·redirect allowlist·PKCE·실기기·운영 rollout은 이 로컬 시험 범위가 아니다. 전체 PLAN68/U07/U08 완료나 release gate 승격은 없다. 다음은 직원 요청→점주 검토 원자 저장→직원 결과의 실제 BFF/API/PG/browser 인수다. 본사/점주 조율·최종 근무표 확정·후속 M3/M4/M5/M6 요구는 별도 미완 범위다.

데스크톱 표시 점검은 CUA inventory가 com.openai.codex 실행 중임을 확인했지만, 앱 화면 접근은 tool safety 제한으로 거절됐다. 원인 미확인, 앱 상태 변경0. 부모 send 도구3회는 MCP -32000 실패로 전달 확인0이며 진행 기록은 `/Users/second_brain/Documents/Codex/2026-10-06/task/plan68-current-progress.json`에 별도 저장했다.
