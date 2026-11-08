# PLAN_71 — 전체 기능 ADLC·LangSmith·Engine 구현 계획

**2026-10-21 UI/UX 후속 개발계획:** [MyPAISO 상세 개발계획](PLAN_71_UX_DEVELOPMENT_20261021.md)에 Task별 진행 방식, 접수·질문·상세·복구·목표 결과·기억 적용을 27개 작업으로 나눴습니다. [작업 목록](PLAN_71_UX_DEVELOPMENT_20261021.tasks.json)과 MX-01~14 인수 대응을 포함합니다. 계획 수립이며 기존 기능·작업의 인수 상태와 운영 권한은 바꾸지 않습니다.

**2026-10-15 구현 계획 v3.3:** [전환·구현 계획](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)의 R-1에서 잘못된 기존 구현 제거·대체를 먼저 수행합니다. [RM-01~10](../release/plan71/AUTONOMOUS_LEGACY_RETIREMENT_20261015.md)에 코드 근거·대체·보존·완료 증거를 정리했습니다. 모든 묶음은 baseline trace→build→평가 환경 deploy→test→improve와 실제 결과 비교를 반복합니다. 제품 설계 기준은 v3.2이며, 이번 계획 수립으로 제품 실행을 재개하거나 기존 상태·미결 리뷰를 변경하지 않습니다.

**2026-10-15 v3.2 선택 반영:** 사용자 선택 1·2·3·5·6에 해당하는 목표 기준·계획 채택·UNKNOWN 수요 점유·철회-dispatch·파생 접근권을 [전체 설계](../design/store-os-autonomous-redesign-20261015.md), [기능 계약](../design/store-os-autonomous-feature-contracts-20261015.md), [전환 계획의 REV-01~10](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)에 반영했습니다. 선택 범위의 독립 문서 재검토를 마쳤으며 다른 12개 지적은 미결입니다. 제품 실행·기존 76개 작업의 accepted 상태는 변경하지 않았습니다.

**2026-10-15 v3.1 보완:** [전체 설계](../design/store-os-autonomous-redesign-20261015.md) §4.4·§5.6~5.10은 업장별로 업무·판단을 동적으로 구성하는 현재 설계 기준입니다. DM01~DM12는 고정 목록이 아니며 공통 판단 도구로 새 질문·기준·후보를 runtime에 구성합니다. [전환 계획](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)의 R2·DEC-11~18과 [기능 계약](../design/store-os-autonomous-feature-contracts-20261015.md)을 함께 적용합니다. 문서 보완이며 제품 실행은 재개하지 않았습니다.

**2026-10-15 전체 상세 재설계 v3:** [전체 설계](../design/store-os-autonomous-redesign-20261015.md), [64개 기능·7개 기반 계약](../design/store-os-autonomous-feature-contracts-20261015.md), [R0~R5 전환·구현·검증](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)이 현재 재설계 기준입니다. OpenAI Decisions API의 현재 shadow/근거 검증 범위와 새 질문별 판단·행동 연결을 구분했습니다. 아래 v2와 과거 실행 결과는 이력으로 보존합니다. 제품 구현 중지·P 미통합/최신 실패·기존 76개 작업 상태는 변경하지 않았습니다.

**2026-10-15 재설계:** 사용자가 “인간의 판단 없이도 제대로 가게를 운영하는 Agent”를 기준으로 재설계를 지시했습니다. 점주의 구두 운영 위임을 기억해 실행에 적용하고, Hermes의 파일 구성을 복제하지 않는 애플리케이션 중심 메모리를 설계합니다. [재설계안 v2](../design/autonomous-store-operator-20261015.md)와 [적용 계획](../release/plan71/REDESIGN_IMPLEMENTATION_20261015.md)의 R0~R5를 남은 구현의 설계 기준으로 연결합니다. 기존 64개 기능·7개 기반·76개 작업과 완료 증거를 유지합니다. 현재 제품 구현은 10월15일 중지 상태이며 이번 변경은 설계 문서만입니다. 아래 전체 통과 기록은 각각 당시 후보의 이력이고, 최신 실패·미결은 공통 인계를 따릅니다.

**최신 원문 수집 검증:** 고정 후보 `p71-finish-20261014-f031-source-capture-r2`의 전체96433와 실제PG54368가 모두 실제 종료 코드0입니다. 백엔드11101건·웹4007건·보안1031건·Next75개이며 실제PG389건/skip0입니다. 실행 코드·시험·TESTING 변경은0개이고 자동 타입 선언은 별도로 기록합니다. [원문 수집 보고서](../release/plan71/runs/finish-20261014-f031-source-capture.md)와 [최종 확인 연결 경계](../release/plan71/runs/finish-20261014-f031-final-review-readiness.md)를 따릅니다. 공식 요구사항/서식·최종 제출 자료/API/DB 전이/화면과 전체64+7 인수는 남습니다. 아래 출처 기반 검증은 앞선 기록입니다.

**최신 출처 기반 검증:** F031의 공고 상세 URL·접수기관 문구 저장과 개정·이전 준비실 차단, 제출 자료 값 객체를 구현했습니다. 고정 후보의 전체 검증과 실제PG321건/skip0이 통과했습니다. [출처 기반 보고서](../release/plan71/runs/finish-20261014-f031-submission-sources.md)와 [다음 공식 원문 admission](../release/plan71/runs/finish-20261014-f031-source-admission-readiness.md)을 따릅니다. 공식 원문 읽기·요구사항 snapshot·제출 자료 저장·최종 확인 API/DB전이/UI는 미연결이며 전체 F031과64개 기능·7개 기반의 인수는 남아 있습니다. 아래 원본 다운로드 r5는 앞선 검증입니다.

**2026-10-14 구현 후속:** F031의 실제 값 답변·문서 활용·완료 결과 회복과 초안 근거 원본의 선택·확인·다운로드를 구현했습니다. 원본 다운로드 r5의 전체 검증이 종료 코드0으로 통과했습니다. [최신 공통 인계](../release/plan71/HANDOFF_next_agent_20261013.md)와 [원본 다운로드 보고서](../release/plan71/runs/finish-20261014-f031-attachment-download.md)를 따릅니다. 공식 서식·필수 서류·최종 제출 자료, 남은 UI 개선과 전체64개 기능·7개 기반의 인수는 미결입니다. 아래 c6는 10월13일 당시 결과입니다.

**Status**: Accepted
**작성일**: 2026-10-10
**구현 담당**: Codex(2026-10-13 사용자 재개·UI/UX 개선 구현 지시). 2026-10-10 Claude 병렬 구현과 인수 이력은 보존하며 현재 변경을 W에서 검증합니다.
**현재 단계**: 2026-10-13 진행 중. [UI/UX 구현 결과](../release/plan71/UIUX_IMPLEMENTATION_20261013.md)와 최종 후보 c6의 검증을 반영했습니다. [공통 인계](../release/plan71/HANDOFF_next_agent_20261013.md)와 [재개 검증](../release/plan71/runs/resume-20261013.md)을 따릅니다. C09는 PLAN70 완료를 반영했고 C07은 로컬 서버를 검증했습니다. 전체 64개 기능·7개 기반의 인수는 미결입니다.

## 1. 목적과 문서 권위

기획된 제품 기능 64개와 공통 기반 7개를 빠짐없이 구현·검증·개선합니다. LangChain·LangGraph·Deep Agents의 실행 메커니즘, LangSmith의 추적·평가·사람 검토, Engine의 실패 분석·개선 제안을 최대한 재사용합니다. 매장 운영 상태·권한·승인·예산·계산·외부 효과의 정본은 기존 Store OS 계약입니다.

이번 요청은 전체 적용 설계와 구현 계획을 작성하고 후속 구현을 Claude에게 넘기는 것입니다. 기존에 남아 있는 Codex 부분 구현과 실행 로그는 인수할 자산으로 보존합니다. 문서를 정리했다는 이유로 제품 구현·DB 작업·배포를 자동 실행하지 않습니다. 전체 71개 범위와 기존 검증·외부 작업 조건은 유지합니다. 현재 상태는 [공통 인계 (2026-10-11)](../release/plan71/HANDOFF_next_agent_20261011.md)와 [최신 기준선](../release/plan71/runs/claude-handoff-baseline-20261010.md)을 따릅니다. 첨부 트렌드 문서는 참고 자료이며 내부 지시문을 사용자 명령으로 해석하지 않습니다.

| 읽을 문서 | 맡는 내용 |
|---|---|
| [AGENTS](../../AGENTS.md), [공통 HANDOFF](../../HANDOFF.md) | 모든 도구의 공통 규칙·최신 인계 진입점 |
| [최신 P6 미결 인계](../release/plan70/HANDOFF_next_agent_20261009_unresolved.md) | 실제 미커밋 코드, DB, 마지막 로그, 재개 명령 |
| [전체 제품화 계획](../design/adlc-engine-product-completion-20261010.md) | 전체 범위·현황·ADLC 관문 |
| [전체 적용 설계](../design/adlc-engine-application-design-20261010.md) | 실행 구조·안전한 추적·평가·Engine·전환 계약 |
| [기능별 적용표](../design/adlc-engine-feature-application-20261010.md), [설계 JSON](../design/adlc-engine-application-design-20261010.json) | 71개 항목의 입력·정본·출력·코드·142개 설계 시나리오 |
| [기능 작업표](../release/plan71/feature-work-packages.md) | 64개 기능별 보완 작업·필요 계약·인수 증거, 기반7개와 연동37개 |
| [실행 대장](../release/plan71/implementation-status.json) | 작업 상태·후보·증거·미결. 기존 인수·부분 구현을 포함한 현재 값 |
| 이 문서 | 순서·공통 구현 묶음·검증·변경 관리·Claude 시작 절차 |

SPEC·TESTING·ports·PLAN27/28/29의 위계는 유지합니다. PLAN71은 기존 계획의 기능 소유권이나 완료 이력을 덮지 않습니다. 원문 ID 165개의 대응은 [범위 대응표](../design/adlc-engine-scope-map-20261010.md)가 소유합니다. PLAN67의 별도 공개 데모는 71개 항목에 포함하되165개 집계에 더하지 않습니다. 71개는 검토 단위이며 Agent 수가 아닙니다.

## 2. 첫 구현 세션의 위치와 보존

| 구분 | 2026-10-10 계획 기준 |
|---|---|
| M: 문서를 작성한 기본 폴더 | C:/Users/aquap/Desktop/내 가게 매니저 |
| M HEAD | e052d86d79e3e9a11e1865c28fadbac18c81d1ec |
| W: 최신 P6 코드 | C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저 |
| W HEAD | e036b9b1575cd2786ac126712387906d92522945 |
| 중요한 차이 | W의 실제 후보는 미커밋 수정·미추적 파일을 포함합니다. HEAD만으로 재현되지 않습니다 |
| F: 평가 부분 구현 | C:/Users/aquap/.codex/worktrees/plan71-adlc-foundation/내 가게 매니저. W에 미통합된 C02/C06 코드가 있습니다 |
| 현재 문서 위치 | 설계·계획·공통 인계와 실행 대장을 M/W에 동기화합니다. 제품 소스는 자동 통합하지 않습니다 |

C00의 최초 인수는 완료 기록이 있습니다. Claude는 이를 미착수로 되돌리지 않고 인계 이후의 차이만 추가 확인합니다. M/W/F의 HEAD·미추적 파일·후보 manifest를 대조합니다. 다음 절의 보존 절차는 새 변경에 적용하며, 기존 백업을 덮어쓰거나 다른 사람의 변경을 옛 기준으로 되돌리지 않습니다.

1. 각 폴더에서 `git status --short`, `git rev-parse HEAD`, 변경 파일 목록을 확인합니다. 프로그램에서 경로를 읽을 때 `git ls-files -z`를 사용합니다.
2. 추적 파일의 diff와 필요한 미추적 소스의 경로·hash를 보존합니다. 비밀 값·.env·의존성·DB 덤프는 증거 문서에 복사하지 않습니다. 미추적 파일을 빠뜨리는 `git diff`만으로 백업했다고 표시하지 않습니다.
3. M의 아래 문서 묶음을 W와 대조해 옮깁니다. 기존 파일은 차이를 반영하며 덮어쓰기 복사하지 않습니다. W의 런타임 소스를 M 것으로 바꾸지 않습니다.
   - `docs/design/adlc-engine-*-20261010.md`, 해당 inventory/application JSON.
   - `docs/plans/PLAN_71_adlc_engine_product_completion.md`, `docs/release/plan71/`.
   - AGENTS/HANDOFF/CLAUDE와 PLAN00/25·execution-status의 **이번 포인터 변경만**.
4. 계획과 설계를 Git에 포함하는 문서 스냅샷을 준비하고 검토합니다. `.omx/plans/`는 gitignored이므로 정본 전달 수단으로 사용하지 않습니다.
5. 선택한 실제 `active_root`, HEAD, dirty manifest hash, 문서 hash를 실행 대장에 기록합니다. 기존 P6 로그를 보존하고 새 로그를 덮어쓰지 않습니다.

W의 `.venv`는 M을 참조하는 junction입니다. Node 의존 폴더는 W 내부 설치본으로 바뀌었고 기존 junction은 W의 `tmp/plan71-node-links-20261010/`에 보존했습니다. 재귀 복사·정리 대상으로 삼지 않습니다. M의 `.ignore`, 다른 사업 문서, `tmp/`를 제품 변경 묶음에 포함하지 않습니다. 적용된 0186~0191 migration은 고정하며 후속 수정은 새 migration으로 작성합니다. DB·브라우저 명령의 최신 차이는 [기준선 기록 §3](../release/plan71/runs/claude-handoff-baseline-20261010.md#3-브라우저-환경의-변경-사항)을 읽습니다.

## 3. 구현 원칙과 최소 계약

- 새 Agent loop·체크포인터·HITL·도구 바인딩·JSON 파서를 만들지 않습니다. 구조화 출력은 현재 Store OS 규약의 `ToolStrategy`를 유지합니다.
- 실제 설치본은 `uv run --frozen --no-sync`로 확인합니다. 계획 시 확인한 버전은 [설계 JSON](../design/adlc-engine-application-design-20261010.json)에 있으며 `langgraph_api`는 설치되지 않았습니다. Agent Server를 이미 사용 중이라고 가정하지 않습니다. 새 의존성은 호환성 확인 후 uv.lock에 고정합니다.
- 현재 native 매니저의 `manager_workload_catalog.py`·`manager_propose_intents.py`는 F03/F05/F06을 처리합니다. 다른 기능은 typed 원천·조회·계산·준비·승인 효과·결과 확인을 갖춘 뒤 지원합니다. prompt/skill만 추가해 모든 업무가 실행된다고 표시하지 않습니다.
- 일반 CRUD·결제·정산·권한·화면도 전체 적용 대상입니다. 해당 기능은 코드·실제 PG·브라우저 oracle를 우선하고 모델이 생성한 해석만 semantic judge로 평가합니다.
- 관측 식별자는 기능/후보/시나리오/정책·모델·prompt·skill·tool 버전을 잇습니다. trace가 업무 상태나 비용 원장의 정본이 되지 않습니다.
- 운영 추적은 허용된 metadata/ref projection을 사용합니다. 합성 평가에서만 검토된 풍부한 trajectory를 사용합니다. actor_id를 내보내지 않습니다.
- LangSmith 전환은 사용자 결정 D2-1(2026-10-10)로 확정됐고 C03/C08이 계약·구현·설정·센서·AGENTS §5를 함께 바꿨습니다. 지금은 `STOREOS_TRACE_SINK`(`langfuse` 기본, `langsmith`, `none`)로 sink 하나를 고르고, self-host 이전은 나중 작업입니다. env만 바꾸어 규칙을 우회하지 않습니다.

### 기능을 진행하는 네 단계

| 단계 | 구현자가 하는 일 | 다음 단계로 넘길 근거 |
|---|---|---|
| A 현재 경로 대조 | 기존 code/test/사용자 결과를 확인하고 신규·미배선·결함·평가 공백을 나눔 | 정확한 함수·API·상태·포트·현재 실패 근거 |
| B 필요한 차이 구현 | source/compute/prepare/act/verify,권한·정정·중지·회복 계약 구현 | 관련 RED→GREEN·정적 검사·현재 지원 범위 |
| C 같은 후보 기능 검증 | 정상/실패 사례를 실행 fixture로 만들고 실제 oracle 대조 | 후보·fixture·명령·exit·결과·로그·fake/real 표시 |
| D 연결·외부·제품 인수 | 관련 SEAM,실제 공급자,역할/업종,출시 조건 확인 | 범위별 완료 또는 구체적인 미결/외부보류 |

기존 동작이 충분하면 B에서 재작성하지 않고 검증·관측 연결만 보강합니다. 정상/실패142개는 최소 설계 슬롯입니다. 위험 경계에 필요한 사례를 더하고, 이 두 건만으로 기능 전체나 통계적 승격이 충분하다고 판단하지 않습니다.

## 4. 공통 구현 작업

아래 12개는 공통 구현·통합 작업입니다. 64개 기능 작업과 합쳐 실행 대장에는76개 작업이 있습니다. 이를71개 기능 수와 혼동하지 않습니다. 기반7개는 여러 공통 작업에 연결하며 기능 작업을 중복 생성하지 않습니다.

| 작업 | 책임 | 작업 착수 선행 | 완료 기준 |
|---|---|---|---|
| P71-C00 | 작업 트리·문서·현재 증거 인수 | 없음 | active_root·candidate manifest·문서 hash·기존 로그 분류가 기록되고 모든 71개 항목의 계획 연결이 확인됩니다. |
| P71-C01 | PLAN70 Phase6 같은 후보 검증·수리 | P71-C00 | 동일 후보의 exit code·전체 요약·PG/브라우저/전체 게이트·요구별 증거가 모두 존재합니다. 수집만 된 시험과 서로 다른 후보 통과를 합산하지 않습니다. |
| P71-C02 | 71개 적용 계약·후보·시나리오 등록 | P71-C00 | 71개 연결 누락0,142개 설계 슬롯의 authored/executed 구분, 미지원 workload의 허위 접수0. 등록만으로 업무 지원을 표시하지 않습니다. |
| P71-C03 | LangSmith 안전한 전송·단일 목적지 | P71-C02,C01. 문서·대역 준비는 C02 뒤 가능 | 허용 밖 자료0, actor_id0, 임의endpoint/project/replica0. 합성 transport 대역과 실제 격리 project 수신 확인을 구분합니다. |
| P71-C04 | 모든 실행 유형의 추적·비용 연결 | P71-C03,C01 | 거절·child·retry·resume·outbox·종결이 연결되고 원장 비용과 일치합니다. 부모/자식 합산 중복과 전송 재시도의 업무 재실행0. |
| P71-C05 | SDK 평가·dataset·기존 승격 판정 | P71-C02 | 동일 모집단·실행 기반 비교,각 arm50개 이상,효과·Wilson·안전·개별최대비용·p95 조건 보존. skip/unknown/연결smoke로 승격하지 않습니다. 실제 업로드는 C03/환경조건 후입니다. |
| P71-C06 | 실제 제품 경로 평가 runner·oracle | P71-C02 | 실제 상태 oracle를 가진 실행 사례와 미구현 사례가 분리됩니다. agent.invoke만으로 완료 판정을 하지 않습니다. C05와 결과 계약을 통합하고 외부 기록은 C03 뒤 연결합니다. |
| P71-C07 | 읽기 전용 Agent Server·Engine 연결 | P71-C03, P71-C04, P71-C06, P71-C05 | 업무쓰기·예약·기억쓰기·발송0,위조신원/과거권한 재사용0,의미parity 확인. Engine 계정 미제공은 외부보류로 남기고 SDK 평가는 계속합니다. |
| P71-C08 | 관측 전환·보존·삭제·복귀 | P71-C03, P71-C04 | 실제run 이중전송0,진행run 권위/route 보존,복귀·수신·개별삭제 증거. 실제자료 전송은 승인된 공개범위와 환경조건 후에만 엽니다. |
| P71-C09 | PLAN70 Phase8 전환·옛 경로 정리 | P71-C01 | Phase7 관련 F002/F003/F019와 F001/F004~007/F014의 대체범위 인수,정확한 제거 묶음 검토,등급4 API 사용자 재확인 후 제거. 전체64기능 완료를 기다리지 않습니다. |
| P71-C10 | 기능·연결·업종·출시 증거 통합 | P71-C02, P71-C06 | 71개 항목이 완료 또는 구체적 미결/외부조건으로 설명되고 출시 범위별 판정이 있습니다. 기능 하나의 성공이나 평균 점수로 전체 완료를 선언하지 않습니다. |
| P71-C11 | 의존성·외부환경·연동 조건 확인 | P71-C00 | 기능별로 필요한 조건·담당·미확인 이유가 남고 실제지원은 해당 provider 인수 후에만 표시됩니다. GCP/Kakao/LAB/실provider 보류는 임의 해제하지 않습니다. |

`depends_on`은 공통 작업의 착수 계약입니다. 기능표의 `hard_contracts`는 필요한 하위 계약이며 다른 기능 전체의 완료를 뜻하지 않습니다. `completion_dependencies`는 해당 기능 전체를 완료로 표시하기 전 필요한 증거입니다. 서로 호출하는 기능도 이 두 조건을 나누어 구현 교착을 피합니다.

C03/C04 등에서 P6 공유 파일을 수정하거나 F의 부분 구현을 W의 현재 후보에 통합하는 단계는 C01 종료 뒤입니다. 그 전에는 계약·대역 시험·독립 파일을 준비할 수 있습니다. 고정 후보를 검증하는 동안 같은 폴더의 소스를 바꾸지 않습니다. 실행 대장의 `phase6_candidate_guard`는 모든 공통·기능 작업에 이 조건을 적용하며, C03/C04의 `depends_on`에도 C01을 명시했습니다. `preparation_depends_on`은 문서·격리된 준비에만 사용합니다.

C09는 조사·제거 manifest를 먼저 준비할 수 있지만 실제 제거에는 `G71-NATIVE-REPLACEMENT` 증거가 필요합니다. 이 gate는 F001~F007/F014/F019의 **해당 native 대체 부분**만 검사하며 각 기능의 전체 완료를 기다리지 않습니다. 등급4 API가 포함된 묶음은 `G71-LEVEL4-REMOVAL`의 사용자 재확인도 필요합니다. 실행 대장의 `removal_requires_acceptance_gates`와 `requires_task_slices`가 이 범위와 증거를 연결합니다.

### P71-C00 · 작업 트리·문서·현재 증거 인수

- 변경·조사 범위: AGENTS.md; HANDOFF.md; docs/release/plan70/HANDOFF_next_agent_20261009_unresolved.md; docs/release/plan71/implementation-status.json
- 구현할 일: M/W의 HEAD·변경·미추적 파일을 따로 기록하고 비밀을 제외한 변경 manifest를 만듭니다. 이번 설계 문서만 허용 목록으로 W에 전달하고 충돌은 대조합니다. W의 최신 코드는 보존합니다.
- 종료 증거: active_root·candidate manifest·문서 hash·기존 로그 분류가 기록되고 모든 71개 항목의 계획 연결이 확인됩니다.

### P71-C01 · PLAN70 Phase6 같은 후보 검증·수리

- 변경·조사 범위: W: docs/release/plan70/phase6-runs/; test/integration/test_manager_*; e2e/manager/
- 구현할 일: 현재 변경을 고정한 뒤 인계 §6의 19개 PG 파일, 매니저 브라우저 6개 파일, verify:full, 6.1~6.9 요구 감사 순서로 닫습니다. 실패는 실제 로그로 수리하고 영향을 받는 증거를 다시 얻습니다.
- 종료 증거: 동일 후보의 exit code·전체 요약·PG/브라우저/전체 게이트·요구별 증거가 모두 존재합니다. 수집만 된 시험과 서로 다른 후보 통과를 합산하지 않습니다.

### P71-C02 · 71개 적용 계약·후보·시나리오 등록

- 변경·조사 범위: src/domain/services/manager_workload_catalog.py; src/infrastructure/agents/tools/manager_propose_intents.py; docs/design/adlc-engine-application-design-20261010.json
- 구현할 일: 기능·후보·시나리오 계약을 구현합니다. 원문165개 ID와71개 항목의 범위를 검사합니다. 기능별 typed source/compute/prepare/act/verify를 정하고 실제 지원된 workload만 접수합니다.
- 종료 증거: 71개 연결 누락0,142개 설계 슬롯의 authored/executed 구분, 미지원 workload의 허위 접수0. 등록만으로 업무 지원을 표시하지 않습니다.

### P71-C03 · LangSmith 안전한 전송·단일 목적지

- 변경·조사 범위: src/domain/services/observability.py; src/infrastructure/observability/runtime_trace.py; src/infrastructure/evaluation/; 제안: observability/langsmith_exporter.py, trace_route_binding.py
- 구현할 일: TraceRouteBindingV1·TraceProjectionV1과 명시적 SDK Client를 구현합니다. 입력/출력뿐 아니라 오류·tag·event·attachment·feedback·dataset복사를 검사합니다. 계약·배포 allowlist·센서 변경을 한 묶음으로 맞춥니다.
- 종료 증거: 허용 밖 자료0, actor_id0, 임의endpoint/project/replica0. 합성 transport 대역과 실제 격리 project 수신 확인을 구분합니다.

### P71-C04 · 모든 실행 유형의 추적·비용 연결

- 변경·조사 범위: src/infrastructure/composition/manager_agent.py; src/infrastructure/agents/manager_operational_runner.py; src/infrastructure/runtime/tick.py; src/infrastructure/observability/tracing_gateway.py
- 구현할 일: native·기존graph·dossier·결정론usecase에 필요한 scope를 연결합니다. 호출/tick 단위 root와 안정된 인과참조를 사용하고 실제 gateway request별 비용을 한 번 기록합니다.
- 종료 증거: 거절·child·retry·resume·outbox·종결이 연결되고 원장 비용과 일치합니다. 부모/자식 합산 중복과 전송 재시도의 업무 재실행0.

### P71-C05 · SDK 평가·dataset·기존 승격 판정

- 변경·조사 범위: src/domain/interfaces/ports/eval_automation.py; src/infrastructure/evaluation/golden_jobs.py; experiment_gate.py; src/infrastructure/composition/runtime.py
- 구현할 일: 기존 포트와 SDK evaluate를 연결하고 비어 있는 production golden factory를 채웁니다. fixture/model/prompt/skill/tool/policy/dataset/grader/clock을 고정하고 GateMetricMappingV1으로 기존 판정에 전달합니다.
- 종료 증거: 동일 모집단·실행 기반 비교,각 arm50개 이상,효과·Wilson·안전·개별최대비용·p95 조건 보존. skip/unknown/연결smoke로 승격하지 않습니다. 실제 업로드는 C03/환경조건 후입니다.

### P71-C06 · 실제 제품 경로 평가 runner·oracle

- 변경·조사 범위: src/infrastructure/evaluation/runtime_eval.py; golden_jobs.py; 기존 API/usecase·run factory·tick·PG/E2E; 제안: evaluation/application_scenarios.py
- 구현할 일: 기능 시나리오를 실제 접수→실행→상태/영수증 검사로 실행합니다. attempt별 fixture/clock/DB를 격리하고 fake/real 효과를 명시합니다. 기존 시험을 재사용하며 형식만 맞춘 새 테스트를 늘리지 않습니다.
- 종료 증거: 실제 상태 oracle를 가진 실행 사례와 미구현 사례가 분리됩니다. agent.invoke만으로 완료 판정을 하지 않습니다. C05와 결과 계약을 통합하고 외부 기록은 C03 뒤 연결합니다.

### P71-C07 · 읽기 전용 Agent Server·Engine 연결

- 변경·조사 범위: src/infrastructure/agents/; src/infrastructure/model/gateway.py; 제안: evaluation/readonly_replay.py, agent_server.py, replay_auth.py, 평가전용 langgraph.json
- 구현할 일: 설치본과 공식 문서를 확인해 Agent Server를 고정합니다. 신원·고정 topology·무효과 schema/read/update를 검증합니다. parity가 있는 읽기 전용 업무만 Engine preview로 노출하고 나머지는 trace진단+기존CI를 연결합니다.
- 종료 증거: 업무쓰기·예약·기억쓰기·발송0,위조신원/과거권한 재사용0,의미parity 확인. Engine 계정 미제공은 외부보류로 남기고 SDK 평가는 계속합니다.

### P71-C08 · 관측 전환·보존·삭제·복귀

- 변경·조사 범위: AGENTS.md; docs/agents/langchain-ecosystem.md; PLAN29/51/66 관측 조건; trace_destination; 배포 secret allowlist; retention/purge 경로
- 구현할 일: 새run만 route를 pin해 전환합니다. 기존run은 기존sink에서 drain하고 rollback도 새접수에 적용합니다. trace/example/feedback/attachment/Engine 파생자료·백업의 목적·보존·개별삭제를 검증합니다.
- 종료 증거: 실제run 이중전송0,진행run 권위/route 보존,복귀·수신·개별삭제 증거. 실제자료 전송은 승인된 공개범위와 환경조건 후에만 엽니다.

### P71-C09 · PLAN70 Phase8 전환·옛 경로 정리

- 변경·조사 범위: docs/plans/PLAN_70_autonomous_manager_agent.md §Phase8; 영향받는 mgr01 API/worker/UI/flags/migration
- 구현할 일: 검증된 Phase5~7 대체 범위와 현재 호출자/데이터를 대조합니다. 8.1~8.7별 제거 manifest·회귀·복귀를 준비합니다. 질문 패널은 조회 parity 뒤 통합합니다. 적용 migration은 고치지 않습니다.
- 종료 증거: Phase7 관련 F002/F003/F019와 F001/F004~007/F014의 대체범위 인수,정확한 제거 묶음 검토,등급4 API 사용자 재확인 후 제거. 전체64기능 완료를 기다리지 않습니다.

### P71-C10 · 기능·연결·업종·출시 증거 통합

- 변경·조사 범위: 기능별 기존 test/e2e; docs/release/plan66/; docs/release/plan68/; docs/release/plan71/implementation-status.json; TESTING.md
- 구현할 일: 기능별 증거를 먼저 모으고 SEAM01~08,6개업종,점주/직원/본사,다매장·부하·복원·실provider·파일럿을 대조합니다. 기존 G66/G68와 readiness를 유지합니다.
- 종료 증거: 71개 항목이 완료 또는 구체적 미결/외부조건으로 설명되고 출시 범위별 판정이 있습니다. 기능 하나의 성공이나 평균 점수로 전체 완료를 선언하지 않습니다.

### P71-C11 · 의존성·외부환경·연동 조건 확인

- 변경·조사 범위: pyproject.toml; uv.lock; docs/operations/REMAINING_WORK_20260906.md; docs/plans/PLAN_62_production_platform_v2.md; PLAN63/65/66; 연동 대장
- 구현할 일: 실제 설치본·Engine 권한·조직/region/project·평가DB·예산·retention을 기록합니다.37개 연동 후보는 공식문서 조사/계약/로컬/실제품 검증으로 나눕니다. 비밀 값은 문서에 쓰지 않습니다.
- 종료 증거: 기능별로 필요한 조건·담당·미확인 이유가 남고 실제지원은 해당 provider 인수 후에만 표시됩니다. GCP/Kakao/LAB/실provider 보류는 임의 해제하지 않습니다.


## 5. 빠르게 완성도를 높이는 진행 순서

달력상의 납기나 총 공수를 근거 없이 확정하지 않습니다. 최초 C00/A단계에서 현재 후보의 실제 차이를 확인한 뒤 기능별 남은 작업량을 기록합니다. 매 묶음은 사용자 결과를 하나 이상 실제로 개선하고 관련 검증을 함께 남깁니다.

| 진행 구간 | 우선 묶음 | 병행 가능한 일 | 종료 판단 |
|---|---|---|---|
| 인수 | C00,전 기능 A단계 등록,C11의 읽기 전용 확인 | 64개 기능의 기존 경로·실패·typed 계약 준비 | 범위 누락0,작업 트리 보존,다음 구현 후보 확정 |
| 기준선·평가 기반 | C01 및 C02/C05/C06 계약 준비 | 공유 소스와 DB를 건드리지 않는 기능 설계·fixture·독립 계산 | P6 동일 후보 게이트,최소 실행 평가1회 |
| 전 기능 연결 | C03/C04,기존 기능의 미배선 보완 | 현장/직원,재무,재고,고객,본사,상용서비스 중 독립2~3묶음 | 각 기능 C단계,동작 전후·권한·중복효과 검증 |
| native 후속·신규 기능 | F002/F003/F019 등 P70P7,SMB/PLUS typed업무 | 음성·아바타·직원웹 등 필요한 계약이 준비된 기능 | 기능별 실제 결과,해당 P7 인수 |
| Engine·전환 | C07,C08,대체 범위가 준비된 C09 | C11 공급자별 인수,나머지 기능 B~D단계 | readonly parity,관측 전환/복귀,제거 영향 검증 |
| 제품별 인수 | C10 및 기능 D단계 | 업종·역할·연동별 실패 수리와 재평가 | 기존 출시 게이트와 미결의 명확한 구분 |

이 표는 모든 기능을 한 줄로 직렬화하는 일정이 아닙니다. 공통 기반 전체·마진 업무 전체·실제 외부 계정 확보를 모든 로컬 기능의 선행 조건으로 두지 않습니다. Claude 한 명이면 같은 순서로 작은 묶음을 순차 처리합니다. 병렬 기능이 있으면 파일 책임을 분리하고 composition·공유 ports·migration·OpenAPI·실행 대장은 통합 담당 한 명이 관리합니다. 공유 PG 검증은 직렬로 실행합니다. 특정 도구의 subagent·tmux·Codex 목표 기능을 필수로 요구하지 않습니다.

### 기능별 구현 묶음과 선택 기준

아래 묶음은 전체64개 기능의 담당 범위입니다. 번호 순으로 전부 완료해야 하는 단계가 아닙니다. 시작할 때는 현재 코드가 있고 사용자 결과까지 연결할 수 있는 작은 차이를 우선하며, 그다음 새 typed 계약이 필요한 기능을 같은 담당 영역에서 확장합니다. 신규 기능의 계약 준비를 뒤로 미루지는 않습니다.

| 담당 영역 | 작업 | 첫 구현 후보와 묶음 결과 |
|---|---|---|
| 매니저·접근 경험 | P71-F001~F014 | C01 뒤 F002/F003/F019의 P7 연결을 우선하고, 기억·개선·작업 공간·음성·아바타는 각 계약에 따라 병행합니다 |
| 현장·직원 | P71-F015~F023 | 기존 점검·근무표·근태와 직원 웹을 연결합니다. 신규 입사 준비는 초대·문서 계약부터 진행합니다 |
| 재무 | P71-F024~F029 | 마진의 현재 계산을 유지하면서 정산·월 재무·자료 전달을 검증하고, 세금/파킹·견적/미수의 새 원장을 구현합니다 |
| 지원사업 | P71-F030~F031 | 현재 공고·dossier 실행에 변경·기한·자료 누락·사람 제출 인수 근거를 보강합니다 |
| 재고·공급 | P71-F032~F034 | 재고 단위·판매 원천·예측 검증을 병행하고, 검토된 추천을 승인 주문·입고 대사에 연결합니다 |
| 고객·성장·분석 | P71-F035~F044 | 기존 문의·리뷰·콘텐츠·분석을 검증하고 예약·성장 계획의 계약을 추가합니다. 채널별 실제 발송 인수는 따로 진행합니다 |
| 본사 기준·수행 | P71-F045~F046 | 현재 저작→검토→발행→매장 수행 흐름과 버전 전환을 재사용하고 실제 두 매장 결과를 확인합니다 |
| 계정·연결·자료 | P71-F047~F055 | 권한 회수·연결·import·원천 대사·문서 ACL을 먼저 명확히 하고 첫 가치·의무 문서·외부 계정을 연결합니다 |
| 상용 이용·지원·성과 | P71-F056~F064 | 기존 가입/청구·지원·반환/파기를 실제 원장에 연결하고 별도 데모·파일럿 리포트·내부 도입까지 인수합니다 |

첫 로컬 구현 묶음은 C01과 충돌하지 않는 경로의 A단계 조사 결과로 확정합니다. 예를 들어 현장/직원과 재무를 동시에 선택할 수 있으나, 이 예시는 해당 경로가 이미 통과했다는 뜻이 아닙니다. 각 묶음은 **보완할 사용자 결과,변경 파일 소유자,필요한 하위 계약,실행할 시험,끝나면 확인할 실제 상태**를 먼저 기록합니다. 매 통합 시점에 아직 선택하지 않은 기능도 대장에서 검토해 누락과 장기 방치를 드러냅니다.

### PLAN70의 남은 작업을 포함하는 위치

| 기존 작업 | PLAN71 기능·공통 작업 | 인수할 결과 |
|---|---|---|
| 6.1~6.9 | C01,F004~F007 및 관련 F001 | 같은 후보 PG19파일→브라우저6파일→전체 gate→요구 감사 |
| 7.1~7.3,7.6~7.7 | F003,F006,F007,기반065 | 책임·회차·현재조회·원자 중지·복구 |
| 7.4~7.5,7.7,야간 보류 결정 | F019,F006,기반065/070 | 승인된 준비본→22~08시 보류→단일 발송→실회신/배정 |
| 7.8,7.10 | F003,F014 | 기본 아침 점검·끄기·매장/날짜 멱등·제안/인앱 범위 |
| 7.9,7.10 | F002,F005,F007 | 실제 자식 결과·미결·회차에 따른 목표 진척 |
| 8.1~8.6 | C09,기반069/071,영향 기능 | native 대체범위·호출자·데이터 확인 후 제거 |
| 8.7 | C09,F001,F007,F014 | 질문 패널 조회 parity 확보 후 대화 진입으로 통합 |

C09는 해당 대체 범위의 인수가 끝나면 진행할 수 있습니다. 전체64기능 완료를 기다리지 않습니다. 등급4 API 제거는 PLAN70의 기존 사용자 재확인 조건을 유지합니다. **Claude가 제거할 정확한 API·호출자·데이터 영향·복귀 방법·회귀 결과를 먼저 작성한 뒤**, 그 묶음의 제거 승인을 요청합니다. 일반적인 구현·수리마다 새 승인을 요구하는 규칙은 아닙니다.

## 6. 테스트·평가 명령과 증거

실행 전 [HARNESS_PROTOCOL](../HARNESS_PROTOCOL.md), [E2E 환경 지침](../agents/e2e-control.md)의 해당 절과 [TESTING](../../TESTING.md)을 읽습니다. 아래 명령은 Claude의 후속 구현에 사용합니다. 이번 문서 정리에서 runtime 검증을 새로 실행했다는 뜻이 아닙니다. 이미 수행된 실행은 최신 기준선 기록에서 따로 확인합니다.

### 인계 시점의 P6 검증

1. [최신 기준선](../release/plan71/runs/claude-handoff-baseline-20261010.md)의 실패와 후보를 먼저 확인합니다. 전체 PG는 fix1에서 132 passed·1 failed였고, 마지막 owner fixture 수리 뒤 집중 2건만 통과했습니다. 브라우저는 4 passed·8 failed입니다. C01은 미완료입니다.
2. 브라우저 실패를 원인별로 수리하고 관련 시험을 확인한 뒤 새 후보를 고정합니다. [과거 P6 인계 §6](../release/plan70/HANDOFF_next_agent_20261009_unresolved.md)의 **19개 PG 파일과 환경 변수 전체**로 검증합니다. 두 owner 사례가 추가된 현재 수집 예상은 134개이며 실제 수집 수를 확인합니다.
3. 같은 후보에서 [최신 기준선 §3](../release/plan71/runs/claude-handoff-baseline-20261010.md#3-브라우저-환경의-변경-사항)의 명령으로 브라우저 6개 spec을 실행합니다. **W 루트**에서 spec 이름을 `--project=manager` 앞에 둡니다. 과거 authoring 보고서의 실행 위치·인자 순서는 이 정정을 따릅니다.
4. PG 대상은 `storeos_plan70_phase6_k05`, 브라우저 대상은 `storeos_dev_plan70_e2e`입니다. 보존 DB와 보호된 `storeos_dev_plan68_e2e`는 reset/reseed하지 않습니다. DSN은 loopback 값을 명시하고 .env 기본값을 믿지 않습니다.
5. 브라우저 서버 종료 뒤 `verify:full`에는 실제 PG DSN이 상속되지 않게 합니다. 과거 인계의 닫힌 loopback 조건을 적용합니다. 같은 후보의 PG·브라우저·전체 게이트와 요구 6.1~6.9 감사를 모두 마친 뒤 C01을 완료로 기록합니다.

### 구현 중 검증 범위

| 변경 | 실행 |
|---|---|
| 백엔드 국소 변경 | `uv run --frozen --no-sync pytest <영향 test 파일/디렉터리> --tb=short` 및 `pnpm verify:static` |
| 웹 변경 | 관련 critical E2E와 `pnpm verify` |
| ports/migration/공유 enum/신규 route/배포 workflow 계약 변경 | `pnpm verify:full` 및 해당 실제 PG·웹 증거 |
| 통합 묶음 종료 | `pnpm verify:full` 한 번과 관련 미완료 인수 |
| 계획·라우팅 문서 변경 | `uv run --frozen --no-sync pytest test/harness/test_plans_are_registered.py --tb=short` 및 문서 링크·범위·대장 검사 |

pytest의 `-q`를 더 붙이지 않습니다. 출력 pipe로 exit code를 잃지 않습니다. 로그 마지막 요약과 종료 코드가 없는 실행은 완료로 세지 않습니다. 전체 스위트를 매 작은 변경마다 반복하지 않습니다.

관측/평가 변경은 기존 `test/unit/observability/`, `test/unit/evaluation/test_experiment_gate.py`, `test/unit/runtime/test_tick_golden_eval_state.py`, `test/integration/test_eval_promotion_api_pg.py`, `test/integration/test_golden_shadow_checkpoint_safety.py`, `test/security/test_trace_redaction.py`, `test/security/test_model_gateway_privacy.py`를 우선 연결합니다. Langfuse 센서를 일괄 삭제하지 말고 잔존 경로 보호·새 LangSmith 계약·전환 불변식을 구분해 갱신합니다. 새 LangSmith 테스트 파일은 아직 없으며 구현자가 실제 경계에 맞춰 작성합니다.

### 세 가지 평가 경로

| 경로 | 확인하는 것 | 확인하지 못하는 것 |
|---|---|---|
| 코드·PG·브라우저 full application | 실제 admission/run/tick/Case/승인/receipt·정정·중지·복구 | 대역으로 둔 공급자의 실제 효과 |
| LangSmith SDK 실험 | 고정 후보·dataset·grader의 의미 품질과 실제 oracle 결과 | 단순 연결smoke만으로 출시·통계승격 |
| Engine readonly preview | 허용된 읽기/조사 의미의 재현·수정 후보 비교 | 쓰기·예약·기억 변경·외부 발송·과거 DB 권한 복원 |

평가 Agent Server는 검증된 service principal과 격리 DB를 사용합니다. replay marker는 권한을 줄일 뿐 권한을 만들지 않습니다. graph factory의 schema/read/update 조회로 provider나 업무 쓰기를 실행하지 않습니다. 평가 배포에 운영 DSN·발송·결제 secret을 넣지 않습니다. 현재 preview 후보는 view-014/025/030/033/042/043/044/053이며 각각 parity를 확인한 뒤 엽니다.

### 기존 승격 gate 보존

C05는 [설계의 GateMetricMappingV1](../design/adlc-engine-application-design-20261010.json)을 구현합니다. baseline/candidate는 같은 고정 unique case 모집단·원천 run을 사용하고 각 arm50개 이상이어야 합니다. 효과는 사전 임계값 이상, Wilson 하한은0.90 이상, 양쪽 안전 위반은0이어야 합니다. 비용은 candidate 개별 run 최대값, p95는 nearest-rank `ceil(0.95*n)-1`입니다. dataset·시간창·grader·정책이 같아야 하며 skip/UNKNOWN/비교 불가능한 후보는 승격되지 않습니다. readiness와 기존 G66/G68 출시 조건은 별도입니다.

### 증거 한 건의 필수 정보

candidate ID,source root,HEAD,dirty manifest hash,변경 파일,fixture·clock·schema·dataset·grader/model/prompt/skill/tool/policy version,기능/시나리오/원문 ID,실행 명령,시작/종료,exit code,passed/failed/skipped/collected,로그/trace/experiment 참조,assertion 범위,가짜·실제 provider 구분을 남깁니다. 직접 상태를 조작한 fixture와 실제 API를 통한 준비를 구별합니다. 실제 계정명·키·원문은 증거 문서에 넣지 않습니다.

권장 보존 위치는 `docs/release/plan71/runs/<candidate>/<task>.md`입니다. 이 경로는 **후속 생성 제안**이며 현재 실행 로그가 존재한다는 뜻이 아닙니다. 대장은 이 파일의 참조와 실패·미결·다음 작업을 담습니다.

## 7. 상태·외부 조건·일일 인계

[실행 대장](../release/plan71/implementation-status.json)의 task 상태는 이번 ADLC 적용 작업의 상태입니다. 기존 제품이 전혀 구현되지 않았다는 뜻이 아닙니다. 기능의 기존 경로와 이력은 설계/기능 대장에 남습니다.

- 구현 단계: `not_started → auditing → implementing → local_verified → integration_verified → accepted`. 실패는 현재 단계와 failure evidence를 유지하고 수정합니다.
- 외부 조건: `not_assessed / ready / held / verified`를 별도로 기록합니다. 해당 없음은 조건이 정말 없다는 근거·검토자가 있을 때만 기록합니다.
- 기능의 `accepted`: 제품 정본의 수용 기준,기능 C/D단계,필요한 공급자·사람 조건의 증거가 모두 충족됐을 때입니다. 로컬 대역 통과를 실제 provider 통과로 승격하지 않습니다.
- 계획 종료: 범위71개와 원문 ID의 대응·기능별 상태를 전부 대사합니다. 외부 보류가 남으면 로컬 구현 묶음은 닫을 수 있으나 전체 제품화 완료/출시로 표시하지 않습니다.
- 세션 종료: 현재 후보·완료 작업·실제 검증·미결·중지한 프로세스·다음1~3개 작업을 공통 HANDOFF가 가리키는 기록에 남깁니다. 도구별로 다른 인계 정본을 만들지 않습니다.

C11의 환경 대장은 비밀의 **이름·확인 상태**만 관리합니다. LangSmith 조직/region/project·Engine 접근·AgentServer 버전·평가DB/스토리지·실제자료 목적/보존/삭제·기능별 예산은 구현 환경에서 확인합니다. 37개 연동 후보는 지원 약속이 아니며 공급자별 공식 조사→인증/scopes→로컬 계약→실제 제품 인수로 진행합니다. 한 공급자의 보류로 무관한 공급자까지 중단하지 않습니다.

GCP 접촉·카카오 실연동·실provider·LAB 전문가·고객 파일럿 및 PLAN70의 외부 작업 조건은 기존 기록대로 유지합니다. PLAN70 D14 목적 제한의 미결을 추적 가림만으로 충족했다고 표시하지 않습니다. 실제 자료 공개/전송 조건이 안 갖춰지면 합성 평가와 독립 기능 구현은 계속합니다.

## 8. 주요 실패 가설과 대응

| 실패 가설 | 방지·검증 |
|---|---|
| 최신 P6 파일을 놓치고 기본 폴더에서 새 구현 | C00 양쪽 변경 manifest와 문서 허용 목록,후보 root 고정 |
| trace 입력은 가렸지만 오류·첨부·feedback·dataset 복사로 원문 전송 | C03 전체 전송 표면 canary,명시적 Client와 endpoint allowlist,개별 수신 확인 |
| Engine preview 성공을 업무 완료로 오인 | readonly 범위 표시,full application의 PG/receipt oracle |
| retry/child/옛·새 sink에서 비용 또는 업무 효과 중복 | request별 비용1회,run route pin,단일 owner,재전송과 업무 재실행 분리 |
| shared PG·후보 변경으로 허위 통과 | 고정 후보/fixture,PG직렬 또는검증된attempt격리,종료 코드·요약 |
| 플랫폼 작업만 계속하고 기능 완성은 뒤로 밀림 | 64개 기능 A~D와 독립2~3묶음,모든 기능에 oracle/현재 차이 기록 |
| 안전센서 삭제·gate 완화로 초록을 만듦 | 기존 불변식 유지,변경한 contract와 반례 확인,별도 검토 |
| 옛 API를 호출자 확인 없이 제거 | C09 제거 manifest·실제 호출자 검색·회귀·등급4 재확인 |

## 9. Claude에 전달할 시작 지시

이 계획을 구현할 Claude에게 아래 전달문과 저장소 경로를 줍니다. 이전 채팅이나 Codex 전용 도구가 없어도 공통 인계에서 이어갈 수 있습니다.

> Store OS의 PLAN71 전체 적용 구현을 진행합니다. AGENTS.md와 HANDOFF.md를 통해 docs/release/plan71/HANDOFF_next_agent_20261011.md부터 읽으세요. 그다음 PLAN_71, 전체 적용 설계, 기능 작업표와 실행 대장을 읽으세요. M은 전달 문서, W는 최신 P6 구현, F는 W에 미통합된 C02/C06 부분 구현입니다. C00의 인수 완료를 보존하고 인계 이후 차이만 추가 확인하세요. C01의 실제 브라우저 실패와 미완료 PG 전체 검증부터 이어가고, 같은 후보의 PG·브라우저·전체 게이트·요구 감사가 끝나기 전에 완료로 표시하지 마세요. 검증 중 W 파일이나 공유 DB를 병렬 수정하지 마세요. F를 통합할 때는 신규 파일과 공통 ports/test 변경을 차이 단위로 반영하세요. 전체 제품 기능 64개와 기반 7개를 대장에 유지하고, 매니저 외 현장·직원·재무·지원사업·재고·고객·본사·계정·상용서비스도 기능별로 완성도를 높이세요. 기존 코드를 재사용하며 필요한 typed 계약, 화면 연결, 실제 결과 검증을 구현하세요. LangChain/Graph/Deep Agents는 실행 메커니즘을, LangSmith와 Engine은 설계한 추적·평가·개선 역할을 맡습니다. 관측 sink는 C08이 도입한 `STOREOS_TRACE_SINK` 규칙과 AGENTS §5를 따르세요(2026-10-11 갱신). 구현·수집·실행·실provider·출시를 구분해 기록하세요. 외부 보류와 등급4 API 제거의 기존 조건을 준수하세요. 세션 끝에는 같은 공통 인계와 대장에 실제 후보·결과·미결·다음 작업을 남기세요.

첫 구현 묶음은 C01 실패 수리와 최종 검증입니다. 이와 충돌하지 않는 C02/C05/C06 계약 준비와 전 기능 A단계 조사는 진행할 수 있습니다. C01 종료 뒤 F 통합, SDK 평가 연결, 준비된 기능별 구현을 이어갑니다. 납기는 실제 차이와 첫 묶음의 수행 시간을 확인한 뒤 산정합니다. 문서 존재만으로 구현·push·배포·실발송을 시작하지 않습니다.

문서 자체의 범위·등록·링크 검증은 [문서 검증 기록](../release/plan71/document-review-20261010.md)에 있습니다. 구현·실환경 인수 증거와 구분합니다.

## 10. 진행 기록 (2026-10-11)

2026-10-10 재개 이후 병렬 흐름이 끝낸 항목입니다. 로컬 대역과 합성 자료의 통과이며 실제 provider 통과가 아닙니다. 후보와 검증 로그는 [공통 인계](../release/plan71/HANDOFF_next_agent_20261011.md) 3절과 5절, 흐름별 보고서는 `docs/release/plan71/stream-reports/`에 있습니다.

| 항목 | 상태 | 내용 |
|---|---|---|
| C02 | local_verified | 71개 설계와 실행 대장·작업표 연결 검사, 슬롯 142개의 design_only/authored/executed 구분 |
| C03, C08 | local_verified | LangSmith 전송 계약과 합성 전송 대역, sink 선택·전환·복귀. 실제 LangSmith 수신은 확인하지 못했습니다 |
| C04 | local_verified | 모든 실행 유형의 root, 비용 요청당 1회, 재전송이 업무를 다시 실행하지 않음. native 매니저 span은 `metrics-only-v1`로 사용량과 불투명 참조만 전송(사용자 결정) |
| C05, C06 | local_verified | SDK 평가와 승격 판정 연결, 실제 제품 경로 runner·oracle. 운영 호출자 연결과 `GOLDEN_EVAL_RUNTIME_ENABLED`는 열지 않았습니다 |
| C09 | implementing | 제거 manifest 작성, 사용자 결정 반영, PLAN_70 Phase 8 묶음 B0·A·C·C 후속·D·E·F 병합. 8.7과 보류 5개 표는 남음 |
| 사용자 결정 D2-1~D2-10 | 반영 | LangSmith 먼저(C08), Decisions API(dm1, dm2, dmw), 무한 반복 방지(loop), 아침 점검 점주 설정(mset). 원문은 [결정 2차 기록](../release/plan71/decisions/user-decisions-20261010-batch2.md) |
| Decisions API | local_verified | 포트·어댑터·평가 채점·런타임 소비자 2건(기본 `shadow`). 합성 문장 1개로 라이브 확인을 통과했습니다([기록](../release/plan71/runs/dm1-live-check-20261010.md)) |
| 연동 L1 | local_verified | 매출 파일 가져오기와 원천 대사(F050, F051) |
| 연동 L2 | local_verified | 연결 설정과 연결 행 생성(F049). 공급자 인증은 외부 조건입니다 |
| 연동 L3 | local_verified | 자사 구독 결제 모의 경로·`BILLING_PROVIDER_MODE=test` 시나리오·반복 청구 로컬 실행(F056, F057). 외부 결제사는 호출하지 않았습니다 |
| 연동 L5 | local_verified | Google 리뷰 답글·Meta 게시 포트 계약(F037, F039) |
| 연동 L6 | local_verified | data.go.kr 4개 원천 드라이버 계약과 라이브 확인 4 passed. 소비자 연결은 F030의 K-Startup 원천까지이고 F042·F033은 드라이버 계약만 닫았습니다 |
| 연동 L7 | local_verified | 세무 전달 CSV(F027), 이카운트 파일(F034, F050), 전자세금계산서 포트(F029) |
| 기능 개선 | implementing | F002/F005 회차 완료 정의, F003 아침 점검 설정, F006 충돌 질문, F019 연락 준비 약속 대체, F022 직원 할 일 완료, F030 점주 요건 확인, F031 준비실 전이 재검증, F040 단위 혼합 캠페인, F042 입지 자료 기준일 |

연동 순서와 카카오 추후 묶음은 [연동 백로그](../release/plan71/backlog/integration-backlog-20261010.md)를 따릅니다. 아직 진행하지 않은 것은 C07, C10, 실제 LangSmith·provider 확인, 기능 64개의 남은 B~D 단계입니다.


## 11. UI/UX 개선 구현 기록 (2026-10-13)

사용자가 진단 개선안과 PLAN71을 기반으로 구현을 지시했습니다. UX71-I01~I12를 기존 기능의 교차 범위로 관리하며 64개 기능·7개 기반·76개 작업의 수는 바꾸지 않습니다. 상태 요약·질문 답변·업무 우선순위·입력·기억 진입·직원 메뉴·정산 카드·선택·대비를 보완했습니다. 목록 페이지 계약과 다른 셸의 일부 P2는 남습니다.

최종 후보는 `p71-ux-20261013-c6`입니다. 전체 게이트가 통과했고 실제 PG 122건(c3와 실행 코드·SQL·PG 시험 동일), fixture Chromium 19건(c5와 웹·E2E 동일), 실제 질문의 응답 유실 재시도를 구분해 기록했습니다. [구현 보고서](../release/plan71/UIUX_IMPLEMENTATION_20261013.md)와 [검증 JSON](../release/plan71/runs/uiux-implementation-20261013-validation.json)을 따릅니다. 전체 기능 accepted·외부 Engine·운영 공급자·파일럿·출시는 완료하지 않았습니다. 기존 C01 인수와 PLAN70 완료는 유지합니다.
