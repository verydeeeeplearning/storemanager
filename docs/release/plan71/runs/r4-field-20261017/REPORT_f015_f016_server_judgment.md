# R4 현장 묶음 · F015/F016 서버 판정 단위 보고서 (2026-10-17)

## 1. 결정 사항

사용자가 정한 범위는 다음과 같다. 증빙은 서버가 보관한 사진에 결속하고, 완료는 점주 판정으로만 한다. 클라이언트가 보내는 confidence와 판정 ref는 받지 않는다. 면제 불가 항목은 이번 단위에서 제외한다. 계획 문서 없이 반례 시험부터 시작한다.

## 2. 변경 내용

| 영역 | 변경 | 파일 |
|---|---|---|
| API | 사진 증빙은 `manual-check:<uuid>`만 받고, 서버 보관 행과 테넌트·매장·제출자·해시·촬영 시각을 대조한다. 영업일 안의 사진이어야 하며, 한 사진은 한 번만 쓴다. | `src/infrastructure/api/operation_sessions.py` |
| API | 판정 API `POST .../items/{item_id}/evidence-decisions`를 추가했다. 점주 역할만 호출할 수 있고, 서버가 판정 행과 `manual-judgment:<uuid>` ref를 발급한다. confidence는 서버가 1.0으로 기록한다. | 같은 파일 |
| API | `visionJudgmentRef`, `visionConfidence` 요청 필드를 제거했다. 보내면 422이다. | 같은 파일 |
| API | 점검 사진 판정 화면(`manual_check_judgments`)에서 먼저 판정된 사진은 같은 판정 행에 결속한다. 새 판정 행은 만들지 않는다. | 같은 파일 |
| DB | 사진 증빙 삽입과 사진 항목 완료를 모든 작성자에 대해 막는 트리거 2개를 추가했다. DEV/E2E에는 적용하지 않았다. | `src/infrastructure/persistence/migrations/0344_p71_server_judged_photo_evidence.sql` |
| 웹 BFF | 증빙 본문에서 판정 필드를 제거하고, 판정 요청 본문과 경로를 추가했다. OpenAPI 타입을 다시 생성했다. | `web/lib/manager-bff.ts`, `web/lib/operation-routes.ts`, `web/lib/api/generated.ts` |

## 3. 검증 결과

| 항목 | 결과 |
|---|---|
| 새 시험 파일 `test_operation_session_server_judgment_pg.py` | 34건 통과 (실제 PG, `STOREOS_REQUIRE_PG=1`) |
| 영향 범위 묶음 (세션 PG 3개, 세션 API, 라우트 게이트, OpenAPI 타입) | 57건 통과, 실패·오류·건너뜀 0건 |
| 이전 전체 단위·하네스 실행 (결속 수정 전) | 10,854건 통과, 5건 건너뜀 |
| 웹 vitest (BFF·라우트 2개 파일) | 55건 통과, `tsc --noEmit` 오류 없음 |
| ruff | 변경한 4개 파일 통과 |
| 변이 점검 1차 (`judgment-mutations*.json`) | 31건 중 30건 검출. 1건(`py_future_photo_allowed`)은 도메인 불변식이 이미 막아 동등 변이이다. |
| 변이 점검 2차 (`binding-mutations.json`) | 판정 결속 코드 8건 모두 검출, 원본 바이트 복원과 해시 확인 완료 |

결속 수정 이후에는 전체 단위·하네스를 다시 돌리지 않았다. 수정이 `decide_evidence` 한 함수에 한정되고 라우트를 바꾸지 않았기 때문이며, 위 묶음으로 라우트 등록부 센서까지 확인했다.

## 4. 시험으로 찾은 결함과 조치

| 발견 | 조치 |
|---|---|
| 점주가 점검 사진 판정 화면에서 사진을 먼저 PASS 처리하면, 세션 항목의 판정 API가 '이미 끝난 판정'으로 409를 반환해 항목을 완료할 수 없었다. | 최신 판정이 요청과 같고 판정자가 활성 관리자이면 그 판정에 결속하도록 고쳤다. |
| 판정 이후 같은 사진에 더 새로운 PASS가 생기면 항목이 옛 판정을 참조한 채 남는다. | 판정 API를 다시 호출하면 최신 판정으로 다시 결속한다. 시험으로 고정했다. |
| 판정자가 정지됐거나 직원 역할이면 결속을 거절해야 한다. | 거절하고 409를 반환한다. 시험 2건이 보장한다. |

## 5. 직원 화면 변경 범위 (시험 결과 기준)

서버와 BFF는 이미 새 계약을 받는다. 직원 화면은 아직 새 계약으로 사진을 제출하지 못한다.

| 화면 | 현재 상태 | 필요한 변경 |
|---|---|---|
| `InspectionSession.tsx` (직원 점검 세션) | 확인 증빙(`acknowledgment`)과 `targetStatus: 'done'`만 보낸다. 사진 첨부 UI가 없다. | 직원이 본인이 올린 `manual_checks` 사진을 선택하고 `manual-check:<id>`와 `targetStatus: 'uncertain'`으로 제출하는 단계를 추가해야 한다. 사진 항목은 직원이 '완료'를 직접 보내지 못한다는 안내가 필요하다. |
| 점주 세션 화면 | 판정 UI가 없다. 면제(`waive`)만 있다. | 첨부된 사진을 보여주고(`ManualCheckPhoto` 재사용) 통과·불합격을 `evidence-decisions`로 보내는 화면이 필요하다. `ManualCheckJudge`의 패턴을 따른다. |
| 점검 사진 판정 화면(기존) | 변경 없음. | 먼저 판정해도 세션 항목에 결속되므로 변경하지 않는다. |

사진 항목이 없는 확인 증빙 항목은 기존 화면이 그대로 동작한다.

## 6. 이번 단위에서 하지 않은 것

- 면제 불가 항목 속성(사용자 요청으로 제외).
- F046 시험 공백 2건(취소된 옛 세션에 HTTP 제출, 원시 SQL 증빙 복사).
- F017, F022, F023, F045 등 R4 나머지와 R5 전체.
- 마이그레이션 0344의 DEV/E2E 적용. 적용 여부는 별도 결정이 필요하다.
- 0343 인수 항목(광범위 회귀, 실제 모델 L45, 브라우저 시나리오 10건, 깨끗한 `verify:full`)과 변이 생존 4건.
- 어떤 변경도 커밋하지 않았다.

## 7. 증거 위치

- `docs/release/plan71/runs/r4-field-20261017/judgment-mutations.json`, `judgment-mutations-survivors.json`
- `docs/release/plan71/runs/r4-field-20261017/binding-mutations-first-pass.json`(생존 2건 기록), `binding-mutations.json`(최종)
- 실행기: `tmp/r4-field-mutations/judgment_mutations.py`, `judgment_survivors.py`, `binding_mutations.py`
