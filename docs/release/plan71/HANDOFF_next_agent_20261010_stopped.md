# PLAN71 구현 중지·다음 Agent 인계

**2026-10-10 한국 시간 06:30경 사용자 요청으로 구현을 중지했습니다. 전체 구현은 미완료입니다.** 이전의 계속 구현 지시는 이 중지 지시가 대체합니다. 다음 Agent가 사용자의 재개 지시를 받으면 아래 실제 파일과 로그부터 확인합니다.

## 1. 첫 확인 사항

- **W의 현재 전체 시험은 통과 상태가 아닙니다.** 마지막 실제 PG는 7 passed·1 failed입니다. 이후 작성 중이던 새 단위 시험은 아직 없는 모듈을 import합니다. 따라서 현재 전체 pytest는 수집 단계에서도 실패할 수 있습니다. 이 파일을 몰래 지우거나 skip해서 초록으로 만들지 않습니다.
- W의 P6 코드와 F의 평가 코드는 **미커밋·미통합 상태로 보존**했습니다. 기본 폴더 M만 보고 최신 제품 구현으로 판단하지 않습니다. 이번 재개 구간에서 커밋·push·PR·배포·외부 발송은 하지 않았습니다.
- 하위 에이전트 작업을 중지했습니다. 확인 시 작업 폴더를 사용하는 pytest·node·pnpm·uv 프로세스와 3120/8120 listener는 없었습니다. 기존 로컬 PostgreSQL 55468은 유지했습니다.
- 기존 설계 범위는 제품 기능 64개와 공통 기반 7개입니다. 이번에 좁게 검증한 기능을 전체 제품 완료로 해석하지 않습니다.

## 2. 작업 위치와 보존

| 구분 | 절대 경로 | 현재 역할 |
|---|---|---|
| M | `C:/Users/aquap/Desktop/내 가게 매니저` | 설계·계획·인계 사본과 백업 |
| **W** | **`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`** | **현재 제품 구현 정본** |
| **F** | **`C:/Users/aquap/.codex/worktrees/plan71-adlc-foundation/내 가게 매니저`** | C02/C05/C06 평가 부분 구현. W에 미통합 |

M HEAD는 `e052d86d79e3e9a11e1865c28fadbac18c81d1ec`, W/F HEAD는 `e036b9b1575cd2786ac126712387906d92522945`입니다. 실제 후보에는 변경·미추적 파일이 있으므로 HEAD만으로 재현되지 않습니다.

중지 시점에 M 27개, W 227개, F 22개의 관련 변경 파일을 바이트 사본·hash·추적 diff로 보존했습니다. 이는 이전부터 있던 변경을 포함한 인수 수치입니다. 저장소의 모든 파일 수나 이번에 새로 구현한 파일 수가 아닙니다.

백업은 `C:/Users/aquap/Desktop/내 가게 매니저/tmp/plan71-user-stop-20261010T063042+0900`입니다. [스냅샷 기록](runs/user-stop-snapshot-20261010.json)에 각 폴더의 manifest hash가 있습니다. 시크릿·환경 파일·의존 폴더·DB 덤프는 넣지 않았습니다. 최종 인계 문서는 스냅샷 뒤 작성했습니다.

W의 `.venv`는 M 환경을 참조합니다. W와 F의 Node 의존 폴더는 각각 내부 설치본입니다. F에서는 중지 전 `pnpm install --offline --frozen-lockfile --ignore-scripts`로 로컬 의존성을 준비했으며, 직원 화면 코드는 아직 변경하지 않았습니다. 기존 W의 Node junction은 W `tmp/plan71-node-links-20261010/`에 보존돼 있습니다. 이 폴더들을 임의로 재귀 삭제하지 않습니다.

## 3. 이번 재개 구간에서 구현한 부분

| 변경 | 보존된 파일·의미 | 검증 범위 |
|---|---|---|
| native 원천 oracle | W `e2e/manager/fixtures/margin_reobserve.py`, `scripts/e2e/manager_native_oracle.py` | native probe는 rollback 트랜잭션, 원천 읽기는 중첩 rollback에서 app 역할·기존 RLS/권한 잠금 사용. 역할/GUC 복원. 관련 unit 8 passed·ruff/mypy 통과를 담당자가 보고. 실제 브라우저는 재실행하지 않음 |
| 시연 확인 기한 | W `scripts/dev/manager_plan70_demo.py`, `test/unit/test_manager_plan70_native_browser_gateway.py` | 15초를 30초로 조정. 기존 trace에서 검토까지 14.845초가 걸려 승인 직전 만료됐음. 실제 승인·기한 검사 유지. 관련 unit 85 passed·ruff/mypy 통과를 담당자가 보고 |
| 예정 확인의 API·화면 표시 | W `src/infrastructure/api/manager_intents.py`, `web/lib/manager-conversation-view.ts`, `web/lib/api/generated.ts`, 관련 unit/계약 시험 | native producer+저장 TASK+check 선언+명시 시각을 확인해 공개 DTO만 `check`로 표시. 저장 payload·preview hash는 불변. 웹 라벨은 ‘예정 확인’. legacy task 호환과 빠진 시각 거절 확인 |
| 활동 화면 새로고침 검사 | W `e2e/manager/tests/agent-activity.spec.ts` | Next 경로 알림을 제품 오류로 오인하던 전역 alert 검사를 활동 영역으로 좁힘. 새로고침 API 성공·버튼 복귀·기존 업무 링크도 검사. E2E 재실행 미완료 |
| 마감 원천의 실제 graph 시험 | W `test/integration/test_manager_deadline_native_graph_pg.py` | canonical 마감 기록→원천→Case/run→실제 graph→목록·상세 조회 시험을 작성했으나 아래 실제 PG에서 실패. 수리 미완료 |
| C05 평가 수치 연결 | F `src/infrastructure/evaluation/feature_gate_mapping.py`, `test/unit/evaluation/test_feature_gate_mapping.py` | 기존 evaluate_thresholds·p95 재사용. 원천 shadow/정산/승인/outbox/도구 권한/실패 사실이 없으면 거절하고 실제 효과는 승격 부적격. 새 unit 45개, 관련 합계 64 passed·ruff/mypy 통과를 담당자가 보고. SDK/서버 증거 저장·승격 연결은 미구현 |

담당자 보고의 시험 결과와 부모가 파일 로그로 보존한 결과를 구별합니다. 서로 겹치는 시험이나 다른 후보의 통과 건수를 더해 하나의 전체 통과 수로 표시하지 않습니다.

## 4. 부모가 직접 실행한 최신 검증

로그는 모두 **W의 `tmp/`**에 있습니다.

| 로그·명령 | 실제 결과 |
|---|---|
| `plan71-review-kind-red-20261010.log` | API 종류 회귀 RED: 1 failed·2 passed·15 deselected |
| `plan71-review-kind-green-20261010.log` | API·enum 라벨·도메인 라벨: 60 passed·1 warning·5.27초·exit 0 |
| `plan71-review-kind-final-unit-20261010.log` | 시각 없는 check 거절까지 추가한 API 파일: 19 passed·1 warning·0.83초·exit 0 |
| `plan71-review-kind-web-20261010.log` | 웹 view 단위: 41 passed·exit 0 |
| `plan71-typecheck-e2e-20261010.log` | E2E 타입 검사 exit 0 |
| `plan71-c01-static-resume-20261010.log` | ruff lint·2093개 포맷 검사·mypy 779개 소스 통과. UV_FROZEN 때문에 잠금 최신성 검사가 제한돼 별도로 해당 변수를 제거하고 `uv lock --check` 실행, 126 packages·exit 0 확인 |
| **`plan71-deadline-review-focus1-20261010.log`, session 19950** | **1 failed·7 passed·1 warning·26.58초·exit 1**. session은 정상 종료했으며 다시 기다릴 실행이 아님 |

실제 PG의 7개 통과는 `test/integration/test_native_manager_intent_private_review_pg.py`입니다. TASK/CHECK의 실제 목록·단건 표시, 원문·hash 보존, 다른 사용자·권한 회수·만료 조회 거절을 포함합니다.

실패한 새 deadline graph 시험은 **첫 대화 fixture graph 실행**에서 `ModelCallBlocked: provider did not return measured usage`로 멈춥니다. 당시 provider attempt는 1회, completed response는 0회입니다. 실제 deadline source 연쇄까지 도달하지 않았으므로 그 연쇄를 실패 또는 성공으로 단정하지 않습니다. `gateway_for`에 준 고정 응답 형태를 기존 composition 시험의 계약과 대조하는 것이 다음 진단입니다. 생산 usage/budget 검사를 완화하거나 사용량을 꾸며 통과시키지 않습니다.

이 실행 후보는 [resume1 manifest](runs/p71-p6-resume1-20261010-manifest.json)입니다. executable digest는 `sha256:b077bf1287cd91aec5eb9804bcfbcc829d354d2e49ac77681d4ad43a63c35d54`, 변경 파일 manifest digest는 `689050de1f5201c278885c6fba2fe7b2bde51317d04e9bdeb68f88e7f2463c3e`입니다. 해당 174개 파일은 중지 시점에도 hash가 같았습니다. 다만 다음 절의 새 시험 파일이 추가돼 **현재 폴더 전체를 이 후보의 통과 상태로 볼 수 없습니다.**

## 5. 중간 상태로 멈춘 마감 알림 화면 연결

새 파일 **`test/unit/api/test_manager_deadline_briefing.py`**만 추가된 상태입니다. 이 파일이 import하는 **`src/infrastructure/api/manager_deadline_briefing.py`는 아직 없습니다.** 작성 중인 RED 시험을 보존했으며 이 파일의 실제 실행·통과는 확인하지 않았습니다. generated.ts·화면의 알림 연결까지 구현했다고 해석하지 않습니다.

확인한 제품 공백은 다음과 같습니다. 매니저가 꺼져 있을 때 마감 점검은 `notification_deliveries`에 app/run_id NULL 행을 남기지만, 일반 알림함은 기존 briefing의 run 카드 원천을 사용해 이 행을 읽지 못합니다. PLAN70 6.9와 기존 sweep 파일 머리말에도 남겨 둔 공백입니다.

검토한 후속 설계는 기존 `PostgresManagerService.today()` 원천에 정확한 수신자·현재 회원/매장·grant deadline 결속을 확인한 읽기 항목을 추가하는 것입니다. raw title/body를 그대로 내보내지 않고, 실제 표시되는 native Case 카드와 중복을 대사합니다. 단순 Case 존재 검사만으로 fallback을 숨기면 attention 없는 Case 때문에 알림이 사라질 수 있습니다.

Case 없는 행에 가짜 Case ID를 넣지 않습니다. 기존 DTO·화면이 Case 링크를 전제로 하므로 읽기 전용 상세 목적지와 해당 소비자를 함께 변경해야 합니다. 실제 공고 상세 route는 `web/app/store/grants/[opportunityId]/page.tsx`입니다. 이 화면은 현재 cookie 매장을 사용하므로, 다른 매장 알림에서 접근할 때 대상 매장·현재 접근권한·화면 표시·API 인자가 같아야 합니다. 접근할 수 없는 매장을 첫 매장으로 조용히 바꾸지 않습니다. **이는 인계할 설계이며 아직 구현한 결과가 아닙니다.**

## 6. F 평가 코드와 직원 기능 조사

F에는 기존 C02/C06 평가 계약·카탈로그·실제 접수 시나리오와 이번 C05 순수 계산 접합이 있습니다. 기존 기반 74개 검사와 실제 합성 PG 접수 3개 통과 기록은 [이전 기준선](runs/claude-handoff-baseline-20261010.md)의 범위대로 유지합니다. C05 DTO와 verification_ref 문자열은 서버 인증이 아닙니다. authenticated resolver, 동결된 DB 증거·threshold, scenario→golden UUID/digest, SDK·production golden factory 연결이 남았습니다. 실제 업무 쓰기의 기능 인수 관측을 shadow-only 승격으로 자동 변환하지 않습니다.

F015~F023의 읽기 조사에서 다음 후속 묶음을 확인했습니다. 이번 직원 UI 구현은 의존성 준비 후 중지했으며 **직원 화면 소스 변경은 없습니다.**

- F020/F022: 직원 본인 task 진행·완료, 근태 정정 상세·이의·철회 화면이 미접합입니다. 현재 StaffTask PATCH에는 version/CAS/idempotency key가 없고 상태를 덮어씁니다. UI의 사전 GET은 원자 CAS를 대신하지 않습니다. API·상태 전이 계약까지 검토한 뒤 실제 PG·브라우저로 인수합니다.
- F015/F016/F022: 확인형 점검은 있으나 사진 항목의 session/item/assignment 결속과 사람 판정→마감 연결이 부족합니다. 기존 operation_session의 vision 참조 요구와 PLAN71의 사람 판정 설계를 대조해야 합니다. 사람 판정을 vision 결과로 가장하지 않습니다.
- F017/F018: 사고 복구와 근무표의 기존 API·시험을 재사용하고 같은 후보의 연결 인수를 보강합니다.
- F019: PLAN70 P7의 native 준비본·정확한 승인·outbox·한국 시간 22~08시 durable 보류 연결이 남았습니다.
- F021: 기존 계산과 별도로 전문가 서명/keyring 운영 노출 조건을 유지합니다.
- F023: 초대와 별개인 교육·장비·외부 계정 인수 증거 계약이 필요합니다.

이 조사 항목은 이번에 실제 기능 시험을 실행한 결과가 아닙니다. 기존 `test/integration/test_employee_operations_api_pg.py`, `test_manual_check_submission_pg.py`, `test_manual_check_judgment_pg.py`, operation session 관련 PG 및 직원 화면 시험부터 확인합니다.

## 7. 다음 Agent의 재개 순서

1. 사용자 재개 지시 후 AGENTS·이 인계·PLAN71·실행 대장을 읽고 M/W/F 변경을 보존합니다. 현재 새 RED 시험과 아직 없는 모듈부터 확인합니다. 앱이 이미 전체 통과했다고 가정하지 않습니다.
2. 신규 deadline graph fixture의 실제 실패를 수리하고, 중간 단계의 fallback 브리핑·상세 이동 연결을 완성합니다. 기존 브라우저 실패의 oracle·기한·API·활동 검사 수리가 실제 환경에서도 해결됐는지 확인합니다.
3. 새 후보를 고정해 기존 19개 PG 파일과 이번 영향 파일, 매니저 브라우저 6개 spec, 서버 종료 후 verify:full, PLAN70 6.1~6.9 감사를 수행합니다. 6.7 플래그 false 이후 기존 due/source 실행의 통합 복귀 증거도 확인합니다. **C01은 아직 미완료입니다.**
4. C01 완료 뒤 F의 신규 파일과 ports/test 변경을 차이 단위로 W에 통합합니다. C02/C05/C06의 남은 서버·SDK 연결과 전체 기능 작업을 이어갑니다. P7/P8·연동 37개·외부 인수 조건은 계획에 유지합니다.

PG/브라우저/전체 게이트 중에는 W 파일을 바꾸지 않고 공유 DB 시험은 직렬 실행합니다. SQL0186~0191은 성공 적용됐으므로 수정하지 않습니다. PG는 `127.0.0.1:55468/storeos_plan70_phase6_k05`, 브라우저는 `storeos_dev_plan70_e2e`입니다. 보존 DB `storeos_dev_plan70_e2e_preserved_20261010`과 보호된 `storeos_dev_plan68_e2e`는 reset/reseed하지 않습니다. 최신 브라우저 명령·의존성 주의사항은 [이전 기준선 §3](runs/claude-handoff-baseline-20261010.md#3-브라우저-환경의-변경-사항)을 따릅니다.
