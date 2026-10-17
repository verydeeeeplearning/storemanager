# StaffSchedule.acknowledgement 시험 간헐 실패 조사 보고서

작업 트리: C:/Users/aquap/.codex/worktrees/p71-flake1 (W 후보 m19 복사본). 변경한 파일은 시험 파일 1개입니다. 컴포넌트는 고치지 않았습니다.

## 증상
`web/components/StaffSchedule.acknowledgement.test.tsx`의 첫 시험 'reads exact participant times and never writes ACK by GET or visibility'가 CPU 부하가 큰 상태(웹 전체 vitest와 pytest harness 동시 실행)에서 `TestingLibraryElementError: Unable to find role="button" and name "이 근무표 내용 확인"`으로 실패합니다. 부하가 없으면 통과합니다. 이 보고서의 재현에서는 같은 파일의 나머지 7개 시험이 모두 통과하고 첫 시험만 실패했습니다.

## 재현
- 부하 생성: node 반복문 프로세스 44개를 300~400초 동안 실행했습니다(이 기계는 22 논리 코어이므로 코어 수의 2배). 스크립트는 scratchpad의 `burn.cjs`, `load.sh`입니다. 작업 트리에는 두지 않았습니다.
- 무부하 기준선: 파일 단독 실행이 8건 모두 통과했고, 첫 시험은 372ms였습니다.
- 수리 전 부하 상태에서 파일 단독 실행 5회 중 2회(1회차, 4회차) 실패했습니다. 두 번 모두 첫 시험이고 메시지가 보고된 증상과 같습니다.

## 원인 가설과 증거
결론은 컴포넌트 결함이 아니라, 시험이 기다리는 상한(RTL 기본 `asyncUtilTimeout` 1000ms)이 부하 상태의 실제 소요 시간보다 짧다는 것입니다. 확인한 항목은 다음과 같습니다.

1. 시험의 찾기 방식: 첫 시험은 이미 `await screen.findByRole(...)`(대기형)를 씁니다. `getBy`(즉시)가 아닙니다. 따라서 '즉시 찾기' 가설은 기각합니다.
2. 컴포넌트의 그리기 순서: `StaffSchedule`이 `/api/stores`, `/api/schedules/me`를 차례로 읽고 `view.kind === 'ok'`가 된 뒤에야 `ScheduleParticipantAcknowledgement`를 마운트합니다. 그 자식이 다시 `/api/schedules/confirmations/me`를 읽고 나서야 버튼을 그립니다. 즉 비동기 읽기 3회와 상태 갱신 3회를 지난 뒤에 버튼이 나타납니다.
3. 소요 시간 측정(임시 탐침 시험, 부하 44개, 시험 대기 상한을 20초로 늘려 10회 실행): 버튼이 나타나기까지 442, 700, 707, 820, 1002, 1014, 1020, 1166, 1278, 1854ms였습니다. 10회 중 6회가 1000ms를 넘었고 항상 3개 요청이 모두 호출된 뒤 버튼이 나타났습니다. 대기를 넉넉히 주면 버튼은 항상 나타나므로 경합이나 갱신 순서 결함이 아니라 느린 것입니다.
4. 첫 시험만 실패하는 이유: 파일의 첫 시험이 모듈 초기화, JIT, 첫 렌더 비용을 모두 부담합니다(무부하에서도 372ms로 나머지 시험의 170ms보다 2배 이상 큽니다). 나머지 시험은 이미 데워진 상태입니다.
5. 공유 상태 누출 가설: `fetch`는 시험마다 `vi.stubGlobal`로 새로 만들고 `afterEach`에서 `unstubAllGlobals`를 호출합니다. `setup-dom.ts`는 매 시험 뒤 `cleanup()`을 합니다. 이 파일은 가짜 타이머(`vi.useFakeTimers`)를 쓰지 않습니다. 실패가 항상 첫 시험에서만 나왔고 대기 상한을 늘리면 사라지므로 누출 증거는 없습니다. 기각합니다.

## 수리
`web/components/StaffSchedule.acknowledgement.test.tsx`만 고쳤습니다.
- 파일 범위에서 RTL `asyncUtilTimeout`을 8000ms로 늘립니다(`beforeAll`에서 설정하고 `afterAll`에서 원래 값으로 복원합니다).
- RTL 대기가 vitest 시험 제한(기본 5000ms)에 먼저 잘리지 않도록 `describe`의 시험 제한을 20000ms로 늘립니다.
- 기대값은 하나도 바꾸지 않았고, skip과 재시도도 쓰지 않았습니다. 시험은 여전히 '데이터가 온 뒤 버튼이 보인다'를 기다리고 그 뒤 같은 단언을 합니다.
- 부정 대조: 확인 대상이 빈 목록이라 버튼이 영원히 나타나지 않는 임시 시험은 약 8070ms 뒤 `Unable to find role="button"`으로 실패했습니다. 설정이 실제로 적용되고, 진짜 결함은 여전히 실패로 잡힙니다. 임시 시험은 삭제했습니다.
- 대안으로 `web/test/setup-dom.ts`에서 전역 상한을 늘리는 방법이 있으나 모든 컴포넌트 시험에 영향을 주므로 이번에는 하지 않았습니다.

## 검증
- 같은 부하(44개 반복문)에서 수리 후 파일 단독 15회 연속 통과했습니다(수리 전은 5회 중 2회 실패).
- 파일 단독 무부하 실행: 8건 통과.
- 관련 컴포넌트 시험 `components/StaffSchedule*`, `components/ScheduleParticipantAcknowledgement*`(4개 파일, 19건): 모두 통과.
- 부하 상태에서 이웃 파일 `StaffSchedule.calendar`, `StaffSchedule.vacancy`, `ScheduleParticipantAcknowledgement.context`(수리하지 않은 상태) 8회: 모두 통과.
- `pnpm --dir web run typecheck`: 오류 0건(exit 0).
- 한계: 15회와 5회는 표본이 작습니다. 수리 후 0/15 실패는 수리 전 약 40% 실패율과 비교해 유의한 감소이지만 영구 보장은 아닙니다.

## 남은 위험
- 같은 패턴의 위험이 있는 시험(`fetch` 스텁 후 `findBy*` 또는 `waitFor`에 기본 1000ms 상한을 쓰는 파일)이 많습니다. 이번에는 고치지 않았고, 대기 호출이 많은 순서로 적습니다: `ManagerConversationSurface.test.tsx`(45), `MemberRoster.test.tsx`(42), `StaffAvailabilityReply.test.tsx`(37), `SupportInquiry.test.tsx`(25), `OperationDistributionInbox.test.tsx`(25), `OperationStandardsRevision.test.tsx`(22), `StaffSchedule.calendar.test.tsx`(19), `InspectionSessionLifecycle.test.tsx`(19), `OperationStandardsAuthor.test.tsx`(15), `InspectionSessionCreate.test.tsx`(15). 이 중 `StaffSchedule`을 같은 방식으로 통째로 마운트하는 `StaffSchedule.calendar`와 `StaffSchedule.vacancy`는 부하 8회에서 실패하지 않았으므로 우선순위가 낮습니다.
- 근본 대책은 `web/test/setup-dom.ts`나 `vitest.config.ts`에서 컴포넌트 갈래의 기본 `asyncUtilTimeout`과 `testTimeout`을 한 번에 올리는 것입니다. 어느 값이 적절한지 결정이 필요하므로 이번 범위에서 제외했습니다.
- 8000ms는 이 기계의 2배 과부하에서 측정한 최대 1854ms에 비해 약 4배 여유입니다. 그보다 느린 환경에서는 다시 실패할 수 있습니다.
- 사용자가 보고한 실패 환경(pytest harness 동시 실행)을 그대로 재현하지는 않았고, 같은 성격의 CPU 경합을 인위로 만들었습니다.

## 통합 시 주의
변경 파일 전체 목록(작업 트리 기준 이번 작업에서 만든 변경):
- `web/components/StaffSchedule.acknowledgement.test.tsx` (수정: 임포트에 `configure`, `getConfig`, `afterAll`, `beforeAll` 추가, 파일 범위 대기 상한 설정, `describe`에 시험 제한 옵션 추가)

그 외 삭제된 임시 파일은 없고, 작업 트리에 남은 임시 파일도 없습니다(임시 시험 `zz_probe.test.tsx`, `zz_neg.test.tsx`는 삭제했습니다). 이 작업 트리의 다른 수정과 미추적 파일은 W 후보 m19 복사본에 원래 있던 것이며 이번 작업에서 건드리지 않았습니다. 이 변경은 시험 파일 한 곳이라 W에 적용할 때 충돌 가능성이 낮습니다. 단 W에서 같은 시험 파일의 import 줄이나 `describe` 줄이 바뀌었다면 그 두 곳과 `afterEach` 아래 상수 블록만 수동으로 옮기면 됩니다. 증거 파일(`probe.log`, `neg.log`)은 scratchpad에만 있습니다. git commit은 하지 않았습니다.
