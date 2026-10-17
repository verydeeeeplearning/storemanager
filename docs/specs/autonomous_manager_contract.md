# SPEC — 자율형 운영 매니저의 대화·맡김·상태 계약

**2026-10-15 선택 개정 설계 v3.2:** [전체 설계](../design/store-os-autonomous-redesign-20261015.md) §4.1.1·§4.3.1·§6.4.1·§7.2.1·§9.3.1에 원목표 기준, 원자적 계획 채택, 철회와 dispatch, 파생 접근권, 동일 수요의 UNKNOWN 할당을 추가했습니다. 아래 실제 구현 계약은 아직 변경하지 않았습니다. 선택하지 않은 리뷰 지적은 미결이며 해당 구현 묶음에서 포트·원장·API·UI·실행 검증을 함께 변경해야 합니다.

**2026-10-15 동적 판단 설계 v3.1:** 업장마다 다른 업무 순서·판단 지점을 runtime 계획으로 구성하고, 공통 도구로 OpenAI Decision 질문·후보·기준을 생성하는 방향을 [전체 설계](../design/store-os-autonomous-redesign-20261015.md) §4.4·§5.6~5.10에 추가했습니다. 아래 현행 구현을 이미 바꾼 것은 아니며 DM 예시를 닫힌 질문 목록으로 고정하지 않습니다.

**2026-10-15 상세 개정 설계 v3:** [전체 설계](../design/store-os-autonomous-redesign-20261015.md)와 [기능별 계약](../design/store-os-autonomous-feature-contracts-20261015.md), [전환 계획](../release/plan71/AUTONOMOUS_REDESIGN_EXECUTION_20261015.md)에 목표·위임·Decision 판단·결과 확인의 개정 범위를 명시했습니다. 아래 본문은 현재 구현 계약이며 아직 일괄 개정하지 않았습니다. 새 설계만으로 운영 권한을 확대하지 않고 각 구현 묶음에서 SPEC·포트·DB·API·UI·검증을 함께 바꿉니다.

**2026-10-15 재설계 연결:** 사용자 목표와 구두 위임 방식에 따른 [새 설계](../design/autonomous-store-operator-20261015.md), [개정·구현 순서](../release/plan71/REDESIGN_IMPLEMENTATION_20261015.md)를 추가했습니다. 아래 건별 접수·기억 승인·외부 효과 승인 조항은 현재 구현 계약입니다. 새 목표에서는 대화로 명확히 정한 지속 위임도 실행 근거로 연결하도록 해당 조항을 개정할 예정이며, 옛 조항을 변경 불가능한 제품 목표로 취급하지 않습니다. 이번 문서 연결만으로 현행 실행 검사를 바꾸거나 우회하지 않습니다. 실제 개정은 domain/port/API/DB/UI·검증과 같은 구현 묶음에서 수행합니다.

**Status**: Adopted for local implementation · 실사용 활성화는 닫힘

2026-10-03 · 소유 작업 C02/U01 · 적용 계획 [PLAN68](../plans/PLAN_68_agent_first_manager.md)

2026-10-07 개정 · §5 매니저 실행 구조 · 적용 계획 [PLAN_70](../plans/PLAN_70_autonomous_manager_agent.md)

이 문서는 승인된 자율형 운영 매니저 방향을 구현 가능한 제품 계약으로 고정한다. 구현·테스트·실사용 출시의 완료 선언이 아니다. 기존 단발 조회 API와 기능의 승인·인가·완료 계약은 유지한다. 미결 외부 공급자·보존기간·운영값을 문서 작성자가 임의로 정하지 않는다.

## 1. 적용 범위와 기존 SPEC의 관계

새로운 점주 매니저 표면은 질문뿐 아니라 검토한 업무·지속 책임을 맡기는 입구가 될 수 있다. 현재 화면 중심 진입을 규정하는 Agentic 상세기획 §1.4와 질의 중심인 [대화 표면 v2](SPEC_에이전트_대화표면_v2.md)는 **기존 표면의 계약으로 유지**한다. 신규 `/manager` 계열의 opt-in 경험에는 이 문서의 대화·맡김 구분을 적용한다. 모든 기능을 채팅으로만 시작하게 하거나 직원의 기존 버튼·본사의 비교 화면을 제거하지 않는다.

- 기존 `POST /api/assistant/conversation` → `POST /v1/assistant/conversations`는 조회 전용 계약을 유지한다. 새 대화에 붙이는 쓰기 동작을 기존 호출에 숨기지 않는다.
- 새 BFF prefix는 `/api/manager/*`, 새 backend prefix는 `/v1/manager/*`다. 이 문서가 신규 route의 등록·활성화를 수행하지 않는다.
- 신규 wire는 snake_case, 기존 `/api/approvals` 등의 wire는 기존 이름을 유지한다. 별도 camelCase 사용 시 명시적 DTO 변환과 테스트가 필요하다.
- 업무·정책·승인·실행·완료의 권위는 기존 `ManagerCase`, delegation policy, approval, run, outbox, receipt와 해당 도메인 계약이다. 대화 원문·모델의 주장·브라우저 상태를 새 권위로 삼지 않는다.
- 신규 규칙과 기존 인가·승인·법적/금전 경계가 충돌하면 권한을 넓히지 않고 해당 행동을 보류한다. 정책 확대는 별도 명시 결정과 검증을 거친다.

## 2. 질문, 검토 초안, 맡긴 업무

| 개념 | 사용자 의미 | 영속 효과와 표시 |
|---|---|---|
| 질문 | 사실·근거를 물음 | 답변 처리만 가능. 지속 업무·책임을 자동 생성하지 않음 |
| 메시지 접수 | 서버가 발화를 보관하고 처리 대상으로 기록 | message receipt 뒤 `메시지가 접수됐어요`. 업무 접수와 다름 |
| 의도 초안 | 어떤 결과·대상·기한을 맡길지 해석한 후보 | `맡길 내용을 확인해 주세요`. 외부 효과·활성 책임 없음 |
| 이번 업무 접수 | 검토된 한 번의 업무를 수락 | command receipt와 실제 case 연결을 확인한 후 맡김 표시 |
| 지속 책임 접수 | 범위·기간·재개 조건 안에서 반복 관찰 | command receipt·책임 연결과 실제 재개 등록을 각각 표시 |
| 업무 완료 | 맡긴 결과의 도메인 완료 조건 충족 | 서버 검증과 근거 참조가 있는 별도 completion projection |

사용자가 “그 일”, “그렇게 해”라고 할 때 후보가 여럿이거나 날짜·사람·매장·금액이 불명확하면 대상 선택·수정으로 확인한다. 모델이 고른 후보를 사용자 승인으로 취급하지 않는다. 한 발화의 여러 요청은 항목별 검토·접수 결과로 구분하며 하나의 실패를 다른 항목의 성공으로 가리지 않는다.

메시지를 처리한 사실은 일을 맡은 사실이 아니다. 의도 초안 만료와 이미 접수된 업무의 수명도 다르다. 접수된 업무 참조는 초안 TTL·브라우저 종료·대화창 닫기와 독립해 유지한다.

처리 lease는 현재 작업자의 실행 소유권이며 검토 자료의 보존기간이 아니다. 입력·검토 유효 기간은 명시된 source freshness와 실제 대화/본문 보존 만료 안에서 정하고, 처리 lease가 끝나면 자료가 남아 있어도 새 모델 호출·저장을 허용하지 않는다. 성공적으로 완료된 계획의 닫힌 lease와 종료 시점의 정상 버전 증가는 게시된 계획을 읽고 검토하는 근거로만 사용한다. 실패·중지·미래 버전·현재 권한 상실을 정상 완료 이력으로 취급하지 않으며, 검토나 판단 head 저장으로 실행 admission을 열지 않는다.

## 3. M1 wire 계약: 명시적인 서버 접수

### 3.1 대화 생성

응답 필드:

| 필드 | 형식 | 의미 |
|---|---|---|
| `conversation_id` | 비어 있지 않은 문자열 | 서버 대화 ID |
| `version` | 양의 정수 | 서버 대화 버전 |
| `last_sequence` | 0 이상의 정수 | 마지막 영속 발화 순서 |

### 3.2 MessageReceipt

메시지 append와 processing receipt는 같은 서버 저장 경계에서 기록한다. API 성공 응답은 durable commit 뒤에만 보낸다. 응답의 정확한 필드는 다음과 같다.

| 필드 | 형식 |
|---|---|
| `message_id` | 비어 있지 않은 문자열 |
| `client_message_id` | 비어 있지 않은 문자열 |
| `conversation_id` | 비어 있지 않은 문자열 |
| `sequence` | 양의 정수 |
| `conversation_version` | 양의 정수 |
| `accepted_at` | offset 또는 Z를 가진 서버 timestamp |
| `processing.status` | `pending` / `processing` / `completed` / `failed` |
| `processing.result_message_id` | 문자열 또는 null |
| `processing.error_code` | 문자열 또는 null |

`client_message_id`는 클라이언트 발화 식별자다. 신규 mutation의 HTTP `Idempotency-Key`와 동일 개념으로 합치지 않는다. 원요청의 재전송은 두 값을 유지한다. 같은 멱등키·같은 요청은 같은 결과, 같은 키·다른 요청은 충돌이다. source event·승인·기존 capability의 body 멱등 필드까지 이 header 규약으로 일괄 교체하지 않는다.

### 3.3 wire → 사용자 상태

| 서버 증거 | UI 상태 | 문구 | 금지하는 해석 |
|---|---|---|---|
| 유효한 durable receipt 없음 | `not_received`(UI만) | 서버 접수를 확인하지 못했어요. | HTTP 200/201이나 “접수” 텍스트만으로 성공 표시 |
| receipt + `pending` | `pending` | 메시지가 접수됐어요. | 업무 접수·예약 완료 |
| receipt + `processing` | `processing` | 메시지를 확인하고 있어요. | 외부 실행·업무 진행 확정 |
| receipt + `completed` | `completed` | 메시지 처리가 끝났어요. | 업무 완료·지속 책임 활성 |
| receipt + `failed` | `failed` | 메시지를 처리하지 못했어요. | 메시지 미접수로 되돌려 새 요청 중복 생성 |

`not_received`는 서버가 저장하지 않았다는 확정 주장이 아니라 유효한 저장 증거를 UI가 갖고 있지 않다는 뜻이다. 저장 후 응답 유실일 수 있으므로 원 ID·멱등키로 확인/재시도한다. 서버 error_code는 진단 필드이며 원문을 사용자 문구로 그대로 렌더하지 않는다.

`completed`의 result_message_id가 null이어도 업무 완료를 추론하지 않는다. 분류·검토 결과의 별도 projection이 필요한 경우 그 계약을 사용한다. 이 네 상태만 보고 업무/책임 수명을 계산하지 않는다.

재시도가 예약된 pending은 직전 시도의 정제된 error_code를 가질 수 있다. error_code 존재만으로 failed로 바꾸거나 새 메시지로 다시 접수하지 않는다. 서버 status가 현재 처리 상태의 정본이다.

## 4. 업무 접수·다음 확인·완료의 별도 projection

아래는 제품 표시 경계이며 MessageReceipt에 뒤섞지 않는다. 실제 API의 등록·생산자는 별도 구현·검증 대상이다.

### 4.1 검토 초안과 accepted work

의도 초안은 draft ID·version·preview hash·해결해야 할 대상과 함께 검토한다. `draft_version`, `preview_hash`, `expected_version`, `resolved_target_refs`를 검증한 confirm 뒤 command receipt와 실제 업무 연결이 있어야 맡겼다고 말할 수 있다. 업무 연결은 기존 case 또는 지속 책임을 참조한다. 모델의 문자열, completed 메시지, 존재하지 않는 업무 ID는 접수 증거가 아니다.

별도 typed future projection은 다음 둘로 구분한다. M1 MessageReceipt의 필드가 아니며 아직 등록된 API 응답이라고 주장하지 않는다.

- draft: `intent_state:'draft'`, `intent_id`, `draft_version`.
- accepted: `intent_state:'accepted'`, `intent_id`, `draft_version`, `command_receipt_id`, `accepted_at`, `case_ids:string[]`, `responsibility_ids:string[]`.

accepted에는 유효한 command receipt ID·시간과 **case_ids/responsibility_ids 합계 최소 1개**가 필요하다. 책임만 접수됐으면 존재하지 않는 자식 case를 만들지 않는다. draft에 다른 receipt 필드가 섞여도 검토 중으로 유지한다. accepted work는 다음 확인 등록이나 업무 완료를 함께 증명하지 않는다.

### 4.2 다음 확인

정해진 future wire:

- `registration_state`: `unregistered` / `registered` / `failed`.
- `commitment_id`, `due_at`: 선택 값. **registered인 경우 두 값 모두 유효해야 한다.** due_at은 시간대가 있는 서버 timestamp다.

표시 규칙:

- unregistered: `다음 확인 후보예요. 아직 등록되지 않았어요.` 날짜가 있어도 예정·약속이라고 말하지 않는다.
- registered + ID + timestamp: `다시 확인할 일정이 등록됐어요.` 서버의 시각을 그대로 참조한다.
- failed: `다음 확인을 등록하지 못했어요.` 이전 후보 날짜가 있어도 예정으로 바꾸지 않는다.
- 알 수 없거나 반쪽인 registered: `다음 확인 등록을 확인하지 못했어요.`

현재 시간이 지났다는 이유만으로 브라우저가 작업을 재개하거나 완료하지 않는다. 지연·실패·취소·새 일정의 정본은 서버다. `next_check_at` 문자열 하나만 있는 기존 데이터를 registered 계약으로 승격하지 않는다.

### 4.3 업무 완료

정해진 future wire:

- `completion_state`: `unverified` / `verified`.
- `evidence_refs`: 문자열 배열. verified에는 **비어 있지 않은 유효 참조 목록**이 필요하다.

UI는 서버가 검증한 verified와 근거 참조를 함께 받은 경우만 `업무 완료가 확인됐어요`로 표시한다. unverified·불명·근거 누락이면 완료 확인 전이다. 근거 개수가 많거나 모델이 완료라고 말해도 UI가 자체 점수를 계산해 완료로 올리지 않는다. 근거의 권한·정합성·완료 요건은 backend/domain이 검증하며 pure mapper는 그 검증을 대신하지 않는다.

메시지 처리 완료, 승인 저장, outbox enqueue, provider 전송 수락, 사용자의 수신 확인, 업무 완료는 각각 다른 증거다. 담당자가 직접 확인했다고 기록한 것과 provider receipt 역시 구분한다.

## 5. 매니저 capability의 채택 범위

> **2026-10-07 개정([PLAN_70](../plans/PLAN_70_autonomous_manager_agent.md)).** 이 절은 원래 mgr01을 '정제된 읽기·계산 결과로 다음 행동 후보만 만드는 판단 capability'로 정하고, 새로운 agent loop와 직원 발송 도구를 금지했다. 2026-10-07 사용자 결정에 따라 mgr01의 실행 구조를 단계 파이프라인에서 에이전트 1개로 바꾼다. 설계와 근거는 [자율형 매니저 에이전트 설계](../design/autonomous-manager-agent-design-20261007.md)에 있다. 바뀐 조항은 첫 문단(실행 구조), 첫째·둘째 항목(허용 도구와 후보의 뜻), 넷째 항목(직원 연락), 다섯째 항목(도구 확정 위치), 마지막 문단(루프 제한)이다. 나머지 조항은 원래 뜻을 유지한다. PLAN_70이 해당 Phase를 마치기 전까지는 기존 단계 파이프라인이 동작한다.

로컬 구현 방향으로 `mgr01`이라는 **제한된 매니저 capability**를 채택한다. 이 문서가 capability를 등록하거나 admission을 열지 않는다. mgr01 run은 기존 outer runtime(`graph_runs` 큐, `run_tick`, 체크포인트, ModelGateway, ToolPolicyGateway) 안에서 레포에 이미 있는 Deep Agents 경로의 에이전트 1개로 실행한다. 에이전트는 점주 메시지, 예약 확인, 원천 사건 가운데 하나로 깨어나고, 깨어날 때마다 run 1개 안에서 허용된 도구를 호출한다.

- 허용 도구: 정제된 읽기·계산 도구, 답변 작성, 업무 초안 제안, 다음 확인 예약, 결과 기록·완료, 점주에게 묻기, 사람에게 넘기기, 직원 연락 준비. 모든 쓰기 도구는 실행 전에 접수자의 현재 권한과 run의 중지 요청을 확인하고, 매장 범위는 모델 인자가 아니라 실행 문맥에서 받는다.
- 업무 초안은 점주가 검토 화면에서 접수하기 전까지 업무가 아니다(§2). 완료는 완료 도구가 완료 계약을 확인한 뒤에만 기록되고, 다음 확인은 예약 도구가 원장에 등록한 뒤에만 약속이다(§4).
- 도구 이름·typed 인자·scope·정책·예산·근거 버전은 서버에서 검증한다. 모델이 고른 도구가 허용 목록 밖이면 실행하지 않는다.
- 직원 발송, schedule_confirm, 실제 주문/결제/제출, agent_execute, MCP/sandbox 외부 효과 도구는 mgr01의 toolset에 넣지 않는다. 직원 연락은 '직원 연락 준비' 도구가 기존 F03 준비 경로로 준비본과 승인 요청을 만드는 데까지만 한다. 발송은 점주가 승인함에서 승인한 뒤 기존 outbox가 수행하며, 문구를 바꾸려면 새 준비본과 새 승인이 필요하다(§6).
- 신규 매니저 도구 이름·instruction·model purpose/data class·risk 상한은 PLAN_70 Phase 5~7의 도구 등록에서 확정한다. 문서의 제안 이름만으로 호출하지 않는다.
- 근무 확정은 기존 peo01 prepared decision·승인으로 연결한다. mon02는 기존 결정론 계산으로 재사용하고 mon02를 임의 agent graph run으로 바꾸지 않는다. 지원사업 실제 patrol/dossier는 기존 mon03 소유로 handoff한다.
- 판단 기록의 `capability_ref`는 실제 producer/runtime이며, mgr01이면 `business_capability_ref`로 peo01/mon02/mon03의 업무 소유자를 별도 고정한다. private Intent와 Case의 업무 담당은 business ref를 사용한다. producer/run/version/feature/instruction/privacy/artifact의 검증은 실제 runtime ref로 유지하며 매니저 실행을 기존 업무 실행으로 위장하지 않는다. 기존 non-manager 기록은 business ref가 없으며 원래 의미·바이트를 보존한다.
- 마진 human-only observation 저장은 관리자가 직접 행한 기록이다. mgr01이 사람을 사칭해 `/v1/finance/margin-observations`를 호출하거나 원가·판매 원천을 수정하지 않는다. 자동 조사의 기본은 읽기·계산·case 근거 준비다.

에이전트 루프는 Deep Agents(LangChain agent)가 소유하며, 자체 `while` 루프나 자체 JSON 파서를 만들지 않는다. 구조화 출력이 필요한 자리는 ToolStrategy를 쓴다. 루프는 run당 모델 호출 상한, 도구 호출 상한, 기존 runtime 예산, 반복 행동 감지로 제한하며, 상한에 닿으면 업무를 사람에게 넘긴다. 에이전트는 새 사실에서 판단을 바꿀 수 있지만 현재 정책을 스스로 확대하거나 사람의 상충 요청을 임의로 해결하지 않는다. 지시가 충돌하면 대화에서 점주에게 묻고 업무를 판단 대기로 둔다.

## 6. 권한·격리·승인·이견

- actor·tenant는 검증된 identity가 정한다. 브라우저가 보내는 매장/업무 참조는 선택 문맥이며 권한이 아니다. API→포트→저장→재개 때 현재 권한을 확인한다.
- 개인 대화는 기본 private. 본사·점주 역할만으로 다른 사용자의 원문을 읽을 수 없다. 공동 case 참조가 private 대화 원문 열람권을 전파하지 않는다.
- RLS·복합 tenant 참조·CAS가 기존 및 신규 자원을 보호한다. 화면을 숨기는 것은 인가가 아니다.
- T0는 기존 허용 내부 읽기·계산·초안 범위. T1 연락은 수신자·문구·기간·후속 범위를 검토한 묶음. T2 금전·권리·계약 등의 기존 사람 검토 경계는 유지한다.
- “다음부터 알아서”·반복 승인·침묵으로 미래 불특정 수신자와 내용의 포괄 승인을 만들지 않는다. 변경된 preview에 옛 승인을 재사용하지 않는다.
- 본사·점주 지시 충돌은 충돌하는 행동만 보류하고 조정 담당·시한·대안을 표시한다. 직원의 불가·철회·사실 정정은 기존 본인 API를 사용한다. 불가 사유의 기본 수집·공유를 강제하지 않는다.

## 7. 원문·학습·보존 기본값

초기 원칙은 **최소 수집, 필요한 정제 내용만 저장, 외부 전송 닫힘, 개인정보가 있는 실사용 intake 닫힘**이다.

1. 원문 대화·음성·첨부를 로그·trace·감사 JSON·오류 문구에 복제하지 않는다. 브라우저 localStorage에 원문을 영속 저장하지 않는다.
2. 처리에 필요한 요청 본문과 영속 기록을 구분한다. 정제 본문/요약·출처 참조·허용된 hash를 저장할 때에도 governance의 retention_policy_ref·만료·접근 권한이 있어야 한다. hash는 개인정보 위험이 자동으로 없어진다는 뜻이 아니다.
3. 보존 일수·외부 공급자·처리 지역·비용 상한·원본 저장소를 임의 확정하지 않는다. 미결 동안 합성 자료로 국소 구현·검증할 수 있지만 실제 개인정보 도입·음성 업로드·외부 모델/채널 전송을 활성화하지 않는다.
4. 실제 음성 원본 저장은 기본 닫힘이다. 명시된 목적·동의·최대 크기/길이·보존·삭제·공급자 계약과 검증 뒤만 연다. 취소·늦은 callback으로 삭제한 자료가 되살아나지 않아야 한다.
5. 개인 선호·가게 사실·절차·기준/권한은 구분한다. 초기 개선은 모두 제안→검토→버전 있는 적용→효과 확인→철회 경로다. propose-only 기록은 실제 적용이나 학습 완료가 아니다.
6. 삭제/잊기, 운영 사실 정정, 감사상 필요한 최소 결정 기록을 구분한다. 원문 삭제 후 최소 참조가 남는 범위는 governance 계약으로 정하고 사용자에게 완전 삭제를 과장하지 않는다.
7. 관측은 self-host Langfuse 단일 싱크 규약을 유지하며 actor_id·원문을 외부 trace에 내보내지 않는다.

## 8. M1 스마트폰 텍스트 상호작용

- Enter는 줄바꿈, 전송은 명시 버튼. 한국어 IME 조합 중 Enter는 전송하지 않는다.
- 미전송 초안은 현재 살아 있는 문서 메모리에만 유지하며 자동 전송하지 않는다. 대화·매장을 바꿀 때 초안을 다른 문맥에 붙이지 않는다. 전체 종료·OS 제거 후 초안 복원은 약속하지 않는다.
- 전송한 원문·client_message_id·멱등키는 pending 항목으로 묶어 유지한다. 빠른 중복 터치를 막고 저장 여부 불명일 때 새 ID로 보내지 않는다.
- 앱 복귀에서 이미 접수된 발화는 서버에서 복원한다. 미접수 초안과 접수된 메시지는 서로 다른 상태다.
- M1에 iOS Safari·Android Chrome 실제 키보드·IME·줄바꿈·전송·앱 전환·단절/재시도 smoke를 별도로 기록한다. 실제 기기가 없으면 실기 미검증이며 데스크톱 viewport로 대체하지 않는다. 음성 단계 완료를 기다리지 않는다.
- 음성은 추후 전사 검토·정정 후 같은 intent/승인 경로로 연결한다. 고정 예시 전사를 실제 녹음으로 표현하지 않는다.

## 9. 공동 활성화 gate와 실패 복구

신규 API prefix가 생기거나 pure mapper 테스트가 통과해도 공개 UI·실사용 쓰기는 활성화하지 않는다. 최소 공동 조건:

- durable message append+processing receipt의 원자 저장, 현재 actor/tenant/RLS, 페이지 순서·멱등·CAS 검증.
- 실제 message processor와 복구 소비자 조립, bounded 판단·결과 저장, 실패/재시도 소유자. controlled stub은 개발 증거이며 실답변 처리 증거가 아니다.
- intent draft→검토→command receipt→실제 업무 참조의 분리, 중복 접수 방지.
- 실제 wake 등록·소비가 없는 지속 책임은 초안/미등록. “계속 챙겨 드려요”로 성공 표시하지 않는다.
- 정책·승인·privacy·출시 manifest와 각 선택 기능의 필수 gate. 미결 공급자/보존/운영값이 영향을 주는 실행은 닫힘.
- flag를 꺼도 기존 업무·승인·증거가 사라지지 않음. UI 진입 rollback과 runtime stop은 서로 다른 제어.

등록 실패는 실패, 자료 공백은 공백, 전송 결과불명은 대사 대상으로 표시한다. 알 수 없다는 이유로 0건·정상·완료를 만들지 않는다. 중지 요청과 실제 차단 확인, 인계 요청과 인수 ACK를 구분한다.

**권한 철회·보존 만료의 처리 종료:** 현재 사용자가 접근할 수 없게 된 pending/processing은 무한 대기로 남기지 않는다. `retire_unprocessable(tenant_id, message_id, now)`는 본문을 반환하지 않는 유지보수 경로이며, adapter가 현재 membership/retention 조건을 DB에서 직접 확인한 뒤만 종료한다. 호출자가 임의 reason이나 대화 권한을 주입할 수 없다. 도메인은 `access_revoked`·`retention_expired` 사유에 한해 비종결 처리를 failed로 전환하고 generation을 증가시켜 이전 worker 결과를 차단한다. 이미 종결된 이력은 유지한다. 이 동작은 읽기 권한 복원·원문 반환·새 업무 실행을 허용하지 않는다.

## 10. 구현과 검증 범위

`web/lib/manager-conversation-contract.ts`는 본 문서의 wire→UI 경계를 표현하는 **순수 함수**다. 네트워크·DOM·저장·타이머·인가 결정·업무 완료 계산·feature flag 활성화가 없다. 유효하지 않은 receipt는 확인 불가로, 완료 근거가 없는 verified는 미검증으로 표현한다. 실제 데이터 권위를 검증하는 backend를 대체하지 않는다.

대응 `web/lib/manager-conversation-contract.test.ts`는 긍정 증거와 반례를 함께 검증한다. UI 연결·BFF·실 backend·RLS·스마트폰·외부 공급자 gate는 별도다. 테스트 출력과 실행하지 않은 범위는 [제품 계약 결정 기록](../release/plan68/product-contract-decisions.md)에 남긴다.

### 10.1 비공개 업무 근거와 날짜

해석의 optional business_date는 조회/계산 영업일이며 due_at(업무 기한)과 별도다. 상대 날짜는 as_of의 Asia/Seoul 기준이며 불명확한 날짜·대상은 추가 입력 상태다. legacy null은 기존 private snapshot payload에 새 key로 넣지 않는다.

ManagerWorkEvidencePort는 current committed classification에서 actual owner reader의 값을 private immutable observation으로 준비한다. source/scope/date/hash/version·유한 expiry에 결속하고 planning_input에서 실제 자료와 current private claim/row/latest version을 다시 검증한다. model as_of는 evidence observation time이다. 이 값은 source-change event, accepted work, Decision 또는 완료 증거를 자동 생성하지 않는다. mgr의 read/compute 도구는 frozen policy의 R0/R2 및 closed empty args를 만족해야 하며 모델이 store/date 입력을 재지정하지 않는다.
