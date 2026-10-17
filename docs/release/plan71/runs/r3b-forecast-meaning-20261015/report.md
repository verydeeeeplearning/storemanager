# R3-B 첫 작업 보고: 수요 예측의 자료 품질과 정확도를 분리 (RM-08)

작성일: 2026-10-15
범위: PLAN71 R3-B의 RM-08(예측의 자료 품질과 정확도를 같은 값으로 표시하는 부분) 중 수요 예측 계약입니다.
상태: 의미 분리, 격리 시험, 변이 점검을 마쳤습니다. 실제 오차를 계산하는 연결은 하지 않았고 4절에 적었습니다. 아직 커밋하지 않았습니다.

## 1. 요약

수요 예측(`DemandForecast`)은 `confidence` 값을 반환했는데, 이 값은 예측이 맞을 확률이 아니라 입력 자료의 품질이었습니다. POS 경로에서는 표본 품질 점수의 평균이었고, 사용자 입력 대체 경로에서는 정해 둔 0.5였습니다. 읽는 사람은 이 값을 예측 성공 확률로 오해하기 쉽고, 부분 POS나 오래된 원천이 높은 확신처럼 보일 수 있습니다.

이제 예측은 다음 값을 따로 알려 줍니다. `confidence`는 없앴습니다.

| 값 | 뜻 |
|---|---|
| `data_quality` | 자료 품질입니다. 예측이 맞을 확률이 아닙니다 |
| `quality_basis` | 품질의 출처입니다. `pos_sample_mean`은 측정한 표본 평균이고 `assumed_for_user_input`은 정해 둔 가정값입니다 |
| `sample_count` | 예측에 쓴 표본 수입니다 |
| `forecast_error` | 실제값과 비교한 오차입니다. 비교하기 전에는 모르므로 `None`입니다 |

저장하는 응답 본문(`forecasts.payload`)에는 `payload_version: 2`를 붙였습니다. 이전 기록의 `confidence`는 당시 의미(자료 품질)대로 그대로 두었고 고치지 않았습니다. `forecasts.quality_score` 열은 이전과 같은 값(자료 품질)을 계속 저장합니다.

## 2. 변경 전과 후

| 상황 | 변경 전 | 변경 후 |
|---|---|---|
| POS 표본의 평균 품질이 0.9 | `confidence: 0.9` | `data_quality: 0.9`, `quality_basis: pos_sample_mean`, `sample_count: 2` |
| 사용자 입력 대체 경로 | `confidence: 0.5` | `data_quality: 0.5`, `quality_basis: assumed_for_user_input` (측정값이 아니라 가정이라고 표시) |
| 품질 미달로 비활성 | `confidence`에 미달한 품질 | `data_quality`에 같은 품질, `sample_count: 0` |
| 실제값 대비 오차 | 표현 없음 | `forecast_error: None` (모르는 값을 숫자로 채우지 않음) |

## 3. 시험

| 구분 | 내용 | 결과 |
|---|---|---|
| 의미 | `confidence` 필드 없음, 품질과 표본 수, 가정값 표시, 비활성 예측의 품질, 오차 미측정, 응답 본문의 판 번호와 `confidence` 제거 | 6건 통과 |
| 변이 점검 | 규칙을 하나씩 깨뜨린 변이 7개 | 7개 모두 시험이 잡음 (`mutation.log`) |
| 회귀 | `test/unit/phase2`, `test_runtime_contracts`, 재고 화면 구성 센서, 내부 운영 API(PG), 기능 게이트 | 실패 0건 |
| 정적 검사 | `ruff check`, `ruff format --check`, `mypy`(바꾼 모듈) | 오류 0건 |

예측 응답의 `confidence`를 읽는 웹 화면, e2e 시험, 다른 모듈이 있는지 확인했습니다. 저장소 안에서 읽는 곳이 없어서 소비자 쪽 수정은 필요하지 않았습니다.

## 4. 끝내지 못한 일과 이유

| 항목 | 상태 | 이유와 다음 단계 |
|---|---|---|
| 실제값 대비 오차 계산 | 미착수 | `forecast_error`는 지금 항상 `None`입니다. 오차를 만드는 쪽(예측 기간이 끝난 뒤 실제 판매와 비교하는 작업)이 없어서 필드만 있고 채우는 곳이 없습니다. R3-B의 예측→발주→입고→관찰 연결에서 채웁니다 |
| 예측 기간(horizon)과 자료 완전성 | 부분 | 기간은 API 입력 문자열로 저장만 하고 도메인이 해석하지 않습니다. 부분 POS(일부 시간대 누락)의 완전성은 표본 품질 점수에 이미 섞여 있어 따로 분리하지 못했습니다 |
| 캠페인 기회의 `confidence` | 미변경, 같은 문제가 남음 | 캠페인 기회 판단(`campaign_opportunity.py`)은 예측의 자료 품질(`quality_score`)을 그대로 결과의 `confidence`로 반환하고, 이 값이 `campaign_opportunities.confidence` 열과 `CampaignOpportunityDTO.confidence` 필드로 나갑니다. 이름을 바꾸려면 열, API 필드, 생성된 웹 타입, `test_campaign_*_pg.py`를 함께 바꾸는 마이그레이션 묶음이 필요해서 이번에는 하지 않았습니다. 웹 화면이 이 값을 표시하는 곳은 찾지 못했습니다 |
| 발주 추천이 예측을 소비하는 방식 | 조사만 함 | 발주 추천 계산은 예측 표를 읽지 않습니다. 재고 스냅숏의 별도 `confidence`(사용자·CSV 증거)는 저장만 하고 계산에 쓰지 않습니다. 예측을 읽는 곳은 성장 화면(`growth.py`)이며 `quality_score`와 활성 여부, 예상·최대 수량만 읽어 이번 변경과 호환됩니다 |
| 주문·입고 전이의 원자성 (RM-06) | 별도 묶음에서 처리 | [RM-06 보고](../r3b-order-case-atomicity-20261015/report.md)에 있습니다 |
| 과거 기록의 재해석 | 하지 않음 | 계획대로 과거 기록의 `confidence`는 당시 의미를 보존합니다 |

## 5. 변경한 파일

새 파일: `test/unit/phase2/test_forecast_meaning.py`.

바꾼 파일: `src/domain/entities/phase2_growth.py`(필드 분리, 품질 근거 표기), `src/infrastructure/api/internal_operations.py`(응답 본문 판 2, 저장 값).

커밋하지 않았습니다.
