# PLAN68 C02/U01 제품 계약 결정 기록

2026-10-03 · 로컬 구현 계약 채택 · 공개 UI/실사용 활성화 닫힘

정본: [자율형 운영 매니저 계약](../../specs/autonomous_manager_contract.md). 이 기록은 구현 결정을 추적하며 공급자·운영 출시 승인을 대신하지 않는다. 기존 SPEC·TESTING·ports·DESIGN·계획 파일을 이번 소유 작업에서 수정하지 않았다.

## 결정

| 항목 | 이번 확정 | 남은 조건 |
|---|---|---|
| 기존 API | query-only `/api/assistant/conversation`와 `/v1/assistant/conversations` 유지 | 신규 durable API는 별도 prefix·gate |
| 신규 API·wire | BFF `/api/manager/*`, backend `/v1/manager/*`; snake_case | root가 소유하는 domain/API/저장 계약과 동기화 |
| 메시지 접수 | 정확한 MessageReceipt·processing 네 상태. receipt 부재는 UI not_received | 실제 저장·처리 소비자·복구 증거 |
| 업무 접수 | 메시지 처리 완료와 분리. draft는 미접수, command receipt+업무 참조가 접수 근거 | K04 confirm/accepted-link 구현 |
| 다음 확인 | 후보 날짜만으로 예정 표시 금지. registered+commitment_id+due_at 필요 | K05/K06 실제 등록·소비·복구 |
| 완료 | server verified+nonempty evidence_refs만 완료 표시 | domain 완료조건 검증·receipt 정합성 |
| mgr01 | 외부 효과 없는 bounded read/compute 기반 다음 행동 후보 제안 방향 채택 | 실제 catalog·instruction·tool·artifact·sensor·DI·admission 등록 및 gate |
| 기존 도메인 | peo01 prepared decision, mon02 deterministic 계산, mon03 patrol/dossier 권위 유지 | application bridge로 연결, 권한 우회 금지 |
| 격리 | private conversation, 현재 actor/tenant, RLS·CAS | 실제 저장·API·재개 경계 시험 |
| 승인 | T1 정확한 묶음, T2 기존 사람 경계 유지 | 새 preview에 옛 승인 사용 금지 |
| 개선 | propose-only, 명시 검토·버전 있는 적용·철회 | 자동 권한 확대·침묵 학습 금지 |
| 원문 개인정보 | localStorage/로그/trace 원문 영속 저장 금지, 실 개인정보 intake 닫힘 | governance 보존·만료·삭제·공급자·전송 조건 해소 |
| M1 모바일 | Enter 줄바꿈·명시 전송·IME 보호·pending ID 유지·메모리 초안 | 실제 iOS/Android smoke; 기기 없으면 미검증 |
| 공동 활성화 | producer만 구현하거나 stub 성공으로 writable intake를 열지 않음 | 실제 processor·복구·정책·개인정보·release gate |

보존 일수, 실제 음성/모델 공급자·처리 지역, 외부 전달 채널, 비용 상한·운영 SLO는 이번 기록에서 확정하지 않는다. 미결 값을 0·무제한·자동 허용으로 채우지 않는다.

## M1 메시지 receipt 필드 합의

root와 합의한 wire는 `message_id`, `client_message_id`, `conversation_id`, `sequence`, `conversation_version`, `accepted_at`, `processing:{status,result_message_id,error_code}`다. status는 pending/processing/completed/failed. completed는 메시지 해석·답변 처리의 종료이지 업무 완료가 아니다. 대화 생성 응답은 conversation_id/version/last_sequence다.

다음 확인·완료는 현재 API가 생산한다고 주장하지 않는 별도 typed future contract다. registered의 ID·시각과 verified의 nonempty evidence_refs를 소비하며 순수 함수가 완료를 자체 계산하지 않는다.

root와 추가 합의한 IntentWorkProjection 역시 future 계약이다. draft는 intent_state/intent_id/draft_version, accepted는 여기에 command_receipt_id/accepted_at/case_ids/responsibility_ids를 갖는다. accepted는 command receipt와 최소 1개의 업무 참조가 필요하며 M1 message receipt에 혼합하지 않는다.

## 작업 소유와 구현 범위

- 신규 SPEC와 본 기록.
- 신규 `web/lib/manager-conversation-contract.ts` 및 `.test.ts`의 pure projection.
- 본인 prefix `docs/release/plan68/evidence/product-contract-*` 실행 증거.
- 네트워크 호출·DB·DOM·라우트·flag 변경 없음. 공개 UI 연결 없음.

## 검증 증거

| 단계 | 명령·범위 | 결과 | 파일 |
|---|---|---|---|
| RED | `pnpm --dir web exec vitest run lib/manager-conversation-contract.test.ts` | 40건 중 10 failed / 30 passed, exit 1. 기본 stub에 긍정 증거를 넣어 실패 확인 | [product-contract-red.log](evidence/product-contract-red.log) |
| GREEN(초기) | web 디렉터리에서 `pnpm exec vitest run lib/manager-conversation-contract.test.ts` | 40 passed, exit 0 | [product-contract-green.log](evidence/product-contract-green.log) |
| RED(의도 접수 확장) | 같은 단일 unit 명령 | 54건 중 3 failed / 51 passed, exit 1. draft/accepted 긍정 사례의 실패 확인 | [product-contract-intent-red.log](evidence/product-contract-intent-red.log) |
| GREEN(최종+회귀) | web 디렉터리에서 `pnpm exec vitest run lib/manager-conversation-contract.test.ts lib/assistant-transport.test.ts lib/manager-types.test.ts` | 3파일 70 passed, exit 0. 신규 계약 54건과 기존 회귀 16건 | [product-contract-final-unit.log](evidence/product-contract-final-unit.log) |
| 국소 lint | `pnpm exec eslint lib/manager-conversation-contract.ts lib/manager-conversation-contract.test.ts` | exit 0 | [product-contract-lint.log](evidence/product-contract-lint.log) |
| pending retry 회귀 | 최종+회귀와 같은 3파일 unit 명령 | 3파일 71 passed, exit 0. pending의 이전 오류 코드 허용 1건 추가; 신규 55건+기존 16건 | [product-contract-retry-unit.log](evidence/product-contract-retry-unit.log) |

RED 로그 끝의 pnpm wrapper 오류 문구와 별개로 Vitest의 실제 assertion 실패 10건과 수집 40건이 기록돼 있다. 이를 환경 실패만으로 분류하지 않는다.

현재 미검증: 실제 API·서버 receipt·processor·RLS·E2E·실기·외부 provider·실사용 활성화. 이 순수 함수 통과를 그 범위의 증거로 사용하지 않는다. 통합 품질 gate는 root의 공통 실행과 대조한다.

명령·exit·파일 hash·검증 한계를 [product-contract-evidence.json](evidence/product-contract-evidence.json)에 기록한다. 전체 웹·통합 gate는 root가 합쳐 실행하므로 이 작업의 국소 검사와 별도로 판정한다.

## 독립 domain 리뷰 후 계약 보완

권한 철회·보존 만료된 비종결 receipt를 일반 읽기 권한 없이 metadata만으로 정리하는 `retire_unprocessable` 계약을 root가 추가한다. adapter가 현재 DB 조건을 직접 확인하고 도메인에서 허용된 두 사유·generation 증가·terminal 이력 유지로 종료한다. 이 합의를 신규 SPEC §9에 반영했다. 프론트 mapper는 pending에 정제된 이전 error_code가 있어도 그대로 pending을 표시함을 추가 회귀로 확인했다.
