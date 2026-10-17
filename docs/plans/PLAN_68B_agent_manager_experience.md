# PLAN_68B — 자율형 운영 매니저 경험 구현 작업계획

**Status**: Accepted

2026-10-03 · P68-U01~U17 · 구현 착수 · 현재 증거는 [실행 대장](../release/plan68/implementation-status.json) 참조

2026-10-04 개정: 사용자 결정으로 P68-U17(마이파이소 실시간 3D 매니저 아바타)을 추가했다. §7 VIS-02의 3D 아바타 항목은 Draft 시각 기준이 아니라 U17이 소유하는 정식 작업이 되었다.

상위 설계: [DESIGN](../../DESIGN.md), [자율형 운영 매니저 v0.1](../design/autonomous-manager-v1.md). 제품 행동·인가·실행은 제품 SPEC·TESTING·포트 계약이 우선한다. 이 계획은 화면 중심 진입을 점주의 지속 대화 중심으로 발전시키기 위한 구체 작업이며, 기존 권한의 확대나 구현 완료를 선언하지 않는다.

작업 ID·공통 범위·마일스톤의 정본은 [PLAN_68 통합 계획](PLAN_68_agent_first_manager.md)이다. 서버 세부 계약은 [PLAN_68A](PLAN_68A_agent_manager_contracts.md), 최종 검증 gate는 [PLAN_68C](PLAN_68C_agent_manager_verification.md)를 따른다.

2026-10-03 시각 보완: [Muse 공식 이미지·SMB 데모 분석](../research/RESEARCH_meta_muse_uiux_images_20261003.md)과 [확대 갤러리](../research/RESEARCH_meta_muse_uiux_images_20261003.html)를 참고한다. 아래 §7의 VIS 요구는 기존 작업에 연결한 Draft UI/UX 보완이며 48개 작업의 상태·마일스톤·백엔드 선행·출시 gate를 변경하지 않는다.

## 0. 읽는 법과 범위

- **기존**은 2026-10-03 저장소에서 파일과 주요 계약을 확인한 자산이다. 운영 환경·외부 서비스의 실동작 증명은 아니다.
- **제안**은 새 파일·API·DTO·테스트 이름이다. 존재하는 자산처럼 인용하지 않으며 K01 계약 동결 때 최종 이름을 정한다.
- 화면은 기존 `ManagerCase`, 정책, 승인, 실행, 증거를 연결한다. 같은 사실을 보관하는 프론트 전용 업무 원장을 만들지 않는다.
- 대표 수직 경험은 근무 공백, 직접원가 상품 마진 조사, 지원사업 관찰·서류 준비 세 가지다. F01~F10의 기존 기능과 직원·본사 경로는 보존한다.
- 점주가 모바일에서 채팅·음성·사진으로 맡기고, 앱을 닫아도 서버가 업무를 이어간다. 브라우저 타이머를 실행 스케줄러로 사용하지 않는다.
- T1 직원 연락은 수신자·문구·기간·명시적 후속 범위를 검토한 묶음 안에서만 가능하다. 미래 모든 직원 연락에 대한 포괄 승인, T2 자동 승인은 범위 밖이다.
- 신규 테스트는 이 문서 작성 시 실행하지 않았다. 아래 RED/GREEN은 구현 시 작성·실행할 계획이다. 기존 초록 숫자를 이번 작업의 실측으로 옮겨 쓰지 않는다.

### 0.1 백엔드 의존성 ID

`P68-K01` 계약, `K02` 스키마, `K03` 지속 대화, `K04` 의도→업무, `K05` 재개 원장, `K06` 소비 worker, `K07` 이벤트 inbox, `K08` 충돌/CAS, `K09` 승인, `K10` 제어, `K11` 화면 projection, `K12` 보고, `K13` 전달, `K14` 개선, `K15` 개인정보, `K16` 음성 adapter, `K17` 관측, `K18` flag. 아래 축약 K번호는 모두 P68 접두사를 갖는다. API 이름과 저장 책임은 K01이 최종 확정하며 UI 계획이 별도 백엔드 계약을 소유하지 않는다.

**직접 완료선행**은 해당 U 작업의 그 단계 인수 전에 끝나야 하는 작업이며 같은 단계 또는 이전 단계만 허용한다. **후속 통합 재검증**은 이후 서버 확장과 연결해 재검증할 항목으로, 앞 단계 착수를 막는 완료선행이 아니다. 후속 검증을 남긴 초기 구현을 전체 제품 완료로 선언하지 않는다. K01(M0)은 flags·개인정보 최소화/보존 기본값·DTO·관측 이벤트 계약을 정하고, K02(M1)의 RLS·기본 보존·K04(M1)의 version/CAS로 초기 경험을 강제한다. K15의 전체 반환·파기와 K17~18의 관측·cohort/rollback 인수는 이 기초를 뒤늦게 처음 도입하는 단계가 아니다.

### 0.2 단계·공수

이상적인 개발일은 숙련 개발자 1명이 방해 없이 수행할 때의 **거친 추정 범위**다. 백엔드 개발, 공급자 계약·심사, 고객 검증 대기, 외부 채널 개통은 제외한다. 작업을 병렬 배치해도 아래 합계를 달력 기간으로 해석하지 않는다.

| 작업 | 단계 | 직접 완료선행 | 후속 통합 재검증 | 추정 개발일 |
|---|---|---|---|---:|
| U01 계약·SPEC 차이·상태 | M0 | K01 | 이후 변경 DTO와 상태 parity | 2~4 |
| U02 점주 셸·경로·flag | M1 | U01, K01 | M6 K18 최종 cohort·rollback | 3~6 |
| U03 지속 대화·재방문 | M1 | U01~02, K01~03 | M4 K15 전체 반환·파기 | 4~7 |
| U04 텍스트 의도·수정 검토 | M1 | U03, K01, K04 | M2 K08 교차업무 경합 | 4~7 |
| U05 업무·책임·제어 | M2 기본 | U04, K01~02, K05~06 | M3 K10~11 부모 제어·완료 projection 확장 | 4~7 |
| U06 정확한 버전 승인 | M3 | U05, K08~09, K11 | U05의 M3 확장과 공동 인수 | 3~6 |
| U07 역할 충돌·이견 | M3 | U05~06, K01~02, K08 | M4 K15 전체 개인정보 lifecycle | 3~6 |
| U08 근무 공백 연결 | M3 | U06~07, K07~09, K11 | M6 역할·외부 채널 증거 | 5~9 |
| U09 마진 조사 연결 | M3 | U05, K04, K07, K11 | M6 실자료 범위 검증 | 4~7 |
| U10 지원사업 지속 책임 | M3 | U05, K05~07, K11 | M6 외부 공고·보존 증거 | 4~7 |
| U11 개선안·정정·철회 | M4 | U05~07, K14~15 | M6 효과·rollback 통합 | 4~7 |
| U12 선제 보고·도달 상태 | M4 | U05, U08~10, K01, K12~13 | M6 K17 전체 관측·누락 탐지 | 4~7 |
| U13 음성 녹음·취소 | M5 | U02~04, K15~16 | M6 지원 기기·cohort 증거 | 3~6 |
| U14 전사·대상 정정·접수 | M5 | U04, U13, K03~04, K16 | M6 실제 음성·재시도 통합 | 3~6 |
| U15 기기·역할·기존 경로 rollout | M6 | U02~12, K17~18; 음성 enable 시 U13~14 추가 | 해당 없음 | 4~7 |
| U16 첫 가치·연결·설정 | M6 | U05, U11~12, K10~11, K14~15 | 해당 없음 | 3~6 |
| U17 실시간 3D 매니저 아바타 | M3 | U01~02, U05, K11; 3D 모델 자산(D68-14) | M6 K17 실 활동 표시, U15 기기·성능 rollout | 10~20 |

웹 범위 합계는 약 **67~125 개발일**이다(U17 포함, 3D 모델 제작 제외). U08~10은 공통 계약 동결 후 분담 가능하지만 공통 셸·승인·자료 신선도 코드를 서로 복제하지 않는다. M5 음성 공급자가 결정되지 않아도 M1~4 텍스트 경험의 개발·검증은 진행할 수 있다.

## 1. 기존 자산과 화면별 재사용 계획

| 설계 화면 | 기존 파일·계약 | 제안할 연결/컴포넌트 |
|---|---|---|
| 점주 첫 화면 | `web/app/today/page.tsx`, `AppShell.tsx`, `BriefingBoard.tsx`, `UrgentInterrupt.tsx` | `web/app/manager/page.tsx`, `components/manager/ManagerHome.tsx`, `AgentOwnerShell.tsx`. 긴급·매장 범위·유예 안내 재사용 |
| 대화 | `components/assistant/AssistantPanel.tsx`, `lib/assistant-transport.ts`, `app/api/assistant/conversation/route.ts` | `components/manager/ConversationTimeline.tsx`, `ConversationComposer.tsx`, `lib/manager-conversation.ts`. 기존 단발 호출과 신규 영속 계약 분리 |
| 맡긴 일 | `ManagerCaseDetailSurface.tsx`, `CaseDetailPanel.tsx`, `lib/manager-types.ts`, `app/cases/[caseId]/page.tsx` | `app/manager/work/page.tsx`, `WorkSummaryCard.tsx`, `ResponsibilityDetail.tsx`. case 상세의 기존 제어 우선 재사용 |
| 결정 | `ApprovalQueue.tsx`, `lib/approval-queue.ts`, `lib/approval-decision-context.ts`, `app/api/approvals/route.ts` | `DecisionReviewCard.tsx`. 승인 전 검토·버전 불일치·실행 결과 분리 재사용 |
| 근무 | `ScheduleAuthoring.tsx`, `ScheduleApprovalRequest.tsx`, `StaffSchedule.tsx`, `lib/schedule-*.ts` | `StaffingWorkSummary.tsx`, `StaffAvailabilityReply.tsx`. 기존 주기·초안·확정 경로와 조율 case 연결 |
| 마진 | `MarginTrendPanel.tsx`, `MarginBreakdown.tsx`, `MarginObserveAction.tsx`, `MarginEntryForm.tsx`, `lib/margin-*.ts` | `MarginInvestigationSummary.tsx`, `SourceCoverage.tsx`. 수치 계산과 원천 기록을 복제하지 않음 |
| 지원사업 | `GrantDossierStart.tsx`, `GrantDossierActions.tsx`, `lib/grant-dossier.ts`, `lib/grant-opportunity.ts` | `GrantResponsibilitySummary.tsx`. 기존 공고·dossier·available_actions 연결 |
| 우리 가게 | `DelegationPolicySurface.tsx`, `app/settings/*`, `app/api/manager/connections/route.ts` | `app/manager/context/page.tsx`, `StoreContextPanel.tsx`, `LearningReviewCard.tsx` |
| 음성 | 현재 대화 전송은 텍스트·screenContext, 실제 녹음 계약 없음 | `VoiceCapture.tsx`, `TranscriptReview.tsx`, `lib/voice-capture.ts` |

표의 컴포넌트 앞에 생략된 기존 경로는 `web/components/`이다. 신규 컴포넌트 기본 위치는 `web/components/manager/`이며 파일 분할 수는 실제 구현에서 재사용성을 보고 줄일 수 있다. 이름을 따라 모든 파일을 만들 필요는 없다.

### 1.1 ADR-68-UI-01 제안: `/manager`를 opt-in 경로로 추가

**권고:** M1~5는 신규 `/manager`를 flag가 켜진 점주에게 제공하고 `/today`는 기존 의미를 유지한다. M6에서 검증된 점주 cohort의 기본 진입만 `/manager`로 바꾼다. 기존 `/today` 딥링크를 무조건 redirect하지 않는다.

- `/manager`: 대화·현재 보고. `/manager/work`: 이번 업무·계속 살피기. `/manager/context`: 우리 가게. `/manager/responsibilities/[id]`: 지속 책임 상세(제안). 기존 `/cases/[caseId]`는 업무 상세 canonical 경로로 재사용한다.
- 직원의 `/work`와 새 `/manager/work`를 혼동하지 않는다. 본사·직원·지원 계정의 기본 진입은 별도 role 판정 없이 바꾸지 않는다.
- 대안 `/today` 본문을 바로 전환하면 링크 호환성은 좋지만 기존 시연·본사·점주 브리핑 의미가 동시에 바뀐다. 초기 검증과 롤백 비용 때문에 기본 권고에서 제외한다.
- `web/lib/surfaces.ts`의 현재 목록 검색에서 `manager` 키는 확인되지 않았다. 그래도 구현 시 `web/lib/surfaces.test.ts`의 정적 route shadow sensor로 재검사한다. 새 route 이름을 센서 예외로 무조건 제외하지 않는다.
- `entry-routing.ts`, `nav.ts`, `AppShell.tsx`를 전역 교체하지 않는다. 서버가 role·tenant cohort·기능 가용성을 확인한 뒤 새 navigation을 선택한다. 브라우저 query/localStorage만으로 사용 권한을 열지 않는다.
- flag off의 `/manager` 직접 방문은 로그인·인가 검증 후 기존 첫 화면으로 안내하며, 기존 업무 URL은 보존한다. flag off는 업무 취소나 외부 실행 중지와 같지 않다.
- M0 ADR 확정까지 경로명은 제안이다. 변경 시 아래 신규 경로·E2E·기존 링크 보존 표를 함께 갱신한다.

## 2. 화면 공통 계약

### 2.1 업무를 같은 대상으로 연결

화면용 projection에 `conversation_id`, `message_id`, `case_id`, 선택적 `responsibility_id`, `scope`, `case_version`, `policy_version`, `as_of`, `allowed_actions`가 필요하다. 이는 요구 필드이며 기존 enum/DTO에 동일 정보가 있으면 alias 원장을 새로 만들지 않는다. ID는 일반 앞면에 노출하지 않아도 URL·접근성 문맥·감사 연결에서는 보존한다.

업무 상태는 `접수됨 / 준비 중 / 결정 필요 / 응답·자료 대기 / 다시 확인 예정 / 결과 확인 중 / 완료 / 중지 요청됨 / 중지 / 인계됨 / 확인 불가`로 표현한다. 기존 case/run/outbox 상태, reason, completion evidence를 명시적으로 조합한다. 알 수 없는 상태는 성공으로 치환하지 않고 `상태를 확인하지 못했습니다`와 원문 진단 참조를 지원 표면에 남긴다.

`다음 확인`은 시간 문자열만으로 표시하지 않는다. K05~06의 실제 재개 등록 상태·참조와 함께 표시한다. `next_check_at`이 있어도 등록 여부가 미확인/실패이면 약속 문구 대신 `다음 확인 등록을 확인하지 못했습니다`다. 앱이 닫혀도 재개가 되는지는 백엔드 gate로 입증한다.

### 2.2 제안 API 그룹과 최소 데이터

아래에서 **기존**으로 표시한 두 그룹은 재사용하고 나머지 URL은 **신규 후보**다. 현재 read-only `POST /api/assistant/conversation`와 업스트림 `/v1/assistant/conversations`를 쓰기 API처럼 변경하지 않는다. 신규 업스트림 prefix는 `/v1/manager/*`로 통일한다. K01에서 합의한 OpenAPI로 DTO를 생성한 뒤 BFF 이름을 정한다.

| 후보 BFF | 기능·최소 계약 |
|---|---|
| `/api/manager/conversations`, `/{id}/messages` | 생성/목록/커서 이력/새 발화. message body는 `client_message_id`, `message` 또는 동의된 `transcript_ref`, `expected_version`, 선택적 `explicit_target_refs`. 서버 cursor·접수 ID 반환. 권한은 서버 identity에서 결정 |
| `/api/manager/intents/{id}/confirm` | (PLAN_70 Phase 8에서 단건 확정 route를 제거했다. 확정은 배치 접수 BFF `/api/manager/intents/confirm`으로 한다.) 검토된 해석 확정. `draft_version`, `preview_hash`, `expected_version`, `resolved_target_refs`. 정정은 새 draft에 반영한 뒤 그 버전을 확정. 초안이 승인 권한을 만들지 않음 |
| `/api/manager/responsibilities`, `/{id}/revisions`, `/{id}/commands` | 지속 책임 projection·개정·activate/pause/stop/resume. expected version, 명령 범위, 영향받는 자식 목록. 인계는 K10에서 기존 자식 case takeover와의 연결로 확정하며 미정인 부모 command를 발명하지 않음 |
| 기존 `/api/manager/cases/{id}/{command}` | stop/takeover/revise-plan 등 재사용. `expected_case_version`와 기존 허용 명령 계약 유지·필요 확장만 K10 |
| 기존 `/api/approvals` | approvalId, decision, expectedPreviewHash. 추가 preview version·expiry·scope는 K09 합의 후 확장 |
| `/api/manager/learning-proposals`, `/{id}/{apply|reject|revoke}` | 출처/범위/diff/기간/영향 case/expected version, 검토·적용·거절·철회 결과 |
| `/api/manager/reports`, `/{id}/acknowledgements` | 작성·게시·전송 확인·사용자 확인의 각각 증거. GET만으로 사용자 확인 기록 금지 |
| `/api/manager/voice/sessions`, `/voice/transcriptions`, `/voice/sessions/{id}/cancel` | 모든 suffix의 prefix는 `/api/manager`. 검증된 세션·길이·형식의 음성 업로드·전사·취소. 전사는 업무 접수나 승인 아님 |

모든 신규 manager 변경 요청은 별도 HTTP 헤더 `Idempotency-Key`, 예상 버전, 서버 영속화 결과를 사용한다. `client_message_id`는 발화 식별자이며 멱등 헤더를 대체하지 않는다. 같은 키·같은 canonical request는 같은 결과, 같은 키·다른 요청은 409 충돌이다. 기존 capability API의 body `idempotency_key`는 각 기존 계약을 보존하고 신규 manager 헤더 계약과 혼동하지 않는다. stale/409는 최신 내용 재검토, 401은 재인증, 403은 범위 불가, 기능 off는 준비 중, upstream 502는 연결 불가로 구분한다. 브라우저 요청 body의 store ID는 선택 문맥이며 인가의 정본이 아니다.

신규 wire body는 68A와 같이 snake_case를 기본으로 한다. 웹 내부 camelCase를 사용할 경우 `clientMessageId → client_message_id`, `draftVersion → draft_version`, `expectedVersion → expected_version` 등 BFF의 명시적 DTO 변환과 테스트가 필요하다. 기존 `/api/approvals`의 camelCase 계약은 임의로 바꾸지 않는다. 신규 decisions facade는 K01에서 필요성을 확인하기 전에는 만들지 않는다.

## 3. 상세 작업

### P68-U01 — 화면·상태·개념 계약과 SPEC 차이 확정

- **단계/직접 완료선행/공수:** M0 / K01 / 2~4일.
- **기존 근거:** `docs/specs/SPEC_에이전트_대화표면_v2.md` §4의 질의 중심 응답, Agentic 상세기획 §1.4 화면 정본 진입, §3.4 T1/T2·§3.8 학습. 현재 `assistant-transport.ts`는 message와 screenContext만 보낸다.
- **산출·변경 후보:** 두 SPEC의 개정 delta, `docs/design/autonomous-manager-v1.md`의 상태 매핑 부록; 제안 `web/lib/agent-experience-contract.ts`. 현재 `web/lib/manager-types.ts`를 변경할 필요가 있는지 먼저 대조한다.
- **행동/API:** 질문은 자동 지속 업무를 만들지 않음. 이번 업무는 완료 기준, 지속 책임은 범위·유효기간·재개 조건을 가짐. 대화에서 의도를 확정하는 것과 외부 행동을 승인하는 것은 별개. 책임의 한 회차 완료와 책임 종료를 분리한다.
- **RED:** 제안 `web/lib/agent-experience-contract.test.ts`에서 unknown/stale/partial/접수 전을 완료로 표현하는 실패, 책임 1회차 완료가 전체 종료로 보이는 실패. 기존 `manager-types.test.ts` 회귀. 상태 표에 backend 원천 enum/필드가 없으면 계약 누락으로 표시한다.
- **GREEN/인수:** 사용자 상태마다 authoritative source·표시 문구·허용 행동·갱신 계기를 한 행으로 대응. 신규 SPEC delta와 K01 DTO가 같은 조건을 말함. 해석/검토/승인/전송/완료 용어를 구분한 fixture.
- **롤백:** 문서·신규 flag 유지 상태에서 기존 화면 그대로. 개정 SPEC를 단순 삭제해 구현 계약을 숨기지 않고 변경 이력 보존.

### P68-U02 — 점주 Agent-first 셸과 경로 gate

- **단계/직접 완료선행/공수:** M1 / U01, K01 / 3~6일.
- **후속 통합 재검증:** M6 K18의 전체 cohort·전환·rollback. M1은 K01에서 정한 flag 계약과 기존 서버 게이트를 사용하고 기본 off를 강제한다. K18 완료를 초기 셸 착수 조건으로 두지 않는다.
- **기존:** `AppShell.tsx`, `nav.ts`, `entry-routing.ts`, `StoreSwitcher.tsx`, `UrgentInterrupt.tsx`, `globals.css`, `surfaces.test.ts`, `nav.test.ts`, `assistant-surfaces.test.ts`.
- **제안:** ADR 경로의 page, `AgentOwnerShell.tsx`, `web/lib/agent-entry-routing.ts`; 기존 디자인 토큰·스토어 문맥·긴급·접근성 primitive 사용. 기존 AssistantPanel을 새 셸에 중복 마운트하지 않음.
- **행동/API:** 서버 identity와 cohort로 세 목적지를 노출. 화면 상단 역할·매장 고정, 미선택 범위는 명시. 지원하지 않는 역할은 기존 경로. capability off와 backend 실패를 다르게 표시하고 mock 수치로 대체하지 않음.
- **RED:** 제안 `agent-entry-routing.test.ts`, `AgentOwnerShell.test.tsx`, `e2e/tests/agent-manager-shell.spec.ts`; flag off/HQ/staff 접근, 다른 매장 딥링크, 긴급 배너 우선, 모바일 키보드로 탭 가림, 중복 챗 버튼, [surface] shadow.
- **GREEN/인수:** 320/375/768/1366px에서 3목적지·본문 건너뛰기·44px 터치·키보드 포커스·정확한 active 상태. 기존 `/today`, `/ops`, `/store`, `/work` 접근 가능. `readable-surfaces.spec.ts`에 새 표면 추가.
- **롤백:** 신규 셸 cohort off 후 `/today` 안내. 기존 navigation·route 파일을 삭제하지 않음.

### P68-U03 — 지속 대화·재방문·커서 이력

- **단계/직접 완료선행/공수:** M1 / U01~02, K01~03 / 4~7일.
- **후속 통합 재검증:** M4 K15의 반환·파기·의존 기록 정리. M1부터 K01의 최소화·redaction·보존 기본계약과 K02 RLS를 강제한다. 전체 삭제 workflow의 후행이 초기 원문 무제한 저장을 허용하지 않는다.
- **기존:** `AssistantPanel.tsx`의 로컬 Turn, 단발 transport/BFF, `ScrollMemory.tsx`, case events의 `next_cursor` 방식. 기존 단발 route는 현재 읽기 전용임을 보존.
- **제안:** `ConversationTimeline.tsx`, `ConversationComposer.tsx`, `web/lib/manager-conversation.ts`, 신규 conversation BFF. 최신 업무 카드는 서버 projection을 참조하고 오래된 발화를 현재 상태로 오인하지 않게 시점을 표시.
- **행동/API:** 서버 접수 후 message ID·cursor 반환. 같은 `client_message_id`와 원요청의 `Idempotency-Key`를 유지한 재전송은 같은 발화·업무로 수렴. 다른 내용을 같은 키로 보내면 충돌을 표시한다. cursor 앞/뒤 페이지의 안정적 순서·중복 제거. 재방문·다른 기기에서 이전 대화와 연결 업무 복원. 이력은 K01/K02의 초기 개인정보 계약이 허용한 redacted content/summary만 보이며 K15에서 반환·파기 결과와 다시 대조한다.
- **모바일 텍스트 입력 기본값(M1):** Enter는 줄바꿈, 전송은 이름 있는 명시 버튼이다. 한국어 IME 조합 중 Enter/키 입력으로 전송하지 않는다. 같은 conversation의 미전송 초안은 현재 살아 있는 브라우저 문서의 메모리에 유지하며 자동 전송·localStorage 영속 저장을 하지 않는다. 대화·매장 전환 시 다른 문맥에 초안을 붙이지 않고 미전송 내용 처리 여부를 확인한다. 전체 새로고침·탭 종료·OS가 페이지를 제거한 뒤의 미접수 초안 복원은 약속하지 않으며, 제어 가능한 이탈에는 기존 unsaved guard 방식의 안내를 제공한다. 앱 전환 뒤 원문서가 유지된 경우에는 초안·커서·읽던 위치를 복원한다.
- **전송 중·단절 규칙(M1):** 전송한 텍스트와 원 `client_message_id`·`Idempotency-Key`를 한 pending 항목으로 고정하고 빠른 중복 터치를 막는다. 접수 전 단절은 `아직 접수되지 않았어요`, 저장 여부가 불명확하면 `접수 여부를 확인하고 있어요`로 구분한다. 새 ID로 다시 보내지 않고 원요청으로 조회/재시도한다. 원문 수정은 pending 원요청을 조용히 바꾸지 않고 접수 상태를 확인한 뒤 별도 발화·새 draft로 진행한다.
- **RED:** 제안 `manager-conversation.test.ts`, `ConversationTimeline.test.tsx`, `ConversationComposer.test.tsx`, `app/api/manager/conversations/conversation-routes.test.ts`, `e2e/tests/agent-conversation.spec.ts`. 응답 유실 재전송·페이지 경계 중복·권한 철회·새 발화가 과거 스크롤을 끌어내림·매장 바꿈 뒤 대화 혼입에 더해 IME 조합 종료 Enter·여러 줄 입력·전송 연타·pending 수정·단절 후 같은 키 재시도·살아 있는 문서의 앱 전환을 다룬다.
- **GREEN/인수:** 새로고침/재로그인 후 동일 **접수된** 발화 복원; 미전송 초안의 보존 범위와 구분. 재전송으로 2개 업무 생성 안 됨; 민감 원문을 localStorage에 영속 저장하지 않음. 이력 없는 신규 대화와 로드 실패를 다른 문구로 표시.
- **M1 실제 기기 텍스트 smoke:** iOS Safari와 Android Chrome에서 한국어 입력→줄바꿈→명시 전송→키보드가 입력/전송/검토 버튼을 가리지 않음→앱 전환 후 복귀→통신 단절/재시도→동일 서버 접수를 확인한다. 실제 OS·브라우저 버전·viewport·단계별 결과·스크린샷/실패를 기록한다. 데스크톱 mobile viewport 결과는 이를 대체하지 않는다. 기기 부재 시 `실기 텍스트 미검증`과 미실행 단계를 명시하고 로컬 소프트웨어 인수와 스마트폰 사용성 인수를 분리한다. U13/U14 음성 완료를 기다리는 조건으로 옮기지 않는다.
- **롤백:** 새 발화 생성 flag off, 기존 업무와 읽기 전용 이력 접근 유지. 대화 비활성화가 진행 중 업무 취소를 의미하지 않음.

### P68-U04 — 텍스트 맡김·의도 검토·수정·모호성

- **단계/직접 완료선행/공수:** M1 / U03, K01, K04 / 4~7일.
- **후속 통합 재검증:** M2 K08의 교차업무·다중 행위자 경합. M1 검토 확정은 K04의 intent version/CAS·idempotency로 보호하며 K08 전이라고 버전 검증을 생략하지 않는다.
- **기존:** `assistant-suggestions.ts`, `assistant-transport.ts`의 answer/proposal/refusal/unknown, 기존 approval context. UI에서 regex로 업무 의도를 최종 판정하지 않음.
- **제안:** `IntentReview.tsx`, `DelegationSummary.tsx`, `web/lib/intent-review.ts`, intent confirm BFF.
- **행동/API:** 질문/이번 업무/계속 살피기와 매장·실제 날짜·기한·완료 기준·가능한 준비·승인 필요 범위 표시. 하나의 발화에서 3개 요청은 별도 항목으로 검토. “그 일” 후보 2개 이상이면 선택; 질문→업무, 일회→지속 전환은 검토 후 접수. 한 후보 수정이 다른 후보를 변경하지 않음.
- **RED:** 제안 `intent-review.test.ts`, `IntentReview.test.tsx`, `e2e/tests/agent-intake.spec.ts`. 목요일의 실제 날짜·서로 다른 매장·모호한 “응”·3항목 중 1개 취소·검토 중 policy/version 변경·확정 응답 유실.
- **GREEN/인수:** 해석 실패는 원문 수정 또는 기존 화면으로 안내; 수신자/금액/날짜 모호성은 임의 추정으로 실행 안 됨. “맡겼어요”는 server acceptance 이후만. 초안에서 외부 연락 승인까지 자동 생성·채택하지 않음.
- **롤백:** 자연어 쓰기 해석 off, 질문은 기존 읽기 경로와 상세 화면 연결 유지. 미확정 intent는 만료 처리하며 접수된 case는 유지.
- **M1 범위 조정(D68-16, 2026-10-04):** '그 일' 후보 2개 이상의 선택 화면은 K08의 후보 반환과 함께 M2에서 인수한다. 따라서 M1은 확인 질문 표시와 '접수하지 않기', '이 항목 빼고 고쳐서 다시 말하기'로 대신한다. 매장, 실제 날짜, 완료 기준 표시는 M1 범위에 그대로 남는다.

### P68-U05 — 업무·지속 책임 상세, 다음 확인, 중지와 인계

- **단계/직접 완료선행/공수:** M2 기본 / U04, K01~02, K05~06 / 전체 4~7일(M3 확장 포함).
- **후속 통합 재검증:** M3 K10~11 이후 부모 책임 제어·새 완료 projection을 확장 인수한다. M2 완료는 읽기·재개 등록 증거·기존 case 제어 범위이며 부모 책임 전체 중지/인계가 완성됐다는 뜻이 아니다. U06~10의 관련 사용자 흐름은 이 M3 확장 뒤 최종 인수한다.
- **기존:** `ManagerCaseDetailSurface.tsx`, `manager-types.ts`, `/api/manager/cases/{id}`, `/{id}/{command}`. (PLAN_70 Phase 8에서 `/api/manager/cases` 목록 BFF와 `/{id}/events` BFF를 제거했다. 업무 목록과 사건은 서버 로더 `loadManagerWork`·`loadManagerCase`가 백엔드를 직접 읽는다.) 기존 commands: acknowledge/assign/reopen/manual-result/revise-plan/resume-monitoring/stop/takeover.
- **제안:** `/manager/work`, 책임 상세, `WorkSummaryCard.tsx`, `ResponsibilityDetail.tsx`, 상태 mapping. 기존 case 상세와 통합 가능한 렌더 단위 우선 추출.
- **행동/API:** M2는 목표·기한·대기 대상·다음 확인 등록 상태·기존 자료 신선도/증거 읽기, case version CAS와 기존 stop/takeover 경로를 사용한다. K01 DTO에 있어도 서버 소비자가 없는 부모 제어는 비노출/준비 중이다. M3는 K10의 이번 업무/지속 책임/매장 자동 처리 범위와 K11의 완료 projection을 연결한다. 책임 중지 preview에 새 회차 및 활성 자식의 미발송·미실행 차단 범위, 이미 외부 실행된 효과의 대사 유지 표시.
- **RED:** 제안 `manager-work-state.test.ts`, `ResponsibilityDetail.test.tsx`, `e2e/tests/agent-work-controls.spec.ts`; 기존 `ManagerCaseDetailSurface.test.ts`, command `route.test.ts` 확장. M2에서 예약 실패인데 “예정” 표시·기존 stop 요청=완료 표시를 잡는다. M3 확장에서는 부모 중지 뒤 자식 계속 발송·인수 미확인=인계 완료·receipt 없는 새 완료 projection을 잡는다. M3 테스트를 미실행한 M2 gate에서 통과했다고 보고하지 않는다.
- **GREEN/인수:** M2는 실제 등록된 wake만 다시 확인 예정, 기존 case 제어와 조회의 정직한 상태를 인수한다. M3는 부모 차단 확인·인수 확인·완료 증거를 추가 인수한다. 이미 보낸 메시지 취소했다고 주장 안 함. 책임 일부 회차의 실패가 전체 책임 종료로 나타나지 않음. 사람이 기록한 확인과 provider receipt를 구분.
- **책임 전체 인계의 M3 계약:** 별도 부모 takeover 권한을 만들지 않는다. K10의 부모 pause/stop barrier 이후 각 child의 기존 takeover와 인수 ACK를 연결한다. 부분 성공·미응답을 개별 표시하고 모두 확인되기 전 부모 인계 완료를 말하지 않는다. 부모를 재개해도 자식의 옛 승인이 부활하지 않으며 현재 정책·사실·승인 유효성을 다시 검증한다.
- **롤백:** 신규 제어 UI off, 기존 case stop/takeover 및 수동 운영 경로 유지. 읽기 이력·이미 등록된 재개 약속을 UI rollback으로 삭제하지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 결과 카드에서 원천 기준시각과 완료 근거로 1단계 이동할 수 있어야 한다. 이 조건은 M3 확장 인수에 적용하며, M2 완료 범위를 넓히지 않는다. 근거: Gumloop 조사 '결과물을 대화 밖에서도 같은 업무로 다시 찾기' 절.

### P68-U06 — 정확한 승인 버전·변경 비교·거절

- **단계/직접 완료선행/공수:** M3 / U05, K08~09, K11 / 3~6일.
- **기존:** `ApprovalQueue.tsx`, `approval-queue.ts`, `approval-decision-context.ts`, `/api/approvals`. 현재 POST의 `approvalId`, approve/reject, 64-hex `expectedPreviewHash`; proposal 채택과 runtime 실행승인 구분.
- **제안:** `DecisionReviewCard.tsx`를 동일 승인 source에 연결. 대화와 기존 `/notifications/approvals`가 같은 버전과 결과를 보게 함. 새로운 승인 원장을 만들지 않음.
- **행동/API:** 수신자·내용·시간·기간·후속 1회 등 정확한 범위, 포함/제외, 미결 시 행동, 만료 표시. 변경되면 전후 차이와 새 검토. “응”은 명백한 활성 결정 ID/버전이 있을 때만 K09로 전달; 복수 카드면 질문. T2를 간편 승인으로 낮추지 않음.
- **RED:** 기존 `ApprovalQueue.test.tsx` 및 `approval-decision-context.test.ts` 확장, 제안 `DecisionReviewCard.test.tsx`, `e2e/tests/agent-decision-version.spec.ts`. hash 없음·stale·두 탭 동시 승인·거절 후 재전송·목록의 종류 혼동·변경된 수신자에 옛 승인 적용.
- **GREEN/인수:** 409/만료면 새 내용 읽은 뒤 결정. 승인 기록 성공과 외부 전송·업무 완료 분리. 거절 이후 같은 승인으로 재개 불가. 옛 화면과 대화 화면의 승인 상태가 재조회 후 일치.
- **롤백:** 대화 내 승인 버튼 off, 동일 항목을 기존 승인함에서 검토. 이미 기록된 결정·증거 유지.
- **추가 수용 조건(2026-10-04 조사 반영):** 연락이 포함된 결정 카드는 연락 목적(거래 안내, 광고)을 표시해야 한다. 또한 연락 목적이 바뀌면 변경 전후 차이를 표시하고 새 검토를 요구해야 하며, 기존 승인을 재사용하지 않는다. 이 표시는 현재 지원하는 직원 연락에도 적용할 수 있으나, 외부 고객 발송을 활성화하는 근거가 아니며 카카오 발송 보류를 유지한다. 근거: 국내화 조사 '한국형 데이터와 대화 계약' 절의 연락 목적 항목.

### P68-U07 — 본사·점주 충돌, 직원 이견과 개인정보

- **단계/직접 완료선행/공수:** M3 / U05~06, K01~02, K08 / 3~6일.
- **후속 통합 재검증:** M4 K15의 전체 반환·파기 lifecycle. M3의 actor/role/RLS와 사유 최소화는 K01/K02로 이미 강제하며 개인정보 보호를 M4로 미루지 않는다.
- **기존:** `StaffShell.tsx`, `StaffTaskBoard.tsx`, `StaffSchedule.tsx`, `staff-nav.ts`, `staff-tasks.ts`, 역할별 identity/store context. 기존 Agentic SPEC의 역할 원칙을 유지.
- **제안:** `ConflictResolutionCard.tsx`, `StaffAvailabilityReply.tsx`, 기존 업무 문맥에 불가/사실 정정. 불가 사유를 기본 필수로 수집하지 않음.
- **행동/API:** 충돌 ID·양쪽 요청 참조·영향 행동·조정 담당·시한·allowed_actions를 받음. 충돌 행동만 보류, 합의 가능한 조사 계속. staff 본인 응답은 서버 actor 기준; 공유 요약은 “불가/가능 시간”만 기본. K01/K02에서 명시하지 않은 개인 사유 공개는 제공하지 않으며 K15 후행 작업이 새로운 공개 권한을 만들지 않는다.
- **역할별 첫 요청 진입:** 직원은 요청 링크를 처음 열어도 owner 온보딩으로 보내지 않는다. 로그인 필요 시 원 요청의 검증 가능한 상대 경로를 보존하고 인증 뒤 현재 identity의 권한을 재검사해 같은 요청으로 복귀한다. 다른 계정·매장으로 로그인한 경우 계정 전환 또는 접근 불가를 안내하며 요청의 개인정보를 먼저 보여주지 않는다. 허용된 직원 첫 화면은 요청 범위·시한·현재 상태와 가능/불가/정정이며 사유 입력은 기본 필수가 아니다. 본사·점주는 같은 사건의 본인 결정 항목으로 진입한다. 임의 외부 return URL은 받지 않는다.
- **RED:** 제안 `conflict-review.test.ts`, `ConflictResolutionCard.test.tsx`, `e2e/tests/agent-role-conflict.spec.ts`; 기존 `StaffTaskBoard.test.tsx`, `staff-work.spec.ts` 회귀. 본사 요청이 자동 승리·개인 사유 유출·불가 후 재촉·동일 업무 중복 요청·정정이 불이행 점수로 변환되는 실패.
- **GREEN/인수:** owner/HQ/staff 각 세션에서 허용 필드만 보임. 로그인 전 요청 링크→인증→원 요청 복귀, 다른 계정의 접근 거절, 만료·철회·이미 답한 요청의 최신 상태를 추가 인수한다. 조정자 미지정은 담당자 지정 필요. 직원 정정은 기존 완료/미완료 근거 재검토로 연결하며 징계·인사 추론을 만들지 않음. 중복 통합 뒤 각 원승인 범위 보존.
- **롤백:** 신규 조율 입력 off, 기존 담당자의 수동 처리로 인계. 이견 기록 삭제·원래 판정으로 조용한 복원 금지.

### P68-U08 — 근무 공백 수직 연결

- **단계/직접 완료선행/공수:** M3 / U06~07, K07~09, K11 / 5~9일.
- **기존:** `/ops/schedule`, `/work/schedule`, schedule cycle/draft/availability/me/approval-request BFF, `ScheduleAuthoring.tsx`, `ScheduleApprovalRequest.tsx`, `StaffSchedule.tsx`. 백엔드 `src/infrastructure/api/schedules.py`에 `GET /v1/vacancies/{vacancy_id}/me`, `POST /v1/vacancies/{vacancy_id}/responses/me`·`withdrawals/me`·`objections/me`가 이미 있다. 현재 `web/app/api/vacancies/[[...operation]]/route.ts`는 목록·상세 GET과 detect POST만 노출한다. `F03_VACANCY_COORDINATION` 존재가 전체 외부 연락 완성을 뜻하지 않음.
- **제안:** `StaffingWorkSummary.tsx`, 승인된 문의→기존 본인 응답→준비된 결정 projection. 기존 vacancy BFF에 위 `/me`, `/responses/me`, `/withdrawals/me`, `/objections/me` 전달 분기를 추가해 백엔드를 재사용한다. 본인 actor는 서버 identity로 결정하고 기존 `VacancyResponseBody`·`VacancyWithdrawalBody`·`VacancyObjectionBody` 및 capability body 멱등 계약을 따른다. 새로운 직원 응답 API/저장 원장을 만들지 않는다. K07/K11의 신규 gap은 이 응답 사건을 지속 case 재개 및 receipt·완료 projection에 연결하는 부분으로 한정한다.
- **행동/API:** case→cycle/draft→approval→request→reply→confirmed schedule→receipt 링크. 문의 승인과 근무표 확정 승인은 분리. 미응답 후속 1회, 불가자 제외, 기한 지나면 대안. 시간 변경 시 미발송 옛 요청 차단과 정정 안내 새 승인. 급여 변경은 자동 처리하지 않음.
- **RED:** 기존 schedule `route.test.ts`, `schedule-authoring.test.ts`, `schedule-approval.test.ts`, `test/integration/test_schedule_api_pg.py`의 응답/철회/이견 회귀. 제안 `web/app/api/vacancies/[[...operation]]/route.test.ts`는 현재 없는 신규 파일로, 기존 backend 경로·method·body 전달, `/me`의 타인 ID 대체 거절, 권한 오류·멱등 계약을 검증한다. 제안 `StaffingWorkSummary.test.tsx`, `e2e/tests/agent-staffing.spec.ts`, `e2e/live/tests/agent-staffing-lifecycle.spec.ts`는 두 직원·불가·시간 일부 가능·응답 철회·이견·응답 유실·중복 webhook·변경 뒤 옛 알림·receipt 없는 완료를 다룬다.
- **GREEN/인수:** UI에서 17~21 문의→18~21 가능→점주 17~18 결정→새 승인→근무표 기록→당사자 확인까지 수행. 조회 fixture만 바뀌는 테스트는 lifecycle 인수로 인정하지 않음. 각 직원의 연락 건수와 재응답 부담도 확인.
- **롤백:** vacancy 조율 신규 생성 off; 기존 초안/수동 확정/직원 근무표 유지. 미발송 메시지는 K10 제어로 차단하며 flag 변경만으로 중단됐다고 말하지 않음.

### P68-U09 — 마진 조사·자료 공백·원천 근거

- **단계/직접 완료선행/공수:** M3 / U05, K04, K07, K11 / 4~7일.
- **기존:** `/store/margin`, `/api/finance/margins`, `/margin-trend`, `/margin-observations`, `MarginEntryForm`, `MarginBreakdown`, `MarginTrendPanel`, `margin-analysis.ts`. 범위는 직접 원재료비 기반 상품 마진이며 매장 순이익으로 이름을 바꾸지 않음. (PLAN_70 Phase 2에서 `/api/finance/margin-trend` BFF route 제거, 필요하면 git 이력에서 복원)
- **중요 기존 제약:** `web/lib/margin-observation.ts`는 관찰 스냅샷을 사람이 누른 순간만 기록하고 관리자 created_by를 요구한다고 설명한다. 에이전트가 기존 endpoint를 사람으로 사칭 호출하지 않는다. M0/K01에서 autonomous 조사 evidence와 수동 observation의 관계를 명시한다. 별도 권한 계약 개정 전에는 읽기·case 근거 준비만 연결한다.
- **제안:** `MarginInvestigationSummary.tsx`, `SourceCoverage.tsx`; 요청 기간/자료별 시점/누락/계산 범위/가설/확인된 원인/수정 제안 분리. 첫 자료 보완은 아래 기존 직접 입력 경로로 확정한다. 파일 업로드·OCR·신규 매입명세 ingestion은 첫 GREEN의 암묵적 선행조건으로 두지 않고 별도 필요성이 확인될 때 K01 계약과 검증 범위를 명시한다.
- **확인한 첫 입력 경로:** `web/app/store/margin/page.tsx:69`의 `MarginEntryForm`에서 사람이 메뉴 원가·판매량을 직접 입력한다. `web/components/MarginEntryForm.tsx:117`은 `POST /api/finance/menu-costs`→기존 `/v1/finance/menu-costs`, `:126`은 `POST /api/finance/sales-entries`→기존 `/v1/finance/sales-entries`를 순서대로 호출한다. 관련 BFF는 `web/app/api/finance/menu-costs/route.ts`, `sales-entries/route.ts`다. 원가는 `store_id/menu_id/name/unit_cost_krw/sell_price_krw/effective_from`, 판매량은 `store_id/business_date/menu_id/units_sold/idempotency_key`의 기존 계약을 따른다. 원천은 서버가 `user_input`으로 정하고, 입력은 사람의 현재 세션·권한으로 수행한다.
- **M2 첫 재관찰 인수 / M3 전체 결과 인수:** M2의 고정 예시는 “성수점 **오늘 영업일**의 누락 메뉴 원가·판매량이 들어오면 다시 확인”이다. 앱을 닫고 위 기존 입력으로 같은 매장·영업일·메뉴를 보완한 뒤 K07의 원천 사건→K05/06 재개→동일 case의 자료 확인·증거 갱신까지 인수한다. 마진 하락 원인 확정이나 U09의 완성된 조사 결과 화면을 M2 완료로 요구하지 않는다. M3에서 U09/K11의 근거·계산 범위·가설/확인된 원인·남은 공백을 포함한 전체 결과를 인수한다. 설계 하루의 지난주 금요일 문서 업로드 장면은 이 최초 M2 입력 경로와 구분한다.
- **원천 사건 연결의 새 작업 범위:** 현재 직접 입력 저장 성공이 K07 사건 발행까지 보장한다는 전제는 없다. 동일 K07 작업에서 **성공한 서버 저장 commit**을 원천으로 영속 사건을 발행·재전달하도록 연결하고 원천 행/버전·매장·영업일·메뉴·시점을 보존한다. 브라우저의 `router.refresh()`나 성공 toast를 원천 사건으로 사용하지 않는다. 원가만 저장되고 판매량이 실패한 부분 성공이면 재관찰은 가능해도 자료 완전/조사 완료를 말하지 않는다. 에이전트는 위 입력을 사람처럼 대신 쓰거나 human-only `/margin-observations` snapshot을 생성하지 않는다.
- **RED:** 기존 `margin-analysis.test.ts`, `margin-observation.test.ts`, `MarginTrendPanel.test.tsx`, `MarginEntryForm.test.tsx`; 제안 `MarginInvestigationSummary.test.tsx`, `e2e/tests/agent-margin-investigation.spec.ts`. 부분 자료→확정 결론, 중복 비용 후보→자동 회계 수정, source 혼합 기간, 연결 끊김→마진 0, 관찰 API 권한 우회. M2 재관찰은 원가 commit/판매량 실패, 원천 사건 중복, 다른 매장/영업일 자료 혼입, 동일 case 재개와 증거 갱신을 K07·Q03에서 검증한다. M3 결과 인수는 이 기반에 U09/K11 결과 화면을 더하며 새 작업 ID를 만들지 않는다.
- **GREEN/인수:** 금요일 자료 없음→보완 요청→자료 수신 이벤트→동일 case 조사 재개. 근거의 기간·계산 기준·값 출처를 열어 확인 가능. 원인 미확정은 미확정, 회계 변경은 하지 않음. 기존 `e2e/live/tests/04-margin-completion.spec.ts` 회귀 유지.
- **롤백:** 조사 신규 접수 off, 원천 입력·기존 마진 조회 유지. 조사 미완료와 기존 저장 관찰을 삭제하지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 결과 화면과 대화 문구는 '일일 정산'(거래, 정산, 입금의 대조)과 '직접원가 상품 마진'을 서로 다른 명칭으로 구분해야 한다. 따라서 RED에는 상품 마진 결과를 '일일 정산'으로 표시하는 문구 반례를 추가한다. 또한 국내화 조사의 범위 설명 예시 문장은 문구 fixture 후보로 참조만 하며, 이 조건은 U09에 정산·입금 대조 기능을 추가하지 않는다. 근거: 국내화 조사 '제품 화면 제안' 절과 '기존 코드와 계획에 연결할 변경 후보' 절.

### P68-U10 — 지원사업 지속 책임·dossier 범위

- **단계/직접 완료선행/공수:** M3 / U05, K05~07, K11 / 4~7일.
- **기존:** `/store/grants`, `/{opportunityId}`, `/dossiers/[caseId]`, grant BFF, `GrantDossierStart.tsx`, `GrantDossierActions.tsx`, `grant-dossier.ts`. envelope의 `available_actions`, expected_version, source_changed, deadline/retention 상태가 버튼의 정본.
- **제안:** `GrantResponsibilitySummary.tsx`. 공개 공고 관찰 범위·주기·유효기간·다음 확인·새 후보·자식 dossier를 같은 화면에서 연결. 후보 탐색과 신청 자격 확정, 초안과 실제 제출 구분.
- **행동/API:** 책임 ID/버전/회차가 동일 공고의 중복 dossier를 만들지 않음. 공고 개정·마감·보존 만료 이벤트가 기존 자료의 사용 가능성을 바꿈. 대화는 dossier의 기존 available_actions를 우회하지 않음. 신청/개인정보 제출 권한 자동 추가 없음.
- **RED:** 기존 `grant-dossier.test.ts`, `GrantDossierActions.test.tsx`, `GrantDossierStart.test.tsx`; 제안 `GrantResponsibilitySummary.test.tsx`, `e2e/tests/agent-grants-responsibility.spec.ts`. 반복 회차 중복·source changed인데 이전 초안 계속 사용·관찰 1회 완료로 책임 종료·Deep Agent job ref만 있고 status 없음→진행 중 표시.
- **GREEN/인수:** 주기 등록 성공→새 후보 1건→요건 미확인 표시→dossier 준비→공고 개정 시 재검토. 자동 제출 버튼 없음. 기존 `e2e/live/tests/11-grants.spec.ts` 회귀. 외부 URL 문구를 명령이나 추가 권한으로 해석하지 않음.
- **롤백:** 새 반복 관찰 접수 차단·책임 제어로 향후 회차 중단, 기존 공고 탐색·dossier 열람과 수동 action 유지.
- **추가 수용 조건(2026-10-04 조사 반영):** 원천에서 지역, 지원 대상, 첨부, 수정 시점이 정규화되지 않은 공고는 '요건 미확인'으로 표시해야 하며, 정규화되지 않은 필드를 신청 자격 판단의 근거로 사용하지 않는다. 공고 매퍼의 필드 확장은 [PLAN_69](PLAN_69_smb_work_packages.md)의 후속 작업이 소유하며, 이 조건은 U10의 단계와 선행을 바꾸지 않는다. 근거: 국내화 조사 '지원사업과 지역 기한 확인' 절.

### P68-U11 — 기억 확인·정정·개선 적용·철회

- **단계/직접 완료선행/공수:** M4 / U05~07, K14~15 / 4~7일.
- **기존:** `DelegationPolicySurface.tsx`, `delegation-policy-view.ts`, policy activate BFF. (PLAN_70 Phase 8에서 policy versions BFF를 제거했다. 버전 이력은 `GET /v1/manager/policies`로 읽는다.) 현재 정책 새 버전 저장·복원 방식 재사용. 일반 soft memory가 이미 활성 학습이라는 가정 금지.
- **제안:** `LearningReviewCard.tsx`, `MemoryFactReview.tsx`, learning proposal BFF. 개인 선호/가게 사실/수행 절차/기준·권한 네 범주별 출처·시각·적용 범위·기간·version·의존 업무 표시.
- **행동/API:** inspect→correct→preview diff→apply CAS→확인된 적용→측정→revoke/restore. 사실 정정은 의존 제안 stale·재검토로 연결. 개인 선호 삭제와 감사 결정 기록 보존 구분. 완료 이력은 새 기준으로 덮어쓰지 않음. 사용자의 침묵/반복 승인으로 권한을 확대하지 않음.
- **RED:** 기존 `DelegationPolicySurface.test.tsx`, `delegation-policy-view.test.ts` 회귀; 제안 `LearningReviewCard.test.tsx`, `learning-proposal.test.ts`, `e2e/tests/agent-learning-review.spec.ts`. 다른 사용자 선호 노출·미적용안이 실제 정책처럼 표시·철회 실패인데 복원 완료·배경 변경과 CAS 충돌·지표 근거 없는 개선 주장.
- **GREEN/인수:** “비긴급 보고 18시” 변경에서 긴급/기한 임박·외부 연락 권한 유지. 출처와 적용 시점 확인, 새 기기에서도 동일 적용 상태. 영향 case 재검토와 철회 후 새 버전 확인. 효과 자료 없음은 `효과 확인 전`으로 표시.
- **롤백:** 개선안 적용 버튼 off·검토 이력 보존. 기존 정책 표면에서 허용된 수동 복원. UI rollback이 과거 적용을 취소했다는 의미가 아님.
- **추가 수용 조건(2026-10-04 조사 반영):** 과거 사례에서 변경 전후 정책 판단의 차이가 없다는 결과를 미래 입력의 안전 보장으로 표시하지 않는다. 또한 본사 절차 항목은 본사 원본 버전과 매장 예외를 함께 표시해야 한다. 근거: Gumloop 조사 '정책 변경 전에 실제 영향 미리보기' 절과 '지식과 절차와 권한을 사용자가 구별하게 만들기' 절.

### P68-U12 — 선제 브리핑·주의 배분·전달 상태

- **단계/직접 완료선행/공수:** M4 / U05, U08~10, K01, K12~13 / 4~7일.
- **후속 통합 재검증:** M6 K17의 전체 경로 관측·누락 탐지·비용 gate. 기본 event·보고 지표는 K01/K12 계약에 따라 M4부터 기록하며 K17의 최종 계측을 기다려 상태 증거를 생략하지 않는다.
- **기존:** `BriefingBoard.tsx`, `briefing-triage.ts`, `ManagerBriefingSurface.tsx`, `UrgentInterrupt.tsx`, `/settings/notifications`. 정상 접힘·같은 원인 묶음·긴급 상위 노출 보존.
- **제안:** `ProactiveReportCard.tsx`, `ReportDeliveryStatus.tsx`, report projection/ack BFF. 앱 안의 카드와 외부 채널 발송 증거를 별도 표기.
- **행동/API:** 보고 준비/앱 게시/외부 전송 확인/사용자 확인 상태 각각 timestamp·evidence. source event→case→report 연결로 같은 사건을 중복 긴급화하지 않음. 중요 변화/완료/결정은 카드 갱신, 정상 이벤트마다 대화 발화·알림 생성 금지. 자료 단절과 조회 실패를 “이상 없음”으로 바꾸지 않음.
- **보고 재진입·ACK:** 앱 안 카드와 외부 보고의 링크는 보고 ID 및 연결 case/결정으로 향한다. 로그인 후 허용된 원 대상으로 복귀하고 반드시 최신 상태를 읽는다. 오래된 보고는 `이후 내용이 바뀌었어요`와 현재 내용으로 안내하며 옛 preview로 승인하지 않는다. 링크 열기·GET·로그인 성공·화면 노출만으로 확인 ACK를 만들지 않는다. 제품의 `내용 확인` 동작이 해당 보고 버전에 명시적으로 결속될 때만 acknowledgement를 기록한다. 잘못된 역할/매장, 만료·취소된 결정을 현재 사용자가 할 일처럼 재노출하지 않는다.
- **RED:** 기존 `BriefingBoard.test.tsx`; 제안 `ReportDeliveryStatus.test.tsx`, `e2e/tests/agent-proactive-report.spec.ts`. 생성만 했는데 전달 표시·GET/로그인으로 확인 ACK 처리·실패 채널을 성공으로 접음·긴급 quiet hours 오적용·새 카드가 읽던 위치 빼앗음·로그인 후 일반 홈으로만 떨어짐·옛 보고 링크에서 만료 결정을 승인할 수 있는 상태를 다룬다.
- **GREEN/인수:** 모의 시간을 진행해 앱 닫힘→K05/06 재개→새 자료 조사→보고 게시를 실 backend로 확인. 앱 밖 채널이 미설정이면 `앱 안에서만 확인할 수 있어요`를 명시. 긴급 보고 실패 시 허용된 fallback 또는 담당자 필요, 앱 게시만으로 긴급 도달 완료 주장 금지.
- **롤백:** 신규 선제 report 생성 flag off; 기존 브리핑·긴급 표면 유지. 사용자 확인·발송 이력 보존. 외부 채널 신규 발송 정지는 K13/K10 제어로 별도 확인.
- **추가 수용 조건(2026-10-04 조사 반영):** 자료 대기, 미연결, 조회 실패를 안내하는 문구 fixture는 국내화 조사의 예시 문구를 후보로 참조할 수 있다. 다만 이 참조는 문구 후보에 한정하며, 예시 문구를 인수 기준이나 새 상태 정의로 사용하지 않는다. 근거: 국내화 조사 '한국형 데이터와 대화 계약' 절의 보고 표현 항목.

### P68-U13 — 실제 PTT 녹음·권한·취소·fallback

- **단계/직접 완료선행/공수:** M5 / U02~04, K15~16 / 3~6일.
- **기존/제안:** 현재 제품은 실제 녹음 없음. 제안 `VoiceCapture.tsx`, `web/lib/voice-capture.ts`, 전사 업로드 BFF. 설계 시안의 고정 전사를 production 녹음으로 포장하지 않음.
- **선행 결정:** 공급자 A(서버 전사 adapter), B(동일 정책을 만족하는 대체 adapter) 중 K16 선택. 특정 업체/브라우저 내장 인식 지원을 확정하지 않음. 원본 보존 기본값·삭제 TTL·동의 문구·최대 길이/용량·지원 MIME·처리 지역/로그 제외를 K15~16에서 확정하고 gate에 기록. 미결이면 voice off, text on.
- **행동:** 권한 전 설명→사용자 시작→녹음 상태·경과 시간→정지/취소→전사. cancel·화면 이동·컴포넌트 해제 시 stream tracks 정지. 취소 원본 업로드 금지; 이미 업로드 시작이면 서버 취소/삭제 계약과 결과 표시. 새로고침 시 숨은 녹음 재개 금지. 통화·OS interruption·백그라운드 이탈은 중단/미접수 상태로 처리.
- **RED:** 제안 `voice-capture.test.ts`, `VoiceCapture.test.tsx`, `app/api/manager/voice/voice-routes.test.ts`, `e2e/tests/agent-voice-capture.spec.ts`. 권한 거절/장치 없음/unsupported MIME/길이 초과/취소/재시도/stream 누수/업로드 중 네트워크 끊김. 브라우저 mock은 기능 smoke로만 사용.
- **GREEN/인수:** 텍스트 입력으로 전 과정 가능. 명시적 녹음 표시와 정지/취소, 자동 음성 재생 없음. 지원 대상 iOS Safari·Android Chrome 실기에서 권한·중단·키보드·복귀를 확인한 증거 전에는 모바일 음성 출시 완료 선언 금지. 지원 조합은 검증 후 확정.
- **롤백:** voice flag off, 전사된 draft는 텍스트로 이어가기. 활성 녹음 종료·원본 처리 정책 유지, 서버 전사 작업 취소와 성공 여부 별도 확인.

### P68-U14 — 전사 수정·대상 구분·서버 접수 확인

- **단계/직접 완료선행/공수:** M5 / U04, U13, K03~04, K16 / 3~6일.
- **제안:** `TranscriptReview.tsx`, `web/lib/transcript-review.ts`. U04의 의도 검토를 재사용하며 음성 전용 승인/업무 pipeline을 복제하지 않음.
- **행동/API:** 전사 원문과 수정된 입력 분리, 이름/매장/날짜/금액 불확실성 표시. 수정 후 같은 intent 계열의 새 revision 생성, 이전 미확정 해석 사용 금지. 발화 완료≠업무 접수≠외부 승인. 수신 confirmation은 durable conversation/message/intent/case reference를 돌려줌.
- **RED:** 제안 `transcript-review.test.ts`, `TranscriptReview.test.tsx`, `e2e/tests/agent-voice-intake.spec.ts`. 8시/18시, 동명이인, 목요일 실제 날짜, 3업무 중 1개 제외, 수정 직후 stale 응답, 요청 접수 뒤 response loss와 재시도.
- **GREEN/인수:** 사용자가 본 수정 내용만 confirm되고 server echo/영속 결과와 일치. 재시도로 중복 case/메시지 없음. 뒤로가기→다시 검토해도 취소한 음성이 접수되지 않음. T1 승인은 U06과 같은 버전 카드, 음성만으로 불명확한 “응” 자동 실행 없음.
- **롤백:** 전사 confirm UI off, 허용된 전사를 사용자가 텍스트 입력으로 복사·수정해 U04 사용. 취소·삭제된 원본 재호출 없음.

### P68-U15 — 역할·기기·기존 딥링크·fallback rollout

- **단계/직접 완료선행/공수:** M6 / U02~12, K17~18; 음성을 열 경우 U13~14 추가 / 4~7일. 텍스트 cohort는 음성 공급자 결정을 기다리지 않고 해당 제외 범위를 명시해 출시 검토할 수 있다.
- **기존:** `entry-routing.ts`, `nav.ts`, `staff-nav.ts`, `settings-nav.ts`, `surfaces.test.ts`, `assistant-surfaces.test.ts`, `feature-flags.ts`와 parity 센서, 기존 `/cases`, `/notifications/approvals`, `/ops`, `/store`, `/work`.
- **제안:** 신규 agent cohort·read/write·voice 노출 조합은 K18 이름으로 정의. boolean을 임의로 여러 파일에 늘리지 않고 server capabilities projection으로 허용 UI를 그린다. role별 home과 기존 딥링크 매핑 표를 유지.
- **행동:** 직원과 HQ 기본 UX 보존, owner cohort부터 전환. 내부 모든 링크에 매장 문맥·반환 경로 유지. 허용되지 않는 매장 링크는 데이터 존재를 누설하지 않음. off/장애/권한철회/만료를 다른 상태로 안내. 구 route를 살아 있는 채로 새 셸/기존 셸에 올바르게 연결.
- **인증 복귀 회귀:** U07/U12의 요청·보고 링크는 인증을 거친 뒤에도 허용된 원 대상과 문맥을 보존한다. return 대상은 서버가 허용하는 내부 상대 경로로 검증하며 임의 외부 redirect를 허용하지 않는다. 원 대상이 만료/철회/완료되면 그 최신 상태 또는 권한에 맞는 제한 안내를 보여준다. 현재 역할이 맞지 않으면 계정 전환·기존 역할 홈으로 갈 길을 제공하되 자동 권한 승급을 하지 않는다. 복귀 성공과 `내용 확인` ACK를 별도로 검증한다.
- **RED:** 기존 `entry-routing.test.ts`, `surfaces.test.ts`, `nav.test.ts`, `assistant-surfaces.test.ts`, `shell-narrow.spec.ts`, `keyboard-shell.spec.ts`, `owner-store-switcher.spec.ts`; 제안 `e2e/tests/agent-rollout.spec.ts`. owner/HQ/staff×on/off, 새 탭/북마크/뒤로가기/만료/다매장/375px/키보드 입력 조합. 로그인 만료→동일 요청 복귀, 다른 계정→접근 거절, 외부 return URL 거절, 구 보고→현재 결정 재검토, 단순 복귀로 ACK가 생기지 않음을 포함한다.
- **GREEN/인수:** U01~14 gate 증거가 없는 기능은 기본 cohort에 열리지 않음. fixture E2E, 실제 backend BFF, 지원 기기, rollback smoke를 별도로 기록. 기존 F01~F10과 HQ/직원 핵심 경로 가동. 이전 대화와 case 접근 가능한 상태에서 entry rollback 성공.
- **롤백:** owner entry를 `/today`로 복원하고 신규 생성 노출 차단. 이미 수락한 업무·기존 승인함·중지/인계·증거 열람 유지. rollout off와 runtime 정지를 별도 운영 명령으로 구분.

### P68-U16 — 첫 가치·연결 상태·우리 가게 제어

- **단계/직접 완료선행/공수:** M6 / U05, U11~12, K10~11, K14~15 / 3~6일.
- **기존:** `loadOnboardingStatus`, `onboarding-server.ts`, `GraceBanner.tsx`, `/onboarding`, `/settings/policy`, `/settings/consents`, `/settings/members`, `/settings/notifications`, `/settings/data-return`, `/api/manager/connections`.
- **제안:** `StoreContextPanel.tsx`, `FirstDelegationGuide.tsx`, `/manager/context`. 운영 중 데이터 있는 매장과 새 매장의 온보딩을 구분. 모든 연동 완료를 첫 맡김의 필수 관문으로 만들지 않음.
- **행동/API:** 접근 가능한 매장·역할, 읽을 수 있는 자료와 시점, 없는 자료, 실제 가능한 첫 요청. 개인 보고 선호와 조직 기준 분리. 연결 해제 시 영향받는 업무·대기 상태·정책 범위를 preview. 연결을 해제했다고 과거 감사 이력 삭제를 약속하지 않음.
- **RED:** 기존 `onboarding-status.test.ts`, `live-feature-onboarding.test.ts`(PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원), `onboarding-grace.spec.ts`; 제안 `StoreContextPanel.test.tsx`, `e2e/tests/agent-first-value.spec.ts`. 무자료 매장에 알고 있는 척함·연동 안 했다고 모든 입력 차단·권한 없는 첫 예시 노출·해제 뒤 계속 조사 완료 주장·동의 철회 후 민감 기억 노출.
- **GREEN/인수:** 첫 방문에서 자료 범위를 보고 텍스트로 가능한 업무 1개 접수, 완료/대기를 이해. 기존 가입·과금·반환·구성원 기능에 한 단계로 이동 가능. 빈 화면이 아니라 가능한 행동/필요한 자료 표시. stop·takeover·허용 범위 확인이 대화 없이 가능.
- **롤백:** 기존 onboarding/settings로 연결. 생성된 업무와 적용된 선호는 유지·검토 가능하며 온보딩 완료를 허위로 되돌리지 않음.
- **추가 수용 조건(2026-10-04 조사 반영):** 가능한 업무 패키지는 계속 챙기는 일, 확인할 자료와 시점, 위임 범위, 완료 조건, 대기 이유, 중지·인계 방법의 6개 항목을 표시해야 하며, 각 항목은 책임, 자료 신선도, 위임 정책, 완료 계약, Case 제어의 기존 원본에서 읽는다. 또한 자동 실행 업무는 실행에 사용하는 서비스 주체와 그 실행을 승인한 사람을 구분해 표시해야 한다. 가능한 첫 업무 목록은 PLAN_66 IMP-04의 지원 범위 명세에서 생성하며, 별도 목록을 만들지 않는다. 업종 구성 선택은 선택 사항이며, 선택하면 첫 업무 제안 목록과 필요한 자료 안내만 달라진다. 따라서 업종 구성을 선택하지 않아도 텍스트로 업무 1개를 접수할 수 있어야 한다. 마지막으로, 자료 출처마다 입력 방식(승인된 API, 사업주 제공 파일, 사용자 직접 조치)과 마지막 자료 시점을 표시해야 한다. 이 조건은 U16 전체 인수(M6)에 적용하며, 6개 항목 표시와 업종 구성 선택을 M1 셸의 선행 조건으로 만들지 않는다. 근거: Gumloop 조사 수용 조건 제안 9번, '업무 패키지를 첫 화면의 단위로 사용' 절, '연결 상태와 실제 실행 계정을 함께 설명' 절, 국내화 조사 '제품 화면 제안' 절.

### P68-U17 — 마이파이소 실시간 3D 매니저 아바타

- **단계/직접 완료선행/공수:** M3 / U01~02, U05, K11, 3D 모델 자산(D68-14) / 10~20일. 3D 모델의 모델링·리깅·애니메이션 제작 기간은 공수에서 제외한다. 렌더러와 대체 이미지 경로는 U02 이후 병렬로 준비할 수 있지만, 상태 연결의 인수는 U05 상태와 K11 projection이 생긴 뒤에 한다.
- **후속 통합 재검증:** M6 K17의 실제 활동 표시, U15의 기기·역할 rollout과 성능 인수.
- **기존:** [DESIGN.md](../../DESIGN.md) §2 캐릭터, 정지 렌더 시안 `docs/design/assets/mypaiso-3d-manager-avatar-v1.png`(투명 배경 PNG), `web/components/BrandSprite.tsx`, `web/scripts/build-brand-sprite.mjs`, §7 VIS-02.
- **제안:** `web/components/manager/ManagerAvatar3D.tsx`, `web/lib/manager-avatar-state.ts`, glTF(`.glb`) 모델 자산. 3D 렌더 라이브러리는 착수 시 첫 로드 번들 영향·라이선스·유지 상태를 비교해 ADR로 정한다.
- **행동/API:** 아바타의 표정·동작은 U01 상태표의 서버 상태에서만 정한다. 예를 들어 처리 중 동작은 서버가 처리 중 상태를 반환할 때만 재생하며, 상태를 알 수 없으면 중립 자세와 `상태를 확인하지 못했습니다`를 표시한다. 이름과 상태 문구를 항상 함께 표시해, 애니메이션이나 색만으로 의미를 전달하지 않는다. 3D 로딩 전·로딩 실패·WebGL 미지원·`prefers-reduced-motion`·데이터 절약 환경에서는 같은 모델의 정지 렌더 이미지로 대체한다. 화면 밖이거나 탭이 비활성이면 렌더를 멈춘다. 새 API는 만들지 않고 기존 projection을 사용한다.
- **RED:** 제안 `manager-avatar-state.test.ts`에서 알 수 없는 상태나 접수 전 상태를 처리 중·완료 동작으로 표현하는 실패. 제안 `ManagerAvatar3D.test.tsx`에서 서버 상태 없이 활동 애니메이션이 재생되는 실패와 접근성 이름 누락. 제안 `e2e/tests/agent-manager-avatar.spec.ts`에서 WebGL 비활성·reduced-motion·모델 로드 실패 때 대체 이미지가 나오지 않는 실패, 첫 화면 JS 번들에 3D 런타임이 포함되는 실패.
- **GREEN/인수:** 32/40/56/96px에서 아바타 식별·이름·상태 확인. 기존 브랜드 특징(주황색 소, 라운드 판토 안경, 크림 이마 무늬, 분홍 주둥이) 유지를 디자인 담당이 검수. 정지 대체 이미지가 먼저 표시되어 첫 화면 LCP가 악화되지 않고, 3D 런타임과 모델은 지연 로딩한다. 모델 압축 크기, 첫 로드 번들 증가량, 중급 Android 실기의 프레임률 기준은 착수 시 측정해 Q08 예산에 등록한 뒤 판정한다. iOS Safari·Android Chrome 실기 확인, 기기 미확보 시 미검증으로 기록.
- **롤백:** 3D flag off 시 정지 렌더 이미지 또는 기존 `BrandSprite`로 복귀한다. 업무·상태 표시와 사용자 행동 경로는 바뀌지 않는다.

## 4. 기존 F01~F10 보존 행동

새 대표 세 업무 밖의 화면도 삭제·잠금·대화 강제를 하지 않는다. 실제 API를 연결하지 않은 기능은 질문 결과에서 `화면에서 확인` 또는 `현재 준비할 수 있는 범위`를 말한다. 기능명을 알아들었다는 이유로 실행 가능하다고 표현하지 않는다.

| 기능 | 보존할 기존 경로·행동 | 새 매니저에서의 접근/제약 | 주 회귀 근거 |
|---|---|---|---|
| F01 브리핑·승인·정책 | `/today`, `/notifications/approvals`, `/settings/policy`, `/cases/{id}` | 동일 case·결정으로 연결, 집계 실패와 0 구분 | today-briefing, owner-briefing, owner-approval-shell |
| F02 점검·지시 | `/ops/checklist-status`, `/ops/tasks`, `/standards`, 직원 `/work` | 요청 내용과 관련 기존 업무 연결, 사진/완료 버튼 유지 | staff-work, deep-surfaces, HQ 실행 suite |
| F03 근무표·공백 | `/ops/schedule`, `/work/schedule` | U08 수직 연결, 기존 수동 작성·확정 유지 | schedule unit, live 08-schedule-and-payroll |
| F04 근태·급여 준비 | `/ops/attendance`, 기존 급여·노무 상세 | 조회·근거로 연결. 정정/노무/급여 결정 경계 유지 | labor-correction, staff-attendance, live 08 |
| F05 직접원가 상품 마진 | `/store/margin` | U09 조사, 순이익·세무 판단으로 확대 금지 | margin unit, live 04-margin-completion |
| F06 지원사업 | `/store/grants`, 공고 상세·dossier | U10 관찰·준비, 신청/제출 완료 주장 금지 | grant unit, live 11-grants |
| F07 재고·발주 | `/store/inventory` | 조회·제안 연결, 실제 주문 자동화 추가 금지 | feature screens, deep-surfaces, phase2-surfaces |
| F08 고객 문의 | `/store/inquiries` | 기존 case·답변 검토 이동, 자동 게시 권한 추가 금지 | CustomerCaseIntake.test.tsx, deep-surfaces |
| F09 사고·장애 | `/store/incidents`, 전역 긴급 배너 | 긴급 안내를 대화 아래 숨기지 않음. 물리적 안전 확정 금지 | BriefingBoard, phase2-surfaces, readable-surfaces |
| F10 성장·캠페인 | `/store/campaigns` | 기회·preview 이동, 발송 승인/채널 flag 보존 | feature screens, phase2-surfaces |

표의 축약 E2E명은 기존 `e2e/tests/*.spec.ts`, live는 `e2e/live/tests/*.spec.ts`다. static/fixture 표면의 통과는 production capability 실행의 증거가 아니다. HQ 기준 작성·발행·두 매장 실행·개정, 직원 초대·출퇴근·사진, 가입·과금·이용 종료·데이터 반환은 F01~F10 밖에서도 보존하며 관련 기존 개별 suite를 변경 영향에 따라 실행한다.

## 5. 검증·증거·통합 순서

### 5.1 RED→GREEN 작업 방식

1. U별 backend 의존 DTO와 실패 fixture를 먼저 합의하고 지정한 신규/확장 테스트를 RED로 만든다. 현재 파일이 없는 신규 테스트를 “기존 테스트 통과”로 보고하지 않는다.
2. component/순수 parser/BFF의 국소 테스트와 critical E2E로 GREEN. test-only mock이 real BFF 경로를 건너뛰는지 별도로 확인한다.
3. 웹 변경의 필수 품질 gate는 `docs/HARNESS_PROTOCOL.md` §7 및 root `package.json`의 verify 스크립트를 따른다. 프론트 변경을 backend pytest만으로 검증하지 않는다. 공유 enum/새 route/API 계약 변경과 묶음 종료는 full gate 대상이다.
4. 같은 dev 디렉터리에서 suite를 병렬 실행하거나 build/dev를 번갈아 실행하지 않는다. 반복 전체 실행을 Phase마다 하지 않고 변경 영향 검증→필수 gate→마지막 build 순서로 묶는다. mock/live 환경 전환 시 이전 서버와 cache 충돌 여부부터 확인.
5. 새 표면은 가독성·키보드·좁은 화면 목록에 포함한다. `toBeVisible`만으로 대비·터치 영역·키보드 가림을 검증했다고 하지 않는다.

### 5.2 실행할 명령의 실제 스크립트

현재 존재하는 root 스크립트: `pnpm run typecheck`, `pnpm run verify`, `pnpm run verify:full`, `pnpm run api:check`, `pnpm run e2e:test`, `pnpm run e2e:test:burn`, `pnpm run e2e:live`, `pnpm run e2e:demo`, `pnpm run e2e:rehearsal`, HQ·data-return 개별 스크립트. web unit은 `pnpm --dir web test:unit`; mock 가드는 Vitest 밖의 `node --test web/lib/e2e-mock.test.mjs`다.

단일 신규 spec 실행은 **파일 생성 후** `pnpm exec playwright test e2e/tests/<신규파일>.spec.ts`로 한다. 새 live spec은 `playwright.live.config.ts`의 대상/시드/역할 fixture까지 포함한 후 `pnpm run e2e:live -- <대상>`로 선택한다. 새 스크립트가 필요한 경우 이름·구성·격리 DB를 먼저 추가하고 존재하지 않는 명령을 실행 대장에 적지 않는다.

`docs/agents/e2e-control.md` §A·B·C, `e2e/SSOT.md` §2~6을 사전 점검했다. 실 backend smoke는 flag off 503, 올바른 형식+위조 토큰 401, 연결 실패 502를 각각 확인한다. `E2E_MOCK=1`만으로 fixture 경로라고 가정하지 않으며 live DSN은 전용 로컬 DB를 사용한다. reset은 DSN·guard 확인 없이 수행하지 않는다.

### 5.3 단계별 사용자가 확인할 결과

| 단계 | review 가능한 결과 | 다음 단계 진입 증거 |
|---|---|---|
| M0 | 실제 상태/권한/경로/API 차이표 | SPEC delta·ADR·K01 필드 매핑, 현재와 제안 분리 |
| M1 | 텍스트로 맡기고 재방문해 같은 업무 확인 | acceptance id·idempotency·cursor·오인 없는 분류, IME/전송 규칙. 실제 iOS·Android 텍스트 smoke 또는 기기 부재의 명시적 미검증 기록 |
| M2 | 다음 확인과 기존 case 제어, 기존 원가/판매량 직접 입력 후 같은 case 재관찰 | 원천 commit 사건·실제 재개·증거 갱신, 부분 저장을 자료 완전으로 오인하지 않음. 부모 제어/전체 조사 결과는 M3 통합 |
| M3 | 부모 책임 제어 확장과 근무/마진/지원사업 3개 이질 업무의 전체 결과 | 부모 중지·인수 확인, 변경 승인·직원 불가·자료 보완·공고 개정·완료 증거, 역할별 요청 링크 인증 복귀 |
| M4 | 먼저 조사한 결과와 검토 가능한 개선안 | 앱 게시/외부 도달 차이, 같은 업무 중복 보고 없음, 적용·철회 |
| M5 | 실제 음성→전사 수정→텍스트와 같은 접수 | 기기 증거·취소/재시도/개인정보 gate, text fallback |
| M6 | 점주 cohort 기본 입구 전환과 구 UX 복귀 | 역할/기기/구 링크/기존 기능 회귀·rollback smoke |

## 6. 미결 결정과 구현 전 해소 시점

| 결정 | 마감 gate | 결정이 없을 때의 안전한 범위 |
|---|---|---|
| `/manager` opt-in ADR | M0/U02 전 | 기존 `/today` 유지, 신규 계약·컴포넌트 설계만 |
| 지속 대화 API와 redacted history 기본 수준 | K01/K02, U03 전; K15는 M4 전체 반환·파기 통합 | 기본 수준 미합의 시 단발 읽기 대화 유지. 합의 후 U03 착수 가능 |
| 자연어 마진 조사와 수동 observation 권한 분리 | K01, U09 전 | 읽기 조사·case evidence 준비, 기존 record API 사칭 금지 |
| 음성 공급자·보존·삭제·동의·형식 | K15~16, U13 전 | voice off, text 경험 개발·검증 계속 |
| 앱 밖 보고 채널·fallback 수신자 | K13, 외부 발송 enable 전 | 앱 내 게시만 명시, 긴급 도달 보장 주장 금지 |
| 직원 문의 receipt·본인 reply 연결 | K07/K09, U08 lifecycle gate 전 | 승인 묶음 미리보기와 기존 근무표 사용, 발송 완료 주장 금지 |
| 새 경험 첫 고객 cohort·성과 기준선 | M6 기본진입 전 | opt-in 내부 검증, 일괄 기본 전환 금지 |

이 계획을 구현할 때 파일 존재 여부·backend 계약·정본 변화는 다시 확인한다. 진행 중 다른 작업의 코드나 계획을 되돌리지 않으며, U별 담당 파일을 정한 뒤 공통 셸·API 생성 타입의 충돌을 조정한다.

## 7. Muse 이미지 기반 UI/UX 보완 — Draft

근거는 [이미지 분석 §6](../research/RESEARCH_meta_muse_uiux_images_20261003.md#6-plan68에-연결하는-개선-요구)의 VIS-01~12와 자산 출처·해시다. 기존 작업을 인수할 때 시각·상호작용 기준으로 함께 확인한다. 공식 이미지·홍보 합성·시연 프레임은 로그인 앱 직접 검증과 구분한다.

| 기존 작업 | 추가할 시각·상호작용 인수 | VIS |
|---|---|---|
| U01~03 | 기존 최신 결과 중심 질의와 새 서버 영속 대화 계약을 구분. 작은 가게·매니저·실 활동 헤더, 이름 있는 활동 진입, 대화·입력 위계. 기존 브랜드를 유지한 마이파이소 3D 아바타와 이름·상태를 함께 제공하고 32/40/56/96px에서 확인(실시간 3D 구현과 인수는 2026-10-04부터 P68-U17 소유) | 01, 02 |
| U03~04 | 비동기 발화·병렬 요청·항목별 검토/접수·읽던 위치와 원요청 재시도. 대화 말풍선은 새 표면에 적용 | 03, 04 |
| U05 | 이번 업무/계속 살피기, 대기 이유·등록된 다음 확인·결과 증거·중지 범위 | 05 |
| U06 | 정확한 대상·내용·기간·한도·버전의 결정 카드와 효과를 말하는 CTA. 대화·승인함의 현재 상태 일치 | 06 |
| U05, U08~10 + SMB 후속 | 같은 업무의 결과물 미리보기·기간·자료 범위·버전, 모바일 상세/데스크톱 보조 영역과 복귀 문맥 | 07 |
| U12 | 근거·준비·필요 결정을 담은 제안. 첫 화면은 결정·진행을 우선하며 Ideas 탭 추가는 별도 사용성 판단 | 08 |
| U11 | 선호·사실·업무 방식·권한의 정정과 전후 차이·영향·철회 | 09 |
| U13~14 | 실제 음성 가용성·정지·취소·전사 정정. 아이콘만으로 지원 약속하지 않음 | 10 |
| U02~04 초기 안내, U16 전체 인수 | 가능한 첫 일·자료 공백을 먼저 안내. 전체 연결·권한·정정·복구 제어는 기존 U16 선행과 gate 유지 | 11 |
| 단계별 U 작업, U15 최종 | 실기·키보드·접근성·장애·원 업무 복귀. 홍보 이미지에 없는 실패 상태도 화면으로 인수 | 12 |

레이아웃 제안은 DESIGN의 세 기본 목적지와 기존 토큰을 따른다. 새 마이크·연동·재개·활동 제어는 실제 백엔드/adapter 지원 이전에 활성 기능처럼 표시하지 않는다. SMB 결과물 전체의 구현 완료를 초기 근무·마진·지원사업 연결로 대체하지 않는다. 이 보완 작성 자체는 U 작업 완료나 LOCAL/PILOT/EXPAND 통과 증거가 아니다.
