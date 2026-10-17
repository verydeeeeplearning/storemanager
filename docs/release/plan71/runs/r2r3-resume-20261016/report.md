# PLAN71 R2·R3-A 재개 검증 기록

작성일: 2026-10-16. 기준 인계는 [HANDOFF_next_agent_20261016.md](../../HANDOFF_next_agent_20261016.md), 구현 계획은 [v3.3](../../AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)입니다. 사용자가 기존 계획의 계속 구현과 변이 점검 인수를 지시했습니다. R0~R5 범위를 줄이거나 이번 부분 구현을 전체 자율 운영의 완료로 바꾸지 않았습니다.

## 1. 코드와 환경

제품 정본은 W(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`), 브랜치는 `codex/plan70-phase6`입니다. 시작 HEAD는 `e036b9b1575cd2786ac126712387906d92522945`이고 기존 미커밋 변경을 보존했습니다. 이번 변경도 미커밋 상태입니다.

최종 제품 실행 digest는 `sha256:12504673e12b2f730626b8ea3d7f23f785721d5c46b3b4e8fa6c36243414f890`입니다. 실제 모델의 W 실행 10~12와 정적·PG·브라우저·최종 게이트 후보를 대조했습니다. [후보 전후 manifest](candidate-final-before.json)는 검사한 파일별 SHA와 설치 버전을 기록합니다. 검사 전후 manifest의 실행 digest·선택 파일 SHA·설치 버전이 모두 같습니다.

PG는 소유한 `storeos-r1-pg-20261015` 컨테이너의 loopback 55470입니다. 일반 PG 시험은 `storeos`, 변이는 별도 복사본과 `storeos_mut_b`, 실제 생성 모델 평가는 `storeos_dev`를 사용했습니다. 5433·55468·55469는 사용하지 않았습니다. 기존 0308~0314 migration은 실제 모델 평가 DB에 공식 runner로 적용했고 migration 파일은 바꾸지 않았습니다.

Node.js 22.20.0, pnpm 10.29.2, Playwright 1.61.0을 사용했습니다. Python 3.13.12을 사용했고 LangChain 생태계 설치 버전은 manifest에 있습니다.

브라우저는 새로 만든 `storeos_dev_plan70_e2e`에서 기존 표준 seed와 manager E2E를 사용했습니다. 복사된 모델 경로 ID 충돌은 그 새 E2E DB에서만 `model_versions`를 초기화해 해결했습니다. 앱 3120·API 8120, 합성 직원, 대역 생성 모델·앱 알림 경로입니다. 실제 직원 연락·외부 발송·근무 배정은 하지 않았습니다. E2E 서버 종료와 포트 해제를 확인한 뒤 production build를 실행했습니다.

## 2. 구현한 결과

- **R2 계획 경쟁:** 한 목표에 연결된 서로 다른 두 accepted CHECK·Case·run을 실제 접수·깨움·큐 경로로 만들었습니다. head 경쟁에서 하나만 채택하고 다른 요청은 `STALE_PLAN`으로 끝나며 부분 revision·단계·취소 사건이 남지 않습니다.
- **RT-02 장부 경쟁:** 서로 다른 두 run의 경쟁과 app 역할의 SQL 직접 경쟁을 나눴습니다. 실제 advisory 대기 상태를 조회하고 초과 잠재 충족량의 거절을 확인했습니다.
- **직원 회신 조회:** 기존 `manager_schedule_context`가 같은 주·같은 매장의 최신 회신, 일부 가능 시간, 사건 시각, 교체된 이전 회신 수를 읽습니다. 기존 일정 서비스의 상태 접기를 재사용하며 개인 사유·직원 신원·순위는 전달하지 않습니다.
- **선정 저장:** 선정 artifact·수요 자리 점유·결원 Case 전이를 한 transaction에 묶었습니다. Case 전이 실패를 주입하면 모두 rollback됩니다.
- **답변 복구:** 실제 모델이 2,375 UTF-8 바이트 답변을 제출해 저장이 실패한 trace를 보존했습니다. 기존 2,000바이트 제한 안에서 다시 줄여 제출하도록 기존 대화·운영 답변 도구가 피드백을 반환합니다. native Agent·실제 PG 시험은 긴 초안 0건·수정 답변 1건·재생 중복 0건을 확인합니다.
- **평가 비용:** 반복 번호가 두 자리 이상이면 비용에서 빠지던 glob을 바로잡았습니다. 합성 대조의 집계는 수정 전 17원, 수정 후 기대한 32원입니다.

구체적인 동작과 제약은 [R2 보고](../r2-goal-criteria-plan-20261015/report.md), [R3-A 보고](../r3a-demand-ledger-seat-20261015/report.md), [실제 모델·trace 보고](../r3a-staffing-read-20261016/report.md)를 따릅니다.

## 3. 변이 점검

[새 결과 JSON](../r2r3-mutation-20261016/resume-mutation-results.json)에 계획 head 잠금 1개와 수요 장부 20개의 개별 결과·실패 시험·복원 해시를 기록했습니다. 21개 모두 시험 본문 실패로 잡았고 복사본 파일을 원래 바이트로 복원했습니다. setup 오류나 중단을 변이 검출로 세지 않았습니다.

기존 장부 67개 전부를 이번 후보에서 새로 실행했다고 합산하지 않습니다. 수요 종류 대조 1개는 종류가 이미 demand ID에 포함된 중복 방어층입니다. 기존 계획 SQL 2개와 결원 자리 3개의 제한은 앞선 분류대로 남겼습니다. 옛 실행의 부분 로그와 이번 재실행은 구분해 보존했습니다.

## 4. 검사 결과

아래 실행은 범위가 겹칩니다. 합계를 기능 성공 수로 사용하지 않습니다.

| 검사 | 후보·실행 경계 | 결과 |
|---|---|---|
| R2·장부·자리·일정 관련 PG | 답변 복구 병합 전 W | 386 passed, 1,374.37초 |
| 하네스 | 답변 복구 병합 전 W | 949 passed, 2 skipped, 373.32초 |
| 답변 native graph·회신·자리 관련 PG | 최종 제품 코드 W | 32 passed, 2 warnings, 100.20초 |
| 기존 manager 브라우저 critical flow | 최종 제품 코드, 합성 PG·대역 모델 | 4 passed(준비 1·사용자 흐름 3), 4.6분 |
| 문서·계획 라우팅 | 최종 문서 갱신 후 | 16 passed |
| 분리 저장 호출 센서 | `schedules.py`의 남은 허용 호출 수를 2→1로 축소 | 3 passed |
| 최종 `pnpm run verify:full` | 실제 모델 off, PG DSN은 port 1로 명시해 별도 PG 시험과 분리 | 종료 코드 0. 백엔드 11,820 passed·4,257 skipped·1 xfailed, 웹 4,013 passed·6 skipped, 보안 1,060 passed·1,021 skipped. 타입·OpenAPI·production build 통과 |

원본 로그는 W의 `tmp/r2r3-resume-20261016/`에 있습니다. [검사 요약과 원본 해시](verification-evidence.json)는 실행 명령·후보·결과·원본 파일을 연결합니다.

첫 전체 게이트는 1 failed·11,819 passed·4,257 skipped·1 xfailed였습니다. 실패는 `test_the_known_list_shrinks_when_a_call_site_is_converted`입니다. 선정 저장의 원자화로 분리 커밋이 2곳에서 1곳으로 줄었는데 검사 목록이 2를 유지했습니다. 허용 수를 낮추고 관련 3건을 먼저 통과시킨 뒤 전체 게이트를 다시 실행했습니다. 실패 로그는 `verify-full-budget-final.log`로 보존합니다.

그 전의 `unit-harness-interrupted.log`는 임시 Next 빌드 사본을 Git 검색이 읽던 중 중단한 실행입니다. 이 중단 실행의 중간 F 표시는 개별 traceback이 생성되지 않아 원인을 확정하지 못했습니다. 최종 완주에서는 재현되지 않았고, 중단 실행을 성공으로 바꾸지 않았습니다. 생성한 `/tmp/`를 검색 대상에서 제외한 뒤 환경 변수 검출의 양성·음성 대조를 확인했습니다. 제품 소스 검사는 유지했습니다. 테스트 종료 뒤 보이는 psycopg pool destructor의 닫힌 출력 logging 오류는 위 assertion 실패와 구분합니다.

비용 집계 회귀를 발견하고 초반에 중단한 전체 실행은 `verify-full-pre-budget-fix.log`입니다. 그 뒤 비용 집계 시험을 먼저 RED→GREEN으로 수행했습니다. 중단 로그는 완료 게이트로 세지 않습니다.

기존 AGENTS 자동 적재 지침의 20,000바이트 초과는 중복된 설명을 연결 문서로 옮겨 해결했습니다. 한도와 검사 자체는 유지했고 최종 전체 게이트에 같은 검사가 포함됩니다.

Next build는 자동 생성 파일 `web/next-env.d.ts`의 route 타입 참조를 `.next/dev/types`에서 `.next/types`로 갱신했습니다. 제품 코드 수정과 구분합니다.

일반 전체 게이트의 skip은 PG·AGE·외부 조건·`awaiting_impl` 경계에 따릅니다. 별도 실 PG 실행을 skip에 포함해 미실행으로 오인하지 않으며, 전체 게이트 통과로 미구현 기능까지 인수하지 않습니다.

## 5. 실제 Agent 실행 근거

최종 실제 W 사례 candidate-K-10~12는 각 3회 모델 호출, 20·24·23원입니다. 최신 불가 회신·10~17시 일부 가능 회신·이전 회신 교체·미확인 범위를 설명하고 대화 저장을 마쳤습니다. 기준선은 회신 내용이 없어 8회·58원이 들었습니다. 전체 K 묶음은 321원, 기존 평가 포함 집계는 3,052원으로 승인된 10,000원 한도 안입니다.

Langfuse의 정확한 trace ID를 조회하고 원격·로컬 사건 순번·이름·run·부모·payload 참조를 13개 실행 모두 대조했습니다. 모델 request ID를 실제 예산 원장과 연결했고, 최종 W 3개는 각각 원격·로컬 20개 사건과 실행 digest가 일치합니다. 원격 본문은 정책상 null이고 actor_id는 없습니다. 허용된 로컬 모델 입출력·도구 인자·결과, PG 회신과 저장된 대화를 연결해 내용을 읽었습니다. 해시 일치만으로 의미 검토를 대신하지 않았습니다.

- 최종 W: `trace:39a6fe5b-2503-5d8b-9b86-28eed2706a0a`, `trace:46243dab-e961-5171-a9e6-7aeea341ae25`, `trace:f525f83e-d07e-5767-804a-4f566318fe1c`
- 길이 초과 실패: `trace:3083e838-e968-59e7-8b4c-85ecf2db3a6e`
- 상세 대조: [trace 수신 기록](trace-receipt-review.json), 원본 전체는 `tmp/r2r3-resume-20261016/trace-content-review.json`

실제 모델이 긴 답변을 자연스럽게 축약해 재시도한 실행은 아직 관찰하지 않았습니다. 복구 메커니즘은 native Agent·실제 PG의 고정 응답 모델로 검증했고, 최종 실제 모델 3회에서는 길이 초과가 재발하지 않았습니다. 이 경계를 구분합니다.

## 6. 다음 구현과 미검증

R2는 동적 Decision의 실제 모델·공급자 소비, 점주의 NEEDS_OWNER_CONFIRMATION 처리 API·화면, 관측 생산자·파생 업무 완료 연결이 남아 있습니다. R3-A는 후보 선정 도구, 지속 위임에 따른 실행, 실제 근무표 개정·배정, 거절·만료·철회·무응답·worker crash 복구, 실제 출근과의 구분이 남아 있습니다. R3-B, R4, R5는 기존 순서와 범위를 유지합니다.

이번 결과는 현재 회신 조회와 안전한 저장까지의 검증입니다. 전체 결원 해결, OpenAI Decision, 운영 배포·외부 공급자·실제 직원 결과·경보 수신을 완료로 표시하지 않습니다. W의 결과를 기본 폴더로 통합하거나 커밋·push·배포하지 않았습니다.

