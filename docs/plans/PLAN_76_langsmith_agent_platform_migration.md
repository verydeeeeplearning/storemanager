# Implementation Plan: Agent 실행을 LangSmith Cloud 배포로 전환

**Status**: Accepted - 실제 Cloud DB 부분 검증·계정/IAM 수정 전체 게이트 통과(2026-11-05), 운영 활성화/Cloud 인수 잔여
**Started**: 2026-11-01
**Last Updated**: 2026-11-04

**CRITICAL INSTRUCTIONS**: 각 Phase를 마칠 때마다 다음을 수행합니다.
1. 완료한 작업의 체크박스를 표시합니다.
2. 품질 게이트 명령을 실행합니다.
3. 품질 게이트 항목이 모두 통과했는지 확인합니다.
4. "Last Updated" 날짜를 갱신합니다.
5. Notes 절에 배운 점을 기록합니다.
6. 그 뒤에만 다음 Phase로 넘어갑니다.

품질 게이트를 건너뛰거나, 실패한 검사를 둔 채 다음 Phase로 넘어가지 않습니다. 돌리지 않은 숫자를 기록하지 않습니다.

## Overview

### Feature Description

Store OS의 모든 LLM Agent(manager, patrol, concierge, dossier, replay)를 LangSmith Cloud 배포(Agent Server) 하나의 여러 graph로 옮깁니다. 그 위에서 LangSmith Engine을 이용한 자기 개선 루프 A를 실제로 실행합니다. checkpoint는 Cloud 배포의 내장 DB(시드니)에 두고, 업무 원장은 Store OS가 서울의 업무 DB에 소유합니다. 권한·예산·인가·감사·RLS 경계는 지금처럼 Store OS 포트가 소유합니다.

전체 설계와 결정 근거는 [전체 설계 v1](<C:/Users/aquap/Desktop/내 가게 매니저/docs/research/managed-deep-agents-self-evolving-20261031/ARCHITECTURE_v1.md>)입니다. 이 계획서는 그 설계의 §14 전환 단계(P0~P9)를 실행 단위로 옮긴 것입니다. 설계 문서와 계획서가 다르면 사용자 결정 기록(설계 §16.1~§16.5)을 먼저 따르고, 다른 쪽을 고칩니다.

### 확정된 결정(2026-10-31~11-03)

| 번호 | 결정 |
|---|---|
| 범위 | 운영 매니저만이 아니라 LLM Agent 전체를 전환합니다. work engine과 업무 흐름 실행기(PLAN_72)는 LLM Agent가 아니므로 Store OS에 남깁니다. |
| H1 | LangSmith Cloud 배포(GCP APAC, `australia-southeast1` 시드니). 처음에는 사용자 정의 checkpointer(서울 업무 DB)와 함께 정했으나, checkpoint 위치는 H7로 바꿨습니다. |
| H2 | 도구의 실제 처리는 Store OS 도구 API(HTTP)가 서울에서 합니다. |
| H3 | LangSmith Plus로 시작합니다. 가입·좌석·결제는 사용자가 직접 합니다. |
| H5 | trace는 내용을 보내되 한국 개인정보 가림을 적용합니다. 가림 반례를 통과하기 전에는 합성·시연 자료만 Cloud 배포에 넣습니다. |
| H6 | 시드니 저장(trace, thread·run 기록, run 입력, H7 이후 checkpoint 상태)은 D62-11의 적용 범위로 기록합니다. checkpoint 내용은 가릴 수 없으므로 저장 암호화를 적용하며, 방식은 P2에서 정합니다. |
| H7 | checkpoint는 LangSmith Cloud 배포의 내장 DB에 둡니다. tenant 격리는 DB RLS 대신 Agent Server 인증 처리기와 반례 시험으로 강제하고, 보존 기한은 checkpointer TTL로 처리합니다. staging과 production은 Dedicated 배포로 만듭니다. |
| H8 | 장기 기억·파일 store는 서울 Store OS API(HTTP)를 경유합니다. 사용자가 2026-11-03에 권장안을 선택했습니다. Agent Server에 업무 DB 자격 증명을 두지 않으며, 보호 기억은 전용 API 규칙을 유지합니다. |
| H9 | 웹(Next.js·BFF)은 Vercel Pro에 배포하고 함수 리전을 서울(`icn1`)로 고정합니다. api, worker, 업무 DB는 현재 계획(PLAN_62)대로 GCP 서울에 둡니다. 상세는 설계 §16.4입니다. |
| P0 시험 DB | **H7로 대체했습니다.** 처음에는 GCP 시험 프로젝트로 정했으나, P0는 GCP 자원 없이 진행하며 D62-12를 부분 해제하지 않습니다. |
| 루프 A | 자동화 수준 2입니다. 허용 범위(지시문, skill, 도구 설명, 하위 Agent 지시문)의 변경은 게이트를 통과하면 자동으로 후보 릴리스가 되고, 운영 적용 직전에 사람이 확인합니다. 실제 모델 실험은 건별로 추정 비용을 승인받습니다. |

남은 결정은 H4(GitHub 동기화, P8 전)와 첫 대상 업무(적용 검토 §12의 W1~W6, 첫 Engine 실험 전)입니다. H8은 서울 Store OS API 경유로 확정했습니다(설계 §16.5).

### Success Criteria

- [ ] P0에서 H1의 전제(APAC 배포 가능)와 H7의 확인 항목(인증 처리기의 tenant 격리, checkpoint 보존 기한, 저장 암호화)이 실제 시험 배포로 확인됩니다. APAC 배포가 불가능하면 H1을, 내장 DB에서 tenant 격리나 보존 기한을 지킬 수 없으면 H7을 다시 논의합니다. 어느 경우에도 다른 구성으로 자동 전환하지 않습니다.
- [ ] 모든 LLM Agent가 Agent Server graph로 실행되고, 같은 입력에서 도구 목록·지시문·middleware 순서가 현재 `assemble_deep_agent` 조립과 같습니다.
- [ ] checkpoint는 Cloud 배포의 내장 DB에 저장되고, 다른 tenant의 thread 접근 거절 반례와 보존 기한 삭제 시험이 통과합니다. 새 실행 환경에서는 D34-8의 DB RLS를 인증 처리기 방식으로 대체합니다.
- [ ] 도구 호출의 원장 결과가 같은 시나리오에서 현재 같은 프로세스 방식과 같습니다.
- [ ] 배포 환경에서 run 1건의 trace·DB·화면을 대조하고, revision 복귀를 1회 실행합니다.
- [ ] Engine 루프에서 합성 문제 1건의 발견, PR, 검증, 승격 판정, 적용, 복귀를 대조합니다.
- [ ] `/tick`의 Agent 실행 경로와 대체된 코드는 제거 목록을 승인받은 뒤에만 제거합니다.

## Architecture Decisions (Clean Architecture)

### Layer Mapping for This Feature

| Layer | Components | Responsibility |
|---|---|---|
| Domain | 기존 run 권한 동결(`RuntimeIdentity`·`PolicySnapshot`), 위임, 예산, 승인 규칙 | 변경하지 않는 것이 목표입니다. 실행 위치가 바뀌어도 업무 규칙은 같아야 합니다. |
| Application | run 접수, 예약 발송, 도구 실행, 모델 호출, 승인 재개의 use case와 포트 | 기존 포트를 재사용합니다. 새 포트가 필요하면 `src/domain/interfaces/ports/`의 기존 표면에서 이름을 확정합니다(P1 상세화). |
| Infrastructure | Agent Server 인증 처리기(tenant 격리), checkpointer TTL·저장 암호화 설정, 장기 store 어댑터(H8), 도구 API HTTP 어댑터, 모델 게이트웨이 서비스 클라이언트, LangSmith 배포 설정(`langgraph.json`) | 실행 위치 변경을 어댑터 교체로 흡수합니다. |
| Presentation/API | 도구 API 내부 경로, run 접수 경로, 승인 재개 경로 | 실행 권한 표로 인증합니다. 업무 판단을 넣지 않고 use case를 호출합니다. |

### Key Decisions

| Decision | Rationale | Trade-offs |
|---|---|---|
| MDA 제품이 아니라 custom LangSmith Deployment를 씁니다. | MDA 런타임은 사용자 정의 인증 처리기와 라우트를 받지 않습니다. tenant 격리와 실행 권한 표 검사에 인증 처리기가 필요합니다. | MDA의 프로젝트 구조와 관리 기능을 그대로 쓰지 못합니다. 같은 Deep Agents 하네스는 씁니다. |
| checkpoint는 Cloud 배포의 내장 DB에 둡니다(H7). | alpha 사용자 정의 checkpointer와 외부 DB 접속 전제를 없애고, 단계마다 생기던 국가 간 왕복을 없앱니다. 업무 원장은 도구 API를 거쳐 서울에 남습니다. | DB RLS가 없으므로 tenant 격리는 인증 처리기 코드와 그 반례 시험에만 의존합니다. checkpoint 상태 전체가 시드니에 저장되므로 저장 암호화를 적용합니다. 운영에는 Dedicated 배포가 필요합니다. |
| 도구 처리는 HTTP 도구 API로 옮깁니다. | SQL마다 시드니와 서울 사이 왕복이 생기는 것과 업무 DB 자격 증명이 시드니에 넓게 놓이는 것을 피합니다. | 도구 API를 새로 만들고 계약 시험을 유지해야 합니다. |
| 모델 호출은 서울의 Store OS 게이트웨이 서비스를 거칩니다. | 예산 원장, 한국 개인정보 가림, 공급자 키를 서울에 둡니다. LangSmith LLM Gateway는 한국 식별자 규칙이 없습니다. | 모델 호출마다 왕복 1회가 추가됩니다(측정 필요). |
| `experiment_gate`가 승격 판정의 정본입니다. | Engine의 수정 검증은 private beta이고 Cloud 배포 전용입니다. Store OS 판정 기준(비교 대상별 50개 이상, Wilson 하한 0.90, 안전 위반 0)을 유지합니다. | Engine 결과를 입력으로 연결하는 작업이 필요합니다. |

## Dependencies

### Required Before Starting

- [x] 사용자: LangSmith APAC 조직을 `https://apac.smith.langchain.com`에서 만들고 Plus를 결제합니다. 2026-11-03 사용자 제공 APAC 조직 화면과 Plus 결제 완료 답변을 확인했습니다. 실제 배포 선택지·무료 슬롯은 별도 확인합니다.
- [x] 사용자: API 키를 Windows User 환경 변수로 설정했습니다. 실제 값은 파일·문서에 쓰지 않았습니다.
- [ ] 사용자: Engine 수정 검증(private beta) 대기 명단을 신청합니다. P0를 막지는 않지만 P8의 선행 조건입니다.
- [x] 사용자: 무료 조건부 P0 시험 배포 진행을 승인했습니다. GCP 자원을 만들지 않았습니다(H7).
- [ ] 사용자: Dedicated 전용 DB의 백업 보관 기간과 복구 절차를 LangChain에 문의합니다. P0를 막지는 않지만 P6의 선행 조건입니다. 질문 목록은 0-A.5에서 정리합니다.
- [x] 로컬: P0는 별도 CLI 0.4.40의 원격 빌드로 배포했습니다. P1의 로컬 독립 환경은 잠금 파일의 CLI 0.4.33을 사용합니다.

### External Dependencies

- `langgraph-cli` 0.4.33(설치본, `deploy`·`deploy delete`·`deploy logs`·`deploy revisions`가 Beta로 있음)
- `langgraph-api` 0.13.3(설치본). MCP endpoint 등은 0.18 이상이 필요하므로 P0에서 별도 환경으로 호환성을 확인합니다.
- `langgraph` 1.2.11, `langgraph-checkpoint` 4.1.1, `langgraph-checkpoint-postgres` 3.1.0, `langsmith` 0.10.18, `deepagents` 0.7.5(설치본, `uv.lock` 기준)
- `langgraph-checkpoint-conformance`는 H7 이후 필요 없습니다. 사용자 정의 checkpointer를 만들지 않기 때문입니다.

## Test Strategy

**TDD Principle**: 시험을 먼저 쓰고, 그 시험을 통과하도록 구현합니다.

| Test Type | Coverage Target | Purpose |
|---|---|---|
| Unit Tests | 업무 규칙 90% 이상, 어댑터 80% 이상 | 실행 권한 표, 인증 처리기의 tenant 격리, 측정 요약 |
| Integration Tests | 핵심 경로 | 로컬 Agent Server에 대한 다른 tenant 접근 거절 반례와 TTL 삭제 확인, 도구 API와 원장 대조 |
| E2E·배포 확인 | 핵심 사용자 흐름 | 배포 환경 run 1건의 trace·DB·화면 대조, revision 복귀 |

시험 마커와 등록 위치는 각 Phase 시작 시 `TESTING.md`와 `docs/HARNESS_PROTOCOL.md`를 읽고 정합니다. Phase마다 전체 스위트를 돌리지 않고, 바뀐 파일과 영향받는 디렉터리만 돌립니다. 전체 스위트는 계약 변경 시점과 묶음 종료 시점에 1번씩 돌립니다.

## Implementation Phases

### P0: 계정·제약 확인과 시험 배포

**Goal**: H1의 전제(APAC 배포 가능), H7의 확인 항목, 설계 §15의 확인 항목을 계정과 실제 시험 배포로 확인하고, 결과를 증거 기록으로 남깁니다.
**Status**: 기본 검증 확인 · P2 보존 경계 잔여

2026-11-03 사용자 지시로 P0를 진행해 실제 APAC 무료 Small의 실행·격리·저장·trace·TTL 삭제를 확인했습니다. 후속 P1 구현 지시에 따라 무료 시험 배포를 유지하며 P1을 진행했습니다. 기한 직후 접근 차단과 운영 보존 인수는 P2에 남습니다. [Cloud 기록](../release/plan76/p0/CLOUD_verification_20261103.md)과 [P1 계획](../release/plan76/p1/PLAN_p1_20261103.md)을 따릅니다.

P0는 `src/`를 바꾸지 않습니다. 시험 코드는 `deploy/langsmith/p0_probe/`에 따로 두고 `src/`를 import하지 않습니다. 따라서 `executable_digest`(대상: `src/` 전체)와 실행 중인 검사의 고정 입력에 영향을 주지 않습니다. Cloud 배포에는 합성 자료만 넣고, GCP 자원은 만들지 않습니다.

#### 0-A 계정과 콘솔 확인

- [x] 0-A.1 사용자가 APAC 조직과 Plus를 준비했는지 확인합니다(사용자 제공 화면·2026-11-03 답변, 실제 무료 슬롯은 미확인).
- [x] 0-A.2 APAC 인증 API에서 실제 무료 Small 생성·DEPLOYED·실행을 확인했습니다. 사용자가 브라우저 조작을 중지해 화면 대신 API로 확인했고 물리 zone 조회는 403이었습니다.
- [x] 0-A.3 공개 API의 유형·크기와 실제 무료 Small, 공식 background 기본값 86,400초·연결 1시간, 현재 custom-auth에서 workspace 키만 보내면 401인 것을 확인했습니다. 실제 장기 실행 상한과 Dedicated 생성은 시험하지 않았으며 trace 조회 권한은 별도로 기록했습니다.
- [x] 0-A.4 내장 DB 관련 설정을 공식 문서에서 다시 확인합니다. `auth.path`, 전역·thread별 TTL의 분 단위와 전략별 동작, AES 키 길이·`pycryptodome` 의존성, 사용자 정의 암호화를 확인했습니다. [문서 대조](../release/plan76/p0/official-checks-and-cost.md)이며 실제 Cloud 검증은 0-D에 남깁니다.
- [x] 0-A.5 Dedicated 백업·복구의 구체적인 공개 답변을 찾지 못해 [지원 문의 목록](../release/plan76/p0/official-checks-and-cost.md)을 정리했습니다. 실제 문의는 발송하지 않았습니다.

#### 0-B 비용 추정(GCP 자원 없음)

- [x] 0-B.1 무료 조건부 생성·검증 제안 뒤 사용자가 계속 진행을 지시했습니다. API에서 Plus·무료 한도 1개/사용 0개·trace 여력을 확인한 뒤 `dev_free_zero` 1개를 만들었습니다. 유료 전환은 하지 않았고 실제 모델 호출은 0회입니다. 최종 trace 청구 집계는 아직 비어 있어 확정 청구와 구분합니다.
- [x] 0-B.2 staging·production Dedicated Small 각각 730시간 기준 최소 월 389.455달러, 2개는 778.910달러로 추정했습니다. 구독·trace·모델·autoscaling·세금은 별도입니다. [비용 근거](../release/plan76/p0/official-checks-and-cost.md)를 기록했고 배포는 만들지 않았습니다.

#### 0-C 시험 graph와 인증 처리기

**RED: 시험을 먼저 씁니다**

- [x] 시험 0-C.1 인증 처리기: 요청에 tenant 표지가 없거나 모르는 값이면 거절합니다. thread를 만들 때 metadata에 요청자의 tenant 값을 기록하고, 읽기·run 생성·상태 조회·검색·삭제는 같은 tenant의 thread로 제한합니다. P0의 시험 토큰(tenant A·B)은 실행할 때 환경 변수로 받고 저장소에 쓰지 않습니다.
  - File(s): `deploy/langsmith/p0_probe/tests/test_auth.py`
  - Expected: 구현 전이므로 실패합니다.
- [x] 시험 0-C.2 probe graph: 입력에 합성 자료 표지(`synthetic: true`)가 없으면 실행을 거절합니다. 표지가 있으면 측정 기록(단계별 소요 시간 목록, 단계 수, 시작·종료 시각, 배포 revision)을 반환합니다. 로컬의 revision은 주입되지 않아 null로 기록하며 실제 Cloud revision 확인은 남깁니다.
  - File(s): `deploy/langsmith/p0_probe/tests/test_probe_graph.py`
  - Expected: 실패합니다.
- [x] 시험 0-C.3 측정 요약: 표본 목록에서 중앙값과 95백분위를 계산합니다. 표본이 정한 개수(20개)보다 적으면 요약을 거절합니다. 한 번 잰 시간은 측정으로 쓰지 않기 위해서입니다.
  - File(s): `deploy/langsmith/p0_probe/tests/test_summarize.py`
  - Expected: 실패합니다.

**GREEN: 시험을 통과하도록 구현합니다**

- [x] 작업 0-C.4 `deploy/langsmith/p0_probe/langgraph.json`: graph `probe` 1개, 인증 처리기 경로, 시험용으로 짧게 정한 checkpointer TTL을 둡니다.
- [x] 작업 0-C.5 `auth.py`: `langgraph_sdk.Auth`로 인증 처리기를 만듭니다. 토큰에서 tenant를 확인하고, thread 생성 시 metadata에 tenant를 기록하며, 다른 요청은 같은 tenant로 제한하는 필터를 돌려줍니다.
- [x] 작업 0-C.6 `probe_graph.py`: 노드 3개로 구성합니다. 첫 노드는 합성 표지를 검사합니다. 두 번째 노드는 단계를 반복해 checkpoint를 여러 번 저장하게 하고 단계별 소요 시간을 기록합니다. 마지막 노드는 측정 기록을 반환합니다.
- [x] 작업 0-C.7 `summarize.py`: 측정 기록을 모아 중앙값, 95백분위, 첫 실행(cold start)을 분리한 표를 만듭니다.

**REFACTOR**

- [x] 작업 0-C.8 중복을 정리하고 이름을 다듬었습니다. 최신 로컬 104개·Cloud 6개가 각각 통과했습니다. 6개 모듈의 로컬 검사와 실제 Cloud 읽기 검사 합산 커버리지는 88.3%입니다. 첫 core 4개 모듈의 93.4%와 구분합니다.

#### 0-D 시험 배포와 측정

- [x] 0-D.1 동일한 소스·설정을 임시 폴더에 복사한 실제 로컬 Agent Server에서 다른 tenant의 읽기·이력·run 목록·실행·수정·검색·삭제 거절과 소유 tenant의 정상 동작을 확인했습니다. 같은 thread·새 thread 각 21회는 로컬 측정이며, TTL 삭제·시드니 지연·Cloud trace로 세지 않습니다.
- [x] 0-D.2 별도 CLI 0.4.40의 remote build와 공개 API 무료 유형 `dev_free_zero`로 배포 `30397c7a-433a-4300-be7a-6627f2859672`를 만들었습니다. 시험 토큰·AES 키만 환경 변수·배포 secret으로 전달했고 사용자 키는 소스·업로드·배포 secret에 넣지 않았습니다.
- [x] 0-D.3 같은 thread·새 thread 각 21회에서 첫 실행을 분리하고 후속 표본 각 20개를 기록했습니다. 서버 superstep과 클라이언트 왕복을 구분하며 새 컨테이너 cold start로 확정하지 않습니다.
- [x] 0-D.4 실제 Cloud 격리·정상 동작·거절·복구 검사 6개와 추가 B→A 대칭 격리를 확인했습니다.
- [x] 0-D.5 1분·3분 thread의 실제 삭제를 확인했습니다. 3분의 명목 기한 뒤 200이 남은 구간도 기록했습니다. 엄격한 기한 접근 차단은 P2 미결이며 TTL을 즉시 삭제·조회 차단으로 해석하지 않습니다.
- [x] 0-D.6 AES key·의존성이 있는 실제 배포에서 run·checkpoint 상태 조회를 확인했습니다. DB ciphertext 직접 열람·tenant별 키 시험은 하지 않았으며 P2에 구분해 넘깁니다.
- [x] 0-D.7 Cloud run의 합성 입력·checkpoint·반환 결과와 trace의 입력·출력을 확인했습니다. 실제 사람·매장 자료를 쓰지 않았습니다.
- [x] 0-D.8 정상 root trace 44개·span 560개와 예상 실패 1개를 직접 읽었습니다. 입력·단계·parent·revision·출력과 실제 상태를 대조했고 `actor_id`가 없음을 확인했습니다. trace 보존과 thread TTL은 별도입니다.

#### 0-E 설치본 업그레이드 확인

- [x] 0-E.1 별도 `UV_PROJECT_ENVIRONMENT`와 Python 3.13.12로 시험했습니다. 공유 환경과 `uv.lock`은 바꾸지 않았습니다.
- [x] 0-E.2 별도 환경에서 API 0.19.0.dev3 후보의 기존 replay 단위 20개·P0 80개·의존성 검사를 확인했습니다. 0.18 계열만 허용한 설치는 해당 배포가 없어 실패했습니다. PG 연동·운영 채택·잠금 파일 변경은 하지 않았고 [기록](../release/plan76/p0/README.md)에 구분했습니다.

#### 0-F 기록과 판단

- [x] 0-F.1 `docs/release/plan76/p0/README.md`와 연결한 evidence·공식 문서 대조에 명령, 날짜, 로컬 측정, 실제 유료 호출 0, 미확인 항목과 이유를 기록했습니다.
- [x] 0-F.2 설계 문서 §15에 2026-11-03 P0 판정을 추가했습니다. 로컬 확인, 실제 Cloud 보류와 P6·P8 후속 범위를 항목별로 구분했습니다.
- [x] 0-F.3 P0 확인 범위와 P2의 엄격한 기한 차단 잔여를 명시한 P1 계획 뒤 사용자가 구현 진행을 지시했습니다.
- [x] 0-F.4 무료 합성 P0 배포를 유지하며 후속 구현을 진행합니다. 새 배포 생성·갱신·삭제는 하지 않았습니다.

#### Quality Gate

- [x] TDD: 0-C의 시험을 구현보다 먼저 작성했고 처음에 실패했습니다.
- [x] `ruff check`와 `ruff format --check`가 `deploy/langsmith/p0_probe/`에서 통과했습니다.
- [x] 최신 로컬 104개·Cloud 6개 검사와 6개 P0 모듈의 branch 포함 커버리지 88.3%가 통과했습니다. 커버리지는 로컬 검사와 실제 Cloud 읽기 실행 합산이며 첫 4개 core 모듈의 93.4%와 분모가 다릅니다.
- [x] `langgraph validate`가 시험 설정에서 통과했습니다.
- [x] 다른 tenant 접근 거절 반례가 로컬과 실제 Cloud에서 모두 통과했습니다.
- [x] P0 Python 파일의 AST에서 `src/`·`test/` import가 없고, 이번 증거 파일에서 실제 키·시험 Bearer 토큰 패턴이 없음을 확인했습니다. 저장소 전체의 기존 비밀 이력을 정리한 것은 아닙니다.
- [x] Cloud 배포에는 합성 시험 소스 4개와 시험 secret 2개만 전달했습니다. 실제 매장·사람 자료는 없습니다.
- [x] 각 방식의 첫 실행 뒤 후속 표본 20개를 측정했습니다. 로컬·Cloud·서버 단계·클라이언트 시간을 구분했습니다.

### P1~P9: 단계 개요

아래 단계는 P0 결과를 반영해 각 단계 시작 전에 RED·GREEN·REFACTOR 수준으로 상세화하고 승인받습니다. 기존 `/tick` 실행 경로는 P9까지 유지하므로, 각 단계는 기존 경로를 깨뜨리지 않고 되돌릴 수 있어야 합니다.

| 단계 | 목표 | 주요 작업 | 완료 판단 | 선행 조건 |
|---|---|---|---|---|
| P1 Agent 프로젝트 구조 | 모든 LLM Agent를 Agent Server graph로 실행할 수 있는 구조를 만듭니다. | `agents/<name>/`, 기존 지시문·skill 경로 보존, 신뢰된 factory와 기동 가드, 5개 graph 등록. 잠금 파일의 현재 버전으로 독립 검증 | 로컬 조립·실행·상태·trace 대조와 비DB 전체 게이트 확인. 실제 모델·DB·운영 배포 인수는 별도 | P0 확인과 사용자 P1 구현 지시. 버전·잠금 변경은 별도 판단 |
| P2 상태 계층 | checkpoint의 격리·보존·암호화와 장기 store를 구성합니다. | 인증 처리기의 tenant 격리, checkpointer TTL과 thread별 기한 처리, 저장 암호화 방식 결정·적용, 장기 store(H8) | 다른 tenant의 thread·store 접근 거절 반례 통과, 기한이 된 checkpoint 삭제 확인 | P1, H8 |
| P3 신원·실행 진입 | Store OS가 run을 접수하고 권한을 동결합니다. | 실행 권한 표(replay 표 확장), 인증 처리기, run 접수, 중지·재개, 승인과 `Command(resume)` 연결 | 위조·만료·재사용 표 거절, 중지 요청 뒤 새 호출 0, 승인 후 같은 지점 재개 | P2 |
| P4 도구 API·모델 게이트웨이 | 도구와 모델 호출을 서울에서 처리합니다. | 도구 API HTTP 어댑터, 게이트웨이 서비스 경로, `bind_tools` 도구 스키마 전체 전달 계약 시험 | 같은 시나리오의 원장 결과가 같은 프로세스 방식과 같고, 예산 차단 사유가 그대로 전달됩니다. | P3 |
| P5 예약·장기 실행 | `/tick`의 Agent 실행 역할을 대체합니다. | 예약 발송기, cron(UTC와 한국 시간 변환 검사), dossier 백그라운드 run | 중복 run 0, 응답 없는 run 생성의 대사, 한국 시간 경계 시험 통과 | P4 |
| P6 배포 | staging과 production에 배포합니다. | GCP 서울 업무 시스템(D62-12 해제 범위 별도 승인), Vercel 웹 배포(H9, Pro·`icn1`, 미리보기 분리), LangSmith staging·production Dedicated 배포(비용 승인), CI | 배포 환경 run 1건의 trace·DB·화면 대조, revision 복귀 1회 | P5, D62-12 해제 범위·프로젝트·도메인 결정, Dedicated 백업·복구 확인, PLAN_62의 web 구성 수정(H9), Vercel Pro 가입(사용자) |
| P7 관측·신호 | trace 가림과 평가 신호를 연결합니다. | 한국 개인정보 가림, metadata(`revision_id` 포함), 온라인 평가기, self-report 자체 도구, 채점 feedback | 가림 반례(한국 식별자) 통과, 수신 trace 내용 검토 | P6 |
| P8 Engine 루프 | 루프 A를 실제로 실행합니다. | GitHub 연결, 변경 범위 검사기, preview 검증, `experiment_gate` 연결, 후보 릴리스 | 합성 문제 1건의 발견, PR, 검증, 승격 판정, 적용, 복귀를 대조합니다. | P7, H4, 첫 대상 업무, Engine 대기 명단 승인 |
| P9 전환 정리 | 대체된 코드를 제거합니다. | `/tick` Agent 경로, `AgentGraphDriver`, Agent run lease·heartbeat, dossier Job, `PostgresCheckpointSweeper`와 Agent 경로의 checkpoint RLS 제거, PLAN_34 D34-8 기록 갱신 | 제거 목록·호출자·데이터 영향·복귀 방법을 작성해 승인받은 뒤 제거합니다. | P8 |

### P6 세부 작업: 배포 준비와 실제 인수 구분

사용자의 다음 작업 지시로 로컬 배포 준비를 진행합니다. 자원 생성·비용·운영 활성화는 기존 공통 인계의 승인 범위를 유지합니다.

- [x] P6-A RED: preview의 운영 API/Auth 혼용·비밀 키·E2E/모의 결제·잘못된 결제 환경·미구성 대상 반례를 먼저 작성했습니다.
- [x] P6-A GREEN: Vercel `web/`·서울 `icn1`·Git 자동 배포 OFF, 대상 pin·빌드 전 검사, Cloud Run web 배포 job 비활성화를 구현했습니다.
- [x] P6-A REFACTOR: 공식 framework public 변수·앱 public 변수·값 비노출·legacy anon 키를 확인하고 verify:web·전용 CI·PLAN_62 H9를 갱신했습니다.
- [x] P6-A 묶음 게이트: 최종 고정 소스 10,276개의 전체 verify:full exit 0을 확인하고 [준비 검증 기록](../release/plan76/p6/REPORT_p6_preparation_20261104.md)에 기록했습니다.
- [ ] P6-B: 실제 매니저/예약/dossier source·lease·결과 소유자 조립, PG/RLS/동시성·Cloud 저장과 Terraform 구 web 선언 처리를 인수합니다.
  - [x] 매니저 1차: 기존 실제 비공개 입력·현재 회원 grant·원격 lease·게시/terminal/result receipt의 scoped binding과 로컬 Native 정상/중지 경로를 연결했습니다. [검증 기록](../release/plan76/p6b-manager/REPORT_manager_postgres_20261104.md)을 따릅니다. 모델·지원금 업무 상태는 대역이며 운영 전역 조립·실제 승인·생산 capability 인수는 남습니다.
  - [x] 매니저 묶음 종료: PG/영향 회귀 77개와 Native 2개가 통과했습니다. 전체 verify:full exit 0, 소스 10,286개 전후 동일을 기록했습니다.
  - [x] 예약/dossier의 실제 parent/job/lease/result와 API·CLI 기본 factory·Native bootstrap을 연결했습니다. 실제 예약 1개와 dossier 정상·중지 2개의 Native/PG/Storage/Case API를 대조했습니다. 모델은 합성 대역이며 기본 OFF입니다. [전역 조립 검증](../release/plan76/p6b2-assembly/REPORT_assembly_20261104.md)을 따릅니다.
  - [x] P6-B2 묶음 종료: 실제 Native 3개·PG 고유 62개·관련 단위/구조 101개를 확인했습니다. 최종 전체 verify:full exit 0, 소스 10,303개·문서 727개 전후 동일입니다. [검증 기록](../release/plan76/p6b2-assembly/REPORT_assembly_20261104.md)을 따릅니다.
  - [x] P6-C 합성 실모델: 예약·dossier 정상/중지 경로의 실제 요청 6회·trace·PG·Storage·Case API를 대조했습니다. 승인 $0.20 안에서 가격 기반 최대 추정 $0.0082956입니다. 입력 fixture·모델 field 안내·DTO 기대값 실패와 같은 결과 재조회를 [기록](../release/plan76/p6c-live/REPORT_live_20261104.md)했습니다. 최종 기본 환경·Cloud·사업 목표 달성 인수와 구분합니다.
  - [x] API app DSN/dispatcher 열거 service DSN과 provider 역할을 분리하고 SDK retry 소유자를 명시적 adapter로 맞췄습니다. 영향 단위 75개·실제 PG 회귀 62개·타입 1,071개 소스가 통과했습니다.
  - [x] P6-C 묶음 종료(2026-11-05): 전체 harness 1,051 passed·2 skipped와 최종 `verify:full` exit 0, 소스 10,313개·문서 731개 전후 동일을 확인했습니다. 두 차례 규칙 실패와 수정·사용자 중지/재개는 [검증 기록](../release/plan76/p6c-live/REPORT_live_20261104.md)에 보존했습니다.
  - [ ] 실제 승인·replay 소유자·생산 capability·최종 기본 조립의 실모델·만료/철회 복구·Cloud 저장과 Terraform 잔여를 인수합니다.
- [ ] P6-C 배포 인수: [2시간 시험안·월 유지비](../release/plan76/p6c-live/PLAN_seoul_staging_20261104.md), 오프라인 검사와 staging 구성 코드를 작성했습니다. 2시간·$5의 새 서울 시험은 승인받아 생성·연결 진단을 진행했습니다. 실제 Cloud migration은 155개 뒤 중단됐고 시험 과금 자원은 제거·결제 해제했고 수정 묶음 전체 게이트가 통과했습니다. 내부 네트워크/프로젝트 영구 삭제는 미확인입니다. 전체 auth·migration/RLS·adapter·API/Dedicated·backup/복구 인수는 남습니다. 다른 환경의 GCP 제한은 유지합니다. 후속 순서는 [기존 배포 절차](../release/plan76/p6/RUNBOOK_deployment_20261104.md)와 최신 시험안을 함께 따릅니다.
  - [x] 서울 시험 구성 코드: 독립 staging root, Secret/역할 분리, migration 선행 경로, immutable image·수동 dispatcher와 mock CI를 구현했습니다. Terraform mock 16개·국소 41개·확장 회귀 731개·실제 PG 계약 3개를 확인했습니다. [후속 검증 기록](../release/plan76/p6-staging/REPORT_staging_20261105.md)을 따르며 실제 Cloud 배포 인수와 구분합니다. root 구현 flag만 true로 갱신했습니다.
  - [x] 서울 시험 구성 묶음 종료: 최종 전체 exit 0, 소스 10,328개·문서 732개 전후 동일입니다. Dockerfile·context/hash 입력까지 고정했으며 실제 Cloud/image/Agent 인수와 구분합니다.
- [ ] P6-D: 배포된 대표 업무의 trace 수신·내용·DB·화면, 긴 실행 재접속과 revision 복귀 1회를 대조합니다. 이 단계까지 P6 전체는 미완료입니다.
  - [x] 로컬 실제 image: API/dispatcher·별도 인입 image를 빌드하고, SQLite/glibc ABI 기동 실패를 수정했습니다. API의 합성 dev HTTP/health와 dispatcher OFF, worker의 DSN 미설정 거절·공통 코드 hash를 확인했습니다. [실제 이미지 기록](../release/plan76/p6-image/REPORT_images_20261105.md)을 따르며 실제 운영·Cloud 업무 인수를 대신하지 않습니다.

  - [x] 실제 image 묶음 종료: 전체 exit 0, 소스 10,329개·문서 733개 전후 동일입니다. 실제 Docker 검사 2개와 일반 suite의 기본 skip을 구분했으며 운영/Cloud 인수를 완료로 바꾸지 않았습니다.

  - [x] 서울 실제 DB 연결·진단: Cloud Run/private SQL 16.15의 TLS·SCRAM·앱 제한 권한을 확인했고 IAM 순서·카탈로그 설정·app 비밀번호 재개 경로를 수정했습니다. [실제 시험](../release/plan76/p6-cloud/REPORT_trial_20261105.md)의 0156/초기화 RLS 실패와 전체 운영 인수 미완료를 유지합니다.

  - [x] Cloud 시험 수정 묶음 종료: 전체 exit 0, 입력 10,329개·문서 734개 전후 동일입니다. 과금 자원/backup/버킷 0·결제 해제·프로젝트 삭제 요청을 확인했습니다. Terraform destroy의 네트워크 실패와 0156/RLS·운영/Agent 인수 미완료는 별도 잔여입니다.

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| APAC 배포가 실제로는 열려 있지 않습니다. | Med | High | 0-A.2에서 먼저 확인합니다. 열려 있지 않으면 H1을 다시 논의합니다. |
| 인증 처리기의 tenant 격리에 빈틈이 있어 다른 매장의 thread가 보입니다. 내장 DB에는 RLS가 없습니다. | Med | High | 읽기·run 생성·상태 조회·검색·삭제 전 경로의 반례 시험을 P0·P2에서 실행하고 CI에 넣습니다. tenant별 키 암호화를 두 번째 방어로 검토합니다. |
| thread별 보존 기한을 내장 DB에서 지정할 수 없습니다. | Med | Med | P0에서 확인합니다. 불가능하면 기한이 된 thread를 Store OS가 Agent Server API로 삭제하는 방식을 검토합니다. |
| Dedicated 전용 DB의 백업 보관 기간과 복구 절차를 알 수 없습니다. | Med | Med | P6 전에 LangChain에 확인합니다. checkpoint는 실행 중간 상태이고 업무 원장은 서울에 있으므로, 복구 범위를 진행 중인 run으로 한정해 영향을 평가합니다. |
| BFF가 중계하는 대화 스트림이 Vercel 함수 실행 시간(Pro 최대 800초)을 넘어 끊깁니다(H9). | Med | Med | P3에서 Agent Server run 스트림 재연결을 구현하고, P6에서 긴 run으로 확인합니다. |
| 시드니와 서울 사이 도구·모델 호출 지연이 대화 응답을 느리게 합니다. | Med | Med | P0에서는 시드니 안의 run 시간을, P4에서는 국가 간 호출 시간을 20개 이상의 표본으로 측정합니다. 측정 전에는 수치를 주장하지 않습니다. |
| 비용이 예상보다 커집니다. | Low | Med | 자원을 만들거나 Engine을 켜기 전에 추정 비용을 보고하고 승인받습니다. P0 자원은 측정이 끝나면 처리 방식을 보고합니다. |
| W의 `.venv`가 Desktop 폴더와 공유돼, 업그레이드가 두 폴더를 함께 바꿉니다. | High | Med | 업그레이드 시험은 별도 가상 환경에서만 합니다. 공유 환경 변경은 P1에서 승인받습니다. |
| W에서 다른 Agent가 동시에 작업합니다(2026-10-31 PLAN_74·75 생성, PLAN_73은 체험 정책 예약). | High | Med | 새 파일 위주로 작업하고, 공유 문서(`PLAN_00_index.md` 등)는 바꾸기 직전에 다시 읽습니다. 다른 Agent의 미커밋 변경을 되돌리지 않습니다. |
| trace와 checkpoint 상태에 한국 개인정보가 섞여 시드니에 저장됩니다. | Med | High | 가림 반례를 통과하기 전에는 합성 자료만 넣습니다. `actor_id`를 내보내지 않습니다. checkpoint 상태는 가릴 수 없으므로 저장 암호화를 적용합니다. |
| Engine 수정 검증(private beta) 승인이 늦어집니다. | Med | Med | P1~P7은 Engine 검증 없이 진행할 수 있습니다. P8 전에 승인 여부를 확인합니다. |
| D62-12 해제 범위가 계획 없이 넓어집니다. | Low | Med | P0는 GCP 자원을 쓰지 않습니다(H7). P6의 해제 범위는 따로 승인받습니다. |
| 전환이 기존 미결(R3-B·R4·R5 실제 인수, 정상 질문 종료 실제 검증, 취소 분류기 오류)을 완료로 바꾼 것처럼 보입니다. | Med | Med | 기존 미결은 PLAN_71 인계에서 따로 추적합니다. 이 계획의 진척을 그 미결의 진척으로 기록하지 않습니다. |

## Rollback Strategy

### If P0 Fails

- 시험 배포를 `langgraph deploy delete`로 지웁니다(사용자 승인 뒤).
- `deploy/langsmith/p0_probe/`를 지우면 저장소는 P0 전과 같습니다. `src/`와 `uv.lock`은 바꾸지 않았습니다.

### If P1~P9 Fails

- 기존 `/tick` 실행 경로가 P9까지 남아 있으므로, 새 경로의 진입을 끄면 기존 경로로 돌아갑니다. 진입 스위치의 형태는 P1 상세화에서 정합니다.
- 각 단계의 상세 계획에 바꾼 파일, 마이그레이션, 설정, 복귀 명령을 적습니다.

## Progress Tracking

- P0: 기본 로컬·Cloud 검증 확인. P1 진행 지시를 반영해 무료 시험 배포를 유지합니다. 엄격한 기한 차단은 P2에 남습니다.
- P1: 5개 factory·기동/권위 경계 구현, 단위 39개·실제 로컬 서버 8개·관련 회귀 329개 통과, DB 필요 18개 건너뜀. 새 Agent 코드 시험 커버리지 98.7%. 비DB 전체 `verify:full` exit 0, 소스 10,143개 전후 동일.
- P2: H8 확정, 입력 원천의 엄격한 기한·범위 검사, 모델·도구·응답 경계 차단, 네이티브 AES·JSON 설정, 삭제 확인, 서울 파일·기억 HTTP 경로를 구현했습니다. 관련 검사 140개·실제 로컬 서버 7개가 통과했고 14개 run의 192 spans·404 events를 대조했습니다. 최종 전체 게이트는 exit 0이며 소스 10,160개 전후 동일입니다. 커널 12,742개·웹 4,675개·보안 재검사 1,092개가 통과했습니다. `AGENT_REMOTE_STORE`는 기본 OFF로 유지합니다. Cloud Postgres의 실제 저장 암호화·삭제와 업무 DB 인수는 남습니다. [P2 기록](../release/plan76/p2/REPORT_p2_20261103.md)을 따릅니다.
- P3: 접수·일회용 실행 표·영속 영수증·중지·interrupt ID 재개·SDK SSE·Next BFF를 구현했습니다. 최종 로컬 서버 12개가 통과했고 13개 run의 175 spans·368 events를 대조했습니다. 전체 게이트 exit 0, 소스 10,189개 동일, 커널 12,785개·웹 4,682개·보안 1,117개 통과입니다. `AGENT_REMOTE_EXECUTION`은 기본 OFF입니다. 실제 PG·입력/승인 소유자·도구/모델 포트 조립과 P2 Cloud 인수는 남습니다. [P3 기록](../release/plan76/p3/REPORT_p3_20261103.md)을 따릅니다.
- P4: 서울 모델/업무 도구 HTTP, 서버 소유 정책·예산·전체 스키마 대조, 호출 영수증/응답 분리와 tenant·actor별 원장 선택을 구현했습니다. 실제 로컬 서버 5개와 5개 run의 69 spans·138 events를 대조했습니다. 전체 게이트 exit 0, 소스 10,202개 동일, 커널 12,813개·웹 4,682개·보안 1,117개 통과입니다. `AGENT_REMOTE_PORTS`는 기본 OFF입니다. 실제 PG·기존 소유자/lease·업무 원장 조립, Cloud 저장, 실제 모델과 시드니–서울 지연 인수는 남습니다. [P4 기록](../release/plan76/p4/REPORT_p4_20261103.md)을 따릅니다.
- P5: 예약/백그라운드 접수·대사·읽기 전용 표·결과 반영 adapter와 기본 OFF worker를 구현했습니다. 실제 로컬 시나리오 12개를 확인하고 Native run 12개·126 spans·256 events를 대조했습니다. 전체 게이트 exit 0, 소스 10,217개 동일입니다. `AGENT_REMOTE_DISPATCH`는 기본 OFF이며 실제 운영 bindings는 미연결입니다. PG/lease·서비스 예약·dossier job 소유자 조립과 Cloud 인수는 남습니다. [P5 기록](../release/plan76/p5/REPORT_p5_20261104.md)을 따릅니다.
- P6-A: 웹 배포 준비 1차를 구현했습니다. Vercel 격리 검사·미구성 pin·검사 CI·Cloud Run web 배포 비활성화·PLAN_62 H9를 반영했습니다. [준비 검증 기록](../release/plan76/p6/REPORT_p6_preparation_20261104.md)을 따릅니다.
- P6-B 1차: 매니저의 실제 PG source·현재 회원 grant·원격 lease·게시/terminal/영수증을 명시적 scoped binding으로 연결했습니다. PG/영향 회귀 77개, 주입 구조 수정 후 실제 PG/Native 16개, 전체 verify:full exit 0·소스 10,286개 전후 동일을 확인했습니다. 예약/dossier·실제 승인·운영 전역 조립·장시간/만료 복구·Cloud·Terraform·배포 인수는 남습니다. [매니저 PG 검증](../release/plan76/p6b-manager/REPORT_manager_postgres_20261104.md)을 따릅니다.
- P6-B2: 예약·dossier의 실제 원장 소유자와 API/CLI 전역 factory, Native의 서울 bootstrap을 연결했습니다. 부모 조기 종료·자식 중복 접수·async heartbeat·Store method 계약의 실제 실패를 수정했습니다. 실제 Native 3개·PG 고유 62개·관련 단위/구조 101개, 최종 전체 exit 0과 소스 10,303개·문서 727개 전후 동일을 확인했습니다. 실모델·운영 활성화·Cloud 인수와의 구분은 [전역 조립 검증](../release/plan76/p6b2-assembly/REPORT_assembly_20261104.md)을 따릅니다.
- P6-C: 합성 자료로 실제 DeepSeek 6회를 사용해 예약·dossier 정상/중지와 저장·API를 대조했습니다. retry/권한 분리 회귀 75개·실제 PG 62개가 통과했습니다. 새 서울 환경안은 2시간 약 $2.88, 단일 staging 월 약 $476.14의 시나리오이며 비용 집행·자원 생성은 미승인입니다. [실모델 기록](../release/plan76/p6c-live/REPORT_live_20261104.md), [시험안](../release/plan76/p6c-live/PLAN_seoul_staging_20261104.md)을 따릅니다.
- P7~P9: 미착수입니다. 이번 $0.20·8회 로컬 실모델 승인 밖의 새 유료 호출, GCP·Dedicated·Engine 비용/활성화의 기존 승인 경계를 유지합니다.

Overall: P5 로컬 구조·합성 실행·비DB 전체 게이트를 확인했습니다. 실제 모델·업무 DB·운영 배포나 전체 제품 자율 운영 인수를 완료로 세지 않습니다.

## Notes & Learnings

- 2026-11-03 P2: H8은 서울 Store OS API 경유로 결정했습니다. AES JSON allowlist는 열 이름만이 아니라 내부 상태 키를 보호해야 합니다. 네이티브 API 변환 반례가 실패한 뒤 `messages`·`files` 등의 키를 추가했고, 알려지지 않은 입력은 저장 전에 거절합니다. in-memory checkpoint는 평문 serializer여서 파일 저장을 끄는 기동 가드를 추가했습니다. 로컬 암호화 왕복을 Cloud Postgres 저장 바이트 인수로 세지 않습니다.
- 2026-11-03 P2 경계 수정: 새 store API의 Agent 내부 adapter 직접 import가 전체 게이트에서 실패했습니다. API 자체의 namespace 제한은 유지하면서 이 의존성을 제거했습니다. 첫 전체 실행은 실패 확인 후 종료했고 고정 소스는 그대로였습니다. 후속 인코딩·플래그 누락과 웹 검사 문제도 수정한 뒤 최종 전체 게이트가 exit 0으로 끝났고 소스 10,160개는 전후 동일했습니다. 실패 이력은 P2 기록에 보존했습니다.

- 2026-11-03 P1: 기존 builder 5개를 재사용했습니다. API 0.13.3은 현재 P1의 factory·서버 주입 checkpoint·schema/재개 검증을 수행했습니다. 0.19 개발 버전이나 새 잠금 파일을 채택하지 않았습니다. 기본 서버는 공급자 없이 기동하지 않고 요청 인증도 닫혀 있습니다. 상세는 [P1 검증 기록](../release/plan76/p1/REPORT_p1_20261103.md)입니다.
- 2026-11-03 P1 trace: 12개 API run 중 graph root 11개·112 spans·237 events, 고정 응답 모델 차례 13회와 도구 실행 5회를 대조했습니다. 표 재사용 1개는 graph 생성 전 거절했습니다. 정상 HITL도 API 0.13.3에서 run success로 기록되므로 pending task·interrupt를 함께 판정합니다.

- 2026-11-03 Cloud 후속: 무료 APAC Small의 실제 실행과 격리, 1분·3분 TTL 삭제, AES 설정에서 checkpoint 조회, 정상 44개 root trace·560 spans와 예상 실패·같은 thread 복구를 확인했습니다. 최종 로컬 104개·Cloud 6개와 6개 모듈의 검증 실행 커버리지 88.3%를 구분합니다. [Cloud 기록](../release/plan76/p0/CLOUD_verification_20261103.md)과 [P1 초안](../release/plan76/p1/PLAN_p1_20261103.md)을 따릅니다.
- 2026-11-03 전환 주의: TTL 만료 뒤에도 200이 남는 구간과, 삭제 후에도 trace가 남는 것을 확인했습니다. P2의 기한 접근 차단·삭제 확인과 P7 trace 보존·가림을 별도로 검증해야 합니다. Server 주입 checkpointer에 현재 manager serializer 가림이 자동 적용되지 않는 차이도 P1·P2 전환 계약에 포함합니다.
- 2026-11-03: 사용자가 P0 구현을 지시했습니다. 로컬 graph·인가·측정 도구와 실제 서버 반례를 구현했고, 최종 80개·93.4% 커버리지, CLI 설정 검사와 Dockerfile 생성이 통과했습니다. 별도 API 후보는 0.19.0.dev3로 설치됐으며 replay 단위 20개와 P0 80개가 통과했습니다. 개발 버전 채택이나 공유 환경 변경은 아닙니다. [P0 기록](../release/plan76/p0/README.md)을 따릅니다.
- 2026-11-03: 구 CLI 0.4.33의 `dev`를 Serverless로 해석하지 않습니다. 별도 0.4.40의 `serverless` 유형을 확인했습니다. 실제 배포·비용 승인, API 키 설정, APAC·무료 슬롯·TTL·AES·Cloud trace는 남아 있습니다. Plus 결제는 사용자 답변으로 확인했습니다.
- 2026-11-01: W의 `.venv`는 `C:\Users\aquap\Desktop\내 가게 매니저\.venv`로 연결된 junction입니다(`dir /AL`로 확인). W에서 패키지를 설치하면 Desktop 기본 폴더의 환경도 바뀝니다.
- 2026-11-01: 설치된 `langgraph-cli` 0.4.33에 `langgraph deploy`(Beta)가 있습니다. 따라서 P0 시험 배포는 GitHub 동기화 없이 만들 수 있습니다. Engine의 PR과 preview는 GitHub 저장소가 필요하므로 H4는 P8 전에 정합니다.
- 2026-11-01: PLAN_73 번호는 PLAN_74 본문이 '체험 정책'으로 참조하므로 쓰지 않았습니다.
- 2026-11-01: 사용자가 checkpoint를 LangSmith 내장 DB에 두기로 정했습니다(H7). 공식 문서 기준으로 Serverless는 여러 고객이 함께 쓰는 DB이고 Dedicated는 백업·고가용성을 갖춘 전용 DB이며, 배포 유형은 만든 뒤 바꿀 수 없습니다. checkpointer TTL은 `delete`와 `keep_latest`를 지원하고, 사용자 정의 암호화는 Agent Server 0.6.22 이상이 필요합니다. 이에 따라 P0의 GCP 시험 프로젝트, 사용자 정의 checkpointer, conformance 검사를 계획에서 뺐습니다.
- 2026-11-01: 설치본으로 확인한 사실입니다. `langgraph_sdk` 0.4.2의 thread 생성 요청 타입(`ThreadsCreate`)에 thread별 `ttl`(strategy `delete`, 정수 ttl)이 있고, `ThreadsClient.create`도 `ttl`을 받습니다. `langgraph-runtime-inmem` 0.33.6의 `sweep_ttl`은 구현되지 않아 `(0, 0)`을 돌려줍니다. CLI 0.4.33의 `langgraph validate`는 `checkpointer.ttl`만 둔 설정을 유효하다고 판정했습니다. 인계는 [P0 인계 문서](../release/plan76/HANDOFF_next_agent_20261101.md)입니다.
- 2026-11-01: 사용자가 웹(Next.js·BFF)을 Vercel에 배포하기로 정했습니다(H9). 웹은 실행 중에 `STOREOS_API_URL`과 `NODE_ENV`만 읽고, Terraform에서 api는 이미 공개 서비스입니다. 따라서 네트워크 구조는 바뀌지 않고, PLAN_62의 web 구성(Cloud Run 서비스, `web-deploy.yml`, 관련 센서)을 P6 전에 고쳐야 합니다. P0와는 관계없습니다.
- 근거: [전체 설계 v1](<C:/Users/aquap/Desktop/내 가게 매니저/docs/research/managed-deep-agents-self-evolving-20261031/ARCHITECTURE_v1.md>), [적용 검토](<C:/Users/aquap/Desktop/내 가게 매니저/docs/research/managed-deep-agents-self-evolving-20261031/REPORT.md>), 같은 폴더의 `evidence/` 조사 기록 2건. 연구 문서는 Desktop 기본 폴더에 있으므로, W를 통합할 때 저장소 상대 경로로 옮깁니다.

### P3 종료 기록 (2026-11-03)

- [x] 일회용 표·영속 소비·응답 불명 대사와 조회 JWT 쓰기 차단
- [x] 현재 원천/권한·중지 경계와 정확한 interrupt 재개
- [x] 5개 graph의 로컬 실제 서버·Next BFF·SSE 검증 및 trace/원장 대조
- [x] 원장 자료 반환/보존 분류, 입력 시각 고정, 기본 OFF 플래그
- [x] 소스 동결 후 표준 전체 게이트 exit 0
- [ ] 실제 PG·입력/승인 소유자·도구/모델 원장과 운영 조립 인수
- [ ] P2 Cloud 저장 암호화·삭제와 P6 장시간 배포/스트림 인수

### P4 종료 기록 (2026-11-03)

모델·도구 HTTP와 서버 소유 권위, 전체 스키마, 영속 호출 소비·응답 분리, tenant·actor별 원장 선택을 구현했습니다. 전체 게이트 exit 0, 소스 10,202개 동일입니다. 실제 로컬 Native run 5개의 입력·도구·저장·최종 응답과 실패/복구 trace를 대조했습니다. 실제 PG/소유자 조립·실모델·국가 간 지연·Cloud 저장 인수는 남으며 기본 OFF입니다. [검증 기록](../release/plan76/p4/REPORT_p4_20261103.md), [조립 계약](../release/plan76/p4/ASSEMBLY_contract_20261103.md)을 따릅니다.

### P5 로컬 종료 기록 (2026-11-04)

전체 게이트 exit 0, 소스 10,217개 전후 동일입니다. 예약→Native 접수→독립 worker 종료 뒤 실행 지속→결과 저장/미게시를 실제 로컬 서버와 합성 소유자로 대조했습니다. 기본 OFF이며 실제 운영 소유자 조립은 남습니다. [검증 기록](../release/plan76/p5/REPORT_p5_20261104.md), [조립 계약](../release/plan76/p5/ASSEMBLY_contract_20261104.md)을 따릅니다.
