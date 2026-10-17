# P71-C09 사용자 결정 기록 (2026-10-10)

근거 manifest: `docs/release/plan71/c09/c09-removal-manifest-m19.md`(scratchpad `c09-removal-manifest.md`에서 복사 예정).

## 1. 등급 4 `/v1/manager/*` route (G71-LEVEL4-REMOVAL)

사용자가 대화에서 다음 4개 묶음 8개 route의 제거를 승인했습니다.

| 묶음 | route | 결정 |
|---|---|---|
| A | `POST`·`GET /v1/manager/cases/{case_id}/reassign-requests` | 제거 승인 |
| B | `GET /v1/manager/intents/{intent_id}/family`, `POST .../corrections`, `POST .../family/adoptions` | 제거 승인 |
| C | `GET /v1/manager/intents/{intent_id}`, `POST /v1/manager/intents/{intent_id}/confirm` | 제거 승인 |
| D | `GET /v1/manager/policies/{feature_id}/versions`와 BFF | 제거 승인 |
| E | `GET /v1/manager/connections` | 유지. `/settings/connections` 화면이 실제로 호출합니다 |
| F | `GET /v1/manager/action-receipts/{receipt_id}` | 미결. 업무 상세 응답이 이 API의 필드를 대신하는지 대조한 뒤 다시 묻습니다 |

## 2. Phase 8 DB 범위

- 완료 조건 '중간 산출물 표 19개 제거'를 '지금 지울 수 있는 17개를 먼저 제거하고, 남은 6개는 대체 경로가 생긴 뒤 제거'로 바꿉니다.
- `agent_wakeup_claims`는 native가 쓰는 공유 표로 인정하고 제거 목록에서 뺍니다.

## 3. 적용 순서 (변경 없음)

- 제거 묶음 순서는 manifest 3.1절(B0 → A → C → D → E → F, G는 별도)을 따릅니다.
- DROP(묶음 D)은 Phase 5~7 native 경로가 기본이고 관련 Playwright가 통과한 뒤에만 적용합니다.
- 8.7 질문 패널 흡수는 조회 parity와 운영 개방 증거 뒤에 합니다. 이번 결정 범위가 아닙니다.

## 4. 옛 직원 연락 준비 경로 (2026-10-11)

- p8c(묶음 C)가 옛 파이프라인을 지우면서 옛 연락 준비 경로(`POST /v1/vacancies/{vacancy_id}/contact-preparations`, `PostgresManagerContactPreparations`, mgr01 Decision head 전제)의 시험 11개 파일(80개)을 지웠습니다.
- 사용자 결정: **A안.** 옛 경로와 관련 코드(`manager_contact_preparations.py`, 관련 outbox·링크 코드, `contact_approval_scenario.py`, 이 경로만 쓰는 Decision 저장소 의존)를 다음 묶음에서 함께 지웁니다. 직원 연락은 native 경로(`manager_prepare_staff_contact`)만 남깁니다.
- 삭제로 잃은 보호(직원 쪽 비공개 payload 차단 K15, 회신 영수증 같은 commit)는 native 시험이 덮는지 확인하고, 덮지 않으면 native 쪽 시험으로 옮깁니다.

## 5. 묶음 E 이후 결정 (2026-10-11)

| 항목 | 결정 |
|---|---|
| 10번 route `GET /v1/manager/action-receipts/{receipt_id}`와 BFF | 제거. 필요해지면 업무 상세 응답에 필드를 추가하는 방식으로 다시 만든다 |
| 매니저 BFF `briefing`, `cases`(목록), `cases/[caseId]/events` | 제거. `cases/[caseId]` 단건은 e2e helper가 쓰므로 유지 |
| `[surface]` 키 `owner`, `hq` | `owner`만 제거, `hq` 유지 |
| `MANAGER_AGENT_ENABLED` | 끄기 스위치로 유지(기본 켜짐) |
