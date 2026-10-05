# PLAN68 다른 Agent 인계 — 2026-10-05

이 문서는 2026-10-05 세션을 마치며 다음 Agent 가 이어서 작업할 수 있도록 현재 상태, 다음 작업, 환경 규칙을 정리한다. 이전 인계 문서([2026-10-04](HANDOFF_next_agent_20261004.md))보다 이 문서가 우선한다. 특히 이전 문서의 PG DB 이름(`storeos_plan68_intake`)과 남은 실패 목록은 더 이상 맞지 않으므로, 이 문서의 '환경과 작업 규칙' 절을 따른다.

## 1. 사용자 지시와 범위

사용자는 PLAN68 의 49개 작업을 모두 완료할 때까지 진행하기를 원한다(2026-10-04). 따라서 한 작업이 끝나도 멈추지 않고 실행 대장(`implementation-status.json`)의 다음 작업으로 넘어간다. 반면 외부 게이트(GCP 배포, 카카오 활성화, 전문가 사인오프, 실기기, 실고객 파일럿, 비밀값 교체, LAB-01)는 로컬·합성 범위까지만 진행하고, 차단 사유와 증거를 기록한 뒤 사용자 승인을 받아야 한다. 또한 각 작업은 계획서를 쓰고 AskUserQuestion 으로 승인을 받은 뒤 구현한다(사용자 전역 지침의 계획·TDD 절차).

## 2. 현재 상태 (HEAD 93fcb425, 로컬 main, push 하지 않음)

실행 대장 기준 49개 작업 중 complete 2, in_progress 14, verification 1, pending 32 이고, 21개 요구는 모두 unverified 다. 이 숫자를 제품 구현률로 환산하지 않는다. 이번 세션(2026-10-04~05)에 커밋한 범위는 다음과 같다.

| 작업 | 상태 | 커밋 | 계획서 |
|---|---|---|---|
| M1 종료 항목, Q02 | M1 게이트 로컬 기준 기록 | b468f0e9, 95907b56 등 | [M1 게이트 기록](m1-gate-record-20261004.md) |
| K06 재개 약속 소비와 결정론 재확인, heartbeat | in_progress(점주 확인 seam) | c3c8936e, bf27ee5a, c59baf75, 9ca9ca0c | [K06](k06-implementation-plan-20261004.md) |
| K07 원천 사건 inbox | in_progress(margin 입력 producer 1종) | 75f59bca, 29ea38e0, 492caf10 | [K07](k07-implementation-plan-20261005.md) |
| K08-A 새 사실 재판단 | in_progress(K08-B·C 남음) | 7989f690, 93fcb425 | [K08-A](k08a-implementation-plan-20261005.md) |
| U05 업무 상세의 정직한 상태 표시 | 계획 승인, 구현 전 | 이 인계 커밋 | [U05](u05-implementation-plan-20261005.md) |

K06, K07, K08-A 의 기능 플래그(`MANAGER_WAKEUPS_ENABLED`, `MANAGER_SOURCE_EVENTS_ENABLED`, `MANAGER_REASSESSMENT_ENABLED`)는 모두 기본값이 꺼짐이다. 각 작업의 남은 한계는 실행 대장의 `limitations` 와 계획서 Notes 절에 있다.

마지막 검증(93fcb425 직전 작업 트리, 55468 / storeos_k05): manager PG 회귀 473 passed, 마지막 결정 저장소 변경 뒤 결정·plan·정책·생산자·재판단 파일 92 passed, 재판단 tick e2e 8 및 예약 9 passed. 단위·하네스·보안 6880 passed 이며 실패 1건은 기존 무관 실패다(아래 4절). 이 숫자는 그 시점의 증거이므로, 이후 변경 뒤의 GREEN 으로 인용하지 않는다.

## 3. 다음 작업 순서

1. **U05 구현(M2).** [U05 계획서](u05-implementation-plan-20261005.md)는 사용자 승인을 받았다(범위: M2 갭 전부, 중지 진행은 상세 DTO 의 별도 필드, 다음 확인은 원장 약속과 tick heartbeat 기준, 상세 경로는 `/cases/[caseId]` 유지와 `from=work` 복귀 문맥). 계획서 Notes 절에 조사 결과(파일과 줄 번호)가 있으므로 다시 조사하지 않아도 된다. Phase 1(도메인 표시 규칙)의 RED 시험부터 시작한다. 웹을 고치기 전에 `docs/agents/e2e-control.md` §A·§B 를 읽는다.
2. **Q03(M2 게이트 검증).** 선행은 K05~K08, Q02, U05 다. K08 은 K08-A 만 M2 게이트에 포함한다는 사용자 결정(2026-10-05)이 있으므로, 게이트 기록에 그 범위를 명시한다.
3. **M3.** K08-B(지시 충돌·HOLD·change 의도 소유자)와 K08-C(초안 revision·후보·교정)는 M3 에서 관련 화면과 함께 진행한다. 이어서 K09~K11, U06~U10, U17, Q04 순서로 의존을 확인한다(실행 대장의 `depends_on`).

## 4. 알려진 실패와 미정리 항목

- `test/unit/deploy/test_backend_deploy_workflow.py::test_backend_tests_enforces_non_mock_bff_fastapi_pg_gate` 가 실패한다. `pnpm/action-setup` 고정 해시 단언이 워크플로 파일과 맞지 않는다. 이번 세션 변경과 무관하며 고치지 않았다. 메이저 버전 변경을 검토한 뒤 센서 또는 워크플로를 정해야 한다. 전체 단위 실행에서 이 시험을 deselect 했다면 그 사실을 보고에 적는다.
- 작업 트리의 미추적 `docs/biz/미녀와야수짐_본사제안_20260913/` 과 `tmp/` 는 이 세션이 만든 것이 아니다. 지우거나 커밋하지 않는다.
- K08-A 재검증의 정보성 권고 N4(거절 ToolMessage 의 status 가 기본값 success), N5(`require_claimed_run` 을 공용 모듈로 옮기기), N6(plan 과 재판단의 후보 검증 중복)는 반영하지 않았다. 차단 사항이 아니다.

## 5. 환경과 작업 규칙

- 작업 경로는 `C:\Users\aquap\Desktop\내 가게 매니저` 다. Python 은 `PYTHONUTF8=1 uv run --frozen --no-sync ...` 로 실행한다. pytest 는 `-q` 없이 실행하고 출력을 scratch 파일로 리다이렉트한다.
- **PG 시험 DB 는 `127.0.0.1:55468/storeos_k05` 만 쓴다.** `storeos_dev`, `storeos_plan68_intake`, 포트 5433 은 쓰지 않는다. fixture 가 세션마다 스키마를 초기화하므로 PG pytest 는 한 번에 한 세션만 실행한다. 환경 변수는 다음과 같다.

```bash
export STOREOS_TEST_ADMIN_DSN=postgresql://postgres:postgres@127.0.0.1:55468/storeos_k05
export STOREOS_TEST_APP_DSN=postgresql://app:app@127.0.0.1:55468/storeos_k05
export STOREOS_TEST_SANDBOX_CONTROL_DSN=postgresql://sandbox_control:sandbox_control@127.0.0.1:55468/storeos_k05
export STOREOS_REQUIRE_PG=1
export PYTHONUTF8=1
```

- 매니저 live e2e(`pnpm run e2e:manager`)는 기본 DSN 이 5433 의 `storeos_dev` 이므로 그대로 실행하지 않는다. 55468 에 전용 DB 를 만들고 DSN env 로 지정한다(U05 계획서 Notes 의 e2e 환경 항목).
- 금지: push, `git reset`·`restore`·`clean`·`stash`, 실패를 숨기기 위한 시험 제외, `.env`·`web/.env.local`·`e2e/.env` 읽기와 수정. 커밋은 허용된다. 커밋 메시지에는 실행하지 않은 숫자를 적지 않고, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` 를 붙인다.
- 코드 커밋 전에는 verify 와 simplify 서브에이전트를 실행한다(문서·시험만 바꾼 커밋은 제외). 서브에이전트에는 결과를 파일로 쓰게 하고, 보고가 유실되면 `C:\Users\aquap\.claude\tools\read_subagent_report.py` 로 `~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl` 에서 회수한다(작업 output 파일은 0바이트일 수 있다).
- migration 은 forward-only 다. 다음 번호는 0155 다. 구조화 출력은 LangChain `ToolStrategy` 를 쓰고 provider native 파싱을 쓰지 않는다. Clean Architecture 경계는 `test/harness/test_clean_arch_boundaries.py` 가 강제한다.
- 한국어 문서는 평서체 '~다', 대화 답변은 '~습니다'로 쓰고, 사용자 전역 문체 규칙(한자어 동사, 표준 용어, 아라비아 숫자, 접속사, 줄표 금지)을 따른다.

## 6. 참고 문서

- 라우터: `AGENTS.md` → `docs/HARNESS_PROTOCOL.md` → `docs/plans/PLAN_00_index.md`, `PLAN_68_agent_first_manager.md`, `PLAN_68A`·`68B`·`68C`.
- 실행 대장: `docs/release/plan68/implementation-status.json`, 수용 행렬: `acceptance-matrix.json`.
- 시험 기록: 루트 `TESTING.md` 의 PLAN68 K06, K07, K08-A 절.
